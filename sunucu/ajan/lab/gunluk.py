"""Yapılandırılmış günlük.

Gizlilik kuralı: sohbet içeriği, dosya içeriği, araç girdisi ya da çıktısı ASLA yazılmaz.
Bunu çağıranın dikkatine bırakmıyoruz: yalnız izinli alan adları yazılır, metin alanları kısaltılır.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from typing import Any

IZINLI = {
    "user_id", "rol", "token", "girdi_token", "cikti_token", "dusunce_token", "tok_sn", "arac", "hata", "hata_kodu",
    "sure_ms", "kategori", "durum", "adet", "boyut", "model", "uc", "kod", "effort", "adim", "gece", "sayi",
    "modul", "asama", "deneme", "bekleme_sn", "konum", "eylem", "kalan",
}

_log = logging.getLogger("lab")
if not _log.handlers:
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_h)
    _log.setLevel(logging.INFO)
    _log.propagate = False


def _temizle(deger: Any) -> Any:
    if isinstance(deger, (int, float, bool)) or deger is None:
        return deger
    s = str(deger)
    # Hata metinleri bile içerik taşıyabilir: tek satır, kısa.
    s = s.replace("\n", " ")
    return s[:160]


def yaz(olay: str, seviye: str = "info", **alanlar: Any) -> None:
    kayit = {"zaman": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "olay": olay}
    for k, v in alanlar.items():
        if k in IZINLI:
            kayit[k] = _temizle(v)
    satir = json.dumps(kayit, ensure_ascii=False)
    if seviye == "hata":
        _log.error(satir)
    elif seviye == "uyari":
        _log.warning(satir)
    else:
        _log.info(satir)


def bilgi(olay: str, **alanlar: Any) -> None:
    yaz(olay, "info", **alanlar)


def uyari(olay: str, **alanlar: Any) -> None:
    yaz(olay, "uyari", **alanlar)


def hata(olay: str, **alanlar: Any) -> None:
    yaz(olay, "hata", **alanlar)


def hata_turu(e: BaseException) -> str:
    """İstisnanın yalnız türü (mesajı içerik taşıyabilir)."""
    return type(e).__name__
