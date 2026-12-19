"""Karar destek: her açık hasar için 0-100 bakım önceliği, bileşen katkıları ve Türkçe gerekçe.

skor = 100 * Σ ağırlık_i * bileşen_i   (bileşenler 0-1)
  siddet       hasar sınıfı + ölçülen alanın kritik alana oranı
  maruziyet    yol sınıfı, günlük trafik, toplu taşıma güzergâhı
  hassas_bolge okul, hastane, yaya geçidi, durak, bisiklet yoluna yakınlık
  buyume       growth.analiz çıktısı (büyüyen hasar öne çıkar)
  guven        kanıt gücü: gözlem sayısı, tespit güveni, konum belirsizliği, güncellik

Skor otomatik iş emri değildir; öneri ve gerekçesi ekibin önüne konur, karar yetkilidedir.
"""
import json
import math
from pathlib import Path

from . import geo
from .growth import GUN, buyume_puani

SINIF_TABAN = {"cukur": 0.75, "catlak": 0.40}
HASSAS_AGIRLIK = {"okul": 1.0, "hastane": 0.95, "yaya_gecidi": 0.9, "durak": 0.7,
                  "bisiklet_yolu": 0.7, "kavsak": 0.6, "park": 0.5}
HASSAS_ADI = {"okul": "Okul", "hastane": "Hastane", "yaya_gecidi": "Yaya geçidi", "durak": "Otobüs durağı",
              "bisiklet_yolu": "Bisiklet yolu", "kavsak": "Kavşak", "park": "Park"}
YOL_ADI = {"ana_arter": "Ana arter", "toplayici": "Toplayıcı yol", "yerel": "Yerel sokak"}
BILESEN_ADI = {"siddet": "Hasar şiddeti", "maruziyet": "Trafik ve kullanım", "hassas_bolge": "Yaya/araç güvenliği",
               "buyume": "Büyüme eğilimi", "guven": "Kanıt güveni"}


class Baglam:
    """Yerel GeoJSON'dan yol segmentleri ve hassas noktalar. İnternet gerektirmez."""

    def __init__(self, geojson=None):
        self.yollar, self.hassas = [], []
        if geojson and Path(geojson).is_file():
            veri = json.loads(Path(geojson).read_text(encoding="utf-8"))
            for f in veri.get("features", []):
                p, g = f.get("properties", {}), f.get("geometry", {})
                if p.get("tur") == "yol" and g.get("type") == "LineString":
                    self.yollar.append((p, g["coordinates"]))
                elif p.get("tur") in HASSAS_AGIRLIK:
                    if g.get("type") == "Point":
                        self.hassas.append((p, [g["coordinates"]]))
                    elif g.get("type") in ("LineString", "Polygon"):
                        koordlar = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"]
                        self.hassas.append((p, koordlar))

    @staticmethod
    def _cizgiye_mesafe(lat, lon, koordlar):
        lat0, lon0 = lat, lon
        en = float("inf")
        pts = [geo.yerel_xy(c[1], c[0], lat0, lon0) for c in koordlar]
        if len(pts) == 1:
            return math.hypot(*pts[0])
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            dx, dy = x2 - x1, y2 - y1
            L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, -(x1 * dx + y1 * dy) / L))
            en = min(en, math.hypot(x1 + t * dx, y1 + t * dy))
        return en

    def yol(self, lat, lon):
        en, en_d = None, float("inf")
        for p, c in self.yollar:
            d = self._cizgiye_mesafe(lat, lon, c)
            if d < en_d:
                en, en_d = p, d
        return (en, en_d) if en_d < 40 else (None, en_d)

    def yakin_hassas(self, lat, lon, sinir):
        sonuc = []
        for p, c in self.hassas:
            d = self._cizgiye_mesafe(lat, lon, c)
            if d <= sinir:
                sonuc.append((p, d))
        return sorted(sonuc, key=lambda x: x[1])


def _siddet(h, g):
    sinif = h["sinif"]
    taban = SINIF_TABAN.get(sinif, 0.5)
    alan = g.get("son_alan_m2") or _son_alan(g)
    kritik = g.get("kritik_alan_m2") or 1.0
    oran = min(1.0, (alan or 0) / kritik)
    deger = 0.55 * taban + 0.45 * oran
    ad = "Çukur" if sinif == "cukur" else "Çatlak"
    metin = f"{ad}, ~{alan:.2f} m²" if alan else ad
    if oran >= 1:
        metin += " (kritik alanın üstünde)"
    return deger, metin


def _son_alan(g):
    for o in reversed(g.get("zaman_cizelgesi", [])):
        if o.get("alan_m2"):
            return o["alan_m2"]
    return None


def _maruziyet(yol):
    if not yol:
        return 0.35, "Yol bilgisi yok (varsayılan)"
    trafik = float(yol.get("trafik_gunluk", 3000))
    s = min(1.0, math.log10(max(trafik, 100)) / 4.7 - 0.3)  # 100/gün ~0.13, 50 bin/gün ~1.0
    if yol.get("otobus"):
        s = min(1.0, s + 0.15)
    parca = [YOL_ADI.get(yol.get("sinif"), yol.get("ad", "Yol"))]
    if yol.get("ad"):
        parca[0] = f"{yol['ad']} ({parca[0].lower()})"
    parca.append(f"~{int(trafik):,} araç/gün".replace(",", "."))
    if yol.get("otobus"):
        parca.append("otobüs güzergâhı")
    return max(0.05, s), ", ".join(parca)


def _hassas(yakinlar, sinir):
    if not yakinlar:
        return 0.0, None
    en_p, en_d, en_s = None, None, -1
    for p, d in yakinlar:
        s = HASSAS_AGIRLIK[p["tur"]] * (1 - d / sinir) ** 0.7
        if s > en_s:
            en_p, en_d, en_s = p, d, s
    ad = HASSAS_ADI[en_p["tur"]]
    if en_p.get("ad"):
        ad = f"{ad} ({en_p['ad']})"
    metin = f"{ad} {en_d:.0f} m"
    if len(yakinlar) > 1:
        metin += f", +{len(yakinlar) - 1} hassas nokta"
    # birden çok hassas nokta küçük ek puan getirir
    return min(1.0, en_s + 0.05 * (len(yakinlar) - 1)), metin


def _guven(h, g, simdi, ayar):
    gozlem = g.get("zaman_cizelgesi", [])
    if not gozlem:
        return 0.0, "Gözlem yok", True
    n = len(gozlem)
    ort_guven = sum(o.get("guven") or 0 for o in gozlem) / n
    ort_kalite = sum(o.get("kalite") or 0 for o in gozlem) / n
    bel = h.get("konum_belirsizlik_m") or 5.0
    yas_gun = (simdi - gozlem[-1]["zaman"]) / GUN
    s = (0.35 * min(1.0, n / 4) + 0.30 * ort_guven + 0.15 * ort_kalite
         + 0.20 * max(0.0, 1 - bel / 10))
    eski = yas_gun > ayar["eski_gozlem_gun"]
    if eski:
        s *= 0.7
    metin = f"{n} gözlem, ort. güven {ort_guven:.2f}, konum ±{bel:.1f} m"
    if eski:
        metin += f", son gözlem {yas_gun:.0f} gün önce"
    dogrula = s < ayar["dogrula_guven_esigi"] or eski
    return s, metin, dogrula


def degerlendir(h: dict, g: dict, baglam: Baglam, ayar: dict, simdi: float) -> dict:
    """Tek hasar için öncelik kararı."""
    w = ayar["agirlik"]
    yol, _ = baglam.yol(h["lat"], h["lon"])
    yakinlar = baglam.yakin_hassas(h["lat"], h["lon"], ayar["hassas_bolge_mesafe_m"])

    bilesen = {}
    bilesen["siddet"] = _siddet(h, g)
    bilesen["maruziyet"] = _maruziyet(yol)
    hs = _hassas(yakinlar, ayar["hassas_bolge_mesafe_m"])
    bilesen["hassas_bolge"] = (hs[0], hs[1] or "Yakında hassas nokta yok")
    bilesen["buyume"] = buyume_puani(g)
    gv, gmetin, dogrula = _guven(h, g, simdi, ayar)
    bilesen["guven"] = (gv, gmetin)

    katkilar = []
    for ad, (deger, metin) in bilesen.items():
        puan = 100 * w[ad] * deger
        katkilar.append({"bilesen": ad, "baslik": BILESEN_ADI[ad], "deger": round(deger, 3),
                         "agirlik": w[ad], "puan": round(puan, 1), "metin": metin})
    skor = round(sum(k["puan"] for k in katkilar), 1)

    # Kural: yayaya yakın, güvenilir bir çukur skor ne olursa olsun acil listesine girer.
    kural = None
    if (h["sinif"] == "cukur" and not dogrula
            and any(p["tur"] in ("okul", "yaya_gecidi", "hastane") and d <= 30 for p, d in yakinlar)):
        kural = "Güvenlik kuralı: yaya alanına 30 m içinde doğrulanmış çukur"

    if g["durum"] in ("onarildi",):
        eylem = "kapandi"
    elif g["durum"] == "gorulmedi":
        eylem = "dogrula"
    elif dogrula:
        eylem = "dogrula"
    elif kural or skor >= 65:
        eylem = "acil"
    elif skor >= 45:
        eylem = "planla"
    else:
        eylem = "izle"

    gerekce = [k for k in sorted(katkilar, key=lambda k: -k["puan"]) if k["puan"] >= 3]
    ozet = _ozet(h, g, eylem, gerekce, kural)
    return {
        "skor": skor, "eylem": eylem, "kural": kural, "katkilar": katkilar,
        "gerekce": [f"{k['metin']} (+{k['puan']:.0f})" for k in gerekce],
        "ozet": ozet, "yol": yol, "hassas": [{"tur": p["tur"], "ad": p.get("ad"), "mesafe_m": round(d)}
                                             for p, d in yakinlar],
        "dogrula": dogrula,
    }


EYLEM_ADI = {"acil": "Acil müdahale", "planla": "Bu hafta planla", "izle": "İzlemeye devam",
             "dogrula": "Önce sahada doğrula", "kapandi": "Kapandı"}


def _ozet(h, g, eylem, gerekce, kural):
    ana = gerekce[:2]
    neden = " ve ".join(k["baslik"].lower() for k in ana) if ana else "düşük risk"
    if eylem == "dogrula":
        if g["durum"] == "gorulmedi":
            return "Son geçişlerde görülmedi; onarım yapıldıysa kayıt kapatılmalı, yapılmadıysa yakın çekim gerekli."
        return "Kanıt zayıf ya da eski; ekip göndermeden önce bir sonraki geçişte doğrulanmalı."
    if kural:
        return f"{kural}. Öne çıkan etkenler: {neden}."
    return f"{EYLEM_ADI[eylem]}: öne çıkan etkenler {neden}."
