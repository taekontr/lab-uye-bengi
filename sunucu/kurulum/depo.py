#!/usr/bin/env python3
"""Sunucu kodunu GitHub deposundan güncelleme (Bengi > Yönetim > Laboratuvar > Kod deposu).

Depo bilgisi ayar.json'da: {"depo": {"ad": "sahip/depo", "dal": "main", "anahtar": "<okuma anahtarı ya da boş>"}}.
Depodaki sunucu/ klasörü /opt/bengi-lab altına kopyalanır (testler ve önbellekler hariç), ayar.json, durum ve
günlüklere dokunulmaz. Sonra kurulum/kur.sh çalışır: dosyası değişen adımlar yeniden kurulur, sağlık testi koşar.

    python3 depo.py guncelle            # indir, kopyala, kur.sh
    python3 depo.py guncelle --kurmadan # yalnız indir ve kopyala
    python3 depo.py sor                 # depodaki son commit (indirmeden)

Gözcü, Bengi'de "Depodan güncelle"ye basılınca bunu ayrı bir systemd birimi olarak başlatır. Anahtar hiçbir
günlüğe yazılmaz.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
import ayar_arac  # noqa: E402
import kopru  # noqa: E402

KOK = Path(os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab"))
API = os.environ.get("BENGI_GITHUB_API", "https://api.github.com").rstrip("/")
EN_COK_BAYT = 200 * 1024 * 1024
ATLA = {"testler", "__pycache__", ".pytest_cache"}
AD_DESENI = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
DAL_DESENI = re.compile(r"^(?!.*\.\.)[A-Za-z0-9._/-]{1,100}$")


class DepoHatasi(Exception):
    pass


def depo_bilgisi(ayar: dict | None = None) -> dict:
    d = (ayar if ayar is not None else ayar_arac.ayar()).get("depo")
    if not isinstance(d, dict) or not AD_DESENI.match(str(d.get("ad") or "")):
        raise DepoHatasi("Kod deposu ayarlı değil (Bengi > Yönetim > Laboratuvar > Kur > Gelişmiş > Kod deposu).")
    dal = str(d.get("dal") or "main")
    if not DAL_DESENI.match(dal):
        raise DepoHatasi("Dal adı geçersiz.")
    return {"ad": str(d["ad"]), "dal": dal, "anahtar": str(d.get("anahtar") or "").strip()}


def _istek(yol: str, d: dict, kabul: str, zaman: float = 60) -> bytes:
    basliklar = {"Accept": kabul, "User-Agent": "bengi-lab-guncelleme", "X-GitHub-Api-Version": "2022-11-28"}
    if d["anahtar"]:
        basliklar["Authorization"] = "Bearer " + d["anahtar"]
    try:
        with urllib.request.urlopen(urllib.request.Request(API + yol, headers=basliklar), timeout=zaman) as r:
            veri = r.read(EN_COK_BAYT + 1)
            if len(veri) > EN_COK_BAYT:
                raise DepoHatasi("Depo arşivi çok büyük (200 MB üstü).")
            return veri
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise DepoHatasi(f"GitHub erişimi reddetti (HTTP {e.code}): okuma anahtarı geçersiz, süresi dolmuş ya da bu depoya izni yok.")
        if e.code == 404:
            raise DepoHatasi("Depo ya da dal bulunamadı (HTTP 404). Gizli depoysa okuma anahtarı gerekir.")
        raise DepoHatasi(f"GitHub hata verdi (HTTP {e.code}).")
    except DepoHatasi:
        raise
    except Exception as e:
        raise DepoHatasi(f"GitHub'a ulaşılamadı ({type(e).__name__}).")


def son_commit(d: dict) -> dict:
    j = json.loads(_istek(f"/repos/{d['ad']}/commits/{urllib.request.quote(d['dal'], safe='')}", d, "application/vnd.github+json"))
    mesaj = str(((j.get("commit") or {}).get("message") or "")).splitlines()[0:1]
    return {"sha": str(j.get("sha") or ""), "mesaj": (mesaj[0] if mesaj else "")[:200]}


def _guvenli(ad: str) -> bool:
    p = Path(ad)
    return not p.is_absolute() and ".." not in p.parts


def indir_ve_ac(d: dict, sha: str, hedef: Path) -> int:
    """Depo arşivindeki sunucu/ klasörünü hedef'e açar; açılan dosya sayısını döner."""
    arsiv = _istek(f"/repos/{d['ad']}/tarball/{sha}", d, "application/vnd.github+json", zaman=300)
    sayi = 0
    with tarfile.open(fileobj=io.BytesIO(arsiv), mode="r:gz") as t:
        for u in t.getmembers():
            parcalar = Path(u.name).parts
            if len(parcalar) < 3 or parcalar[1] != "sunucu" or not _guvenli(u.name):
                continue
            goreli = Path(*parcalar[2:])
            if ATLA.intersection(goreli.parts) or goreli.suffix == ".pyc":
                continue
            yol = hedef / goreli
            if u.isdir():
                yol.mkdir(parents=True, exist_ok=True)
                continue
            if not u.isfile():   # bağlantılar ve özel dosyalar alınmaz
                continue
            yol.parent.mkdir(parents=True, exist_ok=True)
            f = t.extractfile(u)
            if f is None:
                continue
            with open(yol, "wb") as cikti:
                shutil.copyfileobj(f, cikti)
            os.chmod(yol, 0o755 if (u.mode & 0o111 or goreli.suffix == ".sh") else 0o644)
            sayi += 1
    if not (hedef / "kurulum" / "kur.sh").is_file():
        raise DepoHatasi("Depoda sunucu/kurulum/kur.sh yok; depo düzeni beklenen gibi değil.")
    return sayi


def yerlestir(kaynak: Path, kok: Path) -> None:
    """Dosyaları tek tek yerine koyar (os.replace: çalışan süreç eski dosyayı okumaya devam eder)."""
    for ust, dizinler, dosyalar in os.walk(kaynak):
        goreli = Path(ust).relative_to(kaynak)
        (kok / goreli).mkdir(parents=True, exist_ok=True)
        for ad in dosyalar:
            hedef = kok / goreli / ad
            gecici = hedef.with_name(hedef.name + ".depo-yeni")
            shutil.copy2(Path(ust) / ad, gecici)
            os.replace(gecici, hedef)


def bildir(durum: str, mesaj: str) -> None:
    print(mesaj, flush=True)
    try:
        kopru.adim("guncelleme", durum, mesaj)
    except Exception:
        pass


def guncelle(kurmadan: bool = False) -> int:
    try:
        d = depo_bilgisi()
        bildir("basladi", f"Kod {d['ad']} ({d['dal']}) deposundan alınıyor")
        c = son_commit(d)
        if not re.fullmatch(r"[0-9a-f]{40}", c["sha"]):
            raise DepoHatasi("Son commit okunamadı.")
        with tempfile.TemporaryDirectory(prefix="bengi-depo-") as g:
            sayi = indir_ve_ac(d, c["sha"], Path(g))
            yerlestir(Path(g), KOK)
        ayar_arac.durum_yaz("kod", {"kaynak": "depo", "depo": d["ad"], "dal": d["dal"], "sha": c["sha"],
                                    "mesaj": c["mesaj"], "zaman": int(time.time())})
    except DepoHatasi as e:
        bildir("uyari", "Güncelleme yapılamadı: " + str(e))
        return 1
    bildir("tamam", f"Kod alındı: {c['sha'][:7]} {c['mesaj']} ({sayi} dosya)."
                    + ("" if kurmadan else " Değişen adımlar yeniden kuruluyor."))
    if kurmadan:
        return 0
    ortam = dict(os.environ, BENGI_LAB_ARKADA="1", BENGI_LAB_KOK=str(KOK))
    os.execve("/bin/bash", ["/bin/bash", str(KOK / "kurulum" / "kur.sh")], ortam)
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("guncelle", "sor"):
        print(__doc__)
        return 2
    if argv[0] == "sor":
        try:
            c = son_commit(depo_bilgisi())
            print(json.dumps(c, ensure_ascii=False))
            return 0
        except DepoHatasi as e:
            print(str(e), file=sys.stderr)
            return 1
    return guncelle("--kurmadan" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
