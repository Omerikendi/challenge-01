"""Yerel panel sunucusu (yalnızca standart kütüphane). Kartta internet olmadan çalışır.

GET  /api/ozet                  sayaçlar, simülasyon bayrağı
GET  /api/oncelik               öncelik listesi (hasar + büyüme + karar)
GET  /api/hasar/<id>            tek hasar: gözlem geçmişi, büyüme analizi, karar
GET  /api/plan?ekip=2&saat=8    kaynak senaryosu
GET  /api/baglam                yol ve hassas nokta GeoJSON
POST /api/mudahale              {"id":..,"tur":"onarim"|"inceleme","aciklama":".."}
GET  /kirpinti/<dosya>          gözlem kırpıntıları
"""
import json
import mimetypes
import threading
import time
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..growth import DURUM_ADI
from ..priority import EYLEM_ADI

STATIK = Path(__file__).parent / "static"
TR = timezone(timedelta(hours=3))


def _tarih(t):
    return datetime.fromtimestamp(t, TR).strftime("%d.%m.%Y %H:%M") if t else None


def _kayit(s):
    h, g, k = s["hasar"], s["buyume"], s["karar"]
    return {
        "sira": s["sira"], "id": h["id"], "kod": h["kod"], "sinif": h["sinif"], "lat": h["lat"], "lon": h["lon"],
        "durum": g["durum"], "durum_adi": DURUM_ADI.get(g["durum"], g["durum"]),
        "skor": k["skor"], "eylem": k["eylem"], "eylem_adi": EYLEM_ADI[k["eylem"]], "kural": k["kural"],
        "gerekce": k["gerekce"], "ozet": k["ozet"], "katkilar": k["katkilar"],
        "alan_m2": g.get("son_alan_m2") or next((o["alan_m2"] for o in reversed(g["zaman_cizelgesi"]) if o["alan_m2"]), None),
        "egim_yuzde_gun": g.get("egim_yuzde_gun"), "kritik_kalan_gun": g.get("kritik_kalan_gun"),
        "yakinda_kritik": g.get("yakinda_kritik"), "eksik": g.get("eksik"),
        "gozlem": g["toplam_gozlem"], "nitelikli": g["nitelikli_gozlem"],
        "son_gozlem": _tarih(g.get("son_gozlem")), "simulasyon": bool(h["simulasyon"]),
        "yol": (k["yol"] or {}).get("ad"), "not": h.get("not_"),
    }


class Uygulama:
    def __init__(self, sistem):
        self.sistem = sistem
        self.kilit = threading.Lock()

    def ozet(self):
        liste = self.sistem.degerlendir()
        say = lambda f: sum(1 for s in liste if f(s))  # noqa: E731
        return {
            "simulasyon": self.sistem.depo.simulasyon_var_mi(),
            "bugun": _tarih(self.sistem.simdi()),
            "toplam": len(liste),
            "acil": say(lambda s: s["karar"]["eylem"] == "acil"),
            "planla": say(lambda s: s["karar"]["eylem"] == "planla"),
            "dogrula": say(lambda s: s["karar"]["eylem"] == "dogrula"),
            "buyuyen": say(lambda s: s["buyume"]["durum"] == "buyuyor"),
            "yakinda_kritik": say(lambda s: s["buyume"].get("yakinda_kritik")),
            "gozlem_yetersiz": say(lambda s: s["buyume"]["durum"] == "gozlem_yetersiz"),
            "kapandi": say(lambda s: s["karar"]["eylem"] == "kapandi"),
            "gecis": len(self.sistem.depo.gecisler()),
            "agirlik": self.sistem.ayar["oncelik"]["agirlik"],
        }

    def oncelik(self):
        return [_kayit(s) for s in self.sistem.degerlendir()]

    def hasar(self, hid):
        for s in self.sistem.degerlendir():
            if s["hasar"]["id"] == hid:
                k = _kayit(s)
                g = dict(s["buyume"])
                for o in g["zaman_cizelgesi"]:
                    o["tarih"] = _tarih(o["zaman"])
                if g.get("projeksiyon"):
                    for p in g["projeksiyon"]:
                        p["tarih"] = _tarih(p["zaman"])
                k["buyume"] = g
                k["hassas"] = s["karar"]["hassas"]
                k["mudahaleler"] = [{**m, "tarih": _tarih(m["zaman"])} for m in self.sistem.depo.mudahaleler(hid)]
                k["kapsamalar"] = [{**c, "tarih": _tarih(c["zaman"])} for c in self.sistem.depo.kapsamalar(hid)]
                k["onarim_tarihi"] = _tarih(g.get("onarim_zamani"))
                return k
        return None

    def plan(self, ekip, saat):
        p = self.sistem.plan(ekip, saat)
        return p


def sunucu(sistem, host="0.0.0.0", port=8080):
    uyg = Uygulama(sistem)

    class Isleyici(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, veri, kod=200):
            govde = json.dumps(veri, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(govde)

        def _dosya(self, yol: Path):
            if not yol.is_file():
                self.send_error(404)
                return
            veri = yol.read_bytes()
            self.send_response(200)
            tip = mimetypes.guess_type(yol.name)[0] or "application/octet-stream"
            if tip.startswith("text/") or tip.endswith("javascript"):
                tip += "; charset=utf-8"
            self.send_header("Content-Type", tip)
            self.send_header("Content-Length", str(len(veri)))
            self.end_headers()
            self.wfile.write(veri)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            yol = u.path
            with uyg.kilit:
                if yol == "/api/ozet":
                    return self._json(uyg.ozet())
                if yol == "/api/oncelik":
                    return self._json(uyg.oncelik())
                if yol.startswith("/api/hasar/"):
                    v = uyg.hasar(int(yol.rsplit("/", 1)[1]))
                    return self._json(v) if v else self._json({"hata": "bulunamadı"}, 404)
                if yol == "/api/plan":
                    ekip = int(q.get("ekip", [sistem.ayar["planlama"]["ekip_sayisi"]])[0])
                    saat = float(q.get("saat", [sistem.ayar["planlama"]["vardiya_saat"]])[0])
                    return self._json(uyg.plan(max(1, min(ekip, 20)), max(1.0, min(saat, 24.0))))
                if yol == "/api/baglam":
                    p = Path(sistem.baglam_yolu) if sistem.baglam_yolu else None
                    return self._json(json.loads(p.read_text(encoding="utf-8")) if p and p.is_file() else {"features": []})
            if yol.startswith("/kirpinti/"):
                ad = Path(yol).name
                return self._dosya(sistem.kirpinti_dizini / ad)
            ad = "index.html" if yol in ("/", "") else yol.lstrip("/")
            hedef = (STATIK / ad).resolve()
            if STATIK.resolve() not in hedef.parents and hedef != STATIK.resolve():
                return self.send_error(403)
            return self._dosya(hedef)

        def do_POST(self):
            u = urlparse(self.path)
            if u.path != "/api/mudahale":
                return self.send_error(404)
            n = int(self.headers.get("Content-Length", 0))
            try:
                veri = json.loads(self.rfile.read(n) or b"{}")
                hid = int(veri["id"])
            except (ValueError, KeyError):
                return self._json({"hata": "geçersiz istek"}, 400)
            tur = veri.get("tur", "onarim")
            if tur not in ("onarim", "inceleme", "ertele"):
                return self._json({"hata": "geçersiz tür"}, 400)
            with uyg.kilit:
                sistem.mudahale(hid, tur, str(veri.get("aciklama", ""))[:300])
                return self._json({"tamam": True, "hasar": uyg.hasar(hid)})

    srv = ThreadingHTTPServer((host, port), Isleyici)
    print(f"RoadPatch paneli: http://{'localhost' if host in ('0.0.0.0', '') else host}:{port}")
    return srv
