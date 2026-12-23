"""Modelin yazdığı denetim kodunu güvenle sarmalar ve sonucunu okur.

İlke: "doğrulandı" demek için modelin sözü yetmez. Model yalnız hesabı yapan kodu yazar; kod kumda bağımsız çalışır ve
karşılaştırmayı (iddia edilen değer ile hesaplanan değer) bizim kodumuz yapar. Kod bir sabiti doğrudan sonuç diye
atıyorsa (hesap yoksa) denetim geçersiz sayılır.
"""
from __future__ import annotations

import ast
import json
import re
from typing import Any, Optional

ISARET = "@@BENGI_DENETIM@@"


class GecersizDenetim(Exception):
    pass


def _sabit_mi(dugum: ast.AST) -> bool:
    if isinstance(dugum, ast.Constant):
        return True
    if isinstance(dugum, ast.UnaryOp) and isinstance(dugum.operand, ast.Constant):
        return True
    if isinstance(dugum, (ast.Tuple, ast.List)):
        return all(_sabit_mi(e) for e in dugum.elts)
    return False


def kodu_denetle(kod: str, hedef: str) -> None:
    """Kod sözdizimi doğru mu, `hedef` değişkenine atama var mı, atama bir hesap mı (sabit değil)?"""
    try:
        agac = ast.parse(kod)
    except SyntaxError as e:
        raise GecersizDenetim(f"Denetim kodunda sözdizimi hatası: {e.msg} (satır {e.lineno})")
    atamalar = []
    for d in ast.walk(agac):
        if isinstance(d, ast.Assign):
            for t in d.targets:
                if isinstance(t, ast.Name) and t.id == hedef:
                    atamalar.append(d.value)
        elif isinstance(d, (ast.AugAssign, ast.AnnAssign)) and isinstance(getattr(d, "target", None), ast.Name) \
                and d.target.id == hedef and d.value is not None:
            atamalar.append(d.value)
    if not atamalar:
        raise GecersizDenetim(f"Denetim kodu '{hedef}' değişkenini atamıyor.")
    if all(_sabit_mi(v) for v in atamalar):
        raise GecersizDenetim(f"Denetim kodu '{hedef}' değişkenine hesap yapmadan sabit bir değer atıyor.")
    hesap = any(isinstance(d, (ast.Call, ast.BinOp, ast.Attribute, ast.Subscript)) for d in ast.walk(agac))
    if not hesap:
        raise GecersizDenetim("Denetim kodu hiçbir hesap yapmıyor.")


_KARSILASTIR = r'''
def __bengi_sayi(x):
    import sympy as __sp
    if isinstance(x, str):
        x = __sp.sympify(x, rational=False)
    try:
        import numpy as __np
        if isinstance(x, __np.ndarray) and x.size == 1:
            x = x.item()
    except Exception:
        pass
    if hasattr(x, "magnitude") and hasattr(x, "units"):      # pint niceliği
        x = x.magnitude
    if hasattr(x, "nominal_value"):                           # uncertainties
        x = x.nominal_value
    return x

def __bengi_karsilastir(h, b, bagil, mutlak):
    import sympy as __sp
    h = __bengi_sayi(h); b = __bengi_sayi(b)
    try:
        hs = complex(__sp.N(h, 30)); bs = complex(__sp.N(b, 30))
        fark = abs(hs - bs)
        return bool(fark <= max(bagil * abs(bs), mutlak)), "sayisal", f"{hs.real if abs(hs.imag) < 1e-300 else hs}"
    except (TypeError, ValueError):
        pass
    d = __sp.simplify(__sp.sympify(h) - __sp.sympify(b))
    if d == 0:
        return True, "sembolik", str(h)
    if d.free_symbols:
        import random
        rnd = random.Random(12345)
        semboller = sorted(d.free_symbols, key=str)
        for _ in range(8):
            deger = {s: __sp.Rational(rnd.randint(11, 97), rnd.randint(7, 31)) for s in semboller}
            v = complex(__sp.N(d.subs(deger), 30))
            if abs(v) > 1e-12 * max(1.0, abs(complex(__sp.N(__sp.sympify(b).subs(deger), 30)))):
                return False, "sembolik (rastgele noktalar)", str(h)
        return True, "sembolik (8 rastgele noktada eşit; genel eşitlik kanıtlanmadı)", str(h)
    return False, "sembolik", str(h)
'''


def sarmala_esitlik(kod: str) -> str:
    """Kod `sonuc` (bool) atar. Çıktı: ISARET + {"sonuc": bool|None, "hata"?}."""
    kodu_denetle(kod, "sonuc")
    return f'''
import json as __j
__ad = {{"__name__": "__bengi_denetim__"}}
try:
    exec(compile({kod!r}, "<denetim>", "exec"), __ad)
    __s = __ad.get("sonuc")
    try:
        import sympy as __sp
        if isinstance(__s, __sp.logic.boolalg.Boolean):
            __s = bool(__s)
    except Exception:
        pass
    try:
        import numpy as __np
        if isinstance(__s, __np.bool_):
            __s = bool(__s)
    except Exception:
        pass
    if not isinstance(__s, bool):
        raise TypeError("sonuc bool olmali, " + type(__s).__name__ + " geldi")
    print({ISARET!r} + __j.dumps({{"sonuc": __s, "not": str(__ad.get("not_", ""))[:300]}}))
except Exception as __e:
    print({ISARET!r} + __j.dumps({{"hata": (type(__e).__name__ + ": " + str(__e))[:500]}}))
'''


def sarmala_deger(kod: str, beklenen: str, bagil: float, mutlak: float) -> str:
    """Kod `hesaplanan` atar; karşılaştırmayı bizim fonksiyonumuz yapar."""
    kodu_denetle(kod, "hesaplanan")
    return f'''
import json as __j
{_KARSILASTIR}
__ad = {{"__name__": "__bengi_denetim__"}}
try:
    exec(compile({kod!r}, "<denetim>", "exec"), __ad)
    if "hesaplanan" not in __ad:
        raise NameError("hesaplanan tanımlanmadı")
    __ok, __yol, __h = __bengi_karsilastir(__ad["hesaplanan"], {beklenen!r}, {float(bagil)!r}, {float(mutlak)!r})
    print({ISARET!r} + __j.dumps({{"sonuc": bool(__ok), "yontem": __yol, "hesaplanan": __h[:300]}}))
except Exception as __e:
    print({ISARET!r} + __j.dumps({{"hata": (type(__e).__name__ + ": " + str(__e))[:500]}}))
'''


def ciktiyi_coz(stdout: str) -> Optional[dict]:
    for satir in reversed((stdout or "").splitlines()):
        if satir.startswith(ISARET):
            try:
                return json.loads(satir[len(ISARET):])
            except Exception:
                return None
    return None


def tolerans(beklenen: str) -> tuple[float, float]:
    """İddiada yazılan basamak sayısına göre tolerans: "2.72" → yarım birim son basamak."""
    m = re.fullmatch(r"\s*[-+]?(\d+)(?:\.(\d+))?(?:[eE]([-+]?\d+))?\s*", beklenen or "")
    if not m:
        return 1e-9, 1e-12
    ondalik = len(m.group(2) or "")
    us = int(m.group(3) or 0)
    tamsayi = m.group(2) is None and m.group(3) is None
    if tamsayi:
        return 0.0, 1e-9
    mutlak = 0.5 * 10 ** (-(ondalik) + us)
    return 1e-12, mutlak * (1 + 1e-9)
