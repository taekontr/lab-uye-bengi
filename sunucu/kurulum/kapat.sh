#!/usr/bin/env bash
# Laboratuvarı kapatır: ajana kapanış isteği (gece görevleri durur, her şey Bengi'ye eşitlenir), eşitlemenin
# bitmesini bekler, sonra bütün servisleri durdurur. Sunucuyu SİLMEZ: o adım Hostinger panelinde Eser'in işi.
#
#   sudo bash /opt/bengi-lab/kurulum/kapat.sh          (onay sorar)
#   sudo bash /opt/bengi-lab/kurulum/kapat.sh --evet   (sormadan)
set -Eeuo pipefail
exec </dev/null 2>&1 || true
# shellcheck source=ortak.sh
source "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/ortak.sh"

[[ "$(id -u)" == "0" ]] || { hata "Kapanış root yetkisi ister (sudo)."; exit 1; }
evet=0; [[ "${1:-}" == "--evet" ]] && evet=1
if [[ "$evet" != "1" ]]; then
  if [[ -r /dev/tty ]]; then
    printf 'Laboratuvar kapatılacak: çalışan yanıtlar ve gece görevleri durur, her şey Bengi'"'"'ye eşitlenir. Devam? [e/H] '
    read -r cevap </dev/tty || cevap=""
    [[ "$cevap" == "e" || "$cevap" == "E" || "$cevap" == "evet" ]] || { echo "Vazgeçildi."; exit 0; }
  fi
fi

mkdir -p "$DURUM_DIZINI"
touch "$DURUM_DIZINI/kapaniyor"   # gözcü artık hiçbir şeyi yeniden açmaz
bilgi "Kapanış başladı."
AJAN=http://127.0.0.1:7000

if curl -fsS -o /dev/null --max-time 10 "$AJAN/api/saglik"; then
  # Yerel, kısa ömürlü yönetici anahtarı (Bengi'nin anahtarıyla aynı biçim, aynı sırla imzalı)
  anahtar=$(python3 "$KURULUM_DIZINI/kopru.py" yonetici_anahtari)
  if ! curl -fsS --max-time 30 -X POST -H "Authorization: Bearer $anahtar" "$AJAN/api/yonetim/kapat" >/dev/null; then
    uyar "Ajan kapanış isteğini kabul etmedi; servis durdurulurken yine eşitleme yapacak."
  fi
  bilgi "Gece görevleri durduruluyor ve her şey Bengi'ye eşitleniyor (en çok 15 dakika)."
  bas=$(date +%s); bitti=0
  while (( $(date +%s) - bas < 900 )); do
    cevap=$(curl -fsS --max-time 20 -H "Authorization: Bearer $anahtar" "$AJAN/api/yonetim/durum" 2>/dev/null || true)
    if [[ -n "$cevap" ]] && python3 -c 'import json,sys; sys.exit(0 if json.loads(sys.argv[1]).get("kapanis_bitti") else 1)' "$cevap"; then
      bitti=1; break
    fi
    bekleyen=$(python3 -c 'import json,sys
try: print((json.loads(sys.argv[1]).get("esitleme") or {}).get("bekleyen", "?"))
except Exception: print("?")' "${cevap:-{\}}")
    yaz "Eşitleme sürüyor (bekleyen kayıt: $bekleyen)"
    sleep 5
  done
  if [[ "$bitti" == "1" ]]; then basari "Eşitleme tamam."; else uyar "Eşitleme 15 dakikada bitmedi; ajan durdurulurken son bir kez deneyecek."; fi
else
  uyar "Ajan servisi çalışmıyor; son değişiklikler eşitlenemedi (en son eşitlenen hali Bengi'de)."
  bildir kapanis uyari "Ajan çalışmıyordu; kapanışta son değişiklikler eşitlenemedi."
fi

bilgi "Servisler durduruluyor."
systemctl disable --now bengi-lab-gozcu.timer >/dev/null 2>&1 || true
systemctl stop bengi-lab-ajan 2>/dev/null || true          # durdururken ajan bir kez daha eşitler
systemctl disable bengi-lab-ajan >/dev/null 2>&1 || true
systemctl disable --now bengi-lab-tunel >/dev/null 2>&1 || true   # tünel kipindeyse
if command -v docker >/dev/null; then
  for imaj in "$(ayar_al kum.imaj bengi-lab-kum)" "$(ayar_al lean.imaj bengi-lab-lean)"; do
    mapfile -t ids < <(docker ps -q --filter "ancestor=$imaj" 2>/dev/null || true)
    if (( ${#ids[@]} )); then docker stop -t 10 "${ids[@]}" >/dev/null 2>&1 || true; fi
  done
  [[ -f "$KOK/compose/modeller.yml" ]] && docker compose -p bengi-lab-modeller -f "$KOK/compose/modeller.yml" stop -t 30 >/dev/null 2>&1 || true
  [[ -f "$KOK/compose/hizmetler.yml" ]] && docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" stop -t 10 >/dev/null 2>&1 || true
fi
rm -f "$DURUM_DIZINI/kapaniyor"
date +%s > "$DURUM_DIZINI/kapandi"
satir_ciz() { printf '%s\n' "────────────────────────────────────────────────────────────"; }
satir_ciz
basari "Laboratuvar kapandı. Sohbetler, notlar ve sonuçlar Bengi'de duruyor."
echo "Sunucuyu silmek için Hostinger panelini kullan; bu betik sunucuyu silmez. Silinene kadar kredi işlemeye devam eder."
echo "Yeniden açmak için: sudo bash $KURULUM_DIZINI/kur.sh (modeller diskte durduğu için birkaç dakika sürer)."
satir_ciz
