#!/usr/bin/env bash
# RoadPatch tespit modelinin ince ayarı ve ONNX'e aktarımı.
# Ortam: Ubuntu (WSL2) + CUDA'lı PyTorch, tek GPU (RTX 4050 6 GB ile denendi).
#
#   VERI=~/rp/rdd2022 CIKTI=~/rp bash training/egit.sh
#
# Adımlar:
#   1. RDD2022 Japonya + Çekya (YOLO biçimi) -> COCO json, 2 sınıf (catlak, cukur)
#   2. Megvii YOLOX (Apache-2.0) + COCO'da eğitilmiş yolox_nano.pth ile ince ayar
#   3. ONNX (opset 11, kod çözme model içinde değil; detect.py yapıyor)
set -euo pipefail

BURASI="$(cd "$(dirname "$0")" && pwd)"
VERI="${VERI:?RDD2022 YOLO klasörü (Japan/, Czech/)}"
CIKTI="${CIKTI:-$HOME/rp}"
EPOCH="${RP_EPOCH:-40}"
BATCH="${RP_BATCH:-32}"
export RP_WORKERS="${RP_WORKERS:-2}"  # WSL2'de 4 süreçte veri yükleyici takılıyor

mkdir -p "$CIKTI"
cd "$CIKTI"

if [ ! -d YOLOX ]; then
    git clone --depth 1 https://github.com/Megvii-BaseDetection/YOLOX.git
fi
if [ ! -f yolox_nano.pth ]; then
    wget -q https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.pth
fi

if [ ! -f coco/annotations/instances_train2017.json ]; then
    python3 "$BURASI/veri_hazirla.py" --kaynak "$VERI" --ulkeler Japan Czech --cikti coco \
        --test-seti "$BURASI/../test-seti" --test-adet 300
fi

cd YOLOX
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
RP_VERI="$CIKTI/coco" RP_EPOCH="$EPOCH" python3 tools/train.py \
    -f "$BURASI/yolox_roadpatch.py" -d 1 -b "$BATCH" --fp16 -o -c ../yolox_nano.pth

SON="YOLOX_outputs/roadpatch_nano_relu/best_ckpt.pth"
python3 tools/export_onnx.py -f "$BURASI/yolox_roadpatch.py" -c "$SON" \
    --output-name "$CIKTI/roadpatch_nano.onnx" --no-onnxsim -o 11
python3 - "$CIKTI/roadpatch_nano.onnx" <<'EOF'
import sys, onnx
m = onnx.load(sys.argv[1]); onnx.checker.check_model(m)
print("ONNX tamam:", [i.name for i in m.graph.input], [o.name for o in m.graph.output])
EOF
echo "Modeli takımın model/ klasörüne kopyalayın: cp $CIKTI/roadpatch_nano.onnx $BURASI/../model/"
