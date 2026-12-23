#!/usr/bin/env bash
# Gözcü: dakikada bir sağlık denetimi (systemd zamanlayıcı).
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=gozcu

if [[ "$KURU" == "1" ]]; then
  echo "[kuru] bengi-lab-gozcu.service ve .timer kurulur"
  ozet_yaz "Gözcü (kuru)."
  exit 0
fi
for f in bengi-lab-gozcu.service bengi-lab-gozcu.timer; do
  sed "s#@@KOK@@#$KOK#g" "$KURULUM_DIZINI/sablonlar/$f" > "/etc/systemd/system/$f"
  chmod 644 "/etc/systemd/system/$f"
done
rm -f "$DURUM_DIZINI/kapaniyor" "$DURUM_DIZINI/kapandi"
systemctl daemon-reload
systemctl enable --now bengi-lab-gozcu.timer >/dev/null 2>&1
systemctl is-active --quiet bengi-lab-gozcu.timer || dur "Gözcü zamanlayıcısı başlamadı."
ozet_yaz "Gözcü dakikada bir denetliyor."
