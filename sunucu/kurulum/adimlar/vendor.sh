#!/usr/bin/env bash
# Önizleme kütüphaneleri: three.js (GLTFLoader, OrbitControls), Plotly, 3Dmol, KaTeX. npm'den, bütünlük doğrulamalı.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=vendor

hedef=$(ayar_al vendor_dizini "$KOK/vendor")
if [[ "$KURU" == "1" ]]; then
  echo "[kuru] python3 vendor.py $hedef"
  ozet_yaz "Önizleme kütüphaneleri (kuru)."
  exit 0
fi
python3 "$KURULUM_DIZINI/vendor.py" "$hedef"
ozet_yaz "Önizleme kütüphaneleri hazır: $(python3 -c 'import json,sys;print(", ".join(f"{k} {v}" for k,v in json.load(open(sys.argv[1])).items()))' "$hedef/SURUMLER.json")."
