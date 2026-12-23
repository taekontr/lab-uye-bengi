#!/usr/bin/env bash
# Güvenlik duvarı: yalnız SSH ve 443 açık; 80 yalnız sertifika alınırken (caddy adımı açıp kapatır).
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=guvenlik_duvari

command -v ufw >/dev/null || apt_kur ufw
# SSH bağlantısını asla kesme: sshd'nin gerçekten dinlediği portlar
ssh_ayar=$(sshd -T 2>/dev/null || true)
dinleyenler=$(ss -Htlnp 2>/dev/null || true)
ssh_portlari=$( { awk '$1=="port"{print $2}' <<<"$ssh_ayar"; awk '/sshd/ {n=split($4,a,":"); print a[n]}' <<<"$dinleyenler"; } | grep -E '^[0-9]+$' | sort -un || true)
[[ -n "$ssh_portlari" ]] || ssh_portlari=22
grep -qx 22 <<<"$ssh_portlari" || ssh_portlari=$(printf '%s\n22\n' "$ssh_portlari")
calistir ufw default deny incoming >/dev/null
calistir ufw default allow outgoing >/dev/null
for p in $ssh_portlari; do
  calistir ufw allow "$p/tcp" comment "ssh" >/dev/null
done
calistir ufw allow 443 comment "bengi-lab https" >/dev/null
if ! calistir ufw --force enable >/dev/null 2>&1; then
  # Konteyner tipi sunucuda çekirdek güvenlik duvarına izin vermeyebilir; dışarıyı zaten sağlayıcının kapısı süzer
  uyar "Güvenlik duvarı bu sunucuda açılamadı (konteyner). Sağlayıcının kendi kapısı dışarıyı süzdüğü için devam ediliyor."
  ozet_yaz "Güvenlik duvarı açılamadı (sunucu izin vermiyor); sağlayıcının kapısına güveniliyor."
  exit 0
fi
[[ "$KURU" == "1" ]] || ufw status verbose | sed -n '1,20p'
ozet_yaz "Güvenlik duvarı açık: SSH ($(tr '\n' ' ' <<<"$ssh_portlari" | xargs)) ve 443."
