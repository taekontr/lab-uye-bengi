#!/usr/bin/env bash
# compose/hizmetler.yml dosyasını yazar: SearXNG ve Caddy (sabit sürümler surumler.json'dan).
#   bash hizmetler.sh yaz
set -Eeuo pipefail
# shellcheck source=ortak.sh
source "$(dirname "$0")/ortak.sh"

[[ "${1:-}" == "yaz" ]] || { echo "kullanım: hizmetler.sh yaz"; exit 2; }
mkdir -p "$KOK/compose" "$KOK/searxng" "$KOK/caddy/etc" "$KOK/caddy/veri" "$KOK/caddy/ayar"
searxng=$(surum_al searxng_imaj); caddy=$(surum_al caddy_imaj)
cat > "$KOK/compose/hizmetler.yml" <<YML
# Bengi Laboratuvarı yardımcı hizmetleri. kurulum/hizmetler.sh üretir; elle değiştirme.
name: bengi-lab-hizmet
services:
  searxng:
    image: "$searxng"
    container_name: bengi-lab-searxng
    restart: unless-stopped
    ports:
      - "127.0.0.1:8080:8080"
    environment:
      SEARXNG_BASE_URL: "http://127.0.0.1:8080/"
      GRANIAN_HOST: "0.0.0.0"     # imajın varsayılanı "::"; IPv6'sız Docker ağında açılmaz
    volumes:
      - "$KOK/searxng:/etc/searxng"
    cap_drop: [ALL]
    cap_add: [CHOWN, SETGID, SETUID]
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "2"}
  caddy:
    image: "$caddy"
    container_name: bengi-lab-caddy
    restart: unless-stopped
    network_mode: host
    volumes:
      - "$KOK/caddy/etc:/etc/caddy:ro"
      - "$KOK/caddy/veri:/data"
      - "$KOK/caddy/ayar:/config"
    cap_add: [NET_BIND_SERVICE]
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "2"}
YML
