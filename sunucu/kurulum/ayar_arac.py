#!/usr/bin/env python3
"""ayar.json ve kurulum durumu yardımcısı. Yalnız standart kütüphane (jq gerekmez).

  python3 ayar_arac.py al <nokta.yolu> [varsayilan]   değeri basar (metin olduğu gibi, diğerleri JSON)
  python3 ayar_arac.py kalici <nokta.yolu> <json>       ayar.json'a yazar ve durum/kurulum.json > ayar_ek'e kaydeder
  python3 ayar_arac.py uygula                           ayar_ek'i ayar.json'a yeniden uygular (kur.php ayarı yeniden yazdıysa)
  python3 ayar_arac.py durum_al <nokta.yolu> [vars.]    durum/kurulum.json'dan okur
  python3 ayar_arac.py durum_yaz <nokta.yolu> <json>    durum/kurulum.json'a yazar
  python3 ayar_arac.py denetle                          ayar.json kurulum için yeterli mi (bengi.kok, bengi.sir)

Kurulumun kendi kararları (seçilen modeller, kip, adres, bağlam) ayar_ek altında saklanır; kur.php aynı komutla
yeniden çalışıp ayar.json'u baştan yazsa da kararlar kaybolmaz.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from typing import Any

KOK = os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab")
AYAR = os.environ.get("LAB_AYAR", os.path.join(KOK, "ayar.json"))
DURUM = os.path.join(KOK, "durum", "kurulum.json")


def oku(yol: str) -> dict:
    try:
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}


def yaz_atomik(yol: str, veri: dict, kip: int = 0o600) -> None:
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    fd, gecici = tempfile.mkstemp(prefix=".ayar-", dir=os.path.dirname(yol) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.chmod(gecici, kip)
        os.replace(gecici, yol)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise


def al(d: dict, yol: str, vars_: Any = None) -> Any:
    cur: Any = d
    for p in [x for x in yol.split(".") if x]:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return vars_
    return cur


def koy(d: dict, yol: str, deger: Any) -> None:
    parcalar = [x for x in yol.split(".") if x]
    cur = d
    for p in parcalar[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}
        cur = cur[p]
    cur[parcalar[-1]] = deger


def birlestir(taban: dict, ust: dict) -> dict:
    s = copy.deepcopy(taban)
    for k, v in (ust or {}).items():
        if isinstance(v, dict) and isinstance(s.get(k), dict):
            s[k] = birlestir(s[k], v)
        else:
            s[k] = copy.deepcopy(v)
    return s


def ayar() -> dict:
    return oku(AYAR)


def durum() -> dict:
    return oku(DURUM)


def durum_yaz(yol: str, deger: Any) -> None:
    d = durum()
    koy(d, yol, deger)
    yaz_atomik(DURUM, d)


def kalici(yol: str, deger: Any) -> None:
    """Hem ayar.json'a hem kalıcı ek listesine yazar."""
    d = durum()
    ek = d.get("ayar_ek") if isinstance(d.get("ayar_ek"), dict) else {}
    koy(ek, yol, deger)
    d["ayar_ek"] = ek
    yaz_atomik(DURUM, d)
    a = ayar()
    koy(a, yol, deger)
    yaz_atomik(AYAR, a)


def uygula() -> None:
    ek = durum().get("ayar_ek")
    if isinstance(ek, dict) and ek:
        yaz_atomik(AYAR, birlestir(ayar(), ek))


def denetle() -> list[str]:
    a = ayar()
    eksik = []
    if not a:
        return ["ayar.json bulunamadı ya da okunamadı"]
    kok = str(al(a, "bengi.kok", "") or "")
    yerel_test = kok.startswith(("http://127.0.0.1", "http://localhost"))  # yalnız testlerde
    if not (kok.startswith("https://") or yerel_test):
        eksik.append("bengi.kok (https adresi)")
    if len(str(al(a, "bengi.sir", "") or "")) < 32:
        eksik.append("bengi.sir")
    return eksik


def _bas(d: Any) -> None:
    if d is None:
        return
    print(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    k = argv[1]
    if k == "al" and len(argv) >= 3:
        _bas(al(ayar(), argv[2], argv[3] if len(argv) > 3 else None))
    elif k == "durum_al" and len(argv) >= 3:
        _bas(al(durum(), argv[2], argv[3] if len(argv) > 3 else None))
    elif k == "kalici" and len(argv) >= 4:
        kalici(argv[2], json.loads(argv[3]))
    elif k == "durum_yaz" and len(argv) >= 4:
        durum_yaz(argv[2], json.loads(argv[3]))
    elif k == "uygula":
        uygula()
    elif k == "denetle":
        eksik = denetle()
        if eksik:
            print(", ".join(eksik))
            return 1
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
