"""LeanIstemcisi (sahte REPL ile) ve lean / ispat araçları."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from lab.lean import LeanHatasi, LeanIstemcisi, bildirilen_adlar, kodu_hazirla

REPL = [sys.executable, str(Path(__file__).with_name("sahte_repl.py"))]


def istemci(**kw):
    l = {"arka": "yerel", "komut": REPL, "acilis_sn": 20}
    l.update(kw)
    return LeanIstemcisi({"lean": l})


def test_yok_ve_hazirlik():
    with pytest.raises(LeanHatasi):
        LeanIstemcisi({"lean": {"arka": "yok"}})
    kod, h = kodu_hazirla("import Mathlib\nimport Mathlib.Tactic\n\ntheorem a : 1 = 1 := rfl")
    assert h == [] and kod.split("\n")[3] == "theorem a : 1 = 1 := rfl" and kod.split("\n")[0] == ""
    _, h = kodu_hazirla("import Kotu.Paket\ntheorem a : True := trivial")
    assert h and "Kotu.Paket" in h[0]
    assert bildirilen_adlar("theorem foo (x : ℕ) : x = x := rfl\nlemma bar.baz : True := trivial") == ["foo", "bar.baz"]


async def test_kontrol_durumlari():
    l = istemci()
    try:
        assert not l.hazir()
        s = await l.kontrol("import Mathlib\ntheorem iyi : 1 + 1 = 2 := by norm_num", 20)
        assert s["tamam"] and not s["sorry"] and s["aksiyomlar"] == {"iyi": ["propext"]}
        assert l.hazir()
        s = await l.kontrol("theorem t : 1 + 1 = 2 := by\n  sorry", 20)
        assert not s["tamam"] and s["sorry"] and s["hedefler"] == ["⊢ 1 + 1 = 2"]
        s = await l.kontrol("theorem t (x : ℕ) : x + 0 = x := by\n  HATA", 20)
        assert not s["tamam"] and "satır 2:2" in s["hatalar"][0] and "x + 0 = x" in s["hedefler"][0]
        s = await l.kontrol("theorem kotu : True := by native_decide", 20)
        assert not s["tamam"] and "Lean.ofReduceBool" in s["hatalar"][-1]
        s = await l.kontrol("import Baska\ntheorem t : True := trivial", 20)
        assert not s["tamam"] and "Baska" in s["hatalar"][0]
    finally:
        await l.kapat()


async def test_zaman_asimi_ve_yeniden_acilis():
    l = istemci()
    try:
        s = await l.kontrol("theorem t : True := by BEKLE", 2)
        assert not s["tamam"] and s.get("zaman_asimi")
        assert not l.hazir()
        s = await l.kontrol("theorem iyi : True := trivial", 20)
        assert s["tamam"], "zaman aşımından sonra süreç yeniden açılmalı"
        s = await l.kontrol("theorem t : True := by CIK", 20)
        assert not s["tamam"] and s.get("altyapi_hatasi")
        s = await l.kontrol("theorem iyi : True := trivial", 20)
        assert s["tamam"]
    finally:
        await l.kapat()


async def test_lean_ve_ispat_araclari(ortam, sahte):
    from lab.araclar.lean_araclari import ARACLAR
    araclar = {a.ad: a for a in ARACLAR}
    l = istemci()
    ortam.ek["lean"] = l
    try:
        b = await ortam.baglam()
        r = await araclar["lean"].calistir(b, {"kod": "theorem t : 1 + 1 = 2 := by\n  sorry", "kaydet": True, "ad": "t"})
        assert r.rozet == "kismi" and "KISMİ" in r.metin and r.tuval
        oge = await ortam.depo.tuval_getir(1, r.tuval)
        assert oge["veri"]["tur"] == "ispat" and oge["veri"]["meta"]["durum"] == "kismi"
        # ispat: plan → ilk kod hatalı → düzeltilmiş kod
        sahte.kural(sistem="informal proof plan", metin="1. İndüksiyon. 2. simp.")
        sahte.kural(sistem="expert in Lean 4", son="did not fully compile",
                    metin="```lean\nimport Mathlib\ntheorem toplam (n : ℕ) : n + 0 = n := by\n  simp\n```")
        sahte.kural(sistem="expert in Lean 4",
                    metin="```lean\nimport Mathlib\ntheorem toplam (n : ℕ) : n + 0 = n := by\n  HATA\n```")
        r = await araclar["ispat"].calistir(b, {"iddia": "Her doğal sayı n için n + 0 = n",
                                               "lean_ifade": "theorem toplam (n : ℕ) : n + 0 = n := by"})
        assert r.rozet == "ispatlandi" and "İSPAT TAMAM" in r.metin and "deneme 1: 1 hata" in r.metin, r.metin
        oge = await ortam.depo.tuval_getir(1, r.tuval)
        assert oge["veri"]["meta"]["durum"] == "tam" and "simp" in oge["veri"]["icerik"]
        # İfadeyi değiştiren ispat kabul edilmez
        sahte.sifirla()
        sahte.kural(sistem="informal proof plan", metin="plan")
        sahte.kural(sistem="expert in Lean 4",
                    metin="```lean\ntheorem toplam (n : ℕ) (h : n = 0) : n + 0 = n := by simp\n```")
        r = await araclar["ispat"].calistir(b, {"iddia": "n + 0 = n", "en_cok_duzeltme": 1,
                                               "lean_ifade": "theorem toplam (n : ℕ) : n + 0 = n := by"})
        assert r.rozet is None and "BAŞARISIZ" in r.metin and "değiştirmiş" in r.metin
    finally:
        await l.kapat()
