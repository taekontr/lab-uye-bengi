"""cad: parametrik CAD (CadQuery / build123d + lab_cad) kumda çalışır; parçalar, montaj, bağlantılar, kütle, çakışma,
kinematik, dayanım ve dinamik sonuçları Tuval `cad` öğesine yazılır (docs/LABORATUVAR.md > CAD ve mühendislik)."""
from __future__ import annotations

import json
import shutil
import uuid

from ..cad import cad_json_dogrula, kernel_kodu
from ._ortak import arac, hata, kirp, kum_calistir
from .temel import AracSonucu, Baglam

ISARET = "@@BENGI_CAD@@"


def _ozet_metni(j: dict) -> str:
    sat = [f"Montaj: {j.get('ad', '')} (birim {j.get('birim')})", "Parçalar:"]
    for p in j.get("parcalar", []):
        o = p.get("olcu") or {}
        sat.append(f"- {p['kimlik']} ({p.get('ad')}): {p.get('malzeme_ad') or p.get('malzeme')}, "
                   f"{o.get('x', 0):.4g}×{o.get('y', 0):.4g}×{o.get('z', 0):.4g} mm, hacim {p.get('hacim_mm3', 0):.6g} mm³, "
                   f"kütle {p.get('kutle_kg', 0):.6g} kg")
    if j.get("baglantilar"):
        sat.append("Bağlantılar:")
        for b in j["baglantilar"]:
            sat.append(f"- {b['kimlik']}: {b['tur']} {b['a']} → {b['b']}, eksen {b['eksen']}, merkez {b['merkez']}"
                       + (f", sınır {b['sinir']}" if b.get("sinir") else "") + (f", oran {b['oran']}" if b.get("oran") else ""))
    k = j.get("kinematik") or {}
    sat.append(f"Serbestlik derecesi: {k.get('serbestlik')} ({str(k.get('yontem', '')).split(':')[0]}); "
               f"bağımsız eklemler: {', '.join(k.get('bagimsiz_eklemler') or []) or 'yok'}; {len(k.get('kareler') or [])} kare")
    sat.append("Analizler:")
    for a in j.get("analiz", []):
        sat.append(f"- [{a.get('tur')}] {a.get('ozet')}")
        if a.get("tur") == "gerilme":
            s = a.get("sonuc") or {}
            sat.append("  " + kirp(json.dumps({k2: v for k2, v in s.items() if not isinstance(v, (list, dict))},
                                              ensure_ascii=False), 900))
    for u in j.get("uyarilar") or []:
        sat.append(f"UYARI: {u}")
    m = j.get("montaj") or {}
    sat.append(f"Dosyalar: montaj {m.get('glb')}, {m.get('step')}; her parça için GLB/STL/STEP.")
    return "\n".join(sat)


async def _cad(b: Baglam, girdi: dict) -> AracSonucu:
    kod = str(girdi.get("kod") or "")
    kimlik = girdi.get("kimlik") or None
    eski = None
    if kimlik:
        eski = await b.depo.tuval_getir(b.kullanici.id, kimlik)
        if not eski or eski["veri"].get("tur") != "cad":
            return hata("Güncellenecek CAD öğesi bulunamadı.", "Bulunamadı")
        if not kod.strip():
            kod = str((eski["veri"].get("meta") or {}).get("kod") or "")
    if not kod.strip():
        return hata("CAD kodu boş.", "Kod yok")
    parametreler = girdi.get("parametreler")
    if isinstance(parametreler, str):
        try:
            parametreler = json.loads(parametreler)
        except Exception:
            parametreler = None
    if parametreler is None and eski:
        parametreler = (eski["veri"].get("meta") or {}).get("parametreler") or {}
    parametreler = parametreler if isinstance(parametreler, dict) else {}
    kareler = girdi.get("kareler", 24)
    gecici = f"cad/_gecici_{uuid.uuid4().hex[:10]}"
    sarmal = kernel_kodu(kod, gecici, parametreler, kareler, bool(girdi.get("hareket_cakisma", True)), ISARET)
    try:
        s = await kum_calistir(b, sarmal)
    except RuntimeError as e:
        return hata(str(e), "Kum yok")
    gecici_yol = b.proje_dizini / gecici
    if s.get("durum") != "tamam":
        shutil.rmtree(gecici_yol, ignore_errors=True)
        iz = str(s.get("hata") or s.get("durum"))
        return AracSonucu(metin="CAD kodu çalışmadı:\n" + kirp(iz, 5000) + ("\n[stdout]\n" + kirp(s.get("stdout", ""), 2000)
                                                                        if s.get("stdout") else ""),
                          ozet=(iz.strip().splitlines() or ["hata"])[-1][:120], durum="hata")
    json_yolu = gecici_yol / "cad.json"
    try:
        icerik = json.loads(json_yolu.read_text(encoding="utf-8"))
    except Exception:
        shutil.rmtree(gecici_yol, ignore_errors=True)
        return hata("CAD çıktısı (cad.json) okunamadı.", "Çıktı yok")
    sorunlar = cad_json_dogrula(icerik, b.proje_dizini)
    if sorunlar:
        shutil.rmtree(gecici_yol, ignore_errors=True)
        return hata("CAD çıktısı eksik: " + "; ".join(sorunlar[:10]), "Eksik çıktı")
    ad = str(girdi.get("ad") or icerik.get("ad") or "CAD")[:120]
    meta = {"kod": kod, "parametreler": parametreler, "bicim": "cad"}
    if not kimlik:  # yeni öğe: kimliği şimdi seç, öğeyi dosyalar yerleşince tek sürümle kaydet
        kimlik = uuid.uuid4().hex
    hedef_rel = f"cad/{kimlik}"
    hedef = b.proje_dizini / hedef_rel
    shutil.rmtree(hedef, ignore_errors=True)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(gecici_yol), str(hedef))
    metin_json = json.dumps(icerik, ensure_ascii=False).replace(f"\"{gecici}/", f"\"{hedef_rel}/")
    icerik = json.loads(metin_json)
    icerik.pop("_json_yolu", None)
    (hedef / "cad.json").write_text(json.dumps(icerik, ensure_ascii=False), encoding="utf-8")
    meta["ozet"] = {"parca": len(icerik.get("parcalar", [])), "serbestlik": (icerik.get("kinematik") or {}).get("serbestlik"),
                    "kutle_kg": next((a["sonuc"].get("kutle_kg") for a in icerik.get("analiz", []) if a.get("tur") == "kutle"),
                                     None)}
    oge = await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "cad", ad, json.dumps(icerik, ensure_ascii=False),
                                    dil="python", meta=meta, kimlik=kimlik)
    girisim = any(a.get("tur") == "cakisma" and (a.get("sonuc") or {}).get("girisimler") for a in icerik.get("analiz", []))
    ozet = f"{len(icerik.get('parcalar', []))} parça, SD {meta['ozet']['serbestlik']}" + (", girişim var" if girisim else "")
    return AracSonucu(metin=_ozet_metni(icerik) + f"\nTuval öğesi: {oge['kimlik']} (sürüm {oge['veri'].get('surum')})",
                      ozet=ozet, tuval=oge["kimlik"], rozet="hesaplandi")


ARACLAR = [
    arac(ad="cad", baslik="CAD modeli kuruluyor", gerek=["kum"],
         aciklama=(
             "Build a parametric 3D CAD model / mechanical assembly in the sandbox and show it on the Canvas "
             "(interactive 3D viewer with part tree, joints, kinematics sliders, analyses, STEP/STL/GLB downloads). "
             "Write CadQuery or build123d code that creates `montaj = Montaj(name)` (from lab_cad import Montaj, konum) "
             "and adds parts and joints:\n"
             "  montaj.parca(id, shape, ad=..., malzeme='AL6061'|'S235'|'C45'|'PASLANMAZ304'|'PLA'|..., renk='#hex', "
             "konum=konum(oteleme=(x,y,z), eksen=(0,0,1), aci=deg))  # shape in its own coords, mm\n"
             "  montaj.baglanti(id, 'sabit'|'donel'|'kayar'|'silindirik'|'kuresel'|'disli', a=parent, b=child, "
             "eksen=(..), merkez=(..) in assembly coords, sinir=(lo,hi) deg or mm, oran=r (disli: driven = r*driver), "
             "bagli=(driver_joint, driven_joint))\n"
             "  montaj.dayanim(part, yontem='kiris', kesit={'tur':'daire','d':10}|{'tur':'boru','D':..,'d':..}|"
             "{'tur':'dikdortgen','b':..,'h':..}, uzunluk=L, mesnet='ankastre'|'basit', yuk={'F_N':..,'konum_mm':..}|"
             "{'q_N_mm':..}, tork_Nmm=.., eksenel_N=..)  or  yontem='fem', sabit='xmin', yuk={'yuz':'xmax',"
             "'kuvvet_N':[Fx,Fy,Fz]} (scikit-fem P2 tetrahedra, part's own coords)\n"
             "  montaj.dinamik(sure_s=2, surucu={'joint': {'hiz': deg_per_s}|{'tork_Nm': T}}, baslangic={'joint': deg})"
             "  (MuJoCo, gravity, no contacts)\n"
             "Mass, center of mass, inertia, interference (static and along the motion), degrees of freedom "
             "(Grübler) and kinematic frames are computed automatically. `parametreler` is available in the code as "
             "the dict P; to regenerate with new parameters pass kimlik + parametreler without kod. Units: mm, kg, N, "
             "MPa, degrees."),
         sema={"properties": {
             "kod": {"type": "string", "description": "CadQuery/build123d + lab_cad code defining `montaj`"},
             "ad": {"type": "string"},
             "parametreler": {"type": "object", "description": "Design parameters, available as P in the code"},
             "kimlik": {"type": "string", "description": "Existing CAD Canvas item to regenerate/update"},
             "kareler": {"description": "Number of kinematic frames (default 24) or explicit [{t, eklemler}]"},
             "hareket_cakisma": {"type": "boolean", "description": "Check interference along the motion (default true)"}}},
         calistir=_cad, canli_sure_sn=1200, gece_sure_sn=3600),
]
