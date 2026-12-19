#!/usr/bin/env bash
# RoadPatch tespit modelini test-seti/ ile çalıştırıp $CIKTI_DIZINI/sonuc.json yazar.
# olcum/calistir.py bu betiği TAKIM_DIZINI içinde, internetsiz ve takımın sanal ortamında çalıştırır.
# Ortam değişkenleri: TAKIM_DIZINI, TEST_SETI, CIKTI_DIZINI (olcum/README.md).
set -euo pipefail

cd "${TAKIM_DIZINI:-$(dirname "$0")}"
TEST_SETI="${TEST_SETI:-test-seti}"
CIKTI_DIZINI="${CIKTI_DIZINI:-cikti}"

# Edge AI ortam değişkenleri (TIDL kütüphane yolları); dosya yoksa CPU ile devam edilir
if [ -f /opt/t3-edgeai-env ]; then
    set +u
    # shellcheck disable=SC1091
    source /opt/t3-edgeai-env
    set -u
fi

python3 src/degerlendir.py --test-seti "$TEST_SETI" --sonuc "$CIKTI_DIZINI/sonuc.json"
