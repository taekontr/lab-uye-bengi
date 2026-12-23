"""Dosyayı metne çevirme: tür algılama, arXiv LaTeX kaynağı, PDF (PyMuPDF + OCR), docx/odt (pandoc), veri dosyaları
(CSV, HDF5, FITS, npy/npz) şema özeti, görsel (OCR), düz metin/kod. Çıktı Markdown benzeri metindir: başlıklar `## `,
matematik LaTeX olarak korunur."""
from __future__ import annotations

import asyncio
import base64
import csv
import gzip
import io
import json
import re
import shutil
import statistics
import tarfile
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Optional

METIN_UZANTI = {".txt", ".md", ".markdown", ".rst", ".py", ".jl", ".m", ".c", ".h", ".cpp", ".hpp", ".rs", ".go",
                ".java", ".js", ".ts", ".r", ".sh", ".f90", ".f", ".lean", ".json", ".yaml", ".yml", ".toml", ".xml",
                ".html", ".htm", ".ipynb", ".wl", ".nb", ".sage", ".gp", ".mpl", ".bib", ".bbl", ".log", ".cfg", ".ini"}
GORSEL_UZANTI = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
EN_COK_ARSIV = 300 * 1024 * 1024
EN_COK_UYE = 5000


@dataclass
class Belge:
    tur: str
    metin: str = ""
    baslik: str = ""
    yazarlar: str = ""
    yil: str = ""
    sayfa_sayisi: Optional[int] = None
    sayfa_baslari: list[tuple[int, int]] = field(default_factory=list)    # (sayfa no, metindeki başlangıç)
    okunamayan: list[int] = field(default_factory=list)
    veri_ozeti: bool = False
    notlar: list[str] = field(default_factory=list)


def tur_algila(yol: Path, ad: str = "") -> str:
    ad = (ad or yol.name).lower()
    with open(yol, "rb") as f:
        bas = f.read(600)
    if bas.startswith(b"%PDF-"):
        return "pdf"
    if bas[:2] == b"\x1f\x8b":
        return "gz"
    if len(bas) > 262 and bas[257:262] == b"ustar":
        return "tar"
    if bas.startswith(b"\x89HDF\r\n\x1a\n"):
        return "hdf5"
    if bas.startswith(b"SIMPLE  ="):
        return "fits"
    if bas.startswith(b"\x93NUMPY"):
        return "npy"
    if bas.startswith(b"\x89PNG") or bas[:3] == b"\xff\xd8\xff" or bas[:4] in (b"RIFF", b"GIF8") or bas[:2] == b"BM":
        return "gorsel"
    if bas.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(yol) as z:
                adlar = set(z.namelist())
            if "word/document.xml" in adlar:
                return "docx"
            if "content.xml" in adlar and "mimetype" in adlar:
                return "odt"
            if ad.endswith(".npz"):
                return "npz"
            return "zip"
        except zipfile.BadZipFile:
            return "ikili"
    uz = Path(ad).suffix
    if uz in (".tex", ".ltx", ".sty", ".cls"):
        return "tex"
    if uz in (".csv", ".tsv"):
        return "csv"
    if uz in (".h5", ".hdf5", ".hdf"):
        return "hdf5"
    if uz in (".fits", ".fit", ".fts"):
        return "fits"
    if uz in GORSEL_UZANTI:
        return "gorsel"
    try:
        bas.decode("utf-8")
        metin_mi = True
    except UnicodeDecodeError:
        metin_mi = bas.count(b"\x00") == 0 and sum(32 <= c < 127 or c in (9, 10, 13) for c in bas) > 0.9 * len(bas)
    if metin_mi:
        if b"\\documentclass" in bas or b"\\begin{document}" in bas or b"\\section" in bas:
            return "tex"
        return "metin"
    return "ikili"


# ---------------------------------------------------------------------- LaTeX
def yorumlari_sil(tex: str) -> str:
    satirlar = []
    for s in tex.splitlines():
        m = re.search(r"(?<!\\)%", s)
        if m:
            s = s[:m.start()]
            if not s.strip():
                continue
        satirlar.append(s)
    return "\n".join(satirlar)


def _tex_oku(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def tex_birlestir(ana: Path, kok: Path, derinlik: int = 0, gorulen: Optional[set] = None) -> str:
    """\\input / \\include / \\subfile içeriklerini yerine koyar (döngü ve derinlik korumalı, kökten çıkmaz)."""
    gorulen = gorulen if gorulen is not None else set()
    gorulen.add(ana.resolve())
    tex = yorumlari_sil(_tex_oku(ana))
    if derinlik > 12:
        return tex

    def degistir(m: re.Match) -> str:
        ad = m.group(2).strip()
        adaylar = [ad, ad + ".tex"]
        for a in adaylar:
            for taban in (ana.parent, kok):
                p = (taban / a).resolve()
                if p.is_file() and (kok.resolve() in p.parents or p.parent == kok.resolve()) and p not in gorulen:
                    return "\n" + tex_birlestir(p, kok, derinlik + 1, gorulen) + "\n"
        return ""
    return re.sub(r"\\(input|include|subfile)\s*\{([^}]+)\}", degistir, tex)


def ana_tex_bul(dizin: Path) -> Optional[Path]:
    adaylar = []
    for p in dizin.rglob("*.tex"):
        try:
            t = _tex_oku(p)
        except Exception:
            continue
        if "\\documentclass" in t:
            puan = (2 if "\\begin{document}" in t else 0) + (1 if p.stem.lower() in ("main", "ms", "paper", "article")
                                                           else 0) + len(t) / 1e6
            adaylar.append((puan, p))
    if adaylar:
        return max(adaylar, key=lambda x: x[0])[1]
    tumu = sorted(dizin.rglob("*.tex"), key=lambda p: p.stat().st_size, reverse=True)
    return tumu[0] if tumu else None


def _arg(tex: str, komut: str) -> str:
    m = re.search(r"\\" + komut + r"\s*(?:\[[^\]]*\])?\s*\{", tex)
    if not m:
        return ""
    i, derin, bas = m.end(), 1, m.end()
    while i < len(tex) and derin:
        if tex[i] == "{" and tex[i - 1] != "\\":
            derin += 1
        elif tex[i] == "}" and tex[i - 1] != "\\":
            derin -= 1
        i += 1
    return tex[bas:i - 1]


def _sade(s: str) -> str:
    s = re.sub(r"\\(thanks|footnote)\s*\{[^{}]*\}", "", s)
    s = re.sub(r"\\(textbf|textit|emph|mathrm|text)\{([^{}]*)\}", r"\2", s)
    s = s.replace("\\\\", ", ").replace("\\and", ",")
    s = re.sub(r"\\[a-zA-Z]+\*?", " ", s)
    s = re.sub(r"[{}]", "", s)
    return re.sub(r"\s+", " ", s).strip(" ,")


def latex_metne(tex: str) -> Belge:
    baslik = _sade(_arg(tex, "title"))
    yazarlar = ", ".join(y for y in (_sade(_arg(tex[m.start():], "author"))
                                     for m in re.finditer(r"\\author\b", tex)) if y)
    govde = tex
    m = re.search(r"\\begin\{document\}", tex)
    if m:
        govde = tex[m.end():]
    govde = re.sub(r"\\end\{document\}.*", "", govde, flags=re.S)
    govde = re.sub(r"\\begin\{abstract\}", "\n## Abstract\n", govde)
    govde = re.sub(r"\\end\{abstract\}", "\n", govde)
    for komut, isaret in (("part", "# "), ("chapter", "# "), ("section", "## "), ("subsection", "### "),
                          ("subsubsection", "#### "), ("paragraph", "##### ")):
        govde = re.sub(r"\\" + komut + r"\*?\s*(\[[^\]]*\])?\s*\{((?:[^{}]|\{[^{}]*\})*)\}",
                       lambda mm, i=isaret: "\n" + i + _sade(mm.group(2)) + "\n", govde)
    govde = re.sub(r"\\(maketitle|tableofcontents|newpage|clearpage|bigskip|medskip|smallskip|noindent)\b", "", govde)
    govde = re.sub(r"\\cite[pt]?\*?\s*(\[[^\]]*\])?\{([^}]*)\}", r"[\2]", govde)
    govde = re.sub(r"\\(eqref|ref)\{([^}]*)\}", r"(\2)", govde)
    govde = re.sub(r"\\begin\{(itemize|enumerate|description)\}|\\end\{(itemize|enumerate|description)\}", "", govde)
    govde = re.sub(r"\\item\s*(\[[^\]]*\])?", "\n- ", govde)
    govde = re.sub(r"\\(textbf|textit|emph|underline)\{([^{}]*)\}", r"\2", govde)
    govde = re.sub(r"\n{3,}", "\n\n", govde)
    if baslik:
        govde = f"# {baslik}\n\n" + govde
    yil = ""
    my = re.search(r"\\date\{[^}]*?((?:19|20)\d\d)", tex)
    if my:
        yil = my.group(1)
    return Belge(tur="latex", metin=govde.strip(), baslik=baslik, yazarlar=yazarlar, yil=yil)


def arsiv_ac(yol: Path, hedef: Path) -> None:
    """tar / tar.gz arşivini güvenle açar: yol aşımı, bağlantı ve boyut sınırı denetimi."""
    toplam = 0
    with tarfile.open(yol, "r:*") as t:
        uyeler = t.getmembers()
        if len(uyeler) > EN_COK_UYE:
            raise ValueError("Arşivde çok fazla dosya var.")
        hedef_r = hedef.resolve()
        for u in uyeler:
            if not u.isfile():
                continue
            if u.name.startswith("/") or ".." in Path(u.name).parts:
                continue
            p = (hedef / u.name).resolve()
            if hedef_r not in p.parents:
                continue
            toplam += u.size
            if toplam > EN_COK_ARSIV:
                raise ValueError("Arşiv açılınca çok büyük.")
            p.parent.mkdir(parents=True, exist_ok=True)
            f = t.extractfile(u)
            if f is None:
                continue
            with open(p, "wb") as o:
                shutil.copyfileobj(f, o)


def arxiv_kaynagi_metne(yol: Path, calisma: Path) -> Belge:
    calisma.mkdir(parents=True, exist_ok=True)
    tur = tur_algila(yol)
    if tur == "gz":
        with gzip.open(yol, "rb") as g:
            veri = g.read(EN_COK_ARSIV + 1)
        if len(veri) > EN_COK_ARSIV:
            raise ValueError("Arşiv çok büyük.")
        ic = calisma / "ic"
        ic.write_bytes(veri)
        if veri.startswith(b"%PDF-"):
            raise _AslindaPdf(ic)
        if len(veri) > 262 and veri[257:262] == b"ustar":
            arsiv_ac(ic, calisma / "kaynak")
        else:
            (calisma / "kaynak").mkdir(exist_ok=True)
            (calisma / "kaynak" / "ana.tex").write_bytes(veri)
    elif tur == "tar":
        arsiv_ac(yol, calisma / "kaynak")
    elif tur == "zip":
        with zipfile.ZipFile(yol) as z:
            kok = (calisma / "kaynak").resolve()
            toplam = 0
            for u in z.infolist()[:EN_COK_UYE]:
                if u.is_dir() or u.filename.startswith("/") or ".." in Path(u.filename).parts:
                    continue
                toplam += u.file_size
                if toplam > EN_COK_ARSIV:
                    raise ValueError("Arşiv açılınca çok büyük.")
                p = (kok / u.filename).resolve()
                if kok not in p.parents:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                with z.open(u) as f, open(p, "wb") as o:
                    shutil.copyfileobj(f, o)
    else:
        raise ValueError("arXiv kaynağı tanınmadı.")
    kok = calisma / "kaynak"
    ana = ana_tex_bul(kok)
    if ana is None:
        raise ValueError("Arşivde .tex dosyası yok.")
    tex = tex_birlestir(ana, kok)
    b = latex_metne(tex)
    bbl = sorted(kok.rglob("*.bbl"))
    if bbl:
        b.metin += "\n\n## References\n" + re.sub(r"\\bibitem(\[[^\]]*\])?\{([^}]*)\}", r"\n- [\2] ",
                                                    yorumlari_sil(_tex_oku(bbl[0])))
    b.tur = "arxiv-latex"
    return b


class _AslindaPdf(Exception):
    def __init__(self, yol: Path):
        super().__init__("pdf")
        self.yol = yol


# ---------------------------------------------------------------------- PDF
GorselOku = Callable[[bytes, str], Awaitable[Optional[str]]]


def _bozuk_oran(t: str) -> float:
    if not t:
        return 1.0
    kotu = sum(1 for ch in t if ch == "\ufffd" or 0xE000 <= ord(ch) <= 0xF8FF or (ord(ch) < 32 and ch not in "\n\t\r"))
    return kotu / max(1, len(t))


def _sayfa_md(sayfa, govde_boyut: float) -> str:
    """Bir PDF sayfasını yazı boyutuna göre başlıkları işaretleyerek metne çevirir."""
    d = sayfa.get_text("dict")
    satirlar = []
    for blok in d.get("blocks", []):
        if blok.get("type") != 0:
            continue
        for line in blok.get("lines", []):
            spans = line.get("spans", [])
            metin = "".join(s.get("text", "") for s in spans).strip()
            if not metin:
                continue
            boyut = max((s.get("size", 0) for s in spans), default=0)
            kalin = all((s.get("flags", 0) & 16) for s in spans if s.get("text", "").strip())
            baslik = None
            if len(metin) < 120 and not metin.endswith((".", ",", ";")) and re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]", metin):
                if boyut >= govde_boyut * 1.35:
                    baslik = "## "
                elif boyut >= govde_boyut * 1.15 or (kalin and re.match(r"^(\d+(\.\d+)*\.?|[IVX]+\.)\s+\S", metin)):
                    baslik = "### "
            satirlar.append((baslik + metin) if baslik else metin)
    return "\n".join(satirlar)


async def pdf_metne(yol: Path, gorsel_oku: Optional[GorselOku], ilerleme) -> Belge:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    belge = Belge(tur="pdf")
    with fitz.open(yol) as d:
        belge.sayfa_sayisi = d.page_count
        meta = d.metadata or {}
        belge.baslik = (meta.get("title") or "").strip()
        belge.yazarlar = (meta.get("author") or "").strip()
        m = re.search(r"((?:19|20)\d\d)", meta.get("creationDate") or "")
        belge.yil = m.group(1) if m else ""
        boyutlar: Counter = Counter()
        for i, s in enumerate(d):
            if i >= 30:
                break
            for blok in s.get_text("dict").get("blocks", []):
                for line in blok.get("lines", []):
                    for sp in line.get("spans", []):
                        boyutlar[round(sp.get("size", 0), 1)] += len(sp.get("text", ""))
        govde = boyutlar.most_common(1)[0][0] if boyutlar else 10.0
        sayfalar: list[str] = []
        for i, s in enumerate(d):
            ham = s.get_text()
            metin = _sayfa_md(s, govde)
            resim_var = bool(s.get_images())
            gerek_ocr = (len(ham.strip()) < 40 and (resim_var or True)) or _bozuk_oran(ham) > 0.02
            if gerek_ocr:
                okunan = None
                if gorsel_oku is not None:
                    if ilerleme:
                        await ilerleme(f"sayfa {i + 1} görüntüden okunuyor")
                    pix = s.get_pixmap(dpi=150)
                    okunan = await gorsel_oku(pix.tobytes("png"), "pdf")
                if okunan and okunan.strip():
                    metin = okunan.strip()
                elif len(ham.strip()) < 40:
                    belge.okunamayan.append(i + 1)
                    metin = f"[Sayfa {i + 1} okunamadı: metin katmanı yok]"
            sayfalar.append(metin)
            if ilerleme and i % 20 == 19:
                await ilerleme(f"{i + 1}/{d.page_count} sayfa okundu")
    belge.metin, belge.sayfa_baslari = temizle_sayfalar(sayfalar)
    if not belge.baslik:
        ilk = next((s for s in belge.metin.splitlines() if s.startswith("## ")), "")
        belge.baslik = ilk[3:].strip()[:200]
    if belge.okunamayan:
        belge.notlar.append(f"Okunamayan sayfalar: {', '.join(map(str, belge.okunamayan[:50]))}")
    return belge


def temizle_sayfalar(sayfalar: list[str]) -> tuple[str, list[tuple[int, int]]]:
    """Tekrarlanan üst/alt bilgi, sayfa numarası, satır sonu tireyle bölünmüş kelime temizliği. Denklem numaraları
    (ör. "(3.2)") korunur."""
    n = len(sayfalar)
    kalip = lambda s: re.sub(r"\d+", "#", s.strip().lower())
    sayac: Counter = Counter()
    for s in sayfalar:
        sat = [x for x in s.splitlines() if x.strip()]
        for x in set(sat[:2] + sat[-2:]):
            sayac[kalip(x)] += 1
    esik = max(3, int(0.5 * n) + 1) if n >= 4 else 10 ** 9
    tekrar = {k for k, v in sayac.items() if v >= esik and len(k) < 150}
    temiz = []
    for s in sayfalar:
        sat = s.splitlines()
        cikti = []
        for j, x in enumerate(sat):
            t = x.strip()
            uc = j < 3 or j >= len(sat) - 3
            if uc and kalip(x) in tekrar:
                continue
            if uc and re.fullmatch(r"(page|sayfa|s\.)?\s*\d{1,4}(\s*(of|/)\s*\d{1,4})?", t, re.I):
                continue
            cikti.append(x)
        metin = "\n".join(cikti)
        metin = re.sub(r"([a-zçğıöşüA-ZÇĞİÖŞÜ]{2,})-\n([a-zçğıöşü]{2,})", r"\1\2", metin)
        temiz.append(metin)
    parcalar, baslar, konum = [], [], 0
    for i, t in enumerate(temiz):
        baslar.append((i + 1, konum))
        parcalar.append(t)
        konum += len(t) + 2
    return "\n\n".join(parcalar), baslar


# ---------------------------------------------------------------------- diğerleri
async def pandoc_metne(yol: Path, bicim: str) -> Belge:
    if not shutil.which("pandoc"):
        raise RuntimeError("Sunucuda pandoc yok; bu belge türü okunamıyor.")
    p = await asyncio.create_subprocess_exec("pandoc", "-f", bicim, "-t", "markdown", "--wrap=none", str(yol),
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        cikti, hata = await asyncio.wait_for(p.communicate(), timeout=180)
    except asyncio.TimeoutError:
        p.kill()
        raise RuntimeError("pandoc zaman aşımı")
    if p.returncode != 0:
        raise RuntimeError("pandoc dönüştüremedi: " + hata.decode("utf-8", "replace")[-300:])
    metin = cikti.decode("utf-8", "replace")
    metin = re.sub(r"^(#+)\s", lambda m: "#" * min(len(m.group(1)) + 1, 5) + " ", metin, flags=re.M)
    baslik = next((s.lstrip("# ").strip() for s in metin.splitlines() if s.startswith("#")), "")
    return Belge(tur=bicim, metin=metin, baslik=baslik)


def _sayi_mi(s: str) -> bool:
    try:
        float(s.replace(",", "."))
        return True
    except ValueError:
        return False


def csv_ozeti(yol: Path) -> Belge:
    with open(yol, "r", encoding="utf-8", errors="replace", newline="") as f:
        ornek = f.read(65536)
        f.seek(0)
        try:
            lehce = csv.Sniffer().sniff(ornek, delimiters=",;\t|")
        except csv.Error:
            lehce = csv.excel_tab if yol.suffix.lower() == ".tsv" else csv.excel
        okuyucu = csv.reader(f, lehce)
        basliklar = next(okuyucu, [])
        satirlar = []
        toplam = 0
        for r in okuyucu:
            toplam += 1
            if len(satirlar) < 20000:
                satirlar.append(r)
    sutun = []
    for i, ad in enumerate(basliklar):
        degerler = [r[i] for r in satirlar if i < len(r) and r[i].strip()]
        sayisal = [float(v.replace(",", ".")) for v in degerler if _sayi_mi(v)]
        if degerler and len(sayisal) >= 0.9 * len(degerler):
            sutun.append(f"| {ad} | sayısal | {len(degerler)} | {min(sayisal):.6g} | {max(sayisal):.6g} | "
                         f"{statistics.fmean(sayisal):.6g} | {statistics.pstdev(sayisal):.6g} |")
        else:
            ornekler = ", ".join(list(dict.fromkeys(degerler))[:4])
            sutun.append(f"| {ad} | metin ({len(set(degerler))} farklı) | {len(degerler)} | {ornekler[:80]} | | | |")
    tablo = "| sütun | tür | dolu | en küçük / örnek | en büyük | ortalama | std |\n|---|---|---|---|---|---|---|\n" + \
            "\n".join(sutun)
    ilk = "\n".join(", ".join(r) for r in satirlar[:10])
    metin = (f"# Veri dosyası: {yol.name}\n\n## Şema\n{toplam} satır, {len(basliklar)} sütun "
             f"(ayraç '{lehce.delimiter}').\n\n{tablo}\n\n## İlk satırlar\n{', '.join(basliklar)}\n{ilk}\n")
    return Belge(tur="csv", metin=metin, baslik=yol.name, veri_ozeti=True)


def npy_ozeti(yol: Path, tur: str) -> Belge:
    import numpy as np
    parcalar = [f"# Veri dosyası: {yol.name}\n\n## Şema"]
    if tur == "npy":
        a = np.load(yol, mmap_mode="r", allow_pickle=False)
        diziler = {"(dizi)": a}
    else:
        z = np.load(yol, allow_pickle=False)
        diziler = {k: z[k] for k in z.files[:100]}
    for ad, a in diziler.items():
        satir = f"- {ad}: şekil {tuple(a.shape)}, tür {a.dtype}"
        if a.size and np.issubdtype(a.dtype, np.number) and a.size <= 50_000_000:
            v = np.asarray(a, dtype=float)
            satir += f", en küçük {np.nanmin(v):.6g}, en büyük {np.nanmax(v):.6g}, ortalama {np.nanmean(v):.6g}"
        parcalar.append(satir)
    return Belge(tur=tur, metin="\n".join(parcalar), baslik=yol.name, veri_ozeti=True)


def hdf5_ozeti(yol: Path) -> Belge:
    try:
        import h5py
    except ImportError:
        return Belge(tur="hdf5", metin=f"# {yol.name}\nHDF5 okumak için sunucuda h5py yok.", baslik=yol.name,
                     veri_ozeti=True)
    satirlar = [f"# Veri dosyası: {yol.name}\n\n## Şema (HDF5 ağacı)"]
    with h5py.File(yol, "r") as f:
        for k, v in list(f.attrs.items())[:30]:
            satirlar.append(f"- @{k} = {str(v)[:120]}")

        def gez(ad, nesne):
            if len(satirlar) > 400:
                return
            if isinstance(nesne, h5py.Dataset):
                satirlar.append(f"- /{ad}: veri kümesi, şekil {nesne.shape}, tür {nesne.dtype}")
            else:
                satirlar.append(f"- /{ad}/: grup")
            for k, v in list(nesne.attrs.items())[:10]:
                satirlar.append(f"    @{k} = {str(v)[:120]}")
        f.visititems(gez)
    return Belge(tur="hdf5", metin="\n".join(satirlar), baslik=yol.name, veri_ozeti=True)


def fits_ozeti(yol: Path) -> Belge:
    """FITS başlıklarını (80 karakterlik kartlar) astropy olmadan okur."""
    satirlar = [f"# Veri dosyası: {yol.name}\n\n## Şema (FITS başlıkları)"]
    boyut_dosya = yol.stat().st_size
    with open(yol, "rb") as f:
        hdu = 0
        while hdu < 20:
            kartlar = []
            bitti = False
            while not bitti:
                blok = f.read(2880)
                if len(blok) < 2880:
                    bitti = True
                    break
                for i in range(0, 2880, 80):
                    kart = blok[i:i + 80].decode("ascii", "replace")
                    kartlar.append(kart)
                    if kart.startswith("END"):
                        bitti = True
                        break
            if not kartlar:
                break
            sozluk = {}
            for k in kartlar:
                if "=" in k[:10]:
                    sozluk[k[:8].strip()] = k[10:].split("/")[0].strip().strip("'").strip()
            satirlar.append(f"### HDU {hdu}")
            for k in kartlar[:60]:
                if k.strip() and not k.startswith("END"):
                    satirlar.append("    " + k.rstrip())
            try:
                bitpix = abs(int(sozluk.get("BITPIX", 8)))
                naxis = int(sozluk.get("NAXIS", 0))
                boyut = 1 if naxis else 0
                for j in range(1, naxis + 1):
                    boyut *= int(sozluk.get(f"NAXIS{j}", 0))
                veri = boyut * bitpix // 8 * int(sozluk.get("GCOUNT", 1) or 1) + int(sozluk.get("PCOUNT", 0) or 0)
                f.seek(((veri + 2879) // 2880) * 2880, 1)
            except Exception:
                break
            hdu += 1
            if f.tell() >= boyut_dosya:
                break
    return Belge(tur="fits", metin="\n".join(satirlar), baslik=yol.name, veri_ozeti=True)


def duz_metin(yol: Path, tur: str) -> Belge:
    t = yol.read_text(encoding="utf-8", errors="replace")
    uz = yol.suffix.lower()
    if uz == ".ipynb":
        try:
            nb = json.loads(t)
            parcalar = []
            for h in nb.get("cells", []):
                kaynak = "".join(h.get("source", [])) if isinstance(h.get("source"), list) else str(h.get("source", ""))
                parcalar.append(kaynak if h.get("cell_type") == "markdown" else f"```python\n{kaynak}\n```")
            t = "\n\n".join(parcalar)
        except Exception:
            pass
    elif uz not in (".md", ".markdown", ".txt", ".rst", ""):
        dil = uz.lstrip(".")
        t = f"# {yol.name}\n\n```{dil}\n{t}\n```"
    return Belge(tur="metin", metin=t, baslik=yol.name)


async def gorsel_metne(yol: Path, gorsel_oku: Optional[GorselOku]) -> Belge:
    if gorsel_oku is None:
        raise RuntimeError("Görseli okuyacak bir görsel model ayarlı değil (modeller.ocr); görsel okunamadı.")
    veri = yol.read_bytes()
    if yol.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            with fitz.open(stream=veri) as d:
                veri = d[0].get_pixmap(dpi=150).tobytes("png")
        except Exception:
            pass
    metin = await gorsel_oku(veri, "gorsel")
    if not metin or not metin.strip():
        raise RuntimeError("Görsel model metin çıkaramadı.")
    return Belge(tur="gorsel", metin=metin.strip(), baslik=yol.name)


def png_data_url(veri: bytes) -> str:
    if veri[:3] == b"\xff\xd8\xff":
        return "data:image/jpeg;base64," + base64.b64encode(veri).decode()
    return "data:image/png;base64," + base64.b64encode(veri).decode()
