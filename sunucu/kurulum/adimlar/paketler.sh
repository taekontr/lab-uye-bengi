#!/usr/bin/env bash
# Temel paketler ve kurulumun kendi Python araç ortamı (huggingface_hub, uv).
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=paketler

# Sunucu birkaç gün yaşar: otomatik güncellemeler kurulum sırasında apt kilidini tutmasın, sürücüyü değiştirmesin.
calistir systemctl disable --now apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true
calistir systemctl stop unattended-upgrades >/dev/null 2>&1 || true

ilerleme 10 "Paket listesi güncelleniyor"
apt_guncelle
ilerleme 30 "Temel paketler kuruluyor"
apt_kur ca-certificates curl gnupg jq openssl python3 python3-venv python3-pip ufw pciutils util-linux \
  iproute2 tar xz-utils zstd coreutils procps lsb-release

ilerleme 70 "Kurulum araçları (huggingface_hub, uv) hazırlanıyor"
hf=$(surum_al pip.huggingface_hub); xet=$(surum_al pip.hf-xet); uvs=$(surum_al pip.uv)
if [[ ! -x "$ARAC_VENV/bin/python" ]]; then
  calistir python3 -m venv "$ARAC_VENV"
fi
calistir "$ARAC_VENV/bin/pip" install -q --upgrade pip
calistir "$ARAC_VENV/bin/pip" install -q "huggingface_hub==$hf" "hf-xet==$xet" "uv==$uvs"
if [[ "$KURU" != "1" ]]; then
  "$ARAC_VENV/bin/python" -c "import huggingface_hub; print('huggingface_hub', huggingface_hub.__version__)"
fi
ozet_yaz "Temel paketler ve kurulum araçları hazır."
