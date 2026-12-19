"""RoadPatch komut satırı.

  python3 -m roadpatch demo-kur  [--db veri/roadpatch.db]      SİMÜLASYON geçmişini oluşturur
  python3 -m roadpatch gecis     --kaynak <video|klasör> [--nmea iz.nmea]
                                  araç geçişini modelle işler (kamera dosyası / kayıt)
  python3 -m roadpatch panel     [--port 8080]                   yerel karar panelini açar
  python3 -m roadpatch rapor                                     öncelik listesini terminale yazar
"""
import argparse
import sys
import time
from pathlib import Path

import cv2

from . import ayarlar, demo, geo
from .ayarlar import TAKIM_DIZINI
from .pipeline import Sistem

VARSAYILAN_DB = TAKIM_DIZINI / "veri" / "roadpatch.db"
BAGLAM = TAKIM_DIZINI / "data" / "demo" / "baglam.geojson"


def _sistem(a):
    ayar = ayarlar.yukle(a.ayar)
    baglam = Path(a.baglam) if a.baglam else BAGLAM
    return Sistem(ayar, a.db, baglam)


def kareler(kaynak: Path, fps_hedef=2.0, baslangic=None):
    """Video ya da görüntü klasöründen (zaman, kare) üretir."""
    baslangic = baslangic or time.time()
    if kaynak.is_dir():
        dosyalar = sorted(p for p in kaynak.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        for i, p in enumerate(dosyalar):
            img = cv2.imread(str(p))
            if img is not None:
                yield baslangic + i / fps_hedef, img
        return
    cap = cv2.VideoCapture(str(kaynak) if not str(kaynak).isdigit() else int(str(kaynak)))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    adim = max(1, int(round(fps / fps_hedef)))
    i = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        if i % adim == 0:
            yield baslangic + i / fps, img
        i += 1
    cap.release()


def cmd_demo_kur(a):
    db = Path(a.db)
    if db.exists():
        db.unlink()
    for f in (db.parent / "kirpinti").glob("*.jpg") if (db.parent / "kirpinti").is_dir() else []:
        f.unlink()
    demo.baglam_yaz(BAGLAM)
    s = _sistem(a)
    kaynak = demo.kirpinti_kaynagi_bul(TAKIM_DIZINI / "test-seti")
    demo.kur(s, kaynak)
    print(f"Demo deposu hazır: {db} ({len(s.depo.hasarlar())} kayıt, SİMÜLASYON)")
    _rapor(s)


def cmd_gecis(a):
    s = _sistem(a)
    s.tespitci_yukle(cpu_zorla=a.cpu)
    print(f"Çıkarım sağlayıcısı: {s.tespitci.saglayici}")
    kaynak = Path(a.kaynak)
    baslangic = s.simdi() + 3600 if s.depo.simulasyon_var_mi() else time.time()
    liste = list(kareler(kaynak, a.fps, baslangic))
    if a.nmea:
        iz = geo.Iz(geo.nmea_oku(Path(a.nmea).read_text().splitlines(), baslangic - baslangic % 86400))
    else:
        iz = demo.canli_guzergah(baslangic, len(liste), 1 / a.fps)
        print("GNSS kaydı verilmedi: demo güzergâhı (Okul Caddesi) kullanılıyor.")

    def ilerleme(n, tespitler, sure):
        if tespitler:
            print(f"  kare {n:4d}: {len(tespitler)} tespit ({sure:.1f} ms) "
                  + ", ".join(f"{s.ayar['model']['siniflar'][t.sinif]} {t.skor:.2f}" for t in tespitler))
    ozet = s.gecis_isle(liste, iz, kaynak=str(kaynak.name), ilerleme=ilerleme)
    print(f"\nGeçiş {ozet.get('pass_id')}: {ozet['kare']} kare, ort. çıkarım {ozet.get('ort_cikarim_ms')} ms "
          f"[{ozet.get('saglayici')}]")
    print(f"  yeni kayıt: {ozet.get('yeni', 0)}, mevcut kayda bağlanan: {ozet.get('eslesen', 0)}, "
          f"görüş alanında olup görülmeyen: {ozet.get('gorulmeyen', 0)}")
    for o in ozet.get("olaylar", [])[:20]:
        print("   -", o)
    _rapor(s)


def _rapor(s, n=12):
    print("\nBakım öncelik listesi")
    print(f"{'#':>2} {'Kayıt':8} {'Sınıf':7} {'Skor':>5}  {'Öneri':22} {'Büyüme':26} Neden")
    from .growth import DURUM_ADI
    from .priority import EYLEM_ADI
    for x in s.degerlendir()[:n]:
        h, g, k = x["hasar"], x["buyume"], x["karar"]
        print(f"{x['sira']:>2} {h['kod']:8} {h['sinif']:7} {k['skor']:5.1f}  {EYLEM_ADI[k['eylem']]:22} "
              f"{DURUM_ADI.get(g['durum'], g['durum'])[:26]:26} {'; '.join(k['gerekce'][:2])}")


def cmd_rapor(a):
    _rapor(_sistem(a), 100)


def cmd_panel(a):
    from .web.server import sunucu
    s = _sistem(a)
    srv = sunucu(s, a.host, a.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="roadpatch")
    ap.add_argument("--db", default=str(VARSAYILAN_DB))
    ap.add_argument("--ayar")
    ap.add_argument("--baglam")
    alt = ap.add_subparsers(dest="komut", required=True)
    alt.add_parser("demo-kur").set_defaults(f=cmd_demo_kur)
    g = alt.add_parser("gecis")
    g.add_argument("--kaynak", required=True)
    g.add_argument("--nmea")
    g.add_argument("--fps", type=float, default=2.0)
    g.add_argument("--cpu", action="store_true")
    g.set_defaults(f=cmd_gecis)
    p = alt.add_parser("panel")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    p.set_defaults(f=cmd_panel)
    alt.add_parser("rapor").set_defaults(f=cmd_rapor)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    sys.exit(main())
