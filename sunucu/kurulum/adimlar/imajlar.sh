#!/usr/bin/env bash
# Kum (ağsız Python/Jupyter) ve Lean 4 + Mathlib imajlarını yerelde üretir. Tarifler: /opt/bengi-lab/imajlar/<ad>/Dockerfile
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=imajlar

kur_imaj() {  # kur_imaj <tarif klasörü adı> <imaj adı> <yüzde>
  local ad="$1" imaj="$2" yuzde="$3" dizin="$KOK/imajlar/$1"
  if [[ ! -f "$dizin/Dockerfile" && "$KURU" == "1" ]]; then uyar "[kuru] $dizin/Dockerfile yok"; return 0; fi
  [[ -f "$dizin/Dockerfile" ]] || dur "$ad imajının tarifi yok: $dizin/Dockerfile. Kurulum paketi eksik indirilmiş olabilir; komutu Bengi'den yeniden al."
  ilerleme "$yuzde" "$ad imajı hazırlanıyor ($imaj)"
  local bas; bas=$(date +%s)
  calistir env DOCKER_BUILDKIT=1 docker build --pull --progress=plain -t "$imaj" -t "$imaj:$(date +%Y%m%d)" "$dizin"
  yaz "$ad imajı hazır ($(( ($(date +%s) - bas) / 60 )) dk)."
}

# Deneme kipinde Lean + Mathlib imajı (en uzun derleme) kurulmaz: deneme hızlı bitsin, ispat aracı kapalı kalır
if [[ "$(kip_al)" == "deneme" && "$(ayar_al lean.arka docker)" == "docker" ]]; then
  kalici_yaz lean.arka '"yok"'
  yaz "Deneme kipi: Lean imajı atlanıyor (asıl kurulumda kurulur)."
fi
kum_arka=$(ayar_al kum.arka docker); kum_imaj=$(ayar_al kum.imaj bengi-lab-kum)
lean_arka=$(ayar_al lean.arka docker); lean_imaj=$(ayar_al lean.imaj bengi-lab-lean)
yapilan=()
if [[ "$kum_arka" == "docker" ]]; then kur_imaj kum "$kum_imaj" 5; yapilan+=("kum"); fi
if [[ "$lean_arka" == "docker" ]]; then kur_imaj lean "$lean_imaj" 50; yapilan+=("lean"); fi
# Eski katmanlar diski doldurmasın
calistir docker builder prune -f --filter until=24h >/dev/null 2>&1 || true
ozet_yaz "Hazırlanan imajlar: ${yapilan[*]:-yok}."
