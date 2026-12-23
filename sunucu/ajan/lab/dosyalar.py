"""Dosya kuyruğu: yüklenen ve Bengi'den inen dosyaları dosya hattına (lab.dosya_hatti) sırayla verir.

Yeniden başlatmada `bekliyor` ya da `isleniyor` kalan dosyalar kuyruğa geri girer; hiçbir dosya kaybolmaz.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
from pathlib import Path
from typing import Optional

from . import gunluk


def guvenli_ad(ad: str) -> str:
    ad = Path(str(ad or "dosya")).name
    ad = re.sub(r"[^\w.\- ]+", "_", ad, flags=re.UNICODE).strip(" ._") or "dosya"
    return ad[:150]


def sha256_dosya(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


class DosyaKuyrugu:
    def __init__(self, ayar: dict, depo, model, ek: dict, proje_dizini):
        self.ayar = ayar
        self.depo = depo
        self.model = model
        self.ek = ek
        self.proje_dizini = proje_dizini      # (user_id, proje) -> Path
        self._kuyruk: asyncio.Queue = asyncio.Queue()
        self._bekleyen: set[tuple[int, str]] = set()
        self._isciler: list[asyncio.Task] = []
        self.isleniyor = 0

    @property
    def dizin(self):
        return self.ek.get("dizin")

    def baslat(self, isci: int = 2) -> None:
        for _ in range(isci):
            self._isciler.append(asyncio.create_task(self._isci()))

    async def durdur(self) -> None:
        for t in self._isciler:
            t.cancel()
        for t in self._isciler:
            try:
                await t
            except BaseException:
                pass
        self._isciler.clear()

    async def yarim_kalanlari_al(self) -> int:
        n = 0
        for d in await self.depo.islenecek_dosyalar():
            await self.ekle(d["user_id"], d["kimlik"])
            n += 1
        return n

    async def ekle(self, user_id: int, kimlik: str) -> None:
        a = (int(user_id), kimlik)
        if a in self._bekleyen:
            return
        self._bekleyen.add(a)
        await self._kuyruk.put(a)

    def kuyruk_uzunlugu(self) -> int:
        return self._kuyruk.qsize()

    async def _isci(self) -> None:
        while True:
            uid, kimlik = await self._kuyruk.get()
            try:
                self.isleniyor += 1
                await self.isle(uid, kimlik)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                gunluk.hata("dosya_isleme_hata", user_id=uid, hata=gunluk.hata_turu(e))
                try:
                    await self.depo.dosya_guncelle(uid, kimlik, {"durum": "hata", "hata": "Dosya işlenirken hata oldu."})
                except Exception:
                    pass
            finally:
                self.isleniyor -= 1
                self._bekleyen.discard((uid, kimlik))
                self._kuyruk.task_done()

    async def isle(self, user_id: int, kimlik: str) -> Optional[dict]:
        d = await self.depo.dosya_getir(user_id, kimlik)
        if not d:
            return None
        v = d["veri"]
        dizin = self.dizin
        if dizin is None:
            # Dosya hattı yüklenemedi: dosya bekliyor kalır, servis yeniden başlayınca işlenir.
            return d
        proje = d["ust"]
        yol = self.proje_dizini(user_id, proje) / v.get("yol", "")
        if not v.get("yol") or not yol.is_file():
            return await self.depo.dosya_guncelle(user_id, kimlik, {"durum": "hata", "hata": "Dosyanın kendisi bulunamadı."})
        await self.depo.dosya_guncelle(user_id, kimlik, {"durum": "isleniyor", "hata": None})

        async def ilerleme(metin: str) -> None:
            try:
                await self.depo.dosya_guncelle(user_id, kimlik, {"ilerleme": str(metin)[:200]})
            except Exception:
                pass

        try:
            sonuc = await dizin.isle(user_id, proje, kimlik, yol, v.get("ad") or yol.name, self.model, ilerleme)
        except Exception as e:
            gunluk.hata("dosya_hatti_hata", user_id=user_id, hata=gunluk.hata_turu(e))
            return await self.depo.dosya_guncelle(user_id, kimlik, {"durum": "hata",
                                                                     "hata": f"Dosya işlenemedi ({type(e).__name__})."})
        alanlar = {k: sonuc.get(k) for k in ("durum", "kart", "sayfa_sayisi", "hata", "tur") if k in (sonuc or {})}
        alanlar.setdefault("durum", "hazir")
        alanlar["ilerleme"] = None
        gunluk.bilgi("dosya_islendi", user_id=user_id, durum=alanlar.get("durum"))
        return await self.depo.dosya_guncelle(user_id, kimlik, alanlar)
