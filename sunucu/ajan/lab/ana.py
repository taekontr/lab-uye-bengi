"""Bengi Laboratuvarı ajan servisi (FastAPI). Çalıştırma: uvicorn lab.ana:app --host 127.0.0.1 --port 7000

Bütün uçlar docs/LABORATUVAR.md > Ajan servisi API. Caddy önündedir; /api/* ve /vendor/* buraya gelir.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import inspect
import json
import mimetypes
import os
import re
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from . import SURUM, gunluk
from . import ayar as ayar_mod
from . import tuval as tv
from .ajan import Ajan, AjanHatasi, Calisma
from .anahtar import AnahtarHatasi, dogrula, goruntu_anahtari, goruntu_dogrula
from .araclar import topla
from .araclar.temel import Arac, Kullanici
from .beceriler import Beceriler
from .depo import Depo, YetkiHatasi, yeni_kimlik
from .disa_aktar import zip_olustur
from .dosyalar import DosyaKuyrugu, guvenli_ad
from .esitleme import Esitleyici, Kopru
from .gece import GeceHatasi, GeceYoneticisi
from .koruma import Koruma
from .model import ModelIstemcisi
from .onizle import Onizleyici, csp
from .sira import Sira, SinirHatasi, gun_anahtari

# Modül → bağlı araçlar (modül yüklenemezse bu araçlar listeden düşer)
BAGIMLI_ARACLAR = {
    "kum": {"python", "defter_oku"},
    "lean": {"lean", "ispat"},
    "dizin": {"dosya_ara", "dosya_kart", "dosya_bolum", "dosya_oku", "denklem_bul", "arxiv_getir"},
}
MODULLER = {"kum": ("kum", "KumYoneticisi"), "lean": ("lean", "LeanIstemcisi"), "dizin": ("dosya_hatti", "DosyaHatti")}


class ApiHatasi(Exception):
    def __init__(self, durum: int, kod: str, mesaj: str):
        super().__init__(mesaj)
        self.durum = durum
        self.kod = kod
        self.mesaj = mesaj


def _modul_olustur(modul_adi: str, sinif_adi: str, saglanan: dict) -> Any:
    m = importlib.import_module(f"lab.{modul_adi}")
    fabrika = getattr(m, "olustur", None) or getattr(m, sinif_adi, None)
    if fabrika is None:
        raise ImportError(f"lab.{modul_adi} içinde {sinif_adi} ya da olustur yok")
    imza = inspect.signature(fabrika)
    argumanlar = {}
    for ad, p in imza.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if ad in saglanan:
            argumanlar[ad] = saglanan[ad]
        elif p.default is p.empty:
            raise TypeError(f"{sinif_adi} için bilinmeyen zorunlu parametre: {ad}")
    nesne = fabrika(**argumanlar)
    if inspect.isawaitable(nesne):
        raise TypeError("olustur eşzamansız olmamalı")
    return nesne


class Lab:
    """Servisin bütün parçaları (app.state.lab)."""

    def __init__(self, ayar: dict, *, model_transport=None, kopru_transport=None, ek_override: Optional[dict] = None,
                 araclar_override: Optional[dict] = None):
        self.ayar = ayar
        self.baslangic = time.time()
        self.kapaniyor = False
        self.kapanis_bitti = False
        veri = Path(ayar["veri"])
        veri.mkdir(parents=True, exist_ok=True)
        self.depo = Depo(veri)
        self.model = ModelIstemcisi(ayar, transport=model_transport)
        self.modul_hatalari: dict[str, str] = {}
        self.ek: dict[str, Any] = {}
        saglanan = {"ayar": ayar, "model": self.model, "depo": self.depo, "veri_dizini": veri, "veri": veri}
        for anahtar, (modul, sinif) in MODULLER.items():
            if ek_override is not None and anahtar in ek_override:
                if ek_override[anahtar] is not None:
                    self.ek[anahtar] = ek_override[anahtar]
                else:
                    self.modul_hatalari[anahtar] = "devre dışı"
                continue
            try:
                self.ek[anahtar] = _modul_olustur(modul, sinif, saglanan)
            except Exception as e:
                self.modul_hatalari[anahtar] = f"{type(e).__name__}: {str(e)[:200]}"
                gunluk.hata("modul_yuklenemedi", modul=modul, hata=gunluk.hata_turu(e))
        if araclar_override is not None:
            araclar, self.arac_hatalari = dict(araclar_override), {}
        else:
            araclar, self.arac_hatalari = topla(kati=False)
        self.dusen_araclar: list[str] = []
        for anahtar, adlar in BAGIMLI_ARACLAR.items():
            if anahtar not in self.ek:
                for ad in adlar:
                    if ad in araclar:
                        araclar.pop(ad)
                        self.dusen_araclar.append(ad)
        for ad, a in list(araclar.items()):
            gerek = getattr(a, "gerek", None) or []
            if any(g not in self.ek for g in gerek):
                araclar.pop(ad)
                self.dusen_araclar.append(ad)
        self.araclar: dict[str, Arac] = araclar
        self.beceriler = Beceriler(ayar, self.depo)
        self.koruma = Koruma(ayar, self.model)
        self.sira = Sira(ayar, self.depo)
        self.ajan = Ajan(ayar=ayar, depo=self.depo, model=self.model, araclar=self.araclar, ek=self.ek,
                         beceriler=self.beceriler, koruma=self.koruma, sira=self.sira)
        self.dosya_kuyrugu = DosyaKuyrugu(ayar, self.depo, self.model, self.ek, self.ajan.proje_dizini)
        self.kopru = Kopru(ayar, transport=kopru_transport)
        self.esitleyici = Esitleyici(ayar, self.depo, self.kopru, durum_fn=self.nabiz_durumu, komut_fn=self.komut,
                                     dosya_kuyrugu=self.dosya_kuyrugu, proje_dizini=self.ajan.proje_dizini, ek=self.ek,
                                     ayar_fn=self._bengi_ayari)
        kum = self.ek.get("kum")
        self.gece = GeceYoneticisi(ayar, self.depo, self.model, self.ajan, self.sira,
                                   kum_durum=(kum.durum if kum is not None else None),
                                   esitle_fn=self.esitleyici.hemen_esitle)
        self.onizleyici = Onizleyici(ayar)
        self._gorevler: list[asyncio.Task] = []
        self._gpu_onbellek: tuple[float, dict] = (0.0, {})

    # ------------------------------------------------------------------ yaşam döngüsü
    async def ac(self) -> None:
        # Araç modüllerinin isteğe bağlı eşzamansız açılışı (baslat ya da ac)
        for ad, nesne in list(self.ek.items()):
            for yontem in ("baslat", "ac"):
                fn = getattr(nesne, yontem, None)
                if fn is not None and inspect.iscoroutinefunction(fn):
                    try:
                        await asyncio.wait_for(fn(), timeout=120)
                    except Exception as e:
                        self.modul_hatalari[ad] = f"açılış: {type(e).__name__}: {str(e)[:150]}"
                        gunluk.hata("modul_acilis_hata", modul=ad, hata=gunluk.hata_turu(e))
                    break
        await self.ajan.baslangic_temizligi()
        self.dosya_kuyrugu.baslat()
        await self.dosya_kuyrugu.yarim_kalanlari_al()
        self._gorevler.append(asyncio.create_task(self._acilis()))
        gunluk.bilgi("servis_acildi", sayi=len(self.araclar), surum=SURUM)

    async def _acilis(self) -> None:
        try:
            if self.kopru.ayarli() and (self.ayar.get("esitleme") or {}).get("acik", True):
                if self.ayar.get("adres"):
                    try:
                        await self.kopru.gonder("adres", {"url": self.ayar["adres"], "surum": SURUM})
                    except Exception as e:
                        gunluk.uyari("adres_bildirilemedi", hata=gunluk.hata_turu(e))
                try:
                    await asyncio.wait_for(self.esitleyici.ilk_geri_yukleme(), timeout=120)
                except asyncio.TimeoutError:
                    self._gorevler.append(asyncio.create_task(self.esitleyici.ilk_geri_yukleme()))
                self.esitleyici.baslat()
            await self.gece.devam_et()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            gunluk.hata("acilis_hata", hata=gunluk.hata_turu(e))

    async def kapat_servis(self) -> None:
        """Süreç kapanırken (yeniden başlatma olabilir): durumu kaydet, eşitle, kaynakları bırak."""
        for t in self._gorevler:
            t.cancel()
        await self.gece.askiya_al()
        await self.ajan.hepsini_durdur()
        await self.dosya_kuyrugu.durdur()
        await self.esitleyici.durdur()
        if self.kopru.ayarli() and (self.ayar.get("esitleme") or {}).get("acik", True):
            try:
                await asyncio.wait_for(self.esitleyici.esitle(son=True), timeout=30)
            except Exception as e:
                gunluk.uyari("kapanis_esitleme_olmadi", hata=gunluk.hata_turu(e))
        await self._kaynaklari_birak()
        await self.model.kapat()
        await self.kopru.kapat()
        self.depo.kapat()

    async def _kaynaklari_birak(self) -> None:
        kum, lean = self.ek.get("kum"), self.ek.get("lean")
        for nesne, yontem in ((kum, "hepsini_kapat"), (lean, "kapat")):
            if nesne is not None and hasattr(nesne, yontem):
                try:
                    await asyncio.wait_for(getattr(nesne, yontem)(), timeout=30)
                except Exception:
                    pass

    async def komut(self, komut: str) -> None:
        if komut == "kapat":
            await self.kapanis()

    async def kapanis(self) -> None:
        """Bengi'den ya da yönetimden gelen kapanış: gece görevlerini durdur, son kayıt, eşitle, bildir."""
        if self.kapaniyor:
            return
        self.kapaniyor = True
        gunluk.bilgi("kapanis_basladi")
        try:
            await self.kopru.gonder("kapanis", {"asama": "basladi"})
        except Exception:
            pass
        await self.gece.hepsini_durdur()
        await self.ajan.hepsini_durdur()
        for deneme in range(3):
            try:
                await self.esitleyici.esitle(son=True)
                break
            except Exception as e:
                gunluk.uyari("kapanis_esitleme_hata", hata=gunluk.hata_turu(e), deneme=deneme + 1)
                await asyncio.sleep(2 * (deneme + 1))
        await self._kaynaklari_birak()
        try:
            await self.kopru.gonder("kapanis", {"asama": "tamam"})
        except Exception:
            pass
        self.kapanis_bitti = True
        gunluk.bilgi("kapanis_tamam")

    def _bengi_ayari(self, a: dict) -> None:
        if "es_zamanli" in a:
            self.sira.es_zamanli_ayarla(a["es_zamanli"])
        p = a.get("pencere")
        if isinstance(p, dict) and "bitis" in p:  # pencere süresi Yönetim > Laboratuvar'dan değişebilir
            self.ayar.setdefault("pencere", {})["bitis"] = p.get("bitis") or None

    # ------------------------------------------------------------------ durum
    async def gpu_durumu(self) -> dict:
        z = time.monotonic()
        if z - self._gpu_onbellek[0] < 20:
            return self._gpu_onbellek[1]
        sonuc: dict = {}
        if shutil.which("nvidia-smi"):
            try:
                p = await asyncio.create_subprocess_exec(
                    "nvidia-smi", "--query-gpu=memory.total,memory.used,utilization.gpu", "--format=csv,noheader,nounits",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                out, _ = await asyncio.wait_for(p.communicate(), timeout=5)
                toplam = kullanim = yuzde = 0
                for satir in out.decode().strip().splitlines():
                    a = [x.strip() for x in satir.split(",")]
                    toplam += int(float(a[0]))
                    kullanim += int(float(a[1]))
                    yuzde = max(yuzde, int(float(a[2])))
                sonuc = {"bellek_mb": toplam, "kullanim_mb": kullanim, "yuzde": yuzde}
            except Exception:
                sonuc = {}
        self._gpu_onbellek = (z, sonuc)
        return sonuc

    @staticmethod
    def ram_durumu() -> dict:
        try:
            bilgi = {}
            for satir in Path("/proc/meminfo").read_text().splitlines():
                a, b = satir.split(":", 1)
                bilgi[a] = int(b.strip().split()[0])
            return {"toplam_mb": bilgi.get("MemTotal", 0) // 1024, "bos_mb": bilgi.get("MemAvailable", 0) // 1024}
        except Exception:
            return {}

    def kum_durumu(self) -> dict:
        kum = self.ek.get("kum")
        if kum is None:
            return {"acik": 0, "sinir": 0}
        try:
            return dict(kum.durum())
        except Exception:
            return {"acik": 0, "sinir": 0}

    async def saglik(self) -> dict:
        s: dict[str, str] = {}
        s["model"] = "tamam" if await self.model.hazir("ana") else ("hata: yedekte" if self.model.yedekte else "hata: cevap yok")
        if self.koruma.koruma_modeli_ayarli():
            s["koruma"] = "tamam" if await self.model.hazir("koruma") else "hata: cevap yok"
        for ad in ("kum", "lean", "dizin"):
            if ad in self.ek and ad in self.modul_hatalari:
                s[ad] = "hata: " + self.modul_hatalari[ad][:150]
            elif ad in self.ek:
                if ad == "lean":
                    try:
                        s[ad] = "tamam" if self.ek[ad].hazir() else "tamam: uykuda"
                    except Exception as e:
                        s[ad] = f"hata: {type(e).__name__}"
                else:
                    s[ad] = "tamam"
            else:
                s[ad] = "hata: " + self.modul_hatalari.get(ad, "yüklenemedi")[:150]
        if not self.kopru.ayarli():
            s["bengi"] = "hata: köprü ayarlı değil"
        elif self.kopru.son_hata:
            s["bengi"] = "hata: " + self.kopru.son_hata
        else:
            s["bengi"] = "tamam" if self.kopru.son_basari else "tamam: henüz konuşulmadı"
        s["araclar"] = "tamam" if not (self.arac_hatalari or self.dusen_araclar) else (
            "hata: " + ", ".join(list(self.arac_hatalari)[:5] + [f"düşen {a}" for a in self.dusen_araclar][:10]))
        return s

    async def nabiz_durumu(self) -> dict:
        metrik = await self.model.metrikler("ana")
        return {
            "model": {"ad": self.model.ana_ad(), "hazir": await self.model.hazir("ana"), "tok_sn": round(self.model.tok_sn, 1),
                      "bekleyen": metrik.get("bekleyen", self.sira.sira_uzunlugu), "calisan": metrik.get("calisan", self.model.calisan)},
            "gpu": await self.gpu_durumu(), "ram": self.ram_durumu(), "kum": self.kum_durumu(), "gece": self.gece.durum(),
            "kullanici": {"cevrimici": self.sira.cevrimici_sayisi(), "bugun_mesaj": await self.sira.bugun_toplam()},
            "acik_sn": int(time.time() - self.baslangic), "surum": SURUM, "saglik": await self.saglik(),
        }


# ---------------------------------------------------------------------- yardımcılar
def _lab(request: Request) -> Lab:
    return request.app.state.lab


async def kullanici_al(request: Request) -> Kullanici:
    lab = _lab(request)
    h = request.headers.get("authorization") or ""
    if not h.lower().startswith("bearer "):
        raise ApiHatasi(401, "anahtar", "Oturum anahtarı yok. Sayfayı yenile.")
    try:
        k = dogrula(h[7:].strip(), str((lab.ayar.get("bengi") or {}).get("sir") or ""))
    except AnahtarHatasi as e:
        raise ApiHatasi(401, "anahtar", e.mesaj)
    lab.sira.gorundu(k)
    return k


async def govde_al(request: Request) -> dict:
    try:
        g = await request.json()
    except Exception:
        g = None
    if g is None:
        return {}
    if not isinstance(g, dict):
        raise ApiHatasi(400, "govde", "İstek gövdesi bir JSON nesnesi olmalı.")
    return g


def _sse(ad: str, veri: dict) -> str:
    return f"event: {ad}\ndata: {json.dumps(veri, ensure_ascii=False, default=str)}\n\n"


async def _sse_akisi(kuyruk: asyncio.Queue, calisma: Optional[Calisma] = None):
    try:
        while True:
            try:
                oge = await asyncio.wait_for(kuyruk.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": nabiz\n\n"
                continue
            if oge is None:
                break
            yield _sse(*oge)
    finally:
        if calisma is not None:
            calisma.dinleyen = False
            if not calisma.basladi:
                calisma.iptal.set()   # sırada beklerken sayfa kapandı: isteği düşür


def _sse_yaniti(gen) -> StreamingResponse:
    return StreamingResponse(gen, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})


def _yerel_mi(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost") and not request.headers.get("x-forwarded-for")


# ---------------------------------------------------------------------- uygulama
def uygulama_olustur(ayar: Optional[dict] = None, **lab_kw) -> FastAPI:
    ayar_hazir = ayar

    @asynccontextmanager
    async def omur(app: FastAPI):
        # Gizlilik: uvicorn erişim günlüğü yol ve sorgu dizgesi (arama metni, görüntü anahtarı) yazar; kapat.
        import logging
        logging.getLogger("uvicorn.access").disabled = True
        a = ayar_hazir if ayar_hazir is not None else ayar_mod.yukle()
        lab = Lab(a, **lab_kw)
        app.state.lab = lab
        _cors_ayarla(app, a)
        await lab.ac()
        try:
            yield
        finally:
            await lab.kapat_servis()
            gunluk.bilgi("servis_kapandi")

    app = FastAPI(title="Bengi Laboratuvarı", version=SURUM, lifespan=omur, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.cors_kokleri = []

    # CORS: kök ayardan gelir; ara katman bir kez eklenir, kökleri app.state'ten okur.
    class _DinamikCors(CORSMiddleware):
        def is_allowed_origin(self, origin: str) -> bool:  # type: ignore[override]
            return origin in app.state.cors_kokleri

    app.add_middleware(_DinamikCors, allow_origins=[], allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type"], max_age=600)

    @app.middleware("http")
    async def guvenlik_basliklari(request: Request, call_next):
        yanit = await call_next(request)
        yanit.headers.setdefault("X-Content-Type-Options", "nosniff")
        yanit.headers.setdefault("Referrer-Policy", "no-referrer")
        return yanit

    @app.exception_handler(ApiHatasi)
    async def _api_hatasi(request: Request, e: ApiHatasi):
        return JSONResponse({"hata": e.kod, "mesaj": e.mesaj}, status_code=e.durum)

    @app.exception_handler(SinirHatasi)
    async def _sinir(request: Request, e: SinirHatasi):
        return JSONResponse({"hata": e.kod, "mesaj": e.mesaj}, status_code=e.durum)

    @app.exception_handler(AjanHatasi)
    async def _ajan(request: Request, e: AjanHatasi):
        return JSONResponse({"hata": e.kod, "mesaj": e.mesaj}, status_code=e.durum)

    @app.exception_handler(GeceHatasi)
    async def _gece(request: Request, e: GeceHatasi):
        return JSONResponse({"hata": e.kod, "mesaj": e.mesaj}, status_code=e.durum)

    @app.exception_handler(YetkiHatasi)
    async def _yetki(request: Request, e: YetkiHatasi):
        return JSONResponse({"hata": "yok", "mesaj": "Bulunamadı."}, status_code=404)

    @app.exception_handler(RequestValidationError)
    async def _dogrulama(request: Request, e: RequestValidationError):
        return JSONResponse({"hata": "gecersiz", "mesaj": "İstek eksik ya da hatalı."}, status_code=400)

    @app.exception_handler(Exception)
    async def _genel(request: Request, e: Exception):
        gunluk.hata("api_hata", uc=request.url.path.split("/")[2] if request.url.path.count("/") >= 2 else "",
                    hata=gunluk.hata_turu(e))
        return JSONResponse({"hata": "ic_hata", "mesaj": "Sunucuda beklenmeyen bir hata oldu."}, status_code=500)

    K = Depends(kullanici_al)

    # ------------------------------------------------------------------ sağlık (yerel, anahtarsız)
    @app.get("/api/saglik")
    async def saglik(request: Request):
        lab = _lab(request)
        if not _yerel_mi(request):
            return {"ok": True, "surum": SURUM}
        s = await lab.saglik()
        return {"ok": s.get("model", "").startswith("tamam"), "surum": SURUM, "saglik": s,
                "araclar": sorted(lab.araclar), "dusen_araclar": lab.dusen_araclar,
                "modul_hatalari": lab.modul_hatalari, "arac_hatalari": lab.arac_hatalari,
                "kum": lab.kum_durumu(), "gece": lab.gece.durum(), "acik_sn": int(time.time() - lab.baslangic),
                "esitleme": {"son": lab.esitleyici.son_esitleme, "bekleyen": await lab.depo.bekleyen_sayisi(),
                             "geri_yuklendi": lab.esitleyici.geri_yuklendi}}

    # ------------------------------------------------------------------ durum
    @app.get("/api/durum")
    async def durum(request: Request, k: Kullanici = K):
        lab = _lab(request)
        return {"model": {"ad": lab.model.ana_ad(), "hazir": await lab.model.hazir("ana"), "tok_sn": round(lab.model.tok_sn, 1),
                          "yedekte": lab.model.yedekte},
                "rol": k.rol, "kalan_mesaj": await lab.sira.kalan(k), "sira_uzunlugu": lab.sira.sira_uzunlugu,
                "pencere": {"bitis_iso": (lab.ayar.get("pencere") or {}).get("bitis")}, "koruma": k.koruma,
                "gece": k.gece, "surum": SURUM, "kapaniyor": lab.kapaniyor,
                "araclar": sorted(a.ad for a in lab.ajan.kullanilabilir_araclar(k))}

    # ------------------------------------------------------------------ projeler
    @app.get("/api/projeler")
    async def projeler(request: Request, k: Kullanici = K):
        return {"projeler": await _lab(request).depo.projeler(k.id)}

    @app.post("/api/projeler")
    async def proje_olustur(request: Request, k: Kullanici = K):
        g = await govde_al(request)
        ad = str(g.get("ad") or "").strip()[:200]
        if not ad:
            raise ApiHatasi(400, "ad", "Proje adı boş olamaz.")
        return {"proje": await _lab(request).depo.proje_olustur(k.id, ad, str(g.get("talimat") or "")[:50000],
                                                              g.get("renk"))}

    @app.patch("/api/projeler/{pid}")
    async def proje_guncelle(pid: str, request: Request, k: Kullanici = K):
        g = await govde_al(request)
        if "talimat" in g:
            g["talimat"] = str(g["talimat"] or "")[:50000]
        p = await _lab(request).depo.proje_guncelle(k.id, pid, g)
        if not p:
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        return {"proje": p}

    @app.delete("/api/projeler/{pid}")
    async def proje_sil(pid: str, request: Request, k: Kullanici = K):
        if not await _lab(request).depo.proje_sil(k.id, pid):
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        return {"ok": True}

    @app.get("/api/projeler/{pid}/notlar")
    async def notlar(pid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        if not await lab.depo.proje_getir(k.id, pid):
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        return {"metin": await lab.depo.not_oku(k.id, pid)}

    @app.put("/api/projeler/{pid}/notlar")
    async def notlar_yaz(pid: str, request: Request, k: Kullanici = K):
        g = await govde_al(request)
        await _lab(request).depo.not_yaz(k.id, pid, str(g.get("metin") or "")[:2_000_000])
        return {"metin": await _lab(request).depo.not_oku(k.id, pid)}

    @app.get("/api/projeler/{pid}/sonuclar")
    async def sonuclar(pid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        if not await lab.depo.proje_getir(k.id, pid):
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        return {"sonuclar": await lab.depo.sonuclar(k.id, pid)}

    # ------------------------------------------------------------------ sohbetler
    @app.get("/api/sohbetler")
    async def sohbetler(request: Request, proje: Optional[str] = None, k: Kullanici = K):
        lab = _lab(request)
        liste = await lab.depo.sohbetler(k.id, proje if proje else ..., sinir=200)
        for s in liste:
            s["calisiyor"] = lab.ajan.calisiyor_mu(s["kimlik"])
        return {"sohbetler": liste}

    @app.post("/api/sohbetler")
    async def sohbet_olustur(request: Request, k: Kullanici = K):
        g = await govde_al(request)
        s = await _lab(request).depo.sohbet_olustur(k.id, g.get("proje") or None, str(g.get("baslik") or "")[:200],
                                                     effort=str(g.get("effort") or "normal"))
        return {"sohbet": s}

    @app.get("/api/sohbetler/{sid}")
    async def sohbet(sid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        s = await lab.depo.sohbet_getir(k.id, sid)
        if not s:
            raise ApiHatasi(404, "yok", "Sohbet bulunamadı.")
        return {"sohbet": s, "mesajlar": await lab.depo.mesajlar(k.id, sid), "tuval": await lab.depo.tuvaller(k.id, sid),
                "calisiyor": lab.ajan.calisiyor_mu(sid)}

    @app.patch("/api/sohbetler/{sid}")
    async def sohbet_guncelle(sid: str, request: Request, k: Kullanici = K):
        g = await govde_al(request)
        if "baslik" in g:
            g["baslik"] = str(g["baslik"] or "")[:200] or "Yeni sohbet"
        s = await _lab(request).depo.sohbet_guncelle(k.id, sid, g)
        if not s:
            raise ApiHatasi(404, "yok", "Sohbet bulunamadı.")
        return {"sohbet": s}

    @app.delete("/api/sohbetler/{sid}")
    async def sohbet_sil(sid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        await lab.ajan.durdur(k, sid)
        if not await lab.depo.sohbet_sil(k.id, sid):
            raise ApiHatasi(404, "yok", "Sohbet bulunamadı.")
        kum = lab.ek.get("kum")
        if kum is not None:
            try:
                await kum.kapat(sid)
            except Exception:
                pass
        return {"ok": True}

    @app.post("/api/sohbetler/{sid}/mesaj")
    async def mesaj(sid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        if lab.kapaniyor:
            raise ApiHatasi(503, "kapaniyor", "Laboratuvar kapanıyor; yeni mesaj alınmıyor.")
        g = await govde_al(request)
        await lab.ajan.on_kontrol(k)
        c = await lab.ajan.baslat(k, sid, g)
        return _sse_yaniti(_sse_akisi(c.kuyruk, c))

    @app.post("/api/sohbetler/{sid}/durdur")
    async def durdur(sid: str, request: Request, k: Kullanici = K):
        return {"ok": await _lab(request).ajan.durdur(k, sid)}

    @app.post("/api/sohbetler/{sid}/dal")
    async def dal(sid: str, request: Request, k: Kullanici = K):
        g = await govde_al(request)
        if not g.get("mesaj"):
            raise ApiHatasi(400, "mesaj", "Dal açılacak mesaj belirtilmedi.")
        return {"sohbet": await _lab(request).depo.dal_ac(k.id, sid, str(g["mesaj"]))}

    # ------------------------------------------------------------------ tuval
    async def _tuval(lab: Lab, k: Kullanici, tid: str, surum: Optional[int] = None) -> dict:
        oge = await lab.depo.tuval_getir(k.id, tid, surum)
        if not oge:
            raise ApiHatasi(404, "yok", "Tuval öğesi bulunamadı.")
        return oge

    async def _tuval_proje(lab: Lab, k: Kullanici, oge: dict) -> Optional[str]:
        sid = oge["veri"].get("sohbet")
        s = await lab.depo.sohbet_getir(k.id, sid) if sid else None
        return s["ust"] if s else None

    @app.get("/api/tuval/{tid}")
    async def tuval_getir(tid: str, request: Request, surum: Optional[int] = None, k: Kullanici = K):
        return {"oge": await _tuval(_lab(request), k, tid, surum)}

    @app.put("/api/tuval/{tid}")
    async def tuval_yaz(tid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        oge = await _tuval(lab, k, tid)
        g = await govde_al(request)
        if not isinstance(g.get("icerik"), str):
            raise ApiHatasi(400, "icerik", "Yeni içerik metin olmalı.")
        v = oge["veri"]
        yeni = await lab.depo.tuval_kaydet(k.id, v.get("sohbet"), v.get("tur"), str(g.get("ad") or v.get("ad") or ""),
                                           g["icerik"][:20_000_000], v.get("dil", ""), v.get("meta"), kimlik=tid)
        return {"oge": yeni}

    @app.post("/api/tuval/{tid}/calistir")
    async def tuval_calistir(tid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        oge = await _tuval(lab, k, tid)
        g = await govde_al(request)
        kum = lab.ek.get("kum")
        if kum is None:
            raise ApiHatasi(503, "kum_yok", "Kod çalıştırma ortamı şu an çalışmıyor.")
        v = oge["veri"]
        defter = v.get("tur") == "defter"
        nb = tv.defter_coz(v.get("icerik") or "") if defter else None
        hucre = g.get("hucre")
        if isinstance(g.get("kod"), str) and g["kod"].strip():
            kod = g["kod"]
            if defter:
                nb["cells"].append(tv.kod_hucresi(kod))
                hucre = len(nb["cells"]) - 1
        elif defter and isinstance(hucre, int) and 0 <= hucre < len(nb["cells"]):
            if nb["cells"][hucre].get("cell_type") != "code":
                raise ApiHatasi(400, "hucre", "Bu hücre kod hücresi değil.")
            kod = tv.kaynak(nb["cells"][hucre])
        elif not defter and v.get("tur") == "kod" and str(v.get("dil") or "python").lower() in ("python", "py", ""):
            kod = str(v.get("icerik") or "")
        else:
            raise ApiHatasi(400, "hucre", "Çalıştırılacak hücre ya da kod belirtilmedi.")
        proje = await _tuval_proje(lab, k, oge)
        kuyruk: asyncio.Queue = asyncio.Queue()
        aid = "calistir_" + yeni_kimlik()[:12]

        async def is_():
            t0 = time.monotonic()
            try:
                await kuyruk.put(("arac", {"id": aid, "ad": "python", "girdi": {"hucre": hucre} if defter else {"kod": kod[:2000]},
                                           "baslik": "Hücre çalışıyor"}))

                async def cikti(parca: str, akis: str = "stdout") -> None:
                    await kuyruk.put(("arac_cikti", {"id": aid, "parca": parca, "akis": akis}))
                sonuc = await kum.calistir(k, v.get("sohbet") or tid, lab.ajan.proje_dizini(k.id, proje), kod, cikti,
                                           int((lab.ayar.get("kum") or {}).get("sure_sn", 600)), asyncio.Event())
                tuval_id = None
                if defter:
                    sayac = max([h.get("execution_count") or 0 for h in nb["cells"] if h.get("cell_type") == "code"] + [0]) + 1
                    tv.ciktilari_yaz(nb["cells"][hucre], sonuc, sayac)
                    yeni = await lab.depo.tuval_kaydet(k.id, v.get("sohbet"), "defter", v.get("ad", ""),
                                                       json.dumps(nb, ensure_ascii=False), v.get("dil", "python"),
                                                       v.get("meta"), kimlik=tid)
                    tuval_id = yeni["kimlik"]
                    await kuyruk.put(("tuval", {"oge": yeni}))
                durum_ = "tamam" if sonuc.get("durum") == "tamam" else "hata"
                ozet = "Tamam" if durum_ == "tamam" else str(sonuc.get("hata") or sonuc.get("durum"))[:140]
                await kuyruk.put(("arac_bitti", {"id": aid, "durum": durum_, "ozet": ozet,
                                                 "sure_ms": int((time.monotonic() - t0) * 1000), "tuval": tuval_id,
                                                 "rozet": None}))
            except Exception as e:
                gunluk.hata("tuval_calistir_hata", user_id=k.id, hata=gunluk.hata_turu(e))
                await kuyruk.put(("hata", {"kod": "calistirma", "mesaj": "Hücre çalıştırılamadı."}))
            finally:
                await kuyruk.put(None)

        asyncio.create_task(is_())
        return _sse_yaniti(_sse_akisi(kuyruk))

    @app.get("/api/tuval/{tid}/indir")
    async def tuval_indir(tid: str, request: Request, bicim: Optional[str] = None, surum: Optional[int] = None,
                          k: Kullanici = K):
        lab = _lab(request)
        oge = await _tuval(lab, k, tid, surum)
        proje = await _tuval_proje(lab, k, oge)
        try:
            bayt, mime, uz = await tv.indir(oge, bicim or "", lab.ajan.proje_dizini(k.id, proje), lab.onizleyici.belge)
        except tv.Donusturulemez as e:
            raise ApiHatasi(415, "bicim", str(e))
        ad = guvenli_ad(str(oge["veri"].get("ad") or "tuval")).rsplit(".", 1)[0] or "tuval"
        return Response(bayt, media_type=mime, headers={
            "Content-Disposition": f"attachment; filename=\"{_ascii_ad(ad)}.{uz}\"; filename*=UTF-8''{_url_kac(ad)}.{uz}"})

    @app.get("/api/tuval/{tid}/dosya")
    async def tuval_dosya(tid: str, request: Request, yol: str = "", k: Kullanici = K):
        """CAD gibi dosya üreten öğelerin dosyaları (GLB, STL, STEP). Yalnız öğenin kendi listesindeki yollar."""
        lab = _lab(request)
        oge = await _tuval(lab, k, tid)
        izinli = tv.cad_dosyalari(oge["veri"]) if oge["veri"].get("tur") == "cad" else []
        meta = oge["veri"].get("meta") or {}
        for a in ("png", "pdf", "glb"):
            if isinstance(meta.get(a), str):
                izinli.append(meta[a])
        if yol not in izinli:
            raise ApiHatasi(404, "yok", "Bu dosya bu öğeye ait değil.")
        proje = await _tuval_proje(lab, k, oge)
        p = tv.guvenli_yol(lab.ajan.proje_dizini(k.id, proje), yol)
        if not p:
            raise ApiHatasi(404, "yok", "Dosya bulunamadı; model yeniden üretilmeli.")
        mime = {".glb": "model/gltf-binary", ".stl": "model/stl", ".step": "model/step", ".stp": "model/step",
                ".png": "image/png", ".pdf": "application/pdf"}.get(p.suffix.lower(), "application/octet-stream")
        return FileResponse(p, media_type=mime, headers={"Cache-Control": "private, max-age=300"})

    # ------------------------------------------------------------------ önizleme
    @app.post("/api/onizle/{tid}/anahtar")
    async def onizle_anahtar(tid: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        await _tuval(lab, k, tid)
        g = goruntu_anahtari(str(lab.ayar["bengi"].get("sir") or ""), k.id, tid)
        return {"g": g, "url": f"/api/onizle/{tid}?g={g}"}

    @app.get("/api/onizle/{tid}")
    async def onizle(tid: str, request: Request, g: Optional[str] = None, surum: Optional[int] = None):
        lab = _lab(request)
        basliklar = {"Content-Security-Policy": csp(str(lab.ayar["bengi"].get("kok") or "")), "Cache-Control": "no-store"}
        try:
            uid = goruntu_dogrula(str(lab.ayar["bengi"].get("sir") or ""), g, tid)
        except AnahtarHatasi as e:
            return HTMLResponse(f"<!doctype html><meta charset='utf-8'><p style='font-family:sans-serif'>{e.mesaj}</p>",
                                status_code=403, headers=basliklar)
        oge = await lab.depo.tuval_getir(uid, tid, surum)
        if not oge:
            return HTMLResponse("<!doctype html><meta charset='utf-8'><p>Öğe bulunamadı.</p>", status_code=404,
                                headers=basliklar)
        return HTMLResponse(lab.onizleyici.belge(oge), headers=basliklar)

    async def _vendor(rel: str, request: Request):
        p = _lab(request).onizleyici.vendor_yolu(rel)
        if not p:
            return Response("bulunamadı", status_code=404, media_type="text/plain")
        tur = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.suffix in (".js", ".mjs"):
            tur = "text/javascript"
        return FileResponse(p, media_type=tur, headers={"Cache-Control": "public, max-age=86400",
                                                        "Access-Control-Allow-Origin": "*",
                                                        "Cross-Origin-Resource-Policy": "cross-origin"})

    @app.get("/api/vendor/{rel:path}")
    async def vendor_api(rel: str, request: Request):
        return await _vendor(rel, request)

    @app.get("/vendor/{rel:path}")
    async def vendor(rel: str, request: Request):
        return await _vendor(rel, request)

    # ------------------------------------------------------------------ dosyalar
    @app.get("/api/dosyalar")
    async def dosyalar(request: Request, proje: Optional[str] = None, k: Kullanici = K):
        return {"dosyalar": await _lab(request).depo.dosyalar(k.id, proje or None)}

    @app.post("/api/dosyalar")
    async def dosya_yukle(request: Request, k: Kullanici = K):
        lab = _lab(request)
        sinirlar = lab.ayar.get("sinirlar") or {}
        en_cok = int(float(sinirlar.get("dosya_mb", 200)) * 1024 * 1024)
        try:
            form = await request.form(max_files=1, max_fields=10)
        except Exception:
            raise ApiHatasi(400, "form", "Dosya yüklenemedi: istek çok parçalı form olmalı.")
        dosya = form.get("file")
        if dosya is None or not hasattr(dosya, "read"):
            raise ApiHatasi(400, "dosya", "Yüklenecek dosya yok (alan adı: file).")
        proje = str(form.get("proje") or "") or None
        if proje and not await lab.depo.proje_getir(k.id, proje):
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        kota = int(float(sinirlar.get("proje_gb", 5)) * 1024 ** 3)
        mevcut = await lab.depo.proje_boyutu(k.id, proje)
        ad = guvenli_ad(getattr(dosya, "filename", None) or "dosya")
        kimlik = yeni_kimlik()
        kok = lab.ajan.proje_dizini(k.id, proje)
        hedef = kok / "dosyalar" / f"{kimlik[:8]}_{ad}"
        hedef.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256()
        boyut = 0
        try:
            with open(hedef, "wb") as f:
                while True:
                    parca = await dosya.read(1 << 20)
                    if not parca:
                        break
                    boyut += len(parca)
                    if boyut > en_cok:
                        raise ApiHatasi(413, "buyuk", f"Dosya çok büyük (en çok {sinirlar.get('dosya_mb', 200)} MB).")
                    if mevcut + boyut > kota:
                        raise ApiHatasi(413, "kota", f"Proje kotası doldu (en çok {sinirlar.get('proje_gb', 5)} GB).")
                    h.update(parca)
                    f.write(parca)
        except BaseException:
            hedef.unlink(missing_ok=True)
            raise
        finally:
            await dosya.close()
        if boyut == 0:
            hedef.unlink(missing_ok=True)
            raise ApiHatasi(400, "bos", "Dosya boş.")
        kayit = await lab.depo.dosya_kaydet(k.id, proje, {
            "ad": ad, "tur": Path(ad).suffix.lstrip(".").lower(), "boyut": boyut, "sha256": h.hexdigest(),
            "durum": "bekliyor", "kaynak": "yukleme", "yol": str(hedef.relative_to(kok))}, kimlik=kimlik)
        await lab.dosya_kuyrugu.ekle(k.id, kimlik)
        gunluk.bilgi("dosya_yuklendi", user_id=k.id, boyut=boyut)
        return {"dosya": kayit}

    @app.post("/api/dosyalar/arxiv")
    async def dosya_arxiv(request: Request, k: Kullanici = K):
        lab = _lab(request)
        g = await govde_al(request)
        kimlik_metni = str(g.get("kimlik") or "").strip()
        if not kimlik_metni or len(kimlik_metni) > 200:
            raise ApiHatasi(400, "kimlik", "arXiv kimliği ya da DOI yaz (örn. 2401.01234).")
        dizin = lab.ek.get("dizin")
        if dizin is None:
            raise ApiHatasi(503, "dizin_yok", "Dosya hattı şu an çalışmıyor.")
        proje = g.get("proje") or None
        if proje and not await lab.depo.proje_getir(k.id, proje):
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        kaynak = "doi" if kimlik_metni.lower().startswith(("10.", "doi:", "https://doi.org/")) else "arxiv"
        kayit = await lab.depo.dosya_kaydet(k.id, proje, {"ad": kimlik_metni, "tur": "pdf", "durum": "bekliyor",
                                                         "kaynak": kaynak})

        async def getir():
            kok = lab.ajan.proje_dizini(k.id, proje)
            try:
                asil, gorunen = await dizin.arxiv_getir(kimlik_metni, kok / "dosyalar")
                asil = Path(asil)
                await lab.depo.dosya_guncelle(k.id, kayit["kimlik"], {
                    "ad": gorunen or asil.name, "tur": asil.suffix.lstrip(".").lower(), "boyut": asil.stat().st_size,
                    "sha256": await asyncio.to_thread(_sha, asil), "yol": str(asil.relative_to(kok))})
                await lab.dosya_kuyrugu.ekle(k.id, kayit["kimlik"])
            except Exception as e:
                gunluk.uyari("arxiv_getir_hata", user_id=k.id, hata=gunluk.hata_turu(e))
                await lab.depo.dosya_guncelle(k.id, kayit["kimlik"], {"durum": "hata",
                                                                      "hata": "Makale indirilemedi. Kimliği kontrol et."})
        asyncio.create_task(getir())
        return {"dosya": kayit}

    @app.get("/api/dosyalar/{did}")
    async def dosya(did: str, request: Request, k: Kullanici = K):
        d = await _lab(request).depo.dosya_getir(k.id, did)
        if not d:
            raise ApiHatasi(404, "yok", "Dosya bulunamadı.")
        return {"dosya": d}

    @app.delete("/api/dosyalar/{did}")
    async def dosya_sil(did: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        d = await lab.depo.dosya_getir(k.id, did)
        if not d:
            raise ApiHatasi(404, "yok", "Dosya bulunamadı.")
        await lab.depo.dosya_sil(k.id, did)
        dizin = lab.ek.get("dizin")
        if dizin is not None:
            try:
                await dizin.sil(k.id, did)
            except Exception:
                pass
        p = tv.guvenli_yol(lab.ajan.proje_dizini(k.id, d["ust"]), d["veri"].get("yol"))
        if p:
            p.unlink(missing_ok=True)
        return {"ok": True}

    @app.get("/api/dosyalar/{did}/ham")
    async def dosya_ham(did: str, request: Request, k: Kullanici = K):
        lab = _lab(request)
        d = await lab.depo.dosya_getir(k.id, did)
        if not d:
            raise ApiHatasi(404, "yok", "Dosya bulunamadı.")
        p = tv.guvenli_yol(lab.ajan.proje_dizini(k.id, d["ust"]), d["veri"].get("yol"))
        if not p:
            raise ApiHatasi(404, "yok", "Dosyanın kendisi bu sunucuda yok.")
        ad = guvenli_ad(d["veri"].get("ad") or p.name)
        return FileResponse(p, media_type=mimetypes.guess_type(ad)[0] or "application/octet-stream",
                            headers={"Content-Disposition": f"attachment; filename=\"{_ascii_ad(ad)}\"; filename*=UTF-8''{_url_kac(ad)}",
                                     "Content-Security-Policy": "sandbox; default-src 'none'"})

    # ------------------------------------------------------------------ arama
    @app.get("/api/ara")
    async def ara(request: Request, q: str = "", k: Kullanici = K):
        lab = _lab(request)
        q = q.strip()[:500]
        if not q:
            return {"sohbetler": [], "parcalar": []}
        parcalar: list = []
        dizin = lab.ek.get("dizin")
        if dizin is not None:
            try:
                parcalar = await asyncio.wait_for(dizin.ara(k.id, None, q, k=10), timeout=20)
            except Exception as e:
                gunluk.uyari("ara_dizin_hata", hata=gunluk.hata_turu(e))
        return {"sohbetler": await lab.depo.ara(k.id, q), "parcalar": parcalar}

    # ------------------------------------------------------------------ beceriler
    @app.get("/api/beceriler")
    async def beceriler(request: Request, k: Kullanici = K):
        return {"beceriler": await _lab(request).beceriler.liste(k.id)}

    @app.post("/api/beceriler")
    async def beceri_ekle(request: Request, k: Kullanici = K):
        g = await govde_al(request)
        ad = re.sub(r"\s+", "-", str(g.get("ad") or "").strip())[:80]
        if not ad:
            raise ApiHatasi(400, "ad", "Beceri adı boş olamaz.")
        b = await _lab(request).depo.beceri_ekle(k.id, ad, str(g.get("aciklama") or "")[:1000],
                                                 str(g.get("govde") or "")[:200000])
        return {"beceri": b}

    @app.delete("/api/beceriler/{bid}")
    async def beceri_sil(bid: str, request: Request, k: Kullanici = K):
        if not await _lab(request).depo.beceri_sil(k.id, bid):
            raise ApiHatasi(404, "yok", "Beceri bulunamadı.")
        return {"ok": True}

    # ------------------------------------------------------------------ gece
    @app.get("/api/gece")
    async def gece_liste(request: Request, k: Kullanici = K):
        return {"gorevler": await _lab(request).gece.liste(k)}

    @app.post("/api/gece")
    async def gece_olustur(request: Request, k: Kullanici = K):
        lab = _lab(request)
        if lab.kapaniyor:
            raise ApiHatasi(503, "kapaniyor", "Laboratuvar kapanıyor.")
        return {"gorev": lab.gece._disa(await lab.gece.olustur(k, await govde_al(request)))}

    @app.post("/api/gece/{gid}/onayla")
    async def gece_onayla(gid: str, request: Request, k: Kullanici = K):
        return {"gorev": await _lab(request).gece.onayla(k, gid)}

    @app.post("/api/gece/{gid}/durdur")
    async def gece_durdur(gid: str, request: Request, k: Kullanici = K):
        return {"gorev": await _lab(request).gece.durdur(k, gid)}

    # ------------------------------------------------------------------ dışa aktarma
    @app.get("/api/disa-aktar")
    async def disa_aktar(request: Request, proje: Optional[str] = None, k: Kullanici = K):
        lab = _lab(request)
        try:
            yol = await zip_olustur(lab.depo, lab.onizleyici, k.id, proje or None, lab.ajan.proje_dizini)
        except KeyError:
            raise ApiHatasi(404, "yok", "Proje bulunamadı.")
        ad = f"bengi-laboratuvar-{time.strftime('%Y%m%d-%H%M')}.zip"
        return FileResponse(yol, media_type="application/zip", filename=ad,
                            background=BackgroundTask(lambda: os.path.exists(yol) and os.unlink(yol)))

    # ------------------------------------------------------------------ yönetim (yalnız sayılar)
    def _yonetici(k: Kullanici) -> None:
        if k.rol != "yonetici":
            raise ApiHatasi(403, "rol", "Bu uç yalnız yöneticiye açık.")

    @app.get("/api/yonetim/durum")
    async def yonetim_durum(request: Request, k: Kullanici = K):
        _yonetici(k)
        lab = _lab(request)
        return {"saglik": await lab.saglik(), "sayilar": await lab.depo.sayilar(gun_anahtari()),
                "model": {"ad": lab.model.ana_ad(), "hazir": await lab.model.hazir("ana"), "tok_sn": round(lab.model.tok_sn, 1),
                          "yedekte": lab.model.yedekte, **(await lab.model.metrikler("ana"))},
                "gpu": await lab.gpu_durumu(), "ram": lab.ram_durumu(), "kum": lab.kum_durumu(), "gece": lab.gece.durum(),
                "cevrimici": lab.sira.cevrimici_sayisi(), "sira_uzunlugu": lab.sira.sira_uzunlugu,
                "canli_yanit": lab.ajan.canli_sayisi, "dosya_kuyrugu": lab.dosya_kuyrugu.kuyruk_uzunlugu(),
                "esitleme": {"son": lab.esitleyici.son_esitleme, "bekleyen": await lab.depo.bekleyen_sayisi(),
                             "son_nabiz": lab.esitleyici.son_nabiz},
                "acik_sn": int(time.time() - lab.baslangic), "surum": SURUM, "kapaniyor": lab.kapaniyor,
                "kapanis_bitti": lab.kapanis_bitti}

    @app.post("/api/yonetim/kapat")
    async def yonetim_kapat(request: Request, k: Kullanici = K):
        _yonetici(k)
        lab = _lab(request)
        asyncio.create_task(lab.kapanis())
        return {"ok": True, "mesaj": "Kapanış başladı: gece görevleri durduruluyor, her şey Bengi'ye eşitleniyor."}

    return app


def _cors_ayarla(app: FastAPI, ayar: dict) -> None:
    kok = str((ayar.get("bengi") or {}).get("kok") or "").rstrip("/")
    app.state.cors_kokleri = [kok] if kok else []


def _ascii_ad(ad: str) -> str:
    """Content-Disposition'ın düz filename alanı yalnız ASCII taşır (Türkçe ad filename* ile gider)."""
    import unicodedata
    tablo = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    a = unicodedata.normalize("NFKD", ad.translate(tablo)).encode("ascii", "ignore").decode()
    return re.sub(r'[^A-Za-z0-9._ -]', "_", a).strip() or "dosya"


def _url_kac(s: str) -> str:
    from urllib.parse import quote
    return quote(s, safe="")


def _sha(p: Path) -> str:
    from .dosyalar import sha256_dosya
    return sha256_dosya(p)


app = uygulama_olustur()
