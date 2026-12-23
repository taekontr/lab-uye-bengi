"""python, defter_oku, Tuval araçları, not_yaz, sonuc_ekle, sabitler, birim, hakem (yerel kum + sahte model)."""
from __future__ import annotations

import json
import shutil

import pytest

from lab import tuval as tv
from lab.araclar import fizik, hakem, proje_araclari, python_araci, tuval_araclari


def A(modul, ad):
    return {a.ad: a for a in modul.ARACLAR}[ad]


async def test_python_defter_ve_grafik(kumlu):
    b = await kumlu.baglam()
    r = await A(python_araci, "python").calistir(b, {"kod": "import sympy as sp\nx = sp.symbols('x')\n"
                                                         "print(sp.integrate(sp.exp(-x**2), (x, -sp.oo, sp.oo)))"})
    assert r.durum == "tamam" and r.rozet == "hesaplandi" and "sqrt(pi)" in r.metin
    defter = await kumlu.depo.tuval_getir(1, r.tuval)
    assert defter["veri"]["tur"] == "defter" and defter["veri"]["meta"]["ana"]
    r2 = await A(python_araci, "python").calistir(b, {"kod": "import matplotlib.pyplot as plt\n"
                                                          "plt.plot([0,1,2],[0,1,4]); plt.title('kare'); plt.show()\nx"})
    assert r2.durum == "tamam" and "görsel" in r2.ozet
    grafik = await kumlu.depo.tuval_getir(1, r2.tuval)
    assert grafik["veri"]["tur"] == "grafik"
    fig = json.loads(grafik["veri"]["icerik"])
    assert fig["layout"]["images"][0]["source"].startswith("data:image/png;base64,")
    assert (b.proje_dizini / grafik["veri"]["meta"]["png"]).is_file()
    # defter iki hücreli, ikinci hücrede görsel çıktı var; tuval olayı basıldı
    nb = tv.defter_coz((await kumlu.depo.tuval_getir(1, defter["kimlik"]))["veri"]["icerik"])
    assert len(nb["cells"]) == 2 and any(o["output_type"] == "display_data" for o in nb["cells"][1]["outputs"])
    assert any(ad == "tuval" for ad, _ in kumlu.olaylar)
    assert r2.ekler and r2.ekler[0]["yol"].endswith(".png")
    r3 = await A(python_araci, "python").calistir(b, {"kod": "undefined_name + 1"})
    assert r3.durum == "hata" and "NameError" in r3.ozet and r3.rozet is None
    r4 = await A(python_araci, "defter_oku").calistir(b, {"son": 2})
    assert "Hücre 1" in r4.metin and "Hücre 2" in r4.metin and "NameError" in r4.metin
    r5 = await A(python_araci, "defter_oku").calistir(b, {"hucre": 0})
    assert "sqrt(pi)" in r5.metin


async def test_tuval_araclari(ortam):
    b = await ortam.baglam()
    r = await A(tuval_araclari, "grafik").calistir(b, {"figur": {"data": [{"type": "scatter", "x": [1], "y": [2]}]},
                                                      "ad": "G"})
    assert r.durum == "tamam" and r.tuval
    r = await A(tuval_araclari, "grafik").calistir(b, {"figur": {"data": "bozuk"}})
    assert r.durum == "hata"
    r = await A(tuval_araclari, "tuval_yaz").calistir(b, {"tur": "belge", "ad": "Not", "icerik": "# Başlık\n$x^2$"})
    k = r.tuval
    r = await A(tuval_araclari, "tuval_yaz").calistir(b, {"tur": "belge", "icerik": "# Başlık 2", "kimlik": k})
    assert "sürüm 2" in r.ozet
    r = await A(tuval_araclari, "tuval_yaz").calistir(b, {"tur": "bilinmeyen", "icerik": "x"})
    assert r.durum == "hata"
    r = await A(tuval_araclari, "sahne_3d").calistir(b, {"bicim": "threejs", "icerik": "scene.add(new THREE.Mesh())"})
    oge = await ortam.depo.tuval_getir(1, r.tuval)
    assert oge["veri"]["tur"] == "sahne"
    r = await A(tuval_araclari, "sahne_3d").calistir(b, {"bicim": "3dmol", "icerik": "ATOM ...", "molekul_bicim": "pdb"})
    assert (await ortam.depo.tuval_getir(1, r.tuval))["veri"]["meta"]["bicim"] == "3dmol"


async def test_pdf_derle(ortam):
    b = await ortam.baglam()
    r = await A(tuval_araclari, "pdf_derle").calistir(b, {"tex": "\\documentclass{article}\\begin{document}Merhaba "
                                                                "$x^2$\\end{document}", "ad": "deneme"})
    if tv.pdf_motoru() is None:
        assert r.durum == "hata" and "LaTeX motoru" in r.metin
    else:
        assert r.durum == "tamam" and (b.proje_dizini / "belgeler" / "deneme.pdf").is_file()
        r = await A(tuval_araclari, "pdf_derle").calistir(b, {"tex": "\\documentclass{article}\\begin{document}"
                                                                    "\\undefinedmacro\\end{document}"})
        assert r.durum == "hata" and "Undefined control sequence" in r.metin
    assert tuval_araclari.latex_hatalari("! Undefined control sequence.\nl.3 \\foo") == \
        ["! Undefined control sequence. (l.3 \\foo)"]


async def test_not_ve_sonuc_ekle(kumlu):
    b = await kumlu.baglam()
    r = await A(proje_araclari, "not_yaz").calistir(b, {"metin": "İlk bulgu"})
    await A(proje_araclari, "not_yaz").calistir(b, {"metin": "İkinci bulgu"})
    notlar = await kumlu.depo.not_oku(1, b.proje)
    assert "İlk bulgu" in notlar and "İkinci bulgu" in notlar
    se = A(proje_araclari, "sonuc_ekle")
    r = await se.calistir(b, {"baslik": "pi", "ifade": "\\pi \\approx 3.14159", "rozet": "hesaplandi",
                             "kod": "import math\nprint(math.pi)"})
    assert r.rozet == "hesaplandi" and "eklendi (hesaplandi)" in r.metin
    r = await se.calistir(b, {"baslik": "yanlış", "ifade": "e \\approx 2.81", "rozet": "hesaplandi",
                             "kod": "import math\nprint(math.e)"})
    assert r.rozet is None and "dogrulanmadi" in r.metin and "üretmedi" in r.metin
    r = await se.calistir(b, {"baslik": "kodsuz", "ifade": "x = 5", "rozet": "hesaplandi"})
    assert "kodu verilmedi" in r.metin
    r = await se.calistir(b, {"baslik": "ispat", "ifade": "T", "rozet": "ispatlandi", "lean": "theorem t : True := trivial"})
    assert "Lean çalışmıyor" in r.metin
    sonuclar = await kumlu.depo.sonuclar(1, b.proje)
    assert [s["veri"]["rozet"] for s in sonuclar] == ["hesaplandi", "dogrulanmadi", "dogrulanmadi", "dogrulanmadi"]
    assert "3.14159265" in sonuclar[0]["veri"]["kanit"]


async def test_sabitler_ve_birim(ortam):
    b = await ortam.baglam()
    r = await A(fizik, "sabitler").calistir(b, {"ad": "elektron kütlesi"})
    assert "9.1093837" in r.metin and "CODATA" in r.metin
    r = await A(fizik, "sabitler").calistir(b, {"ad": "c"})
    assert "299792458" in r.metin and "tam" in r.metin
    r = await A(fizik, "sabitler").calistir(b, {"ad": "yokböylebirşey"})
    assert r.durum == "hata"
    bi = A(fizik, "birim")
    r = await bi.calistir(b, {"islem": "donustur", "nicelik": "1 eV", "hedef": "J"})
    assert "1.602176634e-19" in r.metin
    r = await bi.calistir(b, {"islem": "karsilastir", "sol": "kg*(m/s)^2", "sag": "J"})
    assert "AYNI" in r.metin
    r = await bi.calistir(b, {"islem": "karsilastir", "sol": "kg*m/s", "sag": "J"})
    assert "FARKLI" in r.metin
    r = await bi.calistir(b, {"islem": "donustur", "nicelik": "3 m", "hedef": "s"})
    assert "Boyut uyuşmazlığı" in r.metin
    r = await bi.calistir(b, {"islem": "boyut", "ifade": "N*m"})
    assert "[length] ** 2" in r.metin and "[mass]" in r.metin


async def test_hakem(kumlu, sahte):
    b = await kumlu.baglam()
    sahte.kural(sistem="Split the given", json={"adimlar": [
        {"no": 1, "ifade": "d/dx sin(x)^2 = 2 sin(x) cos(x)", "tur": "sembolik"},
        {"no": 2, "ifade": "2 sin(x) cos(x) = cos(2x)", "tur": "sembolik"},
        {"no": 3, "ifade": "Bu nedenle fonksiyon artandır", "tur": "mantiksal"}]})
    sahte.kural(sistem="meticulous referee", icerir="Step 1", json={
        "yargi": "dogru", "neden": "zincir kuralı",
        "kod": "import sympy as sp\nx=sp.symbols('x')\nsonuc = sp.simplify(sp.diff(sp.sin(x)**2, x) - 2*sp.sin(x)*sp.cos(x)) == 0"})
    sahte.kural(sistem="meticulous referee", icerir="Step 2", json={
        "yargi": "dogru", "neden": "özdeşlik",
        "kod": "import sympy as sp\nx=sp.symbols('x')\nsonuc = sp.simplify(2*sp.sin(x)*sp.cos(x) - sp.cos(2*x)) == 0"})
    sahte.kural(sistem="meticulous referee", icerir="Step 3", json={"yargi": "supheli", "neden": "gerekçe yok", "kod": ""})
    r = await A(hakem, "hakem").calistir(b, {"turetme": "sin^2 türevi..."})
    assert "1 adım araçla doğru, 1 adım araçla hatalı, 1 şüpheli" in r.metin, r.metin
    assert "1. [DOĞRU (araçla)]" in r.metin and "2. [HATALI (araçla)]" in r.metin and "3. [ŞÜPHELİ" in r.metin
    # Sabit atayan "denetim" kodu reddedilir, doğrulandı sayılmaz
    sahte.sifirla()
    sahte.kural(sistem="meticulous referee", json={"yargi": "dogru", "neden": "", "kod": "sonuc = True"})
    r = await A(hakem, "hakem").calistir(b, {"adimlar": ["1+1=2"]})
    assert "geçersiz" in r.metin and "araçla denetlenmedi" in r.metin
