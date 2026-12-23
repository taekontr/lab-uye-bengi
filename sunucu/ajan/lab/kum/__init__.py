"""Kum: her sohbete bir Python çekirdeği (docs/LABORATUVAR.md > Araç sözleşmesi, temel.py başı).

İki arka uç, aynı arayüz:
- "docker": her sohbete bir kap (imaj ayar.kum.imaj), `--network none`, CPU/RAM/süreç sınırı, salt okunur kök,
  kişinin proje klasörü /calisma olarak bağlı (başka hiçbir şey bağlı değil). Kabın ana süreci kum_sunucu.py:
  içeride bir ipykernel açar ve servisle `docker run -i` üzerinden stdin/stdout JSON satırlarıyla konuşur (ağ yok).
- "yerel": geliştirme ve test için Docker'sız; aynı kum_sunucu.py yerel bir alt süreç olarak proje klasöründe çalışır.
  Yalıtım YOKTUR, yalnız geliştirme içindir.

Kurallar: aynı anda en çok `es_zamanli` genel kap + `oncelikli` rol için hep ayrılı bir yer; boştaki kap
`bos_kapat_sn` (30 dk) sonra kapanır; yer ya da bellek gerekince önce en uzun süredir boşta olan kapanır.
Zaman aşımında ve iptalde önce çekirdek kesilir (SIGINT), kesilmezse kap/süreç öldürülür.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from .. import gunluk

_AJAN = Path(__file__).resolve().parents[2]               # laboratuvar/sunucu/ajan
KUM_YARDIMCI = _AJAN.parent / "imajlar" / "kum"           # kum_sunucu.py ve lab_cad burada
STDOUT_SINIR = 2_000_000
KES_BEKLE_SN = 6


class KumHatasi(Exception):
    pass


def _bellek_bos_mb() -> Optional[int]:
    try:
        with open("/proc/meminfo") as f:
            for satir in f:
                if satir.startswith("MemAvailable:"):
                    return int(satir.split()[1]) // 1024
    except Exception:
        return None
    return None


@dataclass
class Kap:
    anahtar: str
    kullanici_id: int
    rol: str
    proje_dizini: Path
    surec: Any = None                       # asyncio.subprocess.Process
    ad: str = ""                            # docker kap adı
    hazir: asyncio.Event = field(default_factory=asyncio.Event)
    kilit: asyncio.Lock = field(default_factory=asyncio.Lock)
    son_kullanim: float = field(default_factory=time.monotonic)
    calisiyor: bool = False
    ayrili: bool = False                    # öncelikli için ayrılmış yeri mi kullanıyor
    bekleyen: dict = field(default_factory=dict)      # id -> asyncio.Queue
    okuyucu: Optional[asyncio.Task] = None
    oldu: bool = False
    hata: str = ""
    stderr_son: str = ""


class KumYoneticisi:
    def __init__(self, ayar: dict, veri_dizini: Optional[Path] = None):
        k = dict(ayar.get("kum") or {})
        self.ayar = ayar
        self.arka = str(k.get("arka") or "docker")
        if self.arka not in ("docker", "yerel"):
            raise KumHatasi(f"Bilinmeyen kum arka ucu: {self.arka}")
        self.imaj = str(k.get("imaj") or "bengi-lab-kum")
        self.es_zamanli = max(1, int(k.get("es_zamanli") or 2))
        self.cpu = float(k.get("cpu") or 3)
        self.ram_gb = float(k.get("ram_gb") or 3)
        self.bos_kapat_sn = int(k.get("bos_kapat_sn") or 1800)
        self.yer_bekle_sn = int(k.get("yer_bekle_sn") or 600)
        self.bellek_esik_mb = int(k.get("bellek_esik_mb") or int(self.ram_gb * 1024 * 1.5))
        self.surec_siniri = int(k.get("surec_siniri") or 512)
        self.tmp_mb = int(k.get("tmp_mb") or 2048)
        self.docker = shutil.which("docker") or "docker"
        self.kaplar: dict[str, Kap] = {}
        self._kilit = asyncio.Lock()
        self._yer_degisti = asyncio.Event()
        self._temizlik: Optional[asyncio.Task] = None
        self.yerel_python = str(k.get("yerel_python") or sys.executable)
        if self.arka == "docker" and not shutil.which("docker"):
            raise KumHatasi("Docker bulunamadı; kum çalışamaz.")

    # ------------------------------------------------------------------ sözleşme
    def durum(self) -> dict:
        return {"acik": len(self.kaplar), "sinir": self.es_zamanli + 1,
                "calisan": sum(1 for k in self.kaplar.values() if k.calisiyor), "arka": self.arka}

    async def baslat(self) -> None:
        if self.arka == "docker":
            p = await asyncio.create_subprocess_exec(self.docker, "image", "inspect", self.imaj,
                                                     stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
            if await asyncio.wait_for(p.wait(), timeout=30) != 0:
                raise KumHatasi(f"Kum imajı ({self.imaj}) kurulu değil.")
            await self._eski_kaplari_temizle()
        if self._temizlik is None:
            self._temizlik = asyncio.create_task(self._temizlik_dongusu())

    async def kapat(self, sohbet: str) -> None:
        anahtarlar = [a for a in list(self.kaplar) if a.split("|", 1)[1] == sohbet or
                      a.split("|", 1)[1].startswith(sohbet + "~")]
        for a in anahtarlar:
            k = self.kaplar.get(a)
            if k:
                await self._kap_kapat(k)

    async def hepsini_kapat(self) -> None:
        if self._temizlik:
            self._temizlik.cancel()
            self._temizlik = None
        for k in list(self.kaplar.values()):
            await self._kap_kapat(k)

    async def calistir(self, kullanici, sohbet: str, proje_dizini: Path, kod: str,
                       cikti: Callable[[str, str], Awaitable[None]], sure_sn: int, iptal: asyncio.Event) -> dict:
        t0 = time.monotonic()
        proje_dizini = Path(proje_dizini).resolve()
        proje_dizini.mkdir(parents=True, exist_ok=True)
        anahtar = f"{int(kullanici.id)}|{sohbet}"
        try:
            kap = await self._kap_al(kullanici, anahtar, proje_dizini, cikti, iptal)
        except asyncio.CancelledError:
            raise
        except KumHatasi as e:
            return self._sonuc("hata", hata=str(e), t0=t0)
        if kap is None:
            return self._sonuc("iptal", hata="Kullanıcı durdurdu.", t0=t0)
        async with kap.kilit:
            kap.calisiyor = True
            kap.son_kullanim = time.monotonic()
            try:
                return await self._yurut(kap, kod, cikti, sure_sn, iptal, t0)
            finally:
                kap.calisiyor = False
                kap.son_kullanim = time.monotonic()
                self._yer_degisti.set()

    async def yeniden_baslat(self, kullanici, sohbet: str) -> None:
        """Çekirdeği sıfırlar (değişkenler gider)."""
        k = self.kaplar.get(f"{int(kullanici.id)}|{sohbet}")
        if k:
            await self._kap_kapat(k)

    # ------------------------------------------------------------------ yürütme
    @staticmethod
    def _sonuc(durum: str, *, stdout: str = "", stderr: str = "", gorseller=None, sonuc=None, hata=None,
               t0: float = 0.0, plotly=None) -> dict:
        return {"durum": durum, "stdout": stdout, "stderr": stderr, "gorseller": list(gorseller or []),
                "plotly": list(plotly or []), "sonuc": sonuc, "hata": hata,
                "sure_ms": int((time.monotonic() - t0) * 1000) if t0 else 0}

    async def _yurut(self, kap: Kap, kod: str, cikti, sure_sn: int, iptal: asyncio.Event, t0: float) -> dict:
        kimlik = uuid.uuid4().hex
        kuyruk: asyncio.Queue = asyncio.Queue()
        kap.bekleyen[kimlik] = kuyruk
        stdout: list[str] = []
        stderr: list[str] = []
        boyut = [0]
        gorseller: list[Path] = []
        plotly: list[Path] = []
        try:
            await self._gonder(kap, {"tur": "calistir", "id": kimlik, "kod": kod})
        except Exception:
            kap.bekleyen.pop(kimlik, None)
            await self._kap_kapat(kap)
            return self._sonuc("hata", hata="Kum çekirdeğine ulaşılamadı; yeniden açılacak, tekrar dene.", t0=t0)
        son = time.monotonic() + max(1, int(sure_sn))
        kesme_zamani: Optional[float] = None
        neden: Optional[str] = None
        bitti: Optional[dict] = None
        try:
            while True:
                if neden is None and iptal.is_set():
                    neden = "iptal"
                if neden is None and time.monotonic() > son:
                    neden = "zaman_asimi"
                if neden and kesme_zamani is None:
                    kesme_zamani = time.monotonic()
                    try:
                        await self._gonder(kap, {"tur": "kes"})
                    except Exception:
                        pass
                if kesme_zamani is not None and time.monotonic() - kesme_zamani > KES_BEKLE_SN:
                    # Çekirdek SIGINT'e cevap vermedi: kabı öldür (değişkenler gider)
                    await self._kap_kapat(kap)
                    ek = " Çekirdek kesmeye cevap vermediği için kapatıldı; değişkenler sıfırlandı."
                    return self._sonuc(neden, stdout="".join(stdout), stderr="".join(stderr), gorseller=gorseller,
                                       plotly=plotly, hata=self._neden_metni(neden, sure_sn) + ek, t0=t0)
                try:
                    m = await asyncio.wait_for(kuyruk.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    if kap.oldu:
                        return self._sonuc("hata", stdout="".join(stdout), stderr="".join(stderr),
                                           gorseller=gorseller, plotly=plotly,
                                           hata="Kum kapandı (bellek sınırı ya da çökme). Değişkenler sıfırlandı."
                                                + (f" Ayrıntı: {kap.hata}" if kap.hata else ""), t0=t0)
                    continue
                tur = m.get("tur")
                if tur == "akis":
                    metin = str(m.get("metin") or "")
                    akis = "stderr" if m.get("akis") == "stderr" else "stdout"
                    if boyut[0] < STDOUT_SINIR:
                        (stderr if akis == "stderr" else stdout).append(metin)
                        boyut[0] += len(metin)
                        if boyut[0] >= STDOUT_SINIR:
                            stdout.append("\n…[çıktı çok uzun, gerisi alınmadı]…\n")
                    try:
                        await cikti(metin, akis)
                    except Exception:
                        pass
                elif tur == "gorsel":
                    p = self._ic_yol(kap, str(m.get("yol") or ""))
                    if p is not None:
                        if m.get("bicim") == "plotly":
                            plotly.append(p)
                        else:
                            gorseller.append(p)
                elif tur == "uyari":
                    try:
                        await cikti(f"[kum] {m.get('metin')}\n", "stderr")
                    except Exception:
                        pass
                elif tur == "bitti":
                    bitti = m
                    break
                elif tur == "kapandi":
                    return self._sonuc("hata", stdout="".join(stdout), stderr="".join(stderr), gorseller=gorseller,
                                       plotly=plotly, hata="Kum beklenmedik biçimde kapandı. Değişkenler sıfırlandı."
                                                           + (f" Ayrıntı: {kap.hata}" if kap.hata else ""), t0=t0)
        finally:
            kap.bekleyen.pop(kimlik, None)
        d = str(bitti.get("durum") or "hata")
        hata = bitti.get("hata")
        if d == "tamam":
            durum = "tamam"
        elif d == "kesildi":
            durum = neden or "iptal"
            hata = self._neden_metni(durum, sure_sn)
        elif d == "oldu":
            durum = "hata"
        else:
            durum = "hata"
        return self._sonuc(durum, stdout="".join(stdout), stderr="".join(stderr), gorseller=gorseller, plotly=plotly,
                           sonuc=bitti.get("sonuc"), hata=hata, t0=t0)

    @staticmethod
    def _neden_metni(neden: str, sure_sn: int) -> str:
        if neden == "zaman_asimi":
            return f"Kod {sure_sn} saniyede bitmedi ve kesildi (zaman aşımı)."
        return "Kullanıcı durdurdu."

    def _ic_yol(self, kap: Kap, rel: str) -> Optional[Path]:
        try:
            if self.arka == "docker" and rel.startswith("/calisma/"):
                rel = rel[len("/calisma/"):]
            p = (kap.proje_dizini / rel).resolve()
            if kap.proje_dizini in p.parents and p.is_file():
                return p
        except Exception:
            return None
        return None

    # ------------------------------------------------------------------ yer yönetimi
    def _genel_dolu(self) -> int:
        return sum(1 for k in self.kaplar.values() if not k.ayrili)

    async def _kap_al(self, kullanici, anahtar: str, proje_dizini: Path, cikti, iptal: asyncio.Event) -> Optional[Kap]:
        bildirildi = False
        son = time.monotonic() + self.yer_bekle_sn
        while True:
            async with self._kilit:
                k = self.kaplar.get(anahtar)
                if k is not None and (k.oldu or k.proje_dizini != proje_dizini):
                    await self._kap_kapat(k, kilitli=True)
                    k = None
                if k is not None:
                    break
                await self._bellek_kontrol(kilitli=True)
                oncelikli = getattr(kullanici, "rol", "") == "oncelikli"
                ayrili_bos = not any(x.ayrili for x in self.kaplar.values())
                yer = None
                if self._genel_dolu() < self.es_zamanli:
                    yer = "genel"
                elif oncelikli and ayrili_bos:
                    yer = "ayrili"
                else:
                    # Boştaki bir kabı kapatıp yer aç (önce en eski)
                    bostakiler = sorted((x for x in self.kaplar.values()
                                         if not x.calisiyor and not x.kilit.locked()
                                         and (oncelikli or not x.ayrili)),
                                        key=lambda x: x.son_kullanim)
                    if bostakiler:
                        hedef = bostakiler[0]
                        await self._kap_kapat(hedef, kilitli=True)
                        yer = "ayrili" if (hedef.ayrili and oncelikli) else (
                            "genel" if self._genel_dolu() < self.es_zamanli else None)
                if yer is not None:
                    k = Kap(anahtar=anahtar, kullanici_id=int(kullanici.id), rol=str(getattr(kullanici, "rol", "")),
                            proje_dizini=proje_dizini, ayrili=(yer == "ayrili"))
                    self.kaplar[anahtar] = k
                    try:
                        await self._kap_ac(k)
                    except Exception as e:
                        self.kaplar.pop(anahtar, None)
                        await self._kap_kapat(k, kilitli=True)
                        gunluk.hata("kum_acilamadi", user_id=int(kullanici.id), hata=gunluk.hata_turu(e))
                        raise KumHatasi(f"Kod çalıştırma ortamı açılamadı: {str(e)[:300]}")
                    break
            # yer yok: bekle
            if not bildirildi:
                bildirildi = True
                try:
                    await cikti("[kum] Bütün çalışma ortamları dolu, sıra bekleniyor…\n", "stderr")
                except Exception:
                    pass
            if iptal.is_set():
                return None
            if time.monotonic() > son:
                raise KumHatasi("Bütün çalışma ortamları uzun süredir dolu. Biraz sonra tekrar dene.")
            self._yer_degisti.clear()
            try:
                await asyncio.wait_for(self._yer_degisti.wait(), timeout=2)
            except asyncio.TimeoutError:
                pass
        try:
            await asyncio.wait_for(k.hazir.wait(), timeout=180)
        except asyncio.TimeoutError:
            await self._kap_kapat(k)
            raise KumHatasi("Kod çalıştırma ortamı 3 dakikada açılmadı.")
        if k.oldu:
            hata = k.hata or "bilinmeyen hata"
            await self._kap_kapat(k)
            raise KumHatasi(f"Kod çalıştırma ortamı açılamadı: {hata}")
        return k

    async def _bellek_kontrol(self, kilitli: bool = False) -> None:
        bos = _bellek_bos_mb()
        if bos is None or bos >= self.bellek_esik_mb:
            return
        bostakiler = sorted((x for x in self.kaplar.values() if not x.calisiyor and not x.kilit.locked()),
                            key=lambda x: x.son_kullanim)
        for k in bostakiler:
            gunluk.uyari("kum_bellek_baskisi", bos_mb=bos)
            await self._kap_kapat(k, kilitli=kilitli)
            bos = _bellek_bos_mb() or 0
            if bos >= self.bellek_esik_mb:
                break

    async def _temizlik_dongusu(self) -> None:
        while True:
            try:
                await asyncio.sleep(30)
                simdi = time.monotonic()
                for k in list(self.kaplar.values()):
                    if not k.calisiyor and not k.kilit.locked() and simdi - k.son_kullanim > self.bos_kapat_sn:
                        await self._kap_kapat(k)
                async with self._kilit:
                    await self._bellek_kontrol(kilitli=True)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                gunluk.uyari("kum_temizlik_hata", hata=gunluk.hata_turu(e))

    # ------------------------------------------------------------------ süreç
    def _docker_komutu(self, k: Kap) -> list[str]:
        st = k.proje_dizini.stat()
        uid, gid = st.st_uid, st.st_gid
        ram = f"{int(self.ram_gb * 1024)}m"
        return [self.docker, "run", "-i", "--rm", "--name", k.ad,
                "--network", "none",
                "--cpus", str(self.cpu), "--memory", ram, "--memory-swap", ram,
                "--pids-limit", str(self.surec_siniri),
                "--read-only", "--tmpfs", f"/tmp:rw,size={self.tmp_mb}m,mode=1777",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--user", f"{uid}:{gid}",
                "--label", "bengi-lab=kum",
                "-e", "HOME=/tmp/ev", "-e", "USER=kum", "-e", "LOGNAME=kum", "-e", "MPLCONFIGDIR=/tmp/ev/mpl", "-e", "KUM_DIZIN=/calisma",
                "-e", "XDG_CACHE_HOME=/tmp/ev/onbellek", "-e", "NUMBA_CACHE_DIR=/tmp/ev/numba",
                "-e", f"OMP_NUM_THREADS={max(1, int(self.cpu))}",
                "-e", f"OPENBLAS_NUM_THREADS={max(1, int(self.cpu))}",
                "-e", f"MKL_NUM_THREADS={max(1, int(self.cpu))}",
                "-v", f"{k.proje_dizini}:/calisma:rw",
                "-w", "/calisma",
                self.imaj, "python", "/opt/kum/kum_sunucu.py", "--dizin", "/calisma", "--kayit", "/tmp/cekirdek.log"]

    def _yerel_komutu(self, k: Kap) -> tuple[list[str], dict]:
        ortam = dict(os.environ)
        yol = [str(KUM_YARDIMCI)]
        if ortam.get("PYTHONPATH"):
            yol.append(ortam["PYTHONPATH"])
        ortam["PYTHONPATH"] = os.pathsep.join(yol)
        ortam["MPLBACKEND"] = "module://matplotlib_inline.backend_inline"
        ortam.setdefault("PYVISTA_OFF_SCREEN", "true")
        kayit = k.proje_dizini / ".kum_cekirdek.log"
        return ([self.yerel_python, str(KUM_YARDIMCI / "kum_sunucu.py"), "--dizin", str(k.proje_dizini),
                 "--kayit", str(kayit)], ortam)

    async def _kap_ac(self, k: Kap) -> None:
        k.ad = f"bengi-kum-{k.kullanici_id}-{uuid.uuid4().hex[:10]}"
        if self.arka == "docker":
            komut = self._docker_komutu(k)
            ortam = None
            cwd = None
        else:
            komut, ortam = self._yerel_komutu(k)
            cwd = str(k.proje_dizini)
        k.surec = await asyncio.create_subprocess_exec(
            *komut, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=ortam, cwd=cwd, limit=64 * 1024 * 1024,
            start_new_session=True)
        k.okuyucu = asyncio.create_task(self._oku(k))
        asyncio.create_task(self._stderr_oku(k))
        gunluk.bilgi("kum_acildi", user_id=k.kullanici_id, arka=self.arka, ayrili=k.ayrili)

    async def _stderr_oku(self, k: Kap) -> None:
        try:
            while k.surec and k.surec.stderr:
                satir = await k.surec.stderr.readline()
                if not satir:
                    break
                k.stderr_son = (k.stderr_son + satir.decode("utf-8", "replace"))[-2000:]
        except Exception:
            pass

    async def _oku(self, k: Kap) -> None:
        try:
            while True:
                satir = await k.surec.stdout.readline()
                if not satir:
                    break
                try:
                    m = json.loads(satir)
                except Exception:
                    continue
                tur = m.get("tur")
                if tur == "hazir":
                    k.hazir.set()
                elif tur == "hata" and not k.hazir.is_set():
                    k.hata = str(m.get("metin") or "")[:500]
                    k.oldu = True
                    k.hazir.set()
                elif m.get("id") and m["id"] in k.bekleyen:
                    await k.bekleyen[m["id"]].put(m)
                elif tur == "uyari":
                    for q in list(k.bekleyen.values()):
                        await q.put(m)
        except Exception as e:
            k.hata = type(e).__name__
        finally:
            k.oldu = True
            if not k.hata:
                son = (k.stderr_son or "").strip().splitlines()
                k.hata = son[-1][:300] if son else ""
            k.hazir.set()
            for q in list(k.bekleyen.values()):
                await q.put({"tur": "kapandi"})
            self._yer_degisti.set()

    async def _gonder(self, k: Kap, mesaj: dict) -> None:
        if not k.surec or k.surec.stdin is None or k.oldu:
            raise KumHatasi("kum kapalı")
        k.surec.stdin.write((json.dumps(mesaj, ensure_ascii=False) + "\n").encode("utf-8"))
        await k.surec.stdin.drain()

    async def _kap_kapat(self, k: Kap, kilitli: bool = False) -> None:
        if self.kaplar.get(k.anahtar) is k:
            self.kaplar.pop(k.anahtar, None)
        s = k.surec
        if s is not None and s.returncode is None:
            try:
                if s.stdin and not s.stdin.is_closing():
                    s.stdin.write(b'{"tur": "kapat"}\n')
                    await asyncio.wait_for(s.stdin.drain(), timeout=2)
                    s.stdin.close()
            except Exception:
                pass
            try:
                await asyncio.wait_for(s.wait(), timeout=5)
            except asyncio.TimeoutError:
                try:
                    if self.arka == "yerel":
                        os.killpg(s.pid, 9)
                    else:
                        s.kill()
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(s.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
        if self.arka == "docker" and k.ad:
            await self._docker_sil(k.ad)
        elif self.arka == "yerel" and s is not None:
            try:
                os.killpg(s.pid, 9)       # çekirdek alt süreci dahil
            except Exception:
                pass
        k.oldu = True
        if k.okuyucu and not k.okuyucu.done():
            k.okuyucu.cancel()
        self._yer_degisti.set()

    async def _docker_sil(self, ad: str) -> None:
        try:
            p = await asyncio.create_subprocess_exec(self.docker, "rm", "-f", ad, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(p.wait(), timeout=30)
        except Exception:
            pass

    async def _eski_kaplari_temizle(self) -> None:
        """Servis çöktüyse geride kalan kum kaplarını sil."""
        try:
            p = await asyncio.create_subprocess_exec(self.docker, "ps", "-aq", "--filter", "label=bengi-lab=kum",
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            cikti, _ = await asyncio.wait_for(p.communicate(), timeout=30)
            for kimlik in cikti.decode().split():
                if re.fullmatch(r"[0-9a-f]{6,64}", kimlik):
                    await self._docker_sil(kimlik)
        except Exception:
            pass


def olustur(ayar: dict, veri_dizini: Optional[Path] = None) -> KumYoneticisi:
    return KumYoneticisi(ayar, veri_dizini)
