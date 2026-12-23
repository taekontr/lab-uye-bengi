"""Bengi köprüsü (docs/LABORATUVAR.md > Köprü).

- Açılışta geri_yukle: sunucu yeniden kurulsa da geçmiş Bengi'den geri gelir.
- 15 dakikada bir ve kapanışta değişenleri esitle (4 MB sınırının altında parçalar).
- Her dakika nabız (kişisel içerik yok); cevaptaki komutları uygular.
- 2 dakikada bir kaynak=bengi değişiklikleri çeker (GPU kapalıyken yedek modelle yazılmış mesajlar).
- bekleyen_dosyalar: indir, işle, dosya_alindi bildir.
Bengi'ye ulaşılamazsa değişiklikler veritabanında eşitlenmemiş olarak kalır; hiçbir veri kaybolmaz.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import time
from pathlib import Path
from typing import Awaitable, Callable, Optional

import httpx

from . import gunluk
from .anahtar import indir_imzasi, kopru_imzasi
from .dosyalar import guvenli_ad, sha256_dosya

ESIK_BAYT = 4 * 1024 * 1024


class KopruHatasi(Exception):
    pass


class Kopru:
    def __init__(self, ayar: dict, transport: Optional[httpx.AsyncBaseTransport] = None):
        b = ayar.get("bengi") or {}
        self.kok = str(b.get("kok") or "").rstrip("/")
        self.sir = str(b.get("sir") or "")
        self.url = self.kok + "/laboratuvar/kopru.php"
        zaman = float((ayar.get("esitleme") or {}).get("zaman_asimi_sn", 60))
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(zaman, connect=10), transport=transport,
                                       headers={"User-Agent": "bengi-lab-ajan"})
        self.son_basari: Optional[float] = None
        self.son_hata: Optional[str] = None

    def ayarli(self) -> bool:
        return bool(self.kok and self.sir)

    async def kapat(self) -> None:
        await self._http.aclose()

    async def gonder(self, eylem: str, govde: Optional[dict] = None) -> dict:
        if not self.ayarli():
            raise KopruHatasi("köprü ayarlı değil")
        veri = json.dumps({"eylem": eylem, **(govde or {})}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(veri) > ESIK_BAYT:
            raise KopruHatasi("gövde 4 MB sınırını aşıyor")
        zaman = str(int(time.time()))
        try:
            r = await self._http.post(self.url, content=veri, headers={
                "Content-Type": "application/json", "X-Lab-Zaman": zaman, "X-Lab-Imza": kopru_imzasi(self.sir, zaman, veri)})
        except httpx.HTTPError as e:
            self.son_hata = type(e).__name__
            raise KopruHatasi(f"bağlantı: {type(e).__name__}")
        if r.status_code != 200:
            self.son_hata = f"http {r.status_code}"
            raise KopruHatasi(f"http {r.status_code}")
        try:
            j = r.json()
        except Exception:
            self.son_hata = "json"
            raise KopruHatasi("cevap JSON değil")
        if not isinstance(j, dict) or not j.get("ok"):
            self.son_hata = str((j or {}).get("hata") if isinstance(j, dict) else "ok yok")[:80]
            raise KopruHatasi(f"ok=false: {self.son_hata}")
        self.son_basari = time.time()
        self.son_hata = None
        return j

    async def dosya_indir(self, dosya_id, hedef: Path, sha256: Optional[str] = None) -> int:
        zaman = str(int(time.time()))
        params = {"eylem": "dosya_indir", "id": str(dosya_id), "zaman": zaman, "imza": indir_imzasi(self.sir, zaman, dosya_id)}
        hedef.parent.mkdir(parents=True, exist_ok=True)
        gecici = hedef.with_name(hedef.name + ".indiriliyor")
        boyut = 0
        try:
            async with self._http.stream("GET", self.url, params=params, timeout=httpx.Timeout(600, connect=10)) as r:
                if r.status_code != 200:
                    raise KopruHatasi(f"indirme http {r.status_code}")
                with open(gecici, "wb") as f:
                    async for parca in r.aiter_bytes(1 << 20):
                        boyut += len(parca)
                        if boyut > 2 * 1024 ** 3:
                            raise KopruHatasi("dosya çok büyük")
                        f.write(parca)
        except httpx.HTTPError as e:
            gecici.unlink(missing_ok=True)
            raise KopruHatasi(f"indirme: {type(e).__name__}")
        except Exception:
            gecici.unlink(missing_ok=True)
            raise
        if sha256 and sha256_dosya(gecici) != sha256.lower():
            gecici.unlink(missing_ok=True)
            raise KopruHatasi("sha256 tutmuyor")
        os.replace(gecici, hedef)
        return boyut


def kucult(kayit: dict, sinir: int) -> dict:
    """Tek başına sınırı aşan kaydı küçültür: önce eski Tuval sürümleri, sonra uzun alanlar kırpılır."""
    k = copy.deepcopy(kayit)

    def boyut() -> int:
        return len(json.dumps(k, ensure_ascii=False).encode("utf-8"))

    v = k.get("veri") or {}
    while boyut() > sinir and isinstance(v.get("surumler"), list) and len(v["surumler"]) > 1:
        v["surumler"] = v["surumler"][1:]
    if boyut() > sinir and isinstance(v.get("surumler"), list):
        v["surumler"] = []
    for alan in ("dusunce", "icerik", "govde", "metin", "kart"):
        if boyut() <= sinir:
            break
        if isinstance(v.get(alan), str) and len(v[alan]) > 1000:
            fazla = boyut() - sinir + 1000
            yeni = max(0, len(v[alan]) - fazla)
            v[alan] = v[alan][:yeni] + "\n…[eşitleme için kırpıldı]"
            v["esitleme_kirpildi"] = True
    if boyut() > sinir and isinstance(v.get("araclar"), list):
        for a in v["araclar"]:
            a["cikti_kisa"] = (a.get("cikti_kisa") or "")[:200]
            a["girdi"] = {"kirpildi": True}
    return k


class Esitleyici:
    def __init__(self, ayar: dict, depo, kopru: Kopru, *, durum_fn: Callable[[], Awaitable[dict]],
                 komut_fn: Callable[[str], Awaitable[None]], dosya_kuyrugu=None, proje_dizini=None, ek: Optional[dict] = None,
                 ayar_fn: Optional[Callable[[dict], None]] = None):
        self.ayar = ayar
        self.e = ayar.get("esitleme") or {}
        self.depo = depo
        self.kopru = kopru
        self.durum_fn = durum_fn
        self.komut_fn = komut_fn
        self.dosya_kuyrugu = dosya_kuyrugu
        self.proje_dizini = proje_dizini
        self.ek = ek if ek is not None else {}
        self.ayar_fn = ayar_fn
        self._kilit = asyncio.Lock()
        self._gorevler: list[asyncio.Task] = []
        self._simdi_esitle = asyncio.Event()
        self.son_esitleme: Optional[float] = None
        self.son_nabiz: Optional[float] = None
        self.geri_yuklendi = False
        self.parca_bayt = int(self.e.get("parca_bayt", 3_800_000))

    # ------------------------------------------------------------------ eylemler
    async def geri_yukle(self, kaynak: str = "hepsi") -> int:
        anahtar = "imlec_hepsi" if kaynak == "hepsi" else "imlec_bengi"
        imlec = await self.depo.meta_oku(anahtar, "") or ""
        toplam = 0
        for _ in range(100000):
            j = await self.kopru.gonder("geri_yukle", {"imlec": imlec, "kaynak": kaynak, "sinir": 500})
            kayitlar = j.get("kayitlar") or []
            if kayitlar:
                toplam += await self.depo.disaridan_yaz(kayitlar)
            yeni = str(j.get("imlec") or imlec)
            if yeni != imlec:
                imlec = yeni
                await self.depo.meta_yaz(anahtar, imlec)
            if j.get("bitti", True) or not kayitlar:
                break
        if kaynak == "hepsi":
            # Tam geri yüklemeden sonra bengi imleci de en az buraya gelmiş sayılır.
            if not await self.depo.meta_oku("imlec_bengi"):
                await self.depo.meta_yaz("imlec_bengi", imlec)
        if toplam:
            gunluk.bilgi("geri_yuklendi", adet=toplam, kod=kaynak)
        return toplam

    async def esitle(self, son: bool = False) -> int:
        async with self._kilit:
            toplam = 0
            while True:
                degisen = await self.depo.degisenler(500)
                if not degisen:
                    break
                parca: list[tuple[dict, int]] = []
                atla: list[tuple[str, int]] = []
                parca_boyut = 2
                islenen = 0
                for kayit, degisim in degisen:
                    b = len(json.dumps(kayit, ensure_ascii=False).encode("utf-8"))
                    if b > self.parca_bayt - 1024:
                        kayit = kucult(kayit, self.parca_bayt - 4096)
                        b = len(json.dumps(kayit, ensure_ascii=False).encode("utf-8"))
                        if b > self.parca_bayt - 1024:
                            gunluk.hata("esitleme_kayit_cok_buyuk", boyut=b)
                            atla.append((kayit["kimlik"], degisim))
                            islenen += 1
                            continue
                    if parca and parca_boyut + b + 1 > self.parca_bayt:
                        break
                    parca.append((kayit, degisim))
                    parca_boyut += b + 1
                    islenen += 1
                if atla:
                    await self.depo.esitlendi_isaretle(atla)
                if not parca:
                    continue
                kalan_var = islenen < len(degisen) or len(degisen) == 500
                await self.kopru.gonder("esitle", {"kayitlar": [k for k, _ in parca], "son": bool(son and not kalan_var)})
                await self.depo.esitlendi_isaretle([(k["kimlik"], d) for k, d in parca])
                toplam += len(parca)
            self.son_esitleme = time.time()
            if toplam:
                gunluk.bilgi("esitlendi", adet=toplam)
            return toplam

    async def nabiz(self) -> list[str]:
        durum = await self.durum_fn()
        j = await self.kopru.gonder("nabiz", {"durum": durum})
        self.son_nabiz = time.time()
        if isinstance(j.get("ayar"), dict) and self.ayar_fn:
            try:
                self.ayar_fn(j["ayar"])
            except Exception:
                pass
        komutlar = [str(k) for k in (j.get("komutlar") or []) if isinstance(k, (str,))]
        for k in komutlar:
            gunluk.bilgi("nabiz_komutu", kod=k)
            if k == "esitle":
                self._simdi_esitle.set()
            elif k == "kapat":
                asyncio.create_task(self.komut_fn("kapat"))
        return komutlar

    async def bengi_cek(self) -> int:
        return await self.geri_yukle("bengi")

    async def adim(self, adim: str, durum: str, mesaj: str = "", yuzde: Optional[int] = None) -> None:
        try:
            await self.kopru.gonder("adim", {"adim": adim, "durum": durum, "mesaj": mesaj, "yuzde": yuzde})
        except Exception:
            pass

    async def bekleyen_dosyalar(self) -> int:
        j = await self.kopru.gonder("bekleyen_dosyalar", {})
        n = 0
        for f in j.get("dosyalar") or []:
            try:
                if await self._bengi_dosyasi(f):
                    n += 1
            except Exception as e:
                gunluk.uyari("bengi_dosyasi_hata", hata=gunluk.hata_turu(e))
        return n

    async def _bengi_dosyasi(self, f: dict) -> bool:
        bid = str(f.get("id"))
        uid = int(f.get("user_id"))
        anahtar = f"bengi_dosya:{bid}"
        durum = await self.depo.meta_oku(anahtar)
        if durum and durum.startswith("bitti:"):
            await self.kopru.gonder("dosya_alindi", {"id": f.get("id")})
            return False
        kimlik = durum.split(":", 1)[1] if durum else None
        proje = f.get("proje") or None
        if proje and not await self.depo.proje_getir(uid, str(proje)):
            proje = None
        tur = str(f.get("tur") or "").lower()
        dizin = self.ek.get("dizin")
        if kimlik is None:
            from .depo import yeni_kimlik
            kimlik = yeni_kimlik()
        kok = self.proje_dizini(uid, proje)
        hedef_dizin = kok / "dosyalar"
        hedef_dizin.mkdir(parents=True, exist_ok=True)
        if not durum:
            if tur in ("arxiv", "doi"):
                if dizin is None:
                    return False
                asil, gorunen = await dizin.arxiv_getir(str(f.get("ad")), hedef_dizin)
                asil = Path(asil)
                ad = gorunen or asil.name
                boyut = asil.stat().st_size
                sha = sha256_dosya(asil)
                kaynak = tur
            else:
                ad = guvenli_ad(str(f.get("ad") or "dosya"))
                asil = hedef_dizin / f"{kimlik[:8]}_{ad}"
                boyut = await self.kopru.dosya_indir(f.get("id"), asil, f.get("sha256"))
                sha = f.get("sha256") or sha256_dosya(asil)
                kaynak = "yukleme"
            await self.depo.dosya_kaydet(uid, proje, {
                "ad": ad, "tur": Path(ad).suffix.lstrip(".").lower(), "boyut": boyut, "sha256": sha, "durum": "bekliyor",
                "kaynak": kaynak, "yol": str(asil.relative_to(kok)), "bengi_id": f.get("id")}, kimlik=kimlik)
            await self.depo.meta_yaz(anahtar, f"indirildi:{kimlik}")
        if self.dosya_kuyrugu is not None:
            await self.dosya_kuyrugu.ekle(uid, kimlik)
        await self.kopru.gonder("dosya_alindi", {"id": f.get("id")})
        await self.depo.meta_yaz(anahtar, f"bitti:{kimlik}")
        return True

    # ------------------------------------------------------------------ döngüler
    def baslat(self) -> None:
        if not self.kopru.ayarli() or not self.e.get("acik", True):
            gunluk.uyari("esitleme_kapali")
            return
        self._gorevler = [
            asyncio.create_task(self._dongu("nabiz", float(self.e.get("nabiz_sn", 60)), self.nabiz, ilk_bekleme=0)),
            asyncio.create_task(self._esitleme_dongusu()),
            asyncio.create_task(self._dongu("bengi_cek", float(self.e.get("cek_sn", 120)), self.bengi_cek)),
            asyncio.create_task(self._dongu("dosya", float(self.e.get("dosya_sn", 60)), self.bekleyen_dosyalar, ilk_bekleme=5)),
        ]

    async def ilk_geri_yukleme(self) -> None:
        """Açılışta: başarana kadar artan beklemeyle dener (servis bu arada çalışır)."""
        if not self.kopru.ayarli():
            return
        bekle = 5.0
        while True:
            try:
                await self.geri_yukle("hepsi")
                self.geri_yuklendi = True
                return
            except Exception as e:
                gunluk.uyari("geri_yukle_olmadi", hata=gunluk.hata_turu(e), bekleme_sn=bekle)
                await asyncio.sleep(bekle)
                bekle = min(bekle * 2, 300)

    async def _dongu(self, ad: str, aralik: float, fn, ilk_bekleme: Optional[float] = None) -> None:
        await asyncio.sleep(aralik if ilk_bekleme is None else ilk_bekleme)
        hata_say = 0
        while True:
            try:
                await fn()
                hata_say = 0
                await asyncio.sleep(aralik)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                hata_say += 1
                if hata_say in (1, 5) or hata_say % 30 == 0:
                    gunluk.uyari("kopru_dongu_hata", eylem=ad, hata=gunluk.hata_turu(e), deneme=hata_say)
                await asyncio.sleep(min(aralik, 5 * hata_say) if hata_say < 5 else aralik)

    async def _esitleme_dongusu(self) -> None:
        aralik = float(self.e.get("aralik_sn", 900))
        hata_say = 0
        while True:
            try:
                try:
                    await asyncio.wait_for(self._simdi_esitle.wait(), timeout=aralik if hata_say == 0 else min(60 * hata_say, aralik))
                except asyncio.TimeoutError:
                    pass
                self._simdi_esitle.clear()
                await self.esitle()
                hata_say = 0
            except asyncio.CancelledError:
                raise
            except Exception as e:
                hata_say += 1
                gunluk.uyari("esitleme_hata", hata=gunluk.hata_turu(e), deneme=hata_say)

    def hemen_esitle(self) -> None:
        self._simdi_esitle.set()

    async def durdur(self) -> None:
        for t in self._gorevler:
            t.cancel()
        for t in self._gorevler:
            try:
                await t
            except BaseException:
                pass
        self._gorevler = []
