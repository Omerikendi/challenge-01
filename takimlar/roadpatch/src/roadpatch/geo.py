"""Konum: NMEA okuma, zaman eşleme ve görüntüden yere izdüşüm.

Kamera hasarı ileride gördüğünde aracın GPS'i hasarın konumu değildir. Düz yol varsayımıyla
(pinhole kamera, bilinen yükseklik ve eğim) piksel -> araç önündeki (ileri, yan) metre dönüşümü
yapılır, sonra aracın yönüyle enlem/boylama çevrilir. Belirsizlik GNSS hatası + mesafeyle büyüyen
izdüşüm hatasıdır.
"""
import bisect
import math
from dataclasses import dataclass

R_DUNYA = 6371000.0


def mesafe_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_DUNYA * math.asin(math.sqrt(a))


def yon_derece(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def kaydir(lat, lon, ileri_m, sag_m, yon) -> tuple:
    """(lat, lon) noktasından yön'e göre ileri ve sağa kaydırılmış nokta."""
    y = math.radians(yon)
    kuzey = ileri_m * math.cos(y) - sag_m * math.sin(y)
    dogu = ileri_m * math.sin(y) + sag_m * math.cos(y)
    dlat = kuzey / R_DUNYA
    dlon = dogu / (R_DUNYA * math.cos(math.radians(lat)))
    return lat + math.degrees(dlat), lon + math.degrees(dlon)


def yerel_xy(lat, lon, lat0, lon0) -> tuple:
    """Küçük alanlar için eşdikdörtgen izdüşüm (metre)."""
    x = math.radians(lon - lon0) * R_DUNYA * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * R_DUNYA
    return x, y


# --- NMEA -----------------------------------------------------------------

@dataclass
class Konum:
    zaman: float
    lat: float
    lon: float
    hiz_ms: float = 0.0
    yon: float = float("nan")
    hdop: float = 1.0


def _nmea_derece(deger, yon):
    if not deger:
        return None
    nokta = deger.index(".")
    derece = float(deger[:nokta - 2]) + float(deger[nokta - 2:]) / 60.0
    return -derece if yon in ("S", "W") else derece


def nmea_oku(satirlar, gun_baslangici=0.0):
    """GPRMC/GNRMC ve GGA satırlarından Konum listesi. Zaman, gün başından saniye + gun_baslangici."""
    konumlar, son_hdop = [], 1.0
    for satir in satirlar:
        satir = satir.strip()
        if not satir.startswith("$"):
            continue
        govde = satir[1:].split("*")[0]
        p = govde.split(",")
        tip = p[0][2:]
        try:
            if tip == "GGA" and len(p) > 8 and p[8]:
                son_hdop = float(p[8])
            elif tip == "RMC" and len(p) > 9 and p[2] == "A":
                hms = p[1]
                sn = int(hms[0:2]) * 3600 + int(hms[2:4]) * 60 + float(hms[4:])
                lat, lon = _nmea_derece(p[3], p[4]), _nmea_derece(p[5], p[6])
                hiz = float(p[7] or 0) * 0.514444
                yon = float(p[8]) if p[8] else float("nan")
                konumlar.append(Konum(gun_baslangici + sn, lat, lon, hiz, yon, son_hdop))
        except (ValueError, IndexError):
            continue
    return konumlar


class Iz:
    """Zamana göre konum ara-değerleme."""

    def __init__(self, konumlar):
        self.k = sorted(konumlar, key=lambda k: k.zaman)
        self.t = [k.zaman for k in self.k]

    def __len__(self):
        return len(self.k)

    def konum(self, zaman) -> Konum:
        if not self.k:
            raise ValueError("boş GNSS izi")
        i = bisect.bisect_left(self.t, zaman)
        if i <= 0:
            return self._yon_ekle(self.k[0], 0)
        if i >= len(self.k):
            return self._yon_ekle(self.k[-1], len(self.k) - 1)
        a, b = self.k[i - 1], self.k[i]
        oran = (zaman - a.zaman) / max(b.zaman - a.zaman, 1e-6)
        yon = b.yon if not math.isnan(b.yon) else yon_derece(a.lat, a.lon, b.lat, b.lon)
        return Konum(zaman, a.lat + (b.lat - a.lat) * oran, a.lon + (b.lon - a.lon) * oran,
                     a.hiz_ms + (b.hiz_ms - a.hiz_ms) * oran, yon, max(a.hdop, b.hdop))

    def _yon_ekle(self, k, i):
        if not math.isnan(k.yon) or len(self.k) < 2:
            return k
        j = min(i + 1, len(self.k) - 1)
        a, b = (self.k[i - 1], self.k[i]) if j == i else (self.k[i], self.k[j])
        return Konum(k.zaman, k.lat, k.lon, k.hiz_ms, yon_derece(a.lat, a.lon, b.lat, b.lon), k.hdop)


# --- Yere izdüşüm -----------------------------------------------------------

class YerIzdusumu:
    def __init__(self, genislik, yukseklik, kamera: dict):
        self.w, self.h = genislik, yukseklik
        self.kam_h = kamera["yukseklik_m"]
        self.egim = math.radians(kamera["egim_derece"])
        self.f = (genislik / 2) / math.tan(math.radians(kamera["yatay_fov_derece"]) / 2)
        self.en_uzak = kamera.get("en_uzak_m", 25.0)
        # alan ölçümü yalnızca yakın bantta ve şerit içinde güvenilir
        self.olcum_uzak = kamera.get("olcum_uzak_m", 12.0)
        self.yan_sinir = kamera.get("serit_yari_genislik_m", 4.0)

    def nokta(self, u, v):
        """Piksel -> (ileri_m, sag_m). Ufkun üstündeyse None."""
        aci = self.egim + math.atan2(v - self.h / 2, self.f)
        if aci <= math.radians(1.0):
            return None
        ileri = self.kam_h / math.tan(aci)
        if ileri > self.en_uzak:
            return None
        isin = math.hypot(ileri, self.kam_h)
        # yan mesafe: ışın uzunluğu ile orantılı (kamera ekseninden sapma)
        sag = (u - self.w / 2) / self.f * isin
        return ileri, sag

    def kutu(self, x1, y1, x2, y2):
        """Kutu -> (merkez ileri, merkez sağ, alan m², uzunluk m, kırpıldı mı).

        Kutu yere izdüşmüyorsa None. Ölçüm bandının (olcum_uzak_m) ötesine ya da
        şerit dışına taşan kısım kırpılır; bu durumda alan alt sınırdır ve
        kırpıldı=True döner (büyüme trendinde düşük kaliteli sayılır).
        """
        alt_sol, alt_sag = self.nokta(x1, y2), self.nokta(x2, y2)
        ust_sol, ust_sag = self.nokta(x1, y1), self.nokta(x2, y1)
        if alt_sol is None or alt_sag is None:
            return None
        if ust_sol is None or ust_sag is None:
            # üst kenar ufka yakın: en uzak mesafeyle kırp
            ust_sol = (self.en_uzak, alt_sol[1] * self.en_uzak / max(alt_sol[0], 0.1))
            ust_sag = (self.en_uzak, alt_sag[1] * self.en_uzak / max(alt_sag[0], 0.1))
        kirpildi = False

        def sinirla(k):
            nonlocal kirpildi
            ileri = min(k[0], max(self.olcum_uzak, alt_sol[0], alt_sag[0]))
            sag = max(-self.yan_sinir, min(self.yan_sinir, k[1]))
            if (ileri, sag) != k:
                kirpildi = True
            return ileri, sag

        koseler = [sinirla(k) for k in (alt_sol, alt_sag, ust_sag, ust_sol)]
        alt_sol, alt_sag, ust_sag, ust_sol = koseler
        alan = 0.0
        for i in range(4):
            a, b = koseler[i], koseler[(i + 1) % 4]
            alan += a[0] * b[1] - b[0] * a[1]
        alan = abs(alan) / 2
        derinlik = (ust_sol[0] + ust_sag[0]) / 2 - (alt_sol[0] + alt_sag[0]) / 2
        genislik = abs(alt_sag[1] - alt_sol[1])
        merkez = ((alt_sol[0] + ust_sol[0]) / 2, (alt_sol[1] + alt_sag[1] + ust_sol[1] + ust_sag[1]) / 4)
        return merkez[0], merkez[1], alan, max(derinlik, genislik), kirpildi

    def belirsizlik(self, ileri_m, hdop=1.0) -> float:
        """Metre cinsinden 1-sigma konum belirsizliği (GNSS + izdüşüm)."""
        gnss = 2.5 * max(hdop, 0.5)
        # eğim hatası ~1 derece varsayımıyla ileri mesafe hatası mesafenin karesiyle büyür
        izdusum = (ileri_m ** 2) * math.radians(1.0) / self.kam_h
        return math.hypot(gnss, izdusum)
