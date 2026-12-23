"""Bengi anahtarı (docs/LABORATUVAR.md > Anahtar).

lab_anahtar = b64url(json) + "." + b64url(hmac_sha256(json_bytes, LAB_SIR))

HMAC anahtarı LAB_SIR dizgesinin kendisidir (hex metnin UTF-8 baytları), PHP'deki
hash_hmac('sha256', $json, $sir, true) ile aynı.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from .araclar.temel import Kullanici

ROLLER = ("oncelikli", "yonetici", "sinirsiz", "uye")


class AnahtarHatasi(Exception):
    def __init__(self, mesaj: str = "Oturum anahtarı geçersiz ya da süresi dolmuş. Sayfayı yenile."):
        super().__init__(mesaj)
        self.mesaj = mesaj


def b64url(veri: bytes) -> str:
    return base64.urlsafe_b64encode(veri).rstrip(b"=").decode("ascii")


def b64url_coz(metin: str) -> bytes:
    pad = "=" * (-len(metin) % 4)
    return base64.urlsafe_b64decode(metin + pad)


def imza(veri: bytes, sir: str) -> bytes:
    return hmac.new(sir.encode("utf-8"), veri, hashlib.sha256).digest()


def olustur(yuk: dict, sir: str) -> str:
    """Testler ve araçlar için: Bengi'nin ürettiğiyle aynı biçim."""
    j = json.dumps(yuk, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return b64url(j) + "." + b64url(imza(j, sir))


def dogrula(anahtar: Optional[str], sir: str, simdi: Optional[float] = None) -> Kullanici:
    if not sir:
        raise AnahtarHatasi("Laboratuvar sırrı ayarlanmamış; yönetim kurulumu tamamlamalı.")
    if not anahtar or anahtar.count(".") != 1 or len(anahtar) > 8192:
        raise AnahtarHatasi()
    govde_b64, imza_b64 = anahtar.split(".", 1)
    try:
        govde = b64url_coz(govde_b64)
        gelen = b64url_coz(imza_b64)
    except Exception:
        raise AnahtarHatasi()
    beklenen = imza(govde, sir)
    # Karşılaştırma sabit zamanlı: önce özetler, sonra compare_digest.
    if not hmac.compare_digest(hashlib.sha256(gelen).digest(), hashlib.sha256(beklenen).digest()):
        raise AnahtarHatasi()
    try:
        yuk = json.loads(govde.decode("utf-8"))
        exp = int(yuk["exp"])
        uid = int(yuk["u"])
        rol = str(yuk.get("rol", "uye"))
    except Exception:
        raise AnahtarHatasi()
    if (simdi if simdi is not None else time.time()) >= exp:
        raise AnahtarHatasi("Oturum anahtarının süresi doldu. Sayfa yeni anahtar alıyor, tekrar dene.")
    if rol not in ROLLER or uid <= 0:
        raise AnahtarHatasi()
    koruma = bool(yuk.get("koruma", True))
    if rol == "uye":
        koruma = True  # sözleşme: uye için hep açık
    gece = bool(yuk.get("gece", False)) and rol != "uye"
    try:
        gunluk_sinir = max(0, int(yuk.get("gunluk", 0) or 0))
    except Exception:
        gunluk_sinir = 0
    return Kullanici(id=uid, kullanici_adi=str(yuk.get("k", "")), ad=str(yuk.get("ad", "")), rol=rol,
                     koruma=koruma, gunluk=gunluk_sinir, gece=gece, exp=exp)


# Görüntü anahtarı (önizleme iframe'i için, 10 dakika) ------------------------------------------

def goruntu_anahtari(sir: str, user_id: int, oge: str, sure_sn: int = 600) -> str:
    yuk = {"u": user_id, "t": oge, "exp": int(time.time()) + sure_sn, "n": secrets.token_hex(4), "g": 1}
    j = json.dumps(yuk, separators=(",", ":")).encode()
    return b64url(j) + "." + b64url(imza(b"onizle\n" + j, sir))


def goruntu_dogrula(sir: str, g: Optional[str], oge: str) -> int:
    """Geçerliyse user_id döner, değilse AnahtarHatasi."""
    if not g or g.count(".") != 1 or not sir:
        raise AnahtarHatasi("Önizleme bağlantısının süresi doldu.")
    a, b = g.split(".", 1)
    try:
        j = b64url_coz(a)
        gelen = b64url_coz(b)
        yuk = json.loads(j)
    except Exception:
        raise AnahtarHatasi("Önizleme bağlantısı geçersiz.")
    if not hmac.compare_digest(hashlib.sha256(gelen).digest(), hashlib.sha256(imza(b"onizle\n" + j, sir)).digest()):
        raise AnahtarHatasi("Önizleme bağlantısı geçersiz.")
    if yuk.get("g") != 1 or yuk.get("t") != oge or int(yuk.get("exp", 0)) <= time.time():
        raise AnahtarHatasi("Önizleme bağlantısının süresi doldu.")
    return int(yuk["u"])


# Köprü imzası ------------------------------------------------------------------------------------

def kopru_imzasi(sir: str, zaman: str, govde: bytes) -> str:
    return hmac.new(sir.encode("utf-8"), zaman.encode() + b"\n" + govde, hashlib.sha256).hexdigest()


def indir_imzasi(sir: str, zaman: str, dosya_id) -> str:
    return hmac.new(sir.encode("utf-8"), f"{zaman}\nindir:{dosya_id}".encode(), hashlib.sha256).hexdigest()
