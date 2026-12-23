#!/usr/bin/env bash
# Takas alanı: RAM 48 GB ve üstündeyse 4 GB, değilse asılda 16, denemede 8 GB (varsa ve yeterliyse dokunmaz).
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=takas

# Takas yalnız RAM azsa gerekli: 64 GB RAM'li sunucuda 4 GB yeter (disk modellere lazım).
ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
# 16 GB RAM'li boyutta (8 çekirdek, 200 GB) vLLM süreçleri, Lean ve kod sandığı aynı anda RAM'i aşabilir: 32 GB takas.
if (( ram_gb >= 48 )); then hedef_gb=4; elif (( ram_gb < 24 )); then hedef_gb=32; elif [[ "$(kip_al)" == "deneme" ]]; then hedef_gb=8; else hedef_gb=16; fi
mevcut_kb=$(awk '/SwapTotal/ {print $2}' /proc/meminfo)
mevcut_gb=$(( mevcut_kb / 1048576 ))
DOSYA=/swapfile-bengi
if (( mevcut_gb >= hedef_gb - 1 )); then
  yaz "Takas alanı zaten $mevcut_gb GB."
  ozet_yaz "Takas alanı $mevcut_gb GB (değişmedi)."
  exit 0
fi
eksik_gb=$(( hedef_gb - mevcut_gb ))
bos_gb=$(df -BG --output=avail / | tail -n1 | tr -dc '0-9')
if (( bos_gb < eksik_gb + 75 )); then
  eksik_gb=$(( bos_gb > 79 ? bos_gb - 75 : 0 ))
  (( eksik_gb > 0 )) || { uyar "Disk dar; takas alanı eklenmedi."; ozet_yaz "Disk dar olduğu için takas eklenmedi."; exit 0; }
  uyar "Disk dar; takas $eksik_gb GB ile sınırlandı."
fi
if grep -qx "$DOSYA" <<<"$(swapon --show=NAME --noheadings 2>/dev/null || true)"; then
  calistir swapoff "$DOSYA"
fi
calistir rm -f "$DOSYA"
if ! calistir fallocate -l "${eksik_gb}G" "$DOSYA"; then
  calistir dd if=/dev/zero of="$DOSYA" bs=1M count=$(( eksik_gb * 1024 )) status=none
fi
calistir chmod 600 "$DOSYA"
calistir mkswap "$DOSYA" >/dev/null
if ! calistir swapon "$DOSYA"; then
  # Konteyner tipi sunucularda çekirdek takas açmaya izin vermez: dosyayı sil, takassız devam et
  rm -f "$DOSYA"
  uyar "Bu sunucu takas alanı açmaya izin vermiyor (konteyner). Takassız devam ediliyor; RAM ${ram_gb} GB."
  ozet_yaz "Takas açılamadı (sunucu izin vermiyor); takassız."
  exit 0
fi
if ! grep -q "^$DOSYA " /etc/fstab; then
  if [[ "$KURU" == "1" ]]; then echo "[kuru] /etc/fstab'a $DOSYA eklenir"; else echo "$DOSYA none swap sw 0 0" >> /etc/fstab; fi
fi
calistir sysctl -q vm.swappiness=10 || uyar "vm.swappiness ayarlanamadı (konteyner)."
if [[ "$KURU" != "1" ]]; then echo "vm.swappiness=10" > /etc/sysctl.d/90-bengi-lab.conf; fi
ozet_yaz "Takas alanı $(( mevcut_gb + eksik_gb )) GB."
