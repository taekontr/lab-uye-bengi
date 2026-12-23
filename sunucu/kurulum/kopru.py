#!/usr/bin/env python3
"""Kurulumun Bengi köprüsü (docs/LABORATUVAR.md > Köprü). Yalnız standart kütüphane.

Kullanım (bash'ten):
  python3 kopru.py adim <adim> <durum> <mesaj> [yuzde]
  python3 kopru.py adres <url> <surum>
  python3 kopru.py nabiz <durum_json>          (cevap JSON'u stdout'a)
  python3 kopru.py yonetici_anahtari            (kapat.sh için kısa ömürlü yerel yönetici anahtarı)
  python3 kopru.py imza <zaman> <govde>         (yalnız test için: imzayı basar)

İmza: X-Lab-Imza = hex(hmac_sha256(zaman + "\\n" + govde, sir)); sir = ayar.json > bengi.sir dizgesinin kendisi.
Kuru kipte (BENGI_KURU=1) olaylar yalnız ekrana yazılır; BENGI_KURU_GONDER=1 ise yine gönderilir (testler).
Köprüye ulaşılamaması kurulumu durdurmaz: uyarı basılır, çıkış kodu 0 kalır (nabız hariç).
Gönderilen her metin gizli değerlerden arındırılır (sır, HF anahtarı, anahtar benzeri dizgeler).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

KOK = os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab")
AYAR = os.environ.get("LAB_AYAR", os.path.join(KOK, "ayar.json"))
SURE_SN = float(os.environ.get("BENGI_KOPRU_SURE", "12"))


def ayar_oku(yol: str = AYAR) -> dict:
    try:
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def hf_anahtari() -> str:
    t = os.environ.get("HF_TOKEN", "")
    if t:
        return t
    try:
        with open(os.path.join(KOK, ".hf_token"), encoding="utf-8") as f:
            t = f.read().strip()
            if t:
                return t
    except Exception:
        pass
    try:   # Bengi > Yönetim > Laboratuvar > Gelişmiş'te kaydedilen anahtar ayar.json'la gelir
        with open(os.path.join(KOK, "ayar.json"), encoding="utf-8") as f:
            t = str(json.load(f).get("hf_token") or "").strip()
            return t if re.fullmatch(r"hf_[A-Za-z0-9]{20,80}", t) else ""
    except Exception:
        return ""


_DESENLER = [
    (re.compile(r"hf_[A-Za-z0-9]{16,}"), "***"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"), "***"),
    (re.compile(r"\b[0-9a-fA-F]{40,}\b"), "***"),
    (re.compile(r"(?i)\b(bearer)\s+[^\s\"']+"), r"\1 ***"),
    (re.compile(r"(?i)\b(authorization|[a-z_]*token|sir|secret|password|parola|anahtar|api[_-]?key)(\"?\s*[:=]\s*\"?)[^\s\"',}]+"),
     r"\1\2***"),
    (re.compile(r"\b[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}\b"), "***"),
]


def arindir(metin: str, ayar: dict | None = None) -> str:
    """Gizli değerleri ve anahtar benzeri dizgeleri *** ile değiştirir."""
    ayar = ayar if ayar is not None else ayar_oku()
    gizliler = [str((ayar.get("bengi") or {}).get("sir") or ""), hf_anahtari(),
                str((ayar.get("yedek_model") or {}).get("anahtar") or "")]
    for g in gizliler:
        if g and len(g) >= 6:
            metin = metin.replace(g, "***")
    for desen, yerine in _DESENLER:
        metin = desen.sub(yerine, metin)
    return metin


def imza(sir: str, zaman: str, govde: bytes) -> str:
    return hmac.new(sir.encode("utf-8"), zaman.encode() + b"\n" + govde, hashlib.sha256).hexdigest()


def gonder(eylem: str, veri: dict, deneme: int = 2, ayar: dict | None = None) -> dict | None:
    ayar = ayar if ayar is not None else ayar_oku()
    bengi = ayar.get("bengi") or {}
    kok, sir = str(bengi.get("kok") or "").rstrip("/"), str(bengi.get("sir") or "")
    if not kok or not sir:
        return None
    govde = json.dumps({"eylem": eylem, **veri}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    for i in range(deneme):
        zaman = str(int(time.time()))
        istek = urllib.request.Request(kok + "/laboratuvar/kopru.php", data=govde, method="POST", headers={
            "Content-Type": "application/json", "User-Agent": "bengi-lab-kurulum",
            "X-Lab-Zaman": zaman, "X-Lab-Imza": imza(sir, zaman, govde)})
        try:
            with urllib.request.urlopen(istek, timeout=SURE_SN) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                print("uyarı: Bengi imzayı kabul etmedi (401). Sunucu saati ya da kurulum komutu eski olabilir.",
                      file=sys.stderr)
                return None
            hata = f"HTTP {e.code}"
        except Exception as e:  # ağ hatası
            hata = type(e).__name__
        if i + 1 < deneme:
            time.sleep(2)
    print(f"uyarı: Bengi'ye ulaşılamadı ({hata}); kurulum sürüyor.", file=sys.stderr)
    return None


def yonetici_anahtari(sure_sn: int = 1800, ayar: dict | None = None) -> str:
    """Yerel kapanış için kısa ömürlü yönetici anahtarı (docs > Anahtar; Bengi'nin ürettiğiyle aynı biçim)."""
    import base64
    import secrets
    ayar = ayar if ayar is not None else ayar_oku()
    sir = str((ayar.get("bengi") or {}).get("sir") or "")
    yuk = {"u": 2147483646, "k": "kurulum", "ad": "Kurulum", "rol": "yonetici", "koruma": False, "gunluk": 0,
           "gece": False, "exp": int(time.time()) + sure_sn, "n": secrets.token_hex(8)}
    j = json.dumps(yuk, separators=(",", ":")).encode()

    def b64(x: bytes) -> str:
        return base64.urlsafe_b64encode(x).rstrip(b"=").decode()
    return b64(j) + "." + b64(hmac.new(sir.encode("utf-8"), j, hashlib.sha256).digest())


def adim(ad: str, durum: str, mesaj: str = "", yuzde: int | float | None = None, ayar: dict | None = None) -> None:
    ayar = ayar if ayar is not None else ayar_oku()
    if durum not in ("basladi", "tamam", "hata", "uyari"):
        durum = "uyari"
    veri = {"adim": ad, "durum": durum, "mesaj": arindir(mesaj, ayar)[:4000]}
    if yuzde is not None:
        veri["yuzde"] = max(0, min(100, int(float(yuzde))))
    if os.environ.get("BENGI_KURU") == "1" and os.environ.get("BENGI_KURU_GONDER") != "1":
        print(f"[kuru] Bengi'ye: {json.dumps(veri, ensure_ascii=False)}")
        return
    gonder("adim", veri, ayar=ayar)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    eylem = argv[1]
    if eylem == "adim" and len(argv) >= 4:
        yuzde = argv[5] if len(argv) > 5 and argv[5] != "" else None
        adim(argv[2], argv[3], argv[4] if len(argv) > 4 else "", yuzde)
        return 0
    if eylem == "adres" and len(argv) >= 3:
        if os.environ.get("BENGI_KURU") == "1" and os.environ.get("BENGI_KURU_GONDER") != "1":
            print(f"[kuru] Bengi'ye adres: {argv[2]}")
            return 0
        gonder("adres", {"url": argv[2], "surum": argv[3] if len(argv) > 3 else ""})
        return 0
    if eylem == "nabiz" and len(argv) >= 3:
        cevap = gonder("nabiz", {"durum": json.loads(argv[2])}, deneme=1)
        print(json.dumps(cevap or {}, ensure_ascii=False))
        return 0 if cevap else 1
    if eylem == "yonetici_anahtari":
        print(yonetici_anahtari())
        return 0
    if eylem == "imza" and len(argv) >= 4:
        sir = str((ayar_oku().get("bengi") or {}).get("sir") or "")
        print(imza(sir, argv[2], argv[3].encode("utf-8")))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
