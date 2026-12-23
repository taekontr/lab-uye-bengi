"""sabitler (CODATA, scipy.constants) ve birim (Pint ile dönüşüm ve boyut denetimi)."""
from __future__ import annotations

import functools
import math
import re

from ._ortak import arac, hata
from .temel import AracSonucu, Baglam

TR_ADLAR = {
    "ışık hızı": "speed of light in vacuum", "isik hizi": "speed of light in vacuum",
    "planck sabiti": "Planck constant", "indirgenmiş planck": "reduced Planck constant", "hbar": "reduced Planck constant",
    "elektron kütlesi": "electron mass", "proton kütlesi": "proton mass", "nötron kütlesi": "neutron mass",
    "temel yük": "elementary charge", "elektron yükü": "elementary charge", "boltzmann": "Boltzmann constant",
    "avogadro": "Avogadro constant", "gaz sabiti": "molar gas constant", "kütle çekim": "Newtonian constant of gravitation",
    "kütleçekim sabiti": "Newtonian constant of gravitation", "ince yapı": "fine-structure constant",
    "boşluğun geçirgenliği": "vacuum electric permittivity", "vakum geçirgenliği": "vacuum electric permittivity",
    "manyetik geçirgenlik": "vacuum mag. permeability", "bohr yarıçapı": "Bohr radius", "rydberg": "Rydberg constant",
    "stefan boltzmann": "Stefan-Boltzmann constant", "bohr magnetonu": "Bohr magneton",
    "atomik kütle birimi": "atomic mass constant", "faraday": "Faraday constant", "wien": "Wien wavelength displacement law constant",
}
SEMBOLLER = {"c": "speed of light in vacuum", "h": "Planck constant", "hbar": "reduced Planck constant",
             "m_e": "electron mass", "me": "electron mass", "m_p": "proton mass", "mp": "proton mass",
             "m_n": "neutron mass", "e": "elementary charge", "k_b": "Boltzmann constant", "kb": "Boltzmann constant",
             "k": "Boltzmann constant", "n_a": "Avogadro constant", "na": "Avogadro constant", "r": "molar gas constant",
             "g": "Newtonian constant of gravitation", "alpha": "fine-structure constant",
             "epsilon_0": "vacuum electric permittivity", "eps0": "vacuum electric permittivity",
             "mu_0": "vacuum mag. permeability", "mu0": "vacuum mag. permeability", "a_0": "Bohr radius",
             "a0": "Bohr radius", "sigma": "Stefan-Boltzmann constant", "mu_b": "Bohr magneton", "u": "atomic mass constant",
             "f": "Faraday constant", "r_inf": "Rydberg constant"}


def _codata_surum() -> str:
    try:
        import scipy.constants._codata as cd
        s = str(getattr(cd, "_current_codata", "") or "")
        m = re.search(r"(\d{4})", s)
        return f"CODATA {m.group(1)}" if m else "CODATA (scipy)"
    except Exception:
        return "CODATA (scipy)"


async def _sabitler(b: Baglam, girdi: dict) -> AracSonucu:
    import scipy.constants as sc
    ad = str(girdi.get("ad") or "").strip()
    if not ad:
        return hata("Sabitin adı ya da sembolü gerekli (ör. 'electron mass', 'hbar', 'ince yapı').", "Ad yok")
    tablo = sc.physical_constants
    anahtar = ad.lower()
    adaylar: list[str] = []
    if anahtar in SEMBOLLER:
        adaylar = [SEMBOLLER[anahtar]]
    elif anahtar in TR_ADLAR:
        adaylar = [TR_ADLAR[anahtar]]
    else:
        for tr, en in TR_ADLAR.items():
            if tr in anahtar:
                adaylar.append(en)
        if not adaylar:
            if ad in tablo:
                adaylar = [ad]
            else:
                kelimeler = anahtar.split()
                adaylar = [k for k in tablo if all(w in k.lower() for w in kelimeler)]
                adaylar.sort(key=len)
    adaylar = [a for a in dict.fromkeys(adaylar) if a in tablo][:12]
    if not adaylar:
        return AracSonucu(metin=f"'{ad}' adlı bir CODATA sabiti bulunamadı. İngilizce adla dene (ör. 'proton mass').",
                          ozet="Bulunamadı", durum="hata")
    surum = _codata_surum()
    satirlar = [f"Kaynak: {surum} (scipy.constants)"]
    for a in adaylar:
        deger, birim, belirsizlik = tablo[a]
        tam = "tam (tanım gereği)" if belirsizlik == 0 else f"± {belirsizlik:.3g} (bağıl {belirsizlik / abs(deger):.2g})"
        satirlar.append(f"- {a}: {deger!r} {birim}  {tam}")
    return AracSonucu(metin="\n".join(satirlar), ozet=f"{adaylar[0]} = {tablo[adaylar[0]][0]:.10g} {tablo[adaylar[0]][1]}")


@functools.lru_cache(maxsize=1)
def _kayit():
    import pint
    u = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
    return u


def _nicelik(u, ifade: str):
    ifade = ifade.strip().replace("·", "*").replace("×", "*").replace("−", "-").replace("^", "**")
    ifade = re.sub(r"(?<=\d),(?=\d)", ".", ifade)
    if len(ifade) > 400:
        raise ValueError("İfade çok uzun.")
    return u.Quantity(ifade) if not re.search(r"[*/()]", ifade) else u.parse_expression(ifade)


def _boyut(q) -> str:
    return str(q.dimensionality) if hasattr(q, "dimensionality") else "boyutsuz"


async def _birim(b: Baglam, girdi: dict) -> AracSonucu:
    try:
        u = _kayit()
    except Exception:
        return hata("Pint kurulu değil.", "Pint yok")
    import pint
    islem = str(girdi.get("islem") or ("donustur" if girdi.get("hedef") else ("karsilastir" if girdi.get("sag") else "boyut")))
    try:
        if islem == "donustur":
            q = _nicelik(u, str(girdi.get("nicelik") or girdi.get("ifade") or ""))
            hedef = str(girdi.get("hedef") or "").replace("^", "**")
            if not hedef:
                return hata("Hedef birim gerekli.", "Hedef yok")
            if not hasattr(q, "to"):
                q = u.Quantity(q)
            sonuc = q.to(hedef)
            return AracSonucu(metin=f"{q:~P} = {sonuc.magnitude!r} {sonuc.units:~P}  (boyut: {_boyut(q)})",
                              ozet=f"{sonuc:.6g~P}", rozet="hesaplandi")
        if islem == "karsilastir":
            sol = _nicelik(u, str(girdi.get("sol") or ""))
            sag = _nicelik(u, str(girdi.get("sag") or ""))
            sol = sol if hasattr(sol, "to") else u.Quantity(sol)
            sag = sag if hasattr(sag, "to") else u.Quantity(sag)
            ayni = sol.dimensionality == sag.dimensionality
            satirlar = [f"Sol boyut: {_boyut(sol)}", f"Sağ boyut: {_boyut(sag)}",
                        f"Boyutlar {'AYNI' if ayni else 'FARKLI'}."]
            if ayni:
                a, c = sol.to_base_units().magnitude, sag.to_base_units().magnitude
                bagil = abs(a - c) / max(abs(a), abs(c), 1e-300)
                tol = float(girdi.get("tolerans") or 1e-6)
                satirlar.append(f"SI temel birimde: {a!r} ile {c!r}; bağıl fark {bagil:.3g} "
                                f"({'eşit' if bagil <= tol else 'eşit DEĞİL'}, tolerans {tol:g})")
            return AracSonucu(metin="\n".join(satirlar), ozet="Boyutlar aynı" if ayni else "Boyutlar farklı",
                              rozet="hesaplandi")
        q = _nicelik(u, str(girdi.get("ifade") or girdi.get("nicelik") or ""))
        q = q if hasattr(q, "to_base_units") else u.Quantity(q)
        tb = q.to_base_units()
        return AracSonucu(metin=f"{q:~P}\nBoyut: {_boyut(q)}\nSI temel birimlerde: {tb.magnitude!r} {tb.units:~P}",
                          ozet=f"Boyut: {_boyut(q)}", rozet="hesaplandi")
    except pint.DimensionalityError as e:
        return AracSonucu(metin=f"Boyut uyuşmazlığı: {e}", ozet="Boyut uyuşmazlığı", durum="tamam")
    except (pint.UndefinedUnitError, pint.errors.DefinitionSyntaxError) as e:
        return hata(f"Tanınmayan birim: {e}", "Tanınmayan birim")
    except Exception as e:
        return hata(f"İfade çözümlenemedi: {type(e).__name__}: {str(e)[:200]}", "Çözümlenemedi")


ARACLAR = [
    arac(ad="sabitler", baslik="Fizik sabiti aranıyor",
         aciklama=("Look up CODATA physical constants (value, unit, uncertainty) from scipy.constants. Accepts English "
                   "names, common symbols (hbar, m_e, alpha, epsilon_0) or Turkish names."),
         sema={"properties": {"ad": {"type": "string"}}, "required": ["ad"]},
         calistir=_sabitler, canli_sure_sn=20, gece_sure_sn=20),
    arac(ad="birim", baslik="Birim denetleniyor",
         aciklama=("Units and dimensional analysis with Pint. islem='donustur' (nicelik + hedef, e.g. '9.81 m/s^2' → "
                   "'ft/s^2'), 'boyut' (dimension and SI base form of an expression like 'kg*m^2/s^2'), 'karsilastir' "
                   "(sol vs sag: same dimension? equal value?). Use it to check every physics formula's units."),
         sema={"properties": {"islem": {"type": "string", "enum": ["donustur", "boyut", "karsilastir"]},
                              "nicelik": {"type": "string"}, "hedef": {"type": "string"}, "ifade": {"type": "string"},
                              "sol": {"type": "string"}, "sag": {"type": "string"}, "tolerans": {"type": "number"}}},
         calistir=_birim, canli_sure_sn=20, gece_sure_sn=20),
]
