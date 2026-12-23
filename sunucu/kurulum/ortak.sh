# shellcheck shell=bash disable=SC2034
# (SC2034: buradaki değişkenler bu dosyayı source eden betiklerde kullanılır)
# Bengi Laboratuvarı kurulumu: ortak yardımcılar. kur.sh ve adimlar/*.sh bunu "source" eder.

KURULUM_DIZINI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KOK="${BENGI_LAB_KOK:-/opt/bengi-lab}"
AYAR="${LAB_AYAR:-$KOK/ayar.json}"
ISARET_DIZINI="$KOK/.kurulum"
DURUM_DIZINI="$KOK/durum"
GUNLUK_DIZINI="$KOK/gunluk/kurulum"
KURU="${BENGI_KURU:-0}"
export BENGI_LAB_KOK="$KOK" LAB_AYAR="$AYAR" BENGI_KURU="$KURU"
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a PIP_DISABLE_PIP_VERSION_CHECK=1

if [[ -t 1 && -z "${NO_COLOR:-}" ]] || [[ "${BENGI_RENK:-0}" == "1" ]]; then
  R_KAL=$'\e[1m'; R_KIR=$'\e[31m'; R_YES=$'\e[32m'; R_SAR=$'\e[33m'; R_MAV=$'\e[36m'; R_SIF=$'\e[0m'
else
  R_KAL=""; R_KIR=""; R_YES=""; R_SAR=""; R_MAV=""; R_SIF=""
fi

zaman_damgasi() { date '+%H:%M:%S'; }
yaz()    { printf '%s  %s\n' "$(zaman_damgasi)" "$*"; }
bilgi()  { printf '%s  %s%s%s\n' "$(zaman_damgasi)" "$R_MAV" "$*" "$R_SIF"; }
basari() { printf '%s  %s%s%s\n' "$(zaman_damgasi)" "$R_YES" "$*" "$R_SIF"; }
uyar()   { printf '%s  %sUYARI: %s%s\n' "$(zaman_damgasi)" "$R_SAR" "$*" "$R_SIF" >&2; }
hata()   { printf '%s  %sHATA: %s%s\n' "$(zaman_damgasi)" "$R_KIR" "$*" "$R_SIF" >&2; }

# Adım betiği içinde kesin hata: mesajı basar ve çıkar (kur.sh son satırları Bengi'ye gönderir).
dur() { hata "$*"; exit 1; }

# bildir <adim> <durum> <mesaj> [yuzde]   Bengi'ye adım olayı. Hiçbir zaman kurulumu durdurmaz.
bildir() {
  python3 "$KURULUM_DIZINI/kopru.py" adim "$1" "$2" "${3:-}" "${4:-}" || true
}

# ilerleme <yuzde> <mesaj>   Çalışan adımın ilerlemesi (durum basladi, yüzde ile).
ilerleme() {
  bilgi "$2 (%$1)"
  bildir "${ADIM:-kurulum}" basladi "$2" "$1"
}

# calistir <komut...>   Kuru kipte yalnız yazar, değilse çalıştırır.
calistir() {
  if [[ "$KURU" == "1" ]]; then
    printf '[kuru] %s\n' "$*"
    return 0
  fi
  "$@"
}

ayar_al()  { python3 "$KURULUM_DIZINI/ayar_arac.py" al "$@"; }
durum_al() { python3 "$KURULUM_DIZINI/ayar_arac.py" durum_al "$@"; }
kalici_yaz() { python3 "$KURULUM_DIZINI/ayar_arac.py" kalici "$1" "$2"; }
durum_yaz()  { python3 "$KURULUM_DIZINI/ayar_arac.py" durum_yaz "$1" "$2"; }

surum_al() {
  python3 - "$KURULUM_DIZINI/surumler.json" "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for p in sys.argv[2].split("."):
    d = d[p]
print(d if isinstance(d, str) else json.dumps(d))
PY
}

# Bu çalışmadaki kip (on_kontrol yazar): asil | deneme
kip_al() {
  if [[ -s "$DURUM_DIZINI/kip" ]]; then cat "$DURUM_DIZINI/kip"; else echo "${BENGI_KIP:-asil}"; fi
}

# apt_kur <paket...>   apt kilidini bekler, sessiz kurar.
apt_kur() {
  calistir apt-get -o DPkg::Lock::Timeout=900 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
    install -y --no-install-recommends "$@"
}
apt_guncelle() {
  calistir apt-get -o DPkg::Lock::Timeout=900 -o Acquire::Retries=3 update -y
}

# bekle_http <url> <saniye> [aciklama]   200 dönene kadar bekler.
bekle_http() {
  local url="$1" sure="$2" ne="${3:-$1}" bas
  bas=$(date +%s)
  while true; do
    if curl -fsS -o /dev/null --max-time 5 "$url" 2>/dev/null; then return 0; fi
    if (( $(date +%s) - bas >= sure )); then
      hata "$ne $sure saniyede hazır olmadı."
      return 1
    fi
    sleep 3
  done
}

# Ubuntu sürümü (22.04, 24.04 ...)
os_surumu() { . /etc/os-release && echo "${VERSION_ID:-}"; }
os_kod_adi() { . /etc/os-release && echo "${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"; }

# Docker compose kısayolu
dc_modeller() { docker compose -p bengi-lab-modeller -f "$KOK/compose/modeller.yml" "$@"; }
dc_hizmetler() { docker compose -p bengi-lab-hizmet -f "$KOK/compose/hizmetler.yml" "$@"; }

# Adım özeti: kur.sh adım bitince bunu "tamam" mesajı olarak Bengi'ye gönderir.
ozet_yaz() {
  mkdir -p "$DURUM_DIZINI/ozet"
  printf '%s' "$*" > "$DURUM_DIZINI/ozet/${ADIM:-kurulum}"
}

# Arka plan araçlarının Python ortamı (huggingface_hub, uv)
ARAC_VENV="$KOK/.arac"
arac_python() { echo "$ARAC_VENV/bin/python"; }

hata_izi() {
  local kod=$? satir="${BASH_LINENO[0]:-?}" komut="${BASH_COMMAND:-?}"
  hata "Komut başarısız (çıkış $kod, satır $satir): $komut"
  exit "$kod"
}

# buyuk_baslik <metin>   ekranda göze çarpan çerçeveli başlık
buyuk_baslik() {
  local m="$1" renk="${2:-$R_SAR}" uzun cizgi
  uzun=$(( ${#m} * 2 + 7 ))
  cizgi=$(printf '█%.0s' $(seq 1 "$uzun"))
  local aralikli
  # shellcheck disable=SC2001
  aralikli=$(sed 's/./& /g' <<<"$m")
  printf '\n%s%s%s\n%s██  %s %s██%s\n%s%s%s\n\n' "$renk$R_KAL" "$cizgi" "$R_SIF" "$renk$R_KAL" "$aralikli" "" "$R_SIF" "$renk$R_KAL" "$cizgi" "$R_SIF"
}

# CUDA sürümü karşılaştırma: surum_buyuk_esit 13.2 12.9 → 0 (doğru)
surum_buyuk_esit() {
  [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" == "$1" ]]
}
