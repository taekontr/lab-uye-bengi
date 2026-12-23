"""OpenAI uyumlu model istemcisi (vLLM, NVIDIA ya da herhangi bir uyumlu uç).

- Akış: delta.reasoning_content (vLLM --reasoning-parser) ya da içerikte <think>...</think> (iki yol da ayrılır).
- Yerleşik araç çağırma: akıştaki tool_calls parçaları index'e göre birleştirilir.
- Qwen3 düşünme aç/kapa: chat_template_kwargs.enable_thinking; reasoning_effort; vLLM "priority".
- Bağlantı hatasında 3 kez artan bekleme; ana model düşerse yedek modele geçiş.
- Düşünme bütçesi istemci tarafında uygulanır: bütçe dolunca akış kesilir, düşünce notu verilerek düşünmesiz devam edilir.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, AsyncIterator, Optional

import httpx

from . import gunluk

TOKEN_KARAKTER = 3.5
YEDEK_NOTU = "Laboratuvar modeli geçici olarak yedekte"


class ModelHatasi(Exception):
    def __init__(self, kod: str, mesaj: str, durum: int = 0):
        super().__init__(mesaj)
        self.kod = kod
        self.mesaj = mesaj
        self.durum = durum


class _Gecici(Exception):
    """Yeniden denenebilir hata (bağlantı, 5xx, ilk parçadan önce kopma)."""


def token_tahmin(metin: str) -> int:
    return int(len(metin or "") / TOKEN_KARAKTER) + 1


def json_coz(metin: str) -> Any:
    """Model cevabından ilk JSON nesnesini ya da dizisini çıkarır. Bulamazsa ValueError."""
    metin = (metin or "").strip()
    metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", metin)
    try:
        return json.loads(metin)
    except Exception:
        pass
    for ac, kapa in (("{", "}"), ("[", "]")):
        bas = metin.find(ac)
        while bas != -1:
            derinlik, tirnak, kacis = 0, False, False
            for i in range(bas, len(metin)):
                c = metin[i]
                if tirnak:
                    if kacis:
                        kacis = False
                    elif c == "\\":
                        kacis = True
                    elif c == '"':
                        tirnak = False
                    continue
                if c == '"':
                    tirnak = True
                elif c == ac:
                    derinlik += 1
                elif c == kapa:
                    derinlik -= 1
                    if derinlik == 0:
                        try:
                            return json.loads(metin[bas:i + 1])
                        except Exception:
                            break
            bas = metin.find(ac, bas + 1)
    raise ValueError("JSON bulunamadı")


class DusunceAyirici:
    """İçerikteki <think>...</think> bloklarını düşünce olarak ayırır; parçalara bölünmüş etiketleri tutar."""
    AC, KAPA = "<think>", "</think>"

    def __init__(self) -> None:
        self.icinde = False
        self.tampon = ""

    def besle(self, parca: str) -> list[tuple[str, str]]:
        self.tampon += parca
        cikti: list[tuple[str, str]] = []
        while self.tampon:
            etiket = self.KAPA if self.icinde else self.AC
            i = self.tampon.find(etiket)
            if i >= 0:
                if i:
                    cikti.append(("dusunce" if self.icinde else "metin", self.tampon[:i]))
                self.tampon = self.tampon[i + len(etiket):]
                self.icinde = not self.icinde
                continue
            # Sonda etiketin başı olabilecek kısmı tut.
            tut = 0
            for n in range(min(len(etiket) - 1, len(self.tampon)), 0, -1):
                if etiket.startswith(self.tampon[-n:]):
                    tut = n
                    break
            gonder = self.tampon[:len(self.tampon) - tut]
            if gonder:
                cikti.append(("dusunce" if self.icinde else "metin", gonder))
            self.tampon = self.tampon[len(self.tampon) - tut:]
            break
        return cikti

    def bitir(self) -> list[tuple[str, str]]:
        if not self.tampon:
            return []
        c = [("dusunce" if self.icinde else "metin", self.tampon)]
        self.tampon = ""
        return c


class ModelIstemcisi:
    def __init__(self, ayar: dict, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.ayar = ayar
        zaman = httpx.Timeout(float(ayar.get("model_zaman_asimi_sn", 600)), connect=float(ayar.get("model_baglanti_sn", 10)))
        self._http = httpx.AsyncClient(timeout=zaman, transport=transport,
                                       limits=httpx.Limits(max_connections=200, max_keepalive_connections=50))
        self.tok_sn: float = 0.0
        self.calisan = 0
        self._yedek_bitis = 0.0
        self._oncelik_yok: set[str] = set()
        self._hazir_onbellek: dict[str, tuple[float, bool]] = {}
        self.son_hata: Optional[str] = None
        self.baglam_ust: Optional[int] = None
        try:   # kurulumun planladığı gerçek sunucu bağlamı (vLLM max_model_len ya da llama.cpp yuva bağlamı)
            sb = int(((self.ayar.get("modeller") or {}).get("ana") or {}).get("sunucu_baglam") or 0)
            self.baglam_ust = sb if sb >= 4096 else None
        except (TypeError, ValueError):
            pass

    async def kapat(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ yardımcılar
    def uc(self, model: str) -> dict:
        m = (self.ayar.get("modeller") or {}).get(model)
        if not m or not m.get("url"):
            raise ModelHatasi("model_yok", f"'{model}' modeli ayarlı değil.")
        return m

    def yedek_var(self) -> bool:
        y = self.ayar.get("yedek_model") or {}
        return bool(y.get("url") and y.get("ad"))

    @property
    def yedekte(self) -> bool:
        return time.monotonic() < self._yedek_bitis or self._gozcu_yedek()

    def _gozcu_yedek(self) -> bool:
        """Gözcü ana modelin 3 dakikadır cevap vermediğini durum/yedek.json'a yazar (kurulum/gozcu.py)."""
        z = time.monotonic()
        onb = getattr(self, "_gozcu_onbellek", (0.0, False))
        if z - onb[0] < 10:
            return onb[1]
        deger = False
        try:
            yol = Path(self.ayar.get("durum_dizini") or "/opt/bengi-lab/durum") / "yedek.json"
            if yol.is_file():
                j = json.loads(yol.read_text(encoding="utf-8"))
                deger = bool(j.get("yedek")) and (time.time() - float(j.get("zaman") or 0)) < 3600
        except Exception:
            deger = False
        self._gozcu_onbellek = (z, deger and self.yedek_var())
        return self._gozcu_onbellek[1]

    def ana_ad(self) -> str:
        if self.yedekte:
            return (self.ayar.get("yedek_model") or {}).get("ad", "yedek")
        return (self.ayar.get("modeller", {}).get("ana") or {}).get("ad", "lab-ana")

    def baglam_siniri(self, oncelikli: bool = False) -> int:
        a = self.ayar.get("modeller", {}).get("ana") or {}
        if oncelikli and a.get("baglam_oncelikli"):
            n = int(a["baglam_oncelikli"])
        else:
            n = int(a.get("baglam") or 131072)
        if self.baglam_ust:
            n = min(n, self.baglam_ust)   # sunucunun bildirdiği gerçek sınır (max_model_len)
        return n

    async def hazir(self, model: str = "ana", tazele: bool = False) -> bool:
        try:
            m = self.uc(model)
        except ModelHatasi:
            return False
        z = time.monotonic()
        onb = self._hazir_onbellek.get(model)
        if onb and not tazele and z - onb[0] < 15:
            return onb[1]
        ok = False
        try:
            r = await self._http.get(m["url"].rstrip("/") + "/models", headers=self._basliklar(m), timeout=5)
            ok = r.status_code == 200
        except Exception:
            ok = False
        self._hazir_onbellek[model] = (z, ok)
        return ok

    async def metrikler(self, model: str = "ana") -> dict:
        """vLLM /metrics: bekleyen ve çalışan istek sayısı (yoksa boş)."""
        try:
            m = self.uc(model)
            kok = re.sub(r"/v1/?$", "", m["url"].rstrip("/"))
            r = await self._http.get(kok + "/metrics", timeout=3)
            if r.status_code != 200:
                return {}
            sonuc = {}
            for satir in r.text.splitlines():
                if satir.startswith("vllm:num_requests_waiting"):
                    sonuc["bekleyen"] = int(float(satir.rsplit(" ", 1)[-1]))
                elif satir.startswith("vllm:num_requests_running"):
                    sonuc["calisan"] = int(float(satir.rsplit(" ", 1)[-1]))
            return sonuc
        except Exception:
            return {}

    @staticmethod
    def _basliklar(m: dict) -> dict:
        h = {"Content-Type": "application/json"}
        if m.get("anahtar"):
            h["Authorization"] = f"Bearer {m['anahtar']}"
        return h

    def _govde(self, m: dict, model: str, mesajlar: list[dict], *, yedek: bool, araclar, max_tokens, sicaklik, dusunme,
               reasoning_effort, oncelik, seed, json_kip) -> dict:
        g: dict[str, Any] = {"model": m["ad"], "messages": mesajlar, "stream": True,
                             "stream_options": {"include_usage": True}, "max_tokens": int(max_tokens),
                             "temperature": float(sicaklik)}
        if araclar:
            g["tools"] = araclar
            g["tool_choice"] = "auto"
        if seed is not None:
            g["seed"] = int(seed)
        if json_kip:
            g["response_format"] = {"type": "json_object"}
        if yedek:
            g.update((self.ayar.get("yedek_model") or {}).get("ek") or {})
            if dusunme is False and (self.ayar.get("yedek_model") or {}).get("dusunme_kapat", True):
                g.setdefault("chat_template_kwargs", {"enable_thinking": False})
            return g
        if m.get("dusunme_destek", model == "ana"):
            g["chat_template_kwargs"] = {"enable_thinking": bool(dusunme)}
            if dusunme and reasoning_effort:
                g["reasoning_effort"] = reasoning_effort
        if model not in self._oncelik_yok and m.get("oncelik_destek", True):
            g["priority"] = int(oncelik)
        g.update(m.get("ek") or {})
        return g

    # ------------------------------------------------------------------ akış
    async def akis(self, mesajlar: list[dict], *, model: str = "ana", araclar: Optional[list[dict]] = None,
                   max_tokens: int = 4096, sicaklik: float = 0.6, dusunme: bool = False,
                   reasoning_effort: Optional[str] = None, max_dusunce: int = 0, oncelik: int = 20,
                   seed: Optional[int] = None, json_kip: bool = False,
                   iptal: Optional[asyncio.Event] = None) -> AsyncIterator[dict]:
        """Olaylar: {"tur": "dusunce"|"metin"|"sistem", "metin"} ve en sonda
        {"tur": "son", "arac_cagrilari": [...], "kullanim": {...}, "bitis": str, "model": ad, "tok_sn": float}."""
        dusunce_toplam = 0
        dusunce_parcalar: list[str] = []
        butce_asildi = False
        kullanim_top = {"girdi": 0, "cikti": 0, "dusunce": 0}
        son: dict = {}
        ilk = self._tek_akis(mesajlar, model=model, araclar=araclar, max_tokens=max_tokens + int(max_dusunce or 0),
                             sicaklik=sicaklik, dusunme=dusunme, reasoning_effort=reasoning_effort,
                             oncelik=oncelik, seed=seed, json_kip=json_kip, iptal=iptal)
        try:
            async for o in ilk:
                if o["tur"] == "dusunce":
                    dusunce_toplam += len(o["metin"])
                    dusunce_parcalar.append(o["metin"])
                    yield o
                    if max_dusunce and dusunce_toplam / TOKEN_KARAKTER > max_dusunce:
                        butce_asildi = True
                        break
                elif o["tur"] == "son":
                    son = o
                else:
                    yield o
        finally:
            await ilk.aclose()
        if butce_asildi and not (iptal and iptal.is_set()):
            # Düşünme bütçesi doldu: düşünce notuyla, düşünmesiz devam.
            kullanim_top["dusunce"] += int(dusunce_toplam / TOKEN_KARAKTER)
            notlu = list(mesajlar) + [{"role": "user", "content": (
                "[Laboratuvar notu] Düşünme bütçesi doldu. Buraya kadarki düşünce notların aşağıda. "
                "Bunlara dayanarak şimdi doğrudan devam et: gerekiyorsa araç çağır, gerekmiyorsa cevabı yaz.\n\n"
                "<dusunce_notlari>\n" + "".join(dusunce_parcalar)[-8000:] + "\n</dusunce_notlari>")}]
            ikinci = self._tek_akis(notlu, model=model, araclar=araclar, max_tokens=max_tokens, sicaklik=sicaklik,
                                    dusunme=False, reasoning_effort=None, oncelik=oncelik, seed=seed,
                                    json_kip=json_kip, iptal=iptal)
            try:
                async for o in ikinci:
                    if o["tur"] == "son":
                        son = o
                    else:
                        yield o
            finally:
                await ikinci.aclose()
        if son:
            k = son.get("kullanim") or {}
            for a in kullanim_top:
                k[a] = int(k.get(a, 0)) + kullanim_top[a]
            son["kullanim"] = k
            yield son

    async def _tek_akis(self, mesajlar, *, model, araclar, max_tokens, sicaklik, dusunme, reasoning_effort, oncelik, seed,
                        json_kip, iptal) -> AsyncIterator[dict]:
        yedek = model == "ana" and self.yedekte and self.yedek_var()
        bekleme = [float(x) for x in (self.ayar.get("model_yeniden_bekleme") or [1.0, 2.0, 4.0])]
        deneme = 0
        yedek_bildirildi = False
        while True:
            if iptal and iptal.is_set():
                yield {"tur": "son", "arac_cagrilari": [], "kullanim": {}, "bitis": "iptal", "model": "", "tok_sn": 0.0}
                return
            m = (self.ayar.get("yedek_model") or {}) if yedek else self.uc(model)
            if yedek and not yedek_bildirildi:
                yedek_bildirildi = True
                yield {"tur": "sistem", "metin": YEDEK_NOTU}
            govde = self._govde(m, model, mesajlar, yedek=yedek, araclar=araclar, max_tokens=max_tokens, sicaklik=sicaklik,
                                dusunme=dusunme, reasoning_effort=reasoning_effort, oncelik=oncelik, seed=seed,
                                json_kip=json_kip)
            uretildi = False
            istek = self._istek(m, govde, iptal)
            try:
                try:
                    async for o in istek:
                        uretildi = True
                        yield o
                finally:
                    await istek.aclose()
                if model == "ana" and not yedek:
                    self._yedek_bitis = 0.0
                return
            except _Gecici as e:
                if uretildi:
                    raise ModelHatasi("akis_koptu", "Model bağlantısı cevap ortasında koptu.")
                self.son_hata = str(e)[:200]
                if deneme < len(bekleme):
                    gunluk.uyari("model_yeniden_deneme", model=model, deneme=deneme + 1)
                    try:
                        if iptal:
                            await asyncio.wait_for(iptal.wait(), timeout=bekleme[deneme])
                        else:
                            await asyncio.sleep(bekleme[deneme])
                    except asyncio.TimeoutError:
                        pass
                    deneme += 1
                    continue
                if model == "ana" and not yedek and self.yedek_var():
                    gunluk.hata("model_yedege_gecti", model=model)
                    self._yedek_bitis = time.monotonic() + 60
                    yedek = True
                    deneme = 0
                    continue
                raise ModelHatasi("model_yok", "Model şu an cevap vermiyor. Biraz sonra tekrar dene.", 503)
            except ModelHatasi as e:
                if e.kod == "oncelik_yok" and model not in self._oncelik_yok:
                    self._oncelik_yok.add(model)
                    continue
                raise

    async def _istek(self, m: dict, govde: dict, iptal: Optional[asyncio.Event]) -> AsyncIterator[dict]:
        url = m["url"].rstrip("/") + "/chat/completions"
        ayirici = DusunceAyirici()
        araclar: dict[int, dict] = {}
        kullanim: dict = {}
        bitis = ""
        ilk_zaman: Optional[float] = None
        cikti_karakter = 0
        dusunce_metin: list[str] = []
        self.calisan += 1
        try:
            try:
                async with self._http.stream("POST", url, json=govde, headers=self._basliklar(m)) as r:
                    if r.status_code >= 500 or r.status_code in (408, 429):
                        await r.aread()
                        raise _Gecici(f"http {r.status_code}")
                    if r.status_code >= 400:
                        metin = (await r.aread()).decode("utf-8", "replace")[:2000]
                        if "priority" in metin.lower() and "priority" in govde:
                            raise ModelHatasi("oncelik_yok", "öncelik desteklenmiyor", r.status_code)
                        if re.search(r"context length|context size|maximum context|too long|max_model_len|prompt is too long", metin, re.I):
                            m_ = re.search(r"maximum context length is (\d+)", metin)
                            if m_ and govde.get("model") == (self.ayar.get("modeller", {}).get("ana") or {}).get("ad"):
                                self.baglam_ust = int(m_.group(1))
                            raise ModelHatasi("baglam_asimi", "Bağlam modelin sınırını aştı.", r.status_code)
                        raise ModelHatasi("istek", f"Model isteği reddetti ({r.status_code}).", r.status_code)
                    async for satir in r.aiter_lines():
                        if iptal and iptal.is_set():
                            bitis = "iptal"
                            break
                        if not satir.startswith("data:"):
                            continue
                        veri = satir[5:].strip()
                        if veri == "[DONE]":
                            break
                        try:
                            j = json.loads(veri)
                        except Exception:
                            continue
                        if j.get("usage"):
                            kullanim = j["usage"]
                        for secim in j.get("choices") or []:
                            d = secim.get("delta") or {}
                            rc = d.get("reasoning_content") or d.get("reasoning")
                            if rc:
                                if ilk_zaman is None:
                                    ilk_zaman = time.monotonic()
                                cikti_karakter += len(rc)
                                dusunce_metin.append(rc)
                                yield {"tur": "dusunce", "metin": rc}
                            if d.get("content"):
                                if ilk_zaman is None:
                                    ilk_zaman = time.monotonic()
                                cikti_karakter += len(d["content"])
                                for tur, parca in ayirici.besle(d["content"]):
                                    if tur == "dusunce":
                                        dusunce_metin.append(parca)
                                    yield {"tur": tur, "metin": parca}
                            for tc in d.get("tool_calls") or []:
                                if ilk_zaman is None:
                                    ilk_zaman = time.monotonic()
                                i = int(tc.get("index", 0))
                                a = araclar.setdefault(i, {"id": "", "ad": "", "arguments": ""})
                                if tc.get("id"):
                                    a["id"] = tc["id"]
                                f = tc.get("function") or {}
                                if f.get("name"):
                                    a["ad"] += f["name"]
                                if f.get("arguments"):
                                    a["arguments"] += f["arguments"]
                                    cikti_karakter += len(f["arguments"])
                            if secim.get("finish_reason"):
                                bitis = secim["finish_reason"]
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError, httpx.ReadError,
                    httpx.WriteError, httpx.PoolTimeout, httpx.ReadTimeout) as e:
                raise _Gecici(type(e).__name__)
            for tur, parca in ayirici.bitir():
                if tur == "dusunce":
                    dusunce_metin.append(parca)
                yield {"tur": tur, "metin": parca}
        finally:
            self.calisan -= 1
        cagrilar = []
        for i in sorted(araclar):
            a = araclar[i]
            if not a["ad"]:
                continue
            cagrilar.append({"id": a["id"] or f"cagri_{i}_{int(time.time() * 1000)}", "ad": a["ad"].strip(),
                             "arguments": a["arguments"]})
        cikti_tok = int(kullanim.get("completion_tokens") or cikti_karakter / TOKEN_KARAKTER)
        tok_sn = 0.0
        if ilk_zaman is not None:
            sure = max(time.monotonic() - ilk_zaman, 1e-3)
            if cikti_tok > 8:
                tok_sn = cikti_tok / sure
                self.tok_sn = tok_sn if self.tok_sn == 0 else 0.8 * self.tok_sn + 0.2 * tok_sn
        rt = 0
        det = kullanim.get("completion_tokens_details") or {}
        if det.get("reasoning_tokens"):
            rt = int(det["reasoning_tokens"])
        else:
            rt = int(len("".join(dusunce_metin)) / TOKEN_KARAKTER)
        yield {"tur": "son", "arac_cagrilari": cagrilar,
               "kullanim": {"girdi": int(kullanim.get("prompt_tokens") or 0), "cikti": cikti_tok, "dusunce": rt},
               "bitis": bitis or "stop", "model": govde.get("model", ""), "tok_sn": round(tok_sn, 1)}

    # ------------------------------------------------------------------ tamamla (temel.ModelIstemcisi)
    async def tamamla(self, mesajlar: list[dict], *, model: str = "ana", max_tokens: int = 2048,
                      sicaklik: float = 0.6, dusunme: bool = False, oncelik: int = 20,
                      json_kip: bool = False, seed: Optional[int] = None,
                      iptal: Optional[asyncio.Event] = None, reasoning_effort: Optional[str] = None) -> str:
        parcalar: list[str] = []
        async for o in self.akis(mesajlar, model=model, max_tokens=max_tokens, sicaklik=sicaklik, dusunme=dusunme,
                                 reasoning_effort=reasoning_effort, oncelik=oncelik, seed=seed, json_kip=json_kip,
                                 iptal=iptal):
            if o["tur"] == "metin":
                parcalar.append(o["metin"])
        return "".join(parcalar).strip()
