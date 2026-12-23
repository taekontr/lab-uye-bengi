"""Doğrulama katmanı: doğru, yanlış ve denetlenemez iddialar (sahte model + yerel kum)."""
from __future__ import annotations

from lab.dogrulama import denetle
from lab.bilim.denetim import GecersizDenetim, kodu_denetle, tolerans

IDDIALAR = [
    {"metin": "∫_0^1 x^2 dx = 0.3333", "tur": "sayisal", "deger": "0.3333"},
    {"metin": "e sayısı yaklaşık 2.81", "tur": "sayisal", "deger": "2.81"},
    {"metin": "π ≈ 3.14159", "tur": "sayisal", "deger": "3.14159"},
    {"metin": "Kinetik enerji E = m v birimindedir", "tur": "birim", "birim_sol": "kg*m/s", "birim_sag": "J"},
    {"metin": "Bethe çözümüne göre E0/N = 1/4 - ln 2 (Bethe 1931)", "tur": "kaynak"},
    {"metin": "Bu yöntem en zarif yoldur", "tur": "diger"},
    {"metin": "d/dx sin(x)^2 = sin(2x)", "tur": "sembolik"},
    {"metin": "Lemma 1 ispatlandı", "tur": "ispat"},
]


def kurallar(sahte):
    sahte.kural(sistem="Extract the checkable", json={"iddialar": IDDIALAR})
    def hesap(govde):
        iddia = govde["messages"][-1]["content"].split("Claim:")[1]
        if "x^2 dx" in iddia:
            return {"json": {"kod": "import sympy as sp\nx = sp.symbols('x')\nhesaplanan = sp.integrate(x**2, (x, 0, 1))",
                             "beklenen": "0.3333"}}
        return {"json": {"kod": "import sympy as sp\nhesaplanan = sp.E", "beklenen": "2.81"}}
    sahte.kural(sistem="INDEPENDENTLY recomputes", fn=hesap)
    sahte.kural(sistem="independently checks the symbolic", json={
        "kod": "import sympy as sp\nx = sp.symbols('x')\nsonuc = sp.simplify(sp.diff(sp.sin(x)**2, x) - sp.sin(2*x)) == 0"})
    sahte.kural(sistem="Decide whether the source passage", json={"karar": "destekliyor", "neden": "aynı formül"})


async def test_dogru_yanlis_denetlenemez(kumlu, sahte):
    kurallar(sahte)
    b = await kumlu.baglam()
    kayitlar = [{"ad": "python", "durum": "tamam", "cikti_kisa": "[stdout]\n3.141592653589793\n"},
                {"ad": "ispat", "durum": "tamam", "rozet": "ispatlandi", "ozet": "İspat tamam (Lean)"}]
    kaynaklar = [{"dosya": "d1", "ad": "bethe.pdf", "sayfa": 4,
                  "metin": "Bethe çözümü taban durumu enerjisini verir: E0/N = J(1/4 - ln 2) (Bethe 1931)."}]
    s = await denetle(b, "Cevap metni: " + " ".join(i["metin"] for i in IDDIALAR), kayitlar, kaynaklar)
    durum = {i["metin"]: i["durum"] for i in s["iddialar"]}
    assert durum["∫_0^1 x^2 dx = 0.3333"] == "dogrulandi"
    assert durum["e sayısı yaklaşık 2.81"] == "celiski", s["iddialar"][1]
    assert durum["π ≈ 3.14159"] == "hesaplandi"
    assert durum["Kinetik enerji E = m v birimindedir"] == "celiski", s["iddialar"]
    assert durum["Bethe çözümüne göre E0/N = 1/4 - ln 2 (Bethe 1931)"] == "kaynakli"
    assert durum["Bu yöntem en zarif yoldur"] == "dogrulanmadi"
    assert durum["d/dx sin(x)^2 = sin(2x)"] == "dogrulandi"
    assert durum["Lemma 1 ispatlandı"] == "ispatlandi"
    assert s["ozet"] == {"dogrulandi": 2, "hesaplandi": 1, "ispatlandi": 1, "kaynakli": 1, "dogrulanmadi": 1,
                         "celiski": 2}
    e = next(i for i in s["iddialar"] if i["durum"] == "celiski" and i["tur"] == "sayisal")
    assert "2.718" in e["kanit"]
    assert not any(k.endswith("~dogrulama") for k in kumlu.ek["kum"].kaplar), "denetim çekirdeği kapanmalı"


async def test_kum_yoksa_ve_sabit_kod(ortam, sahte):
    sahte.kural(sistem="Extract the checkable", json={"iddialar": IDDIALAR[:1]})
    b = await ortam.baglam()
    s = await denetle(b, "∫_0^1 x^2 dx = 0.3333 olarak bulunur.", [], [])
    assert s["iddialar"][0]["durum"] == "dogrulanmadi" and "ortamı yok" in s["iddialar"][0]["kanit"]
    # Model yalnız sözüyle doğrulatamaz: sabit atayan kod geçersiz
    try:
        kodu_denetle("hesaplanan = 0.3333", "hesaplanan")
        assert False
    except GecersizDenetim:
        pass
    kodu_denetle("import math\nhesaplanan = math.pi / 4", "hesaplanan")
    assert tolerans("2.72")[1] > 0.0049 and tolerans("42") == (0.0, 1e-9)


async def test_sabit_kodla_dogrulanamaz(kumlu, sahte):
    sahte.kural(sistem="Extract the checkable", json={"iddialar": [IDDIALAR[0]]})
    sahte.kural(sistem="INDEPENDENTLY recomputes", json={"kod": "hesaplanan = 0.3333", "beklenen": "0.3333"})
    b = await kumlu.baglam()
    s = await denetle(b, "∫_0^1 x^2 dx = 0.3333", [], [])
    assert s["iddialar"][0]["durum"] == "dogrulanmadi"


async def test_bos_ve_model_hatasi(ortam, sahte):
    b = await ortam.baglam()
    assert (await denetle(b, "kısa", [], []))["iddialar"] == []
    sahte.kural(sistem="Extract the checkable", metin="bu JSON değil")
    s = await denetle(b, "Uzunca bir cevap metni burada duruyor.", [], [])
    assert s["iddialar"] == [] and s.get("hata")
