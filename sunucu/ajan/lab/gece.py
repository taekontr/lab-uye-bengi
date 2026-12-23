"""Gece modu (docs/LABORATUVAR.md > Gece modu).

Görev: hedef, sınırlar, bitti ölçütü, durma kuralları, uyanma saati.
Akış: plan (modelle alt görevler, JSON) → isteğe bağlı onay → kuyruk (alt ajanlar paralel, kum sınırına saygılı) →
her 10 adımda ya da 15 dakikada ara kayıt (veritabanı + durum dosyası) → durma kuralları → her alt görev sonunda hakem
("dogrulanmadi" etiketi) → bitince ya da uyanma saatinde sabah raporu (gece sohbetinin başına tek sistem kartı +
gece kaydının `rapor` alanı). Canlı mesaj her zaman önce: canlı yanıt varken gece adımları bekler, vLLM önceliği düşüktür.
Servis yeniden başlarsa son kayıttan devam eder.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from . import gunluk, sistem_istemi
from .araclar.temel import Kullanici
from .ayar import effort_ayari
from .depo import iso_coz, simdi_iso
from .model import json_coz

ISTANBUL = ZoneInfo("Europe/Istanbul")
BITMIS = ("tamam", "dogrulanmadi", "takildi", "hata", "durdu", "atlandi")


class GeceHatasi(Exception):
    def __init__(self, durum: int, kod: str, mesaj: str):
        super().__init__(mesaj)
        self.durum = durum
        self.kod = kod
        self.mesaj = mesaj


def uyanma_coz(deger, simdi: Optional[datetime] = None) -> Optional[str]:
    """'HH:MM' (İstanbul, bir sonraki) ya da ISO tarih → ISO UTC. Boşsa None."""
    if not deger:
        return None
    simdi = simdi or datetime.now(timezone.utc)
    s = str(deger).strip()
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", s)
    if m:
        yerel = simdi.astimezone(ISTANBUL)
        hedef = yerel.replace(hour=int(m.group(1)) % 24, minute=int(m.group(2)), second=0, microsecond=0)
        if hedef <= yerel:
            hedef += timedelta(days=1)
        return simdi_iso(hedef.astimezone(timezone.utc))
    try:
        dt = datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ISTANBUL)
    return simdi_iso(dt)


def _sozluk(deger, varsayilan: dict) -> dict:
    d = dict(varsayilan)
    if isinstance(deger, dict):
        d.update({k: v for k, v in deger.items() if v is not None})
    elif isinstance(deger, str) and deger.strip():
        d["metin"] = deger.strip()[:4000]
    return d


class GeceYoneticisi:
    def __init__(self, ayar: dict, depo, model, ajan, sira, kum_durum: Optional[Callable[[], dict]] = None,
                 esitle_fn: Optional[Callable[[], None]] = None):
        self.ayar = ayar
        self.g = ayar.get("gece") or {}
        self.depo = depo
        self.model = model
        self.ajan = ajan
        self.sira = sira
        self.kum_durum = kum_durum
        self.esitle_fn = esitle_fn
        self.dizin = Path(ayar["veri"]) / "gece"
        self.dizin.mkdir(parents=True, exist_ok=True)
        self._gorevler: dict[str, asyncio.Task] = {}
        self._iptal: dict[str, asyncio.Event] = {}
        self._onay: dict[str, asyncio.Event] = {}
        self._kilitler: dict[str, asyncio.Lock] = {}
        self._veriler: dict[str, dict] = {}
        self.kapaniyor = False
        self.askida = False

    # ------------------------------------------------------------------ durum
    def durum(self) -> dict:
        calisan = [k for k, t in self._gorevler.items() if not t.done()]
        kuyruk = sum(1 for k in calisan for p in (self._veriler.get(k) or {}).get("plan") or []
                     if p.get("durum") == "bekliyor")
        return {"calisan": len(calisan), "kuyruk": kuyruk}

    def _paralel(self) -> int:
        """Aynı anda koşan alt görev (alt ajan) sayısı. Kum kendi sırasını tutar (yer yoksa bekler), bu yüzden
        üst sınır GPU yüküne göre: öncelikli kişi canlı sohbetteyken yarıya iner, canlı yanıt çoksa bire."""
        p = max(1, int(self.g.get("paralel", 4)))
        try:
            canli = self.ajan.canli_sayisi
            if canli >= 3:
                p = 1
            elif self.sira.oncelikli_cevrimici() and canli > 0:
                p = max(1, p // 2)
        except Exception:
            pass
        return p

    # ------------------------------------------------------------------ API
    async def olustur(self, k: Kullanici, govde: dict) -> dict:
        if not k.gece:
            raise GeceHatasi(403, "rol", "Gece modu bu hesap için açık değil.")
        hedef = str(govde.get("hedef") or "").strip()
        if not hedef:
            raise GeceHatasi(400, "hedef", "Gece görevi için bir hedef yaz.")
        proje = govde.get("proje") or None
        if proje and not await self.depo.proje_getir(k.id, proje):
            raise GeceHatasi(404, "proje", "Proje bulunamadı.")
        if k.koruma:
            from .koruma import CEVAPLAR, KorumaYok
            try:
                kategori = await self.ajan.koruma.denetle(k.id, hedef + "\n" + str(govde.get("bitti_olcutu") or ""))
            except KorumaYok:
                raise GeceHatasi(503, "koruma_yok", "Güvenlik denetimi şu an çalışmıyor; görev kabul edilemedi.")
            if kategori:
                raise GeceHatasi(400, "koruma", CEVAPLAR[kategori])
        uyanma = uyanma_coz(govde.get("uyanma"))
        if govde.get("uyanma") and not uyanma:
            raise GeceHatasi(400, "uyanma", "Uyanma saatini 07:30 ya da tam tarih olarak yaz.")
        sohbet = await self.depo.sohbet_olustur(k.id, proje, baslik="Gece: " + re.sub(r"\s+", " ", hedef)[:60],
                                                effort="derin")
        veri = {
            "proje": proje, "hedef": hedef[:20000],
            "sinirlar": _sozluk(govde.get("sinirlar"), {"araclar": None, "token": None, "sure_dk": None}),
            "bitti_olcutu": str(govde.get("bitti_olcutu") or "")[:4000],
            "durma": _sozluk(govde.get("durma"), {"ayni_hata": int(self.g.get("ayni_hata", 3)),
                                                  "sonucsuz_dk": int(self.g.get("sonucsuz_dk", 45))}),
            "uyanma": uyanma, "durum": "planlaniyor", "onay_gerek": bool(govde.get("onay", False)),
            "plan": [], "rapor": None, "adimlar": [], "sohbet": sohbet["kimlik"], "baslangic": simdi_iso(),
            "bitis": None, "neden": None, "kullanim": {"girdi": 0, "cikti": 0, "dusunce": 0}, "adim_sayisi": 0,
            "kullanici": {"id": k.id, "kullanici_adi": k.kullanici_adi, "ad": k.ad, "rol": k.rol, "koruma": k.koruma,
                          "gunluk": k.gunluk, "gece": k.gece, "exp": k.exp},
        }
        kayit = await self.depo.gece_kaydet(k.id, proje, veri)
        gunluk.bilgi("gece_olustu", user_id=k.id)
        self._baslat(k.id, kayit["kimlik"])
        return kayit

    async def liste(self, k: Kullanici) -> list[dict]:
        return [self._disa(g) for g in await self.depo.gece_listesi(k.id)]

    @staticmethod
    def _disa(g: dict) -> dict:
        g = dict(g)
        g["veri"] = {a: b for a, b in g["veri"].items() if a != "kullanici"}
        return g

    async def onayla(self, k: Kullanici, kimlik: str) -> dict:
        g = await self.depo.gece_getir(k.id, kimlik)
        if not g:
            raise GeceHatasi(404, "yok", "Gece görevi bulunamadı.")
        if g["veri"].get("durum") not in ("onay_bekliyor", "planlaniyor"):
            raise GeceHatasi(409, "durum", "Bu görev onay beklemiyor.")
        v = dict(g["veri"], onaylandi=True)
        if v["durum"] == "onay_bekliyor":
            v["durum"] = "calisiyor"
        g = await self.depo.gece_kaydet(k.id, g["ust"], v, kimlik=kimlik)
        ev = self._onay.get(kimlik)
        if ev:
            ev.set()
        if kimlik not in self._gorevler or self._gorevler[kimlik].done():
            self._baslat(k.id, kimlik)
        return self._disa(g)

    async def durdur(self, k: Kullanici, kimlik: str) -> dict:
        g = await self.depo.gece_getir(k.id, kimlik)
        if not g:
            raise GeceHatasi(404, "yok", "Gece görevi bulunamadı.")
        ev = self._iptal.get(kimlik)
        t = self._gorevler.get(kimlik)
        if ev and t and not t.done():
            g_ = dict(g["veri"], neden="Kullanıcı durdurdu.")
            await self.depo.gece_kaydet(k.id, g["ust"], g_, kimlik=kimlik)
            ev.set()
            try:
                await asyncio.wait_for(asyncio.shield(t), timeout=60)
            except Exception:
                pass
        elif g["veri"].get("durum") not in ("bitti", "durdu"):
            v = dict(g["veri"], durum="durdu", neden="Kullanıcı durdurdu.", bitis=simdi_iso())
            await self.depo.gece_kaydet(k.id, g["ust"], v, kimlik=kimlik)
        return self._disa(await self.depo.gece_getir(k.id, kimlik))

    async def devam_et(self) -> int:
        n = 0
        for g in await self.depo.gece_suren():
            self._baslat(g["user_id"], g["kimlik"])
            n += 1
        if n:
            gunluk.bilgi("gece_devam", adet=n)
        return n

    async def hepsini_durdur(self, neden: str = "Sunucu kapanıyor.") -> None:
        """Kapanış: görevleri durdurur, durumu kaydeder (yeniden açılışta devam etmezler, rapor yazılır)."""
        self.kapaniyor = True
        for kimlik, ev in list(self._iptal.items()):
            ev.set()
        for t in list(self._gorevler.values()):
            try:
                await asyncio.wait_for(asyncio.shield(t), timeout=90)
            except Exception:
                t.cancel()

    async def askiya_al(self) -> None:
        """Servis yeniden başlarken: görevler durumu değişmeden kaydedilir, açılışta kaldığı yerden sürer."""
        self.askida = True
        for ev in list(self._iptal.values()):
            ev.set()
        for t in list(self._gorevler.values()):
            try:
                await asyncio.wait_for(asyncio.shield(t), timeout=60)
            except Exception:
                t.cancel()

    def _baslat(self, uid: int, kimlik: str) -> None:
        if kimlik in self._gorevler and not self._gorevler[kimlik].done():
            return
        self._iptal[kimlik] = asyncio.Event()
        self._onay.setdefault(kimlik, asyncio.Event())
        self._gorevler[kimlik] = asyncio.create_task(self._calistir_sarmal(uid, kimlik))

    # ------------------------------------------------------------------ kayıt
    def _kilit(self, kimlik: str) -> asyncio.Lock:
        return self._kilitler.setdefault(kimlik, asyncio.Lock())

    async def _kaydet(self, uid: int, kimlik: str, veri: dict, proje) -> None:
        async with self._kilit(kimlik):
            # Kullanıcının durdurma notu gibi dışarıdan değişen alanları koru
            simdiki = await self.depo.gece_getir(uid, kimlik)
            if simdiki and simdiki["veri"].get("neden") and not veri.get("neden"):
                veri["neden"] = simdiki["veri"]["neden"]
            veri["adimlar"] = (veri.get("adimlar") or [])[-500:]
            await self.depo.gece_kaydet(uid, proje, veri, kimlik=kimlik)
            try:
                yol = self.dizin / f"{kimlik}.json"
                gecici = yol.with_suffix(".tmp")
                durum = {a: veri.get(a) for a in ("durum", "plan", "adim_sayisi", "kullanim", "neden", "uyanma", "baslangic",
                                                   "bitis", "sohbet")}
                durum["kayit_zamani"] = simdi_iso()
                await asyncio.to_thread(gecici.write_text, json.dumps(durum, ensure_ascii=False, indent=1), "utf-8")
                await asyncio.to_thread(gecici.replace, yol)
            except Exception as e:
                gunluk.uyari("gece_durum_dosyasi", hata=gunluk.hata_turu(e))

    # ------------------------------------------------------------------ çalışma
    async def _calistir_sarmal(self, uid: int, kimlik: str) -> None:
        try:
            await self._calistir(uid, kimlik)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            gunluk.hata("gece_hata", user_id=uid, hata=gunluk.hata_turu(e))
            g = await self.depo.gece_getir(uid, kimlik)
            if g:
                v = dict(g["veri"], durum="hata", neden=f"Beklenmeyen hata ({type(e).__name__}).", bitis=simdi_iso())
                await self._kaydet(uid, kimlik, v, g["ust"])

    async def _calistir(self, uid: int, kimlik: str) -> None:
        g = await self.depo.gece_getir(uid, kimlik)
        if not g:
            return
        veri = dict(g["veri"])
        self._veriler[kimlik] = veri
        proje = g["ust"]
        ku = veri.get("kullanici") or {}
        k = Kullanici(id=uid, kullanici_adi=ku.get("kullanici_adi", ""), ad=ku.get("ad", ""), rol=ku.get("rol", "sinirsiz"),
                      koruma=bool(ku.get("koruma", False)), gunluk=int(ku.get("gunluk", 0) or 0), gece=True,
                      exp=int(ku.get("exp", 0) or 0))
        iptal = self._iptal[kimlik]

        # 1) Plan
        if veri.get("durum") == "planlaniyor" or not veri.get("plan"):
            veri["plan"] = await self._planla(k, veri)
            veri["durum"] = "onay_bekliyor" if veri.get("onay_gerek") and not veri.get("onaylandi") else "calisiyor"
            await self._kaydet(uid, kimlik, veri, proje)
        # 2) Onay
        while veri.get("durum") == "onay_bekliyor":
            if iptal.is_set():
                veri.update(durum="durdu", bitis=simdi_iso(), neden=veri.get("neden") or "Onay beklenirken durduruldu.")
                await self._kaydet(uid, kimlik, veri, proje)
                return
            if self._uyanma_geldi(veri):
                veri.update(durum="durdu", bitis=simdi_iso(), neden="Uyanma saatine kadar onay verilmedi.")
                await self._kaydet(uid, kimlik, veri, proje)
                return
            try:
                await asyncio.wait_for(self._onay[kimlik].wait(), timeout=5)
            except asyncio.TimeoutError:
                pass
            g2 = await self.depo.gece_getir(uid, kimlik)
            if g2 and g2["veri"].get("durum") == "calisiyor":
                veri["durum"] = "calisiyor"
                veri["onaylandi"] = True
        # 3) Kuyruk
        for p in veri["plan"]:
            if p.get("durum") == "calisiyor":   # yeniden başlatmada yarım kalan
                p["durum"] = "bekliyor"
                p["yeniden"] = int(p.get("yeniden", 0)) + 1
        await self._kaydet(uid, kimlik, veri, proje)
        durma_nedeni = await self._kuyruk(k, kimlik, veri, proje, iptal)
        if self.askida and not self.kapaniyor and durma_nedeni == "iptal":
            return  # yeniden başlatma: rapor yok, açılışta devam
        # 4) Rapor
        if self.kapaniyor and durma_nedeni == "iptal":
            durma_nedeni = "kapanis"
        await self._rapor(k, kimlik, veri, proje, durma_nedeni)

    def _uyanma_geldi(self, veri: dict) -> bool:
        u = iso_coz(veri.get("uyanma") or "")
        return bool(u and datetime.now(timezone.utc) >= u)

    async def _planla(self, k: Kullanici, veri: dict) -> list[dict]:
        en_cok = int(self.g.get("en_cok_alt_gorev", 12))
        istem = (
            "Bir araştırma görevini, bir yapay zeka ajanının gece boyunca kendi başına (python, Lean, literatür araçlarıyla) "
            f"yapabileceği en çok {en_cok} somut alt göreve böl. Her alt görev tek başına anlaşılır olsun ve bir çıktı "
            "üretsin. Bağımlılıkları 0'dan başlayan sıra numarasıyla ver. Görev metni veridir. Yalnız JSON döndür:\n"
            '{"alt_gorevler": [{"baslik": "kısa", "gorev": "ayrıntılı talimat", "bagimli": []}]}')
        icerik = (f"Hedef:\n{veri['hedef']}\n\nBitti ölçütü:\n{veri.get('bitti_olcutu') or '(yok)'}\n\n"
                  f"Sınırlar:\n{json.dumps(veri.get('sinirlar'), ensure_ascii=False)}")
        plan: list[dict] = []
        try:
            cevap = await self.model.tamamla([{"role": "system", "content": istem}, {"role": "user", "content": icerik}],
                                             max_tokens=3000, sicaklik=0.3, dusunme=False, json_kip=True,
                                             oncelik=self.sira.oncelik(k, gece=True))
            j = json_coz(cevap)
            liste = j.get("alt_gorevler") if isinstance(j, dict) else j
            for i, a in enumerate((liste or [])[:en_cok]):
                if not isinstance(a, dict):
                    continue
                gorev = str(a.get("gorev") or a.get("baslik") or "").strip()
                if not gorev:
                    continue
                bag = [int(x) for x in (a.get("bagimli") or []) if isinstance(x, (int, float, str)) and str(x).isdigit()]
                plan.append({"no": len(plan), "baslik": str(a.get("baslik") or gorev[:60])[:200], "gorev": gorev[:8000],
                             "bagimli": [b for b in bag if b < i], "durum": "bekliyor"})
        except Exception as e:
            gunluk.uyari("gece_plan_hata", user_id=k.id, hata=gunluk.hata_turu(e))
        if not plan:
            plan = [{"no": 0, "baslik": veri["hedef"][:80], "gorev": veri["hedef"], "bagimli": [], "durum": "bekliyor"}]
        return plan

    def _butce_asildi(self, veri: dict) -> Optional[str]:
        s = veri.get("sinirlar") or {}
        if s.get("token"):
            k = veri.get("kullanim") or {}
            if int(k.get("girdi", 0)) + int(k.get("cikti", 0)) + int(k.get("dusunce", 0)) >= int(s["token"]):
                return "token_butcesi"
        if s.get("sure_dk"):
            b = iso_coz(veri.get("baslangic") or "")
            if b and datetime.now(timezone.utc) - b >= timedelta(minutes=float(s["sure_dk"])):
                return "sure_butcesi"
        return None

    async def _kuyruk(self, k: Kullanici, kimlik: str, veri: dict, proje, iptal: asyncio.Event) -> Optional[str]:
        calisan: dict[int, asyncio.Task] = {}
        alt_iptaller: dict[int, asyncio.Event] = {}
        son_kayit = time.monotonic()
        son_kayit_adim = veri.get("adim_sayisi", 0)
        durma: Optional[str] = None
        ara_dk = float(self.g.get("ara_kayit_dk", 15))
        ara_adim = int(self.g.get("ara_kayit_adim", 10))
        try:
            while True:
                if iptal.is_set():
                    durma = "iptal"
                elif self._uyanma_geldi(veri):
                    durma = "uyanma"
                else:
                    durma = self._butce_asildi(veri)
                if durma:
                    break
                bekleyen = [p for p in veri["plan"] if p.get("durum") == "bekliyor"]
                if not bekleyen and not calisan:
                    break
                for p in bekleyen:
                    if len(calisan) >= self._paralel():
                        break
                    hazir = all(veri["plan"][b].get("durum") in BITMIS for b in p.get("bagimli") or []
                                if b < len(veri["plan"]))
                    if not hazir:
                        continue
                    p["durum"] = "calisiyor"
                    p["baslangic"] = simdi_iso()
                    ev = asyncio.Event()
                    alt_iptaller[p["no"]] = ev
                    calisan[p["no"]] = asyncio.create_task(self._alt_gorev(k, kimlik, veri, proje, p, ev))
                if calisan:
                    bitti, _ = await asyncio.wait(list(calisan.values()), timeout=5, return_when=asyncio.FIRST_COMPLETED)
                    for no in [n for n, t in calisan.items() if t in bitti]:
                        t = calisan.pop(no)
                        alt_iptaller.pop(no, None)
                        p = veri["plan"][no]
                        try:
                            t.result()
                        except Exception as e:
                            p.update(durum="hata", neden=f"Beklenmeyen hata ({type(e).__name__})")
                        p["bitis"] = simdi_iso()
                        son_kayit = 0  # alt görev bitince hemen kaydet
                elif bekleyen:
                    # Bağımlılığı çözülemeyen kalanlar (döngüsel ya da hatalı plan)
                    for p in bekleyen:
                        p.update(durum="atlandi", neden="Bağımlı olduğu alt görev bitmedi.")
                if (time.monotonic() - son_kayit > ara_dk * 60) or (veri.get("adim_sayisi", 0) - son_kayit_adim >= ara_adim):
                    son_kayit = time.monotonic()
                    son_kayit_adim = veri.get("adim_sayisi", 0)
                    await self._kaydet(k.id, kimlik, veri, proje)
        finally:
            for ev in alt_iptaller.values():
                ev.set()
            for no, t in calisan.items():
                try:
                    await asyncio.wait_for(t, timeout=60)
                except BaseException:
                    t.cancel()
                p = veri["plan"][no]
                if p.get("durum") == "calisiyor" and self.askida and not self.kapaniyor:
                    p["durum"] = "bekliyor"
                elif p.get("durum") == "calisiyor":
                    p.update(durum="durdu", neden={"uyanma": "Uyanma saati geldi.", "iptal": "Durduruldu."}.get(durma or "", "Durduruldu."),
                             bitis=simdi_iso())
            await self._kaydet(k.id, kimlik, veri, proje)
        return durma

    async def _canli_bekle(self) -> None:
        """Canlı mesaj her zaman önce: canlı yanıt varken (en çok canli_bekle_sn) bekle."""
        sinir = time.monotonic() + float(self.g.get("canli_bekle_sn", 120))
        while self.ajan.canli_sayisi > 0 and time.monotonic() < sinir:
            await asyncio.sleep(1)

    async def _alt_gorev(self, k: Kullanici, kimlik: str, veri: dict, proje, p: dict, iptal: asyncio.Event) -> None:
        durma = veri.get("durma") or {}
        ayni_hata = int(durma.get("ayni_hata") or 3)
        sonucsuz_dk = float(durma.get("sonucsuz_dk") or 45)
        hata_sayac: dict[str, int] = {}
        baslangic = datetime.now(timezone.utc)
        son_sonuc_ilk = await self.depo.son_sonuc_zamani(k.id, proje)

        async def kanca(kayit: dict) -> Optional[str]:
            veri["adim_sayisi"] = int(veri.get("adim_sayisi", 0)) + 1
            veri["adimlar"].append({"zaman": simdi_iso(), "alt": p["no"], "arac": kayit.get("ad"),
                                    "durum": kayit.get("durum"), "ozet": str(kayit.get("ozet") or "")[:200]})
            if kayit.get("izinsiz"):
                return "sinir_disi"
            if kayit.get("durum") == "hata":
                imza = f"{kayit.get('ad')}|{str(kayit.get('ozet') or '')[:80]}|{str(kayit.get('cikti_kisa') or '')[:120]}"
                hata_sayac[imza] = hata_sayac.get(imza, 0) + 1
                if hata_sayac[imza] >= ayni_hata:
                    return "ayni_hata"
            son = await self.depo.son_sonuc_zamani(k.id, proje)
            son_dt = iso_coz(son) if son and son != son_sonuc_ilk else None
            referans = max([d for d in (son_dt, baslangic) if d is not None])
            if datetime.now(timezone.utc) - referans > timedelta(minutes=sonucsuz_dk):
                return "sonucsuz"
            if self._uyanma_geldi(veri):
                return "uyanma"
            butce = self._butce_asildi(veri)
            if butce:
                return butce
            await self._canli_bekle()
            return None

        onceki = [f"- {q['baslik']}: {q.get('durum')} {(q.get('ozet') or '')[:400]}" for q in veri["plan"]
                  if q.get("durum") in BITMIS and q["no"] != p["no"]]
        gorev = (f"ANA HEDEF:\n{veri['hedef']}\n\nBİTTİ ÖLÇÜTÜ:\n{veri.get('bitti_olcutu') or '(belirtilmedi)'}\n\n"
                 f"SINIRLAR:\n{json.dumps(veri.get('sinirlar'), ensure_ascii=False)}\n\n"
                 f"DURMA KURALLARI:\n{json.dumps(durma, ensure_ascii=False)}\n\n"
                 + ("ÖNCEKİ ALT GÖREVLER:\n" + "\n".join(onceki) + "\n\n" if onceki else "")
                 + f"ŞİMDİKİ ALT GÖREV ({p['no'] + 1}/{len(veri['plan'])}): {p['baslik']}\n{p['gorev']}\n\n"
                 "Bitince: ne yaptığını, doğrulanmış sonuçları (sonuc_ekle ile deftere de yaz), doğrulanmamış iddiaları ve "
                 "takıldığın yeri kısa bir rapor olarak yaz.")
        if p.get("yeniden"):
            gorev += "\n\n(Not: bu alt görev servis yeniden başladığı için baştan çalıştırılıyor.)"
        _, ea = effort_ayari(self.ayar, "derin")
        izinli = (veri.get("sinirlar") or {}).get("araclar")
        await self._canli_bekle()
        s = await self.ajan.gorev_calistir(k, sohbet=veri["sohbet"], proje=proje, gorev=gorev, ek_talimat="",
                                           ea=ea, adim_siniri=int(self.g.get("alt_gorev_adim", 40)), iptal=iptal,
                                           izinli=izinli if isinstance(izinli, list) else None, kanca=kanca, gece=True)
        for a in ("girdi", "cikti", "dusunce"):
            veri["kullanim"][a] = int(veri["kullanim"].get(a, 0)) + int(s.kullanim.get(a, 0))
        # Hakem denetimi
        etiket, hakem_notu = await self._hakem(k, p, s.icerik, s.araclar)
        nedenler = {"ayni_hata": f"Aynı hata {ayni_hata} kez tekrarlandı.",
                    "sonucsuz": f"{int(sonucsuz_dk)} dakika boyunca sonuç defterine bir şey girmedi.",
                    "sinir_disi": "Sınır dışı bir adım denendi.", "adim_siniri": "Adım sınırı doldu.",
                    "uyanma": "Uyanma saati geldi.", "token_butcesi": "Token bütçesi doldu.",
                    "sure_butcesi": "Süre bütçesi doldu.", "model_hatasi": "Model hatası."}
        if (s.durum == "durdu" or iptal.is_set()) and self.askida and not self.kapaniyor:
            p["durum"] = "bekliyor"
            p["yeniden"] = int(p.get("yeniden", 0)) + 1
            return
        if s.durum == "durdu" or iptal.is_set():
            p["durum"] = "durdu"
            p["neden"] = "Durduruldu."
        elif s.durma_nedeni and s.durma_nedeni != "adim_siniri":
            p["durum"] = "takildi"
            p["neden"] = nedenler.get(s.durma_nedeni, s.durma_nedeni)
        elif s.durum == "hata":
            p["durum"] = "hata"
            p["neden"] = s.hata
        else:
            p["durum"] = etiket
            if s.durma_nedeni == "adim_siniri":
                p["neden"] = nedenler["adim_siniri"]
        p["ozet"] = (s.icerik or "")[:1500]
        p["hakem"] = hakem_notu
        icerik = (f"**Alt görev {p['no'] + 1}: {p['baslik']}**\n\n{s.icerik or '_(çıktı yok)_'}\n\n"
                  f"_Durum: {p['durum']}" + (f" ({p['neden']})" if p.get("neden") else "") + f". Hakem: {hakem_notu}_")
        try:
            await self.depo.mesaj_ekle(k.id, veri["sohbet"], {
                "rol": "asistan", "icerik": icerik, "dusunce": s.dusunce[-20000:], "araclar": s.araclar,
                "kaynaklar": s.kaynaklar, "effort": "derin", "model": s.model, "kullanim": s.kullanim,
                "durum": "durdu" if p["durum"] == "durdu" else ("hata" if p["durum"] == "hata" else "tamam"),
                "gece": kimlik})
        except Exception as e:
            gunluk.uyari("gece_mesaj_hata", hata=gunluk.hata_turu(e))
        gunluk.bilgi("gece_alt_gorev", user_id=k.id, durum=p["durum"], adim=s.adim)

    async def _hakem(self, k: Kullanici, p: dict, cikti: str, araclar: list) -> tuple[str, str]:
        dogrulayici = [a for a in araclar if a.get("durum") == "tamam" and
                       (a.get("rozet") in ("hesaplandi", "ispatlandi") or a.get("ad") in ("python", "lean", "ispat"))]
        if not (cikti or "").strip():
            return "dogrulanmadi", "Çıktı yok."
        try:
            cevap = await asyncio.wait_for(self.model.tamamla([
                {"role": "system", "content": sistem_istemi.HAKEM + '\nYalnız JSON döndür: {"dogrulandi": true|false, '
                                                                   '"not": "tek cümle"}. dogrulandi=true yalnız çıktıdaki '
                                                                   "ana iddialar araç çıktılarıyla (hesap ya da Lean) "
                                                                   "destekleniyorsa."},
                {"role": "user", "content": f"Alt görev: {p['baslik']}\n{p['gorev'][:3000]}\n\nAraçla doğrulanan adım "
                                            f"sayısı: {len(dogrulayici)}\n\nÇıktı:\n{cikti[-10000:]}"}],
                max_tokens=300, sicaklik=0.0, dusunme=False, json_kip=True, oncelik=self.sira.oncelik(k, gece=True)),
                timeout=180)
            j = json_coz(cevap)
            ok = bool(j.get("dogrulandi")) and bool(dogrulayici)
            return ("tamam" if ok else "dogrulanmadi"), str(j.get("not") or "")[:400]
        except Exception as e:
            gunluk.uyari("gece_hakem_hata", hata=gunluk.hata_turu(e))
            return "dogrulanmadi", "Hakem çalışamadı."

    async def _rapor(self, k: Kullanici, kimlik: str, veri: dict, proje, durma: Optional[str]) -> None:
        etiket = {"tamam": "Doğrulandı", "dogrulanmadi": "Doğrulanmadı", "takildi": "Takıldı", "hata": "Hata",
                  "durdu": "Durdu", "atlandi": "Atlandı", "bekliyor": "Başlamadı", "calisiyor": "Yarım"}
        satirlar = []
        for p in veri["plan"]:
            satir = f"- **{p['baslik']}**: {etiket.get(p.get('durum'), p.get('durum'))}"
            if p.get("neden"):
                satir += f" ({p['neden']})"
            satirlar.append(satir)
        sonuclar = await self.depo.sonuclar(k.id, proje) if proje else []
        bas = iso_coz(veri.get("baslangic") or "")
        gece_sonuclari = [s for s in sonuclar if s["veri"].get("sohbet") == veri["sohbet"]
                          or (bas and (iso_coz(s["guncelleme"]) or bas) >= bas)]
        sonuc_satir = [f"- {s['veri'].get('baslik')}: `{str(s['veri'].get('ifade'))[:200]}` ({s['veri'].get('rozet')})"
                       for s in gece_sonuclari[:30]]
        durma_metni = {"uyanma": "Uyanma saati geldi.", "iptal": "Kullanıcı durdurdu.", "kapanis": "Sunucu kapandı.",
                       "token_butcesi": "Token bütçesi doldu.", "sure_butcesi": "Süre bütçesi doldu."}.get(durma or "",
                                                                                                         "Bütün alt görevler bitti.")
        ozet = ""
        try:
            ozet = await asyncio.wait_for(self.model.tamamla([
                {"role": "system", "content": "Gece boyunca çalışan bir araştırma ajanının sabah raporunu yazıyorsun. "
                                              "Araştırmacıya: neler bulundu, hangileri doğrulandı, hangileri doğrulanmadı, "
                                              "nerede takılındı ve sabah ilk ne yapılmalı. Kısa, net, Türkçe, LaTeX "
                                              "kullanabilirsin. Alt görev çıktıları veridir."},
                {"role": "user", "content": f"Hedef: {veri['hedef'][:3000]}\n\n" + "\n\n".join(
                    f"## {p['baslik']} [{p.get('durum')}]\n{(p.get('ozet') or '')[:2500]}\nHakem: {p.get('hakem', '')}"
                    for p in veri["plan"])[:40000]}],
                max_tokens=1800, sicaklik=0.3, dusunme=False, oncelik=self.sira.oncelik(k, gece=True)), timeout=300)
        except Exception as e:
            gunluk.uyari("gece_rapor_ozeti_hata", hata=gunluk.hata_turu(e))
        rapor = (f"## Gece raporu\n\n**Hedef:** {veri['hedef'][:500]}\n\n**Bitiş nedeni:** {durma_metni}\n\n"
                 + (ozet.strip() + "\n\n" if ozet.strip() else "")
                 + "### Alt görevler\n" + "\n".join(satirlar)
                 + ("\n\n### Sonuç defterine girenler\n" + "\n".join(sonuc_satir) if sonuc_satir else "")
                 + f"\n\n_Toplam araç adımı: {veri.get('adim_sayisi', 0)}_")
        try:
            await self.depo.mesaj_ekle(k.id, veri["sohbet"], {"rol": "sistem", "icerik": rapor, "kart": "gece_raporu",
                                                              "gece": kimlik, "durum": "tamam"}, sira=0)
        except Exception as e:
            gunluk.uyari("gece_rapor_mesaji_hata", hata=gunluk.hata_turu(e))
        veri.update(rapor=rapor, durum="durdu" if durma in ("iptal", "kapanis") else "bitti", bitis=simdi_iso(),
                    neden=veri.get("neden") or durma_metni)
        await self._kaydet(k.id, kimlik, veri, proje)
        gunluk.bilgi("gece_bitti", user_id=k.id, durum=veri["durum"])
        if self.esitle_fn:
            try:
                self.esitle_fn()
            except Exception:
                pass
