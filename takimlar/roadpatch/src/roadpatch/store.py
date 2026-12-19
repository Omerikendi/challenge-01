"""Yerel SQLite deposu.

damage       : kalıcı hasar kaydı (kimlik, sınıf, konum, durum)
observation  : bir geçişte o hasarın tek gözlemi (ölçüm + kalite + görüntü kırpıntısı)
pass_log     : araç geçişleri (hangi güzergâhın ne zaman tarandığı)
coverage     : bir geçişte kamera görüş alanına giren ama hasar görülmeyen kayıtlar
               (onarım / kaybolma kanıtı)
"""
import json
import sqlite3
import time
from pathlib import Path

SEMA = """
CREATE TABLE IF NOT EXISTS pass_log (
    id INTEGER PRIMARY KEY,
    baslangic REAL NOT NULL,
    bitis REAL,
    arac TEXT,
    kaynak TEXT,
    simulasyon INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS damage (
    id INTEGER PRIMARY KEY,
    kod TEXT UNIQUE,
    sinif TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    konum_belirsizlik_m REAL,
    ilk_gorulme REAL,
    son_gorulme REAL,
    durum TEXT DEFAULT 'acik',
    imza TEXT,
    not_ TEXT,
    simulasyon INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observation (
    id INTEGER PRIMARY KEY,
    damage_id INTEGER NOT NULL REFERENCES damage(id),
    pass_id INTEGER REFERENCES pass_log(id),
    zaman REAL NOT NULL,
    lat REAL, lon REAL,
    konum_belirsizlik_m REAL,
    alan_m2 REAL,
    uzunluk_m REAL,
    guven REAL,
    kalite REAL,
    mesafe_m REAL,
    kirpinti TEXT,
    kaynak TEXT
);
CREATE TABLE IF NOT EXISTS coverage (
    id INTEGER PRIMARY KEY,
    damage_id INTEGER NOT NULL REFERENCES damage(id),
    pass_id INTEGER REFERENCES pass_log(id),
    zaman REAL NOT NULL,
    kalite REAL
);
CREATE TABLE IF NOT EXISTS intervention (
    id INTEGER PRIMARY KEY,
    damage_id INTEGER NOT NULL REFERENCES damage(id),
    zaman REAL NOT NULL,
    tur TEXT,
    aciklama TEXT
);
CREATE INDEX IF NOT EXISTS obs_damage ON observation(damage_id, zaman);
CREATE INDEX IF NOT EXISTS cov_damage ON coverage(damage_id, zaman);
"""


class Depo:
    def __init__(self, yol):
        self.yol = Path(yol)
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.yol), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SEMA)

    def kapat(self):
        self.db.commit()
        self.db.close()

    # --- geçiş ---------------------------------------------------------
    def gecis_baslat(self, zaman=None, arac="", kaynak="", simulasyon=False) -> int:
        cur = self.db.execute(
            "INSERT INTO pass_log(baslangic, arac, kaynak, simulasyon) VALUES (?,?,?,?)",
            (zaman or time.time(), arac, kaynak, int(simulasyon)))
        return cur.lastrowid

    def gecis_bitir(self, pass_id, zaman=None):
        self.db.execute("UPDATE pass_log SET bitis=? WHERE id=?", (zaman or time.time(), pass_id))
        self.db.commit()

    # --- hasar ---------------------------------------------------------
    def hasar_ekle(self, sinif, lat, lon, belirsizlik, zaman, imza=None, simulasyon=False) -> int:
        cur = self.db.execute(
            "INSERT INTO damage(sinif, lat, lon, konum_belirsizlik_m, ilk_gorulme, son_gorulme, imza, simulasyon)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (sinif, lat, lon, belirsizlik, zaman, zaman, json.dumps(imza) if imza else None, int(simulasyon)))
        hid = cur.lastrowid
        self.db.execute("UPDATE damage SET kod=? WHERE id=?", (f"RP-{hid:04d}", hid))
        return hid

    def hasar_guncelle(self, hid, **alanlar):
        if "imza" in alanlar and alanlar["imza"] is not None:
            alanlar["imza"] = json.dumps(alanlar["imza"])
        anahtarlar = ", ".join(f"{k}=?" for k in alanlar)
        self.db.execute(f"UPDATE damage SET {anahtarlar} WHERE id=?", (*alanlar.values(), hid))

    def hasarlar(self, durumlar=None):
        q = "SELECT * FROM damage"
        if durumlar:
            q += " WHERE durum IN (%s)" % ",".join("?" * len(durumlar))
            return [dict(r) for r in self.db.execute(q + " ORDER BY id", durumlar)]
        return [dict(r) for r in self.db.execute(q + " ORDER BY id")]

    def hasar(self, hid):
        r = self.db.execute("SELECT * FROM damage WHERE id=?", (hid,)).fetchone()
        return dict(r) if r else None

    # --- gözlem --------------------------------------------------------
    def gozlem_ekle(self, hid, pass_id, zaman, lat, lon, belirsizlik, alan, uzunluk,
                    guven, kalite, mesafe, kirpinti=None, kaynak="") -> int:
        cur = self.db.execute(
            "INSERT INTO observation(damage_id, pass_id, zaman, lat, lon, konum_belirsizlik_m, alan_m2,"
            " uzunluk_m, guven, kalite, mesafe_m, kirpinti, kaynak) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (hid, pass_id, zaman, lat, lon, belirsizlik, alan, uzunluk, guven, kalite, mesafe, kirpinti, kaynak))
        return cur.lastrowid

    def gozlemler(self, hid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM observation WHERE damage_id=? ORDER BY zaman", (hid,))]

    def kapsama_ekle(self, hid, pass_id, zaman, kalite):
        self.db.execute("INSERT INTO coverage(damage_id, pass_id, zaman, kalite) VALUES (?,?,?,?)",
                        (hid, pass_id, zaman, kalite))

    def kapsamalar(self, hid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM coverage WHERE damage_id=? ORDER BY zaman", (hid,))]

    def mudahale_ekle(self, hid, zaman, tur, aciklama=""):
        self.db.execute("INSERT INTO intervention(damage_id, zaman, tur, aciklama) VALUES (?,?,?,?)",
                        (hid, zaman, tur, aciklama))
        self.db.commit()

    def mudahaleler(self, hid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM intervention WHERE damage_id=? ORDER BY zaman", (hid,))]

    def gecisler(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM pass_log ORDER BY baslangic")]

    def simulasyon_var_mi(self) -> bool:
        r = self.db.execute("SELECT COUNT(*) FROM pass_log WHERE simulasyon=1").fetchone()
        return r[0] > 0

    def commit(self):
        self.db.commit()
