#!/usr/bin/env python3
"""Sunucunun herkese açık adres adayları (en iyisi önce), her satıra bir ad.

Sıra: ayar.json'daki adres (sunucuya çözülüyorsa), sunucunun kendi DNS adı (Hostinger srvNNN.hstgr.cloud gibi;
hostname -f ve ters DNS), sonra <ip-tireli>.sslip.io ve <ip-tireli>.nip.io. Bir ad ancak sunucunun genel IPv4
adresine çözülüyorsa aday olur.

  python3 adres.py            adaylar
  python3 adres.py --ip       yalnız genel IPv4
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from urllib.parse import urlparse

AYAR = os.environ.get("LAB_AYAR", os.path.join(os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab"), "ayar.json"))


def genel_mi(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


def genel_ip() -> str:
    if os.environ.get("BENGI_GENEL_IP"):
        return os.environ["BENGI_GENEL_IP"]
    try:
        r = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"], capture_output=True, text=True, timeout=5)
        m = re.search(r"\bsrc\s+(\d+\.\d+\.\d+\.\d+)", r.stdout)
        if m and genel_mi(m.group(1)):
            return m.group(1)
    except Exception:
        pass
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip", "https://icanhazip.com"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8"}), timeout=8) as r:
                ip = r.read().decode().strip()
                if genel_mi(ip):
                    return ip
        except Exception:
            continue
    return ""


def cozumle(ad: str) -> set[str]:
    try:
        return {a[4][0] for a in socket.getaddrinfo(ad, 443, socket.AF_INET, socket.SOCK_STREAM)}
    except Exception:
        return set()


def gecerli_ad(ad: str) -> bool:
    ad = ad.strip().rstrip(".").lower()
    if not ad or "." not in ad or len(ad) > 253 or ad.endswith((".local", ".localdomain", ".internal", ".lan")):
        return False
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ad):
        return False
    return all(re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", p) for p in ad.split("."))


def adaylar(ip: str) -> list[str]:
    ham: list[str] = []
    try:
        a = json.load(open(AYAR, encoding="utf-8")).get("adres") or ""
        if a:
            ham.append(urlparse(a if "://" in a else "https://" + a).hostname or "")
    except Exception:
        pass
    ham.append(socket.getfqdn())
    try:
        ham.append(subprocess.run(["hostname", "-f"], capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        pass
    try:
        ham.append(socket.gethostbyaddr(ip)[0])
    except Exception:
        pass
    sonuc: list[str] = []
    for ad in ham:
        ad = (ad or "").strip().rstrip(".").lower()
        if ad in sonuc or not gecerli_ad(ad) or ad.endswith((".sslip.io", ".nip.io")):
            continue
        if ip in cozumle(ad):
            sonuc.append(ad)
    tireli = ip.replace(".", "-")
    for alan in ("sslip.io", "nip.io"):
        sonuc.append(f"{tireli}.{alan}")
    return sonuc


def main() -> int:
    ip = genel_ip()
    if not ip:
        print("HATA: sunucunun genel IPv4 adresi bulunamadı.", file=sys.stderr)
        return 1
    if "--ip" in sys.argv:
        print(ip)
        return 0
    for a in adaylar(ip):
        print(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
