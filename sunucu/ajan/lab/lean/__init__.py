"""Lean 4 + Mathlib denetimi (leanprover-community/repl ile).

Arka uçlar:
- "docker": imaj ayar.lean.imaj (bengi-lab-lean), istenince `docker run -i --network none` ile açılır, REPL ile JSON
  komutlarıyla konuşur. İlk açılışta `import Mathlib` bir kez yüklenir (ortam 0); sonraki her denetim o ortamdan başlar.
- "yerel": ayar.lean.komut (ör. ["lake", "env", "/opt/repl/.lake/build/bin/repl"]) ve ayar.lean.dizin ile yerel süreç.
- "yok": Lean kapalı; kurucu hata atar ve çekirdek lean/ispat araçlarını listeden düşürür.

REPL protokolü: her komut tek bir JSON nesnesi + boş satır; cevap tek bir JSON nesnesi + boş satır.
Boşta `bos_kapat_sn` (10 dk) kalınca süreç kapanır; zaman aşımında süreç öldürülür (REPL'in kesme komutu yok).
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import time
import uuid
from typing import Optional

from .. import gunluk

STANDART_AKSIYOMLAR = {"propext", "Classical.choice", "Quot.sound"}
IZINLI_IMPORT = re.compile(r"^(Mathlib|Batteries|Aesop|Qq|ProofWidgets|Plausible|Std|Lean|Init|ImportGraph|LeanSearchClient)"
                           r"(\.|$)")
BASLIK = "import Mathlib"


class LeanHatasi(Exception):
    pass


def kodu_hazirla(kod: str) -> tuple[str, list[str]]:
    """import satırlarını (satır numaraları bozulmasın diye) boş satıra çevirir. Desteklenmeyen import → hata listesi."""
    satirlar = kod.replace("\r\n", "\n").split("\n")
    hatalar = []
    bitti = False
    for i, s in enumerate(satirlar):
        t = s.strip()
        if not bitti and (t == "" or t.startswith("--")):
            continue
        if not bitti and t.startswith("import "):
            for mod in t[len("import "):].split():
                if not IZINLI_IMPORT.match(mod):
                    hatalar.append(f"satır {i + 1}: '{mod}' içe aktarılamaz; yalnız Mathlib ve bağımlılıkları yüklü.")
            satirlar[i] = ""
            continue
        bitti = True
    return "\n".join(satirlar), hatalar


def bildirilen_adlar(kod: str) -> list[str]:
    adlar = []
    for m in re.finditer(r"^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+|noncomputable\s+)*"
                         r"(?:theorem|lemma)\s+([^\s:(\[{]+)", kod, re.M):
        adlar.append(m.group(1))
    return adlar


def _konum(m: dict) -> str:
    p = m.get("pos") or {}
    return f"satır {p.get('line', '?')}:{p.get('column', '?')}"


def cevabi_coz(cevap: dict) -> dict:
    hatalar, hedefler, bilgi = [], [], []
    sorry = False
    for m in cevap.get("messages") or []:
        veri = str(m.get("data") or "")
        sev = m.get("severity")
        if sev == "error":
            hatalar.append(f"{_konum(m)}: {veri}")
            if "unsolved goals" in veri:
                hedefler.append(veri.split("unsolved goals", 1)[1].strip())
        elif sev == "warning":
            if "declaration uses 'sorry'" in veri or "declaration uses `sorry`" in veri:
                sorry = True
            bilgi.append(f"{_konum(m)}: uyarı: {veri}")
        else:
            bilgi.append(f"{_konum(m)}: {veri}")
    for s in cevap.get("sorries") or []:
        sorry = True
        if s.get("goal"):
            hedefler.append(str(s["goal"]))
    if cevap.get("message") and not cevap.get("messages"):
        # REPL'in kendi hatası (ör. bilinmeyen ortam)
        hatalar.append(str(cevap["message"]))
    return {"hatalar": hatalar, "hedefler": hedefler, "bilgi": bilgi, "sorry": sorry}


def aksiyomlari_coz(cevap: dict) -> dict[str, list[str]]:
    sonuc: dict[str, list[str]] = {}
    for m in cevap.get("messages") or []:
        veri = str(m.get("data") or "")
        a = re.match(r"'([^']+)' depends on axioms: \[(.*)\]", veri, re.S)
        if a:
            sonuc[a.group(1)] = [x.strip() for x in a.group(2).split(",") if x.strip()]
        elif re.match(r"'([^']+)' does not depend on any axioms", veri):
            sonuc[re.match(r"'([^']+)'", veri).group(1)] = []
    return sonuc


class LeanIstemcisi:
    def __init__(self, ayar: dict):
        l = dict(ayar.get("lean") or {})
        self.arka = str(l.get("arka") or "docker")
        if self.arka == "yok":
            raise LeanHatasi("Lean kapalı (ayar lean.arka = yok).")
        if self.arka not in ("docker", "yerel"):
            raise LeanHatasi(f"Bilinmeyen Lean arka ucu: {self.arka}")
        self.imaj = str(l.get("imaj") or "bengi-lab-lean")
        self.bos_kapat_sn = int(l.get("bos_kapat_sn") or 600)
        self.acilis_sn = int(l.get("acilis_sn") or 600)
        self.ram_gb = float(l.get("ram_gb") or 8)
        self.cpu = float(l.get("cpu") or 4)
        self.yeniden_komut = int(l.get("yeniden_komut") or 150)
        self.komut = list(l.get("komut") or [])
        self.dizin = l.get("dizin")
        self.docker = shutil.which("docker") or "docker"
        if self.arka == "docker":
            if not shutil.which("docker"):
                raise LeanHatasi("Docker bulunamadı; Lean çalışamaz.")
            try:
                r = subprocess.run([self.docker, "image", "inspect", self.imaj], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=20)
            except Exception as e:
                raise LeanHatasi(f"Docker'a ulaşılamadı: {type(e).__name__}")
            if r.returncode != 0:
                raise LeanHatasi(f"Lean imajı ({self.imaj}) kurulu değil.")
        elif not self.komut:
            raise LeanHatasi("Yerel Lean için ayar lean.komut gerekli.")
        self._surec: Optional[asyncio.subprocess.Process] = None
        self._ad = ""
        self._taban_env: Optional[int] = None
        self._kilit = asyncio.Lock()
        self._son = time.monotonic()
        self._komut_sayisi = 0
        self._izleyici: Optional[asyncio.Task] = None
        self._stderr = ""

    # ------------------------------------------------------------------ sözleşme
    def hazir(self) -> bool:
        return self._surec is not None and self._surec.returncode is None and self._taban_env is not None

    async def kapat(self) -> None:
        if self._izleyici:
            self._izleyici.cancel()
            self._izleyici = None
        await self._durdur()

    async def kontrol(self, kod: str, sure_sn: int = 120) -> dict:
        t0 = time.monotonic()
        hazir_kod, import_hatalari = kodu_hazirla(kod or "")
        if import_hatalari:
            return {"tamam": False, "sorry": False, "hatalar": import_hatalari, "hedefler": [], "cikti": "",
                    "aksiyomlar": {}, "sure_ms": 0}
        if not hazir_kod.strip():
            return {"tamam": False, "sorry": False, "hatalar": ["Denetlenecek Lean kodu boş."], "hedefler": [],
                    "cikti": "", "aksiyomlar": {}, "sure_ms": 0}
        async with self._kilit:
            self._son = time.monotonic()
            try:
                await self._ac()
            except LeanHatasi as e:
                return {"tamam": False, "sorry": False, "hatalar": [str(e)], "hedefler": [], "cikti": "",
                        "aksiyomlar": {}, "sure_ms": int((time.monotonic() - t0) * 1000), "altyapi_hatasi": True}
            try:
                cevap = await self._gonder({"cmd": hazir_kod, "env": self._taban_env}, sure_sn)
            except asyncio.TimeoutError:
                await self._durdur()
                return {"tamam": False, "sorry": False,
                        "hatalar": [f"Lean {sure_sn} saniyede bitirmedi (zaman aşımı); denetim durduruldu."],
                        "hedefler": [], "cikti": "", "aksiyomlar": {}, "zaman_asimi": True,
                        "sure_ms": int((time.monotonic() - t0) * 1000)}
            except LeanHatasi as e:
                await self._durdur()
                return {"tamam": False, "sorry": False, "hatalar": [f"Lean süreci hatası: {e}"], "hedefler": [],
                        "cikti": "", "aksiyomlar": {}, "altyapi_hatasi": True,
                        "sure_ms": int((time.monotonic() - t0) * 1000)}
            c = cevabi_coz(cevap)
            aksiyomlar: dict[str, list[str]] = {}
            adlar = bildirilen_adlar(hazir_kod)
            if not c["hatalar"] and adlar and isinstance(cevap.get("env"), int):
                try:
                    kalan = max(10, sure_sn - int(time.monotonic() - t0))
                    ac = await self._gonder({"cmd": "\n".join(f"#print axioms {a}" for a in adlar),
                                             "env": cevap["env"]}, kalan)
                    aksiyomlar = aksiyomlari_coz(ac)
                except asyncio.TimeoutError:
                    await self._durdur()
                except LeanHatasi:
                    await self._durdur()
            self._komut_sayisi += 1
            if self._komut_sayisi >= self.yeniden_komut:
                await self._durdur()          # REPL her ortamı bellekte tutar: belli aralıkla tazele
        standart_disi = sorted({x for v in aksiyomlar.values() for x in v} - STANDART_AKSIYOMLAR)
        if "sorryAx" in standart_disi:
            c["sorry"] = True
        hatalar = list(c["hatalar"])
        if standart_disi and set(standart_disi) != {"sorryAx"}:
            hatalar.append("İspat standart dışı aksiyomlara dayanıyor: " + ", ".join(x for x in standart_disi
                                                                                   if x != "sorryAx"))
        tamam = not hatalar and not c["sorry"]
        return {"tamam": tamam, "sorry": c["sorry"], "hatalar": hatalar, "hedefler": c["hedefler"],
                "cikti": "\n".join(c["bilgi"])[:20000], "aksiyomlar": aksiyomlar,
                "sure_ms": int((time.monotonic() - t0) * 1000)}

    # ------------------------------------------------------------------ süreç
    async def _ac(self) -> None:
        if self.hazir():
            return
        await self._durdur()
        if self.arka == "docker":
            self._ad = f"bengi-lean-{uuid.uuid4().hex[:10]}"
            komut = [self.docker, "run", "-i", "--rm", "--name", self._ad, "--network", "none",
                     "--memory", f"{int(self.ram_gb * 1024)}m", "--memory-swap", f"{int(self.ram_gb * 1024)}m",
                     "--cpus", str(self.cpu), "--pids-limit", "256", "--read-only",
                     "--tmpfs", "/tmp:rw,size=512m,mode=1777", "--cap-drop", "ALL",
                     "--security-opt", "no-new-privileges", "--label", "bengi-lab=lean", self.imaj]
            cwd = None
        else:
            komut = self.komut
            cwd = self.dizin
        try:
            self._surec = await asyncio.create_subprocess_exec(
                *komut, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, cwd=cwd, limit=64 * 1024 * 1024)
        except Exception as e:
            raise LeanHatasi(f"Lean başlatılamadı: {type(e).__name__}: {e}")
        asyncio.create_task(self._stderr_oku(self._surec))
        try:
            cevap = await self._gonder({"cmd": BASLIK}, self.acilis_sn)
        except asyncio.TimeoutError:
            await self._durdur()
            raise LeanHatasi("Mathlib yüklenemedi (zaman aşımı).")
        except LeanHatasi as e:
            await self._durdur()
            raise LeanHatasi(f"Mathlib yüklenemedi: {e}")
        hatalar = cevabi_coz(cevap)["hatalar"]
        if hatalar or not isinstance(cevap.get("env"), int):
            await self._durdur()
            raise LeanHatasi("Mathlib yüklenemedi: " + ("; ".join(hatalar)[:400] or "ortam kimliği yok"))
        self._taban_env = int(cevap["env"])
        self._komut_sayisi = 0
        gunluk.bilgi("lean_acildi", arka=self.arka)
        if self._izleyici is None or self._izleyici.done():
            self._izleyici = asyncio.create_task(self._bosta_kapat())

    async def _stderr_oku(self, s) -> None:
        try:
            while s.stderr:
                satir = await s.stderr.readline()
                if not satir:
                    break
                self._stderr = (self._stderr + satir.decode("utf-8", "replace"))[-2000:]
        except Exception:
            pass

    async def _gonder(self, komut: dict, sure_sn: float) -> dict:
        s = self._surec
        if s is None or s.returncode is not None or s.stdin is None:
            raise LeanHatasi("süreç kapalı")
        s.stdin.write((json.dumps(komut, ensure_ascii=False) + "\n\n").encode("utf-8"))
        await s.stdin.drain()
        return await asyncio.wait_for(self._cevap_oku(s), timeout=sure_sn)

    async def _cevap_oku(self, s) -> dict:
        parcalar: list[str] = []
        while True:
            satir = await s.stdout.readline()
            if not satir:
                son = self._stderr.strip().splitlines()
                raise LeanHatasi("süreç kapandı" + (f" ({son[-1][:200]})" if son else ""))
            t = satir.decode("utf-8", "replace")
            if t.strip() == "":
                if parcalar:
                    metin = "".join(parcalar)
                    try:
                        return json.loads(metin)
                    except json.JSONDecodeError:
                        continue          # JSON içinde boş satır olabilir: okumaya devam
                continue
            parcalar.append(t)

    async def _durdur(self) -> None:
        s = self._surec
        self._surec = None
        self._taban_env = None
        if s is not None and s.returncode is None:
            try:
                s.kill()
            except Exception:
                pass
            try:
                await asyncio.wait_for(s.wait(), timeout=10)
            except Exception:
                pass
        if self.arka == "docker" and self._ad:
            try:
                p = await asyncio.create_subprocess_exec(self.docker, "rm", "-f", self._ad,
                                                         stdout=asyncio.subprocess.DEVNULL,
                                                         stderr=asyncio.subprocess.DEVNULL)
                await asyncio.wait_for(p.wait(), timeout=30)
            except Exception:
                pass
            self._ad = ""

    async def _bosta_kapat(self) -> None:
        while True:
            await asyncio.sleep(30)
            if self._surec is None:
                return
            if not self._kilit.locked() and time.monotonic() - self._son > self.bos_kapat_sn:
                async with self._kilit:
                    await self._durdur()
                    gunluk.bilgi("lean_bosta_kapandi")
                return


def olustur(ayar: dict) -> LeanIstemcisi:
    return LeanIstemcisi(ayar)
