"""Dışa aktarma: ZIP (sohbetler Markdown, defterler .ipynb, Tuval öğeleri kendi uzantısıyla, sonuç defteri md + tex,
proje notları). Yalnız isteyen kişinin kayıtları."""
from __future__ import annotations

import json
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Optional

from . import tuval as tv


def _ad(s: str, yedek: str = "adsiz") -> str:
    s = re.sub(r"[^\w\- ]+", "", str(s or ""), flags=re.UNICODE).strip().replace(" ", "_")
    return (s or yedek)[:60]


def sohbet_md(sohbet: dict, mesajlar: list[dict]) -> str:
    v = sohbet["veri"]
    satirlar = [f"# {v.get('baslik') or 'Sohbet'}", "", f"_Kimlik: {sohbet['kimlik']} · Son güncelleme: {sohbet['guncelleme']}_", ""]
    roller = {"kullanici": "Sen", "asistan": "Laboratuvar", "sistem": "Sistem"}
    for m in mesajlar:
        mv = m["veri"]
        satirlar.append(f"## {roller.get(mv.get('rol'), mv.get('rol'))}")
        if mv.get("effort") and mv.get("rol") == "asistan":
            satirlar.append(f"_effort: {mv.get('effort')} · durum: {mv.get('durum')}_")
        satirlar.append("")
        satirlar.append(str(mv.get("icerik") or ""))
        for a in mv.get("araclar") or []:
            satirlar.append("")
            satirlar.append(f"> **Araç {a.get('ad')}** ({a.get('durum')}): {a.get('ozet', '')}")
            girdi = a.get("girdi")
            if isinstance(girdi, dict) and isinstance(girdi.get("kod"), str):
                satirlar.append("")
                satirlar.append("```python\n" + girdi["kod"] + "\n```")
            if a.get("cikti_kisa"):
                satirlar.append("")
                satirlar.append("```\n" + str(a["cikti_kisa"]) + "\n```")
        satirlar.append("")
    return "\n".join(satirlar)


def sonuclar_md(sonuclar: list[dict]) -> str:
    satirlar = ["# Sonuç defteri", ""]
    for s in sonuclar:
        v = s["veri"]
        satirlar += [f"## {v.get('baslik')}", "", f"$${v.get('ifade')}$$", "", f"Rozet: **{v.get('rozet')}**", ""]
        if v.get("kanit"):
            satirlar += ["Kanıt:", "", str(v["kanit"]), ""]
    return "\n".join(satirlar)


def _tex_kac(s: str) -> str:
    tablo = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
             "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(tablo.get(c, c) for c in str(s))


def sonuclar_tex(sonuclar: list[dict]) -> str:
    govde = []
    for s in sonuclar:
        v = s["veri"]
        govde.append(f"\\subsection*{{{_tex_kac(v.get('baslik'))}}}\n\\[\n{v.get('ifade')}\n\\]\n"
                     f"\\noindent\\textit{{Rozet: {_tex_kac(v.get('rozet'))}}}\\par")
    return ("\\documentclass{article}\n\\usepackage[utf8]{inputenc}\n\\usepackage{amsmath,amssymb}\n"
            "\\begin{document}\n\\section*{Sonu\\c{c} defteri}\n" + "\n\n".join(govde) + "\n\\end{document}\n")


async def zip_olustur(depo, onizleyici, user_id: int, proje: Optional[str], proje_dizini) -> Path:
    projeler = {p["kimlik"]: p for p in await depo.projeler(user_id)}
    if proje and proje not in projeler:
        raise KeyError(proje)
    secili = [proje] if proje else list(projeler) + [None]
    gecici = tempfile.NamedTemporaryFile(prefix="lab-disa-", suffix=".zip", delete=False)
    gecici.close()
    yol = Path(gecici.name)
    kullanilan: set[str] = set()

    def benzersiz(ad: str) -> str:
        temel, n = ad, 2
        while ad in kullanilan:
            kok, nokta, uz = temel.rpartition(".")
            ad = f"{kok}_{n}.{uz}" if nokta else f"{temel}_{n}"
            n += 1
        kullanilan.add(ad)
        return ad

    with zipfile.ZipFile(yol, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for pid in secili:
            klasor = _ad(projeler[pid]["veri"].get("ad"), "proje") if pid else "projesiz"
            if pid:
                p = projeler[pid]["veri"]
                z.writestr(benzersiz(f"{klasor}/PROJE.md"), f"# {p.get('ad')}\n\n## Talimat\n\n{p.get('talimat') or ''}\n")
                notlar = await depo.not_oku(user_id, pid)
                if notlar:
                    z.writestr(benzersiz(f"{klasor}/notlar.md"), notlar)
                sonuclar = await depo.sonuclar(user_id, pid)
                if sonuclar:
                    z.writestr(benzersiz(f"{klasor}/sonuclar.md"), sonuclar_md(sonuclar))
                    z.writestr(benzersiz(f"{klasor}/sonuclar.tex"), sonuclar_tex(sonuclar))
            for s in await depo.sohbetler(user_id, pid, sinir=100000):
                mesajlar = await depo.mesajlar(user_id, s["kimlik"])
                ad = _ad(s["veri"].get("baslik"), "sohbet")
                z.writestr(benzersiz(f"{klasor}/sohbetler/{ad}-{s['kimlik'][:8]}.md"), sohbet_md(s, mesajlar))
                for t in await depo.tuvaller(user_id, s["kimlik"]):
                    tv_ad = _ad(t["veri"].get("ad"), t["veri"].get("tur") or "tuval")
                    uz = tv.uzanti(t)
                    try:
                        bayt, _, uz = await tv.indir(t, uz, proje_dizini(user_id, pid), onizleyici.belge)
                    except Exception:
                        bayt = str(t["veri"].get("icerik") or "").encode()
                    z.writestr(benzersiz(f"{klasor}/tuval/{tv_ad}-{t['kimlik'][:8]}.{uz}"), bayt)
        z.writestr("BENIOKU.txt", "Bengi Laboratuvarı dışa aktarımı.\nSohbetler Markdown, defterler Jupyter (.ipynb), "
                                  "sonuç defteri Markdown ve LaTeX olarak.\n")
    return yol
