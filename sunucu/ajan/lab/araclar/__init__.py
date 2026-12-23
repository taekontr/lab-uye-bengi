"""Araç kaydı: bu paketteki (temel ve __init__ dışındaki) her modülün ARACLAR listesini toplar.

İçe aktarma hatası olan modül günlüğe yazılıp atlanır; ad çakışması hatadır.
"""
from __future__ import annotations

import importlib
import pkgutil
from typing import Optional

from .. import gunluk
from .temel import Arac

ATLA = {"temel", "__init__"}


class AdCakismasi(Exception):
    pass


def topla(kati: bool = True, haric: Optional[set[str]] = None) -> tuple[dict[str, Arac], dict[str, str]]:
    """(ad → Arac, modül → hata) döner. kati=True ise ad çakışmasında AdCakismasi; değilse ilk gelen kalır."""
    araclar: dict[str, Arac] = {}
    hatalar: dict[str, str] = {}
    for bilgi in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        ad = bilgi.name
        if ad in ATLA or ad.startswith("_") or (haric and ad in haric):
            continue
        try:
            modul = importlib.import_module(f"{__name__}.{ad}")
        except Exception as e:
            hatalar[ad] = f"{type(e).__name__}: {str(e)[:200]}"
            gunluk.hata("arac_modulu_yuklenemedi", modul=ad, hata=gunluk.hata_turu(e))
            continue
        liste = getattr(modul, "ARACLAR", None)
        if not isinstance(liste, (list, tuple)):
            continue
        for arac in liste:
            if not isinstance(arac, Arac):
                hatalar[f"{ad}"] = "ARACLAR içinde Arac olmayan öğe"
                continue
            if arac.ad in araclar:
                mesaj = f"Araç adı çakışması: '{arac.ad}' ({ad})"
                if kati:
                    raise AdCakismasi(mesaj)
                hatalar[f"{ad}:{arac.ad}"] = mesaj
                gunluk.hata("arac_ad_cakismasi", modul=ad, arac=arac.ad)
                continue
            araclar[arac.ad] = arac
    return araclar, hatalar
