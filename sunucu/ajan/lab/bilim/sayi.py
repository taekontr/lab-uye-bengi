"""Metindeki sayıları bulma ve yazılan basamağa göre toleranslı eşleştirme (araç çıktısı ↔ iddia)."""
from __future__ import annotations

import math
import re

_SAYI = re.compile(r"(?<![\w.])[-−+]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:\s*(?:[eE]|×\s*10\^?|x\s*10\^|\\times\s*10\^)\s*\{?"
                   r"[-−+]?\d+\}?)?")


def sayilar(metin: str) -> list[tuple[float, float]]:
    """(değer, mutlak tolerans) listesi. Tolerans yazılan son basamağın yarısıdır. Ondalık virgül de okunur."""
    sonuc = []
    for m in _SAYI.finditer(metin or ""):
        s = m.group(0).replace("−", "-").replace(" ", "")
        us = 0
        mus = re.search(r"(?:[eE]|×10\^?|x10\^|\\times10\^)\{?([-+]?\d+)\}?$", s)
        govde = s
        if mus:
            us = int(mus.group(1))
            govde = s[:mus.start()]
        adaylar = [govde.replace(",", ".")] if govde.count(",") == 1 and "." not in govde else [govde]
        for g in adaylar:
            try:
                v = float(g) * 10 ** us
            except ValueError:
                continue
            ondalik = len(g.split(".")[1]) if "." in g else 0
            tol = 0.5 * 10 ** (us - ondalik)
            if not math.isfinite(v):
                continue
            sonuc.append((v, tol))
    return sonuc


def eslesir(deger: float, tol: float, metin: str, bagil: float = 1e-9) -> bool:
    """`deger` (yazıldığı hassasiyette, ± tol) metindeki bir sayıyla tutuyor mu? Metindeki sayı en az iddia kadar
    hassas olmalı (daha kaba bir çıktı daha ince bir iddiayı doğrulamaz)."""
    for v, t in sayilar(metin):
        if t > tol * 1.0001 and t > bagil * abs(v):
            continue
        if abs(v - deger) <= max(tol + t, bagil * max(abs(v), abs(deger))):
            return True
    return False


def anlamli_sayilar(metin: str) -> list[tuple[float, float]]:
    """Denetime değer sayılar: 0, 1, 2 gibi küçük tam sayılar ve yıl/sıra gibi şeyler ayıklanır."""
    sonuc = []
    for v, t in sayilar(metin):
        if t >= 0.5 and abs(v) < 10:
            continue
        sonuc.append((v, t))
    return sonuc
