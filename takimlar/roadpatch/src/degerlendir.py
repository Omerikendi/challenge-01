"""test-seti/ üzerinde tespit başarımı: mAP@0.5 (VOC tarzı, tüm noktalı AP), sınıf bazlı AP/recall, FPS, gecikme.

python3 src/degerlendir.py --test-seti test-seti --sonuc cikti/sonuc.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from roadpatch import ayarlar  # noqa: E402
from roadpatch.detect import Tespitci  # noqa: E402


def etiket_oku(yol, w, h):
    kutular = []
    if yol.is_file():
        for s in yol.read_text().splitlines():
            p = s.split()
            if len(p) == 5:
                c, xc, yc, bw, bh = int(p[0]), *map(float, p[1:])
                kutular.append((c, (xc - bw / 2) * w, (yc - bh / 2) * h, (xc + bw / 2) * w, (yc + bh / 2) * h))
    return kutular


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    k = max(0, x2 - x1) * max(0, y2 - y1)
    return k / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - k + 1e-9)


def ap_hesapla(tespitler, gercek_sayi):
    """tespitler: [(skor, dogru_mu)] -> (AP, recall)"""
    if gercek_sayi == 0:
        return float("nan"), float("nan")
    tespitler.sort(key=lambda x: -x[0])
    tp = np.cumsum([1 if d else 0 for _, d in tespitler]) if tespitler else np.array([0])
    fp = np.cumsum([0 if d else 1 for _, d in tespitler]) if tespitler else np.array([0])
    rec = tp / gercek_sayi
    prec = tp / np.maximum(tp + fp, 1e-9)
    mrec = np.concatenate(([0.0], rec, [1.0]))
    mpre = np.concatenate(([0.0], prec, [0.0]))
    for i in range(len(mpre) - 2, -1, -1):
        mpre[i] = max(mpre[i], mpre[i + 1])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1])), float(rec[-1]) if len(rec) else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-seti", required=True, type=Path)
    ap.add_argument("--sonuc", required=True, type=Path)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--isinma", type=int, default=5)
    a = ap.parse_args()

    ayar = ayarlar.yukle()
    m = ayar["model"]
    siniflar = [s.strip() for s in (a.test_seti / "siniflar.txt").read_text(encoding="utf-8").splitlines() if s.strip()]
    # degerlendirmede düşük eşik: AP tüm hassasiyet-geri çağırma eğrisini kapsamalı
    det = Tespitci(ayarlar.takim_yolu(m["onnx"]), m["giris"], esik=0.01, nms_esik=m["nms"],
                   artifacts=ayarlar.takim_yolu(m["artifacts"]), cpu_zorla=a.cpu)
    print(f"sağlayıcı: {det.saglayici}", flush=True)

    goruntuler = sorted(p for p in (a.test_seti / "goruntuler").iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    sinif_tespit = {i: [] for i in range(len(siniflar))}
    sinif_gercek = {i: 0 for i in range(len(siniflar))}
    sureler, uctan_uca = [], []

    if goruntuler:  # ısınma: ilk çağrılar TIDL/ORT başlatma süresini içerir
        img = cv2.imread(str(goruntuler[0]))
        for _ in range(a.isinma):
            det.tespit(img)

    for g in goruntuler:
        img = cv2.imread(str(g))
        h, w = img.shape[:2]
        gercek = etiket_oku(a.test_seti / "etiketler" / (g.stem + ".txt"), w, h)
        t0 = time.perf_counter()
        tespit, sure = det.tespit(img)
        uctan_uca.append((time.perf_counter() - t0) * 1000)
        sureler.append(sure)
        for c in sinif_gercek:
            gc = [b for b in gercek if b[0] == c]
            sinif_gercek[c] += len(gc)
            kullanildi = [False] * len(gc)
            for t in sorted((t for t in tespit if t.sinif == c), key=lambda t: -t.skor):
                en, en_i = 0.0, -1
                for i, b in enumerate(gc):
                    v = iou((t.x1, t.y1, t.x2, t.y2), b[1:])
                    if v > en:
                        en, en_i = v, i
                dogru = en >= 0.5 and not kullanildi[en_i]
                if dogru:
                    kullanildi[en_i] = True
                sinif_tespit[c].append((t.skor, dogru))

    ek = {}
    aplar = []
    for c, ad in enumerate(siniflar):
        ap_c, rec_c = ap_hesapla(sinif_tespit[c], sinif_gercek[c])
        if not np.isnan(ap_c):
            aplar.append(ap_c)
            ek[f"AP50_{ad}"] = round(ap_c, 4)
            ek[f"recall_{ad}"] = round(rec_c, 4)
    map50 = float(np.mean(aplar)) if aplar else 0.0
    ort = float(np.mean(uctan_uca)) if uctan_uca else 0.0
    ek["model_cikarim_ort_ms"] = round(float(np.mean(sureler)), 2) if sureler else 0.0
    ek["tidl"] = 1.0 if det.saglayici == "TIDLExecutionProvider" else 0.0
    sonuc = {
        "metrik_adi": "mAP@0.5",
        "metrik_degeri": round(map50, 4),
        "fps": round(1000.0 / ort, 2) if ort else 0.0,
        "gecikme_ort_ms": round(ort, 2),
        "gecikme_p95_ms": round(float(np.percentile(uctan_uca, 95)), 2) if uctan_uca else 0.0,
        "ornek_sayisi": len(goruntuler),
        "ek_metrikler": ek,
    }
    a.sonuc.parent.mkdir(parents=True, exist_ok=True)
    a.sonuc.write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(sonuc, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
