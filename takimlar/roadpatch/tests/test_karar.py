import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from roadpatch import ayarlar, demo, growth, planner, priority  # noqa: E402
from roadpatch.growth import GUN  # noqa: E402
from roadpatch.pipeline import Sistem  # noqa: E402

AYAR = ayarlar.yukle()
T0 = 1_790_000_000.0


def gozlem(gun, alan, kalite=0.8, guven=0.8):
    return {"zaman": T0 + gun * GUN, "alan_m2": alan, "uzunluk_m": 1.0, "kalite": kalite,
            "guven": guven, "kirpinti": None}


def analiz(gozlemler, kapsama=(), mudahale=(), sinif="catlak", simdi_gun=45):
    return growth.analiz({"sinif": sinif}, gozlemler, list(kapsama), list(mudahale), AYAR["buyume"],
                         T0 + simdi_gun * GUN)


def test_buyuyen_catlak_tahmin_uretir():
    g = analiz([gozlem(0, 0.6), gozlem(10, 0.75), gozlem(21, 0.9), gozlem(32, 1.1)])
    assert g["durum"] == "buyuyor"
    assert g["tahmin_var"]
    assert g["egim_yuzde_gun"] > 0.5
    assert g["kritik_kalan_gun"] is not None and g["kritik_kalan_gun"] < 60


def test_sabit_hasar():
    g = analiz([gozlem(0, 0.42), gozlem(10, 0.43), gozlem(20, 0.41), gozlem(30, 0.42)])
    assert g["durum"] == "sabit"


def test_az_gozlemde_tahmin_yok_ve_neden_soylenir():
    g = analiz([gozlem(0, 0.3), gozlem(12, 0.5)])
    assert g["durum"] == "gozlem_yetersiz"
    assert not g["tahmin_var"]
    assert "en az 3" in g["eksik"]


def test_kisa_aralikta_tahmin_yok():
    g = analiz([gozlem(0, 0.3), gozlem(1, 0.35), gozlem(2, 0.4)])
    assert g["durum"] == "gozlem_yetersiz"
    assert "gün" in g["eksik"]


def test_dusuk_kalite_trende_girmez():
    g = analiz([gozlem(0, 0.3, kalite=0.2), gozlem(10, 0.9, kalite=0.25), gozlem(20, 0.4), gozlem(30, 0.42)])
    assert g["nitelikli_gozlem"] == 2
    assert g["durum"] == "gozlem_yetersiz"
    assert "düşük kalite" in g["eksik"]


def test_aykiri_olcume_dayanikli():
    # 4. gözlem ölçüm hatası (çok büyük); Theil-Sen bunu trend sanmamalı
    g = analiz([gozlem(0, 0.4), gozlem(10, 0.41), gozlem(20, 0.4), gozlem(25, 1.6), gozlem(30, 0.41)])
    assert g["durum"] == "sabit"


def test_onarim_sonrasi_temiz_gecis_kapanir():
    g = analiz([gozlem(0, 0.2), gozlem(10, 0.22)],
               kapsama=[{"zaman": T0 + 25 * GUN, "kalite": 0.8}, {"zaman": T0 + 35 * GUN, "kalite": 0.8}],
               mudahale=[{"zaman": T0 + 15 * GUN, "tur": "onarim"}], sinif="cukur")
    assert g["durum"] == "onarildi"


def test_onarim_sonrasi_yeniden_acilir():
    g = analiz([gozlem(0, 0.3), gozlem(10, 0.35), gozlem(30, 0.2)],
               mudahale=[{"zaman": T0 + 20 * GUN, "tur": "onarim"}])
    assert g["durum"] == "yeniden_acildi"


def test_iki_bos_geciste_gorulmedi():
    g = analiz([gozlem(0, 0.3)], kapsama=[{"zaman": T0 + 10 * GUN, "kalite": 0.8},
                                         {"zaman": T0 + 20 * GUN, "kalite": 0.8}])
    assert g["durum"] == "gorulmedi"


@pytest.fixture()
def sistem(tmp_path):
    baglam = demo.baglam_yaz(tmp_path / "baglam.geojson")
    s = Sistem(AYAR, tmp_path / "rp.db", baglam)
    demo.kur(s)
    return s


def _bul(liste, kod):
    return next(x for x in liste if x["hasar"]["kod"] == kod)


def test_buyume_onceligi_artirir(sistem):
    """Aynı yerde, aynı bağlamda: büyüyen çatlak sabit olandan önde olmalı."""
    baglam = sistem.baglam
    h = {"sinif": "catlak", "lat": demo._nokta(35, 2)[0], "lon": demo._nokta(35, 2)[1], "konum_belirsizlik_m": 1.5}
    simdi = T0 + 45 * GUN
    buyuyen = analiz([gozlem(0, 0.6), gozlem(10, 0.75), gozlem(21, 0.9), gozlem(32, 1.1)])
    sabit = analiz([gozlem(0, 1.1), gozlem(10, 1.1), gozlem(21, 1.1), gozlem(32, 1.1)])
    k1 = priority.degerlendir(h, buyuyen, baglam, AYAR["oncelik"], simdi)
    k2 = priority.degerlendir(h, sabit, baglam, AYAR["oncelik"], simdi)
    assert k1["skor"] > k2["skor"]
    assert any("büyüdü" in g for g in k1["gerekce"])


def test_demo_senaryosu_sirasi(sistem):
    liste = sistem.degerlendir()
    ust = [x["hasar"]["kod"] for x in liste[:4]]
    assert "RP-0001" in ust  # okul önündeki büyüyen çatlak
    assert _bul(liste, "RP-0002")["karar"]["eylem"] == "acil"  # yaya geçidindeki çukur
    assert _bul(liste, "RP-0002")["karar"]["kural"]
    assert _bul(liste, "RP-0004")["buyume"]["durum"] == "gozlem_yetersiz"
    assert _bul(liste, "RP-0006")["karar"]["eylem"] == "kapandi"
    assert _bul(liste, "RP-0008")["karar"]["eylem"] == "dogrula"
    assert _bul(liste, "RP-0010")["karar"]["eylem"] == "dogrula"
    for x in liste:  # her kararın okunabilir bir gerekçesi var
        assert x["karar"]["ozet"]


def test_planlama_kapasiteyi_asmaz(sistem):
    for ekip in (1, 2, 3):
        p = sistem.plan(ekip=ekip, saat=4)
        for e in p["ekipler"]:
            assert e["saat"] <= 4 + 1e-6
    p = sistem.plan(ekip=1, saat=2)
    assert p["uyari"]  # acil işler sığmıyorsa söylenmeli
    assert p["disarida"] and all(d["neden"] for d in p["disarida"])


def test_onarim_isareti_kaydi_kapatir(sistem):
    hid = _bul(sistem.degerlendir(), "RP-0001")["hasar"]["id"]
    sistem.mudahale(hid, "onarim", "test")
    x = _bul(sistem.degerlendir(), "RP-0001")
    assert x["karar"]["eylem"] == "kapandi"
