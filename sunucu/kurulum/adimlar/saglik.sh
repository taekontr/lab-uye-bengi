#!/usr/bin/env bash
# Sağlık testi: kapalı servisleri açar (yeniden başlatma ya da kapanıştan sonra), sonra uçtan uca dener.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=saglik
export ADIM

if [[ "$KURU" != "1" ]]; then
  rm -f "$DURUM_DIZINI/kapaniyor" "$DURUM_DIZINI/kapandi"
  # Model sunucuları: sağlıklı olanlara dokunulmaz, kapalı olanlar sırayla açılır
  eksik=0
  python3 - "$DURUM_DIZINI/plan.json" > /tmp/bengi-portlar <<'PY' || true
import json, sys
for s in (json.load(open(sys.argv[1])).get("servisler") or {}).values():
    print(s["port"])
PY
  while read -r p; do
    curl -fsS -o /dev/null --max-time 5 "http://127.0.0.1:$p/health" || eksik=1
  done < /tmp/bengi-portlar
  rm -f /tmp/bengi-portlar
  if [[ "$eksik" == "1" ]]; then
    ilerleme 5 "Kapalı model sunucuları açılıyor"
    ADIM=vllm python3 "$KURULUM_DIZINI/modeller.py" baslat
  fi
  if [[ "$(ayar_al erisim_gercek "")" == "tunel" ]]; then
    docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" up -d searxng >/dev/null 2>&1 || true
    systemctl enable --now bengi-lab-tunel >/dev/null 2>&1 || true
  else
    docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" up -d >/dev/null 2>&1 || true
  fi
  systemctl enable --now bengi-lab-ajan >/dev/null 2>&1 || true
  systemctl enable --now bengi-lab-gozcu.timer >/dev/null 2>&1 || true
  bekle_http "http://127.0.0.1:7000/api/saglik" 180 "Ajan servisi" || true
fi
python3 "$KURULUM_DIZINI/saglik.py"
