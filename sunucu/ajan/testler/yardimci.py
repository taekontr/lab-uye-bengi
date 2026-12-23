"""Çekirdek testleri için ortak yardımcılar: sahte araçlar, sahte dosya hattı, sahte kum, SSE ayrıştırma, anahtar."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Optional

from lab.anahtar import olustur
from lab.araclar.ajan_araclari import ARACLAR as AJAN_ARACLARI
from lab.araclar.temel import Arac, AracSonucu, Baglam

SIR = "a" * 64
BENGI = "https://bengi.test"


def anahtar(uid: int = 1, rol: str = "oncelikli", koruma: bool = False, gunluk: int = 0, gece: bool = True,
            exp: Optional[int] = None, sir: str = SIR) -> str:
    return olustur({"u": uid, "k": f"k{uid}", "ad": f"Kişi {uid}", "rol": rol, "koruma": koruma, "gunluk": gunluk,
                    "gece": gece, "exp": exp or int(time.time()) + 3600, "n": "x"}, sir)


def basliklar(**kw) -> dict:
    return {"Authorization": f"Bearer {anahtar(**kw)}"}


def sse_coz(metin: str) -> list[tuple[str, dict]]:
    olaylar = []
    for blok in metin.split("\n\n"):
        ad, veri = None, None
        for satir in blok.splitlines():
            if satir.startswith("event: "):
                ad = satir[7:]
            elif satir.startswith("data: "):
                veri = json.loads(satir[6:])
        if ad:
            olaylar.append((ad, veri))
    return olaylar


async def _topla(b: Baglam, g: dict) -> AracSonucu:
    await b.cikti(f"{g.get('a')} + {g.get('b')}\n")
    return AracSonucu(metin=str(float(g["a"]) + float(g["b"])), ozet="Toplandı", rozet="hesaplandi")


async def _patla(b: Baglam, g: dict) -> AracSonucu:
    raise RuntimeError("kasıtlı patlama")


async def _yavas(b: Baglam, g: dict) -> AracSonucu:
    for _ in range(100):
        if b.iptal.is_set():
            return AracSonucu(metin="iptal", durum="hata")
        await asyncio.sleep(0.05)
    return AracSonucu(metin="bitti")


async def _uzun(b: Baglam, g: dict) -> AracSonucu:
    return AracSonucu(metin="B" * 10000 + "ORTA" + "S" * 20000, ozet="Uzun çıktı")


async def _tuval_yap(b: Baglam, g: dict) -> AracSonucu:
    oge = await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "grafik", "Deneme", json.dumps({"data": [], "layout": {}}))
    return AracSonucu(metin="tuval hazır", ozet="Grafik", tuval=oge["kimlik"],
                      kaynaklar=[{"dosya": "d1", "ad": "makale.pdf", "sayfa": 3, "denklem": None, "metin": "E=mc^2", "puan": 1.0}])


async def _sonuc_yaz(b: Baglam, g: dict) -> AracSonucu:
    await b.depo.sonuc_ekle(b.kullanici.id, b.proje, b.sohbet, None, g.get("baslik", "S"), g.get("ifade", "x=1"),
                            "hesaplandi", "test")
    return AracSonucu(metin="yazıldı", ozet="Sonuç eklendi")


def sahte_araclar() -> dict:
    d = {a.ad: a for a in AJAN_ARACLARI}
    for ad, fn in (("topla", _topla), ("patla", _patla), ("yavas", _yavas), ("uzun", _uzun), ("tuval_yap", _tuval_yap),
                   ("sonuc_ekle", _sonuc_yaz)):
        d[ad] = Arac(ad=ad, baslik=f"{ad} çalışıyor", aciklama=f"Test aracı {ad}",
                     sema={"properties": {"a": {"type": "number"}, "b": {"type": "number"}}}, calistir=fn,
                     canli_sure_sn=30, gece_sure_sn=30)
    return d


class SahteDizin:
    """lab.dosya_hatti.DosyaHatti'nın sahtesi."""

    def __init__(self):
        self.islenen: list[str] = []
        self.kartlar: dict[str, str] = {}

    async def isle(self, kullanici_id, proje, kimlik, asil_yol: Path, ad, model, ilerleme):
        await ilerleme("metne çevriliyor")
        metin = asil_yol.read_text(errors="replace")
        self.islenen.append(kimlik)
        self.kartlar[kimlik] = f"KART: {ad}: {metin[:40]}"
        return {"durum": "hazir", "kart": self.kartlar[kimlik], "sayfa_sayisi": 1, "hata": None}

    async def arxiv_getir(self, kimlik, hedef_dizin: Path):
        hedef_dizin.mkdir(parents=True, exist_ok=True)
        p = hedef_dizin / f"{kimlik.replace('/', '_')}.tex"
        p.write_text("\\section{Giriş} arxiv içeriği")
        return p, f"arXiv {kimlik}"

    async def ara(self, kullanici_id, proje, soru, k=8):
        return [{"dosya": d, "ad": "makale", "sayfa": 1, "denklem": None, "metin": "parça", "puan": 1.0}
                for d in list(self.kartlar)[:k]]

    async def kart(self, kullanici_id, kimlik):
        return self.kartlar.get(kimlik)

    async def bolum(self, *a):
        return None

    async def oku(self, *a):
        return None

    async def denklem_bul(self, *a, **k):
        return []

    async def sil(self, kullanici_id, kimlik):
        self.kartlar.pop(kimlik, None)


class SahteKum:
    def __init__(self):
        self.cagrilar: list[tuple[str, str]] = []
        self.kapatilan: list[str] = []

    async def calistir(self, kullanici, sohbet, proje_dizini, kod, cikti, sure_sn, iptal):
        self.cagrilar.append((sohbet, kod))
        await cikti("merhaba\n", "stdout")
        return {"durum": "tamam", "stdout": "merhaba\n", "stderr": "", "gorseller": [], "sonuc": "42", "hata": None,
                "sure_ms": 5}

    async def kapat(self, sohbet):
        self.kapatilan.append(sohbet)

    async def hepsini_kapat(self):
        pass

    def durum(self):
        return {"acik": len(set(s for s, _ in self.cagrilar)), "sinir": 2}
