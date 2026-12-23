#!/usr/bin/env bash
# Bengi Laboratuvarı: kurulu GPU sunucusunu bu depodaki son koda güncelle.
#
# Kullanım (sunucuda, deponun klasöründe):
#   sudo ./guncelle.sh            depodan son kodu çeker (git pull), sunucuya kopyalar, değişen adımları yeniden çalıştırır
#   sudo ./guncelle.sh --cekme    git pull yapmadan, klasördeki kodu kopyalar (elle değiştirdiysen)
#
# Yeni bir Bengi kurulum adresi gerekmez: bağlantı ayarı (/opt/bengi-lab/ayar.json) ilk kurulumdan kalır.
# Kurulum her adımın girdisini hatırlar; yalnız dosyası değişen adımlar (örn. ajan, modeller) yeniden çalışır.
set -euo pipefail

DEPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KOK=/opt/bengi-lab

[[ "$(id -u)" -eq 0 ]] || { echo "Root olarak çalıştır: sudo ./guncelle.sh" >&2; exit 1; }
[[ -f "$KOK/ayar.json" ]] || { echo "Bu sunucuda kurulum yok. Önce: sudo ./kur.sh \"<Bengi'nin kurulum adresi>\"" >&2; exit 1; }

if [[ "${1:-}" != "--cekme" ]]; then
  # Depo, onu klonlayan kullanıcının GitHub girişiyle çekilir (root'un değil)
  sahip="$(stat -c %U "$DEPO/.git")"
  echo "Depodan son kod çekiliyor ($sahip)..."
  if [[ "$sahip" != "root" ]]; then
    sudo -u "$sahip" git -C "$DEPO" pull --ff-only
  else
    git -C "$DEPO" pull --ff-only
  fi
fi
echo "Sürüm: $(git -C "$DEPO" log -1 --format='%h %s' 2>/dev/null || echo bilinmiyor)"

echo "Dosyalar $KOK altına kopyalanıyor..."
umask 022
tar -C "$DEPO/sunucu" --exclude=testler --exclude=__pycache__ --exclude='*.pyc' --exclude=.pytest_cache -cf - . | tar -C "$KOK" -xf -
find "$KOK" -name '*.sh' -exec chmod 755 {} +

echo "Değişen kurulum adımları çalıştırılıyor..."
exec bash "$KOK/kurulum/kur.sh"
