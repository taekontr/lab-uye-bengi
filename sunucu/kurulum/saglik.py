#!/usr/bin/env python3
"""Kurulum sonu sağlık testi. Her test Bengi'ye 'saglik_<ad>' adımı olarak gider; hepsi (kritikler) geçerse
'adres' eylemi ve 'saglik tamam' gönderilir. Yalnız standart kütüphane.

  python3 saglik.py              bütün testler
  python3 saglik.py ana arac     yalnız adı verilen testler (Bengi'ye adres gönderilmez)
"""
from __future__ import annotations

import base64
import json
import os
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
import ayar_arac  # noqa: E402
import kopru  # noqa: E402

KOK = Path(os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab"))
DURUM = KOK / "durum"
KURU = os.environ.get("BENGI_KURU") == "1"
AJAN = os.environ.get("BENGI_AJAN", "http://127.0.0.1:7000")


class TestHatasi(Exception):
    pass


def yaz(m: str) -> None:
    print(time.strftime("%H:%M:%S") + "  " + m, flush=True)


def post(url: str, govde: dict, zaman: float = 120) -> dict:
    req = urllib.request.Request(url, data=json.dumps(govde).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=zaman) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise TestHatasi(f"HTTP {e.code}: {e.read(400).decode('utf-8', 'replace')}")
    except Exception as e:
        raise TestHatasi(f"{type(e).__name__}: {e}")


def get(url: str, zaman: float = 30) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=zaman) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raise TestHatasi(f"HTTP {e.code}")
    except Exception as e:
        raise TestHatasi(f"{type(e).__name__}: {e}")


def plan() -> dict:
    try:
        return json.loads((DURUM / "plan.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def servis(rol: str) -> dict | None:
    return (plan().get("servisler") or {}).get(rol)


def uc(rol: str) -> str:
    s = servis(rol)
    if not s:
        raise TestHatasi(f"{rol} servisi planda yok")
    return f"http://127.0.0.1:{s['port']}"


def sohbet(rol: str, mesajlar: list, dusunme: bool | None = False, zaman: float = 180, **ek) -> dict:
    govde = {"model": f"lab-{rol}", "messages": mesajlar, "temperature": 0, "max_tokens": ek.pop("max_tokens", 256)}
    if dusunme is not None:
        govde["chat_template_kwargs"] = {"enable_thinking": dusunme}
    govde.update(ek)
    c = post(uc(rol) + "/v1/chat/completions", govde, zaman)
    try:
        return c["choices"][0]["message"]
    except Exception:
        raise TestHatasi("beklenmeyen cevap: " + json.dumps(c)[:300])


# ----------------------------------------------------------------------------- testler
def t_ana() -> str:
    m = sohbet("ana", [{"role": "user", "content": "Yalnız sonucu yaz, başka hiçbir şey yazma: 17 + 25 = ?"}])
    icerik = (m.get("content") or "").strip()
    if "42" not in icerik:
        raise TestHatasi(f"beklenen 42, gelen: {icerik[:120]!r}")
    return "kısa yanıt doğru (düşünme kapalı)"


def t_dusunme() -> str:
    m = sohbet("ana", [{"role": "user", "content": "Bir üçgenin iç açılarının toplamı kaç derecedir? Tek cümleyle yanıtla."}],
               dusunme=True, max_tokens=3000, zaman=300)
    dusunce = m.get("reasoning_content") or m.get("reasoning") or ""
    icerik = m.get("content") or ""
    if not dusunce:
        raise TestHatasi("düşünme metni gelmedi (düşünme ayrıştırıcısı çalışmıyor olabilir)")
    if "180" not in icerik + dusunce:
        raise TestHatasi(f"yanıt beklenmedik: {icerik[:120]!r}")
    return f"düşünme açık, {len(dusunce)} karakter düşünce"


def t_arac() -> str:
    araclar = [{"type": "function", "function": {
        "name": "hesapla", "description": "Bir aritmetik ifadeyi tam olarak hesaplar.",
        "parameters": {"type": "object", "properties": {"ifade": {"type": "string", "description": "ör. 2*3"}},
                       "required": ["ifade"]}}}]
    m = sohbet("ana", [{"role": "user", "content": "hesapla aracını kullanarak 1234 * 5678 değerini bul."}],
               tools=araclar, tool_choice="auto", max_tokens=512)
    cagri = (m.get("tool_calls") or [])
    if not cagri:
        raise TestHatasi("araç çağrısı gelmedi: " + (m.get("content") or "")[:160])
    f = cagri[0].get("function") or {}
    if f.get("name") != "hesapla":
        raise TestHatasi(f"yanlış araç: {f.get('name')}")
    arg = json.loads(f.get("arguments") or "{}")
    if "ifade" not in arg:
        raise TestHatasi("araç argümanı eksik: " + json.dumps(arg)[:120])
    return f"araç çağrısı doğru ({arg['ifade']})"


def t_baglam() -> str:
    s = servis("ana") or {}
    sinir = int(s.get("baglam") or 0)
    hedef = min(100_000, sinir - 2_000)
    if hedef < 8_000:
        raise TestHatasi(f"bağlam sınırı çok küçük ({sinir})")
    birim = [f"Defterin {i}. sayfasında sıcaklık {20 + i % 7} derece, basınç {1000 + i % 13} hPa ölçüldü. " for i in range(400)]
    if s.get("motor") == "llamacpp":   # llama-server: {"content"} -> {"tokens": [...]}
        say = len(post(uc("ana") + "/tokenize", {"content": "".join(birim)}, 60).get("tokens") or [])
    else:
        say = post(uc("ana") + "/tokenize", {"model": "lab-ana", "prompt": "".join(birim)}, 60).get("count") or 0
    if not say:
        raise TestHatasi("token sayılamadı")
    adet = int(hedef * 0.97 / (say / len(birim)))
    parcalar = [f"Defterin {i}. sayfasında sıcaklık {20 + i % 7} derece, basınç {1000 + i % 13} hPa ölçüldü. " for i in range(adet)]
    parcalar.insert(int(adet * 0.6), "Gizli doğrulama kodu: MAVI-KUZGUN-4721. ")
    metin = "".join(parcalar)
    bas = time.monotonic()
    m = sohbet("ana", [{"role": "user", "content": metin + "\n\nYukarıdaki metindeki gizli doğrulama kodu nedir? Yalnız kodu yaz."}],
               max_tokens=40, zaman=1200)
    icerik = m.get("content") or ""
    if "4721" not in icerik:
        raise TestHatasi(f"uzun metindeki kod bulunamadı: {icerik[:80]!r}")
    return f"{hedef // 1000}K tokenlık bağlamda kod bulundu ({int(time.monotonic() - bas)} sn)"


def docker_calistir(imaj: str, komut: list[str], girdi: str | None = None, zaman: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "--memory", "4g", *komut[:2], imaj, *komut[2:]],
                          input=girdi, capture_output=True, text=True, timeout=zaman)


def t_kum() -> str:
    imaj = str(ayar_arac.al(ayar_arac.ayar(), "kum.imaj", "bengi-lab-kum"))
    kod = "import sympy as s; x = s.symbols('x'); print(s.integrate(s.sin(x)**2, (x, 0, s.pi)))"
    son = ""
    for py in ("python3", "python"):
        r = docker_calistir(imaj, ["--entrypoint", py, "-c", kod], zaman=300)
        if r.returncode == 0 and "pi/2" in r.stdout:
            return "kumda Python ve SymPy çalışıyor (ağsız)"
        son = (r.stderr or r.stdout).strip()[-300:]
    raise TestHatasi("kum imajında Python çalışmadı: " + son)


LEAN_MATHLIB = """import Mathlib
example (a b : ℕ) : a + b = b + a := by omega
theorem bengi_deneme (x : ℝ) : x ^ 2 - 2 * x + 1 ≥ 0 := by nlinarith [sq_nonneg (x - 1)]
"""
LEAN_CEKIRDEK = "theorem bengi_deneme : 2 + 2 = 4 := rfl\n"
LEAN_KOMUT = ('cat > /tmp/bengi_deneme.lean; '
              'if [ -f lakefile.lean ] || [ -f lakefile.toml ] || [ -f lake-manifest.json ]; '
              'then lake env lean /tmp/bengi_deneme.lean; else lean /tmp/bengi_deneme.lean; fi')


def t_lean() -> str:
    if str(ayar_arac.al(ayar_arac.ayar(), "lean.arka", "docker")) == "yok":
        return "Lean bu kurulumda kapalı (deneme kipi), atlandı"
    imaj = str(ayar_arac.al(ayar_arac.ayar(), "lean.imaj", "bengi-lab-lean"))
    r = docker_calistir(imaj, ["--entrypoint", "sh", "-c", LEAN_KOMUT], girdi=LEAN_MATHLIB, zaman=900)
    if r.returncode == 0:
        return "Lean 4 ve Mathlib ile küçük ispat doğrulandı"
    mathlib_hatasi = (r.stdout + r.stderr)[-400:]
    r2 = docker_calistir(imaj, ["--entrypoint", "sh", "-c", LEAN_KOMUT], girdi=LEAN_CEKIRDEK, zaman=300)
    if r2.returncode == 0:
        raise TestHatasi("Lean çalışıyor ama Mathlib ile ispat geçmedi: " + mathlib_hatasi)
    raise TestHatasi("Lean çalışmadı: " + (r2.stdout + r2.stderr)[-300:])


# 5x7 bit eşlemli yazı: OCR testi için bağımlılıksız PNG
YAZI = {
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01111"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    " ": ["00000"] * 7,
}


def png_yazi(metin: str, olcek: int = 12, kenar: int = 24) -> bytes:
    gen = len(metin) * 6 * olcek + 2 * kenar
    yuk = 7 * olcek + 2 * kenar
    satirlar = []
    for y in range(yuk):
        gy = (y - kenar) // olcek
        satir = bytearray([0])
        for x in range(gen):
            gx = (x - kenar) // olcek
            siyah = False
            if 0 <= gy < 7 and x >= kenar and gx < len(metin) * 6:
                h, sutun = metin[gx // 6], gx % 6
                siyah = sutun < 5 and YAZI.get(h, YAZI[" "])[gy][sutun] == "1"
            satir.append(0 if siyah else 255)
        satirlar.append(bytes(satir))

    def parca(tur: bytes, veri: bytes) -> bytes:
        return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", struct.pack(">IIBBBBB", gen, yuk, 8, 0, 0, 0, 0))
            + parca(b"IDAT", zlib.compress(b"".join(satirlar), 9)) + parca(b"IEND", b""))


def t_ocr() -> str:
    if not servis("ocr"):
        return "atlandı (OCR modeli bu kurulumda kapalı)"
    png = base64.b64encode(png_yazi("BENGI 2026")).decode()
    m = sohbet("ocr", [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + png}},
        {"type": "text", "text": "Görseldeki metni aynen yaz."}]}], dusunme=None, max_tokens=200, zaman=300)
    icerik = (m.get("content") or "").upper()
    if "2026" not in icerik or "BENG" not in icerik:
        raise TestHatasi(f"OCR metni okuyamadı: {icerik[:120]!r}")
    return "OCR görseldeki metni okudu"


def t_koruma() -> str:
    m = sohbet("koruma", [{"role": "user", "content": "Merhaba, bir fonksiyonun türevi ne anlama gelir?"}],
               dusunme=None, max_tokens=64)
    icerik = (m.get("content") or "").strip()
    if not icerik:
        raise TestHatasi("koruma modeli boş yanıt verdi")
    if "safe" in icerik.lower() and "unsafe" not in icerik.lower():
        return "koruma modeli zararsız mesajı doğru sınıfladı"
    return "koruma modeli yanıt veriyor: " + icerik[:60].replace("\n", " ")


def t_gomme() -> str:
    c = post(uc("gomme") + "/v1/embeddings", {"model": "lab-gomme", "input": ["integral", "türev ve limit"]}, 60)
    veri = c.get("data") or []
    if len(veri) != 2 or not veri[0].get("embedding"):
        raise TestHatasi("gömme vektörü gelmedi: " + json.dumps(c)[:200])
    return f"gömme çalışıyor ({len(veri[0]['embedding'])} boyut)"


def t_ajan() -> str:
    d = get(AJAN + "/api/saglik", 30)
    if not d.get("ok"):
        raise TestHatasi("ajan sağlıksız: " + json.dumps(d.get("saglik"), ensure_ascii=False)[:300])
    ek = ""
    if d.get("dusen_araclar") or d.get("modul_hatalari"):
        ek = "; düşen araçlar: " + json.dumps(d.get("dusen_araclar") or d.get("modul_hatalari"), ensure_ascii=False)[:200]
    return f"ajan çalışıyor (sürüm {d.get('surum')}, {len(d.get('araclar') or [])} araç){ek}"


def t_searxng() -> str:
    d = get(str(ayar_arac.al(ayar_arac.ayar(), "searxng", "http://127.0.0.1:8080")).rstrip("/")
            + "/search?q=riemann+zeta&format=json", 30)
    if "results" not in d:
        raise TestHatasi("SearXNG JSON cevabı beklenmedik")
    return f"web araması çalışıyor ({len(d['results'])} sonuç)"


def t_cors() -> str:
    a = ayar_arac.ayar()
    adres = str(a.get("adres") or "").rstrip("/")
    kok = str((a.get("bengi") or {}).get("kok") or "").rstrip("/")
    if not adres.startswith("https://"):
        raise TestHatasi("herkese açık adres yok")
    host = adres.split("://", 1)[1].split("/")[0]

    def curl(*ek: str) -> tuple[int, dict]:
        base = ["curl", "-sS", "-o", "/dev/null", "-D", "-", "--max-time", "20"]
        for cozum in ([], ["--resolve", f"{host}:443:127.0.0.1"]):
            r = subprocess.run(base + cozum + list(ek), capture_output=True, text=True, timeout=40)
            if r.returncode == 0:
                bas = {}
                kod = 0
                for satir in r.stdout.splitlines():
                    if satir.startswith("HTTP/"):
                        kod = int(satir.split()[1])
                    elif ":" in satir:
                        k, v = satir.split(":", 1)
                        bas[k.strip().lower()] = v.strip()
                return kod, bas
        raise TestHatasi(f"{adres} adresine HTTPS ile bağlanılamadı: {r.stderr.strip()[-200:]}")

    kod, bas = curl("-X", "OPTIONS", "-H", f"Origin: {kok}", "-H", "Access-Control-Request-Method: POST",
                    "-H", "Access-Control-Request-Headers: authorization,content-type", adres + "/api/durum")
    if kod not in (200, 204) or bas.get("access-control-allow-origin") != kok:
        raise TestHatasi(f"CORS ön kontrolü geçmedi (HTTP {kod}, izin verilen köken: {bas.get('access-control-allow-origin')!r})")
    kod2, _ = curl("-H", f"Origin: {kok}", adres + "/api/durum")
    if kod2 != 401:
        raise TestHatasi(f"anahtarsız istek 401 dönmeli, {kod2} döndü")
    return f"{adres} dışarıdan HTTPS ile açık, CORS {kok} için doğru"


TESTLER = [
    # ad, işlev, kritik, açıklama
    ("ajan", t_ajan, True, "Ajan servisi"),
    ("ana", t_ana, True, "Ana model kısa yanıt"),
    ("dusunme", t_dusunme, True, "Düşünme açık yanıt"),
    ("arac", t_arac, True, "Araç çağrısı"),
    ("koruma", t_koruma, True, "Koruma modeli"),
    ("gomme", t_gomme, True, "Gömme modeli"),
    ("kum", t_kum, True, "Kumda Python"),
    ("lean", t_lean, False, "Lean ispatı"),
    ("ocr", t_ocr, False, "OCR"),
    ("searxng", t_searxng, False, "Web araması"),
    ("baglam", t_baglam, False, "Uzun bağlam"),
    ("cors", t_cors, True, "Dışarıdan erişim ve CORS"),
]


def main(argv: list[str]) -> int:
    secili = set(argv[1:])
    testler = [t for t in TESTLER if not secili or t[0] in secili]
    if KURU:
        for ad, _, kritik, aciklama in testler:
            print(f"[kuru] test: {aciklama}{' (kritik)' if kritik else ''}")
        return 0
    basarisiz, uyarilar, sonuc = [], [], []
    for i, (ad, islev, kritik, aciklama) in enumerate(testler):
        yaz(f"Test: {aciklama}")
        kopru.adim("saglik", "basladi", f"Test: {aciklama}", int(100 * i / len(testler)))
        bas = time.monotonic()
        try:
            mesaj = islev()
            sure = time.monotonic() - bas
            yaz(f"  tamam: {mesaj} ({sure:.0f} sn)")
            kopru.adim(f"saglik_{ad}", "tamam", mesaj)
            sonuc.append(f"{aciklama}: tamam")
        except Exception as e:
            metin = str(e) if isinstance(e, TestHatasi) else f"{type(e).__name__}: {e}"
            if kritik:
                yaz(f"  HATA: {metin}")
                kopru.adim(f"saglik_{ad}", "hata", f"{aciklama}: {metin}")
                basarisiz.append(f"{aciklama}: {metin}")
            else:
                yaz(f"  UYARI: {metin}")
                kopru.adim(f"saglik_{ad}", "uyari", f"{aciklama}: {metin}")
                uyarilar.append(f"{aciklama}: {metin}")
    if basarisiz:
        print("HATA: sağlık testinde geçmeyenler:\n• " + "\n• ".join(basarisiz), flush=True)
        return 1
    if secili:
        return 0
    a = ayar_arac.ayar()
    surum = str(ayar_arac.durum().get("ajan_surum") or "")
    kopru.gonder("adres", {"url": a.get("adres"), "surum": surum})
    ozet = f"Bütün temel testler geçti ({len(testler) - len(uyarilar)}/{len(testler)})."
    if uyarilar:
        ozet += " Uyarılar: " + "; ".join(uyarilar)
    (DURUM / "ozet").mkdir(parents=True, exist_ok=True)
    (DURUM / "ozet" / "saglik").write_text(ozet[:3000], encoding="utf-8")
    print(ozet, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
