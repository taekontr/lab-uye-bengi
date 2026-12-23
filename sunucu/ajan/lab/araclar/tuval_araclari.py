"""Tuval araçları: tuval_yaz, sahne_3d, grafik, pdf_derle. Biçimler lab/tuval.py başındaki sözleşmeye uyar."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import tempfile
from pathlib import Path

from .. import tuval as tv
from ._ortak import arac, hata, kirp, proje_goreli
from .temel import AracSonucu, Baglam

TURLER = ("defter", "grafik", "sahne", "belge", "ispat", "kod")
EN_COK_ICERIK = 3_000_000


def _json_al(deger) -> dict | list | None:
    if isinstance(deger, (dict, list)):
        return deger
    try:
        return json.loads(str(deger))
    except Exception:
        return None


def _plotly_dogrula(fig) -> str | None:
    if not isinstance(fig, dict):
        return "Plotly figürü bir JSON nesnesi olmalı: {\"data\": [...], \"layout\": {...}}."
    if not isinstance(fig.get("data", []), list):
        return "Plotly figüründe 'data' bir liste olmalı."
    if "layout" in fig and not isinstance(fig["layout"], dict):
        return "Plotly figüründe 'layout' bir nesne olmalı."
    for i, iz in enumerate(fig.get("data", [])):
        if not isinstance(iz, dict):
            return f"data[{i}] bir nesne olmalı."
    return None


async def _yeni_oge(b: Baglam, tur: str, ad: str, icerik: str, dil: str = "", meta: dict | None = None,
                    kimlik: str | None = None) -> dict:
    if kimlik:
        eski = await b.depo.tuval_getir(b.kullanici.id, kimlik)
        if not eski:
            raise ValueError("Güncellenecek Tuval öğesi bulunamadı.")
        if meta is None:
            meta = eski["veri"].get("meta") or {}
    return await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, tur, ad, icerik, dil=dil, meta=meta, kimlik=kimlik)


async def _tuval_yaz(b: Baglam, girdi: dict) -> AracSonucu:
    tur = str(girdi.get("tur") or "belge")
    if tur not in TURLER:
        return hata(f"Tuval türü şunlardan biri olmalı: {', '.join(TURLER)}.", "Geçersiz tür")
    icerik = girdi.get("icerik")
    if isinstance(icerik, (dict, list)):
        icerik = json.dumps(icerik, ensure_ascii=False)
    icerik = str(icerik or "")
    if not icerik.strip():
        return hata("Tuval içeriği boş.", "İçerik yok")
    if len(icerik) > EN_COK_ICERIK:
        return hata("İçerik çok büyük (3 MB sınırı). Büyük veriyi dosyaya yaz.", "Çok büyük")
    meta = girdi.get("meta") if isinstance(girdi.get("meta"), dict) else None
    if tur == "grafik" and (meta or {}).get("bicim") != "svg":
        fig = _json_al(icerik)
        e = _plotly_dogrula(fig)
        if e:
            return hata(e, "Geçersiz grafik")
    if tur == "defter":
        icerik = json.dumps(tv.defter_coz(icerik), ensure_ascii=False)
    ad = str(girdi.get("ad") or tur.capitalize())[:120]
    try:
        oge = await _yeni_oge(b, tur, ad, icerik, dil=str(girdi.get("dil") or ""), meta=meta,
                              kimlik=girdi.get("kimlik") or None)
    except ValueError as e:
        return hata(str(e), "Bulunamadı")
    return AracSonucu(metin=f"Tuval öğesi kaydedildi: {oge['kimlik']} ({tur}, sürüm {oge['veri'].get('surum')}).",
                      ozet=f"{ad} (sürüm {oge['veri'].get('surum')})", tuval=oge["kimlik"])


async def _sahne_3d(b: Baglam, girdi: dict) -> AracSonucu:
    bicim = str(girdi.get("bicim") or "threejs")
    icerik = girdi.get("icerik")
    if isinstance(icerik, (dict, list)):
        icerik = json.dumps(icerik, ensure_ascii=False)
    icerik = str(icerik or "")
    if not icerik.strip():
        return hata("Sahne içeriği boş.", "İçerik yok")
    if len(icerik) > EN_COK_ICERIK:
        return hata("Sahne çok büyük (3 MB sınırı).", "Çok büyük")
    meta: dict = {}
    if bicim == "3dmol":
        meta = {"bicim": "3dmol", "molekul_bicim": str(girdi.get("molekul_bicim") or "pdb")}
    elif bicim == "plotly":
        fig = _json_al(icerik)
        e = _plotly_dogrula(fig)
        if e:
            return hata(e, "Geçersiz sahne")
        meta = {"bicim": "plotly"}
    elif bicim == "html":
        if "<" not in icerik:
            return hata("HTML biçiminde tam bir HTML belgesi bekleniyor.", "Geçersiz HTML")
    elif bicim != "threejs":
        return hata("bicim 'threejs', 'html', '3dmol' ya da 'plotly' olmalı.", "Geçersiz biçim")
    ad = str(girdi.get("ad") or "3B sahne")[:120]
    try:
        oge = await _yeni_oge(b, "sahne", ad, icerik, dil="javascript" if bicim == "threejs" else "", meta=meta,
                              kimlik=girdi.get("kimlik") or None)
    except ValueError as e:
        return hata(str(e), "Bulunamadı")
    return AracSonucu(metin=f"3B sahne kaydedildi: {oge['kimlik']} ({bicim}).", ozet=ad, tuval=oge["kimlik"])


async def _grafik(b: Baglam, girdi: dict) -> AracSonucu:
    ad = str(girdi.get("ad") or "Grafik")[:120]
    if girdi.get("svg"):
        svg = str(girdi["svg"])
        if "<svg" not in svg:
            return hata("SVG metni '<svg' içermeli.", "Geçersiz SVG")
        try:
            oge = await _yeni_oge(b, "grafik", ad, svg, meta={"bicim": "svg"}, kimlik=girdi.get("kimlik") or None)
        except ValueError as e:
            return hata(str(e), "Bulunamadı")
        return AracSonucu(metin=f"SVG grafik kaydedildi: {oge['kimlik']}", ozet=ad, tuval=oge["kimlik"])
    fig = _json_al(girdi.get("figur"))
    e = _plotly_dogrula(fig)
    if e:
        return hata(e + " Veriyi kendin hesapladıysan python aracında plotly ile çizip fig.show() de.", "Geçersiz grafik")
    icerik = json.dumps(fig, ensure_ascii=False)
    if len(icerik) > EN_COK_ICERIK:
        return hata("Grafik çok büyük (3 MB sınırı).", "Çok büyük")
    try:
        oge = await _yeni_oge(b, "grafik", ad, icerik, meta={"kaynak": "model"}, kimlik=girdi.get("kimlik") or None)
    except ValueError as e2:
        return hata(str(e2), "Bulunamadı")
    return AracSonucu(metin=f"Grafik kaydedildi: {oge['kimlik']} ({len(fig.get('data', []))} iz).", ozet=ad,
                      tuval=oge["kimlik"])


def latex_hatalari(log: str) -> list[str]:
    hatalar = []
    satirlar = log.splitlines()
    for i, s in enumerate(satirlar):
        if s.startswith("!") or s.startswith("error:"):
            ek = ""
            for j in range(i + 1, min(i + 6, len(satirlar))):
                if re.match(r"^l\.\d+", satirlar[j]):
                    ek = " (" + satirlar[j].strip()[:120] + ")"
                    break
            hatalar.append(s.strip()[:300] + ek)
    return hatalar[:15]


def _slug(ad: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", ad, flags=re.UNICODE).strip("_")[:60]
    return s or "belge"


async def _pdf_derle(b: Baglam, girdi: dict) -> AracSonucu:
    motor = tv.pdf_motoru()
    if not motor:
        return hata("Sunucuda LaTeX motoru (Tectonic) kurulu değil; PDF üretilemiyor. LaTeX kaynağı Tuval'de duruyor, "
                    "indirip kendi bilgisayarında derleyebilirsin.", "LaTeX motoru yok")
    kimlik = girdi.get("kimlik") or None
    kaynak = str(girdi.get("tex") or "")
    ad = str(girdi.get("ad") or "Belge")[:120]
    oge = None
    if kimlik:
        oge = await b.depo.tuval_getir(b.kullanici.id, kimlik)
        if not oge:
            return hata("Belge Tuval öğesi bulunamadı.", "Bulunamadı")
        if oge["veri"].get("tur") not in ("belge", "kod"):
            return hata("Yalnız belge (LaTeX ya da Markdown) öğeleri derlenebilir.", "Geçersiz tür")
        kaynak = kaynak or str(oge["veri"].get("icerik") or "")
        ad = oge["veri"].get("ad") or ad
    if not kaynak.strip():
        return hata("Derlenecek LaTeX kaynağı yok.", "Kaynak yok")
    latex_mi = "\\documentclass" in kaynak
    hedef_dizin = b.proje_dizini / "belgeler"
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    pdf_yolu = hedef_dizin / f"{_slug(ad)}.pdf"
    await b.cikti(f"{motor} ile derleniyor…\n")
    if latex_mi:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "belge.tex").write_text(kaynak, encoding="utf-8")
            # Proje klasöründeki görseller/bib dosyaları \includegraphics ile kullanılabilsin
            for alt in ("gorseller", "belgeler"):
                kaynak_dizin = b.proje_dizini / alt
                if kaynak_dizin.is_dir():
                    shutil.copytree(kaynak_dizin, Path(d) / alt, dirs_exist_ok=True,
                                    ignore=shutil.ignore_patterns("*.pdf"))
            if motor == "tectonic":
                komutlar = [[motor, "--keep-logs", "--keep-intermediates", "belge.tex"]]
            else:
                komutlar = [[motor, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "belge.tex"]] * 2
            log = ""
            for komut in komutlar:
                p = await asyncio.create_subprocess_exec(*komut, cwd=d, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.STDOUT)
                try:
                    cikti, _ = await asyncio.wait_for(p.communicate(), timeout=300)
                except asyncio.TimeoutError:
                    p.kill()
                    return hata("LaTeX derlemesi 5 dakikada bitmedi.", "Zaman aşımı")
                log += cikti.decode("utf-8", "replace")
                if p.returncode != 0:
                    break
            log_dosya = Path(d) / "belge.log"
            if log_dosya.exists():
                log += "\n" + log_dosya.read_text(encoding="utf-8", errors="replace")
            pdf = Path(d) / "belge.pdf"
            if not pdf.exists() or p.returncode != 0:
                hatalar = latex_hatalari(log) or [kirp(log, 1500)]
                return AracSonucu(metin="LaTeX derlenemedi:\n" + "\n".join(f"- {h}" for h in hatalar),
                                  ozet="Derleme hatası", durum="hata")
            shutil.copyfile(pdf, pdf_yolu)
    else:
        try:
            veri = await tv.pandoc(kaynak, "markdown", "pdf", motor)
        except Exception as e:
            return hata(f"Markdown PDF'e çevrilemedi: {e}", "Çevrilemedi")
        pdf_yolu.write_bytes(veri)
    rel = proje_goreli(b, pdf_yolu)
    meta = dict((oge["veri"].get("meta") or {}) if oge else {})
    meta["pdf"] = rel
    if latex_mi:
        meta["bicim"] = "latex"
    yeni = await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "belge", ad, kaynak,
                                     dil="latex" if latex_mi else "markdown", meta=meta,
                                     kimlik=oge["kimlik"] if oge else None)
    boyut = pdf_yolu.stat().st_size
    return AracSonucu(metin=f"PDF hazır: {rel} ({boyut // 1024} KB). Tuval öğesi: {yeni['kimlik']}",
                      ozet=f"PDF hazır ({boyut // 1024} KB)", tuval=yeni["kimlik"])


ARACLAR = [
    arac(ad="tuval_yaz", baslik="Tuval'e yazılıyor",
         aciklama=("Create or update (with 'kimlik') a Canvas item. tur: belge (Markdown+LaTeX, or LaTeX source with "
                   "meta.bicim='latex'), kod (source code; set dil), defter (ipynb JSON), ispat (Lean), grafik "
                   "(Plotly JSON), sahne (HTML / three.js). Each update keeps a version history."),
         sema={"properties": {"tur": {"type": "string", "enum": list(TURLER)}, "ad": {"type": "string"},
                              "icerik": {"type": "string"}, "dil": {"type": "string"}, "meta": {"type": "object"},
                              "kimlik": {"type": "string", "description": "Existing item id to update"}},
               "required": ["tur", "icerik"]},
         calistir=_tuval_yaz, canli_sure_sn=30, gece_sure_sn=60),
    arac(ad="sahne_3d", baslik="3B sahne hazırlanıyor",
         aciklama=("Create an interactive 3D scene on the Canvas. bicim='threejs': JavaScript using ready variables "
                   "THREE, scene, camera, renderer, controls, container; 'html': a full HTML document (no network); "
                   "'3dmol': molecule data (molekul_bicim pdb|xyz|sdf|mol2|cif); 'plotly': Plotly 3D figure JSON. "
                   "For engineering parts and assemblies use the cad tool instead."),
         sema={"properties": {"bicim": {"type": "string", "enum": ["threejs", "html", "3dmol", "plotly"]},
                              "icerik": {"type": "string"}, "ad": {"type": "string"},
                              "molekul_bicim": {"type": "string"}, "kimlik": {"type": "string"}},
               "required": ["icerik"]},
         calistir=_sahne_3d, canli_sure_sn=30, gece_sure_sn=60),
    arac(ad="grafik", baslik="Grafik hazırlanıyor",
         aciklama=("Put a chart on the Canvas from a Plotly figure JSON ({data, layout}) or an SVG string. Only plot "
                   "numbers you computed with a tool; for computed data prefer plotting inside the python tool."),
         sema={"properties": {"figur": {"type": "object", "description": "Plotly figure JSON"},
                              "svg": {"type": "string"}, "ad": {"type": "string"}, "kimlik": {"type": "string"}}},
         calistir=_grafik, canli_sure_sn=30, gece_sure_sn=60),
    arac(ad="pdf_derle", baslik="PDF derleniyor",
         aciklama=("Compile a LaTeX document (Tectonic) to PDF: give 'kimlik' of a belge Canvas item or the full "
                   "'tex' source. Images in the project's gorseller/ folder can be included. Returns compile errors "
                   "with line numbers on failure."),
         sema={"properties": {"kimlik": {"type": "string"}, "tex": {"type": "string"}, "ad": {"type": "string"}}},
         calistir=_pdf_derle, canli_sure_sn=420, gece_sure_sn=600),
]
