"""Takip: (1) bir geçiş içinde kareler arası aynı hasarı tek iz altında toplar,
(2) her izi kalıcı hasar kaydına bağlar ya da yeni kayıt açar,
(3) geçiş boyunca görüş alanına giren ama görülmeyen kayıtları 'kapsama' olarak işaretler."""
import json
import math
from dataclasses import dataclass, field

from . import geo
from .detect import imza_benzerligi


@dataclass
class Aday:
    """Tek bir karedeki, yere izdüşürülmüş tespit."""
    zaman: float
    sinif: str
    skor: float
    lat: float
    lon: float
    belirsizlik: float
    alan_m2: float
    uzunluk_m: float
    mesafe_m: float
    kalite: float
    kutu: tuple
    imza: list = None
    kirpinti: str = None


@dataclass
class Iz:
    adaylar: list = field(default_factory=list)
    son_zaman: float = 0.0

    @property
    def sinif(self):
        return self.adaylar[0].sinif

    def en_iyi(self) -> Aday:
        """Ölçüm için en güvenilir kare: yakın, net ve yüksek skorlu."""
        def puan(a):
            yakinlik = max(0.0, 1.0 - a.mesafe_m / 20.0)
            return a.kalite * 0.45 + a.skor * 0.35 + yakinlik * 0.20
        return max(self.adaylar, key=puan)

    def konum(self):
        """Kalite ağırlıklı ortalama konum ve azalan belirsizlik."""
        w = [1.0 / max(a.belirsizlik, 0.3) ** 2 for a in self.adaylar]
        sw = sum(w)
        lat = sum(a.lat * wi for a, wi in zip(self.adaylar, w)) / sw
        lon = sum(a.lon * wi for a, wi in zip(self.adaylar, w)) / sw
        return lat, lon, math.sqrt(1.0 / sw)


class KareTakipci:
    """Ardışık karelerde konum yakınlığına göre basit iz takibi."""

    def __init__(self, yaricap_m=2.5, zaman_asimi_s=2.0):
        self.yaricap = yaricap_m
        self.zaman_asimi = zaman_asimi_s
        self.aktif, self.biten = [], []

    def ekle(self, adaylar):
        if not adaylar:
            self._temizle(None)
            return
        simdi = adaylar[0].zaman
        self._temizle(simdi)
        kullanilan = set()
        for a in sorted(adaylar, key=lambda x: -x.skor):
            en, en_d = None, None
            for i, iz in enumerate(self.aktif):
                if i in kullanilan or iz.sinif != a.sinif:
                    continue
                s = iz.adaylar[-1]
                d = geo.mesafe_m(a.lat, a.lon, s.lat, s.lon)
                if d <= max(self.yaricap, a.belirsizlik) and (en_d is None or d < en_d):
                    en, en_d = i, d
            if en is None:
                self.aktif.append(Iz([a], a.zaman))
                kullanilan.add(len(self.aktif) - 1)
            else:
                self.aktif[en].adaylar.append(a)
                self.aktif[en].son_zaman = a.zaman
                kullanilan.add(en)

    def _temizle(self, simdi):
        kalan = []
        for iz in self.aktif:
            if simdi is None or simdi - iz.son_zaman > self.zaman_asimi:
                self.biten.append(iz)
            else:
                kalan.append(iz)
        self.aktif = kalan

    def bitir(self):
        self.biten.extend(self.aktif)
        self.aktif = []
        izler, self.biten = self.biten, []
        return izler


def esle(depo, iz: Iz, ayar: dict):
    """İzi mevcut hasara bağlar. Dönüş: (hasar_id, yeni_mi, aciklama)."""
    lat, lon, bel = iz.konum()
    en_iyi = iz.en_iyi()
    taban, tavan = ayar["taban_yaricap_m"], ayar["en_buyuk_yaricap_m"]
    adaylar = []
    for h in depo.hasarlar():
        d = geo.mesafe_m(lat, lon, h["lat"], h["lon"])
        yaricap = min(tavan, max(taban, 2.0 * math.hypot(bel, h["konum_belirsizlik_m"] or 0)))
        if d > yaricap:
            continue
        imza = json.loads(h["imza"]) if h["imza"] else None
        benzerlik = imza_benzerligi(en_iyi.imza, imza) if imza else 0.5
        sinif_uyum = 1.0 if h["sinif"] == iz.sinif else 0.6  # çatlak zamanla çukura dönüşebilir
        puan = (1 - d / yaricap) * 0.6 + benzerlik * 0.25 + sinif_uyum * 0.15
        adaylar.append((puan, d, benzerlik, h))
    if adaylar:
        puan, d, benzerlik, h = max(adaylar, key=lambda x: x[0])
        if puan >= 0.35:
            return h["id"], False, f"{h['kod']} ile eşleşti ({d:.1f} m, görsel benzerlik {benzerlik:.2f})"
    return None, True, "yakında kayıt yok; yeni hasar"


def kapsama_bul(depo, iz_noktalari, ayar_kamera: dict, haric_ids=()):
    """Araç güzergâhı boyunca kameranın baktığı koridora giren kayıtları döndürür.
    Görüldüyse gözlem, görülmediyse 'kapsandı ama görülmedi' kanıtıdır."""
    menzil = ayar_kamera.get("en_uzak_m", 25.0) * 0.6
    yari_fov = math.radians(ayar_kamera["yatay_fov_derece"]) / 2
    sonuc = {}
    for h in depo.hasarlar(durumlar=("acik", "onarildi_aday", "yeniden_acildi")):
        if h["id"] in haric_ids:
            continue
        for k in iz_noktalari:
            d = geo.mesafe_m(k.lat, k.lon, h["lat"], h["lon"])
            if d < 3.0 or d > menzil or math.isnan(k.yon):
                continue
            aci = math.radians((geo.yon_derece(k.lat, k.lon, h["lat"], h["lon"]) - k.yon + 540) % 360 - 180)
            if abs(aci) < yari_fov * 0.8:
                sonuc[h["id"]] = k.zaman
                break
    return sonuc
