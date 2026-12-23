"""Beceriler: laboratuvar/sunucu/beceriler/<ad>/BECERI.md (YAML ön bilgi: ad, aciklama; gövde talimat;
klasörde betikler olabilir) + kişinin kendi becerileri (depo, `beceri` kaydı)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import gunluk

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None

BETIK_UZANTI = {".py", ".sh", ".lean", ".jl", ".m", ".tex", ".txt", ".md", ".json", ".yaml", ".yml", ".csv"}
BETIK_KARAKTER = 20000
TOPLAM_KARAKTER = 60000


def on_bilgi_coz(metin: str) -> tuple[dict, str]:
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---\s*\n?(.*)$", metin, re.S)
    if not m:
        return {}, metin
    ham, govde = m.group(1), m.group(2)
    bilgi: dict = {}
    if yaml is not None:
        try:
            y = yaml.safe_load(ham)
            if isinstance(y, dict):
                bilgi = y
        except Exception:
            bilgi = {}
    if not bilgi:
        for satir in ham.splitlines():
            if ":" in satir:
                a, d = satir.split(":", 1)
                bilgi[a.strip()] = d.strip().strip('"').strip("'")
    return bilgi, govde


class Beceriler:
    def __init__(self, ayar: dict, depo):
        self.dizin = Path(ayar.get("beceri_dizini") or "")
        self.depo = depo
        self._onbellek: dict[str, tuple[float, dict]] = {}

    def hazirlar(self) -> list[dict]:
        sonuc = []
        if not self.dizin.is_dir():
            return sonuc
        for d in sorted(self.dizin.iterdir()):
            md = d / "BECERI.md"
            if not d.is_dir() or not md.is_file():
                continue
            try:
                mt = md.stat().st_mtime
                onb = self._onbellek.get(str(md))
                if onb and onb[0] == mt:
                    sonuc.append(onb[1])
                    continue
                bilgi, govde = on_bilgi_coz(md.read_text(encoding="utf-8"))
                kayit = {"ad": str(bilgi.get("ad") or d.name), "aciklama": str(bilgi.get("aciklama") or "").strip(),
                         "govde": govde.strip(), "kaynak": "hazir", "dizin": str(d),
                         "betikler": sorted(str(p.relative_to(d)) for p in d.rglob("*")
                                            if p.is_file() and p.name != "BECERI.md" and not p.name.startswith("."))}
                self._onbellek[str(md)] = (mt, kayit)
                sonuc.append(kayit)
            except Exception as e:
                gunluk.uyari("beceri_okunamadi", hata=gunluk.hata_turu(e))
        return sonuc

    async def liste(self, user_id: int) -> list[dict]:
        kisisel = await self.depo.beceriler(user_id)
        adlar = {k["veri"].get("ad") for k in kisisel}
        sonuc = [{"ad": b["ad"], "aciklama": b["aciklama"], "kaynak": "hazir", "betikler": b["betikler"]}
                 for b in self.hazirlar() if b["ad"] not in adlar]
        sonuc += [{"ad": k["veri"].get("ad"), "aciklama": k["veri"].get("aciklama", ""), "kaynak": "kisisel",
                   "kimlik": k["kimlik"], "betikler": []} for k in kisisel]
        return sonuc

    async def ac(self, user_id: int, ad: str) -> Optional[dict]:
        for k in await self.depo.beceriler(user_id):
            if k["veri"].get("ad") == ad:
                return {"ad": ad, "aciklama": k["veri"].get("aciklama", ""), "govde": k["veri"].get("govde", ""),
                        "betikler": [], "kaynak": "kisisel"}
        for b in self.hazirlar():
            if b["ad"] == ad:
                d = Path(b["dizin"])
                betikler, toplam = [], 0
                for rel in b["betikler"]:
                    p = d / rel
                    girdi = {"yol": rel, "boyut": p.stat().st_size}
                    if p.suffix.lower() in BETIK_UZANTI and toplam < TOPLAM_KARAKTER:
                        try:
                            icerik = p.read_text(encoding="utf-8")[:BETIK_KARAKTER]
                            toplam += len(icerik)
                            girdi["icerik"] = icerik
                        except Exception:
                            pass
                    betikler.append(girdi)
                return {"ad": b["ad"], "aciklama": b["aciklama"], "govde": b["govde"], "betikler": betikler,
                        "kaynak": "hazir"}
        return None
