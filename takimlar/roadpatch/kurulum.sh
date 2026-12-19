#!/usr/bin/env bash
# Kurulum aşamasında (internet açıkken) bir kez çalışır.
# Model ve TIDL artefaktları repoda hazır geldiği için burada derleme yapılmaz; yalnızca ortam
# denetlenir ve panel için demo veri tabanı oluşturulur. Değerlendirme bu dosyaya bağlı değildir.
set -euo pipefail
cd "$(dirname "$0")"

if [ -f /opt/t3-edgeai-env ]; then
    set +u
    # shellcheck disable=SC1091
    source /opt/t3-edgeai-env
    set -u
fi

python3 - <<'EOF'
import importlib, sys
eksik = [m for m in ("numpy", "cv2", "onnxruntime") if importlib.util.find_spec(m) is None]
if eksik:
    sys.exit("eksik Python modülü: " + ", ".join(eksik))
import onnxruntime as ort
print("onnxruntime", ort.__version__, ort.get_available_providers())
EOF

test -f model/roadpatch_nano.onnx || { echo "model/roadpatch_nano.onnx yok" >&2; exit 1; }
if [ -d model/tidl ] && [ -n "$(ls -A model/tidl 2>/dev/null)" ]; then
    echo "TIDL artefaktları bulundu: model/tidl"
else
    echo "uyarı: TIDL artefaktı yok, çıkarım CPU'da yapılacak" >&2
fi

# Panel demosu için SİMÜLASYON veri tabanı (değerlendirmeyi etkilemez)
PYTHONPATH=src python3 -m roadpatch demo-kur > /dev/null || echo "uyarı: demo veri tabanı oluşturulamadı" >&2
echo "kurulum tamam"
