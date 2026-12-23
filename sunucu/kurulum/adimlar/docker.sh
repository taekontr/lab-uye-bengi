#!/usr/bin/env bash
# Docker Engine (resmi depo) ve NVIDIA Container Toolkit; GPU'nun kaplardan görüldüğünü sınar.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=docker

kod_adi=$(os_kod_adi)
mimari=$(dpkg --print-architecture)

if docker version >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  yaz "Docker zaten kurulu: $(docker version --format '{{.Server.Version}}'), compose $(docker compose version --short)"
else
  ilerleme 10 "Docker kuruluyor"
  calistir install -m 0755 -d /etc/apt/keyrings
  calistir curl -fsSL --retry 3 https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  calistir chmod a+r /etc/apt/keyrings/docker.asc
  satir="deb [arch=$mimari signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $kod_adi stable"
  if [[ "$KURU" == "1" ]]; then echo "[kuru] /etc/apt/sources.list.d/docker.list: $satir"; else echo "$satir" > /etc/apt/sources.list.d/docker.list; fi
  apt_guncelle
  apt_kur docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# Docker günlükleri diski doldurmasın; iç ağ adresleri Hostinger ağıyla çakışmasın
if [[ "$KURU" != "1" ]]; then
  python3 - <<'PY'
import json, os
yol = "/etc/docker/daemon.json"
d = {}
if os.path.exists(yol):
    try:
        d = json.load(open(yol))
    except Exception:
        d = {}
d.setdefault("log-driver", "json-file")
d.setdefault("log-opts", {"max-size": "20m", "max-file": "3"})
os.makedirs("/etc/docker", exist_ok=True)
json.dump(d, open(yol, "w"), indent=2)
PY
fi

if command -v nvidia-ctk >/dev/null 2>&1 && dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
  yaz "NVIDIA Container Toolkit zaten kurulu: $(nvidia-ctk --version | head -n1)"
else
  ilerleme 50 "NVIDIA Container Toolkit kuruluyor"
  calistir curl -fsSL --retry 3 https://nvidia.github.io/libnvidia-container/gpgkey -o /tmp/nvidia-ctk.gpg.asc
  calistir gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg /tmp/nvidia-ctk.gpg.asc
  if [[ "$KURU" == "1" ]]; then
    echo "[kuru] /etc/apt/sources.list.d/nvidia-container-toolkit.list yazılır"
  else
    curl -fsSL --retry 3 https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
      | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
      > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  fi
  apt_guncelle
  apt_kur nvidia-container-toolkit
fi
calistir nvidia-ctk runtime configure --runtime=docker >/dev/null
calistir systemctl enable docker >/dev/null 2>&1
calistir systemctl restart docker
if [[ "$KURU" != "1" ]]; then
  for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
fi

ilerleme 80 "GPU'nun kaplardan görüldüğü sınanıyor"
imaj=$(surum_al deneme_imaj)
if [[ "$KURU" == "1" ]]; then
  echo "[kuru] docker run --rm --gpus all $imaj nvidia-smi -L"
else
  docker pull -q "$imaj" >/dev/null
  if ! cikti=$(docker run --rm --gpus all "$imaj" nvidia-smi -L 2>&1); then
    echo "$cikti"
    # Konteyner tipi sunucuda (LXC benzeri) cgroup aygıt izni verilemez: toolkit'te no-cgroups açılıp yeniden denenir
    ctk_ayar=/etc/nvidia-container-runtime/config.toml
    if [[ -f "$ctk_ayar" ]] && grep -qiE 'cgroup|permission|operation not permitted|bpf' <<<"$cikti"; then
      uyar "Kap GPU'yu cgroup izni yüzünden göremedi; konteyner sunucu ayarına (no-cgroups) geçiliyor."
      nvidia-ctk config --in-place --set nvidia-container-cli.no-cgroups=true >/dev/null 2>&1 \
        || sed -i 's/^#\?\s*no-cgroups\s*=.*/no-cgroups = true/' "$ctk_ayar"
      systemctl restart docker
      for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
      # no-cgroups ile aygıt dosyaları kaba elle verilir
      aygitlar=()
      for a in /dev/nvidia*; do [[ -c "$a" ]] && aygitlar+=(--device "$a"); done
      if cikti=$(docker run --rm --gpus all "${aygitlar[@]}" "$imaj" nvidia-smi -L 2>&1); then
        kalici_yaz docker.gpu_aygitlari true
        echo "$cikti"
        ozet_yaz "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?'), GPU kaplardan görülüyor (konteyner ayarıyla)."
        exit 0
      fi
      echo "$cikti"
    fi
    dur "Kap içinden GPU görülemedi. NVIDIA sürücüsü ile Container Toolkit uyumsuz olabilir; sunucuyu yeniden başlatıp komutu tekrar çalıştırmayı dene."
  fi
  echo "$cikti"
fi
ozet_yaz "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?'), GPU kaplardan görülüyor."
