"""Montajı dosyalara (her parça GLB/STL/STEP, montaj GLB/STEP) ve Tuval `cad` JSON'una çevirir.

JSON biçimi docs/LABORATUVAR.md > "CAD ve mühendislik" ile aynıdır. Yollar `goreli_kok`e (varsayılan: çalışma dizini,
yani proje klasörü) göre yazılır.
"""
from __future__ import annotations

import json
import os
import time
import traceback
from typing import Any, Optional

import numpy as np

from . import sekil as sk


def _step_yaz(sekil, yol: str) -> None:
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    w = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    w.Transfer(sekil.wrapped, STEPControl_AsIs)
    if w.Write(yol) != IFSelect_RetDone:
        raise RuntimeError(f"STEP yazılamadı: {yol}")


def _stl_yaz(V: np.ndarray, F: np.ndarray, yol: str) -> None:
    import trimesh
    trimesh.Trimesh(V, F, process=False).export(yol, file_type="stl")


def _malzeme(renk: str):
    import trimesh
    r, g, b, a = sk.renk_coz(renk)
    return trimesh.visual.material.PBRMaterial(baseColorFactor=[r, g, b, a], metallicFactor=0.2, roughnessFactor=0.6,
                                               doubleSided=False)


def _mesh(V, F, renk: str, ad: str):
    import trimesh
    m = trimesh.Trimesh(V, F, process=False)
    m.visual = trimesh.visual.TextureVisuals(material=_malzeme(renk))
    m.metadata["name"] = ad
    return m


def _glb_dogrula(yol: str) -> int:
    import pygltflib
    g = pygltflib.GLTF2().load(yol)
    if not g.meshes:
        raise RuntimeError(f"GLB içinde ağ yok: {yol}")
    return len(g.nodes)


def disari_aktar(montaj, dizin: str, *, parametreler: Optional[dict] = None, kod: Optional[str] = None,
                 kareler: Any = 24, hareket_cakisma: bool = True, goreli_kok: Optional[str] = None,
                 tolerans: Optional[float] = None, json_dosyasi: str = "cad.json") -> dict:
    t0 = time.monotonic()
    kok = os.path.abspath(goreli_kok or os.getcwd())
    hedef = os.path.abspath(dizin)
    os.makedirs(hedef, exist_ok=True)

    def rel(p: str) -> str:
        r = os.path.relpath(p, kok)
        return r.replace(os.sep, "/")

    if not montaj.parcalar:
        raise ValueError("Montajda hiç parça yok.")
    import trimesh

    sahne = trimesh.Scene()
    parcalar_json = []
    uyarilar: list[str] = []
    for p in montaj.parcalar.values():
        o = p.ozellikler()
        V, F = sk.ag(p.sekil, tolerans)
        if len(F) == 0:
            raise RuntimeError(f"'{p.kimlik}' parçasının ağı boş çıktı.")
        dosyalar = {}
        y_step = os.path.join(hedef, f"{p.kimlik}.step")
        y_stl = os.path.join(hedef, f"{p.kimlik}.stl")
        y_glb = os.path.join(hedef, f"{p.kimlik}.glb")
        _step_yaz(p.sekil, y_step)
        _stl_yaz(V, F, y_stl)
        m = _mesh(V, F, p.renk, p.kimlik)
        trimesh.Scene(geometry={p.kimlik: m}).export(y_glb, file_type="glb")
        _glb_dogrula(y_glb)
        dosyalar = {"glb": rel(y_glb), "stl": rel(y_stl), "step": rel(y_step)}
        sahne.add_geometry(m, node_name=p.kimlik, geom_name=p.kimlik, transform=p.konum)
        a, b = o["kutu_min"], o["kutu_max"]
        R, t = p.konum[:3, :3], p.konum[:3, 3]
        parcalar_json.append({
            "kimlik": p.kimlik, "ad": p.ad, "ust": p.ust, "malzeme": p.malzeme.get("kod", p.malzeme.get("ad")),
            "malzeme_ad": p.malzeme.get("ad"), "renk": p.renk,
            "olcu": {"x": float(b[0] - a[0]), "y": float(b[1] - a[1]), "z": float(b[2] - a[2])},
            "hacim_mm3": float(o["hacim_mm3"]), "kutle_kg": float(o["kutle_kg"]),
            "agirlik_merkezi_mm": (R @ o["merkez_yerel"] + t).tolist(),
            "dosyalar": dosyalar, "konum": np.round(p.konum, 12).tolist(),
            "ucgen_sayisi": int(len(F)),
        })
    y_mglb = os.path.join(hedef, "montaj.glb")
    sahne.export(y_mglb, file_type="glb")
    dugum = _glb_dogrula(y_mglb)
    y_mstep = os.path.join(hedef, "montaj.step")
    import cadquery as cq
    birlesik = cq.Compound.makeCompound([p.dunya_sekli() for p in montaj.parcalar.values()])
    _step_yaz(birlesik, y_mstep)

    analiz: list[dict] = []
    # Kütle, ağırlık merkezi, eylemsizlik (her zaman)
    ko = montaj.kutle_ozellikleri()
    analiz.append({"tur": "kutle", "parca": None, "sonuc": {"kutle_kg": ko["kutle_kg"], "parcalar": ko["parcalar"]},
                   "ozet": f"Toplam kütle {ko['kutle_kg']:.6g} kg"})
    G = ko["agirlik_merkezi_mm"]
    analiz.append({"tur": "agirlik_merkezi", "parca": None, "sonuc": {"mm": G},
                   "ozet": "Ağırlık merkezi (%.4g, %.4g, %.4g) mm" % tuple(G)})
    analiz.append({"tur": "eylemsizlik", "parca": None,
                   "sonuc": {"kgm2_agirlik_merkezine_gore": ko["eylemsizlik_kgm2"], "asal": ko["asal_eylemsizlik_kgm2"]},
                   "ozet": "Asal eylemsizlik momentleri %s kg·m²" % ", ".join(f"{x:.4g}" for x in ko["asal_eylemsizlik_kgm2"])})
    # Çakışma (montaj konumu)
    try:
        ck = montaj.cakisma()
        analiz.append({"tur": "cakisma", "parca": None, "sonuc": {"girisimler": ck, "durum": "montaj konumu"},
                       "ozet": ("Çakışma yok (montaj konumu)." if not ck else
                                "Girişim var: " + "; ".join(f"{c['a']} ile {c['b']} ({c['hacim_mm3']:.4g} mm³)" for c in ck))})
    except Exception as e:
        uyarilar.append(f"Çakışma denetimi yapılamadı: {type(e).__name__}: {e}")
    # Kinematik
    serb = montaj.serbestlik()
    try:
        if isinstance(kareler, list):
            kr = montaj.kareler(eklemler=kareler)
        else:
            kr = montaj.kareler(n=int(kareler or 24)) if montaj.baglantilar else []
    except Exception as e:
        kr = []
        uyarilar.append(f"Kinematik kareler üretilemedi: {type(e).__name__}: {e}")
    if hareket_cakisma and kr and serb["bagimsiz_eklemler"]:
        try:
            hc = montaj.hareket_cakismasi(kr)
            ciftler = sorted({(c["a"], c["b"]) for c in hc})
            analiz.append({"tur": "cakisma", "parca": None,
                           "sonuc": {"girisimler": hc, "durum": "hareket boyunca (örneklenmiş kareler)"},
                           "ozet": ("Hareket boyunca çakışma yok (örneklenen karelerde)." if not hc else
                                    "Hareket boyunca girişim: " + ", ".join(f"{a} ile {b}" for a, b in ciftler))})
        except Exception as e:
            uyarilar.append(f"Hareket çakışması denetlenemedi: {type(e).__name__}: {e}")
    analiz.append({"tur": "serbestlik", "parca": None, "sonuc": serb,
                   "ozet": f"Serbestlik derecesi {serb['serbestlik']} ({serb['yontem'].split(':')[0]})"})
    # Kullanıcının istediği analizler (dayanım, dinamik)
    for a in montaj.analizler:
        a2 = dict(a)
        if a2.get("tur") == "dinamik":
            s = dict(a2.get("sonuc") or {})
            y_mjcf = os.path.join(hedef, "dinamik.xml")
            with open(y_mjcf, "w", encoding="utf-8") as f:
                f.write(s.pop("mjcf", ""))
            s["mjcf_dosyasi"] = rel(y_mjcf)
            a2["sonuc"] = s
        analiz.append(a2)
    sonuc = {
        "birim": "mm", "ad": montaj.ad,
        "parcalar": parcalar_json,
        "baglantilar": [j.json() for j in montaj.baglantilar.values()],
        "montaj": {"glb": rel(y_mglb), "step": rel(y_mstep), "dugum_sayisi": dugum},
        "kinematik": {"serbestlik": serb["serbestlik"], "yontem": serb["yontem"],
                      "bagimsiz_eklemler": serb["bagimsiz_eklemler"], "kareler": kr},
        "analiz": analiz,
        "parametreler": dict(parametreler or {}),
        "uyarilar": uyarilar,
        "sure_ms": int((time.monotonic() - t0) * 1000),
    }
    if kod is not None:
        sonuc["kod_uzunluk"] = len(kod)
    y_json = os.path.join(hedef, json_dosyasi)
    with open(y_json, "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False, default=_json_cevir)
    sonuc["_json_yolu"] = rel(y_json)
    return sonuc


def _json_cevir(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return str(o)
