"""Araç testlerinin ortak düzeneği: gerçek depo + yerel kum + sahte model ile Baglam."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import pytest_asyncio

from lab.araclar.temel import Baglam, Kullanici

YARDIMCI = Path(__file__).resolve().parent


def modul_var(ad: str) -> bool:
    return importlib.util.find_spec(ad) is not None


def docker_imaj_var(imaj: str) -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "image", "inspect", imaj], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except Exception:
        return False


def kullanici(uid: int = 1, rol: str = "oncelikli") -> Kullanici:
    return Kullanici(id=uid, kullanici_adi=f"k{uid}", ad=f"Kişi {uid}", rol=rol, koruma=False, gunluk=0, gece=True,
                     exp=0)


class Ortam:
    def __init__(self, ayar, depo, model, kum=None, lean=None, dizin=None):
        self.ayar = ayar
        self.depo = depo
        self.model = model
        self.ek = {}
        if kum is not None:
            self.ek["kum"] = kum
        if lean is not None:
            self.ek["lean"] = lean
        if dizin is not None:
            self.ek["dizin"] = dizin
        self.olaylar: list[tuple[str, dict]] = []
        self.sohbetler: dict[int, str] = {}

    async def olay(self, ad, veri):
        self.olaylar.append((ad, veri))

    async def baglam(self, uid: int = 1, rol: str = "oncelikli", proje: bool = True, **ek) -> Baglam:
        k = kullanici(uid, rol)
        pid = None
        if proje:
            p = await self.depo.proje_olustur(uid, "Deneme projesi")
            pid = p["kimlik"]
        s = await self.depo.sohbet_olustur(uid, pid, "Sohbet")
        d = Path(self.ayar["veri"]) / "kullanicilar" / str(uid) / (pid or "genel")
        d.mkdir(parents=True, exist_ok=True)
        e = dict(self.ek)
        e.update(ek)
        return Baglam(kullanici=k, proje=pid, sohbet=s["kimlik"], proje_dizini=d, depo=self.depo, model=self.model,
                      ayar=self.ayar, olay=self.olay, iptal=asyncio.Event(), arac_id="a1", ek=e)


@pytest_asyncio.fixture
async def ortam(lab_ayar, tmp_path):
    from lab.depo import Depo
    from lab.model import ModelIstemcisi
    lab_ayar["kum"] = dict(lab_ayar["kum"], arka="yerel", es_zamanli=3)
    depo = Depo(Path(lab_ayar["veri"]))
    model = ModelIstemcisi(lab_ayar)
    o = Ortam(lab_ayar, depo, model)
    yield o
    k = o.ek.get("kum")
    if k is not None:
        await k.hepsini_kapat()
    await model.kapat()
    depo.kapat()


@pytest_asyncio.fixture
async def kumlu(ortam):
    from lab.kum import KumYoneticisi
    k = KumYoneticisi(ortam.ayar)
    await k.baslat()
    ortam.ek["kum"] = k
    return ortam
