"""python ve defter_oku araçları: kişinin kumunda (ağsız Jupyter çekirdeği) kod çalıştırır, sohbetin Defter öğesine
hücre olarak ekler, görselleri Grafik öğesi yapar."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from .. import tuval as tv
from ._ortak import arac, hata, kirp, kum_calistir, proje_goreli, sohbet_defteri
from .temel import AracSonucu, Baglam

DEFTER_SINIR = 3_000_000          # bayt; aşılırsa eski hücrelerin görselleri dosya yoluna çevrilir
GOMULU_PNG_SINIR = 1_500_000
EN_COK_GRAFIK = 4


def _gorsel_kucult(nb: dict) -> None:
    """Defter çok büyürse en eski hücrelerden başlayarak gömülü görselleri çıkar."""
    def boyut() -> int:
        return len(json.dumps(nb, ensure_ascii=False))
    if boyut() <= DEFTER_SINIR:
        return
    for h in nb.get("cells", []):
        for o in h.get("outputs") or []:
            veri = o.get("data") or {}
            for tur in ("image/png", "image/svg+xml", "image/jpeg"):
                if tur in veri:
                    yol = (o.get("metadata") or {}).get("yol", "")
                    veri.pop(tur, None)
                    veri["text/plain"] = f"[görsel: {yol or 'gorseller/ klasöründe'}]"
        if boyut() <= DEFTER_SINIR:
            return


async def defter_hucre_ekle(b: Baglam, kod: str, sonuc: dict) -> dict:
    oge = await sohbet_defteri(b)
    nb = tv.defter_coz(oge["veri"].get("icerik", "")) if oge else tv.bos_defter()
    h = tv.kod_hucresi(kod)
    sayac = sum(1 for x in nb["cells"] if x.get("cell_type") == "code") + 1
    tv.ciktilari_yaz(h, sonuc, sayac)
    # görsellerin proje yolunu üst veriye yaz (defter küçültülürken kullanılır)
    gorseller = list(sonuc.get("gorseller") or [])
    i = 0
    for o in h["outputs"]:
        if o.get("output_type") == "display_data" and i < len(gorseller):
            o["metadata"] = {"yol": proje_goreli(b, Path(gorseller[i]))}
            i += 1
    nb["cells"].append(h)
    _gorsel_kucult(nb)
    return await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "defter", "Defter", json.dumps(nb, ensure_ascii=False),
                                     dil="python", meta={"ana": True},
                                     kimlik=oge["kimlik"] if oge else None)


def _png_figur(png: bytes) -> dict:
    """Matplotlib PNG'sini Plotly figür JSON'u olarak sarar (Tuval grafik biçimi Plotly JSON'u)."""
    veri = "data:image/png;base64," + base64.b64encode(png).decode()
    return {"data": [], "layout": {
        "images": [{"source": veri, "xref": "paper", "yref": "paper", "x": 0, "y": 1, "sizex": 1, "sizey": 1,
                    "sizing": "contain", "layer": "below", "xanchor": "left", "yanchor": "top"}],
        "xaxis": {"visible": False}, "yaxis": {"visible": False, "scaleanchor": "x"},
        "margin": {"l": 0, "r": 0, "t": 0, "b": 0}, "paper_bgcolor": "white", "plot_bgcolor": "white"}}


async def grafikleri_kaydet(b: Baglam, sonuc: dict, ad_on: str = "Grafik") -> list[dict]:
    ogeler = []
    plotly = [Path(p) for p in sonuc.get("plotly") or []]
    pngler = [Path(p) for p in sonuc.get("gorseller") or []]
    eslesen_png = set()
    for pj in plotly[:EN_COK_GRAFIK]:
        try:
            fig = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            continue
        kok = pj.name[: -len(".plotly.json")]
        png = next((p for p in pngler if p.stem == kok), None)
        meta = {"kaynak": "plotly", "json": proje_goreli(b, pj)}
        if png:
            eslesen_png.add(png)
            meta["png"] = proje_goreli(b, png)
        baslik = ((fig.get("layout") or {}).get("title") or {})
        ad = (baslik.get("text") if isinstance(baslik, dict) else str(baslik)) or f"{ad_on} {len(ogeler) + 1}"
        ogeler.append(await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "grafik", str(ad)[:80],
                                                json.dumps(fig, ensure_ascii=False), meta=meta))
    for p in pngler:
        if p in eslesen_png or len(ogeler) >= EN_COK_GRAFIK:
            continue
        try:
            if p.suffix.lower() == ".svg":
                icerik = p.read_text(encoding="utf-8")
                ogeler.append(await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "grafik", f"{ad_on} {len(ogeler) + 1}",
                                                        icerik, meta={"bicim": "svg", "kaynak": "matplotlib",
                                                                      "dosya": proje_goreli(b, p)}))
                continue
            ham = p.read_bytes()
            meta = {"kaynak": "matplotlib", "png": proje_goreli(b, p)}
            icerik = json.dumps(_png_figur(ham) if len(ham) <= GOMULU_PNG_SINIR else
                                {"data": [], "layout": {"annotations": [{"text": f"Görsel: {meta['png']}",
                                                                         "showarrow": False}]}})
            ogeler.append(await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "grafik", f"{ad_on} {len(ogeler) + 1}",
                                                    icerik, meta=meta))
        except Exception:
            continue
    return ogeler


def sonuc_metni(b: Baglam, sonuc: dict, gorsel_yollari: list[str]) -> str:
    parcalar = []
    if sonuc.get("stdout"):
        parcalar.append("[stdout]\n" + kirp(sonuc["stdout"], 9000))
    if sonuc.get("stderr"):
        parcalar.append("[stderr]\n" + kirp(sonuc["stderr"], 3000))
    if sonuc.get("sonuc") is not None:
        parcalar.append("[sonuç]\n" + kirp(str(sonuc["sonuc"]), 4000))
    if gorsel_yollari:
        parcalar.append("[görseller] " + ", ".join(gorsel_yollari))
    if sonuc.get("durum") != "tamam":
        parcalar.append(f"[{sonuc.get('durum')}]\n" + kirp(str(sonuc.get("hata") or ""), 4000))
    parcalar.append(f"[süre] {sonuc.get('sure_ms', 0) / 1000:.2f} sn")
    return "\n".join(parcalar) if parcalar else "(çıktı yok)"


async def _python(b: Baglam, girdi: dict) -> AracSonucu:
    kod = str(girdi.get("kod") or girdi.get("code") or "")
    if not kod.strip():
        return hata("Çalıştırılacak kod boş.", "Kod yok")
    try:
        sonuc = await kum_calistir(b, kod)
    except RuntimeError as e:
        return hata(str(e), "Kum yok")
    tuval_ogeleri = []
    defter = None
    try:
        defter = await defter_hucre_ekle(b, kod, sonuc)
    except Exception:
        defter = None
    grafikler = []
    try:
        grafikler = await grafikleri_kaydet(b, sonuc)
    except Exception:
        grafikler = []
    gorsel_yollari = [proje_goreli(b, Path(p)) for p in (sonuc.get("gorseller") or [])]
    # Çekirdek yalnız AracSonucu.tuval için olay basar; ötekileri biz basarız
    ana = grafikler[-1] if grafikler else defter
    for oge in ([defter] if defter else []) + grafikler:
        if oge is not ana:
            tuval_ogeleri.append(oge)
            try:
                await b.olay("tuval", {"oge": oge})
            except Exception:
                pass
    tamam = sonuc.get("durum") == "tamam"
    sure = sonuc.get("sure_ms", 0) / 1000
    if tamam:
        ozet = f"Tamam ({sure:.1f} sn)" + (f", {len(gorsel_yollari)} görsel" if gorsel_yollari else "")
    else:
        ilk = [s for s in str(sonuc.get("hata") or sonuc.get("durum")).strip().splitlines() if s.strip()]
        ozet = (ilk[-1] if ilk else str(sonuc.get("durum")))[:120]
    ekler = [{"tur": "png", "yol": str(p)} for p in (sonuc.get("gorseller") or []) if str(p).endswith(".png")][:2]
    return AracSonucu(metin=sonuc_metni(b, sonuc, gorsel_yollari), ozet=ozet, durum="tamam" if tamam else "hata",
                      tuval=ana["kimlik"] if ana else None, rozet="hesaplandi" if tamam else None, ekler=ekler)


async def _defter_oku(b: Baglam, girdi: dict) -> AracSonucu:
    oge = await sohbet_defteri(b)
    if not oge:
        return AracSonucu(metin="Bu sohbette henüz defter yok (python aracı hiç çalışmadı).", ozet="Defter yok")
    nb = tv.defter_coz(oge["veri"].get("icerik", ""))
    hucreler = [h for h in nb["cells"] if h.get("cell_type") == "code"]
    if not hucreler:
        return AracSonucu(metin="Defter boş.", ozet="Boş")
    if girdi.get("hucre") is not None:
        try:
            i = int(girdi["hucre"])
            secim = [(i if i >= 0 else len(hucreler) + i, hucreler[i])]
        except (ValueError, IndexError):
            return hata(f"Hücre {girdi.get('hucre')} yok; defterde {len(hucreler)} hücre var.", "Hücre yok")
    else:
        n = max(1, min(30, int(girdi.get("son") or 5)))
        secim = list(enumerate(hucreler))[-n:]
    parcalar = []
    for i, h in secim:
        parcalar.append(f"### Hücre {i} (çalıştırma {h.get('execution_count')})\n```python\n{tv.kaynak(h)}\n```")
        for o in h.get("outputs") or []:
            t = o.get("output_type")
            if t == "stream":
                metin = o.get("text", "")
                parcalar.append(f"[{o.get('name')}]\n" + kirp("".join(metin) if isinstance(metin, list) else metin, 3000))
            elif t == "execute_result":
                parcalar.append("[sonuç]\n" + kirp(str((o.get("data") or {}).get("text/plain", "")), 2000))
            elif t == "display_data":
                parcalar.append(f"[görsel] {(o.get('metadata') or {}).get('yol', '')}")
            elif t == "error":
                parcalar.append("[hata]\n" + kirp(str(o.get("evalue", "")), 2000))
    return AracSonucu(metin="\n".join(parcalar), ozet=f"{len(secim)} hücre okundu", tuval=oge["kimlik"])


ARACLAR = [
    arac(ad="python", baslik="Python çalışıyor", gerek=["kum"],
         aciklama=("Run Python code in this conversation's persistent, network-isolated Jupyter kernel. Variables "
                   "persist across calls. Available: numpy, scipy, sympy, mpmath, numba, jax (CPU), python-flint, "
                   "qutip, fipy, astropy, pyscf, openfermion, pint, uncertainties, pandas, polars, statsmodels, "
                   "scikit-learn, h5py, networkx, matplotlib, plotly, pyvista (off-screen), cadquery, build123d, "
                   "trimesh, scikit-fem, mujoco, lab_cad. The working directory is the project folder (uploaded "
                   "files under 'dosyalar/'). Plots shown with plt.show() or fig.show() become Canvas charts. "
                   "Use print() for values you need; the last expression's value is returned. No internet access. "
                   "Use this for EVERY number, integral, series, matrix or symbolic simplification you report."),
         sema={"properties": {"kod": {"type": "string", "description": "Python code to execute"}},
               "required": ["kod"]},
         calistir=_python, canli_sure_sn=900, gece_sure_sn=3900),
    arac(ad="defter_oku", baslik="Defter okunuyor", gerek=["kum"],
         aciklama="Read cells (code and text outputs) of this conversation's notebook. By default the last 5 cells.",
         sema={"properties": {"hucre": {"type": "integer", "description": "Cell index (negative counts from the end)"},
                              "son": {"type": "integer", "description": "How many of the last cells (default 5)"}}},
         calistir=_defter_oku, canli_sure_sn=30, gece_sure_sn=30),
]
