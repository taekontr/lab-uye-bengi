"""Kum yöneticisi: yerel arka uç (her zaman) ve docker arka ucu (imaj varsa)."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from lab.kum import KumYoneticisi
from testler.araclar.conftest import docker_imaj_var, kullanici


async def _bos(m, a):
    return None


def _ayar(tmp_path, arka="yerel", **kw):
    k = {"arka": arka, "imaj": "bengi-lab-kum", "es_zamanli": 2, "cpu": 2, "ram_gb": 2}
    k.update(kw)
    return {"kum": k, "veri": str(tmp_path)}


async def test_yerel_degiskenler_akis_gorsel_hata(tmp_path):
    k = KumYoneticisi(_ayar(tmp_path))
    await k.baslat()
    u = kullanici()
    d = tmp_path / "p"
    parcalar = []

    async def cikti(m, a):
        parcalar.append((a, m))
    try:
        r = await k.calistir(u, "s1", d, "x = 21\nprint('merhaba')\nx * 2", cikti, 60, asyncio.Event())
        assert r["durum"] == "tamam" and r["sonuc"] == "42" and r["stdout"] == "merhaba\n"
        assert ("stdout", "merhaba\n") in parcalar
        r = await k.calistir(u, "s1", d, "x + 1", _bos, 60, asyncio.Event())
        assert r["sonuc"] == "22", "değişkenler sohbet boyunca yaşamalı"
        r = await k.calistir(u, "s1", d, "import matplotlib.pyplot as plt\nplt.plot([1,2,3])\nplt.show()", _bos, 60,
                             asyncio.Event())
        assert r["durum"] == "tamam" and len(r["gorseller"]) == 1
        g = Path(r["gorseller"][0])
        assert g.is_file() and g.read_bytes()[:4] == b"\x89PNG" and d.resolve() in g.parents
        r = await k.calistir(u, "s1", d, "1/0", _bos, 60, asyncio.Event())
        assert r["durum"] == "hata" and "ZeroDivisionError" in r["hata"]
        r = await k.calistir(u, "s2", d, "'x' in dir()", _bos, 60, asyncio.Event())
        assert r["sonuc"] == "False", "başka sohbetin çekirdeği ayrı olmalı"
        assert k.durum()["acik"] == 2
    finally:
        await k.hepsini_kapat()
    assert k.durum()["acik"] == 0


async def test_yerel_zaman_asimi_kesme_ve_iptal(tmp_path):
    k = KumYoneticisi(_ayar(tmp_path))
    await k.baslat()
    u = kullanici()
    d = tmp_path / "p"
    try:
        await k.calistir(u, "s", d, "y = 5", _bos, 30, asyncio.Event())
        t0 = time.monotonic()
        r = await k.calistir(u, "s", d, "import time\nwhile True: time.sleep(0.05)", _bos, 2, asyncio.Event())
        assert r["durum"] == "zaman_asimi" and "zaman aşımı" in r["hata"]
        assert time.monotonic() - t0 < 10
        r = await k.calistir(u, "s", d, "y", _bos, 30, asyncio.Event())
        assert r["sonuc"] == "5", "kesme sonrası çekirdek ve değişkenler yaşamalı"
        iptal = asyncio.Event()

        async def bas():
            await asyncio.sleep(1.0)
            iptal.set()
        asyncio.create_task(bas())
        r = await k.calistir(u, "s", d, "import time\nfor i in range(1000): time.sleep(0.05)", _bos, 60, iptal)
        assert r["durum"] == "iptal"
        # SIGINT'e cevap vermeyen kod: kap öldürülür, sonra yeniden açılır
        r = await k.calistir(u, "s", d, "import signal\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\n"
                                        "import time\nwhile True: time.sleep(0.05)", _bos, 2, asyncio.Event())
        assert r["durum"] == "zaman_asimi" and "sıfırlandı" in r["hata"]
        r = await k.calistir(u, "s", d, "'y' in dir()", _bos, 60, asyncio.Event())
        assert r["durum"] == "tamam" and r["sonuc"] == "False"
    finally:
        await k.hepsini_kapat()


async def test_yer_siniri_ve_oncelikli_ayrili_yer(tmp_path):
    k = KumYoneticisi(_ayar(tmp_path, es_zamanli=1, yer_bekle_sn=3))
    await k.baslat()
    uye1, uye2, burak = kullanici(2, "uye"), kullanici(3, "uye"), kullanici(1, "oncelikli")
    try:
        uzun = asyncio.create_task(k.calistir(uye1, "a", tmp_path / "a", "import time; time.sleep(10); 1", _bos, 30,
                                              asyncio.Event()))
        await asyncio.sleep(1.5)
        # Genel yer dolu ve meşgul: öncelikli kişi ayrılı yeri hemen kullanır
        t0 = time.monotonic()
        r = await k.calistir(burak, "b", tmp_path / "b", "2", _bos, 30, asyncio.Event())
        assert r["durum"] == "tamam" and time.monotonic() - t0 < 15
        assert k.durum()["acik"] == 2 and k.durum()["sinir"] == 2
        # Üye için yer yok (genel meşgul, ayrılı yer onun değil): bekler, süre dolunca nazik hata
        r = await k.calistir(uye2, "c", tmp_path / "c", "3", _bos, 30, asyncio.Event())
        assert r["durum"] == "hata" and "dolu" in r["hata"]
        assert (await uzun)["durum"] == "tamam"
        # Genel yer artık boşta: üye, boştaki kabı kapatıp yerine geçer
        r = await k.calistir(uye2, "c", tmp_path / "c", "4", _bos, 30, asyncio.Event())
        assert r["durum"] == "tamam" and r["sonuc"] == "4"
    finally:
        await k.hepsini_kapat()


async def test_bostaki_kap_kapanir(tmp_path):
    k = KumYoneticisi(_ayar(tmp_path, bos_kapat_sn=1))
    await k.baslat()
    try:
        await k.calistir(kullanici(), "s", tmp_path / "p", "1", _bos, 30, asyncio.Event())
        assert k.durum()["acik"] == 1
        kap = next(iter(k.kaplar.values()))
        kap.son_kullanim -= 100
        # temizlik döngüsü 30 sn'de bir döner; aynı mantığı doğrudan çağır
        for x in list(k.kaplar.values()):
            if time.monotonic() - x.son_kullanim > k.bos_kapat_sn:
                await k._kap_kapat(x)
        assert k.durum()["acik"] == 0
    finally:
        await k.hepsini_kapat()


docker_yok = not docker_imaj_var("bengi-lab-kum")


@pytest.mark.skipif(docker_yok, reason="bengi-lab-kum imajı yok")
async def test_docker_agsiz_ve_kilitli(tmp_path):
    k = KumYoneticisi(_ayar(tmp_path, arka="docker"))
    await k.baslat()
    u = kullanici()
    d = tmp_path / "kisi1"
    baska = tmp_path / "kisi2"
    baska.mkdir()
    (baska / "gizli.txt").write_text("gizli")
    try:
        r = await k.calistir(u, "s", d, "import os\nos.getcwd()", _bos, 120, asyncio.Event())
        assert r["durum"] == "tamam" and "/calisma" in r["sonuc"]
        r = await k.calistir(u, "s", d, "import socket\ntry:\n    socket.create_connection(('1.1.1.1', 80), timeout=3)"
                                        "\n    print('AG VAR')\nexcept OSError as e:\n    print('AG YOK')", _bos, 60,
                             asyncio.Event())
        assert "AG YOK" in r["stdout"]
        r = await k.calistir(u, "s", d, f"import os\nos.path.exists({str(baska / 'gizli.txt')!r})", _bos, 60,
                             asyncio.Event())
        assert r["sonuc"] == "False"
        r = await k.calistir(u, "s", d, "open('/calisma/yazdim.txt','w').write('ok')\nprint(open('/calisma/yazdim.txt').read())",
                             _bos, 60, asyncio.Event())
        assert r["durum"] == "tamam" and (d / "yazdim.txt").read_text() == "ok"
        r = await k.calistir(u, "s", d, "import matplotlib.pyplot as plt\nplt.plot([1,2])\nplt.show()", _bos, 120,
                             asyncio.Event())
        assert r["durum"] == "tamam" and r["gorseller"] and Path(r["gorseller"][0]).is_file()
        r = await k.calistir(u, "s", d, "import time\nwhile True: time.sleep(0.1)", _bos, 3, asyncio.Event())
        assert r["durum"] == "zaman_asimi"
    finally:
        await k.hepsini_kapat()
