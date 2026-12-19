"""Kaynak senaryosu: ekip sayısı ve vardiya süresine göre uygulanabilir iş listesi.

1. Müdahale edilecek hasarlar (acil / planla / izle) birbirine yakınlığa göre iş paketlerine kümelenir;
   aynı sokaktaki üç küçük işi üç ayrı ziyaret yerine tek seferde yapmak için.
2. Her paket için tahmini ekip-saat = ulaşım + Σ(sabit iş süresi + alan x m² süresi).
3. Acil işleri içeren paketler önce, sonra risk/saat oranı yüksek olanlar seçilir (açgözlü).
4. Seçilen paketler ekiplere dağıtılır; sığmayanlar nedeniyle listelenir.
"""
import math

from . import geo


def _kumele(isler, yaricap):
    kumeler = []
    for i in sorted(isler, key=lambda x: -x["skor"]):
        en = None
        for k in kumeler:
            if any(geo.mesafe_m(i["lat"], i["lon"], j["lat"], j["lon"]) <= yaricap for j in k):
                en = k
                break
        if en is None:
            kumeler.append([i])
        else:
            en.append(i)
    return kumeler


def _rota(k):
    """Paket içinde en yakın komşu sırası (en yüksek skorlu işten başlar)."""
    kalan = sorted(k, key=lambda x: -x["skor"])
    rota = [kalan.pop(0)]
    while kalan:
        s = rota[-1]
        j = min(range(len(kalan)), key=lambda i: geo.mesafe_m(s["lat"], s["lon"], kalan[i]["lat"], kalan[i]["lon"]))
        rota.append(kalan.pop(j))
    return rota


def planla(kayitlar, ayar, ekip_sayisi=None, vardiya_saat=None):
    """kayitlar: [{id, kod, sinif, lat, lon, alan_m2, skor, eylem}]"""
    ekip = int(ekip_sayisi or ayar["ekip_sayisi"])
    vardiya = float(vardiya_saat or ayar["vardiya_saat"])
    kapasite = ekip * vardiya

    isler = [k for k in kayitlar if k["eylem"] in ("acil", "planla", "izle")]
    dogrulama = [k for k in kayitlar if k["eylem"] == "dogrula"]

    paketler = []
    for n, k in enumerate(_kumele(isler, ayar["kume_yaricap_m"]), start=1):
        rota = _rota(k)
        sure = ayar["ulasim_saat_paket"]
        for i in rota:
            sure += ayar["is_saat"].get(i["sinif"], 1.0) + ayar["is_saat_m2"].get(i["sinif"], 1.0) * (i.get("alan_m2") or 0)
            i["tahmini_saat"] = round(ayar["is_saat"].get(i["sinif"], 1.0)
                                      + ayar["is_saat_m2"].get(i["sinif"], 1.0) * (i.get("alan_m2") or 0), 2)
        risk = sum(i["skor"] for i in rota)
        lat = sum(i["lat"] for i in rota) / len(rota)
        lon = sum(i["lon"] for i in rota) / len(rota)
        paketler.append({
            "paket": f"P{n}", "isler": rota, "saat": round(sure, 2), "risk": round(risk, 1),
            "acil": sum(1 for i in rota if i["eylem"] == "acil"),
            "verim": risk / sure, "lat": lat, "lon": lon,
        })

    paketler.sort(key=lambda p: (-p["acil"], -p["verim"]))
    ekipler = [{"ekip": f"Ekip {i + 1}", "saat": 0.0, "paketler": []} for i in range(ekip)]
    secilen, disarida = [], []
    # Önce acil/planla içeren paketler; yalnızca "izle" işleri olanlar boş kapasite kalırsa eklenir.
    yalniz_izle = lambda p: all(i["eylem"] == "izle" for i in p["isler"])  # noqa: E731
    paketler = [p for p in paketler if not yalniz_izle(p)] + [p for p in paketler if yalniz_izle(p)]
    for p in paketler:
        e = min(ekipler, key=lambda e: e["saat"])
        if yalniz_izle(p) and e["saat"] + p["saat"] > vardiya + 1e-6:
            disarida.append({**p, "neden": "Yalnızca izlenecek işler; kalan kapasite yetmedi"})
            continue
        if yalniz_izle(p):
            p["not"] = "Boş kapasite: önleyici bakım"
        if e["saat"] + p["saat"] <= vardiya + 1e-6:
            e["saat"] += p["saat"]
            e["paketler"].append(p["paket"])
            p["ekip"] = e["ekip"]
            secilen.append(p)
        else:
            bos = max(vardiya - x["saat"] for x in ekipler)
            disarida.append({**p, "neden": f"Kapasite yetmiyor: {p['saat']:.1f} saat gerekli, en boş ekipte {bos:.1f} saat kaldı"})

    toplam_risk = sum(p["risk"] for p in paketler) or 1
    kullanilan = sum(e["saat"] for e in ekipler)
    acil_toplam = sum(p["acil"] for p in paketler)
    acil_karsilanan = sum(p["acil"] for p in secilen)
    for p in secilen + disarida:
        p.pop("verim", None)
    return {
        "ekip_sayisi": ekip, "vardiya_saat": vardiya, "kapasite_saat": kapasite,
        "kullanilan_saat": round(kullanilan, 1),
        "kapsanan_risk_yuzde": round(100 * sum(p["risk"] for p in secilen) / toplam_risk, 1),
        "acil_toplam": acil_toplam, "acil_karsilanan": acil_karsilanan,
        "ekipler": [{**e, "saat": round(e["saat"], 2)} for e in ekipler],
        "secilen": secilen, "disarida": disarida,
        "dogrulama": [{"id": d["id"], "kod": d["kod"], "neden": d.get("neden", "")} for d in dogrulama],
        "uyari": (None if acil_karsilanan == acil_toplam else
                  f"{acil_toplam - acil_karsilanan} acil iş bu kapasiteyle karşılanamıyor; ek ekip ya da mesai gerekli."),
    }
