"""Demo veri seti (SİMÜLASYON).

Gerçek saha verisi henüz olmadığından aynı güzergâhın 6 hafta boyunca 5 kez tarandığı bir senaryo
üretilir. Kayıtlar veri tabanında `simulasyon=1` olarak tutulur ve panelde açıkça etiketlenir.
Senaryo, sistemin her davranışını en az bir kayıtla gösterecek şekilde seçildi:

  büyüyen çatlak (okul yanında)      -> büyüme tahmini + yüksek öncelik
  yaya geçidinde sabit çukur         -> güvenlik kuralıyla acil
  tek gözlemli çukur                 -> "gözlem yetersiz", tahmin yok
  düşük kaliteli gözlemler           -> kalite filtresi, tahmin yok
  onarılmış çukur                    -> onarım sonrası temiz geçişler, kapandı
  onarım sonrası yeniden açılan      -> yeni seri, yeniden açıldı
  son geçişlerde görülmeyen          -> sahada doğrula
  düşük güvenli tespit               -> sahada doğrula
"""
import json
import math
import random
from pathlib import Path

import numpy as np

from . import geo
from .growth import GUN

# Kurgusal bir ilçe merkezi; adlar gerçek yerleri temsil etmez.
MERKEZ = (39.9030, 32.8100)
BUGUN = 1797724800.0  # 2026-12-20 00:00 UTC; demo "bugünü" sabit, sonuçlar tekrarlanabilir olsun
GECIS_GUNLERI = [-42, -31, -21, -10, -1]


def _nokta(dx, dy):
    lat0, lon0 = MERKEZ
    return (lat0 + math.degrees(dy / geo.R_DUNYA),
            lon0 + math.degrees(dx / (geo.R_DUNYA * math.cos(math.radians(lat0)))))


def _lonlat(dx, dy):
    lat, lon = _nokta(dx, dy)
    return [round(lon, 7), round(lat, 7)]


def baglam_geojson():
    yollar = [
        ("Cumhuriyet Bulvarı", "ana_arter", 32000, True, [(-600, 0), (600, 0)]),
        ("Okul Caddesi", "toplayici", 9000, True, [(0, -500), (0, 450)]),
        ("Lale Sokak", "yerel", 900, False, [(-350, 220), (350, 220)]),
        ("Sanayi Yolu", "toplayici", 6500, False, [(250, -450), (550, -150)]),
        ("Çınar Sokak", "yerel", 600, False, [(-450, -250), (-150, -250)]),
    ]
    hassas = [
        ("okul", "Atatürk İlkokulu", (40, 60)),
        ("yaya_gecidi", "Bulvar geçidi", (-180, 8)),
        ("hastane", "İlçe Devlet Hastanesi", (430, -60)),
        ("durak", "Bulvar durağı", (210, -10)),
        ("yaya_gecidi", "Okul önü geçidi", (8, 95)),
        ("park", "Lale Parkı", (-260, 250)),
    ]
    f = []
    for ad, sinif, trafik, otobus, pts in yollar:
        f.append({"type": "Feature", "properties": {"tur": "yol", "ad": ad, "sinif": sinif,
                                                    "trafik_gunluk": trafik, "otobus": otobus},
                  "geometry": {"type": "LineString", "coordinates": [_lonlat(*p) for p in pts]}})
    for tur, ad, p in hassas:
        f.append({"type": "Feature", "properties": {"tur": tur, "ad": ad},
                  "geometry": {"type": "Point", "coordinates": _lonlat(*p)}})
    return {"type": "FeatureCollection", "name": "roadpatch-demo-baglam (SİMÜLASYON)", "features": f}


# (ad, sınıf, konum dx,dy m, alan serisi [gün indeksi -> alan], kalite, güven, olaylar)
SENARYO = [
    dict(sinif="catlak", yer=(35, 2), alan=[0.62, 0.78, 0.93, 1.12, 1.31], kalite=0.82, guven=0.78,
         not_="Okul önündeki bulvar şeridinde boyuna çatlak; her geçişte genişliyor."),
    dict(sinif="cukur", yer=(-176, 3), alan=[None, 0.27, 0.26, 0.28, 0.27], kalite=0.78, guven=0.84,
         not_="Yaya geçidinin hemen önünde çukur; boyutu sabit ama konumu kritik."),
    dict(sinif="catlak", yer=(-120, 221), alan=[0.42, 0.43, 0.41, 0.44, 0.42], kalite=0.75, guven=0.71,
         not_="Yerel sokakta sabit enine çatlak."),
    dict(sinif="cukur", yer=(320, 1), alan=[None, None, None, None, 0.31], kalite=0.80, guven=0.81,
         not_="Bulvarda yeni çukur; ilk kez dün görüldü."),
    dict(sinif="catlak", yer=(2, -320), alan=[None, 0.55, None, 0.71, 0.62], kalite=[0, 0.30, 0, 0.82, 0.28],
         guven=0.66, not_="Gözlemlerin çoğu bulanık; trend hesaplanamıyor."),
    dict(sinif="cukur", yer=(-3, -150), alan=[0.22, 0.24, 0.25, "kapsama", "kapsama"], kalite=0.77, guven=0.80,
         onarim=-15, not_="Ekip tarafından onarıldı; sonraki iki geçişte temiz."),
    dict(sinif="catlak", yer=(-420, -1), alan=[0.35, 0.40, None, 0.18, 0.33], kalite=0.76, guven=0.74,
         onarim=-25, not_="Yama yapıldı, kısa sürede yeniden çatladı."),
    dict(sinif="catlak", yer=(-300, -249), alan=[0.30, "kapsama", None, "kapsama", "kapsama"], kalite=0.74,
         guven=0.70, not_="Son geçişlerde görülmedi; onarılmış olabilir."),
    dict(sinif="catlak", yer=(150, 222), alan=[0.28, 0.33, 0.37, 0.43, 0.49], kalite=0.78, guven=0.73,
         not_="Sakin sokakta yavaş büyüyen timsah sırtı çatlak."),
    dict(sinif="cukur", yer=(400, -300), alan=[None, None, None, 0.20, None], kalite=0.52, guven=0.34,
         not_="Düşük güvenli tek tespit; gölge olabilir."),
    dict(sinif="cukur", yer=(0, 260), alan=[None, 0.18, 0.21, 0.25, 0.30], kalite=0.79, guven=0.82,
         not_="Okul Caddesi'nde büyüyen çukur."),
    dict(sinif="catlak", yer=(470, -275), alan=[0.80, 0.82, 0.84, 0.83, 0.85], kalite=0.81, guven=0.77,
         not_="Sanayi yolunda geniş ama sabit çatlak alanı."),
    dict(sinif="cukur", yer=(-520, 2), alan=[0.20, 0.24, 0.29, 0.33, 0.39], kalite=0.83, guven=0.86,
         not_="Bulvarın batı ucunda büyüyen çukur."),
]


def _imza(rnd):
    v = np.array([rnd.gauss(0, 1) for _ in range(256)])
    v = (v - v.mean()) / v.std()
    return [round(float(x), 3) for x in v]


def kur(sistem, kirpinti_kaynagi=None, tohum=11):
    """Boş depoya senaryoyu yazar. kirpinti_kaynagi: (sinif -> görüntü yolları) sözlüğü; varsa gözlem
    kırpıntısı olarak gerçek RDD2022 test görüntülerinden parçalar kullanılır."""
    rnd = random.Random(tohum)
    d = sistem.depo
    gecisler = []
    for gun in GECIS_GUNLERI:
        t = BUGUN + gun * GUN + 9 * 3600
        pid = d.gecis_baslat(t, "Belediye otobüsü 14 (SİM)", "simulasyon", simulasyon=True)
        d.gecis_bitir(pid, t + 1800)
        gecisler.append((pid, t))

    for s in SENARYO:
        lat, lon = _nokta(*s["yer"])
        imza = _imza(rnd)
        kaliteler = s["kalite"] if isinstance(s["kalite"], list) else [s["kalite"]] * len(GECIS_GUNLERI)
        hid = None
        for i, (deger, (pid, t)) in enumerate(zip(s["alan"], gecisler)):
            if deger is None:
                continue
            zt = t + rnd.uniform(60, 1700)
            if deger == "kapsama":
                if hid:
                    d.kapsama_ekle(hid, pid, zt, 0.8)
                continue
            olat, olon = geo.kaydir(lat, lon, rnd.gauss(0, 0.8), rnd.gauss(0, 0.6), 90)
            alan = deger * rnd.uniform(0.96, 1.04)
            if hid is None:
                hid = d.hasar_ekle(s["sinif"], olat, olon, 2.2, zt, imza, simulasyon=True)
                d.hasar_guncelle(hid, not_=s["not_"])
            else:
                h = d.hasar(hid)
                d.hasar_guncelle(hid, lat=(h["lat"] + olat) / 2, lon=(h["lon"] + olon) / 2,
                                 konum_belirsizlik_m=max(1.0, h["konum_belirsizlik_m"] * 0.8), son_gorulme=zt)
            kalite = kaliteler[i]
            kirp = _kirpinti(sistem, kirpinti_kaynagi, s["sinif"], hid, pid, alan, rnd)
            d.gozlem_ekle(hid, pid, zt, olat, olon, 2.2, alan, math.sqrt(alan) * 2.2,
                          min(0.99, s["guven"] * rnd.uniform(0.95, 1.05)), kalite, rnd.uniform(6, 14),
                          kirp, "simulasyon")
        if s.get("onarim") and hid:
            d.mudahale_ekle(hid, BUGUN + s["onarim"] * GUN, "onarim", "Sıcak asfalt yama (SİM)")
    d.commit()
    sistem.durumlari_guncelle(BUGUN)


def _kirpinti(sistem, kaynak, sinif, hid, pid, alan, rnd):
    if not kaynak or not kaynak.get(sinif):
        return None
    import cv2
    yollar = kaynak[sinif]
    yol, kutu = yollar[(hid * 7) % len(yollar)]
    img = cv2.imread(str(yol))
    if img is None:
        return None
    h, w = img.shape[:2]
    x1, y1, x2, y2 = kutu
    # büyüyen hasarı göstermek için kırpma penceresini alanla ters orantılı daralt
    pay = int(max(x2 - x1, y2 - y1) * max(0.15, 0.9 - alan * 0.5))
    k = img[max(0, y1 - pay): min(h, y2 + pay), max(0, x1 - pay): min(w, x2 + pay)]
    if k.size == 0:
        return None
    k = cv2.convertScaleAbs(k, alpha=rnd.uniform(0.9, 1.1), beta=rnd.uniform(-8, 8))
    ad = f"sim_h{hid}_g{pid}.jpg"
    cv2.imwrite(str(sistem.kirpinti_dizini / ad), k, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return ad


def kirpinti_kaynagi_bul(test_seti: Path):
    """test-seti/ etiketlerinden sınıf başına (görüntü, piksel kutu) listesi."""
    import cv2
    sonuc = {"catlak": [], "cukur": []}
    etiketler = Path(test_seti) / "etiketler"
    if not etiketler.is_dir():
        return sonuc
    for e in sorted(etiketler.glob("*.txt"))[:120]:
        g = Path(test_seti) / "goruntuler" / (e.stem + ".jpg")
        img = cv2.imread(str(g))
        if img is None:
            continue
        h, w = img.shape[:2]
        for satir in e.read_text().splitlines():
            p = satir.split()
            if len(p) != 5:
                continue
            c, xc, yc, bw, bh = int(p[0]), *map(float, p[1:])
            if bw * bh < 0.01:
                continue
            kutu = (int((xc - bw / 2) * w), int((yc - bh / 2) * h), int((xc + bw / 2) * w), int((yc + bh / 2) * h))
            sonuc["catlak" if c == 0 else "cukur"].append((g, kutu))
    return sonuc


def canli_guzergah(baslangic, kare_sayisi, aralik_s=1.0, hiz_ms=8.0):
    """Canlı demo geçişi için Okul Caddesi boyunca kuzeye giden sentetik GNSS izi."""
    konumlar = []
    for i in range(kare_sayisi + 2):
        lat, lon = _nokta(3, -480 + i * aralik_s * hiz_ms)
        konumlar.append(geo.Konum(baslangic + i * aralik_s, lat, lon, hiz_ms, 0.0, 0.9))
    return geo.Iz(konumlar)


def baglam_yaz(yol: Path):
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(baglam_geojson(), ensure_ascii=False, indent=1), encoding="utf-8")
    return yol
