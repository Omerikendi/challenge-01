"""Hasar gelişimi: aynı hasarın farklı tarihli gözlemlerinden büyüme eğilimi ve kısa vadeli tahmin.

İlkeler
  * Kalitesi eşiğin altındaki gözlemler (bulanık, karanlık, çok uzak) trende katılmaz, ama
    zaman çizelgesinde gösterilir.
  * Yeterli nitelikli gözlem ve zaman aralığı yoksa tahmin YAPILMAZ; neyin eksik olduğu söylenir.
  * Eğim, aykırı ölçümlere dayanıklı olsun diye kalite ağırlıklı Theil-Sen ile hesaplanır.
  * Onarım kaydından sonraki gözlemler yeni bir seri başlatır ("yeniden açıldı").
"""
import math

GUN = 86400.0

DURUM_ADI = {
    "buyuyor": "Büyüyor",
    "sabit": "Sabit",
    "kuculuyor": "Küçülüyor / ölçüm farkı",
    "gozlem_yetersiz": "Gözlem yetersiz",
    "onarildi": "Onarıldı",
    "gorulmedi": "Son geçişlerde görülmedi",
    "yeniden_acildi": "Onarım sonrası yeniden açıldı",
}


def _agirlikli_yuzdelik(degerler, agirliklar, p):
    cift = sorted(zip(degerler, agirliklar))
    toplam = sum(a for _, a in cift)
    hedef, birikim = p * toplam, 0.0
    for d, a in cift:
        birikim += a
        if birikim >= hedef:
            return d
    return cift[-1][0]


def theil_sen(t, y, w):
    """Ağırlıklı Theil-Sen: (eğim, alt, üst, kesişim). t gün, y değer."""
    egimler, agirlik = [], []
    for i in range(len(t)):
        for j in range(i + 1, len(t)):
            dt = t[j] - t[i]
            if abs(dt) < 0.5:  # aynı gün içindeki gözlemler eğim üretmez
                continue
            egimler.append((y[j] - y[i]) / dt)
            agirlik.append(w[i] * w[j] * min(dt, 30.0))
    if not egimler:
        return None
    m = _agirlikli_yuzdelik(egimler, agirlik, 0.5)
    alt = _agirlikli_yuzdelik(egimler, agirlik, 0.16)
    ust = _agirlikli_yuzdelik(egimler, agirlik, 0.84)
    kesisimler = [yi - m * ti for ti, yi in zip(t, y)]
    b = _agirlikli_yuzdelik(kesisimler, w, 0.5)
    return m, alt, ust, b


def analiz(hasar: dict, gozlemler: list, kapsamalar: list, mudahaleler: list, ayar: dict, simdi: float) -> dict:
    sinif = hasar["sinif"]
    kalite_esigi = ayar["kalite_esigi"]
    onarimlar = [m["zaman"] for m in mudahaleler if m["tur"] == "onarim"]
    son_onarim = max(onarimlar) if onarimlar else None

    seri_baslangici = son_onarim or 0
    seri = [g for g in gozlemler if g["zaman"] > seri_baslangici]
    onceki = [g for g in gozlemler if g["zaman"] <= seri_baslangici]

    zaman_cizelgesi = [{
        "zaman": g["zaman"], "alan_m2": g["alan_m2"], "uzunluk_m": g["uzunluk_m"],
        "kalite": g["kalite"], "guven": g["guven"], "kirpinti": g["kirpinti"],
        "kullanildi": g["zaman"] > seri_baslangici and (g["kalite"] or 0) >= kalite_esigi,
        "kaynak": g.get("kaynak", ""),
    } for g in gozlemler]

    sonuc = {
        "sinif": sinif, "zaman_cizelgesi": zaman_cizelgesi,
        "toplam_gozlem": len(gozlemler), "nitelikli_gozlem": 0,
        "tahmin_var": False, "eksik": None, "egim_m2_gun": None, "egim_yuzde_gun": None,
        "egim_aralik_yuzde_gun": None, "ilk_alan_m2": None, "son_alan_m2": None,
        "degisim_yuzde": None, "gun_araligi": 0.0, "kritik_alan_m2": ayar["kritik_alan_m2"].get(sinif),
        "kritik_kalan_gun": None, "yakinda_kritik": False, "onarim_zamani": son_onarim,
        "son_gozlem": gozlemler[-1]["zaman"] if gozlemler else None,
    }

    # Onarım sonrası durum
    if son_onarim and not seri:
        sonuc["durum"] = "onarildi"
        sonuc["aciklama"] = "Onarım kaydı var; sonrasında hasar tekrar görülmedi."
        bos = [k for k in kapsamalar if k["zaman"] > son_onarim and (k["kalite"] or 0) >= kalite_esigi]
        if bos:
            sonuc["aciklama"] += f" Onarımdan sonra {len(bos)} geçişte temiz görüldü."
        return sonuc

    # Son gözlemden sonra kamera bakmış ama hasarı görmemişse
    son = seri[-1]["zaman"] if seri else None
    bos_gecis = [k for k in kapsamalar if son and k["zaman"] > son and (k["kalite"] or 0) >= kalite_esigi]

    nitelikli = [g for g in seri if (g["kalite"] or 0) >= kalite_esigi and g["alan_m2"]]
    sonuc["nitelikli_gozlem"] = len(nitelikli)
    if nitelikli:
        sonuc["ilk_alan_m2"] = round(nitelikli[0]["alan_m2"], 3)
        sonuc["son_alan_m2"] = round(nitelikli[-1]["alan_m2"], 3)
        sonuc["gun_araligi"] = round((nitelikli[-1]["zaman"] - nitelikli[0]["zaman"]) / GUN, 1)

    if len(bos_gecis) >= 2:
        sonuc["durum"] = "gorulmedi"
        sonuc["aciklama"] = (f"Son gözlemden sonra {len(bos_gecis)} geçişte görüş alanına girdi ama tespit edilmedi. "
                             "Onarılmış olabilir; ekip onayı ya da yakın çekim gerekli.")
        return sonuc

    eksikler = []
    if len(nitelikli) < ayar["en_az_gozlem"]:
        eksikler.append(f"{len(nitelikli)} nitelikli gözlem var, en az {ayar['en_az_gozlem']} gerekli")
    if sonuc["gun_araligi"] < ayar["en_az_gun"]:
        eksikler.append(f"gözlemler {sonuc['gun_araligi']:g} güne yayılıyor, en az {ayar['en_az_gun']} gün gerekli")
    dusuk = len(seri) - len(nitelikli)
    if dusuk:
        eksikler.append(f"{dusuk} gözlem düşük kalite nedeniyle dışarıda")

    if len(nitelikli) < ayar["en_az_gozlem"] or sonuc["gun_araligi"] < ayar["en_az_gun"]:
        sonuc["durum"] = "yeniden_acildi" if son_onarim else "gozlem_yetersiz"
        sonuc["eksik"] = "; ".join(eksikler)
        sonuc["aciklama"] = "Büyüme tahmini yapılmadı: " + sonuc["eksik"] + "."
        if son_onarim:
            sonuc["aciklama"] = "Onarımdan sonra hasar tekrar görüldü. " + sonuc["aciklama"]
        return sonuc

    t0 = nitelikli[0]["zaman"]
    t = [(g["zaman"] - t0) / GUN for g in nitelikli]
    y = [g["alan_m2"] for g in nitelikli]
    w = [max(0.05, g["kalite"]) * max(0.05, g["guven"] or 0.5) for g in nitelikli]
    ts = theil_sen(t, y, w)
    egim, alt, ust, kes = ts
    taban = max(sorted(y)[len(y) // 2], 1e-3)  # medyan alan
    yuzde, alt_y, ust_y = egim / taban * 100, alt / taban * 100, ust / taban * 100

    sonuc.update({
        "tahmin_var": True,
        "egim_m2_gun": round(egim, 5),
        "egim_yuzde_gun": round(yuzde, 2),
        "egim_aralik_yuzde_gun": [round(alt_y, 2), round(ust_y, 2)],
        "degisim_yuzde": round((y[-1] - y[0]) / max(y[0], 1e-3) * 100, 1),
        "model": {"t0": t0, "egim_m2_gun": egim, "kesisim_m2": kes},
    })

    if yuzde >= ayar["buyuyor_esigi_yuzde_gun"] and alt_y > 0:
        durum = "buyuyor"
    elif yuzde <= ayar["kuculuyor_esigi_yuzde_gun"] and ust_y < 0:
        durum = "kuculuyor"
    else:
        durum = "sabit"
    if son_onarim:
        durum = "yeniden_acildi" if durum != "buyuyor" else "buyuyor"
        sonuc["yeniden_acildi"] = True
    sonuc["durum"] = durum

    kritik = sonuc["kritik_alan_m2"]
    simdiki_tahmin = kes + egim * ((simdi - t0) / GUN)
    if kritik:
        if y[-1] >= kritik:
            sonuc["kritik_kalan_gun"] = 0
        elif egim > 0:
            kalan = (kritik - max(simdiki_tahmin, y[-1])) / egim
            sonuc["kritik_kalan_gun"] = max(0, round(kalan))
        sonuc["yakinda_kritik"] = (sonuc["kritik_kalan_gun"] is not None
                                   and sonuc["kritik_kalan_gun"] <= ayar["ufuk_gun"])

    parcalar = [f"{len(nitelikli)} nitelikli gözlem, {sonuc['gun_araligi']:g} gün"]
    if durum == "buyuyor":
        parcalar.append(f"alan günde ~%{yuzde:.1f} artıyor (aralık %{alt_y:.1f}–%{ust_y:.1f})")
        if sonuc["kritik_kalan_gun"] == 0:
            parcalar.append("kritik alan eşiği aşıldı")
        elif sonuc["kritik_kalan_gun"] is not None:
            parcalar.append(f"bu hızla ~{sonuc['kritik_kalan_gun']} gün içinde kritik eşik ({kritik} m²)")
    elif durum == "sabit":
        parcalar.append("anlamlı bir değişim yok")
    elif durum == "kuculuyor":
        parcalar.append("ölçülen alan azalıyor; geçici onarım ya da çekim farkı olabilir")
    if bos_gecis:
        parcalar.append("son geçişte görülmedi, takipte")
    sonuc["aciklama"] = "; ".join(parcalar) + "."
    sonuc["projeksiyon"] = _projeksiyon(t0, egim, kes, nitelikli[-1]["zaman"], ayar["ufuk_gun"]) if durum == "buyuyor" else None
    return sonuc


def _projeksiyon(t0, egim, kes, son, ufuk):
    noktalar = []
    for g in (0, ufuk / 4, ufuk / 2, ufuk):
        z = son + g * GUN
        noktalar.append({"zaman": z, "alan_m2": round(max(0.0, kes + egim * (z - t0) / GUN), 3)})
    return noktalar


def buyume_puani(g: dict) -> tuple:
    """0-1 büyüme bileşeni ve gerekçesi (öncelik skorunda kullanılır)."""
    d = g["durum"]
    if d == "buyuyor":
        y = g["egim_yuzde_gun"] or 0
        p = min(1.0, 0.45 + y / 4.0)
        if g.get("yakinda_kritik"):
            p = min(1.0, p + 0.2)
        metin = f"Alan {g['gun_araligi']:g} günde %{g['degisim_yuzde']:.0f} büyüdü"
        if g.get("kritik_kalan_gun") == 0:
            metin += ", kritik eşik aşıldı"
        elif g.get("kritik_kalan_gun") is not None:
            metin += f", ~{g['kritik_kalan_gun']} günde kritik"
        return p, metin
    if d == "yeniden_acildi":
        return 0.7, "Onarımdan sonra yeniden açıldı"
    if d == "sabit":
        return 0.15, "Son gözlemlerde değişim yok"
    if d == "kuculuyor":
        return 0.05, "Ölçülen alan azalıyor"
    if d == "gozlem_yetersiz":
        return 0.25, "Büyüme bilinmiyor (gözlem yetersiz)"
    return 0.0, DURUM_ADI.get(d, d)
