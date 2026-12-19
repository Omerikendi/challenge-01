"""Uçtan uca akış: Tespit et -> Takip et -> Tahmin et -> Önceliklendir -> Müdahale et.

Sistem tek bir yerel SQLite deposu üzerinde çalışır. Bir araç geçişi (video/kare dizisi + GNSS izi)
işlendiğinde gözlemler kalıcı hasar kayıtlarına bağlanır; panel her istekte büyüme ve öncelik
hesaplarını depodaki güncel geçmişten yeniden üretir. Böylece yeni bir gözlem (ör. büyüyen bir
çatlak) aynı anda hem tahmini hem bakım sırasını değiştirir.
"""
import math
import time
from pathlib import Path

import cv2

from . import geo, growth, planner, priority, track
from .ayarlar import takim_yolu
from .detect import goruntu_kalitesi, gorsel_imza
from .store import Depo


class Sistem:
    def __init__(self, ayar: dict, db_yolu, baglam_yolu=None, kirpinti_dizini=None):
        self.ayar = ayar
        self.depo = Depo(db_yolu)
        self.baglam = priority.Baglam(baglam_yolu)
        self.baglam_yolu = baglam_yolu
        self.kirpinti_dizini = Path(kirpinti_dizini or Path(db_yolu).parent / "kirpinti")
        self.kirpinti_dizini.mkdir(parents=True, exist_ok=True)
        self.tespitci = None

    # ---------------- 1. Tespit ----------------
    def tespitci_yukle(self, cpu_zorla=False):
        from .detect import Tespitci
        m = self.ayar["model"]
        self.tespitci = Tespitci(takim_yolu(m["onnx"]), m["giris"], m["esik"], m["nms"],
                                 artifacts=takim_yolu(m["artifacts"]), cpu_zorla=cpu_zorla)
        return self.tespitci

    def kare_adaylari(self, img, konum: geo.Konum, tespitler=None):
        """Bir karedeki tespitleri yere izdüşürüp Aday listesine çevirir."""
        if tespitler is None:
            tespitler = self.tespitci(img)
        h, w = img.shape[:2]
        izd = geo.YerIzdusumu(w, h, self.ayar["kamera"])
        siniflar = self.ayar["model"]["siniflar"]
        adaylar = []
        for t in tespitler:
            yer = izd.kutu(t.x1, t.y1, t.x2, t.y2)
            if yer is None:
                continue
            ileri, sag, alan, uzunluk, kirpildi = yer
            yon = konum.yon if not math.isnan(konum.yon) else 0.0
            lat, lon = geo.kaydir(konum.lat, konum.lon, ileri, sag, yon)
            kutu = (t.x1, t.y1, t.x2, t.y2)
            kalite = goruntu_kalitesi(img, kutu)
            if kirpildi:
                kalite *= 0.5  # alan eksik ölçüldü: trende girmesin
            sinif = siniflar[t.sinif]
            if sinif == "catlak":
                # çatlağın kutusu çoğunlukla boş asfalt; bakım alanı boy x bant
                alan = min(alan, uzunluk * self.ayar["buyume"].get("catlak_bant_m", 0.3))
            adaylar.append(track.Aday(
                zaman=konum.zaman, sinif=sinif, skor=t.skor, lat=lat, lon=lon,
                belirsizlik=izd.belirsizlik(ileri, konum.hdop), alan_m2=alan, uzunluk_m=uzunluk,
                mesafe_m=ileri, kalite=kalite, kutu=kutu,
                imza=gorsel_imza(img, kutu)))
            adaylar[-1]._img = img  # kırpıntı için; depoya yazılmaz
        return adaylar

    # ---------------- 2. Takip ----------------
    def gecis_isle(self, kareler, iz: geo.Iz, arac="O1-demo", kaynak="", simulasyon=False, ilerleme=None):
        """kareler: (zaman, BGR görüntü) dizisi. Dönüş: geçiş özeti."""
        if self.tespitci is None:
            self.tespitci_yukle()
        baslangic = None
        takipci = track.KareTakipci()
        sureler, kare_sayisi = [], 0
        pass_id = None
        for zaman, img in kareler:
            if pass_id is None:
                baslangic = zaman
                pass_id = self.depo.gecis_baslat(zaman, arac, kaynak, simulasyon)
            konum = iz.konum(zaman)
            tespitler, sure = self.tespitci.tespit(img)
            sureler.append(sure)
            takipci.ekle(self.kare_adaylari(img, konum, tespitler))
            kare_sayisi += 1
            if ilerleme:
                ilerleme(kare_sayisi, tespitler, sure)
        if pass_id is None:
            return {"kare": 0}
        ozet = self.izleri_kaydet(takipci.bitir(), pass_id, [iz.konum(t) for t in _ornekle(iz, baslangic, zaman)])
        self.depo.gecis_bitir(pass_id, zaman)
        ozet.update({"pass_id": pass_id, "kare": kare_sayisi,
                     "ort_cikarim_ms": round(sum(sureler) / len(sureler), 2) if sureler else None,
                     "saglayici": self.tespitci.saglayici})
        return ozet

    def izleri_kaydet(self, izler, pass_id, guzergah):
        yeni, eslesen, olaylar = 0, 0, []
        gorulen = set()
        for z in izler:
            if not z.adaylar:
                continue
            hid, yeni_mi, aciklama = track.esle(self.depo, z, self.ayar["eslestirme"])
            lat, lon, bel = z.konum()
            en = z.en_iyi()
            if yeni_mi:
                hid = self.depo.hasar_ekle(z.sinif, lat, lon, bel, en.zaman, en.imza)
                yeni += 1
            else:
                h = self.depo.hasar(hid)
                # konumu belirsizlik ağırlıklı güncelle
                w1 = 1 / max(h["konum_belirsizlik_m"] or 5, 0.3) ** 2
                w2 = 1 / max(bel, 0.3) ** 2
                yeni_bel = math.sqrt(1 / (w1 + w2))
                guncel = dict(lat=(h["lat"] * w1 + lat * w2) / (w1 + w2),
                              lon=(h["lon"] * w1 + lon * w2) / (w1 + w2),
                              konum_belirsizlik_m=yeni_bel, son_gorulme=en.zaman)
                if en.kalite >= self.ayar["buyume"]["kalite_esigi"]:
                    guncel["imza"] = en.imza
                if z.sinif == "cukur" and h["sinif"] == "catlak":
                    guncel["sinif"] = "cukur"  # çatlak çukura dönüştü
                    olaylar.append(f"{h['kod']}: çatlak çukura dönüştü")
                if h["durum"] in ("onarildi", "onarildi_aday"):
                    guncel["durum"] = "yeniden_acildi"
                    olaylar.append(f"{h['kod']}: onarım sonrası yeniden görüldü")
                self.depo.hasar_guncelle(hid, **guncel)
                eslesen += 1
            kirpinti = self._kirpinti_kaydet(en, hid, pass_id)
            self.depo.gozlem_ekle(hid, pass_id, en.zaman, en.lat, en.lon, bel, en.alan_m2, en.uzunluk_m,
                                  en.skor, en.kalite, en.mesafe_m, kirpinti, "model")
            gorulen.add(hid)
            olaylar.append(f"{self.depo.hasar(hid)['kod']}: {aciklama}")

        kapsanan = track.kapsama_bul(self.depo, guzergah, self.ayar["kamera"], haric_ids=gorulen)
        for hid, zaman in kapsanan.items():
            self.depo.kapsama_ekle(hid, pass_id, zaman, 0.8)
        self.depo.commit()
        self.durumlari_guncelle()
        return {"yeni": yeni, "eslesen": eslesen, "gorulmeyen": len(kapsanan), "olaylar": olaylar}

    def _kirpinti_kaydet(self, aday, hid, pass_id):
        img = getattr(aday, "_img", None)
        if img is None:
            return None
        x1, y1, x2, y2 = (int(v) for v in aday.kutu)
        pad = 12
        k = img[max(0, y1 - pad): y2 + pad, max(0, x1 - pad): x2 + pad]
        if k.size == 0:
            return None
        ad = f"h{hid}_g{pass_id}_{int(aday.zaman)}.jpg"
        cv2.imwrite(str(self.kirpinti_dizini / ad), k, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return ad

    # ---------------- 3-4. Tahmin + öncelik ----------------
    def durumlari_guncelle(self, simdi=None):
        simdi = simdi or time.time()
        for h in self.depo.hasarlar():
            g = self._buyume(h, simdi)
            yeni = h["durum"]
            if g["durum"] == "gorulmedi" and h["durum"] in ("acik", "yeniden_acildi"):
                yeni = "onarildi_aday"
            elif g["durum"] == "onarildi":
                yeni = "onarildi"
            if yeni != h["durum"]:
                self.depo.hasar_guncelle(h["id"], durum=yeni)
        self.depo.commit()

    def _buyume(self, h, simdi):
        return growth.analiz(h, self.depo.gozlemler(h["id"]), self.depo.kapsamalar(h["id"]),
                             self.depo.mudahaleler(h["id"]), self.ayar["buyume"], simdi)

    def degerlendir(self, simdi=None):
        """Tüm kayıtlar için birleşik görünüm: hasar + büyüme + öncelik."""
        simdi = simdi or self.simdi()
        sonuc = []
        for h in self.depo.hasarlar():
            g = self._buyume(h, simdi)
            k = priority.degerlendir(h, g, self.baglam, self.ayar["oncelik"], simdi)
            sonuc.append({"hasar": h, "buyume": g, "karar": k})
        sonuc.sort(key=lambda x: (x["karar"]["eylem"] == "kapandi", -x["karar"]["skor"]))
        for i, s in enumerate(sonuc, start=1):
            s["sira"] = i
        return sonuc

    def plan(self, ekip=None, saat=None, simdi=None):
        kayitlar = []
        for s in self.degerlendir(simdi):
            h, g, k = s["hasar"], s["buyume"], s["karar"]
            kayitlar.append({"id": h["id"], "kod": h["kod"], "sinif": h["sinif"], "lat": h["lat"], "lon": h["lon"],
                             "alan_m2": g.get("son_alan_m2") or _son_alan(g), "skor": k["skor"],
                             "eylem": k["eylem"], "neden": k["ozet"]})
        return planner.planla(kayitlar, self.ayar["planlama"], ekip, saat)

    # ---------------- 5. Müdahale ----------------
    def mudahale(self, hid, tur="onarim", aciklama="", zaman=None):
        self.depo.mudahale_ekle(hid, zaman or self.simdi(), tur, aciklama)
        if tur == "onarim":
            self.depo.hasar_guncelle(hid, durum="onarildi")
        self.depo.commit()

    def simdi(self):
        """Simülasyon verisinde 'bugün', son geçişin zamanıdır; gerçek kullanımda saat."""
        gecisler = self.depo.gecisler()
        if gecisler and self.depo.simulasyon_var_mi():
            return max(g["bitis"] or g["baslangic"] for g in gecisler)
        return time.time()


def _son_alan(g):
    for o in reversed(g.get("zaman_cizelgesi", [])):
        if o.get("alan_m2"):
            return o["alan_m2"]
    return 0.0


def _ornekle(iz, t0, t1, adim=1.0):
    t = t0
    while t <= t1:
        yield t
        t += adim
