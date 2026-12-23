#!/usr/bin/env bash
# Ajan servisi: Python ortamı (uv ile), bağımlılıklar, systemd birimi bengi-lab-ajan, yerel sağlık.
set -Eeuo pipefail
# shellcheck source=../ortak.sh
source "$(dirname "$0")/../ortak.sh"
trap hata_izi ERR
ADIM=ajan

AJAN="$KOK/ajan"
VENV="$AJAN/.venv"
[[ -f "$AJAN/lab/ana.py" ]] || dur "Ajan kodu yok ($AJAN/lab/ana.py). Kurulum paketi eksik; komutu Bengi'den yeniden al."
[[ -f "$AJAN/gereksinimler.txt" ]] || dur "$AJAN/gereksinimler.txt yok."
gereksinimler=(-r "$AJAN/gereksinimler.txt")
if [[ -f "$AJAN/gereksinimler-araclar.txt" ]]; then
  gereksinimler+=(-r "$AJAN/gereksinimler-araclar.txt")
else
  uyar "gereksinimler-araclar.txt yok; araçların ek kütüphaneleri kurulmayacak."
fi
pysurum=$(surum_al python_ajan)
uv="$ARAC_VENV/bin/uv"

ilerleme 10 "Python $pysurum ortamı hazırlanıyor"
if [[ "$KURU" == "1" ]]; then
  echo "[kuru] $uv venv --python $pysurum $VENV && $uv pip install ${gereksinimler[*]}"
else
  export UV_CACHE_DIR="$KOK/onbellek/uv" UV_PYTHON_INSTALL_DIR="$KOK/onbellek/python"
  if [[ -x "$VENV/bin/python" ]] && ! "$VENV/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
    rm -rf "$VENV"
  fi
  if [[ ! -x "$VENV/bin/python" ]]; then
    if [[ -x "$uv" ]]; then
      "$uv" venv --quiet --python "$pysurum" --python-preference system "$VENV" \
        || "$uv" venv --quiet --python "$pysurum" --python-preference managed "$VENV"
    else
      python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
        || dur "Python 3.11 ya da üstü bulunamadı ve uv kurulu değil."
      python3 -m venv "$VENV"
    fi
  fi
  ilerleme 30 "Ajan bağımlılıkları kuruluyor"
  if [[ -x "$uv" ]]; then
    "$uv" pip install --quiet --python "$VENV/bin/python" "${gereksinimler[@]}"
  else
    "$VENV/bin/pip" install -q --upgrade pip
    "$VENV/bin/pip" install -q "${gereksinimler[@]}"
  fi
  "$VENV/bin/python" -c 'import fastapi, uvicorn, httpx; print("python", __import__("sys").version.split()[0])'
fi

ilerleme 70 "Ajan servisi başlatılıyor"
veri=$(ayar_al veri "$KOK/veri")
mkdir -p "$veri" "$KOK/gunluk"
sed "s#@@KOK@@#$KOK#g" "$KURULUM_DIZINI/sablonlar/bengi-lab-ajan.service" > /tmp/bengi-lab-ajan.service
if [[ "$KURU" == "1" ]]; then
  echo "[kuru] /etc/systemd/system/bengi-lab-ajan.service yazılır, servis başlatılır"
  ozet_yaz "Ajan servisi (kuru)."
  exit 0
fi
install -m 0644 /tmp/bengi-lab-ajan.service /etc/systemd/system/bengi-lab-ajan.service
rm -f /tmp/bengi-lab-ajan.service
systemctl daemon-reload
systemctl enable bengi-lab-ajan >/dev/null 2>&1
systemctl restart bengi-lab-ajan
if ! bekle_http "http://127.0.0.1:7000/api/saglik" 180 "Ajan servisi"; then
  journalctl -u bengi-lab-ajan -n 40 --no-pager | sed -e 's/\x1b\[[0-9;]*m//g' || true
  dur "Ajan servisi açılmadı."
fi
cevap=$(curl -fsS --max-time 30 http://127.0.0.1:7000/api/saglik)
python3 - "$cevap" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
print("Ajan sürümü:", d.get("surum"), "| model:", (d.get("saglik") or {}).get("model"))
print("Araçlar:", ", ".join(d.get("araclar") or []) or "yok")
for k in ("dusen_araclar", "modul_hatalari", "arac_hatalari"):
    if d.get(k):
        print(f"UYARI {k}: {json.dumps(d[k], ensure_ascii=False)[:600]}")
PY
surum=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("surum",""))' "$cevap")
durum_yaz ajan_surum "\"$surum\""
ozet_yaz "Ajan servisi çalışıyor (sürüm $surum)."
