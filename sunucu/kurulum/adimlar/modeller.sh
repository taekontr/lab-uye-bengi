#!/usr/bin/env bash
# Modellerin ön kontrolü: her rolün aday listesinden Hugging Face'te var ve erişilebilir olan ilkini seçer.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=modeller
export ADIM
python3 "$KURULUM_DIZINI/modeller.py" kontrol
