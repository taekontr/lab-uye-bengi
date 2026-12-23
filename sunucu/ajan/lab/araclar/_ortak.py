"""Araçların ortak yardımcıları (kayıt bu modülü atlar: adı _ ile başlıyor)."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from .temel import Arac, AracSonucu, Baglam

KULLANICI_AJANI = "BengiLab/1.0 (arastirma araci; +https://uye.bengi.org.tr)"


def arac(*, gerek: Optional[list[str]] = None, **kw) -> Arac:
    """temel.Arac + isteğe bağlı `gerek` (çekirdek, o nesne yoksa aracı listeden düşürür)."""
    a = Arac(**kw)
    if gerek:
        a.gerek = list(gerek)          # type: ignore[attr-defined]
    return a


def hata(metin: str, ozet: str = "") -> AracSonucu:
    return AracSonucu(metin=metin, ozet=ozet or metin.splitlines()[0][:100], durum="hata")


def kirp(metin: str, sinir: int) -> str:
    metin = metin or ""
    if len(metin) <= sinir:
        return metin
    yarim = sinir // 2
    return metin[:yarim] + f"\n…[{len(metin) - sinir} karakter kırpıldı]…\n" + metin[-yarim:]


def oncelik(b: Baglam) -> int:
    o = (b.ayar.get("oncelik") or {}).get(b.kullanici.rol, 20)
    if b.gece:
        o += int((b.ayar.get("oncelik") or {}).get("gece_ek", 50))
    return int(o)


def model_var(b: Baglam, ad: str) -> bool:
    m = ((b.ayar.get("modeller") or {}).get(ad) or {})
    return bool(m.get("url")) and m.get("acik", True) is not False


async def model_json(b: Baglam, sistem: str, kullanici: str, *, max_tokens: int = 2000, model: str = "ana",
                     sicaklik: float = 0.0, deneme: int = 2) -> Any:
    """Modelden JSON ister; bozuk gelirse bir kez daha dener. Olmazsa ValueError."""
    from ..model import json_coz
    son_hata = None
    for i in range(deneme):
        cevap = await b.model.tamamla([{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}],
                                      model=model, max_tokens=max_tokens, sicaklik=sicaklik if i == 0 else 0.3,
                                      dusunme=False, oncelik=oncelik(b), json_kip=True)
        try:
            j = json_coz(cevap)
            if j is not None:
                return j
        except Exception as e:
            son_hata = e
    raise ValueError(f"Model geçerli JSON döndürmedi ({type(son_hata).__name__ if son_hata else 'boş'}).")


def kum(b: Baglam):
    return b.ek.get("kum")


async def kum_calistir(b: Baglam, kod: str, *, sonek: str = "", sure_sn: Optional[int] = None,
                       akis: bool = True) -> dict:
    """Kodu kişinin kumunda çalıştırır. sonek verilirse ayrı (bağımsız) bir çekirdek kullanılır."""
    k = kum(b)
    if k is None:
        raise RuntimeError("Kod çalıştırma ortamı (kum) şu an çalışmıyor.")
    kum_ayar = b.ayar.get("kum") or {}
    sure = int(sure_sn or (kum_ayar.get("gece_sure_sn", 3600) if b.gece else kum_ayar.get("sure_sn", 600)))

    async def cikti(parca: str, akis_adi: str) -> None:
        if akis:
            await b.cikti(parca, akis_adi)

    return await k.calistir(b.kullanici, kum_anahtari(b, sonek), b.proje_dizini, kod, cikti, sure, b.iptal)


def kum_anahtari(b: Baglam, sonek: str = "") -> str:
    return (b.sohbet or f"proje-{b.proje or 'genel'}") + (f"~{sonek}" if sonek else "")


async def kum_kapat(b: Baglam, sonek: str) -> None:
    k = kum(b)
    if k is not None:
        try:
            await k.kapat(kum_anahtari(b, sonek))
        except Exception:
            pass


def proje_goreli(b: Baglam, p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(b.proje_dizini.resolve()))
    except Exception:
        return Path(p).name


def guvenli_yol(b: Baglam, rel: str) -> Optional[Path]:
    """Proje klasörü içinde kalan yol (dışarı çıkan, mutlak ya da sembolik bağla kaçan yollar reddedilir)."""
    if not rel:
        return None
    try:
        kok = b.proje_dizini.resolve()
        p = (kok / rel).resolve()
        if p == kok or kok in p.parents:
            return p
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------- ağ
class AgHatasi(Exception):
    pass


def _ozel_mi(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified
            or (isinstance(a, ipaddress.IPv4Address) and a in ipaddress.ip_network("100.64.0.0/10")))


async def _coz(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        bilgi = await asyncio.wait_for(loop.getaddrinfo(host, None, type=socket.SOCK_STREAM), timeout=10)
    except Exception:
        raise AgHatasi(f"Alan adı çözülemedi: {host}")
    return sorted({b[4][0] for b in bilgi})


def http_istemci(b: Optional[Baglam] = None, zaman_asimi: float = 20.0) -> httpx.AsyncClient:
    """Dış API'ler için istemci. Testler b.ek['http_transport'] ile sahte taşıyıcı verebilir."""
    transport = (b.ek.get("http_transport") if b is not None else None)
    return httpx.AsyncClient(timeout=httpx.Timeout(zaman_asimi, connect=10.0), transport=transport,
                             headers={"User-Agent": KULLANICI_AJANI}, follow_redirects=True,
                             limits=httpx.Limits(max_connections=10))


async def json_getir(b: Baglam, url: str, params: Optional[dict] = None, *, zaman_asimi: float = 20.0,
                     sinir_bayt: int = 5_000_000, basliklar: Optional[dict] = None) -> Any:
    metin = await metin_getir(b, url, params, zaman_asimi=zaman_asimi, sinir_bayt=sinir_bayt, basliklar=basliklar)
    try:
        return json.loads(metin)
    except Exception:
        raise AgHatasi("Sunucu geçerli JSON döndürmedi.")


async def metin_getir(b: Baglam, url: str, params: Optional[dict] = None, *, zaman_asimi: float = 20.0,
                      sinir_bayt: int = 5_000_000, basliklar: Optional[dict] = None) -> str:
    veri, _, _ = await bayt_getir(b, url, params, zaman_asimi=zaman_asimi, sinir_bayt=sinir_bayt, basliklar=basliklar)
    return veri.decode("utf-8", "replace")


async def bayt_getir(b: Baglam, url: str, params: Optional[dict] = None, *, zaman_asimi: float = 20.0,
                     sinir_bayt: int = 5_000_000, basliklar: Optional[dict] = None,
                     deneme: int = 2) -> tuple[bytes, str, str]:
    """Bilinen API'lere (arXiv, Semantic Scholar ...) istek. (baytlar, içerik türü, son adres). Boyut sınırlı.
    429/503'te bir kez bekleyip yeniden dener."""
    son_hata: Optional[Exception] = None
    for i in range(deneme):
        try:
            async with http_istemci(b, zaman_asimi) as c:
                async with c.stream("GET", url, params=params, headers=basliklar or {}) as r:
                    if r.status_code in (429, 503) and i + 1 < deneme:
                        bekle = min(10.0, float(r.headers.get("retry-after", "3") or 3))
                        await asyncio.sleep(bekle)
                        continue
                    if r.status_code >= 400:
                        raise AgHatasi(f"Sunucu {r.status_code} döndü.")
                    parcalar = []
                    toplam = 0
                    async for p in r.aiter_bytes():
                        toplam += len(p)
                        if toplam > sinir_bayt:
                            raise AgHatasi(f"Cevap çok büyük ({sinir_bayt // 1_000_000} MB sınırı).")
                        parcalar.append(p)
                    return b"".join(parcalar), r.headers.get("content-type", ""), str(r.url)
        except AgHatasi as e:
            son_hata = e
            break
        except httpx.TimeoutException:
            son_hata = AgHatasi("Zaman aşımı: sunucu cevap vermedi.")
        except httpx.HTTPError as e:
            son_hata = AgHatasi(f"Bağlantı hatası: {type(e).__name__}")
    raise son_hata or AgHatasi("İstek başarısız.")


async def herkese_acik_getir(b: Baglam, url: str, *, sinir_bayt: int = 3_000_000, zaman_asimi: float = 20.0,
                             en_cok_yonlendirme: int = 5) -> tuple[bytes, str, str]:
    """Kullanıcının/modelin verdiği herhangi bir adresi getirir: yalnız http/https, özel ağ adreslerine (yerel ağ,
    loopback, bulut metadata) gitmez, her yönlendirmede yeniden denetler, IP'yi sabitler (DNS yeniden bağlama yok),
    boyut ve süre sınırlı."""
    transport = b.ek.get("http_transport")
    simdiki = url
    for _ in range(en_cok_yonlendirme + 1):
        p = urlsplit(simdiki)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise AgHatasi("Yalnız http ve https adresleri açılabilir.")
        if p.username or p.password:
            raise AgHatasi("Kullanıcı adı/parola içeren adresler açılmaz.")
        host = p.hostname
        port = p.port
        if transport is None:
            ipler = await _coz(host)
            if not ipler or any(_ozel_mi(ip) for ip in ipler):
                raise AgHatasi("Bu adres yerel ya da özel bir ağa çıkıyor; açılmadı.")
            ip = ipler[0]
            ip_host = f"[{ip}]" if ":" in ip else ip
            netloc = ip_host + (f":{port}" if port else "")
            hedef = urlunsplit((p.scheme, netloc, p.path or "/", p.query, ""))
            ek = {"sni_hostname": host} if p.scheme == "https" else {}
            basliklar = {"Host": host + (f":{port}" if port else ""), "User-Agent": KULLANICI_AJANI,
                         "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5"}
        else:
            if _ip_mi(host) and _ozel_mi(host):
                raise AgHatasi("Bu adres yerel ya da özel bir ağa çıkıyor; açılmadı.")
            if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
                raise AgHatasi("Bu adres yerel ya da özel bir ağa çıkıyor; açılmadı.")
            hedef = simdiki
            ek = {}
            basliklar = {"User-Agent": KULLANICI_AJANI}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(zaman_asimi, connect=10.0), transport=transport,
                                         follow_redirects=False, trust_env=False) as c:
                istek = c.build_request("GET", hedef, headers=basliklar, extensions=ek)
                r = await c.send(istek, stream=True)
                try:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        simdiki = urljoin(simdiki, r.headers["location"])
                        continue
                    if r.status_code >= 400:
                        raise AgHatasi(f"Sayfa {r.status_code} döndü.")
                    parcalar, toplam = [], 0
                    async for parca in r.aiter_bytes():
                        toplam += len(parca)
                        if toplam > sinir_bayt:
                            raise AgHatasi(f"Sayfa çok büyük ({sinir_bayt // 1_000_000} MB sınırı).")
                        parcalar.append(parca)
                    return b"".join(parcalar), r.headers.get("content-type", ""), simdiki
                finally:
                    await r.aclose()
        except AgHatasi:
            raise
        except httpx.TimeoutException:
            raise AgHatasi("Zaman aşımı: sayfa cevap vermedi.")
        except httpx.HTTPError as e:
            raise AgHatasi(f"Bağlantı hatası: {type(e).__name__}")
    raise AgHatasi("Çok fazla yönlendirme.")


def _ip_mi(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------- defter
async def sohbet_defteri(b: Baglam) -> Optional[dict]:
    """Bu sohbetin ana defteri (python aracının hücre eklediği Defter öğesi)."""
    tuvaller = getattr(b.depo, "tuvaller", None)
    if tuvaller is None or not b.sohbet:
        return None
    for oge in await tuvaller(b.kullanici.id, b.sohbet):
        v = oge.get("veri") or {}
        if v.get("tur") == "defter" and (v.get("meta") or {}).get("ana"):
            return oge
    return None


def metin_ozeti(metin: str, n: int = 100) -> str:
    t = re.sub(r"\s+", " ", metin or "").strip()
    return t[:n]


def simdi() -> float:
    return time.monotonic()
