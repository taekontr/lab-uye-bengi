#!/usr/bin/env bash
# SearXNG: yalnız 127.0.0.1:8080, JSON çıktısı açık, sabit sürüm.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=searxng

dizin="$KOK/searxng"
mkdir -p "$dizin" "$KOK/compose"
if [[ -s "$dizin/settings.yml" ]] && grep -q 'secret_key: "[0-9a-f]\{64\}"' "$dizin/settings.yml"; then
  gizli=$(grep -o 'secret_key: "[0-9a-f]*"' "$dizin/settings.yml" | grep -o '[0-9a-f]\{64\}')
else
  gizli=$(openssl rand -hex 32)
fi
sed "s/@@GIZLI@@/$gizli/" "$KURULUM_DIZINI/sablonlar/searxng-settings.yml" > "$dizin/settings.yml.yeni"
mv "$dizin/settings.yml.yeni" "$dizin/settings.yml"
chmod 644 "$dizin/settings.yml"
bash "$KURULUM_DIZINI/hizmetler.sh" yaz
calistir docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" up -d --remove-orphans searxng
if [[ "$KURU" != "1" ]]; then
  bekle_http "http://127.0.0.1:8080/healthz" 180 "SearXNG" || bekle_http "http://127.0.0.1:8080/" 60 "SearXNG"
  if curl -fsS --max-time 20 "http://127.0.0.1:8080/search?q=euler&format=json" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if "results" in d else 1)'; then
    yaz "SearXNG JSON araması çalışıyor."
  else
    uyar "SearXNG açıldı ama deneme araması sonuç vermedi (arama motorları geçici olarak engellemiş olabilir)."
  fi
fi
ozet_yaz "SearXNG 127.0.0.1:8080 üzerinde açık."
