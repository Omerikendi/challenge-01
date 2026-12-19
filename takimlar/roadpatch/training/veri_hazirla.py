"""RDD2022 (YOLO biçimi) -> YOLOX'un beklediği COCO json.

Sınıf birleştirme:
  D00, D10, D20 (boyuna, enine, timsah sırtı çatlak) -> 0 catlak
  D40 (çukur)                                         -> 1 cukur
  D43, D44, D50 ve diğerleri                          -> atılır

Kullanım:
  python veri_hazirla.py --kaynak data/rdd2022 --ulkeler Japan Czech --cikti data/coco
  python veri_hazirla.py ... --test-seti ../test-seti --test-adet 300
"""
import argparse
import json
import random
import shutil
from pathlib import Path

import cv2

SINIFLAR = ["catlak", "cukur"]
ESLEME = {0: 0, 1: 0, 2: 0, 3: 1}  # RDD2022 sınıf no -> bizim sınıf no


def etiketleri_oku(yol: Path):
    kutular = []
    if not yol.is_file():
        return kutular
    for satir in yol.read_text().splitlines():
        p = satir.split()
        if len(p) != 5:
            continue
        sinif = int(p[0])
        if sinif not in ESLEME:
            continue
        kutular.append((ESLEME[sinif], *map(float, p[1:])))
    return kutular


def ornekleri_topla(kaynak: Path, ulkeler, bolum):
    for ulke in ulkeler:
        klasor = kaynak / ulke / "images" / bolum
        if not klasor.is_dir():
            continue
        for g in sorted(klasor.iterdir()):
            if g.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            e = kaynak / ulke / "labels" / bolum / (g.stem + ".txt")
            yield ulke, g, etiketleri_oku(e)


def coco_yaz(ornekler, goruntu_dizini: Path, json_yolu: Path):
    goruntu_dizini.mkdir(parents=True, exist_ok=True)
    images, annotations = [], []
    ann_id = 1
    for img_id, (ulke, g, kutular) in enumerate(ornekler, start=1):
        img = cv2.imread(str(g))
        if img is None:
            continue
        h, w = img.shape[:2]
        ad = f"{ulke.lower()}_{g.name}"
        hedef = goruntu_dizini / ad
        if not hedef.exists():
            shutil.copy2(g, hedef)
        images.append({"id": img_id, "file_name": ad, "width": w, "height": h})
        for sinif, xc, yc, bw, bh in kutular:
            x, y = (xc - bw / 2) * w, (yc - bh / 2) * h
            annotations.append({
                "id": ann_id, "image_id": img_id, "category_id": sinif,
                "bbox": [round(x, 1), round(y, 1), round(bw * w, 1), round(bh * h, 1)],
                "area": round(bw * w * bh * h, 1), "iscrowd": 0,
            })
            ann_id += 1
    json_yolu.parent.mkdir(parents=True, exist_ok=True)
    json_yolu.write_text(json.dumps({
        "images": images, "annotations": annotations,
        "categories": [{"id": i, "name": n} for i, n in enumerate(SINIFLAR)],
    }))
    print(f"{json_yolu.name}: {len(images)} görüntü, {len(annotations)} kutu")


def test_seti_yaz(ornekler, hedef: Path, adet: int, tohum: int):
    """Jüri test seti: RDD2022 'test' bölümünden, eğitimde hiç kullanılmayan görüntüler."""
    rnd = random.Random(tohum)
    ornekler = [o for o in ornekler if o[2]]  # en az bir kutusu olanlar
    rnd.shuffle(ornekler)
    secilen = ornekler[:adet]
    (hedef / "goruntuler").mkdir(parents=True, exist_ok=True)
    (hedef / "etiketler").mkdir(parents=True, exist_ok=True)
    (hedef / "siniflar.txt").write_text("\n".join(SINIFLAR) + "\n", encoding="utf-8")
    for ulke, g, kutular in secilen:
        ad = f"{ulke.lower()}_{g.stem}".replace(" ", "_").lower()
        img = cv2.imread(str(g))
        # boyutu küçült; repo şişmesin
        h, w = img.shape[:2]
        if max(h, w) > 640:
            s = 640 / max(h, w)
            img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(hedef / "goruntuler" / f"{ad}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        satirlar = [f"{s} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}" for s, xc, yc, bw, bh in kutular]
        (hedef / "etiketler" / f"{ad}.txt").write_text("\n".join(satirlar) + ("\n" if satirlar else ""))
    print(f"test-seti: {len(secilen)} görüntü")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kaynak", type=Path, required=True)
    ap.add_argument("--ulkeler", nargs="+", default=["Japan", "Czech"])
    ap.add_argument("--cikti", type=Path, default=Path("data/coco"))
    ap.add_argument("--test-seti", type=Path)
    ap.add_argument("--test-adet", type=int, default=300)
    ap.add_argument("--tohum", type=int, default=7)
    a = ap.parse_args()

    egitim = list(ornekleri_topla(a.kaynak, a.ulkeler, "train"))
    dogrulama = list(ornekleri_topla(a.kaynak, a.ulkeler, "val"))
    coco_yaz(egitim, a.cikti / "train2017", a.cikti / "annotations" / "instances_train2017.json")
    coco_yaz(dogrulama, a.cikti / "val2017", a.cikti / "annotations" / "instances_val2017.json")

    if a.test_seti:
        test = list(ornekleri_topla(a.kaynak, a.ulkeler, "test"))
        test_seti_yaz(test, a.test_seti, a.test_adet, a.tohum)


if __name__ == "__main__":
    main()
