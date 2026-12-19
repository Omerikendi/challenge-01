import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from roadpatch import ayarlar, geo, track  # noqa: E402
from roadpatch.store import Depo  # noqa: E402

AYAR = ayarlar.yukle()
LAT, LON = 39.9, 32.8


def aday(dx=0.0, zaman=0.0, sinif="catlak", bel=1.0):
    lat, lon = geo.kaydir(LAT, LON, dx, 0, 0)
    return track.Aday(zaman, sinif, 0.8, lat, lon, bel, 0.5, 1.0, 8.0, 0.8, (0, 0, 10, 10), [0.1] * 256)


def test_izdusum_yakin_nokta_daha_alt_satirda():
    izd = geo.YerIzdusumu(1280, 720, AYAR["kamera"])
    yakin = izd.nokta(640, 700)
    uzak = izd.nokta(640, 420)
    assert yakin[0] < uzak[0]
    assert izd.nokta(640, 50) is None  # ufkun üstü
    assert izd.belirsizlik(20) > izd.belirsizlik(5)


def test_buyuk_kutu_olcum_bandina_kirpilir():
    izd = geo.YerIzdusumu(1280, 720, AYAR["kamera"])
    kucuk = izd.kutu(600, 600, 680, 660)
    buyuk = izd.kutu(0, 380, 1280, 719)  # neredeyse tüm yol yüzeyi
    assert not kucuk[4]
    assert buyuk[4]
    serit = 2 * AYAR["kamera"]["serit_yari_genislik_m"]
    assert buyuk[2] <= serit * AYAR["kamera"]["olcum_uzak_m"]


def test_kareler_arasi_tek_iz():
    t = track.KareTakipci()
    for i in range(5):
        t.ekle([aday(dx=0.3 * i, zaman=i * 0.5)])
    izler = t.bitir()
    assert len(izler) == 1 and len(izler[0].adaylar) == 5


def test_tekrar_geciste_ayni_kayda_baglanir(tmp_path):
    d = Depo(tmp_path / "t.db")
    hid = d.hasar_ekle("catlak", LAT, LON, 1.5, 0.0, [0.1] * 256)
    z = track.Iz([aday(dx=1.2, zaman=100)])
    bulunan, yeni, _ = track.esle(d, z, AYAR["eslestirme"])
    assert not yeni and bulunan == hid
    uzak = track.Iz([aday(dx=40, zaman=100)])
    _, yeni, _ = track.esle(d, uzak, AYAR["eslestirme"])
    assert yeni


def test_nmea_okuma():
    satirlar = ["$GPGGA,091500.00,3954.1800,N,03248.6000,E,1,08,0.9,900.0,M,36.0,M,,*47",
                "$GPRMC,091500.00,A,3954.1800,N,03248.6000,E,15.5,90.0,201226,,,A*6C",
                "$GPRMC,091501.00,A,3954.1800,N,03248.6060,E,15.5,90.0,201226,,,A*6C"]
    k = geo.nmea_oku(satirlar)
    assert len(k) == 2 and abs(k[0].lat - 39.903) < 1e-3 and k[0].hdop == 0.9
    iz = geo.Iz(k)
    orta = iz.konum(k[0].zaman + 0.5)
    assert k[0].lon < orta.lon < k[1].lon
