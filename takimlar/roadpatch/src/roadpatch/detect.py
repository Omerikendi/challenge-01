"""YOLOX çıkarımı (ONNX Runtime). Kartta TIDL derlenmiş artefaktlar varsa C7x/MMA'ya offload edilir,
yoksa CPU'da çalışır. Hangisinin kullanıldığı `Tespitci.saglayici` ile raporlanır."""
import os
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Tespit:
    sinif: int
    skor: float
    x1: float
    y1: float
    x2: float
    y2: float


def letterbox(img, boyut):
    h, w = img.shape[:2]
    oran = min(boyut[0] / h, boyut[1] / w)
    yeni = cv2.resize(img, (int(w * oran), int(h * oran)), interpolation=cv2.INTER_LINEAR)
    tuval = np.full((boyut[0], boyut[1], 3), 114, dtype=np.uint8)
    tuval[: yeni.shape[0], : yeni.shape[1]] = yeni
    return tuval, oran


def nms(kutular, skorlar, esik):
    x1, y1, x2, y2 = kutular.T
    alan = (x2 - x1) * (y2 - y1)
    sira = skorlar.argsort()[::-1]
    tut = []
    while sira.size:
        i = sira[0]
        tut.append(i)
        xx1 = np.maximum(x1[i], x1[sira[1:]])
        yy1 = np.maximum(y1[i], y1[sira[1:]])
        xx2 = np.minimum(x2[i], x2[sira[1:]])
        yy2 = np.minimum(y2[i], y2[sira[1:]])
        kes = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        iou = kes / (alan[i] + alan[sira[1:]] - kes + 1e-9)
        sira = sira[1:][iou <= esik]
    return tut


def yolox_coz(cikti, giris):
    """decode_in_inference=False ile dışa aktarılmış ham çıktıyı kutulara çevirir.
    Zaten çözülmüşse (değerler piksel ölçeğindeyse) dokunmaz."""
    if cikti[..., 2:4].max() > 50:  # w,h piksel cinsinden: model içinde çözülmüş
        return cikti
    grids, strides = [], []
    for s in (8, 16, 32):
        hs, ws = giris[0] // s, giris[1] // s
        yv, xv = np.meshgrid(np.arange(hs), np.arange(ws), indexing="ij")
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((hs * ws, 1), s))
    grids = np.concatenate(grids).astype(np.float32)
    strides = np.concatenate(strides).astype(np.float32)
    cikti = cikti.copy()
    cikti[..., :2] = (cikti[..., :2] + grids) * strides
    cikti[..., 2:4] = np.exp(cikti[..., 2:4]) * strides
    return cikti


class Tespitci:
    def __init__(self, onnx_yolu, giris=(416, 416), esik=0.3, nms_esik=0.45,
                 artifacts=None, cpu_zorla=False):
        import onnxruntime as ort

        self.giris = tuple(giris)
        self.esik, self.nms_esik = esik, nms_esik
        so = ort.SessionOptions()
        so.log_severity_level = 3
        mevcut = ort.get_available_providers()
        self.saglayici = "CPUExecutionProvider"
        oturum = None
        if (not cpu_zorla and artifacts and "TIDLExecutionProvider" in mevcut
                and Path(artifacts).is_dir() and any(Path(artifacts).iterdir())):
            secenek = {"artifacts_folder": str(artifacts), "debug_level": 0}
            try:
                oturum = ort.InferenceSession(str(onnx_yolu), sess_options=so,
                                              providers=["TIDLExecutionProvider", "CPUExecutionProvider"],
                                              provider_options=[secenek, {}])
                self.saglayici = "TIDLExecutionProvider"
            except Exception as e:  # artefakt bozuk / SDK uyumsuz: CPU'ya düş
                print(f"[uyari] TIDL oturumu açılamadı, CPU kullanılacak: {e}")
        if oturum is None:
            so.intra_op_num_threads = int(os.environ.get("RP_CPU_IPLIK", os.cpu_count() or 4))
            oturum = ort.InferenceSession(str(onnx_yolu), sess_options=so, providers=["CPUExecutionProvider"])
        self.oturum = oturum
        self.giris_adi = oturum.get_inputs()[0].name

    def __call__(self, img):
        return self.tespit(img)[0]

    def tespit(self, img):
        """BGR görüntü -> (tespit listesi, çıkarım süresi ms)."""
        kutu, oran = letterbox(img, self.giris)
        x = kutu.transpose(2, 0, 1)[None].astype(np.float32)
        t0 = time.perf_counter()
        cikti = self.oturum.run(None, {self.giris_adi: x})[0]
        sure = (time.perf_counter() - t0) * 1000
        cikti = yolox_coz(cikti, self.giris)[0]
        skor = cikti[:, 4:5] * cikti[:, 5:]
        sinif = skor.argmax(1)
        en = skor[np.arange(len(skor)), sinif]
        m = en >= self.esik
        if not m.any():
            return [], sure
        c = cikti[m]
        xyxy = np.stack([c[:, 0] - c[:, 2] / 2, c[:, 1] - c[:, 3] / 2,
                         c[:, 0] + c[:, 2] / 2, c[:, 1] + c[:, 3] / 2], 1) / oran
        sinif, en = sinif[m], en[m]
        sonuc = []
        for k in np.unique(sinif):  # sınıf bazlı NMS
            idx = np.where(sinif == k)[0]
            for i in nms(xyxy[idx], en[idx], self.nms_esik):
                j = idx[i]
                b = xyxy[j]
                sonuc.append(Tespit(int(k), float(en[j]), *map(float, b)))
        h, w = img.shape[:2]
        for t in sonuc:
            t.x1, t.x2 = max(0.0, t.x1), min(float(w), t.x2)
            t.y1, t.y2 = max(0.0, t.y1), min(float(h), t.y2)
        return sonuc, sure


def goruntu_kalitesi(img, kutu=None) -> float:
    """0-1 arası gözlem kalitesi: netlik (Laplacian varyansı) ve pozlama.
    Trend hesabında düşük kaliteli gözlemler dışarıda bırakılır."""
    if kutu is not None:
        x1, y1, x2, y2 = (int(v) for v in kutu)
        pad = 8
        img = img[max(0, y1 - pad): y2 + pad, max(0, x1 - pad): x2 + pad]
    if img.size == 0:
        return 0.0
    gri = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    netlik = cv2.Laplacian(gri, cv2.CV_64F).var()
    netlik_s = min(1.0, netlik / 250.0)
    parlaklik = gri.mean() / 255.0
    pozlama_s = max(0.0, 1.0 - abs(parlaklik - 0.5) / 0.4)
    return round(0.65 * netlik_s + 0.35 * pozlama_s, 3)


def gorsel_imza(img, kutu, boyut=16):
    """Kırpıntının küçük gri tonlu, normalize edilmiş sürümü (tekrar geçişte aynı hasarı tanımak için)."""
    x1, y1, x2, y2 = (int(v) for v in kutu)
    k = img[max(0, y1): max(y1 + 1, y2), max(0, x1): max(x1 + 1, x2)]
    if k.size == 0:
        return None
    g = cv2.cvtColor(k, cv2.COLOR_BGR2GRAY) if k.ndim == 3 else k
    g = cv2.resize(g, (boyut, boyut), interpolation=cv2.INTER_AREA).astype(np.float32)
    g = (g - g.mean()) / (g.std() + 1e-6)
    return [round(float(v), 3) for v in g.ravel()]


def imza_benzerligi(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    a, b = np.asarray(a), np.asarray(b)
    return float(np.clip((a @ b) / len(a), -1, 1) * 0.5 + 0.5)
