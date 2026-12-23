#!/usr/bin/env bash
# Bengi Laboratuvarı: GPU sunucusuna bu depodan kurulum.
#
# Kullanım (sunucuda, deponun klasöründe):
#   sudo ./kur.sh "https://uye.bengi.org.tr/laboratuvar/kur.php?t=...&kip=deneme"
#
# Adres, Bengi > Yönetim > Laboratuvar > Kur'da "Kurulum komutunu üret" ile çıkan komuttaki adrestir (24 saat geçerli,
# bir kez kullanılır). Dosyalar bu depodan gelir; Bengi yalnız bağlantı ayarını (ayar.json: Bengi adresi, Laboratuvar sırrı,
# model ve motor seçimi) verir. Ayar dosyası sırrı içerir: /opt/bengi-lab/ayar.json yalnız root okuyabilir.
set -euo pipefail

DEPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KOK=/opt/bengi-lab
adres="${1:-}"

kullanim() {
  echo "Kullanım: sudo ./kur.sh \"https://<bengi adresi>/laboratuvar/kur.php?t=...&kip=deneme\"" >&2
  echo "Adresi Bengi > Yönetim > Laboratuvar > Kur'da üretilen komuttan al." >&2
  exit 1
}

[[ "$(id -u)" -eq 0 ]] || { echo "Root olarak çalıştır: sudo ./kur.sh ..." >&2; exit 1; }
[[ "$adres" =~ ^https://[^[:space:]\"\']+/laboratuvar/kur\.php\?t=[A-Za-z0-9_-]+ ]] || kullanim
[[ -f "$DEPO/sunucu/kurulum/kur.sh" ]] || { echo "Depo eksik: sunucu/kurulum/kur.sh yok." >&2; exit 1; }
for k in curl python3 tar; do command -v "$k" >/dev/null 2>&1 || { echo "$k bulunamadı; önce: sudo apt-get install -y $k" >&2; exit 1; }; done

echo "Bengi'den kurulum ayarı alınıyor..."
gecici="$(mktemp)"; trap 'rm -f "$gecici"' EXIT
chmod 600 "$gecici"
if ! curl -fsSL --max-time 60 -o "$gecici" "${adres}&bicim=ayar"; then
  echo "Bengi'ye ulaşılamadı ya da adres geçersiz." >&2; exit 1
fi
if ! python3 - "$gecici" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    assert d["bengi"]["kok"] and len(d["bengi"]["sir"]) >= 32
except Exception:
    sys.exit(1)
PY
then
  # Bengi geçersiz istekte kısa bir hata betiği döner: içindeki mesajı göster
  sed -n 's/^echo //p' "$gecici" | head -3 >&2
  echo "Kurulum ayarı alınamadı. Bengi'de yeni kurulum komutu üretip yeniden dene." >&2
  exit 1
fi

kip="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["kip"])' "$gecici" 2>/dev/null || echo deneme)"
[[ "$adres" =~ kip=(asil|deneme) ]] && kip="${BASH_REMATCH[1]}"

echo "Dosyalar $KOK altına kopyalanıyor (bu depodan)..."
umask 022
mkdir -p "$KOK"
tar -C "$DEPO/sunucu" --exclude=testler --exclude=__pycache__ --exclude='*.pyc' --exclude=.pytest_cache -cf - . | tar -C "$KOK" -xf -
find "$KOK" -name '*.sh' -exec chmod 755 {} +
install -m 600 "$gecici" "$KOK/ayar.json"

echo "Kurulum başlıyor ($kip)..."
exec bash "$KOK/kurulum/kur.sh" --kip "$kip"
