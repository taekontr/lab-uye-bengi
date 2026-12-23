#!/usr/bin/env bash
# Modellerin indirilmesi (paralel, kaldığı yerden devam). vLLM imajı da bu arada arka planda çekilir.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=indirme
export ADIM

if [[ "$KURU" != "1" ]] && command -v docker >/dev/null && [[ -s "$DURUM_DIZINI/vllm_imaj" ]]; then
  imaj=$(cat "$DURUM_DIZINI/vllm_imaj")
  if ! docker image inspect "$imaj" >/dev/null 2>&1; then
    yaz "vLLM imajı arka planda çekiliyor: $imaj"
    ( docker pull -q "$imaj" >"$GUNLUK_DIZINI/vllm_imaj_cekme.log" 2>&1 || true ) &
  fi
fi
py=$(arac_python)
[[ -x "$py" || "$KURU" == "1" ]] || dur "Kurulum araç ortamı yok; paketler adımı yeniden çalışmalı."
[[ -x "$py" ]] || py=python3
"$py" "$KURULUM_DIZINI/modeller.py" indir
wait || true
