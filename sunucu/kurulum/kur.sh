#!/usr/bin/env bash
# Bengi Laboratuvarı GPU sunucusu kurulumu.
#
#   kur.sh --kip asil|deneme      tam kurulum (tamamlanan adımlar atlanır, aynı komutla yeniden çalıştırılabilir)
#   kur.sh --adim <ad>            yalnız bir adımı (yeniden) çalıştırır
#   kur.sh --bastan               tamamlandı işaretlerini siler, her adımı yeniden yapar (indirilmiş modeller kalır)
#   kur.sh --kuru                 kuru deneme: sistemi değiştirmez, ne yapılacağını yazar
#   kur.sh --listele              adımları ve durumlarını gösterir
#
# Kilitli Hugging Face modelleri için: sudo HF_TOKEN=hf_... bash kur.sh (anahtar /opt/bengi-lab/.hf_token içinde kalır)
#
# Kurulum arka planda (systemd) sürer; SSH bağlantısı koparsa durmaz. Her adım Bengi'ye bildirilir.
set -Eeuo pipefail
exec </dev/null

BETIK="$(readlink -f "${BASH_SOURCE[0]}")"
# shellcheck source=ortak.sh
source "$(dirname "$BETIK")/ortak.sh"

# ad|zaman aşımı (sn)|açıklama
ADIM_TABLOSU=(
  "on_kontrol|900|Ön kontrol: sistem, GPU, disk, bellek, kip"
  "paketler|1200|Temel paketler"
  "takas|600|Takas alanı"
  "guvenlik_duvari|300|Güvenlik duvarı"
  "docker|1800|Docker ve NVIDIA Container Toolkit"
  "modeller|900|Modellerin ön kontrolü"
  "indirme|14400|Modellerin indirilmesi"
  "vllm|5400|Model sunucuları (vLLM)"
  "imajlar|5400|Kum ve Lean imajları"
  "searxng|900|Arama motoru (SearXNG)"
  "vendor|900|Önizleme kütüphaneleri"
  "ajan|1800|Ajan servisi"
  "caddy|1500|Herkese açık adres ve sertifika (Caddy)"
  "gozcu|300|Gözcü"
  "saglik|3600|Sağlık testi"
)
HER_SEFER=" on_kontrol saglik "   # işareti olsa da her çalışmada koşar
ARKA_ADIM="imajlar"                # docker'dan sonra arka planda başlar, ajan'dan önce beklenir

kullanim() { sed -n '2,12p' "$BETIK" | sed 's/^# \{0,1\}//'; }

ISTENEN_KIP=""; TEK_ADIM=""; BASTAN=0; LISTELE=0
while (( $# )); do
  case "$1" in
    --kip) ISTENEN_KIP="${2:-}"; shift 2 ;;
    --kip=*) ISTENEN_KIP="${1#*=}"; shift ;;
    --adim) TEK_ADIM="${2:-}"; shift 2 ;;
    --adim=*) TEK_ADIM="${1#*=}"; shift ;;
    --bastan) BASTAN=1; shift ;;
    --kuru) KURU=1; export BENGI_KURU=1; shift ;;
    --listele) LISTELE=1; shift ;;
    -h|--yardim|--help) kullanim; exit 0 ;;
    *) hata "Bilinmeyen seçenek: $1"; kullanim; exit 2 ;;
  esac
done
if [[ -n "$ISTENEN_KIP" && "$ISTENEN_KIP" != "asil" && "$ISTENEN_KIP" != "deneme" ]]; then
  hata "--kip yalnız asil ya da deneme olabilir."; exit 2
fi

adim_adlari() { local s; for s in "${ADIM_TABLOSU[@]}"; do echo "${s%%|*}"; done; }
adim_alan() {  # adim_alan <ad> <2|3>
  local s; for s in "${ADIM_TABLOSU[@]}"; do
    if [[ "${s%%|*}" == "$1" ]]; then cut -d'|' -f"$2" <<<"$s"; return 0; fi
  done; return 1
}
if [[ -n "$TEK_ADIM" ]] && ! adim_alan "$TEK_ADIM" 2 >/dev/null; then
  hata "Böyle bir adım yok: $TEK_ADIM. Adımlar: $(adim_adlari | tr '\n' ' ')"; exit 2
fi

if [[ "$LISTELE" == "1" ]]; then
  for a in $(adim_adlari); do
    if [[ -f "$ISARET_DIZINI/$a.tamam" ]]; then d="tamam"; else d="bekliyor"; fi
    printf '%-16s %-9s %s\n' "$a" "$d" "$(adim_alan "$a" 3)"
  done
  exit 0
fi

if [[ "$KURU" != "1" && "$(id -u)" != "0" ]]; then
  hata "Kurulum root yetkisi ister. Komutu 'sudo' ile çalıştır."; exit 1
fi

mkdir -p "$ISARET_DIZINI" "$DURUM_DIZINI" "$GUNLUK_DIZINI"
chmod 700 "$ISARET_DIZINI" "$DURUM_DIZINI" 2>/dev/null || true
ANA_GUNLUK="$GUNLUK_DIZINI/../kurulum.log"
SONUC_DOSYASI="$DURUM_DIZINI/son_calisma"

# --------------------------------------------------------------------------- arka plana alma
# SSH koparsa kurulum durmasın: kendimizi systemd altında başlatıp günlüğü ekrana akıtırız.
if [[ "$KURU" != "1" && -z "${BENGI_LAB_ARKADA:-}" && -d /run/systemd/system ]] && command -v systemd-run >/dev/null; then
  if [[ -n "${HF_TOKEN:-}" ]]; then
    umask 077; printf '%s' "$HF_TOKEN" > "$KOK/.hf_token"; umask 022
  fi
  touch "$ANA_GUNLUK"
  baslangic_boyut=$(stat -c %s "$ANA_GUNLUK")
  if systemctl is-active --quiet bengi-lab-kurulum 2>/dev/null; then
    bilgi "Kurulum zaten çalışıyor; günlüğünü gösteriyorum."
    baslangic_boyut=0
  else
    rm -f "$SONUC_DOSYASI"
    systemctl reset-failed bengi-lab-kurulum >/dev/null 2>&1 || true
    arg=()
    [[ -n "$ISTENEN_KIP" ]] && arg+=(--kip "$ISTENEN_KIP")
    [[ -n "$TEK_ADIM" ]] && arg+=(--adim "$TEK_ADIM")
    [[ "$BASTAN" == "1" ]] && arg+=(--bastan)
    systemd-run --quiet --unit=bengi-lab-kurulum --collect --property=KillMode=mixed \
      --setenv=BENGI_LAB_ARKADA=1 --setenv=BENGI_LAB_KOK="$KOK" --setenv=BENGI_RENK=1 \
      /bin/bash "$BETIK" "${arg[@]}"
  fi
  printf '\n%sKurulum arka planda çalışıyor. SSH bağlantın koparsa sorun değil, ilerleme Bengi > Yönetim > Laboratuvar%s\n' "$R_KAL" "$R_SIF"
  printf '%sekranında görünür. Buradan izlemeyi bırakmak için Ctrl+C (kurulum durmaz).%s\n' "$R_KAL" "$R_SIF"
  printf 'Yeniden izlemek için: sudo tail -f %s\n\n' "$(readlink -f "$ANA_GUNLUK")"
  tail -c +"$((baslangic_boyut + 1))" -F "$ANA_GUNLUK" 2>/dev/null &
  TAIL_PID=$!
  trap 'kill $TAIL_PID 2>/dev/null; printf "\nİzleme bırakıldı; kurulum arka planda sürüyor.\n"; exit 0' INT TERM
  sleep 2
  while systemctl is-active --quiet bengi-lab-kurulum 2>/dev/null || \
        [[ "$(systemctl show -p ActiveState --value bengi-lab-kurulum 2>/dev/null)" == "activating" ]]; do
    sleep 2
  done
  sleep 1; kill "$TAIL_PID" 2>/dev/null || true; wait "$TAIL_PID" 2>/dev/null || true
  kod=$(cat "$SONUC_DOSYASI" 2>/dev/null || echo 1)
  exit "$kod"
fi

# --------------------------------------------------------------------------- asıl çalışma
if [[ "$KURU" == "1" || -z "${BENGI_LAB_ARKADA:-}" ]]; then
  exec > >(tee -a "$ANA_GUNLUK") 2>&1
else
  exec >>"$ANA_GUNLUK" 2>&1
fi

KILIT="/run/lock/bengi-lab-kur.lock"
[[ -d /run/lock ]] || KILIT="$KOK/.kur.lock"
exec 9>"$KILIT"
if ! flock -n 9; then
  hata "Başka bir kurulum zaten çalışıyor."; exit 1
fi

CALISMA_BAS=$(date +%s)
# shellcheck disable=SC2329  # trap ile çağrılır
bitir() {
  local kod=$?
  echo "$kod" > "$SONUC_DOSYASI" 2>/dev/null || true
  # arka plandaki adım kaldıysa durdur
  if [[ -n "${ARKA_PID:-}" ]] && kill -0 "$ARKA_PID" 2>/dev/null; then kill "$ARKA_PID" 2>/dev/null || true; fi
}
trap bitir EXIT

satir() { printf '%s\n' "────────────────────────────────────────────────────────────"; }

# imza: işaretin hâlâ geçerli olup olmadığını anlamak için girdi özeti
adim_imzasi() {
  local a="$1"
  case "$a" in
    modeller) { kip_al; ayar_al modeller; ayar_al motor; cat "$KURULUM_DIZINI/modeller.json"; } 2>/dev/null | sha256sum | cut -c1-16 ;;
    indirme)  cat "$DURUM_DIZINI/secim.json" 2>/dev/null | sha256sum | cut -c1-16 ;;
    vllm)     { cat "$DURUM_DIZINI/secim.json"; cat "$DURUM_DIZINI/vllm_imaj"; cat "$KURULUM_DIZINI/modeller.py"; } 2>/dev/null | sha256sum | cut -c1-16 ;;
    imajlar)  { find "$KOK/imajlar" -type f -print0 2>/dev/null | sort -z | xargs -0r sha256sum; } | sha256sum | cut -c1-16 ;;
    ajan)     { find "$KOK/ajan" -path "$KOK/ajan/.venv" -prune -o -type f \( -name '*.py' -o -name '*.txt' -o -name '*.toml' \) -print0 2>/dev/null \
                  | sort -z | xargs -0r sha256sum; cat "$KURULUM_DIZINI/sablonlar/bengi-lab-ajan.service"; } | sha256sum | cut -c1-16 ;;
    vendor)   surum_al npm | sha256sum | cut -c1-16 ;;
    searxng)  { surum_al searxng_imaj; cat "$KURULUM_DIZINI/sablonlar/searxng-settings.yml"; } | sha256sum | cut -c1-16 ;;
    caddy)    { surum_al caddy_imaj; cat "$KURULUM_DIZINI/sablonlar/Caddyfile"; } | sha256sum | cut -c1-16 ;;
    gozcu)    cat "$KURULUM_DIZINI/gozcu.py" "$KURULUM_DIZINI/sablonlar/bengi-lab-gozcu."* 2>/dev/null | sha256sum | cut -c1-16 ;;
    *)        echo "-" ;;
  esac
}

adim_bitti_mi() {
  local a="$1" f="$ISARET_DIZINI/$1.tamam"
  [[ -f "$f" ]] || return 1
  [[ "$(cat "$f")" == "$(adim_imzasi "$a")" ]]
}

declare -A DOKTOR_DENENEN=()   # adım -> doktorun bu çalışmada denediği düzeltmeler (; ile)
# adim_calistir <ad> [zorla]
adim_calistir() {
  local a="$1" zorla="${2:-0}" sure aciklama gunluk kod bas mesaj
  sure=$(adim_alan "$a" 2); aciklama=$(adim_alan "$a" 3)
  if [[ "$zorla" != "1" && "$HER_SEFER" != *" $a "* ]] && adim_bitti_mi "$a"; then
    printf '%s  %s✓ %s%s (daha önce tamamlandı)\n' "$(zaman_damgasi)" "$R_YES" "$aciklama" "$R_SIF"
    return 0
  fi
  satir; printf '%s  %s▶ %s%s\n' "$(zaman_damgasi)" "$R_KAL" "$aciklama" "$R_SIF"
  gunluk="$GUNLUK_DIZINI/$a.log"
  : > "$gunluk"
  rm -f "$DURUM_DIZINI/ozet/$a"
  bildir "$a" basladi "$aciklama" 0
  bas=$(date +%s)
  set +e
  ADIM="$a" timeout -k 30 "$sure" bash "$KURULUM_DIZINI/adimlar/$a.sh" 2>&1 | tee -a "$gunluk"
  kod=${PIPESTATUS[0]}
  set -e
  if [[ "$kod" == "0" ]]; then
    adim_imzasi "$a" > "$ISARET_DIZINI/$a.tamam"
    mesaj=$(cat "$DURUM_DIZINI/ozet/$a" 2>/dev/null || true)
    [[ -n "$mesaj" ]] || mesaj="$aciklama tamam"
    mesaj="$mesaj ($(( ($(date +%s) - bas + 59) / 60 )) dk)"
    bildir "$a" tamam "$mesaj" 100
    printf '%s  %s✓ %s%s\n' "$(zaman_damgasi)" "$R_YES" "$mesaj" "$R_SIF"
    return 0
  fi
  if [[ "$kod" == "10" ]]; then
    return 10   # yeniden başlatma gerekiyor
  fi
  if [[ "$kod" == "124" || "$kod" == "137" ]]; then
    mesaj="Zaman aşımı: '$aciklama' $(( sure / 60 )) dakikada bitmedi."$'\n'
  else
    mesaj="'$aciklama' başarısız (çıkış kodu $kod)."$'\n'
  fi
  # Kurulum doktoru: teşhisi Bengi'nin yapay zekasına sorar, yalnız güvenli listeden bir düzeltme seçtirir (doktor.py)
  if [[ "$KURU" != "1" && "${BENGI_DOKTOR:-1}" == "1" ]]; then
    local denenen secim sayi
    denenen="${DOKTOR_DENENEN[$a]:-}"
    sayi=$(tr ';' '\n' <<<"$denenen" | grep -c . || true)
    if (( sayi < 3 )); then
      secim=$(python3 "$KURULUM_DIZINI/doktor.py" adim "$a" "$gunluk" "$denenen" 2>/dev/null | tail -n1 || true)
      DOKTOR_DENENEN[$a]="${denenen};${secim}"
      case "$secim" in
        tekrar)
          uyar "Doktor: '$aciklama' yeniden deneniyor."
          sleep 15
          adim_calistir "$a" 1; return $? ;;
        lean_kapat)
          uyar "Doktor: Lean imajı atlanıyor, ispat aracı kapalı kalacak."
          kalici_yaz lean.arka '"yok"'
          adim_calistir "$a" 1; return $? ;;
        atla)
          if python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import doktor; sys.exit(0 if sys.argv[2] in doktor.ATLANABILIR else 1)' "$KURULUM_DIZINI" "$a"; then
            adim_imzasi "$a" > "$ISARET_DIZINI/$a.tamam"; durum_yaz "atlanan_$a" true
            bildir "$a" uyari "Atlandı: $(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import doktor; print(doktor.ATLANABILIR[sys.argv[2]])' "$KURULUM_DIZINI" "$a")"
            uyar "Doktor: '$aciklama' atlandı; kurulum devam ediyor."
            return 0
          fi ;;
      esac
    fi
  fi
  mesaj+="Son satırlar:"$'\n'"$(sed -e 's/\x1b\[[0-9;]*m//g' "$gunluk" | grep -v '^\s*$' | tail -n 20)"
  bildir "$a" hata "$mesaj"
  satir
  printf '%s%sKURULUM DURDU: %s%s\n' "$R_KIR" "$R_KAL" "$aciklama" "$R_SIF"
  printf 'Ayrıntılı günlük: %s\n' "$(readlink -f "$gunluk")"
  printf 'Sorunu giderdikten sonra aynı kurulum komutunu yeniden çalıştır; tamamlanan adımlar atlanır.\n'
  printf 'Yalnız bu adımı denemek için: sudo bash %s --adim %s\n' "$BETIK" "$a"
  satir
  return "$kod"
}

# Saat: köprü imzası 300 sn farkı kabul eder; saat kaymışsa Bengi'nin Date başlığına göre düzelt.
saati_esitle() {
  [[ "$KURU" == "1" ]] && return 0
  timedatectl set-ntp true >/dev/null 2>&1 || true
  local kok tarih uzak yerel fark
  kok=$(ayar_al bengi.kok 2>/dev/null || true)
  [[ -n "$kok" ]] || return 0
  tarih=$(curl -fsSI --max-time 10 "$kok/" 2>/dev/null | tr -d '\r' | awk -F': ' 'tolower($1)=="date"{print $2; exit}') || true
  [[ -n "$tarih" ]] || return 0
  uzak=$(date -d "$tarih" +%s 2>/dev/null || echo 0); yerel=$(date +%s)
  (( uzak > 0 )) || return 0
  fark=$(( uzak > yerel ? uzak - yerel : yerel - uzak ))
  if (( fark > 60 )); then
    uyar "Sunucu saati $fark saniye kaymış; düzeltiyorum."
    date -s "@$uzak" >/dev/null || true
  fi
}

devam_birimini_kaldir() {
  if [[ -f /etc/systemd/system/bengi-lab-kurulum-devam.service ]]; then
    systemctl disable bengi-lab-kurulum-devam.service >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/bengi-lab-kurulum-devam.service
    systemctl daemon-reload || true
  fi
}

yeniden_baslat_ve_devam_et() {
  local kip; kip=$(kip_al)
  cat > /etc/systemd/system/bengi-lab-kurulum-devam.service <<EOF
[Unit]
Description=Bengi Laboratuvarı kurulumu (yeniden başlatmadan sonra devam)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
Environment=BENGI_LAB_ARKADA=1
Environment=BENGI_LAB_KOK=$KOK
Environment=BENGI_RENK=1
ExecStart=/bin/bash $BETIK --kip $kip
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable bengi-lab-kurulum-devam.service >/dev/null
  bildir on_kontrol uyari "NVIDIA sürücüsü kuruldu. Sunucu yeniden başlıyor; kurulum açılınca kendiliğinden sürecek."
  satir
  printf '%s%sSunucu 15 saniye içinde yeniden başlıyor.%s\n' "$R_SAR" "$R_KAL" "$R_SIF"
  printf 'Bir şey yapman gerekmiyor: açılınca kurulum kaldığı yerden sürer, ilerlemeyi Bengi'"'"'de görürsün.\n'
  printf 'İstersen birkaç dakika sonra yeniden bağlanıp şunu yazarak izleyebilirsin: sudo tail -f %s\n' "$(readlink -f "$ANA_GUNLUK")"
  satir
  echo 0 > "$SONUC_DOSYASI"
  sleep 15
  systemctl reboot
  exit 0
}

# --------------------------------------------------------------------------- hazırlık (her çalışmada)
satir
printf '%s%sBengi Laboratuvarı kurulumu%s  %s\n' "$R_KAL" "$R_MAV" "$R_SIF" "$(date '+%Y-%m-%d %H:%M')"
[[ "$KURU" == "1" ]] && printf '%sKURU DENEME: sistem değiştirilmeyecek.%s\n' "$R_SAR" "$R_SIF"
devam_birimini_kaldir 2>/dev/null || true

if ! eksik=$(python3 "$KURULUM_DIZINI/ayar_arac.py" denetle); then
  hata "Ayar dosyası eksik ($AYAR): $eksik. Kurulum komutunu Bengi > Yönetim > Laboratuvar > Kur sayfasından yeniden al."
  exit 1
fi
python3 "$KURULUM_DIZINI/ayar_arac.py" uygula
chmod 600 "$AYAR" 2>/dev/null || true
[[ -n "$(durum_al ilk_baslangic 2>/dev/null)" ]] || durum_yaz ilk_baslangic "$CALISMA_BAS"
saati_esitle

# kip: komut satırı > önceki çalışma > ayar.json > asil
if [[ -z "$ISTENEN_KIP" ]]; then
  ISTENEN_KIP=$(durum_al istenen_kip 2>/dev/null || true)
  [[ -n "$ISTENEN_KIP" ]] || ISTENEN_KIP=$(ayar_al kip 2>/dev/null || true)
  [[ "$ISTENEN_KIP" == "deneme" ]] || ISTENEN_KIP="asil"
fi
durum_yaz istenen_kip "\"$ISTENEN_KIP\""
export BENGI_KIP="$ISTENEN_KIP"

if [[ "$BASTAN" == "1" ]]; then
  bilgi "Tamamlandı işaretleri siliniyor; adımlar baştan yapılacak (indirilmiş modeller ve veriler kalır)."
  rm -f "$ISARET_DIZINI"/*.tamam
fi

# --------------------------------------------------------------------------- adımlar
ARKA_PID=""
arka_adimi_baslat() {
  local a="$ARKA_ADIM"
  if adim_bitti_mi "$a"; then return 0; fi
  bilgi "$(adim_alan "$a" 3) arka planda hazırlanıyor (modeller inerken)."
  ( BENGI_RENK=0 adim_calistir "$a" >"$GUNLUK_DIZINI/$a.arka.log" 2>&1 ) &
  ARKA_PID=$!
}
arka_adimi_bekle() {
  [[ -n "$ARKA_PID" ]] || return 0
  if kill -0 "$ARKA_PID" 2>/dev/null; then
    bilgi "Arka plandaki $(adim_alan "$ARKA_ADIM" 3) adımının bitmesi bekleniyor."
  fi
  wait "$ARKA_PID" 2>/dev/null || true
  ARKA_PID=""
  if ! adim_bitti_mi "$ARKA_ADIM"; then
    uyar "Arka plandaki adım başarısız oldu; yeniden deniyorum."
    adim_calistir "$ARKA_ADIM" 1
  fi
}

if [[ -n "$TEK_ADIM" ]]; then
  if [[ "$TEK_ADIM" != "on_kontrol" ]] && [[ ! -s "$DURUM_DIZINI/kip" ]]; then
    adim_calistir on_kontrol
  fi
  set +e; adim_calistir "$TEK_ADIM" 1; kod=$?; set -e
  [[ "$kod" == "10" ]] && yeniden_baslat_ve_devam_et
  exit "$kod"
fi

for a in $(adim_adlari); do
  if [[ "$a" == "$ARKA_ADIM" || "$a" == "ajan" ]]; then arka_adimi_bekle; fi
  set +e; adim_calistir "$a"; kod=$?; set -e
  if [[ "$kod" == "10" ]]; then yeniden_baslat_ve_devam_et; fi
  if [[ "$kod" != "0" ]]; then exit "$kod"; fi
  if [[ "$a" == "docker" && "$KURU" != "1" ]]; then arka_adimi_baslat; fi
done

# --------------------------------------------------------------------------- özet
ilk=$(durum_al ilk_baslangic 2>/dev/null || echo "$CALISMA_BAS")
toplam_dk=$(( ($(date +%s) - ilk) / 60 )); bu_dk=$(( ($(date +%s) - CALISMA_BAS) / 60 ))
adres=$(ayar_al adres 2>/dev/null || true)
kip=$(kip_al)
satir
if [[ "$kip" == "deneme" ]]; then printf '%s%s  DENEME MODU  %s\n' "$R_SAR" "$R_KAL" "$R_SIF"; else printf '%s%s  ASIL KURULUM  %s\n' "$R_YES" "$R_KAL" "$R_SIF"; fi
printf '%sAdres:%s    %s\n' "$R_KAL" "$R_SIF" "${adres:-?}"
printf '%sKip:%s      %s\n' "$R_KAL" "$R_SIF" "$(tr '[:lower:]' '[:upper:]' <<<"$kip")"
printf '%sModeller:%s\n' "$R_KAL" "$R_SIF"
python3 - "$DURUM_DIZINI/secim.json" <<'PY' || true
import json, sys
try:
    s = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    s = {}
for rol, v in (s.get("roller") or {}).items():
    print(f"  {rol:<7} {v.get('hf') or v.get('not') or 'yok'}")
PY
printf '%sSüre:%s     bu çalışma %s dk, ilk başlangıçtan beri %s dk\n' "$R_KAL" "$R_SIF" "$bu_dk" "$toplam_dk"
satir
printf '%s%sBengi'"'"'de Laboratuvar açıldı.%s\n' "$R_YES" "$R_KAL" "$R_SIF"
printf 'Kapatmadan önce: Bengi > Yönetim > Laboratuvar > Kapanış ya da sudo bash %s/kapat.sh\n' "$KURULUM_DIZINI"
satir
exit 0
