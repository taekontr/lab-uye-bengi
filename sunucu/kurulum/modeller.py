#!/usr/bin/env python3
"""Model ön kontrolü, indirme, VRAM planı, vLLM compose dosyası ve sıralı başlatma.

  python3 modeller.py kontrol     her rolün aday listesinden Hugging Face'te var ve erişilebilir olan ilkini seçer
  python3 modeller.py indir       seçilenleri /opt/bengi-lab/modeller altına indirir (araç venv'iyle çalıştırılır)
  python3 modeller.py plan        VRAM payları, bağlam uzunlukları ve bayraklarla compose/modeller.yml yazar
  python3 modeller.py baslat      vLLM servislerini sırayla açar, sağlıklarını bekler, gerekirse planı düzeltir
  python3 modeller.py ozet        seçimi ve planı ekrana yazar

Ortam: BENGI_LAB_KOK (/opt/bengi-lab), HF_ENDPOINT (https://huggingface.co), HF_TOKEN (ya da KOK/.hf_token),
BENGI_KURU=1 (yalnız yazar), BENGI_VRAM_MB (test için VRAM).
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
import ayar_arac
import doktor  # noqa: E402
import kopru  # noqa: E402

KOK = Path(os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab"))
DURUM = KOK / "durum"
MODEL_DIZINI = KOK / "modeller"
COMPOSE = KOK / "compose" / "modeller.yml"
SECIM = DURUM / "secim.json"
PLAN = DURUM / "plan.json"
KURU = os.environ.get("BENGI_KURU") == "1"
HF = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
ROLLER = ("ana", "ispat", "ocr", "koruma", "gomme")
GIB = 1024 ** 3

AGIRLIK_DESENLERI = ["*.safetensors", "*.safetensors.index.json"]
EK_DESENLER = ["*.json", "*.jinja", "*.txt", "*.model", "*.tiktoken", "tokenizer*", "*.py", "merges.txt", "vocab*"]
BIN_DESENLERI = ["*.bin", "*.bin.index.json"]


def yaz(m: str) -> None:
    print(time.strftime("%H:%M:%S") + "  " + m, flush=True)


def bildir(durum: str, mesaj: str, yuzde=None, adim: str | None = None) -> None:
    kopru.adim(adim or os.environ.get("ADIM", "modeller"), durum, mesaj, yuzde)


def jdosya(p: Path, vars_=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return vars_


def jyaz(p: Path, veri) -> None:
    ayar_arac.yaz_atomik(str(p), veri, 0o600)


def modeller_json() -> dict:
    return json.loads((BURASI / "modeller.json").read_text(encoding="utf-8"))


def kip() -> str:
    p = DURUM / "kip"
    if p.exists():
        k = p.read_text().strip()
        if k in ("asil", "deneme"):
            return k
    return os.environ.get("BENGI_KIP", "asil")


# ----------------------------------------------------------------------------- Hugging Face
MOTORLAR = ("vllm", "vllm_hizli", "llamacpp")


def motor(secim: dict | None = None) -> str:
    """Ana modelin motoru: vllm (tam, derlemeli), vllm_hizli (derlemesiz, --enforce-eager), llamacpp (GGUF, llama-server).
    Seçim dosyasında yazılıysa o (geri düşüş sonrası), yoksa ayar.json > motor."""
    m = str((secim or {}).get("motor") or ayar_arac.ayar().get("motor") or "vllm")
    return m if m in MOTORLAR else "vllm"


def llama_imaj(islemci: bool = False) -> str:
    """Sürücünün CUDA sürümüne uyan llama.cpp sunucu imajı (surumler.json > llamacpp_imajlar); işlemci için CPU imajı."""
    sj = json.loads((BURASI / "surumler.json").read_text())
    if islemci:
        return sj.get("llamacpp_islemci_imaj") or "ghcr.io/ggml-org/llama.cpp:server"
    liste = sj.get("llamacpp_imajlar") or []
    try:
        cuda = tuple(int(x) for x in str((ayar_arac.durum().get("gpu") or {}).get("cuda") or "0").split(".")[:2])
    except ValueError:
        cuda = (0,)
    for x in liste:
        if cuda >= tuple(int(y) for y in str(x.get("cuda") or "0").split(".")[:2]):
            return x["imaj"]
    return liste[-1]["imaj"] if liste else "ghcr.io/ggml-org/llama.cpp:server-cuda"


def llama_baglam(kullanilabilir_gb: float, boyut: int, mj: dict) -> tuple[int, int, int]:
    """llama.cpp: kalan VRAM'e göre toplam bağlam, paralel yuva sayısı ve yuva başına bağlam."""
    g = mj.get("gguf") or {}
    kvb = int(g.get("kv_bayt_token") or 65536)
    kv_gb = kullanilabilir_gb - boyut / GIB - float(g.get("ek_gb") or 2.5)
    toplam = int(max(0.0, kv_gb) * GIB / kvb * 0.9) // 1024 * 1024
    toplam = min(toplam, int(g.get("baglam_ust") or 262144) * int(g.get("en_cok_paralel") or 4))
    paralel = max(1, min(int(g.get("en_cok_paralel") or 4), toplam // int(g.get("yuva_hedef") or 65536)))
    return toplam, paralel, min(int(g.get("baglam_ust") or 262144), toplam // paralel)


def gguf_dosyasi(repo: str, etiketler: list[str]) -> tuple[dict | None, str]:
    """Depoda etiket sırasıyla ilk uyan GGUF (tek dosya ya da parçalı). Dönüş: (bilgi, neden)."""
    kod, bilgi = hf_json(f"/api/models/{repo}?blobs=true")
    if kod != 200 or not isinstance(bilgi, dict):
        return None, f"Hugging Face'te yok ya da erişilemiyor (HTTP {kod or 'bağlantı'})"
    if bilgi.get("gated") and not kopru.hf_anahtari():
        return None, "kilitli, anahtar yok"
    dosyalar = {x["rfilename"]: int(x.get("size") or 0) for x in bilgi.get("siblings") or []
                if isinstance(x, dict) and str(x.get("rfilename", "")).lower().endswith(".gguf")}
    for etiket in etiketler:
        e = re.escape(etiket.lower())
        tek = [a for a in dosyalar if "/" not in a and "mtp" not in a.lower() and re.search(rf"[-.]{e}\.gguf$", a.lower())]
        if tek:
            a = sorted(tek, key=len)[0]
            return {"hf": repo, "dosya": a, "desenler": [a], "dosyalar": {a: dosyalar[a]}, "boyut": dosyalar[a],
                    "sha": bilgi.get("sha"), "nicem": etiket}, ""
    return None, "uygun GGUF dosyası yok"


def kucuk_gguf_sec(k: str, mj: dict) -> tuple[dict, list[str]]:
    """motor=llamacpp: koruma ve gömme modelleri işlemcide (llama.cpp) çalışır; GPU'da tek süreç (ana) kalır."""
    secilen, nedenler = {}, []
    for rol, t in ((mj.get("gguf") or {}).get("islemci") or {}).items():
        for repo in t.get("adaylar") or []:
            v, neden = gguf_dosyasi(repo, t.get("nicem") or ["Q8_0"])
            if v:
                v["ek"] = list(t.get("ek") or [])
                secilen[rol] = v
                break
            nedenler.append(f"{rol} {repo}: {neden}")
    return secilen, nedenler


def gguf_sec(k: str, kullanilabilir_gb: float, mj: dict) -> tuple[dict | None, list[str]]:
    """GGUF adaylarından (sansürsüz önce) bu VRAM'e en az bağlamla sığan en kaliteli nicemlemeyi seçer."""
    g = mj.get("gguf") or {}
    en_az = int(g.get("en_az_baglam") or 32768)
    nedenler: list[str] = []
    for repo in (g.get("adaylar") or {}).get(k) or []:
        kod, bilgi = hf_json(f"/api/models/{repo}?blobs=true")
        if kod != 200 or not isinstance(bilgi, dict):
            nedenler.append(f"{repo}: Hugging Face'te yok ya da erişilemiyor (HTTP {kod or 'bağlantı'})")
            continue
        if bilgi.get("gated") and not kopru.hf_anahtari():
            nedenler.append(f"{repo}: kilitli, anahtar yok")
            continue
        dosyalar = {x["rfilename"]: int(x.get("size") or 0) for x in bilgi.get("siblings") or []
                    if isinstance(x, dict) and str(x.get("rfilename", "")).lower().endswith(".gguf")}
        bulundu = False
        for etiket in g.get("nicem_sirasi") or []:
            e = re.escape(etiket.lower())
            tek = [a for a in dosyalar if "/" not in a and "mtp" not in a.lower() and re.search(rf"-{e}\.gguf$", a.lower())]
            parca = [a for a in dosyalar if "mtp" not in a.lower() and re.search(rf"-{e}-0*\d+-of-0*\d+\.gguf$", a.lower())]
            if tek:
                adlar = [sorted(tek, key=len)[0]]
            elif parca:
                kok_ad = re.sub(r"-0*\d+-of-0*\d+\.gguf$", "", sorted(parca)[0], flags=re.I)
                adlar = sorted(a for a in parca if a.startswith(kok_ad))
            else:
                continue
            bulundu = True
            boyut = sum(dosyalar[a] for a in adlar)
            toplam, paralel, yuva = llama_baglam(kullanilabilir_gb, boyut, mj)
            if yuva < en_az:
                continue
            return ({"hf": repo, "dosya": adlar[0], "desenler": adlar, "dosyalar": {a: dosyalar[a] for a in adlar},
                     "boyut": boyut, "sha": bilgi.get("sha"), "nicem": etiket}, nedenler)
        nedenler.append(f"{repo}: " + ("bu GPU'ya sığan nicemleme yok" if bulundu else "uygun GGUF dosyası yok"))
    return None, nedenler


def _istek(url: str, yontem: str = "GET", zaman: float = 20.0):
    basliklar = {"User-Agent": "bengi-lab-kurulum"}
    t = kopru.hf_anahtari()
    if t:
        basliklar["Authorization"] = "Bearer " + t
    req = urllib.request.Request(url, method=yontem, headers=basliklar)
    return urllib.request.urlopen(req, timeout=zaman)


def hf_json(yol: str) -> tuple[int, object]:
    for deneme in range(3):
        try:
            with _istek(HF + yol) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and deneme < 2:
                time.sleep(3 * (deneme + 1))
                continue
            return e.code, None
        except Exception:
            if deneme < 2:
                time.sleep(3)
                continue
            return 0, None
    return 0, None


def hf_dosya(repo: str, ad: str) -> tuple[int, bytes | None]:
    url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(ad)}"
    for deneme in range(3):
        try:
            with _istek(url, zaman=30) as r:
                return r.status, r.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and deneme < 2:
                time.sleep(3 * (deneme + 1))
                continue
            return e.code, None
        except Exception:
            if deneme < 2:
                time.sleep(3)
                continue
            return 0, None
    return 0, None


def _eslesir(ad: str, desenler: list[str]) -> bool:
    import fnmatch
    taban = ad.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(ad, d) or fnmatch.fnmatch(taban, d) for d in desenler)


def indirilecekler(dosyalar: list[dict]) -> tuple[list[str], int]:
    """İndirme desenleri ve toplam bayt. safetensors varsa .bin/.pt alınmaz; alt klasörler (original/ vb.) alınmaz."""
    ust = [d for d in dosyalar if "/" not in d.get("rfilename", "")]
    st = [d for d in ust if _eslesir(d["rfilename"], ["*.safetensors"])]
    desenler = list(EK_DESENLER) + (AGIRLIK_DESENLERI if st else BIN_DESENLERI)
    # MTP (taslak tahmin) ağırlıkları iner ama vLLM onları spekülatif kod çözme açılmadıkça yüklemez: belleğe sayılmaz
    toplam = sum(int(d.get("size") or 0) for d in ust if _eslesir(d["rfilename"], desenler)
                 and "mtp" not in d["rfilename"].lower())
    return desenler, toplam


def metin_config(cfg: dict) -> dict:
    """Görsel-dil modellerinde dil modeli ayarı text_config altındadır."""
    for k in ("text_config", "llm_config", "language_config"):
        if isinstance(cfg.get(k), dict) and cfg[k].get("num_hidden_layers"):
            alt = dict(cfg[k])
            alt.setdefault("max_position_embeddings", cfg.get("max_position_embeddings"))
            return alt
    return cfg


def kv_bayt_token(cfg: dict, kv_bayt: int = 2) -> int:
    """Token başına KV önbellek baytı (tam dikkat katmanları; ihtiyatlı)."""
    c = metin_config(cfg)
    katman = int(c.get("num_hidden_layers") or 32)
    turler = c.get("layer_types")
    if isinstance(turler, list) and turler:
        tam = sum(1 for t in turler if "full" in str(t) or str(t) == "attention")
        if tam:
            katman = tam
    bas = int(c.get("num_attention_heads") or 32)
    kvbas = int(c.get("num_key_value_heads") or bas)
    hd = int(c.get("head_dim") or (int(c.get("hidden_size") or 4096) // max(1, bas)))
    return 2 * katman * kvbas * hd * kv_bayt


def rope_olcekli(cfg: dict) -> dict | None:
    """Modelin kendi ayarında zaten bir bağlam uzatması (yarn vb.) varsa onu döner."""
    c = metin_config(cfg)
    for k in ("rope_scaling", "rope_parameters"):
        rs = c.get(k) or cfg.get(k)
        if isinstance(rs, dict) and rs.get("factor") and str(rs.get("rope_type") or rs.get("type") or "") not in ("", "default"):
            return rs
    return None


def yerel_sinir(cfg: dict) -> int:
    c = metin_config(cfg)
    n = int(c.get("max_position_embeddings") or cfg.get("max_position_embeddings") or 32768)
    rs = rope_olcekli(cfg)
    if rs and rs.get("original_max_position_embeddings"):
        n = max(n, int(rs["original_max_position_embeddings"] * float(rs["factor"])))
    return n


def yarn_ayari(cfg: dict, hedef: int, eski_bicim: bool = False) -> tuple[dict | None, int]:
    """Qwen ailesi için YaRN bağlam uzatması: (hf_overrides, ulaşılabilir en büyük bağlam)."""
    c = metin_config(cfg)
    yerel = int(c.get("max_position_embeddings") or 32768)
    if rope_olcekli(cfg) or not str(c.get("model_type") or "").lower().startswith("qwen") or hedef <= yerel:
        return None, min(hedef, yerel_sinir(cfg))
    asil = 32768 if yerel == 40960 else yerel        # Qwen3: 40960 = 32768 bağlam + 8192 çıktı payı
    carpan = float(min(4, max(2, math.ceil(hedef / asil))))
    ust = int(asil * carpan)
    teta = c.get("rope_theta") or (c.get("rope_parameters") or {}).get("rope_theta") or cfg.get("rope_theta")
    p = {"rope_type": "yarn", "factor": carpan, "original_max_position_embeddings": asil}
    if teta:
        p["rope_theta"] = teta
    anahtar = "rope_scaling" if eski_bicim else "rope_parameters"
    return {anahtar: p}, min(hedef, ust)


def sablon_cozumle(repo: str, dosya_adlari: set[str], cfg: dict) -> dict:
    """Ana model için araç çağrısı ve düşünme ayrıştırıcısını sohbet şablonundan çıkarır."""
    sablon = ""
    if "chat_template.jinja" in dosya_adlari:
        k, b = hf_dosya(repo, "chat_template.jinja")
        if k == 200 and b:
            sablon = b.decode("utf-8", "replace")
    if not sablon and "tokenizer_config.json" in dosya_adlari:
        k, b = hf_dosya(repo, "tokenizer_config.json")
        if k == 200 and b:
            try:
                ct = json.loads(b.decode("utf-8")).get("chat_template") or ""
                sablon = ct if isinstance(ct, str) else json.dumps(ct)
            except Exception:
                pass
    tur = str(metin_config(cfg).get("model_type") or cfg.get("model_type") or "").lower()
    arac, dusunme = None, None
    if "<function=" in sablon:
        arac = "qwen3_coder"
    elif "<tool_call>" in sablon:
        arac = "hermes"
    elif "mistral" in tur:
        arac = "mistral"
    elif "llama" in tur:
        arac = "llama3_json"
    if tur.startswith("qwen") or "<think>" in sablon:
        dusunme = "qwen3" if (tur.startswith("qwen") or "enable_thinking" in sablon) else "deepseek_r1"
    if tur.startswith("qwen") and not arac:
        arac = "hermes"
    return {"arac": arac or "hermes", "dusunme": dusunme, "dusunme_anahtari": "enable_thinking" in sablon}


def model_denetle(repo: str, rol: str) -> dict:
    """{'ok': bool, 'neden': str, ...bilgi}"""
    if not re.fullmatch(r"[A-Za-z0-9][\w.\-]*/[\w.\-]+", repo or ""):
        return {"ok": False, "neden": "geçersiz ad"}
    kod, bilgi = hf_json(f"/api/models/{repo}?blobs=true")
    if kod in (401, 404):
        return {"ok": False, "neden": "Hugging Face'te yok ya da erişim izni yok"}
    if kod != 200 or not isinstance(bilgi, dict):
        return {"ok": False, "neden": f"Hugging Face cevap vermedi (HTTP {kod or 'bağlantı hatası'})"}
    kilitli = bilgi.get("gated")
    kod_c, ham = hf_dosya(repo, "config.json")
    if kod_c in (401, 403):
        if kilitli:
            return {"ok": False, "neden": "erişim izni gerekiyor (Hugging Face'te lisansı kabul edip HF_TOKEN ver)"}
        return {"ok": False, "neden": "erişilemiyor (HTTP %s)" % kod_c}
    if kod_c != 200 or not ham:
        return {"ok": False, "neden": "config.json okunamadı (HTTP %s)" % (kod_c or "bağlantı hatası")}
    try:
        cfg = json.loads(ham.decode("utf-8"))
    except Exception:
        return {"ok": False, "neden": "config.json bozuk"}
    dosyalar = [s for s in (bilgi.get("siblings") or []) if isinstance(s, dict) and s.get("rfilename")]
    adlar = {s["rfilename"] for s in dosyalar}
    if not any(_eslesir(a, ["*.safetensors", "*.bin"]) for a in adlar if "/" not in a):
        return {"ok": False, "neden": "ağırlık dosyası yok"}
    desenler, boyut = indirilecekler(dosyalar)
    sonuc = {"ok": True, "hf": repo, "boyut": boyut, "desenler": desenler,
             "sha": bilgi.get("sha"), "kilitli": bool(kilitli),
             "config": {k: v for k, v in cfg.items() if k in (
                 "architectures", "model_type", "num_hidden_layers", "num_attention_heads", "num_key_value_heads",
                 "head_dim", "hidden_size", "max_position_embeddings", "rope_scaling", "rope_parameters", "rope_theta",
                 "layer_types",
                 "text_config", "vision_config", "quantization_config", "torch_dtype")},
             "dosyalar": {s["rfilename"]: int(s.get("size") or 0) for s in dosyalar if "/" not in s["rfilename"]}}
    if rol == "ana":
        sonuc["sablon"] = sablon_cozumle(repo, adlar, cfg)
    nicem = json.dumps(cfg.get("quantization_config") or {}).lower()
    if "fp4" in nicem:
        sonuc["fp4"] = True   # NVFP4: yalnız Blackwell (hesaplama 10.0 ve üstü) çalıştırır
    sonuc["gorsel"] = bool(cfg.get("vision_config")) or any("VL" in a or "Vision" in a for a in cfg.get("architectures") or [])
    return sonuc


# ----------------------------------------------------------------------------- kontrol
def adaylar(rol: str, k: str, ayar: dict, mj: dict) -> list[str]:
    def liste(x) -> list[str]:
        if isinstance(x, str):
            return [x] if x.strip() else []
        if isinstance(x, list):
            return [str(i) for i in x if str(i).strip()]
        return []
    if k == "deneme":
        ozel = liste(((ayar.get("deneme_adaylar") or {}).get(rol)))
        return ozel or liste(mj["adaylar"]["deneme"].get(rol))
    m = (ayar.get("modeller") or {}).get(rol) or {}
    return liste(m.get("adaylar")) or liste(m.get("hf")) or liste(mj["adaylar"]["asil"].get(rol))


def kontrol() -> int:
    mj = modeller_json()
    ayar = ayar_arac.ayar()
    k = kip()
    roller: dict[str, dict] = {}
    raporlar = []
    vram_belli = bool((ayar_arac.durum().get("gpu") or {}).get("vram_mb") or os.environ.get("BENGI_VRAM_MB"))
    ana_nedenler: list[str] = []
    for rol in ROLLER:
        liste = adaylar(rol, k, ayar, mj)
        if not liste:
            roller[rol] = {"hf": None, "not": "bu kipte yok"}
            continue
        secilen = None
        nedenler = []
        alternatifler = []
        for aday in liste:
            yaz(f"{rol}: {aday} denetleniyor")
            s = model_denetle(aday, rol)
            if s["ok"]:
                if secilen is None:
                    secilen = s
                    if rol not in ("koruma", "ana"):
                        break      # ana ve koruma için VRAM'e sığan aday gerekebilir: kalanlar da denetlenir
                else:
                    alternatifler.append(s)
                continue
            nedenler.append(f"{aday}: {s['neden']}")
            yaz(f"  {aday}: {s['neden']}")
        if secilen and alternatifler:
            secilen["alternatifler"] = alternatifler
        if secilen:
            roller[rol] = secilen
            gb = secilen["boyut"] / GIB
            raporlar.append(f"{rol}: {secilen['hf']} ({gb:.1f} GB)")
            ek = "" if secilen["hf"] == liste[0] else " (önceki adaylar: " + "; ".join(nedenler) + ")"
            if rol == "ana" and vram_belli:
                ana_nedenler = nedenler   # ana model VRAM planından sonra tek mesajla bildirilir
            else:
                bildir("basladi", f"{rol} modeli seçildi: {secilen['hf']}, {gb:.1f} GB{ek}", None)
            yaz(f"  seçildi: {secilen['hf']} ({gb:.1f} GB)")
        else:
            roller[rol] = {"hf": None, "not": "aday bulunamadı", "nedenler": nedenler}
            if rol in mj["zorunlu"]:
                metin = (f"{rol} modeli için uygun aday bulunamadı. Denenenler: " + "; ".join(nedenler)
                         + ". Bengi > Yönetim > Laboratuvar'da aday listesini düzelt ya da gerekiyorsa HF_TOKEN ver.")
                print("HATA: " + metin, flush=True)
                return 1
            bildir("uyari", f"{rol} modeli için aday bulunamadı; bu özellik kapalı kalacak. " + "; ".join(nedenler))
    # Deneme kipinde (ya da ispat modeli yoksa) ispat aracı ana modelle çalışır
    if not roller["ispat"].get("hf"):
        roller["ispat"] = {"hf": None, "ortak": "ana", "not": "ana modeli paylaşır"}
    if not roller["ocr"].get("hf"):
        roller["ocr"] = {"hf": None, "not": "kapalı"}
    secim = {"kip": k, "roller": roller, "zaman": int(time.time())}
    # VRAM'e sığmayacak isteğe bağlı modeller boşuna inmesin: planı şimdiden dene
    if vram_belli:
        ana_adaylari = [roller["ana"]] + list(roller["ana"].get("alternatifler") or [])
        try:
            hesap = float(str((ayar_arac.durum().get("gpu") or {}).get("hesap") or "0"))
        except ValueError:
            hesap = 0.0
        # Sıradaki ilk aday, başka bir modeli (ispat, OCR) kapatmadan sığıyorsa seçilir; hiçbiri öyle sığmıyorsa
        # sığan ilk aday. Böylece büyük bir ana model, küçüğü varken ispat ya da OCR modelini kapattırmaz.
        uygunlar, son_hata = [], ""
        for aday in ana_adaylari:
            if aday.get("fp4") and hesap < 10.0:
                ana_nedenler.append(f"{aday['hf']}: FP4 biçiminde, bu GPU çalıştıramaz (Blackwell gerekir)")
                continue
            roller["ana"] = dict(aday, alternatifler=[])
            try:
                pl = plan_olustur(secim)
            except SystemExit as e:
                son_hata = str(e)
                ana_nedenler.append(f"{aday['hf']}: bu GPU'ya sığmıyor")
                continue
            kayip = [r for r, y in (pl.get("secim_degisti") or {}).items() if not y.get("hf")]
            uygunlar.append((aday, pl, kayip))
            if not kayip:
                break
            ana_nedenler.append(f"{aday['hf']}: sığıyor ama {', '.join(kayip)} modelini kapattırıyor")
        if not uygunlar:
            print(son_hata or "HATA: ana model adaylarından hiçbiri bu GPU'da çalışmıyor.", flush=True)
            return 1
        aday, on_plan, kayip = next((u for u in uygunlar if not u[2]), uygunlar[0])
        roller["ana"] = dict(aday, alternatifler=[])
        # Seçilen model bu vLLM sürümünde açılmazsa sırayla denenecek adaylar (baslat > sonraki_ana)
        sira = ana_adaylari.index(aday)
        secim["ana_yedekler"] = [dict(x, alternatifler=[]) for x in ana_adaylari[sira + 1:]
                                 if not (x.get("fp4") and hesap < 10.0)]
        raporlar = [x for x in raporlar if not x.startswith("ana:")]
        raporlar.insert(0, f"ana: {aday['hf']} ({aday['boyut'] / GIB:.1f} GB)")
        if kayip:   # kayıplı aday seçildiyse "kapattırıyor" notu ondan sonrakilere aitti
            ana_nedenler = [x for x in ana_nedenler if not x.startswith(aday["hf"] + ":")]
        ek = (" (önceki adaylar: " + "; ".join(ana_nedenler) + ")") if ana_nedenler else ""
        bildir("basladi", f"ana modeli seçildi: {aday['hf']}, {aday['boyut'] / GIB:.1f} GB{ek}", None)
        for rol, yeni in (on_plan.get("secim_degisti") or {}).items():
            eski_hf = roller[rol].get("hf")
            roller[rol] = yeni
            raporlar = [x for x in raporlar if not x.startswith(rol + ":")]
            if yeni.get("hf"):
                raporlar.append(f"{rol}: {yeni['hf']} ({yeni['boyut'] / GIB:.1f} GB)")
                bildir("uyari", f"{rol} modeli VRAM için {eski_hf} yerine {yeni['hf']} oldu.")
            else:
                bildir("uyari", f"{rol} modeli ({eski_hf}) VRAM'e sığmıyor; bu kurulumda kapalı"
                       + (", ispat aracı ana modelle çalışacak." if rol == "ispat" else "."))
    secim["motor"] = motor()
    secim.pop("gguf_kucuk", None)
    if secim["motor"] == "llamacpp":
        kucuk, knedenler = kucuk_gguf_sec(k, mj)
        kucuk = {r_: v for r_, v in kucuk.items() if (roller.get(r_) or {}).get("hf")}
        if kucuk:
            secim["gguf_kucuk"] = kucuk
            bildir("basladi", "İşlemcide (llama.cpp) çalışacak küçük modeller: "
                   + ", ".join(f"{r_}: {v['dosya']}" for r_, v in kucuk.items()), None)
        if knedenler:
            bildir("uyari", "Bazı küçük modeller işlemciye taşınamadı, GPU'da kalacak: " + "; ".join(knedenler)[:500])
        gg, gnedenler = None, ["GPU belleği bilinmiyor"]
        if vram_belli:
            try:
                pl = plan_olustur(dict(secim, motor="llamacpp_on"))
                kalan = pl["vram_gb"] * (pl["butce"] - sum(v["pay"] for r_, v in pl["servisler"].items() if r_ != "ana"))
                gg, gnedenler = gguf_sec(k, kalan, mj)
            except SystemExit as e:
                gnedenler = [str(e)]
        if gg:
            secim["gguf"] = gg
            raporlar = [x for x in raporlar if not x.startswith("ana:")]
            raporlar.insert(0, f"ana (llama.cpp): {gg['hf']} {gg['nicem']} ({gg['boyut'] / GIB:.1f} GB)")
            bildir("basladi", f"ana model llama.cpp ile açılacak: {gg['dosya']} ({gg['boyut'] / GIB:.1f} GB)"
                   + ((" (önceki adaylar: " + "; ".join(gnedenler) + ")") if gnedenler else ""), None)
        else:
            secim["motor"] = "vllm_hizli"
            bildir("uyari", "llama.cpp için uygun GGUF bulunamadı (" + "; ".join(gnedenler)[:600]
                   + "); ana model vLLM ile derlemesiz açılacak.")
    # Disk planı: Hostinger'ın GPU sunucusunda 100 GB disk var. İmajlar ve veriler için payı ayırıp sığmayan
    # isteğe bağlı modelleri sırayla bırak: önce OCR, sonra ayrı ispat modeli (ispat aracı ana modelle çalışır),
    # sonra koruma modelinin küçük adayına geç.
    disk_plani(secim, raporlar)
    for rol in roller:
        roller[rol].pop("alternatifler", None)
    jyaz(SECIM, secim)  # kuru kipte de yazılır: sonraki adımlar planı gösterebilsin
    ayar_yaz(secim, mj)
    print("Seçilen modeller: " + ", ".join(raporlar), flush=True)
    (DURUM / "ozet").mkdir(parents=True, exist_ok=True)
    (DURUM / "ozet" / "modeller").write_text("Seçilen modeller: " + ", ".join(raporlar), encoding="utf-8")
    return 0


def imaj_payi_gb(k: str) -> float:
    """vLLM imajı (~22 GB açılmış), kum (~9), lean ve Mathlib (~7), SearXNG ve Caddy, veriler ve günlükler."""
    return 42.0 if k == "asil" else 40.0


def ram_gb() -> float:
    if os.environ.get("BENGI_RAM_GB"):
        return float(os.environ["BENGI_RAM_GB"])
    try:
        for satir in open("/proc/meminfo", encoding="utf-8"):
            if satir.startswith("MemTotal:"):
                return int(satir.split()[1]) / 1048576
    except Exception:
        pass
    return 64.0


def disk_plani(secim: dict, raporlar: list) -> None:
    roller = secim["roller"]
    try:
        MODEL_DIZINI.mkdir(parents=True, exist_ok=True)
        bos = shutil.disk_usage(MODEL_DIZINI).free
    except Exception:
        return
    if os.environ.get("BENGI_DISK_GB"):           # testlerde disk taklidi
        bos = int(float(os.environ["BENGI_DISK_GB"]) * GIB)

    def inmis(v: dict) -> int:
        y = model_yolu(v["hf"]) if v.get("hf") else None
        return _klasor_boyutu(y) if y and y.exists() else 0

    def gereken() -> float:
        return sum(max(0, int(v.get("boyut") or 0) - inmis(v)) for v in indirilecek_modeller(secim)) * 1.05

    butce = bos - imaj_payi_gb(secim.get("kip", "asil")) * GIB
    notlar = []
    # RAM: her vLLM süreci birkaç GB sistem belleği ister. 24 GB altında (örn. 8 çekirdek 16 GB) OCR süreci açılmaz;
    # taranmış sayfalar ana model görsel okuyabiliyorsa onunla, okuyamıyorsa "okunamadı" listesiyle kalır.
    if ram_gb() < 24 and roller.get("ocr", {}).get("hf"):
        notlar.append(f"OCR modeli ({roller['ocr']['hf']}), RAM {ram_gb():.0f} GB olduğu için")
        roller["ocr"] = {"hf": None, "not": "RAM yetmedi"}
    if gereken() > butce and roller.get("ocr", {}).get("hf"):
        notlar.append(f"OCR modeli ({roller['ocr']['hf']})")
        roller["ocr"] = {"hf": None, "not": "disk yetmedi"}
    if gereken() > butce and roller.get("ispat", {}).get("hf"):
        notlar.append(f"ayrı ispat modeli ({roller['ispat']['hf']}); ispat aracı ana modelle çalışacak")
        roller["ispat"] = {"hf": None, "ortak": "ana", "not": "disk yetmedi, ana modeli paylaşır"}
    if gereken() > butce and roller.get("koruma", {}).get("hf"):
        kucukler = sorted([a for a in roller["koruma"].get("alternatifler") or [] if a.get("boyut")],
                          key=lambda a: a["boyut"])
        if kucukler and kucukler[0]["boyut"] < (roller["koruma"].get("boyut") or 0):
            notlar.append(f"koruma modeli {roller['koruma']['hf']} yerine {kucukler[0]['hf']}")
            roller["koruma"] = dict(kucukler[0])
    if notlar:
        metin = (f"Sunucu boyutuna göre (disk {bos / GIB:.0f} GB boş, RAM {ram_gb():.0f} GB) bırakılanlar: "
                 + "; ".join(notlar) + ".")
        bildir("uyari", metin)
        yaz(metin)
        raporlar[:] = [x for x in raporlar if x.split(":")[0] not in ("ocr", "ispat", "koruma")]
        for rol in ("ispat", "ocr", "koruma"):
            v = roller.get(rol) or {}
            if v.get("hf"):
                raporlar.append(f"{rol}: {v['hf']} ({(v.get('boyut') or 0) / GIB:.1f} GB)")
    if gereken() > butce:
        yaz(f"Uyarı: modeller için {gereken() / GIB:.0f} GB, kullanılabilir {max(0, butce) / GIB:.0f} GB; "
            "indirme adımı disk yetmezse duracak.")


def ayar_yaz(secim: dict, mj: dict) -> None:
    port = mj["portlar"]
    r = secim["roller"]
    for rol in ROLLER:
        v = r.get(rol) or {}
        taban = f"modeller.{rol}"
        if rol == "ispat" and v.get("ortak") == "ana":
            ayar_arac.kalici(taban + ".url", f"http://127.0.0.1:{port['ana']}/v1")
            ayar_arac.kalici(taban + ".ad", "lab-ana")
            ayar_arac.kalici(taban + ".hf", r["ana"].get("hf") or "")
            ayar_arac.kalici(taban + ".ortak", "ana")
            continue
        if not v.get("hf"):
            ayar_arac.kalici(taban + ".hf", "")
            ayar_arac.kalici(taban + ".url", "")
            if rol == "ocr":
                ayar_arac.kalici(taban + ".acik", False)
            continue
        ayar_arac.kalici(taban + ".hf", v["hf"])
        ayar_arac.kalici(taban + ".url", f"http://127.0.0.1:{port[rol]}/v1")
        ayar_arac.kalici(taban + ".ad", f"lab-{rol}")
        if rol == "ispat":
            ayar_arac.kalici(taban + ".ortak", None)
        if rol == "ocr":
            ayar_arac.kalici(taban + ".acik", True)
        if rol == "ana":
            gg = secim.get("gguf") if motor(secim) == "llamacpp" else None
            if gg:
                ayar_arac.kalici(taban + ".hf", gg["hf"] + "/" + gg["dosya"])
            # llama.cpp'de görsel için ayrı mmproj dosyası gerekir; şimdilik yalnız metin
            ayar_arac.kalici(taban + ".gorsel", bool(v.get("gorsel")) and not gg)


# ----------------------------------------------------------------------------- indirme
def _klasor_boyutu(p: Path) -> int:
    t = 0
    for kok, _, dosyalar in os.walk(p):
        for d in dosyalar:
            try:
                t += os.lstat(os.path.join(kok, d)).st_size
            except OSError:
                pass
    return t


def indirilecek_modeller(secim: dict) -> list[dict]:
    goruldu, liste = set(), []
    lc = motor(secim) == "llamacpp"
    gg = secim.get("gguf") if lc else None
    kucuk = (secim.get("gguf_kucuk") or {}) if lc else {}
    for v in ([gg] if gg else []) + list(kucuk.values()):
        if v["hf"] not in goruldu:
            goruldu.add(v["hf"])
            liste.append(v)
    for rol in ROLLER:
        if (gg and rol == "ana") or rol in kucuk:
            continue   # GGUF olarak iner; vLLM (safetensors) sürümü yalnız geri düşüşte iner
        v = (secim.get("roller") or {}).get(rol) or {}
        if v.get("hf") and v["hf"] not in goruldu:
            goruldu.add(v["hf"])
            liste.append(v)
    return liste


def model_yolu(repo: str) -> Path:
    return MODEL_DIZINI / repo


def tamam_mi(v: dict) -> bool:
    hedef = model_yolu(v["hf"])
    isaret = hedef / ".bengi-tamam"
    if not isaret.exists():
        return False
    for ad, boyut in (v.get("dosyalar") or {}).items():
        if _eslesir(ad, v.get("desenler") or []) and boyut and _eslesir(ad, ["*.safetensors", "*.bin", "*.gguf"]):
            f = hedef / ad
            if not f.exists() or f.stat().st_size != boyut:
                return False
    return True


def indir(snapshot=None) -> int:
    secim = jdosya(SECIM)
    if not secim:
        print("HATA: önce model ön kontrolü yapılmalı (secim.json yok).", flush=True)
        return 1
    modeller = indirilecek_modeller(secim)
    toplam = sum(int(v.get("boyut") or 0) for v in modeller)
    MODEL_DIZINI.mkdir(parents=True, exist_ok=True)
    mevcut = sum(_klasor_boyutu(model_yolu(v["hf"])) for v in modeller if model_yolu(v["hf"]).exists())
    kalan = max(0, toplam - mevcut)
    yaz(f"İndirilecek: {len(modeller)} model, toplam {toplam / GIB:.1f} GB (şu an diskte {mevcut / GIB:.1f} GB)")
    bos = shutil.disk_usage(MODEL_DIZINI).free
    pay = imaj_payi_gb(secim.get("kip", "asil")) * GIB  # vLLM, kum ve lean imajları ile veriler için
    if KURU:
        yaz(f"[kuru] diskte {bos / GIB:.0f} GB boş; gereken {(kalan * 1.05 + pay) / GIB:.0f} GB")
        for v in modeller:
            yaz(f"[kuru] {v['hf']} → {model_yolu(v['hf'])}")
        return 0
    if bos < kalan * 1.05 + pay:
        print(f"HATA: diskte {bos / GIB:.0f} GB boş; modeller için {kalan / GIB:.0f} GB ve imajlar için "
              f"{pay / GIB:.0f} GB daha gerekir.", flush=True)
        return 1
    if snapshot is None:
        from huggingface_hub import snapshot_download as snapshot  # araç venv'inde
    os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    hatalar: dict[str, str] = {}
    bitti = threading.Event()

    def izle() -> None:
        onceki, onceki_t = mevcut, time.monotonic()
        while not bitti.wait(30):
            simdi = sum(_klasor_boyutu(model_yolu(v["hf"])) for v in modeller if model_yolu(v["hf"]).exists())
            t = time.monotonic()
            hiz = max(0.0, (simdi - onceki) / max(1.0, t - onceki_t)) / 1024 ** 2
            onceki, onceki_t = simdi, t
            yuzde = min(99, int(100 * simdi / max(1, toplam)))
            kalan_dk = ((toplam - simdi) / (hiz * 1024 ** 2) / 60) if hiz > 0.5 else None
            ek = f", yaklaşık {math.ceil(kalan_dk)} dk kaldı" if kalan_dk is not None else ""
            m = f"{simdi / GIB:.1f} / {toplam / GIB:.1f} GB indi ({hiz:.0f} MB/sn{ek})"
            yaz(m)
            bildir("basladi", m, yuzde, adim="indirme")

    def tek(v: dict) -> None:
        repo = v["hf"]
        if tamam_mi(v):
            yaz(f"{repo} zaten inmiş.")
            return
        son_hata = None
        for deneme in range(4):
            try:
                snapshot(repo_id=repo, local_dir=str(model_yolu(repo)), allow_patterns=v.get("desenler"),
                         max_workers=8, token=kopru.hf_anahtari() or None, revision=v.get("sha") or None,
                         endpoint=HF if HF != "https://huggingface.co" else None)
                if not tamam_mi_dosyalar(v):
                    raise RuntimeError("inen dosyaların boyutu beklenenle uyuşmuyor")
                (model_yolu(repo) / ".bengi-tamam").write_text(json.dumps({"sha": v.get("sha"), "zaman": int(time.time())}))
                yaz(f"{repo} indi.")
                return
            except Exception as e:  # ağ hatası: kaldığı yerden yeniden dene
                son_hata = f"{type(e).__name__}: {str(e)[:300]}"
                yaz(f"{repo} indirilirken hata ({deneme + 1}. deneme): {son_hata}")
                time.sleep(10 * (deneme + 1))
        hatalar[repo] = son_hata or "bilinmeyen hata"

    def tamam_mi_dosyalar(v: dict) -> bool:
        hedef = model_yolu(v["hf"])
        for ad, boyut in (v.get("dosyalar") or {}).items():
            if boyut and _eslesir(ad, ["*.safetensors", "*.bin"]) and _eslesir(ad, v.get("desenler") or []):
                f = hedef / ad
                if not f.exists() or f.stat().st_size != boyut:
                    return False
        return True

    izleyici = threading.Thread(target=izle, daemon=True)
    izleyici.start()
    is_parcaciklari = [threading.Thread(target=tek, args=(v,)) for v in modeller]
    for t in is_parcaciklari:
        t.start()
    for t in is_parcaciklari:
        t.join()
    bitti.set()
    if hatalar:
        for repo, h in hatalar.items():
            print(f"HATA: {repo} indirilemedi: {h}", flush=True)
        return 1
    (DURUM / "ozet").mkdir(parents=True, exist_ok=True)
    (DURUM / "ozet" / "indirme").write_text(f"{len(modeller)} model indi ({toplam / GIB:.1f} GB).", encoding="utf-8")
    return 0


# ----------------------------------------------------------------------------- plan
def vllm_imaj() -> str:
    p = DURUM / "vllm_imaj"
    if p.exists() and p.read_text().strip():
        return p.read_text().strip()
    return json.loads((BURASI / "surumler.json").read_text())["vllm_imajlar"][0]["imaj"]


def vllm_yardim(imaj: str) -> str:
    """İmajdaki 'vllm serve --help=all' çıktısı (bayrak desteğini anlamak için; önbellekli)."""
    ozet = re.sub(r"[^\w.-]", "_", imaj)
    onb = DURUM / f"vllm_yardim_{ozet}.txt"
    if onb.exists() and onb.stat().st_size > 1000:
        return onb.read_text(encoding="utf-8", errors="replace")
    if KURU or shutil.which("docker") is None:
        return ""
    for arg in (["--help=all"], ["--help"]):
        try:
            r = subprocess.run(["docker", "run", "--rm", "--gpus", "all", "--entrypoint", "vllm", imaj, "serve", *arg],
                               capture_output=True, text=True, timeout=600)
            cikti = (r.stdout or "") + (r.stderr or "")
            if "--max-model-len" in cikti:
                onb.write_text(cikti, encoding="utf-8")
                return cikti
        except Exception:
            pass
    return ""


def destekler(yardim: str, bayrak: str) -> bool | None:
    if not yardim:
        return None  # bilinmiyor
    return re.search(re.escape(bayrak) + r"(?![\w-])", yardim) is not None


def _yukari(x: float, adim: float = 0.005) -> float:
    return round(math.ceil(x / adim - 1e-9) * adim, 3)


def plan_olustur(secim: dict, eski: dict | None = None) -> dict:
    """VRAM planı. Ana modelin bağlamı öncelikli: hedefe (ayar modeller.ana.baglam) sığmazsa sırayla koruma modeli
    küçük adayına iner, OCR kapanır; en az bağlama (ana_en_az_baglam) da sığmazsa ispat modeli kapanır ve ispat aracı
    ana modeli kullanır. Değişen seçim 'secim_degisti' altında döner (kontrol adımı uygular)."""
    import copy
    mj = modeller_json()
    ayar = ayar_arac.ayar()
    k = secim.get("kip") or kip()
    gpu = ayar_arac.durum().get("gpu") or {}
    vram_mb = int(os.environ.get("BENGI_VRAM_MB") or gpu.get("vram_mb") or 0)
    if vram_mb <= 0:
        raise SystemExit("HATA: GPU belleği bilinmiyor; önce ön kontrol çalışmalı.")
    T = vram_mb / 1024
    try:
        fp8_kv = float(str(gpu.get("hesap") or "0")) >= 8.9   # fp8 KV önbellek: Ada, Hopper, Blackwell
    except ValueError:
        fp8_kv = False
    butce = float(mj["butce"][k])
    for esik, deger in sorted((mj.get("butce_vram") or {}).get(k) or []):
        if T >= float(esik):
            butce = float(deger)
    paylar = mj["paylar"][k]
    ek = mj["ek_gb"]
    r = copy.deepcopy(secim["roller"])
    acik = [rol for rol in ROLLER if (r.get(rol) or {}).get("hf")]
    m = motor(secim) if secim.get("motor") != "llamacpp_on" else "llamacpp"
    islemci_rolleri = [x for x in acik if m == "llamacpp" and (secim.get("gguf_kucuk") or {}).get(x)]
    acik = [x for x in acik if x not in islemci_rolleri]
    kv_fp8_roller = {"ana", "ispat", "ocr"} if fp8_kv else set()
    duzeltme = (eski or {}).get("duzeltme") or {}
    ana_ayar = (ayar.get("modeller") or {}).get("ana") or {}
    notlar: list[str] = []
    degisti: dict[str, dict] = {}

    def agirlik(rol: str) -> float:
        return (r[rol].get("boyut") or 0) / GIB * 1.05

    def ek_gb(rol: str) -> float:
        if rol == "ana":
            return float(ek["ana"])
        if rol in ("ispat", "ocr"):
            return float(ek["buyuk"])
        return float(ek["kucuk_hevesli"] if k == "deneme" else ek["kucuk"])

    def kvpt(rol: str) -> int:
        return kv_bayt_token(r[rol].get("config") or {}, 1 if rol in kv_fp8_roller else 2)

    def hedef_baglam(rol: str) -> int:
        cfg = r[rol].get("config") or {}
        sinir = yerel_sinir(cfg)
        if rol == "ana":
            iste = int(ana_ayar.get("baglam_oncelikli") or 262144)
            if duzeltme.get("yarn_yok"):
                return min(iste, sinir)
            return yarn_ayari(cfg, iste)[1]
        tablo = dict(mj["baglam"])
        if k == "deneme":
            tablo.update(mj.get("baglam_deneme") or {})
        return min(int(duzeltme.get(rol + "_baglam") or tablo.get(rol, 8192)), sinir)

    def pay_hesapla(rol: str) -> float:
        ihtiyac = agirlik(rol) + kvpt(rol) * hedef_baglam(rol) / GIB + ek_gb(rol)
        return _yukari(max(float(paylar.get(rol, 0)), ihtiyac / T) + float(duzeltme.get(rol, 0)))

    def ana_kapasite() -> tuple[float, int]:
        p = round(butce - sum(pay_hesapla(x) for x in acik if x != "ana") + float(duzeltme.get("ana", 0)), 3)
        kv_gb = p * T - agirlik("ana") - ek_gb("ana")
        return p, int(int(kv_gb * GIB / max(1, kvpt("ana"))) * 0.92) if kv_gb > 0 else 0

    tam = hedef_baglam("ana")
    hedef = min(int(ana_ayar.get("baglam") or 131072), tam)
    en_az = min(int(mj.get("ana_en_az_baglam", 32768)), tam)
    p_ana, kap = ana_kapasite()
    if kap < hedef:
        # 1) koruma modelinin daha küçük bir adayı varsa ona in
        alt = [x for x in (r.get("koruma") or {}).get("alternatifler") or []
               if x.get("boyut", 0) < (r["koruma"].get("boyut") or 0)]
        if "koruma" in acik and alt:
            kucuk = min(alt, key=lambda x: x.get("boyut", 0))
            notlar.append(f"VRAM için koruma modeli {r['koruma']['hf']} yerine {kucuk['hf']} seçildi")
            kucuk = dict(kucuk, alternatifler=[])
            r["koruma"] = kucuk
            degisti["koruma"] = kucuk
            p_ana, kap = ana_kapasite()
    if kap < hedef and "ocr" in acik:
        notlar.append("VRAM ana modelin uzun bağlamına yetmediği için OCR modeli kapatıldı (PDF metni yine okunur)")
        acik.remove("ocr")
        degisti["ocr"] = {"hf": None, "not": "VRAM yetmediği için kapalı"}
        p_ana, kap = ana_kapasite()
    if kap < en_az and "ispat" in acik:
        notlar.append("VRAM yetmediği için ispat modeli kapatıldı; ispat aracı ana modelle çalışacak")
        acik.remove("ispat")
        degisti["ispat"] = {"hf": None, "ortak": "ana", "not": "VRAM yetmediği için kapalı"}
        p_ana, kap = ana_kapasite()
    if kap < max(4096, en_az // 2):
        raise SystemExit(f"HATA: {T:.0f} GB VRAM ana model ({agirlik('ana'):.1f} GB) ve en az {en_az} tokenlık bağlam "
                         "için yetmiyor. Daha küçük bir ana model adayı seç ya da daha büyük GPU kullan.")
    L = min(tam, kap // 1024 * 1024)
    if duzeltme.get("ana_baglam"):
        L = min(L, int(duzeltme["ana_baglam"]))
    L = max(4096, L)
    yarn = None
    if not duzeltme.get("yarn_yok"):
        yarn, L = yarn_ayari(r["ana"].get("config") or {}, L, eski_bicim=bool(duzeltme.get("yarn_eski")))
    servisler = {}
    port = mj["portlar"]
    for rol in acik:
        servisler[rol] = {
            "hf": r[rol]["hf"], "port": port[rol], "pay": p_ana if rol == "ana" else pay_hesapla(rol),
            "baglam": L if rol == "ana" else hedef_baglam(rol), "agirlik_gb": round(agirlik(rol), 2),
            "es_zamanli": (mj.get("es_zamanli") or {}).get(rol), "kv_fp8": rol in kv_fp8_roller,
            "yarn": yarn if rol == "ana" else None, "hevesli": (k == "deneme" and rol in ("koruma", "gomme")) or bool(duzeltme.get(rol + "_hevesli")),
        }
        if rol == "ana":
            servisler[rol]["sablon"] = r["ana"].get("sablon") or {"arac": "hermes", "dusunme": "qwen3"}
    toplam = round(sum(v["pay"] for v in servisler.values()), 3)
    if toplam > 0.97:
        raise SystemExit(f"HATA: VRAM payları toplamı {toplam} (en çok 0.97 olabilir).")
    gg = secim.get("gguf")
    for rol in islemci_rolleri:
        v = secim["gguf_kucuk"][rol]
        servisler[rol] = {"motor": "llamacpp_cpu", "hf": v["hf"], "dosya": v["dosya"], "port": port[rol], "pay": 0.0,
                          "baglam": hedef_baglam(rol), "baglam_toplam": hedef_baglam(rol) * 4, "paralel": 4,
                          "ek": v.get("ek") or [], "agirlik_gb": round(int(v["boyut"]) / GIB, 2), "kv_fp8": False,
                          "yarn": None, "hevesli": False, "imaj": llama_imaj(islemci=True)}
    if m == "llamacpp" and gg and "ana" in servisler:
        a = servisler["ana"]
        diger = sum(v["pay"] for r_, v in servisler.items() if r_ != "ana" and v.get("motor") != "llamacpp_cpu")
        toplam_b, paralel, yuva = llama_baglam(T * (butce - diger), int(gg["boyut"]), mj)
        if duzeltme.get("ana_baglam"):
            yuva = min(yuva, int(duzeltme["ana_baglam"]))
            toplam_b = yuva * paralel
        a.update({"motor": "llamacpp", "hf": gg["hf"], "dosya": gg["dosya"], "nicem": gg.get("nicem"),
                  "baglam": max(4096, yuva), "baglam_toplam": max(4096, toplam_b), "paralel": paralel,
                  "agirlik_gb": round(int(gg["boyut"]) / GIB, 2), "kv_fp8": False, "yarn": None, "hevesli": False,
                  "imaj": llama_imaj()})
    elif m == "vllm_hizli":
        for v in servisler.values():
            v["hevesli"] = True   # derlemesiz açılış: torch.compile ve CUDA grafikleri yok
    toplam = round(sum(v["pay"] for v in servisler.values()), 3)
    return {"kip": k, "vram_gb": round(T, 1), "toplam_pay": toplam, "servisler": servisler, "notlar": notlar,
            "duzeltme": duzeltme, "secim_ozeti": secim_ozeti(secim), "imaj": vllm_imaj(), "secim_degisti": degisti,
            "motor": motor(secim), "butce": butce}


def secim_ozeti(secim: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps([secim.get("roller"), secim.get("motor"), (secim.get("gguf") or {}).get("dosya")],
                                     sort_keys=True).encode()).hexdigest()[:16]


def vllm_argumanlari(rol: str, s: dict, yardim: str) -> list[str]:
    def var(b: str) -> bool:
        d = destekler(yardim, b)
        return True if d is None else d
    a = ["--model", f"/modeller/{s['hf']}", "--served-model-name", f"lab-{rol}",
         "--host", "127.0.0.1", "--port", str(s["port"]),
         "--gpu-memory-utilization", f"{s['pay']:.3f}", "--max-model-len", str(s["baglam"])]
    if destekler(yardim, "--disable-log-requests"):
        a.append("--disable-log-requests")   # eski sürümler; yenilerde istek günlüğü zaten kapalı
    if var("--disable-uvicorn-access-log"):
        a.append("--disable-uvicorn-access-log")
    if s.get("es_zamanli"):
        a += ["--max-num-seqs", str(s["es_zamanli"])]
    if destekler(yardim, "--swap-space"):
        a += ["--swap-space", "0"]   # 16 GB RAM'li sunucuda her vLLM sürecinin 4 GB'lık CPU takası belleği bitirir
    if s.get("hevesli"):
        a.append("--enforce-eager")
    if s.get("kv_fp8"):
        a += ["--kv-cache-dtype", "fp8"]
    if rol == "ana":
        a += ["--enable-prefix-caching", "--scheduling-policy", "priority"]
        sab = s.get("sablon") or {}
        if sab.get("arac"):
            a += ["--enable-auto-tool-choice", "--tool-call-parser", sab["arac"]]
        if sab.get("dusunme"):
            a += ["--reasoning-parser", sab["dusunme"]]
        if s.get("yarn"):
            a += ["--hf-overrides", json.dumps(s["yarn"], separators=(",", ":"))]
    elif rol == "ispat":
        a += ["--enable-prefix-caching"]
    elif rol == "ocr":
        a += ["--limit-mm-per-prompt", '{"image":1}']
    elif rol == "gomme":
        if destekler(yardim, "--runner") is False and destekler(yardim, "--task"):
            a += ["--task", "embed"]
        else:
            a += ["--runner", "pooling"]
    for kaldir in (s.get("kaldir") or []):
        if kaldir in a:
            i = a.index(kaldir)
            deger_al = i + 1 < len(a) and not a[i + 1].startswith("--")
            del a[i:i + (2 if deger_al else 1)]
    return a


def _yaml(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def compose_yaz(plan: dict, yardim: str) -> str:
    imaj = plan["imaj"]
    s_satirlar = ["# Bengi Laboratuvarı model sunucuları. kurulum/modeller.py üretir; elle değiştirme.",
                  "name: bengi-lab-modeller", "services:"]
    for rol, s in plan["servisler"].items():
        if s.get("motor") in ("llamacpp", "llamacpp_cpu"):
            s_satirlar += llama_compose(rol, s)
            continue
        arg = vllm_argumanlari(rol, s, yardim)
        saglik = (f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{s['port']}/health', timeout=5)")
        s_satirlar += [
            f"  {rol}:",
            f"    image: {_yaml(imaj)}",
            f"    container_name: bengi-lab-{rol}",
            "    restart: unless-stopped",
            "    network_mode: host",
            "    ipc: host",
            "    environment:",
            "      HF_HUB_OFFLINE: \"1\"",
            "      VLLM_NO_USAGE_STATS: \"1\"",
            "      DO_NOT_TRACK: \"1\"",
            "      VLLM_CONFIGURE_LOGGING: \"1\"",
            "    volumes:",
            f"      - {_yaml(str(MODEL_DIZINI) + ':/modeller:ro')}",
            f"      - {_yaml(str(KOK / 'onbellek' / 'vllm') + ':/root/.cache')}",
            "    command:",
        ] + [f"      - {_yaml(x)}" for x in arg] + [
            "    deploy:",
            "      resources:",
            "        reservations:",
            "          devices:",
            "            - driver: nvidia",
            "              device_ids: [\"0\"]",
            "              capabilities: [gpu]",
            "    healthcheck:",
            f"      test: [\"CMD\", \"python3\", \"-c\", {_yaml(saglik)}]",
            "      interval: 30s",
            "      timeout: 10s",
            "      retries: 3",
            "      start_period: 1800s",
            "    logging:",
            "      driver: json-file",
            "      options: {max-size: \"20m\", max-file: \"3\"}",
            "    labels:",
            f"      bengi.rol: {_yaml(rol)}",
        ]
    metin = "\n".join(s_satirlar) + "\n"
    COMPOSE.parent.mkdir(parents=True, exist_ok=True)
    COMPOSE.write_text(metin, encoding="utf-8")
    return metin


def llama_argumanlari(rol: str, s: dict) -> list[str]:
    a = ["-m", f"/modeller/{s['hf']}/{s['dosya']}", "--host", "127.0.0.1", "--port", str(s["port"]),
         "-c", str(s["baglam_toplam"]), "-np", str(s["paralel"]), "--alias", f"lab-{rol}", "--metrics"]
    if s.get("motor") == "llamacpp_cpu":
        cekirdek = max(2, (os.cpu_count() or 4) // 2)
        return a + ["-ngl", "0", "-t", str(cekirdek)] + [str(x) for x in s.get("ek") or []]
    return a + ["-ngl", "999", "--jinja", "--reasoning-format", "deepseek"]


def llama_compose(rol: str, s: dict) -> list[str]:
    """llama.cpp sunucusu (llama-server): GGUF'u doğrudan GPU'ya okur; derleme yok, sistem belleği az kullanır."""
    return [
        f"  {rol}:",
        f"    image: {_yaml(s['imaj'])}",
        f"    container_name: bengi-lab-{rol}",
        "    restart: unless-stopped",
        "    network_mode: host",
        "    volumes:",
        f"      - {_yaml(str(MODEL_DIZINI) + ':/modeller:ro')}",
        "    command:",
    ] + [f"      - {_yaml(x)}" for x in llama_argumanlari(rol, s)] + ([] if s.get("motor") == "llamacpp_cpu" else [
        "    deploy:",
        "      resources:",
        "        reservations:",
        "          devices:",
        "            - driver: nvidia",
        "              device_ids: [\"0\"]",
        "              capabilities: [gpu]",
    ]) + [
        "    healthcheck:",
        f"      test: [\"CMD\", \"curl\", \"-sf\", \"http://127.0.0.1:{s['port']}/health\"]",
        "      interval: 30s",
        "      timeout: 10s",
        "      retries: 3",
        "      start_period: 600s",
        "    logging:",
        "      driver: json-file",
        "      options: {max-size: \"20m\", max-file: \"3\"}",
        "    labels:",
        f"      bengi.rol: {_yaml(rol)}",
        f"      bengi.motor: {_yaml(s.get('motor') or 'llamacpp')}",
    ]


def plan(eski_kullan: bool = True, sessiz: bool = False) -> dict:
    secim = jdosya(SECIM)
    if not secim:
        raise SystemExit("HATA: secim.json yok; önce model ön kontrolü çalışmalı.")
    eski = jdosya(PLAN) if eski_kullan else None
    if eski and eski.get("secim_ozeti") != secim_ozeti(secim):
        eski = None
    p = plan_olustur(secim, eski)
    if eski:
        for rol, s in (eski.get("servisler") or {}).items():
            if rol in p["servisler"] and s.get("kaldir"):
                p["servisler"][rol]["kaldir"] = s["kaldir"]
    jyaz(PLAN, p)
    a = p["servisler"].get("ana") or {}
    if a:
        ayar_arac.kalici("modeller.ana.sunucu_baglam", int(a.get("baglam") or 0))
    for rol_, s_ in p["servisler"].items():
        ayar_arac.kalici(f"modeller.{rol_}.motor", s_.get("motor") or "vllm")
        ayar_arac.kalici(f"modeller.{rol_}.oncelik_destek", not str(s_.get("motor") or "").startswith("llamacpp"))
    compose_yaz(p, vllm_yardim(p["imaj"]))
    for n in ([] if sessiz else p["notlar"]):
        yaz("Not: " + n)
        bildir("uyari", n, adim="vllm")
    return p


def ozet() -> int:
    p = jdosya(PLAN) or {}
    for rol, s in (p.get("servisler") or {}).items():
        print(f"{rol:<7} {s['hf']:<45} pay {s['pay']:.3f}  bağlam {s['baglam']:>7}  port {s['port']}")
    return 0


# ----------------------------------------------------------------------------- başlatma
def _dc(*arg: str, zaman: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", "-p", "bengi-lab-modeller", "-f", str(COMPOSE), *arg],
                          capture_output=True, text=True, timeout=zaman)


def _kap_durumu(rol: str) -> str:
    try:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}} {{.RestartCount}}", f"bengi-lab-{rol}"],
                           capture_output=True, text=True, timeout=20)
        return r.stdout.strip()
    except Exception:
        return ""


def _gunluk(rol: str, n: int = 80) -> str:
    try:
        r = subprocess.run(["docker", "logs", "--tail", str(n), f"bengi-lab-{rol}"], capture_output=True, text=True,
                           timeout=30)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def _saglikli(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def tani(gunluk: str) -> tuple[str, str | None]:
    """vLLM günlüğünden hatanın türü: (tur, ayrinti)."""
    g = gunluk
    m = re.search(r"unrecognized arguments?:\s*(--[\w-]+)", g)
    if m:
        return "bayrak", m.group(1)
    if re.search(r"derived max_model_len|max_position_embeddings", g) and re.search(r"greater than|larger than", g):
        return "yarn", None          # bağlam uzatma (hf-overrides) uygulanmadı
    if re.search(r"(max_model_len|max model len|maximum number of tokens).{0,200}(KV cache|kv cache|larger than|greater than)", g, re.S) \
            or "To serve at least one request" in g or "is larger than the maximum number of tokens that can be stored" in g:
        return "baglam", None
    # Aynı GPU'daki başka bir vLLM süreci, bu süreç belleği ölçerken bellek bıraktı: plan doğru, yalnız yeniden denenir
    if "Error in memory profiling" in g or "release GPU memory while vLLM is profiling" in g:
        return "yaris", None
    if re.search(r"(Free memory on device|CUDA out of memory|OutOfMemoryError|No available memory for the cache blocks|"
                 r"Insufficient memory|not enough memory)", g, re.I):
        return "bellek", None
    if re.search(r"rope_scaling|rope_parameters|hf_overrides|hf-overrides|yarn", g, re.I) and re.search(r"Error|error", g):
        return "yarn", None
    if re.search(r"tool.call.parser|tool_parser|reasoning.parser", g, re.I) and re.search(r"(KeyError|not found|invalid choice)", g, re.I):
        return "ayristirici", None
    # İmajın kendisi bu makinede açılmıyor (eksik ya da uyumsuz kütüphane): bir sonraki sabit imaja geçilir
    if re.search(r"Could not load this library|cannot open shared object file|undefined symbol|"
                 r"ImportError: |ModuleNotFoundError: |Illegal instruction", g):
        return "imaj", None
    return "bilinmiyor", None


def kok_imaj(imaj: str) -> str:
    """Türev imajın (bengi-lab-vllm:<etiket>[-sessiz][-yama]) türetildiği resmi vLLM imajı."""
    if not imaj.startswith("bengi-lab-vllm:"):
        return imaj
    etiket = imaj.split(":", 1)[1]
    for ek in ("-yama", "-sessiz"):
        if etiket.endswith(ek):
            etiket = etiket[: -len(ek)]
    return "vllm/vllm-openai:" + etiket


def sonraki_imaj(simdiki: str) -> str | None:
    """surumler.json'daki listede şimdikinden sonraki imaj (sürücünün CUDA'sına uyuyorsa)."""
    liste = [x["imaj"] for x in json.loads((BURASI / "surumler.json").read_text())["vllm_imajlar"]]
    simdiki = kok_imaj(simdiki)
    if simdiki not in liste:
        return None
    i = liste.index(simdiki)
    return liste[i + 1] if i + 1 < len(liste) else None


def imaj_degistir(yeni: str) -> None:
    """Seçilen imajı kalıcı yapar: on_kontrol her çalışmada bunu korur (durum/vllm_imaj_zorla)."""
    (DURUM / "vllm_imaj").write_text(yeni)
    (DURUM / "vllm_imaj_zorla").write_text(yeni)
    if PLAN.exists():
        try:
            pl = json.loads(PLAN.read_text())
            pl["imaj"] = yeni
            jyaz(PLAN, pl)
        except Exception:
            pass


def _bellek_otursun(en_cok_sn: int = 90) -> None:
    """GPU'da kullanılan bellek 3 ölçüm üst üste 64 MB'tan az oynayana kadar bekler (en çok en_cok_sn)."""
    if KURU or shutil.which("nvidia-smi") is None:
        return
    son: list[int] = []
    bas = time.monotonic()
    while time.monotonic() - bas < en_cok_sn:
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=15)
            son.append(sum(int(x) for x in r.stdout.split() if x.strip().isdigit()))
        except Exception:
            return
        son = son[-3:]
        if len(son) == 3 and max(son) - min(son) < 64:
            return
        time.sleep(3)


def torchcodec_turet(imaj: str) -> str | None:
    """torchcodec (ses/video çözücü) bu makinede yüklenemiyorsa aynı sürümden onsuz bir imaj türetir; vLLM onu
    bulamayınca ses desteğini kendisi kapatır. Laboratuvar ses kullanmaz."""
    etiket = re.sub(r"[^\w.-]", "_", imaj.split(":")[-1])
    if "-sessiz" in etiket:
        return None   # zaten torchcodec'siz
    yama = etiket.endswith("-yama")
    turev = "bengi-lab-vllm:" + (etiket[:-5] if yama else etiket) + "-sessiz" + ("-yama" if yama else "")
    yaz(f"torchcodec yüklenemedi; {turev} türetiliyor")
    r = subprocess.run(["docker", "build", "-t", turev, "-"],
                       input=f"FROM {imaj}\nRUN python3 -m pip uninstall -y torchcodec || rm -rf /usr/local/lib/python3*/dist-packages/torchcodec*\n",
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        yaz("türetme başarısız: " + (r.stderr or r.stdout)[-400:])
        return None
    return turev


def yama_turet(imaj: str) -> str | None:
    """Aynı GPU'da birden çok vLLM süreci varken başlangıçtaki bellek ölçümü, öbür süreç birkaç yüz MB bırakınca
    katı bir kontrolle (init_free_memory >= free_gpu_memory) düşüyor; bekleyip denemek bazı sunucularda hiç geçmiyor.
    Aynı imajdan bu kontrolü kapatan ince bir kopya türetilir (planın %10 boşluğu bu kadar oynamayı karşılar).
    Dönüş: türetilen imajın adı, olmazsa None."""
    if imaj.endswith("-sessiz-yama"):
        return imaj
    imaj = kok_imaj(imaj)   # eski türevler (torchcodec'li -yama, -sessiz) resmi imajdan yeniden türetilir
    etiket = re.sub(r"[^\w.-]", "_", imaj.split(":")[-1])
    if not etiket.endswith("-sessiz"):
        etiket += "-sessiz"
    turev = f"bengi-lab-vllm:{etiket}-yama"
    if subprocess.run(["docker", "image", "inspect", turev], capture_output=True, timeout=60).returncode == 0:
        return turev
    yama = ("import glob,pathlib\n"
            "n=0\n"
            "for d in glob.glob('/usr/local/lib/python3*/*-packages/vllm')+glob.glob('/usr/lib/python3*/*-packages/vllm'):\n"
            "    for p in pathlib.Path(d).rglob('*.py'):\n"
            "        t=p.read_text()\n"
            "        if 'init_free_memory >= free_gpu_memory' in t:\n"
            "            p.write_text(t.replace('assert init_free_memory >= free_gpu_memory','assert True or init_free_memory >= free_gpu_memory')); n+=1\n"
            "print('yamalanan dosya', n)\n")
    # Dockerfile satırı yeni satır taşıyamaz: betik base64 ile tek satırda gider
    b64 = base64.b64encode(yama.encode()).decode()
    # torchcodec (ses/video çözücü) laboratuvarda kullanılmaz; bazı imajlarda başka CUDA sürümüne bağlı gelip
    # (libnvrtc.so.13) vLLM'i açılışta düşürüyor: yamayla birlikte baştan çıkarılır
    dockerfile = (f"FROM {imaj}\nRUN echo {b64} | base64 -d > /tmp/yama.py && python3 /tmp/yama.py && rm /tmp/yama.py\n"
                  "RUN python3 -m pip uninstall -y torchcodec || rm -rf /usr/local/lib/python3*/dist-packages/torchcodec*\n")
    r = subprocess.run(["docker", "build", "-t", turev, "-"], input=dockerfile, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        yaz("vLLM yaması türetilemedi: " + (r.stderr or r.stdout)[-400:])
        return None
    return turev


def vllm_secenekleri(rol: str, s: dict, imaj: str, arg: list[str]) -> list[dict]:
    """Doktorun bu model sunucusu için seçebileceği güvenli düzeltmeler (doktor.py; uygulaması baslat içinde)."""
    sc = [{"id": "yeniden_dene", "aciklama": "Hiçbir şeyi değiştirmeden bekleyip yeniden aç (geçici yarış, kilit, ağ).",
           "parametreler": {"bekle_sn": {"tur": "sayi", "en_az": 10, "en_cok": 120, "varsayilan": 30}}},
          {"id": "baglam_kucult", "aciklama": f"Bağlam uzunluğunu ({s['baglam']} token) küçült (KV önbelleği sığmıyorsa).",
           "parametreler": {"oran": {"tur": "sayi", "en_az": 0.4, "en_cok": 0.9, "varsayilan": 0.75}}},
          {"id": "pay_degistir", "aciklama": f"Bu modelin GPU bellek payını ({s['pay']:.3f}) değiştir; artış ana modelden alınır.",
           "parametreler": {"miktar": {"tur": "sayi", "en_az": -0.06, "en_cok": 0.06, "varsayilan": 0.02}}}]
    if "--enforce-eager" not in arg:
        sc.append({"id": "eager", "aciklama": "--enforce-eager ile aç (CUDA graph ve torch.compile kapanır; derleme ya da graph hatalarında)."})
    kaldirilabilir = [x for x in arg if x.startswith("--") and x not in
                      ("--model", "--served-model-name", "--host", "--port", "--gpu-memory-utilization", "--max-model-len")]
    if kaldirilabilir:
        sc.append({"id": "bayrak_kaldir", "aciklama": "Bu sürümün kabul etmediği ya da sorun çıkaran bir bayrağı kaldır.",
                   "parametreler": {"bayrak": {"tur": "secenek", "secenekler": kaldirilabilir}}})
    if not imaj.endswith("-sessiz-yama"):
        sc.append({"id": "yama", "aciklama": "vLLM'in başlangıç bellek ölçümü kontrolünü (init_free_memory >= free_gpu_memory) "
                                            "kapatan türev imaja geç (aynı GPU'daki başka süreç bellek bırakınca düşen AssertionError)."})
    if "-sessiz" not in imaj:
        sc.append({"id": "torchcodec_kaldir", "aciklama": "torchcodec (ses/video) kütüphanesi yüklenemiyorsa onu çıkaran türev imaja geç."})
    if sonraki_imaj(imaj):
        sc.append({"id": "eski_surum", "aciklama": f"Bir önceki sabit vLLM sürümüne geç ({sonraki_imaj(imaj)})."})
    if rol == "ana" and ((jdosya(SECIM) or {}).get("ana_yedekler")):
        sc.append({"id": "sonraki_model", "aciklama": "Ana model bu vLLM sürümünde yüklenemiyorsa (nicemleme biçimi ya da mimari "
                                                      "desteklenmiyor, ağırlık adları uyuşmuyor) listedeki sıradaki ana modele geç; indirme gerekir."})
    sc.append({"id": "vazgec", "aciklama": "Güvenli bir düzeltme yok; kurulum dursun."})
    return sc


def llama_geri_dus(neden: str) -> bool:
    """llama.cpp ana modeli açamazsa vLLM derlemesiz açılışa geçer: safetensors ana modeli indirir, planı yeniden yazar."""
    secim = jdosya(SECIM) or {}
    if motor(secim) != "llamacpp":
        return False
    secim["motor"] = "vllm_hizli"
    jyaz(SECIM, secim)
    ayar_yaz(secim, modeller_json())
    bildir("uyari", f"Ana model llama.cpp ile açılmadı ({neden[:200]}); vLLM ile derlemesiz açılış deneniyor "
                    "(ana modelin vLLM sürümü indiriliyor).", adim="vllm")
    yaz("motor: llamacpp -> vllm_hizli")
    if indir() != 0:
        return False
    plan(eski_kullan=False, sessiz=True)
    return True


def sonraki_ana(neden: str) -> bool:
    """Ana model bu vLLM sürümünde açılmadıysa (ör. nicemleme biçimi desteklenmiyor) sıradaki, bu GPU'ya sığan
    adaya geçer: seçimi günceller, yeni modeli indirir, planı yeniden yazar. Geçtiyse True."""
    secim = jdosya(SECIM) or {}
    yedekler = list(secim.get("ana_yedekler") or [])
    eski = (secim.get("roller") or {}).get("ana", {}).get("hf")
    while yedekler:
        aday = yedekler.pop(0)
        secim["roller"]["ana"] = aday
        secim["ana_yedekler"] = yedekler
        try:
            plan_olustur(secim)
        except SystemExit:
            continue
        jyaz(SECIM, secim)
        ayar_yaz(secim, modeller_json())
        bildir("uyari", f"Ana model {eski} açılmadı ({neden}); sıradaki aday {aday['hf']} indirilip deneniyor.", adim="vllm")
        yaz(f"ana model değişti: {eski} -> {aday['hf']}")
        if indir() != 0:
            return False
        plan(eski_kullan=False, sessiz=True)
        return True
    return False


def baslat() -> int:
    mj = modeller_json()
    p = plan()
    yardim = vllm_yardim(p["imaj"])
    if KURU:
        print("[kuru] docker compose -f " + str(COMPOSE) + " up -d (sırayla: " + ", ".join(
            r for r in mj["baslatma_sirasi"] if r in p["servisler"]) + ")")
        return 0
    imaj = p["imaj"]
    yaz(f"vLLM imajı çekiliyor: {imaj}")
    if imaj.startswith("bengi-lab-vllm:"):
        r = subprocess.run(["docker", "image", "inspect", imaj], capture_output=True, text=True, timeout=60)
    else:
        r = subprocess.run(["docker", "pull", "-q", imaj], capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        print("HATA: vLLM imajı çekilemedi: " + (r.stderr or r.stdout)[-800:], flush=True)
        return 1
    for rol_, s_ in p["servisler"].items():
        if s_.get("motor") in ("llamacpp", "llamacpp_cpu"):
            yaz(f"llama.cpp imajı çekiliyor: {s_['imaj']}")
            r = subprocess.run(["docker", "pull", "-q", s_["imaj"]], capture_output=True, text=True, timeout=3600)
            if r.returncode != 0 and not llama_geri_dus("imaj çekilemedi: " + (r.stderr or r.stdout)[-200:]):
                print("HATA: llama.cpp imajı çekilemedi: " + (r.stderr or r.stdout)[-800:], flush=True)
                return 1
            if r.returncode != 0:
                return baslat()
    if len(p["servisler"]) > 1 and not imaj.endswith("-sessiz-yama"):
        turev = yama_turet(imaj)
        if turev:
            yaz(f"Birden çok model aynı GPU'da: bellek ölçümü yaması uygulandı ({turev})")
            imaj_degistir(turev)
            p = plan(sessiz=True)
            p["imaj"] = turev
            imaj = turev
    yardim = vllm_yardim(imaj)
    compose_yaz(p, yardim)
    sira = [rol for rol in mj["baslatma_sirasi"] if rol in p["servisler"]]
    # Planla uyuşmayan eski kaplar (kapatılmış roller) dursun
    hepsi = _dc("ps", "-a", "--format", "{{.Service}}").stdout.split()
    fazla = [x for x in hepsi if x not in p["servisler"]]
    if fazla:
        _dc("rm", "-sf", *fazla)
    tamam: list[str] = []
    i = 0
    deneme: dict[str, int] = {}
    doktor_hak: dict[str, int] = {}
    doktor_denenen: dict[str, list[str]] = {}
    while i < len(sira):
        rol = sira[i]
        s = p["servisler"][rol]
        yuzde = int(100 * i / len(sira))
        bildir("basladi", f"{rol} modeli açılıyor ({s['hf']})", yuzde, adim="vllm")
        yaz(f"{rol}: açılıyor (pay {s['pay']:.3f}, bağlam {s['baglam']})")
        if _saglikli(s["port"]) and _kap_durumu(rol).startswith("running"):
            # Çalışıyor: planla aynıysa dokunma (compose kendisi karar verir)
            _dc("up", "-d", "--no-deps", rol)
        else:
            _dc("up", "-d", "--no-deps", "--force-recreate", rol)
        sure = 2700 if rol == "ana" else 1200
        bas = time.monotonic()
        sonuc = "bekliyor"
        while time.monotonic() - bas < sure:
            if _saglikli(s["port"]):
                sonuc = "tamam"
                break
            durum = _kap_durumu(rol)
            if durum.startswith(("exited", "dead")) or (durum.startswith("restarting")) or \
                    (len(durum.split()) == 2 and durum.split()[1].isdigit() and int(durum.split()[1]) >= 1):
                sonuc = "dustu"
                break
            time.sleep(10)
        if sonuc == "tamam":
            yaz(f"{rol}: hazır ({int(time.monotonic() - bas)} sn)")
            # Bir sonraki model ancak bu modelin GPU belleği oturunca açılır: ısınan bir süreç bellek bırakırken öbürü
            # ölçüm yaparsa vLLM düşüyordu (bellek ölçümü yarışı)
            _bellek_otursun()
            tamam.append(rol)
            i += 1
            continue
        gunluk = _gunluk(rol, 120)
        _dc("stop", rol)
        deneme[rol] = deneme.get(rol, 0) + 1
        tur, ayrinti = tani(gunluk) if sonuc == "dustu" else ("zaman", None)
        yaz(f"{rol}: açılmadı ({tur}); {deneme[rol]}. düzeltme")
        if s.get("motor") == "llamacpp_cpu":
            if llama_geri_dus(f"{rol} işlemcide açılmadı"):
                _dc("down", "--remove-orphans")
                return baslat()
            print(f"HATA: {rol} işlemcide açılamadı. Son satırlar:\n{gunluk[-1500:]}", flush=True)
            return 1
        if s.get("motor") == "llamacpp":
            # llama.cpp açılmadıysa: bir kez bağlamı küçültüp dene, olmazsa vLLM derlemesiz açılışa geç
            son_satir = " ".join([x for x in gunluk.splitlines() if x.strip()][-3:])[-300:]
            if deneme[rol] == 1 and re.search(r"out of memory|failed to allocate|cudaMalloc", gunluk, re.I):
                d = p.setdefault("duzeltme", {})
                d["ana_baglam"] = max(8192, int(s["baglam"] * 0.6) // 1024 * 1024)
                bildir("uyari", f"ana (llama.cpp): GPU belleği yetmedi; bağlam {d['ana_baglam']} ile deneniyor.", adim="vllm")
                jyaz(PLAN, dict(p, duzeltme=d))
                p = plan()
                continue
            if llama_geri_dus(son_satir or tur):
                _dc("down", "--remove-orphans")
                return baslat()
            print(f"HATA: ana model llama.cpp ile açılamadı ve vLLM'e geçilemedi. Son satırlar:\n{gunluk[-1500:]}", flush=True)
            return 1
        if tur == "imaj" and "torchcodec" in gunluk and "-sessiz" not in imaj:
            bildir("uyari", "vLLM'in ses kütüphanesi bu sunucuda yüklenmedi; sessiz bir kopya hazırlanıyor.", adim="vllm")
            turev = torchcodec_turet(imaj)
            if turev:
                _dc("down", "--remove-orphans")
                imaj_degistir(turev)
                return baslat()
        if tur == "imaj":
            yeni = sonraki_imaj(imaj.replace("bengi-lab-vllm:", "vllm/vllm-openai:") if imaj.startswith("bengi-lab-vllm:") else imaj)
            if yeni:
                bildir("uyari", f"vLLM imajı {imaj} bu sunucuda açılmadı (kütüphane yüklenemedi); {yeni} deneniyor.", adim="vllm")
                yaz(f"{imaj} bu makinede açılmıyor; {yeni} imajına geçiliyor")
                _dc("down", "--remove-orphans")
                imaj_degistir(yeni)
                return baslat()
            tur = "bilinmiyor"
        if deneme[rol] > 4 or tur in ("bilinmiyor", "zaman"):
            son = "\n".join([x for x in gunluk.splitlines() if x.strip()][-25:])
            # Asıl sebep çoğu zaman yığın izinin üstünde kalır: hata satırlarını ayrıca topla
            uzun = _gunluk(rol, 600)
            kok = [x.strip() for x in uzun.splitlines()
                   if re.search(r"(Error|Exception|error:|ERROR|CUDA|shm|No space|Killed)", x) and not x.strip().startswith("File ")]
            kok_metin = "\n".join(list(dict.fromkeys(kok))[-12:])
            cevap = None
            if doktor_hak.get(rol, 0) < 3:
                doktor_hak[rol] = doktor_hak.get(rol, 0) + 1
                yaz(f"{rol}: teşhis Bengi'nin yapay zekasına soruluyor")
                cevap = doktor.sor(f"vllm {rol}", f"Sebep satırları:\n{kok_metin}\n\nSon satırlar:\n{son}",
                                   vllm_secenekleri(rol, s, imaj, vllm_argumanlari(rol, s, yardim)),
                                   doktor_denenen.setdefault(rol, []))
            if cevap and cevap["id"] != "vazgec":
                doktor_denenen[rol].append(cevap["id"])
                bildir("uyari", f"{rol}: teşhis: {cevap['teshis'] or cevap['id']}", adim="vllm")
                yaz(f"{rol}: doktor {cevap['id']} {cevap['parametreler']} seçti")
                deneme[rol] = min(deneme[rol], 3)
                tur, ayrinti = "doktor", cevap
            else:
                neden = "zaman aşımı" if tur == "zaman" else "beklenmeyen hata"
                if rol == "ana" and tur != "zaman" and sonraki_ana(neden):
                    _dc("down", "--remove-orphans")
                    return baslat()
                print(f"HATA: {rol} model sunucusu açılamadı ({neden}). Son satırlar:\n{son}\nSebep satırları:\n{kok_metin}", flush=True)
                return 1
        d = p.setdefault("duzeltme", {})
        if tur == "doktor":
            sid, prm = ayrinti["id"], ayrinti["parametreler"]
            if sid == "sonraki_model":
                if sonraki_ana("doktor: " + (ayrinti.get("teshis") or "model bu sürümle uyumsuz")[:120]):
                    _dc("down", "--remove-orphans")
                    return baslat()
                continue
            if sid == "yeniden_dene":
                time.sleep(int(prm.get("bekle_sn") or 30))
                continue
            if sid in ("yama", "torchcodec_kaldir", "eski_surum"):
                if sid == "yama":
                    yeni = yama_turet(imaj)
                elif sid == "eski_surum":
                    yeni = sonraki_imaj(imaj)
                else:
                    yeni = torchcodec_turet(imaj)
                if yeni:
                    _dc("down", "--remove-orphans")
                    imaj_degistir(yeni)
                    return baslat()
                continue
            if sid == "baglam_kucult":
                d[rol + "_baglam"] = max(4096, int(s["baglam"] * float(prm.get("oran") or 0.75)) // 1024 * 1024)
            elif sid == "pay_degistir":
                m = float(prm.get("miktar") or 0)
                d[rol] = round(float(d.get(rol, 0)) + m, 3)
                if rol != "ana":
                    d["ana"] = round(float(d.get("ana", 0)) - m, 3)
            elif sid == "eager":
                d[rol + "_hevesli"] = True
            elif sid == "bayrak_kaldir" and prm.get("bayrak"):
                s.setdefault("kaldir", []).append(str(prm["bayrak"]))
        if tur == "yaris" and not imaj.endswith("-yama"):
            bildir("uyari", f"{rol}: GPU belleği ölçülürken öbür model bellek bıraktı; vLLM'in bu katı kontrolü gevşetiliyor.", adim="vllm")
            turev = yama_turet(imaj)
            if turev:
                _dc("down", "--remove-orphans")
                imaj_degistir(turev)
                return baslat()
        if tur == "yaris":
            bildir("uyari", f"{rol}: açılırken GPU belleği oynadı; biraz bekleyip yeniden deneniyor.", adim="vllm")
            time.sleep(30)
            continue
        if tur == "bayrak" and ayrinti:
            s.setdefault("kaldir", []).append(ayrinti)
            bildir("uyari", f"{rol}: sürüm {ayrinti} bayrağını tanımadı; bayraksız deneniyor.", adim="vllm")
        elif tur == "baglam":
            yeni = max(4096, int(s["baglam"] * 0.75) // 1024 * 1024)
            d[rol + "_baglam"] = yeni
            bildir("uyari", f"{rol}: bağlam {s['baglam']} sığmadı, {yeni} ile deneniyor.", adim="vllm")
        elif tur == "bellek":
            if rol == "ana":
                d["ana"] = round(float(d.get("ana", 0)) - 0.03, 3)
            else:
                d[rol] = round(float(d.get(rol, 0)) + 0.02, 3)
                d["ana"] = round(float(d.get("ana", 0)) - 0.02, 3)
            bildir("uyari", f"{rol}: GPU belleği yetmedi; paylar yeniden ayarlanıyor.", adim="vllm")
        elif tur == "yarn":
            if not d.get("yarn_eski"):
                d["yarn_eski"] = True       # eski sürümler rope_scaling anahtarını bekler
            else:
                d["yarn_yok"] = True
            bildir("uyari", f"{rol}: bağlam uzatma ayarı kabul edilmedi; başka biçimle deneniyor.", adim="vllm")
        elif tur == "ayristirici":
            s.setdefault("kaldir", []).extend(["--reasoning-parser"])
            bildir("uyari", f"{rol}: düşünme ayrıştırıcısı bu sürümde yok; onsuz deneniyor.", adim="vllm")
        kaldirilanlar = {r_: list(v.get("kaldir") or []) for r_, v in p["servisler"].items()}
        jyaz(PLAN, p)
        p = plan(sessiz=True)
        for r_, k_ in kaldirilanlar.items():
            if r_ in p["servisler"] and k_:
                p["servisler"][r_]["kaldir"] = sorted(set(k_ + list(p["servisler"][r_].get("kaldir") or [])))
        jyaz(PLAN, p)
        compose_yaz(p, yardim)
        # Bellek düzeltmesi ana modeli de etkiler: açık olanları planla yeniden aç
        if tur == "bellek" and "ana" in tamam:
            _dc("stop", "ana")
            tamam.remove("ana")
            i = sira.index("ana")
    # Ayar: gerçek bağlam ve model adları
    ana = p["servisler"].get("ana") or {}
    if ana:
        ayar = ayar_arac.ayar()
        mevcut = int(((ayar.get("modeller") or {}).get("ana") or {}).get("baglam") or 131072)
        ayar_arac.kalici("modeller.ana.baglam_oncelikli", int(ana["baglam"]))
        ayar_arac.kalici("modeller.ana.baglam", min(mevcut, int(ana["baglam"])))
    for rol in ROLLER:
        if rol not in p["servisler"] and rol != "ana":
            v = ((jdosya(SECIM) or {}).get("roller") or {}).get(rol) or {}
            if v.get("hf"):  # plan VRAM yüzünden kapattı
                if rol == "ispat":
                    ayar_arac.kalici("modeller.ispat.url", f"http://127.0.0.1:{mj['portlar']['ana']}/v1")
                    ayar_arac.kalici("modeller.ispat.ad", "lab-ana")
                    ayar_arac.kalici("modeller.ispat.ortak", "ana")
                else:
                    ayar_arac.kalici(f"modeller.{rol}.url", "")
                    if rol == "ocr":
                        ayar_arac.kalici("modeller.ocr.acik", False)
    ozet_metni = ", ".join(f"{r_} ({v['baglam'] // 1024}K bağlam)" for r_, v in p["servisler"].items())
    (DURUM / "ozet").mkdir(parents=True, exist_ok=True)
    (DURUM / "ozet" / "vllm").write_text("Açılan model sunucuları: " + ozet_metni, encoding="utf-8")
    yaz("Bütün model sunucuları hazır.")
    return 0


def main(argv: list[str]) -> int:
    komut = argv[1] if len(argv) > 1 else ""
    if komut == "kontrol":
        return kontrol()
    if komut == "indir":
        return indir()
    if komut == "plan":
        p = plan()
        print(json.dumps(p, ensure_ascii=False, indent=2))
        return 0
    if komut == "baslat":
        return baslat()
    if komut == "ozet":
        return ozet()
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except SystemExit:
        raise
    except KeyboardInterrupt:
        sys.exit(130)
