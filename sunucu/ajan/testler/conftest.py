"""Çekirdek testlerinin ortak düzeneği."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from testler.sahte_model import SahteModel  # noqa: E402
from testler.yardimci import BENGI, SIR, SahteDizin, SahteKum, sahte_araclar  # noqa: E402


@pytest.fixture(scope="session")
def sahte_sunucu():
    s = SahteModel()
    s.baslat()
    yield s
    s.durdur()


@pytest.fixture
def sahte(sahte_sunucu):
    sahte_sunucu.sifirla()
    yield sahte_sunucu
    sahte_sunucu.sifirla()


@pytest.fixture
def lab_ayar(tmp_path, sahte):
    from lab.ayar import yukle
    return yukle(tmp_path / "yok.json", ek={
        "bengi": {"kok": BENGI, "sir": SIR},
        "veri": str(tmp_path / "veri"),
        "modeller": {"ana": {"url": sahte.url, "ad": "lab-ana"}, "koruma": {"url": sahte.url, "ad": "lab-koruma"},
                     "ispat": {"url": ""}, "ocr": {"url": ""}, "gomme": {"url": ""}},
        "esitleme": {"acik": False},
        "beceri_dizini": str(tmp_path / "beceriler"),
        "vendor_dizini": str(tmp_path / "vendor"),
        "model_yeniden_bekleme": [0.01, 0.01, 0.01],
        "gece": {"canli_bekle_sn": 1, "paralel": 1},
        "dogrulama": {"acik": False},
    })


def lab_olustur(ayar, **kw):
    from lab.ana import uygulama_olustur
    kw.setdefault("ek_override", {"kum": SahteKum(), "lean": None, "dizin": SahteDizin()})
    kw.setdefault("araclar_override", sahte_araclar())
    return uygulama_olustur(ayar, **kw)


class Istemci:
    def __init__(self, app, client):
        self.app = app
        self.c = client

    @property
    def lab(self):
        return self.app.state.lab


@pytest_asyncio.fixture
async def istemci_kur():
    """Fabrika: await istemci_kur(ayar, **kw) → Istemci. Test bitince lifespan kapanır."""
    yigin = []

    async def kur(ayar, **kw):
        app = lab_olustur(ayar, **kw)
        omur = app.router.lifespan_context(app)
        await omur.__aenter__()
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gpu.test", timeout=60)
        yigin.append((omur, client))
        return Istemci(app, client)

    yield kur
    for omur, client in reversed(yigin):
        await client.aclose()
        await omur.__aexit__(None, None, None)


@pytest_asyncio.fixture
async def istemci(istemci_kur, lab_ayar):
    return await istemci_kur(lab_ayar)
