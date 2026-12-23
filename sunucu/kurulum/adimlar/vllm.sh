#!/usr/bin/env bash
# vLLM model sunucuları: VRAM planı, compose dosyası, sırayla açma ve sağlık bekleme.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=vllm
export ADIM

mkdir -p "$KOK/onbellek/vllm" "$KOK/compose"
python3 "$KURULUM_DIZINI/modeller.py" baslat
python3 "$KURULUM_DIZINI/modeller.py" ozet
if [[ "$KURU" != "1" ]]; then
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader | sed 's/^/GPU belleği: /'
fi
