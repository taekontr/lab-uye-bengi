"""Tuval öğesi biçimleri: defter (ipynb), indirme dönüşümleri, defter hücresi çalıştırma yardımcıları.

Biçim sözleşmesi (araç işçisiyle ortak):
- defter: icerik = nbformat 4 JSON (ipynb). JSON değilse tek hücrelik Python kodu sayılır.
- grafik: icerik = Plotly figür JSON'u ({data, layout}); meta.bicim "svg" ise SVG metni; meta.png proje dizinine göre PNG yolu.
- sahne: icerik = tam HTML belge, ya da three.js kodu (THREE, scene, camera, renderer, controls, container hazır),
         meta.bicim "3dmol" ise molekül verisi (meta.molekul_bicim: pdb|xyz|sdf|mol2|cif), "plotly" ise Plotly JSON.
- belge: Markdown + LaTeX (meta.bicim "latex" ise LaTeX kaynağı); meta.pdf proje dizinine göre PDF yolu (pdf_derle).
- ispat: Lean 4 kaynağı.  kod: icerik kaynak kod, dil alanı dili söyler.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Optional

UZANTI = {"python": "py", "py": "py", "julia": "jl", "javascript": "js", "js": "js", "typescript": "ts", "c": "c",
          "cpp": "cpp", "c++": "cpp", "rust": "rs", "lean": "lean", "latex": "tex", "tex": "tex", "matlab": "m",
          "octave": "m", "bash": "sh", "sh": "sh", "r": "r", "html": "html", "json": "json", "markdown": "md",
          "md": "md", "fortran": "f90", "go": "go", "java": "java", "sql": "sql", "yaml": "yaml", "mathematica": "wl"}


def bos_defter() -> dict:
    return {"cells": [], "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}


def kod_hucresi(kod: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": kod}


def defter_coz(icerik: str) -> dict:
    try:
        nb = json.loads(icerik or "")
        if isinstance(nb, dict) and isinstance(nb.get("cells"), list):
            nb.setdefault("metadata", bos_defter()["metadata"])
            nb.setdefault("nbformat", 4)
            nb.setdefault("nbformat_minor", 5)
            return nb
        if isinstance(nb, list):
            d = bos_defter()
            for h in nb:
                if isinstance(h, dict):
                    d["cells"].append(h)
                elif isinstance(h, str):
                    d["cells"].append(kod_hucresi(h))
            return d
    except Exception:
        pass
    d = bos_defter()
    if (icerik or "").strip():
        d["cells"].append(kod_hucresi(icerik))
    return d


def kaynak(h: dict) -> str:
    s = h.get("source", "")
    return "".join(s) if isinstance(s, list) else str(s)


def ciktilari_yaz(h: dict, sonuc: dict, sayac: int) -> None:
    out = []
    if sonuc.get("stdout"):
        out.append({"output_type": "stream", "name": "stdout", "text": sonuc["stdout"]})
    if sonuc.get("stderr"):
        out.append({"output_type": "stream", "name": "stderr", "text": sonuc["stderr"]})
    for g in sonuc.get("gorseller") or []:
        try:
            p = Path(g)
            veri = base64.b64encode(p.read_bytes()).decode()
            tur = "image/svg+xml" if p.suffix.lower() == ".svg" else ("image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg")
                                                                      else "image/png")
            out.append({"output_type": "display_data", "data": {tur: veri if tur != "image/svg+xml" else p.read_text()},
                        "metadata": {}})
        except Exception:
            continue
    if sonuc.get("sonuc") is not None:
        out.append({"output_type": "execute_result", "execution_count": sayac,
                    "data": {"text/plain": str(sonuc["sonuc"])}, "metadata": {}})
    if sonuc.get("durum") not in ("tamam", None):
        out.append({"output_type": "error", "ename": str(sonuc.get("durum")), "evalue": str(sonuc.get("hata") or "")[:4000],
                    "traceback": [str(sonuc.get("hata") or "")[:4000]]})
    h["outputs"] = out
    h["execution_count"] = sayac


def guvenli_yol(kok: Path, rel: Optional[str]) -> Optional[Path]:
    if not rel:
        return None
    try:
        p = (kok / rel).resolve()
        if p.is_file() and kok.resolve() in p.parents:
            return p
    except Exception:
        return None
    return None


def uzanti(oge: dict) -> str:
    v = oge["veri"]
    tur = v.get("tur")
    meta = v.get("meta") or {}
    if tur == "defter":
        return "ipynb"
    if tur == "grafik":
        return "svg" if meta.get("bicim") == "svg" else "json"
    if tur == "sahne":
        return "html"
    if tur == "belge":
        return "tex" if meta.get("bicim") == "latex" else "md"
    if tur == "ispat":
        return "lean"
    if tur == "cad":
        return "zip"
    return UZANTI.get(str(v.get("dil") or "").lower(), "txt")


def defter_md(nb: dict) -> str:
    parcalar = []
    for h in nb.get("cells", []):
        if h.get("cell_type") == "markdown":
            parcalar.append(kaynak(h))
        elif h.get("cell_type") == "code":
            parcalar.append("```python\n" + kaynak(h) + "\n```")
            for o in h.get("outputs") or []:
                if o.get("output_type") == "stream":
                    t = o.get("text", "")
                    parcalar.append("```\n" + ("".join(t) if isinstance(t, list) else t) + "\n```")
                elif o.get("output_type") == "execute_result":
                    parcalar.append("```\n" + str((o.get("data") or {}).get("text/plain", "")) + "\n```")
    return "\n\n".join(parcalar)


async def pandoc(girdi: str, kaynak_bicim: str, hedef: str, pdf_motoru: Optional[str] = None) -> bytes:
    if not shutil.which("pandoc"):
        raise RuntimeError("pandoc yok")
    with tempfile.TemporaryDirectory() as d:
        g = Path(d) / "girdi"
        g.write_text(girdi, encoding="utf-8")
        cikti = Path(d) / f"cikti.{hedef}"
        komut = ["pandoc", "-f", kaynak_bicim, str(g), "-s", "-o", str(cikti)]
        if pdf_motoru:
            komut += ["--pdf-engine", pdf_motoru]
        p = await asyncio.create_subprocess_exec(*komut, cwd=d, stdout=asyncio.subprocess.DEVNULL,
                                                 stderr=asyncio.subprocess.PIPE)
        try:
            _, hata = await asyncio.wait_for(p.communicate(), timeout=120)
        except asyncio.TimeoutError:
            p.kill()
            raise RuntimeError("pandoc zaman aşımı")
        if p.returncode != 0 or not cikti.exists():
            raise RuntimeError("pandoc başarısız")
        return cikti.read_bytes()


def pdf_motoru() -> Optional[str]:
    for m in ("tectonic", "xelatex", "lualatex", "pdflatex"):
        if shutil.which(m):
            return m
    return None


async def latex_pdf(tex: str) -> bytes:
    motor = pdf_motoru()
    if not motor:
        raise RuntimeError("LaTeX motoru yok")
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "belge.tex").write_text(tex, encoding="utf-8")
        komut = [motor, "belge.tex"] if motor == "tectonic" else [motor, "-interaction=nonstopmode", "-halt-on-error", "belge.tex"]
        for _ in range(1 if motor == "tectonic" else 2):
            p = await asyncio.create_subprocess_exec(*komut, cwd=d, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
            try:
                await asyncio.wait_for(p.wait(), timeout=180)
            except asyncio.TimeoutError:
                p.kill()
                raise RuntimeError("LaTeX zaman aşımı")
        pdf = Path(d) / "belge.pdf"
        if not pdf.exists():
            raise RuntimeError("LaTeX derlenemedi")
        return pdf.read_bytes()


class Donusturulemez(Exception):
    pass


async def indir(oge: dict, bicim: str, proje_dizini: Path, html_uret) -> tuple[bytes, str, str]:
    """(baytlar, mime, uzantı). html_uret(oge, satir_ici=True) -> str."""
    v = oge["veri"]
    tur = v.get("tur")
    icerik = str(v.get("icerik") or "")
    meta = v.get("meta") or {}
    bicim = (bicim or uzanti(oge)).lower()
    if bicim == "ipynb":
        nb = defter_coz(icerik) if tur in ("defter", "kod") else None
        if nb is None:
            raise Donusturulemez("Bu öğe defter değil.")
        return json.dumps(nb, ensure_ascii=False, indent=1).encode(), "application/x-ipynb+json", "ipynb"
    if bicim == "py":
        if tur == "defter":
            nb = defter_coz(icerik)
            kod = "\n\n".join(f"# %% hücre {i + 1}\n" + kaynak(h) for i, h in enumerate(nb["cells"]) if h.get("cell_type") == "code")
            return kod.encode(), "text/x-python", "py"
        if tur == "kod":
            return icerik.encode(), "text/x-python", "py"
        raise Donusturulemez("Bu öğe Python koduna çevrilemez.")
    if bicim == "md":
        if tur == "defter":
            return defter_md(defter_coz(icerik)).encode(), "text/markdown", "md"
        if tur in ("belge", "kod", "ispat"):
            if tur == "belge":
                return icerik.encode(), "text/markdown", "md"
            return f"```{v.get('dil') or ('lean' if tur == 'ispat' else '')}\n{icerik}\n```\n".encode(), "text/markdown", "md"
        raise Donusturulemez("Bu öğe Markdown'a çevrilemez.")
    if bicim == "tex":
        if tur == "belge" and (meta.get("bicim") == "latex" or "\\documentclass" in icerik):
            return icerik.encode(), "application/x-tex", "tex"
        if tur in ("belge", "defter"):
            md = icerik if tur == "belge" else defter_md(defter_coz(icerik))
            try:
                return await pandoc(md, "markdown", "tex"), "application/x-tex", "tex"
            except Exception:
                raise Donusturulemez("LaTeX'e çevirmek için sunucuda pandoc gerekli.")
        if tur == "kod" and str(v.get("dil") or "").lower() in ("latex", "tex"):
            return icerik.encode(), "application/x-tex", "tex"
        raise Donusturulemez("Bu öğe LaTeX'e çevrilemez.")
    if tur == "cad" and bicim in ("zip", "step", "stp", "stl", "glb"):
        return cad_indir(v, bicim, proje_dizini)
    if bicim == "pdf":
        hazir = guvenli_yol(proje_dizini, meta.get("pdf"))
        if hazir:
            return hazir.read_bytes(), "application/pdf", "pdf"
        try:
            if tur == "belge" and (meta.get("bicim") == "latex" or "\\documentclass" in icerik):
                return await latex_pdf(icerik), "application/pdf", "pdf"
            if tur in ("belge", "defter"):
                md = icerik if tur == "belge" else defter_md(defter_coz(icerik))
                motor = pdf_motoru()
                if not motor:
                    raise RuntimeError("motor yok")
                return await pandoc(md, "markdown", "pdf", motor), "application/pdf", "pdf"
        except Exception:
            raise Donusturulemez("PDF üretilemedi: sunucuda pandoc ve bir LaTeX motoru gerekli (ya da pdf_derle aracını kullan).")
        raise Donusturulemez("Bu öğe PDF'e çevrilemez.")
    if bicim == "lean":
        if tur == "ispat" or str(v.get("dil") or "").lower() == "lean":
            return icerik.encode(), "text/plain", "lean"
        raise Donusturulemez("Bu öğe Lean kaynağı değil.")
    if bicim == "png":
        p = guvenli_yol(proje_dizini, meta.get("png"))
        if p:
            return p.read_bytes(), "image/png", "png"
        m = re.match(r"^data:image/png;base64,(.+)$", icerik.strip(), re.S)
        if m:
            return base64.b64decode(m.group(1)), "image/png", "png"
        raise Donusturulemez("Bu öğenin PNG hali yok.")
    if bicim == "svg" and tur == "grafik" and meta.get("bicim") == "svg":
        return icerik.encode(), "image/svg+xml", "svg"
    if bicim == "json" and tur in ("grafik", "sahne"):
        return icerik.encode(), "application/json", "json"
    if bicim == "html":
        if tur in ("sahne", "grafik", "belge") or str(v.get("dil") or "").lower() == "html":
            return html_uret(oge, satir_ici=True).encode(), "text/html; charset=utf-8", "html"
        raise Donusturulemez("Bu öğe HTML'e çevrilemez.")
    if bicim in ("txt", UZANTI.get(str(v.get("dil") or "").lower(), "")):
        return icerik.encode(), "text/plain; charset=utf-8", bicim
    raise Donusturulemez("Bu biçim desteklenmiyor.")


def cad_json(v: dict) -> dict:
    try:
        j = json.loads(str(v.get("icerik") or "{}"))
        return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def cad_dosyalari(v: dict) -> list[str]:
    """CAD öğesinin proje dizinine göre bütün dosya yolları (montaj + parçalar)."""
    j = cad_json(v)
    yollar: list[str] = []
    for d in [j.get("montaj") or {}] + [(p or {}).get("dosyalar") or {} for p in (j.get("parcalar") or [])]:
        if isinstance(d, dict):
            for y in d.values():
                if isinstance(y, str) and y and y not in yollar:
                    yollar.append(y)
    return yollar


def cad_indir(v: dict, bicim: str, proje_dizini: Path) -> tuple[bytes, str, str]:
    import io
    import zipfile
    j = cad_json(v)
    if bicim in ("step", "stp", "stl", "glb"):
        uz = "step" if bicim in ("step", "stp") else bicim
        montaj = j.get("montaj") or {}
        aday = montaj.get(uz) or montaj.get("stp" if uz == "step" else uz)
        if not aday:  # montaj dosyası yoksa tek parça
            for p in j.get("parcalar") or []:
                aday = ((p or {}).get("dosyalar") or {}).get(uz)
                if aday:
                    break
        yol = guvenli_yol(proje_dizini, aday)
        if not yol:
            raise Donusturulemez(f"Bu modelin {uz.upper()} dosyası yok.")
        mime = {"step": "model/step", "stl": "model/stl", "glb": "model/gltf-binary"}[uz]
        return yol.read_bytes(), mime, uz
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("model.json", json.dumps(j, ensure_ascii=False, indent=2))
        kod = (v.get("meta") or {}).get("kod")
        if kod:
            z.writestr("model.py", str(kod))
        for rel in cad_dosyalari(v):
            yol = guvenli_yol(proje_dizini, rel)
            if yol:
                z.write(yol, "dosyalar/" + yol.name)
    return tampon.getvalue(), "application/zip", "zip"
