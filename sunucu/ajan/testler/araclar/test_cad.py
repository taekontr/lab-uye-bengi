"""lab_cad (gerçek CadQuery/OCP) ve cad aracı uçtan uca: kod → dosyalar → Tuval JSON."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

from lab.cad import LAB_CAD_DIZINI, cad_json_dogrula
from testler.araclar.conftest import docker_imaj_var, modul_var

cad_yok = not (modul_var("cadquery") and modul_var("build123d"))
pytestmark = pytest.mark.skipif(cad_yok, reason="cadquery/build123d bu ortamda yok")
ORNEK = Path(__file__).resolve().parents[3] / "beceriler" / "makine-tasarimi" / "ornek_disli_kutusu.py"


@pytest.fixture(scope="module")
def lc():
    if str(LAB_CAD_DIZINI) not in sys.path:
        sys.path.insert(0, str(LAB_CAD_DIZINI))
    import lab_cad
    return lab_cad


def test_fem_kiris_formuluyle_tutarli(lc):
    import cadquery as cq
    m = lc.Montaj("k")
    m.parca("k", cq.Workplane("XY").box(100, 10, 10).translate((50, 0, 0)), malzeme="S235")
    fem = m.dayanim("k", yontem="fem", sabit="xmin", yuk={"yuz": "xmax", "kuvvet_N": [0, 0, -100]}, hedef_eleman=2500)
    kiris = m.dayanim("k", yontem="kiris", kesit={"tur": "dikdortgen", "b": 10, "h": 10}, uzunluk=100,
                      mesnet="ankastre", yuk={"F_N": 100})
    analitik = 100 * 100 ** 3 / (3 * 210000 * (10 ** 4 / 12))
    assert abs(kiris["sonuc"]["en_buyuk_sehim_mm"] - analitik) < 1e-9
    assert abs(kiris["sonuc"]["egilme_gerilmesi_MPa"] - 60.0) < 1e-9
    assert abs(fem["sonuc"]["en_buyuk_yer_degistirme_mm"] - analitik) / analitik < 0.06
    assert 50 < fem["sonuc"]["von_mises_yuzde99_MPa"] < 90


def test_sarkac_periyodu(lc):
    import cadquery as cq
    m = lc.Montaj("sarkac")
    m.parca("taban", cq.Workplane("XY").box(20, 20, 20), malzeme="S235")
    m.parca("cubuk", cq.Workplane("XY").box(4, 4, 200).translate((0, 0, -100)), malzeme="AL6061",
            konum=lc.konum(oteleme=(0, 0, -20)))
    m.baglanti("j", "donel", a="taban", b="cubuk", eksen=(1, 0, 0), merkez=(0, 0, -20))
    d = m.dinamik(sure_s=3.0, baslangic={"j": 5.0}, kare_sayisi=300)
    ks = d["sonuc"]["kareler"]
    q = [k["eklemler"]["j"] for k in ks]
    t = [k["t"] for k in ks]
    gecis = [t[i] for i in range(1, len(q)) if q[i - 1] > 0 >= q[i]]
    periyot = (gecis[-1] - gecis[0]) / (len(gecis) - 1)
    # ince çubuk (uç noktadan asılı, 4x4 kesit ihmal): T = 2π sqrt(2L/(3g))
    assert abs(periyot - 2 * math.pi * math.sqrt(2 * 0.2 / (3 * 9.81))) < 0.01


def test_dort_cubuk_serbestlik_ve_cakisma(lc):
    import cadquery as cq
    m = lc.Montaj("dort cubuk")
    kol = lambda L: cq.Workplane("XY").box(L, 6, 4).translate((L / 2, 0, 0))
    m.parca("zemin", kol(100))
    m.parca("krank", kol(30), konum=lc.konum(oteleme=(0, 0, 6)))
    m.parca("biyel", kol(100), konum=lc.konum(oteleme=(30, 0, 12)))
    m.parca("sarkac", kol(60), konum=lc.konum(oteleme=(100, 0, 6)))
    m.baglanti("a", "donel", a="zemin", b="krank", eksen=(0, 0, 1), merkez=(0, 0, 0))
    m.baglanti("b", "donel", a="krank", b="biyel", eksen=(0, 0, 1), merkez=(30, 0, 0))
    m.baglanti("c", "donel", a="zemin", b="sarkac", eksen=(0, 0, 1), merkez=(100, 0, 0))
    m.baglanti("d", "donel", a="sarkac", b="biyel", eksen=(0, 0, 1), merkez=(130, 0, 0))
    s = m.serbestlik()
    assert s["serbestlik"] == 1 and s["duzlemsel"] == 1 and s["uzaysal"] == -2 and s["kapali_zincir"]
    # girişim: iki üst üste kutu
    m2 = lc.Montaj("cakisma")
    m2.parca("a", cq.Workplane("XY").box(10, 10, 10))
    m2.parca("b", cq.Workplane("XY").box(10, 10, 10), konum=lc.konum(oteleme=(5, 0, 0)))
    m2.parca("c", cq.Workplane("XY").box(10, 10, 10), konum=lc.konum(oteleme=(30, 0, 0)))
    c = m2.cakisma()
    assert len(c) == 1 and {c[0]["a"], c[0]["b"]} == {"a", "b"} and abs(c[0]["hacim_mm3"] - 500) < 1e-6


def test_disli_orani_ve_kutle(lc):
    import cadquery as cq
    kod = ORNEK.read_text()
    g = {"P": {}}
    exec(compile(kod, "ornek", "exec"), g)
    m = g["montaj"]
    s = m.serbestlik()
    assert s["serbestlik"] == 1 and s["bagimsiz_eklemler"] == ["j1"]
    K = m.konumlar({"j1": 90.0})
    # çark: -20/40 oranla -45 derece döner; ekseni (a, 0) etrafında
    R = K["disli2"][:3, :3]
    assert abs(math.degrees(math.atan2(R[1, 0], R[0, 0])) + 45.0) < 1e-6
    ko = m.kutle_ozellikleri()
    hacim = sum(p.ozellikler()["hacim_mm3"] for p in m.parcalar.values())
    assert ko["kutle_kg"] > 0 and hacim > 0
    mil = m.parcalar["mil1"].ozellikler()
    assert abs(mil["hacim_mm3"] - math.pi * 6 ** 2 * 60) / mil["hacim_mm3"] < 1e-6
    assert abs(mil["kutle_kg"] - math.pi * 6 ** 2 * 60 * 7850e-9) < 1e-9


async def test_cad_araci_yerel_kum(kumlu):
    from lab.araclar.cad_araci import ARACLAR
    cad = ARACLAR[0]
    b = await kumlu.baglam()
    r = await cad.calistir(b, {"kod": ORNEK.read_text(), "ad": "Dişli kutusu", "parametreler": {"z1": 20, "z2": 40},
                               "kareler": 8})
    assert r.durum == "tamam", r.metin
    assert r.rozet == "hesaplandi" and "SD 1" in r.ozet
    oge = await kumlu.depo.tuval_getir(1, r.tuval)
    assert oge["veri"]["tur"] == "cad" and "montaj = Montaj" in oge["veri"]["meta"]["kod"]
    j = json.loads(oge["veri"]["icerik"])
    assert cad_json_dogrula(j, b.proje_dizini) == []
    assert j["montaj"]["glb"] == f"cad/{r.tuval}/montaj.glb"
    assert {p["kimlik"] for p in j["parcalar"]} == {"govde", "mil1", "mil2", "disli1", "disli2"}
    assert any(x["tur"] == "disli" and x["oran"] == -0.5 for x in j["baglantilar"])
    assert len(j["kinematik"]["kareler"]) == 8 and j["kinematik"]["serbestlik"] == 1
    turler = {a["tur"] for a in j["analiz"]}
    assert {"kutle", "agirlik_merkezi", "eylemsizlik", "cakisma", "serbestlik", "gerilme"} <= turler
    import pygltflib
    g = pygltflib.GLTF2().load(str(b.proje_dizini / j["montaj"]["glb"]))
    assert {n.name for n in g.nodes} >= {"govde", "mil1", "disli2"}
    assert not list((b.proje_dizini / "cad").glob("_gecici_*")), "geçici klasör kalmamalı"
    # Yalnız parametreyle yeniden üretim: z2=60 → oran -1/3, aynı Tuval öğesi, sürüm 2
    r2 = await cad.calistir(b, {"kimlik": r.tuval, "parametreler": {"z1": 20, "z2": 60}, "kareler": 4})
    assert r2.durum == "tamam" and r2.tuval == r.tuval
    oge2 = await kumlu.depo.tuval_getir(1, r.tuval)
    j2 = json.loads(oge2["veri"]["icerik"])
    assert oge2["veri"]["surum"] == oge["veri"]["surum"] + 1 and abs(next(x["oran"] for x in j2["baglantilar"] if x["tur"] == "disli") + 1 / 3) < 1e-12
    # Hatalı kod: nazik hata, geçici klasör temizlenir
    r3 = await cad.calistir(b, {"kod": "montaj = Montaj('x')\nmontaj.parca('a', None)"})
    assert r3.durum == "hata" and "Şekil boş" in r3.metin
    r4 = await cad.calistir(b, {"kod": "x = 1"})
    assert r4.durum == "hata" and "Montaj oluşturmadı" in r4.metin
    assert not list((b.proje_dizini / "cad").glob("_gecici_*"))


@pytest.mark.skipif(not docker_imaj_var("bengi-lab-kum"), reason="bengi-lab-kum imajı yok")
async def test_cad_araci_docker_kum(kumlu):
    from lab.araclar.cad_araci import ARACLAR
    from lab.kum import KumYoneticisi
    k = KumYoneticisi(dict(kumlu.ayar, kum=dict(kumlu.ayar["kum"], arka="docker")))
    await k.baslat()
    try:
        b = await kumlu.baglam(kum=k)
        r = await ARACLAR[0].calistir(b, {"kod": ORNEK.read_text(), "kareler": 4})
        assert r.durum == "tamam", r.metin
        j = json.loads((await kumlu.depo.tuval_getir(1, r.tuval))["veri"]["icerik"])
        assert cad_json_dogrula(j, b.proje_dizini) == []
    finally:
        await k.hepsini_kapat()
