"""Dosya hattı uçtan uca: gerçek PDF (reportlab), arXiv LaTeX arşivi, metin katmanı olmayan sayfa (OCR), veri
dosyaları, gömme + BM25 + denklem araması, kişiye göre yalıtım, arXiv/DOI indirme (sahte HTTP)."""
from __future__ import annotations

import gzip
import io
import json
import math
import struct
import tarfile
from pathlib import Path

import httpx
import pytest

from lab.dosya_hatti import DosyaHatti
from lab.dosya_hatti import parcala as pc
from lab.model import ModelIstemcisi

TEX = r"""\documentclass{article}
\title{Spin Zincirlerinde Taban Durumu}
\author{Ayşe Yazar \and Burak Bilim}
\date{2021}
\begin{document}\maketitle
\begin{abstract}Heisenberg spin zincirinin taban durum enerjisini inceliyoruz.\end{abstract}
\section{Giriş} % bu bir yorum, görünmemeli
Spin zincirleri yoğun madde fiziğinin temel modelidir \cite{bethe}. \input{model}
\section{Sonuçlar}
Bethe çözümü taban durumu enerjisini verir:
\begin{equation} E_0/N = J\left(\frac{1}{4} - \ln 2\right) \label{eq:bethe} \end{equation}
\end{document}
"""
MODEL_TEX = r"""\section{Model}
Hamiltoniyen
\begin{equation} H = J \sum_{i=1}^{N} \vec S_i \cdot \vec S_{i+1} \label{eq:h} \end{equation}
biçimindedir."""


def arsiv() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for ad, ic in (("ms.tex", TEX), ("model.tex", MODEL_TEX), ("../kacak.tex", "kötü")):
            d = ic.encode()
            ti = tarfile.TarInfo(ad)
            ti.size = len(d)
            t.addfile(ti, io.BytesIO(d))
    return buf.getvalue()


def pdf_uret(yol: Path, bos_sayfa: bool = False) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(yol), pagesize=A4)
    for s in range(1, 6):
        c.setFont("Helvetica", 9)
        c.drawString(72, 810, "Physical Review Tests 12")
        c.drawString(300, 30, str(s))
        y = 760
        if s == 1:
            c.setFont("Helvetica-Bold", 20)
            c.drawString(72, y, "Harmonic Oscillator Spectra")
            y -= 40
        c.setFont("Helvetica-Bold", 14)
        c.drawString(72, y, f"{s} Section {['Intro', 'Model', 'Spectrum', 'Numerics', 'Outlook'][s - 1]}")
        y -= 24
        c.setFont("Helvetica", 11)
        for i in range(25):
            c.drawString(72, y, f"Line {i}: the oscillator energies scale linearly with the quantum num-")
            y -= 14
            c.drawString(72, y, "ber and the frequency of the trap (3.2)")
            y -= 14
            if y < 80:
                break
        c.showPage()
    if bos_sayfa:
        c.setFillColorRGB(0.1, 0.1, 0.1)
        c.rect(100, 400, 300, 200, fill=1)       # yalnız çizim, metin katmanı yok
        c.showPage()
    c.save()


def gomme_tasiyici():
    """Sahte /embeddings: metindeki birkaç anahtar kelimeye göre basit vektör."""
    anahtarlar = ["spin", "hamilton", "oscillator", "energy", "enerji", "bethe", "trap"]

    def islem(istek: httpx.Request) -> httpx.Response:
        if istek.url.path.endswith("/embeddings"):
            g = json.loads(istek.content)
            veri = []
            for i, t in enumerate(g["input"]):
                t = t.lower()
                v = [float(t.count(a)) + 0.01 for a in anahtarlar]
                veri.append({"index": i, "embedding": v})
            return httpx.Response(200, json={"data": veri})
        return httpx.Response(404)
    return httpx.MockTransport(islem)


@pytest.fixture
def dh_ayar(lab_ayar, sahte):
    lab_ayar["modeller"]["ocr"] = {"url": sahte.url, "ad": "lab-ocr", "acik": True}
    lab_ayar["modeller"]["gomme"] = {"url": "http://gomme.test/v1", "ad": "lab-gomme"}
    return lab_ayar


async def test_latex_arsivi_uctan_uca(dh_ayar, sahte, tmp_path):
    sahte.kural(sistem="research card", metin="**Başlık:** Spin Zincirlerinde Taban Durumu\n**Yazarlar:** Ayşe Yazar, "
                                              "Burak Bilim\n**Yıl:** 2021\n**Ana iddia:** Bethe enerjisi\n" + "x" * 60)
    sahte.kural(sistem="Summarize each numbered section", json={"ozetler": [{"no": 1, "ozet": "Giriş özeti"},
                                                                          {"no": 3, "ozet": "Sonuç özeti"}]})
    model = ModelIstemcisi(dh_ayar)
    dh = DosyaHatti(dh_ayar, model, tmp_path / "veri")
    dh.transport = gomme_tasiyici()
    p = tmp_path / "src.tar.gz"
    p.write_bytes(arsiv())
    r = await dh.isle(7, "proj", "d1", p, "src.tar.gz", model, None)
    assert r["durum"] == "hazir" and r["tur"] == "arxiv-latex", r
    assert "Spin Zincirlerinde" in r["kart"]
    assert not (tmp_path / "kacak.tex").exists() and not (tmp_path / "veri" / "dizin" / "7" / "kacak.tex").exists()
    tam = (tmp_path / "veri" / "dizin" / "7" / "d1" / "tam.md").read_text()
    assert "bu bir yorum" not in tam and "## Model" in tam and "\\label{eq:h}" in tam, "\\input birleşmeli"
    liste = await dh.bolum(7, "d1", "liste")
    assert "Giriş özeti" in liste and "Model" in liste
    b = await dh.bolum(7, "d1", "Sonuç")
    assert "\\ln 2" in b
    sonuc = await dh.ara(7, "proj", "Bethe taban durumu enerjisi", 3)
    assert sonuc and sonuc[0]["dosya"] == "d1" and sonuc[0]["ad"] == "src.tar.gz"
    d = await dh.denklem_bul(7, None, r"H=J\sum_{i=1}^N \mathbf{S}_i\cdot\mathbf{S}_{i+1}", 2)
    assert d and d[0]["etiket"] == "eq:h" and d[0]["puan"] > 0.4
    # Yalıtım: başka kullanıcı hiçbir şey görmez
    assert await dh.ara(8, None, "Bethe", 5) == []
    assert await dh.kart(8, "d1") is None
    assert await dh.denklem_bul(8, None, "H=J", 5) == []
    await dh.sil(7, "d1")
    assert await dh.kart(7, "d1") is None
    await model.kapat()


async def test_pdf_temizlik_ocr_ve_parcalar(dh_ayar, sahte, tmp_path):
    sahte.kural(icerir="Transcribe this page", metin="## Ek\nTahtadaki denklem: $$E = mc^2$$ (A.1)")
    sahte.kural(sistem="Summarize each numbered section", json={"ozetler": []})
    sahte.kural(sistem="research card", metin="Kart: harmonik osilatör makalesi " + "y" * 80)
    model = ModelIstemcisi(dh_ayar)
    dh = DosyaHatti(dh_ayar, model, tmp_path / "veri")
    dh.transport = gomme_tasiyici()
    p = tmp_path / "a.pdf"
    pdf_uret(p, bos_sayfa=True)
    r = await dh.isle(3, None, "p1", p, "a.pdf", model, None)
    assert r["durum"] == "hazir" and r["sayfa_sayisi"] == 6, r
    tam = (tmp_path / "veri" / "dizin" / "3" / "p1" / "tam.md").read_text()
    assert "Physical Review Tests" not in tam, "tekrarlanan üst bilgi silinmeli"
    assert "number and" in tam or "number" in tam
    assert "num-\nber" not in tam, "tireyle bölünmüş kelime birleşmeli"
    assert "(3.2)" in tam, "denklem numarası korunmalı"
    assert "E = mc^2" in tam, "metin katmanı olmayan sayfa OCR ile okunmalı"
    assert "## Harmonic Oscillator Spectra" in tam
    # Parçalar: 800 ile 1500 token, bölüm sınırına saygılı, üst üste binen
    bl = pc.bolumler(tam)
    parcalar = pc.parcala(tam, bl, [])
    for x in parcalar[:-1]:
        assert pc.token(x["metin"]) <= 1500 * 1.35
    oku = await dh.oku(3, "p1", 0, 2)
    assert "[parça 0, s.1" in oku
    s = await dh.ara(3, None, "oscillator trap frequency", 3)
    assert s and s[0]["sayfa"] is not None
    await model.kapat()


async def test_ocr_yoksa_okunamadi_listesi(lab_ayar, tmp_path):
    lab_ayar["modeller"]["ocr"] = {"url": "", "acik": False}
    dh = DosyaHatti(lab_ayar, None, tmp_path / "veri")
    p = tmp_path / "a.pdf"
    pdf_uret(p, bos_sayfa=True)
    r = await dh.isle(3, None, "p1", p, "a.pdf", None, None)
    assert r["durum"] == "hazir" and "Okunamayan sayfalar: 6" in r["kart"]


def test_parcalar_denklemi_bolmez():
    govde = "\n\n".join(f"Paragraf {i}. " + "kelime " * 120 for i in range(12))
    denklem = "\\begin{equation}\n" + " + ".join(f"a_{{{i}}} x^{{{i}}}" for i in range(400)) + "\n\\end{equation}"
    metin = "## Bölüm\n" + govde + "\n\n" + denklem + "\n\n" + govde + "\n## İkinci\nkısa bölüm metni"
    bl = pc.bolumler(metin)
    parcalar = pc.parcala(metin, bl, [])
    assert len(parcalar) >= 4
    for p in parcalar:
        assert p["metin"].count("\\begin{equation}") == p["metin"].count("\\end{equation}"), "denklem ortadan bölündü"
    assert any(p["bolum"] == "İkinci" for p in parcalar), "bölüm sınırı korunmalı"
    assert all(p["bolum"] != "İkinci" or "Paragraf" not in p["metin"] for p in parcalar)
    # üst üste binme
    ayni_bolum = [p for p in parcalar if p["bolum"] == "Bölüm"]
    assert any(a["son"] > b["bas"] for a, b in zip(ayni_bolum, ayni_bolum[1:]))
    assert pc.normallestir(r"\dfrac{a}{b} \, + \left( x \right)") == pc.normallestir(r"\frac{a}{b}+(x)")


async def test_veri_dosyalari(lab_ayar, tmp_path):
    import numpy as np
    dh = DosyaHatti(lab_ayar, None, tmp_path / "veri")
    csv = tmp_path / "olcum.csv"
    csv.write_text("t,x,etiket\n0,1.5,a\n1,2.5,b\n2,3.5,a\n")
    r = await dh.isle(1, None, "c1", csv, "olcum.csv", None, None)
    assert r["durum"] == "hazir" and "3 satır, 3 sütun" in await dh.oku(1, "c1", 0, 1)
    npy = tmp_path / "a.npy"
    np.save(npy, np.arange(12.0).reshape(3, 4))
    r = await dh.isle(1, None, "n1", npy, "a.npy", None, None)
    assert r["durum"] == "hazir" and "(3, 4)" in await dh.oku(1, "n1", 0, 1)
    fits = tmp_path / "a.fits"
    kartlar = ["SIMPLE  =                    T", "BITPIX  =                  -32", "NAXIS   =                    2",
               "NAXIS1  =                    2", "NAXIS2  =                    2", "OBJECT  = 'M31     '", "END"]
    baslik = "".join(k.ljust(80) for k in kartlar).ljust(2880).encode()
    fits.write_bytes(baslik + struct.pack(">4f", 1, 2, 3, 4).ljust(2880, b"\0"))
    r = await dh.isle(1, None, "f1", fits, "a.fits", None, None)
    assert r["durum"] == "hazir" and "M31" in await dh.oku(1, "f1", 0, 1)
    kod = tmp_path / "s.py"
    kod.write_text("def f(x):\n    return x**2\n")
    r = await dh.isle(1, None, "k1", kod, "s.py", None, None)
    assert r["durum"] == "hazir" and "return x**2" in await dh.oku(1, "k1", 0, 1)
    gorsel = tmp_path / "tahta.png"
    gorsel.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    r = await dh.isle(1, None, "g1", gorsel, "tahta.png", None, None)
    assert r["durum"] == "hata" and "görsel model" in r["hata"]


async def test_docx_pandoc(lab_ayar, tmp_path):
    import shutil
    import subprocess
    if not shutil.which("pandoc"):
        pytest.skip("pandoc yok")
    md = tmp_path / "a.md"
    md.write_text("# Başlık\n\nMetin ve $a^2+b^2=c^2$ denklemi.\n\n## Alt bölüm\n\nDaha fazla.\n")
    docx = tmp_path / "a.docx"
    subprocess.run(["pandoc", str(md), "-o", str(docx)], check=True)
    dh = DosyaHatti(lab_ayar, None, tmp_path / "veri")
    r = await dh.isle(1, None, "w1", docx, "a.docx", None, None)
    assert r["durum"] == "hazir" and r["tur"] == "docx"
    metin = await dh.oku(1, "w1", 0, 3)
    assert "a^{2}" in metin and "Alt bölüm" in metin


async def test_arxiv_ve_doi_indirme(lab_ayar, tmp_path):
    kaynak = arsiv()
    pdf = tmp_path / "oa.pdf"
    pdf_uret(pdf)

    def islem(r: httpx.Request) -> httpx.Response:
        u = str(r.url)
        if "export.arxiv.org/api/query" in u:
            return httpx.Response(200, text="<feed><entry><title>Spin Zincirleri\n Makalesi</title></entry></feed>")
        if "export.arxiv.org/e-print/2101.00001" in u:
            return httpx.Response(200, content=kaynak)
        if "api.openalex.org/works/doi:10.1000/xyz" in u:
            return httpx.Response(200, json={"display_name": "Açık Makale", "best_oa_location":
                                             {"pdf_url": "https://depo.example.org/oa.pdf", "landing_page_url": "x"}})
        if u == "https://depo.example.org/oa.pdf":
            return httpx.Response(200, content=pdf.read_bytes())
        return httpx.Response(404)
    dh = DosyaHatti(lab_ayar, None, tmp_path / "veri")
    dh.transport = httpx.MockTransport(islem)
    yol, ad = await dh.arxiv_getir("arXiv:2101.00001", tmp_path / "dosyalar")
    assert yol.name == "arxiv_2101.00001.tar.gz" and ad == "arXiv 2101.00001: Spin Zincirleri Makalesi"
    r = await dh.isle(1, None, "x1", yol, ad, None, None)
    assert r["durum"] == "hazir" and r["tur"] == "arxiv-latex"
    yol, ad = await dh.arxiv_getir("https://doi.org/10.1000/xyz", tmp_path / "dosyalar")
    assert yol.suffix == ".pdf" and "Açık Makale" in ad
    with pytest.raises(RuntimeError):
        await dh.arxiv_getir("bilinmeyen kimlik", tmp_path / "dosyalar")
