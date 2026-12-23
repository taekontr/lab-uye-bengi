"""Rol öncelikleri, günlük sayaç ve üye sırası (docs/LABORATUVAR.md > Roller ve sınırlar).

- Günlük sayaç gün sınırı Europe/Istanbul gece yarısı; sayaç SQLite'ta (yeniden başlatmada kaybolmaz).
- uye: aynı anda en çok `es_zamanli` üye yanıtı. `oncelikli` çevrim içiyken (son 3 dk isteği var) üyeler sıraya girer:
  oncelikli'nin çalışan bir yanıtı varsa üye beklemeye alınır, yoksa aynı anda en çok 1 üye çalışır.
- sinirsiz ve yonetici sıraya girmez; öncelik farkı vLLM "priority" ile uygulanır.
"""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Awaitable, Callable, Optional
from zoneinfo import ZoneInfo

from . import gunluk
from .araclar.temel import Kullanici

ISTANBUL = ZoneInfo("Europe/Istanbul")


def gun_anahtari(an: Optional[datetime] = None) -> str:
    return (an or datetime.now(ISTANBUL)).astimezone(ISTANBUL).strftime("%Y-%m-%d")


class SinirHatasi(Exception):
    def __init__(self, durum: int, kod: str, mesaj: str):
        super().__init__(mesaj)
        self.durum = durum
        self.kod = kod
        self.mesaj = mesaj


class _Bekleyen:
    __slots__ = ("kullanici", "konum")

    def __init__(self, k: Kullanici):
        self.kullanici = k
        self.konum = 0


class Sira:
    def __init__(self, ayar: dict, depo):
        self.ayar = ayar
        self.depo = depo
        self.es_zamanli = int((ayar.get("sinirlar") or {}).get("es_zamanli", 2))
        self.cevrimici_sn = float(ayar.get("cevrimici_sn", 180))
        self.bekleme_sn = float(ayar.get("sira_bekleme_sn", 900))
        self._kosul = asyncio.Condition()
        self._bekleyenler: list[_Bekleyen] = []
        self.uye_calisan = 0
        self.oncelikli_calisan = 0
        self.toplam_calisan = 0
        self._son_oncelikli = 0.0
        self._gorulen: dict[int, float] = {}

    # ------------------------------------------------------------------ görünürlük
    def gorundu(self, k: Kullanici) -> None:
        z = time.monotonic()
        self._gorulen[k.id] = z
        if k.rol == "oncelikli":
            self._son_oncelikli = z

    def oncelikli_cevrimici(self) -> bool:
        return self._son_oncelikli > 0 and time.monotonic() - self._son_oncelikli < self.cevrimici_sn

    def cevrimici_sayisi(self) -> int:
        z = time.monotonic()
        return sum(1 for t in self._gorulen.values() if z - t < self.cevrimici_sn)

    def es_zamanli_ayarla(self, n) -> None:
        try:
            n = int(n)
        except Exception:
            return
        if 1 <= n <= 64:
            self.es_zamanli = n

    def oncelik(self, k: Kullanici, gece: bool = False) -> int:
        tablo = self.ayar.get("oncelik") or {}
        o = int(tablo.get(k.rol, 20))
        if gece:
            o += int(tablo.get("gece_ek", 50))
        return o

    @property
    def sira_uzunlugu(self) -> int:
        return len(self._bekleyenler)

    # ------------------------------------------------------------------ günlük sınır
    def _gunluk_sinir(self, k: Kullanici) -> int:
        """0 = sınırsız. Anahtardaki değer esastır (Bengi koyar)."""
        return int(k.gunluk or 0)

    async def kalan(self, k: Kullanici) -> Optional[int]:
        sinir = self._gunluk_sinir(k)
        if sinir <= 0:
            return None
        return max(0, sinir - await self.depo.sayac_oku(k.id, gun_anahtari()))

    async def gunluk_kontrol(self, k: Kullanici) -> None:
        kalan = await self.kalan(k)
        if kalan is not None and kalan <= 0:
            raise SinirHatasi(429, "gunluk_sinir", f"Bugünkü mesaj hakkın doldu ({self._gunluk_sinir(k)}). "
                                                   "İstanbul saatiyle gece yarısı yenilenir.")

    async def gunluk_say(self, k: Kullanici) -> int:
        return await self.depo.sayac_artir(k.id, gun_anahtari())

    async def bugun_toplam(self) -> int:
        s = await self.depo.sayilar(gun_anahtari())
        return int(s.get("bugun_mesaj", 0))

    # ------------------------------------------------------------------ yuva
    def _uye_siniri(self) -> int:
        if self.oncelikli_cevrimici():
            return 0 if self.oncelikli_calisan > 0 else 1
        return self.es_zamanli

    @asynccontextmanager
    async def yuva(self, k: Kullanici, olay: Optional[Callable[[str, dict], Awaitable[None]]] = None,
                   iptal: Optional[asyncio.Event] = None):
        if k.rol != "uye":
            if k.rol == "oncelikli":
                self.oncelikli_calisan += 1
            self.toplam_calisan += 1
            try:
                yield
            finally:
                self.toplam_calisan -= 1
                if k.rol == "oncelikli":
                    self.oncelikli_calisan -= 1
                async with self._kosul:
                    self._kosul.notify_all()
            return
        ben = _Bekleyen(k)
        baslangic = time.monotonic()
        async with self._kosul:
            self._bekleyenler.append(ben)
            try:
                while True:
                    sira_no = self._bekleyenler.index(ben)
                    serbest = self._uye_siniri() - self.uye_calisan
                    if sira_no < serbest:
                        break
                    konum = sira_no + 1
                    if konum != ben.konum and olay is not None:
                        ben.konum = konum
                        neden = ("Öncelikli araştırma oturumu sürüyor" if self.oncelikli_cevrimici()
                                 else "Aynı anda çalışan üye sınırı dolu")
                        await olay("sira", {"konum": konum, "neden": neden})
                    if iptal is not None and iptal.is_set():
                        raise SinirHatasi(409, "durdu", "Sırada beklerken durduruldu.")
                    if time.monotonic() - baslangic > self.bekleme_sn:
                        raise SinirHatasi(429, "sira_zaman_asimi",
                                          "Laboratuvar şu an çok yoğun, sıra ilerlemedi. Biraz sonra tekrar dene.")
                    try:
                        await asyncio.wait_for(self._kosul.wait(), timeout=1 if iptal is not None else 5)
                    except asyncio.TimeoutError:
                        pass
            except BaseException:
                if ben in self._bekleyenler:
                    self._bekleyenler.remove(ben)
                self._kosul.notify_all()
                raise
            self._bekleyenler.remove(ben)
            self.uye_calisan += 1
            self.toplam_calisan += 1
            self._kosul.notify_all()
        if ben.konum:
            gunluk.bilgi("sira_bitti", user_id=k.id, bekleme_sn=round(time.monotonic() - baslangic, 1))
        try:
            yield
        finally:
            self.uye_calisan -= 1
            self.toplam_calisan -= 1
            async with self._kosul:
                self._kosul.notify_all()
