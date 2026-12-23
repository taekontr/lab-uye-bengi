#!/usr/bin/env bash
# Tünel: sunucuya internetten 80/443 ile ulaşılamıyorsa (konteyner tipi GPU sunucusu, ortak IP, port yönlendirme)
# herkese açık HTTPS adresi Cloudflare'ın hesapsız hızlı tüneliyle (trycloudflare.com) alınır. Sunucu dışarı bağlanır,
# hiçbir port açılmaz. Adres tünel yeniden başlarsa değişebilir; gözcü yeni adresi ayara yazar ve Bengi'ye bildirir.
#
#   bash tunel.sh          kurar ve başlatır, adresi ayar.json'a yazar
# caddy.sh çağırır (ayarda erisim=tunel ise doğrudan, otomatik ise sertifika alınamayınca).
set -Eeuo pipefail
# shellcheck source=ortak.sh
source "$(dirname "$0")/ortak.sh"
ADIM=${ADIM:-caddy}
METRIK="127.0.0.1:20241"

if [[ "$KURU" == "1" ]]; then
  echo "[kuru] cloudflared kurulur, bengi-lab-tunel servisi açılır, adres https://<ad>.trycloudflare.com olur"
  exit 0
fi

if ! command -v cloudflared >/dev/null; then
  ilerleme 40 "Tünel programı (cloudflared) indiriliyor"
  mimari=$(dpkg --print-architecture)
  deb="/tmp/cloudflared-$mimari.deb"
  curl -fsSL --retry 3 -o "$deb" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$mimari.deb" \
    || dur "cloudflared indirilemedi."
  dpkg -i "$deb" >/dev/null || apt-get -y -f install >/dev/null
  rm -f "$deb"
fi
command -v cloudflared >/dev/null || dur "cloudflared kurulamadı."

# Caddy bu kipte gereksiz: açıksa kapat (80/443 zaten dışarıdan ulaşılmıyor)
docker rm -f bengi-lab-caddy >/dev/null 2>&1 || true

cat > /etc/systemd/system/bengi-lab-tunel.service <<UNIT
[Unit]
Description=Bengi Laboratuvarı tüneli (Cloudflare hızlı tünel, ajan 127.0.0.1:7000)
After=network-online.target bengi-lab-ajan.service
Wants=network-online.target

[Service]
ExecStart=$(command -v cloudflared) tunnel --no-autoupdate --metrics $METRIK --url http://127.0.0.1:7000
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable bengi-lab-tunel >/dev/null 2>&1
systemctl restart bengi-lab-tunel

ilerleme 70 "Tünel adresi bekleniyor"
ad=""
for _ in $(seq 1 60); do
  ad=$(curl -fsS --max-time 3 "http://$METRIK/quicktunnel" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("hostname",""))' 2>/dev/null || true)
  [[ -n "$ad" ]] && break
  sleep 2
done
[[ -n "$ad" ]] || { journalctl -u bengi-lab-tunel -n 20 --no-pager || true; dur "Tünel adresi alınamadı."; }

adres="https://$ad"
# Cloudflare adı yayana kadar birkaç saniye sürebilir
for _ in $(seq 1 45); do
  curl -fsS --max-time 10 "$adres/api/saglik" >/dev/null 2>&1 && break
  sleep 4
done
curl -fsS --max-time 10 "$adres/api/saglik" >/dev/null 2>&1 || uyar "Tünel adresi henüz cevap vermiyor; sağlık testinde yeniden denenecek."

onceki=$(ayar_al adres "")
kalici_yaz adres "\"$adres\""
kalici_yaz erisim_gercek '"tunel"'
if [[ "$onceki" != "$adres" ]] && systemctl is-active --quiet bengi-lab-ajan; then
  systemctl restart bengi-lab-ajan
  bekle_http "http://127.0.0.1:7000/api/saglik" 120 "Ajan servisi" || true
fi
ozet_yaz "Herkese açık adres (tünel): $adres"
basari "Tünel adresi: $adres"
