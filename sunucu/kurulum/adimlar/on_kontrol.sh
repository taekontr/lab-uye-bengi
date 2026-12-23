#!/usr/bin/env bash
# Ön kontrol: işletim sistemi, GPU ve sürücü, VRAM, disk, bellek, internet; kipi belirler.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=on_kontrol

# --- işletim sistemi
# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" ]]; then
  dur "Bu kurulum Ubuntu 22.04 ya da 24.04 ister; bu sunucuda ${PRETTY_NAME:-bilinmeyen bir sistem} var. Hostinger panelinden işletim sistemini Ubuntu 24.04 seçip sunucuyu yeniden kur, sonra komutu tekrar çalıştır."
fi
case "${VERSION_ID:-}" in
  22.04|24.04) ;;
  *) dur "Ubuntu ${VERSION_ID:-?} desteklenmiyor; 22.04 ya da 24.04 gerekli (önerilen 24.04)." ;;
esac
if [[ "$(uname -m)" != "x86_64" ]]; then
  dur "İşlemci mimarisi $(uname -m); kurulum x86_64 sunucu ister."
fi
yaz "İşletim sistemi: $PRETTY_NAME, çekirdek $(uname -r)"

# --- GPU
nvidia_aygiti_var() {
  local v
  for v in /sys/bus/pci/devices/*/vendor; do
    [[ -r "$v" ]] && [[ "$(cat "$v")" == "0x10de" ]] && return 0
  done
  return 1
}

surucu_kur() {
  local neden="$1" n=""
  uyar "$neden NVIDIA sürücüsü kuruluyor (bu adım sunucuyu bir kez yeniden başlatır)."
  bildir "$ADIM" basladi "$neden NVIDIA sürücüsü kuruluyor; sonra sunucu yeniden başlayacak." 30
  apt_guncelle
  apt_kur ubuntu-drivers-common "linux-headers-$(uname -r)" || apt_kur ubuntu-drivers-common
  # En yüksek numaralı açık çekirdek modüllü sunucu sürücüsü (Blackwell kartlar açık modül ister)
  n=$(apt-cache search --names-only '^nvidia-driver-[0-9]+-server-open$' 2>/dev/null \
        | grep -oE 'nvidia-driver-[0-9]+' | grep -oE '[0-9]+' | sort -n | tail -n1 || true)
  if [[ -n "$n" ]]; then
    yaz "Seçilen sürücü: nvidia-driver-$n-server-open"
    if ! calistir ubuntu-drivers install --gpgpu "nvidia:${n}-server-open"; then
      apt_kur "nvidia-driver-${n}-server-open"
    fi
    apt_kur "nvidia-utils-${n}-server" || true
  else
    n=$(apt-cache search --names-only '^nvidia-driver-[0-9]+-open$' 2>/dev/null \
          | grep -oE 'nvidia-driver-[0-9]+' | grep -oE '[0-9]+' | sort -n | tail -n1 || true)
    [[ -n "$n" ]] || dur "Uygun NVIDIA sürücü paketi bulunamadı. Hostinger'ın GPU'lu Ubuntu imajını seçtiğinden emin ol."
    yaz "Seçilen sürücü: nvidia-driver-$n-open"
    apt_kur "nvidia-driver-${n}-open"
  fi
  # NVIDIA kalıcılık servisi: GPU'yu açılışta hazır tutar
  calistir systemctl enable nvidia-persistenced >/dev/null 2>&1 || true
  durum_yaz surucu_kuruldu "\"$n\""
  [[ "$KURU" == "1" ]] && { yaz "[kuru] burada sunucu yeniden başlatılırdı."; return 0; }
  exit 10
}

if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi -L >/dev/null 2>&1; then
  if [[ "$KURU" != "1" ]] && ! nvidia_aygiti_var; then
    dur "Bu sunucuda NVIDIA ekran kartı görünmüyor. Hostinger'da GPU'lu bir sunucu seçtiğinden emin ol."
  fi
  surucu_kur "NVIDIA sürücüsü yüklü değil."
fi

gpu_satiri=$(nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version,compute_cap --format=csv,noheader,nounits | head -n1)
gpu_sayisi=$(nvidia-smi -L | grep -c '^GPU' || true)
IFS=',' read -r GPU_AD VRAM_MB VRAM_KULLANIM SURUCU HESAP <<<"$gpu_satiri"
GPU_AD=$(xargs <<<"$GPU_AD"); VRAM_MB=$(xargs <<<"$VRAM_MB"); VRAM_KULLANIM=$(xargs <<<"$VRAM_KULLANIM")
SURUCU=$(xargs <<<"$SURUCU"); HESAP=$(xargs <<<"$HESAP")
CUDA=$(nvidia-smi | grep -oE 'CUDA Version: *[0-9]+\.[0-9]+' | grep -oE '[0-9]+\.[0-9]+' | head -n1 || true)
[[ -n "$CUDA" ]] || CUDA="0.0"
[[ "$VRAM_MB" =~ ^[0-9]+$ ]] || dur "nvidia-smi VRAM bilgisini okuyamadı: '$gpu_satiri'"
VRAM_GB=$(( VRAM_MB / 1024 ))
yaz "GPU: $GPU_AD, VRAM $VRAM_GB GB, sürücü $SURUCU (CUDA $CUDA, hesaplama $HESAP), GPU sayısı $gpu_sayisi"
if (( gpu_sayisi > 1 )); then
  uyar "Birden fazla GPU var; kurulum yalnız ilk GPU'yu (0) kullanır."
fi
bizim_kaplar=$(docker ps -q --filter "label=com.docker.compose.project=bengi-lab-modeller" 2>/dev/null || true)
if (( VRAM_KULLANIM > 2048 )) && [[ -z "$bizim_kaplar" ]]; then
  uyar "GPU belleğinin $VRAM_KULLANIM MB'ı başka bir süreçte kullanılıyor; model sunucuları sığmayabilir."
fi

# vLLM imajı: sürücünün desteklediği CUDA'ya göre
imaj=$(python3 - "$KURULUM_DIZINI/surumler.json" "$CUDA" <<'PY'
import json, sys
def v(x):
    return tuple(int(p) for p in x.split(".")[:2])
for s in json.load(open(sys.argv[1], encoding="utf-8"))["vllm_imajlar"]:
    if v(sys.argv[2]) >= v(s["cuda"]):
        print(s["imaj"]); break
PY
)
if [[ -z "$imaj" ]]; then
  surucu_kur "Sürücü $SURUCU (CUDA $CUDA) model sunucusu için eski."
  imaj=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["vllm_imajlar"][-1]["imaj"])' "$KURULUM_DIZINI/surumler.json")
fi
# Model sunucusu bir imajla açılamayıp sonrakine geçtiyse (modeller.py imaj_degistir) o seçim korunur
if [[ -s "$DURUM_DIZINI/vllm_imaj_zorla" ]]; then
  imaj=$(cat "$DURUM_DIZINI/vllm_imaj_zorla")
  yaz "Model sunucusu imajı daha önce değiştirildi, o kullanılıyor."
fi
printf '%s' "$imaj" > "$DURUM_DIZINI/vllm_imaj"
yaz "Model sunucusu imajı: $imaj"

# --- kip
istenen="${BENGI_KIP:-asil}"
kip="$istenen"
if [[ "$istenen" == "asil" ]] && (( VRAM_MB < 76000 )); then
  kip="deneme"
  buyuk_baslik "DENEME MODU" "$R_KIR"
  uyar "Asıl kurulum istendi ama bu GPU'da $VRAM_GB GB VRAM var (en az 80 GB gerekir). Kurulum DENEME kipine geçti."
  bildir "$ADIM" uyari "Asıl kurulum istendi ama GPU'da yalnız $VRAM_GB GB VRAM var (80 GB gerekir). DENEME kipine geçildi." 50
fi
if [[ "$kip" == "deneme" ]] && (( VRAM_MB < 15500 )); then
  dur "Deneme kipi için bile en az 16 GB VRAM gerekir; bu GPU'da $VRAM_GB GB var."
fi
onceki_kip=$(cat "$DURUM_DIZINI/kip" 2>/dev/null || true)
if [[ -n "$onceki_kip" && "$onceki_kip" != "$kip" ]]; then
  uyar "Kip değişti ($onceki_kip → $kip); model adımları yeniden yapılacak."
  rm -f "$ISARET_DIZINI/modeller.tamam" "$ISARET_DIZINI/indirme.tamam" "$ISARET_DIZINI/vllm.tamam"
fi
printf '%s' "$kip" > "$DURUM_DIZINI/kip"
kalici_yaz kip "\"$kip\""
if [[ "$kip" == "deneme" ]]; then buyuk_baslik "DENEME MODU"; else buyuk_baslik "ASIL KURULUM" "$R_YES"; fi

# --- disk, bellek, işlemci
mkdir -p "$KOK"
disk_gb=$(df -BG --output=avail "$KOK" | tail -n1 | tr -dc '0-9')
ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
cpu=$(nproc)
yaz "Boş disk: $disk_gb GB, RAM: $ram_gb GB, işlemci: $cpu çekirdek"
# Modeller, imajlar, takas ve veriler için kaba gereksinim (kesin hesap indirme adımında)
# Hostinger RTX PRO 6000 boyutları: 2 çekirdek 64 GB 100 GB, 16 çekirdek 32 GB 300 GB (önerilen) ...
# İsteğe bağlı modeller disk planında gerekirse bırakılır.
if [[ "$kip" == "asil" ]]; then en_az=80; oneri=130; ram_en_az=24; else en_az=55; oneri=90; ram_en_az=12; fi
if [[ ! -f "$ISARET_DIZINI/indirme.tamam" ]] && (( disk_gb < en_az )); then
  if [[ "$KURU" == "1" ]]; then uyar "Diskte $disk_gb GB boş (gerçek kurulumda en az $en_az GB gerekir)."
  else dur "Diskte $disk_gb GB boş yer var; bu kip için en az $en_az GB gerekir."; fi
fi
(( disk_gb >= oneri )) || uyar "Diskte $disk_gb GB boş; $oneri GB önerilir."
(( ram_gb >= ram_en_az )) || uyar "RAM $ram_gb GB; bu kip için en az $ram_en_az GB önerilir (takas alanı açılacak)."

# --- kod sandığı ve paralellik makineye göre: 2 çekirdekte aynı anda 1 genel kap (+ öncelikli kişiye ayrılı 1)
# Önerilen Hostinger boyutu 16 çekirdek, 32 GB RAM, 300 GB disk: 3 genel kap (+1 öncelikli), kap başına 3 çekirdek ve 3 GB.
# vLLM süreçleri ve Lean de RAM ister; kaplara RAM'in yaklaşık onda biri verilir.
kum_es=1; kum_cpu=1
if (( cpu >= 12 )); then kum_es=3; kum_cpu=3; elif (( cpu >= 8 )); then kum_es=2; kum_cpu=3; elif (( cpu >= 4 )); then kum_es=2; kum_cpu=1.5; fi
kum_ram=$(( ram_gb / 10 )); (( kum_ram < 3 )) && kum_ram=3; (( kum_ram > 12 )) && kum_ram=12
if (( ram_gb < 24 && kum_es > 1 )); then kum_es=1; fi
paralel=4; (( cpu <= 2 )) && paralel=3; (( cpu >= 12 )) && paralel=6
python3 "$KURULUM_DIZINI/ayar_arac.py" kalici kum.es_zamanli "$kum_es" >/dev/null
python3 "$KURULUM_DIZINI/ayar_arac.py" kalici kum.cpu "$kum_cpu" >/dev/null
python3 "$KURULUM_DIZINI/ayar_arac.py" kalici kum.ram_gb "$kum_ram" >/dev/null
python3 "$KURULUM_DIZINI/ayar_arac.py" kalici paralel_arac "$paralel" >/dev/null
python3 "$KURULUM_DIZINI/ayar_arac.py" kalici gece.paralel "$paralel" >/dev/null
yaz "Kod sandığı: aynı anda $kum_es genel kap (+1 öncelikli), kap başına $kum_cpu çekirdek ve $kum_ram GB; paralel alt ajan $paralel"

# --- internet
for u in https://huggingface.co https://registry-1.docker.io/v2/ https://pypi.org/simple/ https://registry.npmjs.org/; do
  if ! curl -sS -o /dev/null --max-time 15 "$u" 2>/dev/null; then
    if [[ "$KURU" == "1" ]]; then uyar "Erişilemedi: $u"; else dur "İnternete ya da $u adresine ulaşılamıyor."; fi
  fi
done

durum_yaz gpu "$(python3 -c 'import json,sys;print(json.dumps({"ad":sys.argv[1],"vram_mb":int(sys.argv[2]),"surucu":sys.argv[3],"cuda":sys.argv[4],"hesap":sys.argv[5],"sayi":int(sys.argv[6])}))' \
  "$GPU_AD" "$VRAM_MB" "$SURUCU" "$CUDA" "$HESAP" "$gpu_sayisi")"
kip_metin=$([[ "$kip" == "deneme" ]] && echo "DENEME" || echo "ASIL")
ozet_yaz "Kip: $kip_metin. GPU: $GPU_AD, $VRAM_GB GB VRAM, sürücü $SURUCU. Disk boş $disk_gb GB, RAM $ram_gb GB, $cpu çekirdek."
basari "Ön kontrol tamam."
