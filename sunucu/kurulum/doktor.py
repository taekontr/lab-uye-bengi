#!/usr/bin/env python3
"""Kurulum doktoru: bir adım düşünce teşhisi Bengi'nin yapay zekasına sorar, yalnız güvenli bir düzeltme listesinden seçtirir.

Akış: günlüğün son satırları (gizliler kopru.arindir ile silinmiş) + o an uygulanabilecek düzeltmelerin listesi
köprüyle Bengi'ye gider (eylem 'teshis'); Bengi sitenin yapay zekasına sorar, model listeden birini seçer. Burada
seçim bir kez daha denetlenir: liste dışıysa ya da parametre sınır dışıysa kırpılır ya da yok sayılır. Yapay zeka
hiçbir zaman komut yazmaz; düzeltmeyi uygulayan kod bu depodadır (modeller.py, kur.sh).

  python3 doktor.py adim <adım adı> <günlük dosyası> [denenen1;denenen2]
      Kurulum adımı düştüğünde kur.sh çağırır. Çıktı tek satır: tekrar | lean_kapat | atla | vazgec
      (yapay zeka kapalıysa ya da cevap yoksa: ilk denemede tekrar, sonra vazgec).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
import kopru  # noqa: E402

KURU = os.environ.get("BENGI_KURU") == "1"

# Kurulum adımlarında atlanabilenler: düşerlerse oda yine açılır, yalnız o özellik kapalı kalır.
ATLANABILIR = {
    "searxng": "Web araması kapalı kalır (model internette arama yapamaz, arXiv ve sayfa okuma çalışır).",
    "gozcu": "Düşen servisleri kendiliğinden açan gözcü kapalı kalır.",
}


def _sinirla(deger, tanim: dict):
    tur = tanim.get("tur")
    if tur == "sayi":
        try:
            x = float(deger)
        except (TypeError, ValueError):
            x = float(tanim.get("varsayilan", tanim.get("en_az", 0)))
        return max(float(tanim["en_az"]), min(float(tanim["en_cok"]), x))
    if tur == "secenek":
        return deger if deger in tanim["secenekler"] else tanim["secenekler"][0]
    return None


def sor(adim: str, gunluk: str, secenekler: list[dict], denenenler: list[str] | None = None) -> dict | None:
    """Bengi'ye sorar. Dönüş: {"id", "parametreler", "teshis"} ya da None (cevap yok, yapay zeka kapalı, sınır)."""
    if KURU:
        return None
    ayar = kopru.ayar_oku()
    temiz = kopru.arindir(gunluk[-12000:], ayar)
    eski = kopru.SURE_SN
    kopru.SURE_SN = 100.0   # yapay zeka cevabı birkaç saniyeden uzun sürebilir
    try:
        y = kopru.gonder("teshis", {"adim": adim, "gunluk": temiz, "secenekler": secenekler,
                                    "denenenler": list(denenenler or [])[-10:]}, deneme=1, ayar=ayar)
    finally:
        kopru.SURE_SN = eski
    if not y or not y.get("secim"):
        return None
    tanimlar = {s["id"]: s for s in secenekler}
    sid = str(y["secim"])
    if sid not in tanimlar:
        return None
    param = {}
    for ad, tanim in (tanimlar[sid].get("parametreler") or {}).items():
        param[ad] = _sinirla((y.get("parametreler") or {}).get(ad), tanim)
    return {"id": sid, "parametreler": param, "teshis": str(y.get("teshis") or "")[:400]}


def adim_secenekleri(adim: str) -> list[dict]:
    s = [{"id": "tekrar", "aciklama": "Adımı olduğu gibi yeniden çalıştır (geçici ağ, kilit, zaman aşımı, yarış gibi sorunlar için)."}]
    if adim == "imajlar":
        s.append({"id": "lean_kapat", "aciklama": "Lean + Mathlib imajını kurmadan devam et (ispat aracı kapanır, Python sandığı kalır). "
                                                 "Hata Lean ya da Mathlib derlemesindeyse seç."})
    if adim in ATLANABILIR:
        s.append({"id": "atla", "aciklama": "Bu adımı atla. " + ATLANABILIR[adim]})
    s.append({"id": "vazgec", "aciklama": "Güvenli bir düzeltme yok; kurulum dursun ve yönetici baksın."})
    return s


def main(argv: list[str]) -> int:
    if len(argv) >= 4 and argv[1] == "adim":
        adim, yol = argv[2], Path(argv[3])
        denenen = [x for x in (argv[4].split(";") if len(argv) > 4 else []) if x]
        gunluk = yol.read_text(encoding="utf-8", errors="replace") if yol.exists() else ""
        secenekler = adim_secenekleri(adim)
        cevap = sor(adim, gunluk, secenekler, denenen)
        if cevap is None:
            print("tekrar" if not denenen else "vazgec")
            return 0
        if cevap["teshis"]:
            kopru.adim(adim, "uyari", "Teşhis: " + cevap["teshis"])
        print(cevap["id"])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
