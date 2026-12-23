#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2034  # dogrula ifadeleri (ve içlerindeki $kod) eval ile sonradan açılır
# kur.sh'yi ubuntu:24.04 kabında GPU'suz "kuru" kipte uçtan uca koşturur: sahte nvidia-smi (24 GB), sahte Hugging Face,
# imzayı bağımsız doğrulayan sahte Bengi. Sonra yarıda kalan kurulumun aynı komutla kaldığı yerden sürdüğünü dener.
#   bash laboratuvar/sunucu/kurulum/testler/kur_kuru_testi.sh
set -Eeuo pipefail
TESTLER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUNUCU="$(cd "$TESTLER/../.." && pwd)"
SIR=$(printf 'ab%.0s' $(seq 1 32))
GECICI=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null || true; [[ -n "${TEST_SAKLA:-}" ]] || rm -rf "$GECICI"' EXIT
bos_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
PB=$(bos_port); PH=$(bos_port)
python3 "$TESTLER/sahte_bengi.py" "$PB" "$SIR" "$GECICI/olaylar.jsonl" & 
python3 "$TESTLER/sahte_hf.py" "$PH" &
sleep 1

# kur.php'nin yaptığı gibi: sunucu ağacını /opt/bengi-lab altına aç, ayar.json'u yaz
KOK="$GECICI/opt/bengi-lab"
mkdir -p "$KOK"
cp -R "$SUNUCU"/. "$KOK"/
rm -rf "$KOK/kurulum/testler"
cat > "$KOK/ayar.json" <<JSON
{"bengi": {"kok": "http://127.0.0.1:$PB", "sir": "$SIR"},
 "modeller": {"ana": {"baglam": 131072, "baglam_oncelikli": 262144}}}
JSON

docker build -q -t bengi-kur-test - >/dev/null <<'DOCKER'
FROM ubuntu:24.04
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 curl openssl iproute2 ca-certificates >/dev/null && rm -rf /var/lib/apt/lists/*
DOCKER

kos() {
  docker run --rm --network host -v "$KOK:/opt/bengi-lab" -v "$TESTLER/sahte_nvidia_smi:/usr/local/bin/nvidia-smi:ro" \
    -e HF_ENDPOINT="http://127.0.0.1:$PH" -e BENGI_GENEL_IP=203.0.113.7 -e SAHTE_VRAM_MB=24564 -e SAHTE_HESAP=8.9 \
    -e NO_COLOR=1 -e BENGI_KURU_GONDER=1 bengi-kur-test bash /opt/bengi-lab/kurulum/kur.sh --kuru "$@"
}
basarisiz=0
dogrula() { if eval "$2"; then echo "  ✓ $1"; else echo "  ✗ $1"; basarisiz=1; fi; }

echo "== 1) kuru kurulum, asıl kip istendi ama GPU 24 GB"
kos --kip asil > "$GECICI/cikti1.txt" 2>&1 && kod=0 || kod=$?
tail -n 25 "$GECICI/cikti1.txt"
dogrula "çıkış kodu 0" '[[ $kod == 0 ]]'
dogrula "ekranda DENEME MODU" 'grep -q "D E N E M E   M O D U" "$GECICI/cikti1.txt"'
dogrula "kip deneme yazıldı" '[[ $(cat "$KOK/durum/kip") == deneme ]]'
dogrula "ayar.json kip deneme" 'python3 -c "import json,sys; sys.exit(0 if json.load(open(\"$KOK/ayar.json\"))[\"kip\"]==\"deneme\" else 1)"'
dogrula "bütün adımların işareti var" 'for a in on_kontrol paketler takas guvenlik_duvari docker modeller indirme vllm imajlar searxng vendor ajan caddy gozcu saglik; do [[ -f "$KOK/.kurulum/$a.tamam" ]] || exit 1; done'
dogrula "ana model Qwen3-14B-AWQ seçildi" 'grep -q "Qwen/Qwen3-14B-AWQ" "$KOK/durum/secim.json"'
dogrula "compose dosyası yazıldı" '[[ -s "$KOK/compose/modeller.yml" ]] && grep -q "lab-ana" "$KOK/compose/modeller.yml"'
python3 - "$GECICI/olaylar.jsonl" > "$GECICI/olay_ozet.txt" <<'PY'
import json, sys
o = [json.loads(x) for x in open(sys.argv[1]) if x.strip()]
print("olay", len(o), "gecersiz", sum(1 for x in o if not x["gecerli"]))
for x in o:
    g = x["govde"]
    if g.get("eylem") == "adim" and g["durum"] in ("tamam", "uyari", "hata"):
        print(g["adim"], g["durum"], g.get("mesaj", "")[:110].replace("\n", " "))
PY
cat "$GECICI/olay_ozet.txt"
dogrula "bütün köprü imzaları geçerli" 'grep -q "gecersiz 0" "$GECICI/olay_ozet.txt"'
dogrula "VRAM uyarısı Bengi'ye gitti" 'grep -q "on_kontrol uyari .*DENEME" "$GECICI/olay_ozet.txt"'
dogrula "15 adımın tamamı Bengi'ye tamam" '[[ $(grep -cE "^[a-z_]+ tamam" "$GECICI/olay_ozet.txt") -ge 15 ]]'

echo "== 2) aynı komut yeniden: tamamlanan adımlar atlanır"
kos > "$GECICI/cikti2.txt" 2>&1 && kod=0 || kod=$?
dogrula "çıkış kodu 0" '[[ $kod == 0 ]]'
grep -E "▶|daha önce" "$GECICI/cikti2.txt" | sed "s/^/    /"
dogrula "13 adım atlandı" '[[ $(grep -c "daha önce tamamlandı" "$GECICI/cikti2.txt") == 13 ]]'

echo "== 3) ana model adayı yokken hata, sonra düzeltip kaldığı yerden devam"
python3 - "$KOK/ayar.json" <<'PY'
import json, sys
a = json.load(open(sys.argv[1])); a["deneme_adaylar"] = {"ana": ["Yok/Boyle-Bir-Model"]}
json.dump(a, open(sys.argv[1], "w"))
PY
: > "$GECICI/olaylar.jsonl"
kos --bastan > "$GECICI/cikti3.txt" 2>&1 && kod=0 || kod=$?
dogrula "çıkış kodu sıfır değil" '[[ $kod != 0 ]]'
dogrula "ekranda KURULUM DURDU" 'grep -q "KURULUM DURDU" "$GECICI/cikti3.txt"'
dogrula "Bengi'ye modeller hata ve son satırlar" 'grep -q "\"adim\": \"modeller\", \"durum\": \"hata\".*Son satırlar.*uygun aday bulunamadı" "$GECICI/olaylar.jsonl"'
dogrula "hata mesajında sır yok" '! grep -q "$SIR" "$GECICI/olaylar.jsonl"'
dogrula "sonraki adımların işareti yok" '[[ ! -f "$KOK/.kurulum/indirme.tamam" && -f "$KOK/.kurulum/docker.tamam" ]]'
python3 - "$KOK/ayar.json" <<'PY'
import json, sys
a = json.load(open(sys.argv[1])); a.pop("deneme_adaylar"); json.dump(a, open(sys.argv[1], "w"))
PY
kos > "$GECICI/cikti4.txt" 2>&1 && kod=0 || kod=$?
dogrula "düzeltince çıkış kodu 0" '[[ $kod == 0 ]]'
dogrula "önceki adımlar atlandı (paketler, docker)" 'grep -q "Temel paketler (daha önce tamamlandı)" "$GECICI/cikti4.txt" && grep -q "NVIDIA Container Toolkit (daha önce tamamlandı)" "$GECICI/cikti4.txt"'
dogrula "modeller adımı yeniden koştu" 'grep -q "▶ Modellerin ön kontrolü" "$GECICI/cikti4.txt"'

echo "== 4) tek adım: --adim vendor"
kos --adim vendor > "$GECICI/cikti5.txt" 2>&1 && kod=0 || kod=$?
dogrula "tek adım çalıştı" '[[ $kod == 0 ]] && grep -q "▶ Önizleme kütüphaneleri" "$GECICI/cikti5.txt" && ! grep -q "▶ Temel paketler" "$GECICI/cikti5.txt"'

echo "== 5) kur.php bozuk ayar yazarsa nazik hata"
echo '{"bengi": {"kok": "", "sir": ""}}' > "$KOK/ayar.json"
kos > "$GECICI/cikti6.txt" 2>&1 && kod=0 || kod=$?
dogrula "ayar eksik hatası" '[[ $kod != 0 ]] && grep -q "Ayar dosyası eksik" "$GECICI/cikti6.txt"'

if [[ "$basarisiz" == 0 ]]; then echo "KURU UÇTAN UCA TEST: GEÇTİ"; else echo "KURU UÇTAN UCA TEST: BAŞARISIZ"; exit 1; fi
