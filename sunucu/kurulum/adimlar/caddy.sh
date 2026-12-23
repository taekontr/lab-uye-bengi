#!/usr/bin/env bash
# Caddy: herkese açık HTTPS adresi ve otomatik sertifika. /api, /onizle ve /vendor ajana gider.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=caddy

erisim=$(ayar_al erisim otomatik)
if [[ "$erisim" == "tunel" ]]; then
  yaz "Erişim: tünel (Bengi'de seçildi ya da 80/443 dışarıdan ulaşılmıyor)"
  exec bash "$KURULUM_DIZINI/tunel.sh"
fi
tunele_gec() {
  uyar "$1 Tünele geçiliyor: sunucu dışarı bağlanır, port açmak gerekmez."
  bildir "$ADIM" uyari "80/443 dışarıdan ulaşılmıyor; tünel kullanılıyor."
  ufw delete allow 80/tcp >/dev/null 2>&1 || true
  docker rm -f bengi-lab-caddy >/dev/null 2>&1 || true
  exec bash "$KURULUM_DIZINI/tunel.sh"
}

ip=$(python3 "$KURULUM_DIZINI/adres.py" --ip) || tunele_gec "Sunucunun genel IPv4 adresi bulunamadı."
mapfile -t adaylar < <(python3 "$KURULUM_DIZINI/adres.py")
yaz "Genel IP: $ip; adres adayları: ${adaylar[*]}"
if [[ "$KURU" == "1" ]]; then
  echo "[kuru] Caddy ${adaylar[0]} için sertifika alır; adres https://${adaylar[0]}"
  ozet_yaz "Adres (kuru): https://${adaylar[0]}"
  exit 0
fi

# 80 ve 443'ü başka bir web sunucusu tutuyorsa kapat (yeni GPU sunucusunda olmamalı)
for s in apache2 nginx lighttpd; do
  if systemctl is-active --quiet "$s" 2>/dev/null; then
    uyar "$s çalışıyordu; 80 ve 443 Caddy'ye gerektiği için durduruldu."
    systemctl disable --now "$s" >/dev/null 2>&1 || true
  fi
done
dinleyen=$(ss -Hltnp 'sport = :443' 2>/dev/null || true)
if [[ -n "$dinleyen" ]] && grep -v -q 'caddy' <<<"$dinleyen"; then
  ss -Hltnp 'sport = :443' || true
  dur "443 portunu başka bir program kullanıyor."
fi

bash "$KURULUM_DIZINI/hizmetler.sh" yaz
etc="$KOK/caddy/etc"
caddyfile_yaz() {
  sed "s#@@ADRES@@#$1#g" "$KURULUM_DIZINI/sablonlar/Caddyfile" > "$etc/Caddyfile.yeni"
  mv "$etc/Caddyfile.yeni" "$etc/Caddyfile"
}
caddyfile_yaz "${adaylar[0]}"
docker run --rm -v "$etc:/etc/caddy:ro" "$(surum_al caddy_imaj)" caddy validate --config /etc/caddy/Caddyfile >/dev/null \
  || dur "Caddy ayarı geçersiz."

ufw allow 80/tcp comment "bengi-lab sertifika" >/dev/null 2>&1 || true
docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" up -d caddy
for _ in $(seq 1 30); do docker exec bengi-lab-caddy caddy version >/dev/null 2>&1 && break; sleep 1; done

bulunan=""
for ad in "${adaylar[@]}"; do
  ilerleme 30 "$ad için sertifika alınıyor"
  caddyfile_yaz "$ad"
  docker exec bengi-lab-caddy caddy reload --config /etc/caddy/Caddyfile --force >/dev/null 2>&1 \
    || docker restart bengi-lab-caddy >/dev/null
  bas=$(date +%s)
  while (( $(date +%s) - bas < 240 )); do
    if curl -fsS --max-time 10 --resolve "$ad:443:127.0.0.1" "https://$ad/api/saglik" >/dev/null 2>&1; then
      bulunan="$ad"; break
    fi
    sleep 5
  done
  [[ -n "$bulunan" ]] && break
  neden=$(docker logs --since 5m bengi-lab-caddy 2>&1 | grep -iE 'rateLimited|too many|unauthorized|timeout|connection refused|NXDOMAIN|could not get certificate' | tail -n 2 || true)
  uyar "$ad için sertifika alınamadı. ${neden:0:300}"
  # Sunucuya dışarıdan hiç ulaşılamıyorsa öbür adları denemek boşa zaman: doğrudan tünele geç
  if grep -qiE 'timeout|connection refused|no route|i/o timeout' <<<"$neden"; then
    tunele_gec "80/443 dışarıdan ulaşılmıyor."
  fi
  bildir "$ADIM" uyari "$ad için sertifika alınamadı; sıradaki adres deneniyor."
done
ufw delete allow 80/tcp >/dev/null 2>&1 || true
[[ -n "$bulunan" ]] || tunele_gec "Hiçbir adres için HTTPS sertifikası alınamadı (denenen: ${adaylar[*]})."
systemctl disable --now bengi-lab-tunel >/dev/null 2>&1 || true
kalici_yaz erisim_gercek '"dogrudan"'

adres="https://$bulunan"
onceki=$(ayar_al adres "")
kalici_yaz adres "\"$adres\""
if [[ "$onceki" != "$adres" ]] && systemctl is-active --quiet bengi-lab-ajan; then
  systemctl restart bengi-lab-ajan
  bekle_http "http://127.0.0.1:7000/api/saglik" 120 "Ajan servisi" || true
fi
# Dışarıdan da (gerçek DNS ile) erişilebiliyor mu
if ! curl -fsS --max-time 15 "$adres/api/saglik" >/dev/null 2>&1; then
  uyar "Adres sunucunun kendisinden DNS ile açılamadı; dışarıdan erişim sağlık testinde yeniden denenecek."
fi
ozet_yaz "Herkese açık adres: $adres"
basari "Adres: $adres"
