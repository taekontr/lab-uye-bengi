#!/usr/bin/env python3
"""Önizleme kütüphanelerini npm kayıt deposundan indirir, bütünlüğünü (sha512) doğrular, vendor dizinine açar.

  python3 vendor.py <vendor_dizini>

Yollar lab/onizle.py'nin beklediği gibidir (surumler.json > npm > dosyalar). Yalnız standart kütüphane.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

BURASI = Path(__file__).resolve().parent
KAYIT = os.environ.get("NPM_KAYIT", "https://registry.npmjs.org").rstrip("/")


def indir(url: str) -> bytes:
    for deneme in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "bengi-lab-kurulum"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception:
            if deneme == 3:
                raise
            time.sleep(3 * (deneme + 1))
    raise RuntimeError("indirilemedi")


def butunluk_dogru(veri: bytes, butunluk: str) -> bool:
    alg, _, b64 = butunluk.partition("-")
    if alg != "sha512":
        return False
    return base64.b64encode(hashlib.sha512(veri).digest()).decode() == b64


def guvenli_ac(tgz: bytes, hedef: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as t:
        for uye in t.getmembers():
            yol = Path(uye.name)
            if yol.is_absolute() or ".." in yol.parts or not (uye.isfile() or uye.isdir()):
                continue
            t.extract(uye, hedef, set_attrs=False)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    vendor = Path(argv[1])
    paketler = json.loads((BURASI / "surumler.json").read_text(encoding="utf-8"))["npm"]
    yeni = vendor.with_name(vendor.name + ".yeni")
    if yeni.exists():
        shutil.rmtree(yeni)
    yeni.mkdir(parents=True)
    kayit = {}
    for ad, p in paketler.items():
        taban = ad.rsplit("/", 1)[-1]
        url = f"{KAYIT}/{ad}/-/{taban}-{p['surum']}.tgz"
        print(f"{ad} {p['surum']} indiriliyor", flush=True)
        veri = indir(url)
        if not butunluk_dogru(veri, p["butunluk"]):
            print(f"HATA: {ad} {p['surum']} bütünlük denetiminden geçmedi.", flush=True)
            return 1
        with tempfile.TemporaryDirectory() as gecici:
            guvenli_ac(veri, Path(gecici))
            paket = Path(gecici) / "package"
            for kaynak, hedef in p["dosyalar"].items():
                k = paket / kaynak
                h = yeni / hedef
                if kaynak.endswith("/"):
                    if not k.is_dir():
                        print(f"HATA: {ad} paketinde {kaynak} klasörü yok.", flush=True)
                        return 1
                    shutil.copytree(k, h, dirs_exist_ok=True)
                else:
                    if not k.is_file():
                        print(f"HATA: {ad} paketinde {kaynak} yok.", flush=True)
                        return 1
                    h.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(k, h)
            lisans = next((x for x in paket.iterdir() if x.name.upper().startswith("LICENSE")), None)
            if lisans:
                (yeni / "lisanslar").mkdir(exist_ok=True)
                shutil.copy2(lisans, yeni / "lisanslar" / f"{taban}-{lisans.name}")
        kayit[ad] = p["surum"]
    (yeni / "SURUMLER.json").write_text(json.dumps(kayit, indent=2) + "\n", encoding="utf-8")
    for kok, dizinler, dosyalar in os.walk(yeni):
        for d in dizinler:
            os.chmod(os.path.join(kok, d), 0o755)
        for f in dosyalar:
            os.chmod(os.path.join(kok, f), 0o644)
    eski = vendor.with_name(vendor.name + ".eski")
    if eski.exists():
        shutil.rmtree(eski)
    if vendor.exists():
        vendor.rename(eski)
    yeni.rename(vendor)
    if eski.exists():
        shutil.rmtree(eski)
    print("Önizleme kütüphaneleri hazır: " + ", ".join(f"{k} {v}" for k, v in kayit.items()), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
