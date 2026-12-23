"""Dinamik benzetim (MuJoCo): montajın eklem ağacından bir MJCF modeli üretir, kütle ve eylemsizlikleri CAD'den
hesaplanan gerçek değerlerle verir, yerçekimi ve isteğe bağlı sürücüler (hız ya da tork) altında zamanda ilerletir.

Sınırlar (açıkça): parçalar arası temas/çarpışma benzetimde KAPALI (çakışma ayrıca geometrik olarak denetlenir);
kapalı kinematik zincirler (döngüler) desteklenmez; dişli bağlantıları eşitlik kısıtıyla (q_sürülen = oran·q_süren)
modellenir; sürtünme yalnız eklem sönümü ('sonum') olarak verilebilir.
Birimler MuJoCo içinde SI (m, kg, s); giriş ve çıkış mm ve derece.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any, Optional

import numpy as np


def _s(v) -> str:
    return " ".join(f"{float(x):.10g}" for x in v)


def mjcf_uret(montaj, yercekimi=(0, 0, -9.81), adim_s: float = 0.0005, sonum: float = 0.0) -> tuple[str, dict]:
    parcalar = montaj.parcalar
    eklemler = [j for j in montaj.baglantilar.values() if j.tur != "disli"]
    cocuk_eklem = {}
    for j in eklemler:
        if j.b in cocuk_eklem:
            raise ValueError(f"'{j.b}' parçası birden çok eklemle bağlı (kapalı zincir); dinamik benzetim ağaç yapı ister.")
        cocuk_eklem[j.b] = j
    kokler = [k for k in parcalar if k not in cocuk_eklem]
    cocuklar: dict[str, list] = {}
    for j in eklemler:
        cocuklar.setdefault(j.a, []).append(j)

    kok = ET.Element("mujoco", model=montaj.ad[:60] or "montaj")
    ET.SubElement(kok, "compiler", angle="degree", autolimits="true")
    ET.SubElement(kok, "option", timestep=f"{adim_s:g}", gravity=_s(yercekimi), integrator="implicitfast")
    varsayilan = ET.SubElement(kok, "default")
    ET.SubElement(varsayilan, "geom", contype="0", conaffinity="0")
    ET.SubElement(varsayilan, "joint", damping=f"{sonum:g}", armature="1e-7")
    dunya = ET.SubElement(kok, "worldbody")
    eklem_adlari: dict[str, list] = {}

    def govde_ekle(ust_el, parca_k: str, cerceve: np.ndarray, ust_cerceve: np.ndarray, eklem):
        p = parcalar[parca_k]
        o = p.ozellikler()
        R, t = p.konum[:3, :3], p.konum[:3, 3]
        g = R @ o["merkez_yerel"] + t                      # mm, dünya
        I = R @ o["I_yerel_kgmm2"] @ R.T * 1e-6            # kg m², dünya eksenleri
        el = ET.SubElement(ust_el, "body", name=parca_k, pos=_s((cerceve - ust_cerceve) / 1000.0))
        if eklem is not None:
            ad = eklem.kimlik
            if eklem.tur == "donel":
                a = {"name": ad, "type": "hinge", "axis": _s(eklem.eksen), "pos": "0 0 0"}
                if eklem.sinir:
                    a["range"] = _s(eklem.sinir)
                ET.SubElement(el, "joint", **a)
                eklem_adlari[ad] = [(ad, "hinge")]
            elif eklem.tur == "kayar":
                a = {"name": ad, "type": "slide", "axis": _s(eklem.eksen), "pos": "0 0 0"}
                if eklem.sinir:
                    a["range"] = _s(np.asarray(eklem.sinir) / 1000.0)
                ET.SubElement(el, "joint", **a)
                eklem_adlari[ad] = [(ad, "slide")]
            elif eklem.tur == "silindirik":
                a = {"name": ad, "type": "hinge", "axis": _s(eklem.eksen), "pos": "0 0 0"}
                if eklem.sinir:
                    a["range"] = _s(eklem.sinir)
                ET.SubElement(el, "joint", **a)
                b = {"name": ad + "__kayma", "type": "slide", "axis": _s(eklem.eksen), "pos": "0 0 0"}
                if eklem.sinir_kayar:
                    b["range"] = _s(np.asarray(eklem.sinir_kayar) / 1000.0)
                ET.SubElement(el, "joint", **b)
                eklem_adlari[ad] = [(ad, "hinge"), (ad + "__kayma", "slide")]
            elif eklem.tur == "kuresel":
                a = {"name": ad, "type": "ball", "pos": "0 0 0"}
                if eklem.sinir:
                    a["range"] = f"0 {abs(float(eklem.sinir[1])):g}"
                ET.SubElement(el, "joint", **a)
                eklem_adlari[ad] = [(ad, "ball")]
            # sabit: eklemsiz alt gövde = kaynaklı
        kutle = max(float(o["kutle_kg"]), 1e-9)
        ET.SubElement(el, "inertial", pos=_s((g - cerceve) / 1000.0), mass=f"{kutle:.10g}",
                      fullinertia=_s([I[0, 0], I[1, 1], I[2, 2], I[0, 1], I[0, 2], I[1, 2]]))
        for j in cocuklar.get(parca_k, []):
            govde_ekle(el, j.b, np.asarray(j.merkez, dtype=float), cerceve, j)

    for k in kokler:
        govde_ekle(dunya, k, np.zeros(3), np.zeros(3), None)
    esit = None
    for j in montaj.baglantilar.values():
        if j.tur == "disli" and j.bagli:
            suren, surulen = j.bagli
            if esit is None:
                esit = ET.SubElement(kok, "equality")
            ET.SubElement(esit, "joint", joint1=surulen, joint2=suren, polycoef=f"0 {j.oran:.10g} 0 0 0")
    return ET.tostring(kok, encoding="unicode"), eklem_adlari


def benzet(montaj, sure_s: float = 2.0, adim_s: float = 0.0005, yercekimi=(0, 0, -9.81),
           surucu: Optional[dict] = None, baslangic: Optional[dict] = None, kare_sayisi: int = 60,
           sonum: float = 0.0) -> dict:
    """surucu: {"eklem": {"hiz": derece/s (ya da mm/s)} | {"tork_Nm": T} | {"kuvvet_N": F}}
    baslangic: {"eklem": açı derece (ya da mm)}"""
    import mujoco

    sure_s = float(sure_s)
    if not 0 < sure_s <= 600:
        raise ValueError("sure_s 0 ile 600 saniye arasında olmalı.")
    xml, adlar = mjcf_uret(montaj, yercekimi, adim_s, sonum)
    surucu = dict(surucu or {})
    if surucu:
        kok = ET.fromstring(xml)
        akt = ET.SubElement(kok, "actuator")
        for ek, ayar in surucu.items():
            if ek not in adlar:
                raise ValueError(f"Sürücü eklemi '{ek}' yok ya da hareketsiz.")
            jad, jtur = adlar[ek][0]
            if jtur == "ball":
                raise ValueError("Küresel ekleme sürücü verilemez.")
            if "hiz" in ayar:
                ET.SubElement(akt, "velocity", name=f"a_{ek}", joint=jad, kv="1")
            elif "tork_Nm" in ayar or "kuvvet_N" in ayar:
                ET.SubElement(akt, "motor", name=f"a_{ek}", joint=jad, gear="1")
            else:
                raise ValueError("Sürücü {'hiz': ...} ya da {'tork_Nm': ...} / {'kuvvet_N': ...} olmalı.")
        xml = ET.tostring(kok, encoding="unicode")
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    # Başlangıç konumu
    for ek, deger in (baslangic or {}).items():
        if ek not in adlar:
            raise ValueError(f"Başlangıç eklemi '{ek}' yok.")
        jad, jtur = adlar[ek][0]
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, jad)
        adr = model.jnt_qposadr[jid]
        data.qpos[adr] = math.radians(float(deger)) if jtur == "hinge" else float(deger) / 1000.0
    mujoco.mj_forward(model, data)
    # Hız sürücülerinin kazancı: eklemin etkin eylemsizliğine göre (zaman sabiti ~ 20 adım)
    ctrl = np.zeros(model.nu)
    for i, (ek, ayar) in enumerate(surucu.items()):
        jad, jtur = adlar[ek][0]
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, jad)
        if "hiz" in ayar:
            dof = model.jnt_dofadr[jid]
            M0 = max(float(model.dof_M0[dof]), 1e-12)
            kv = M0 / (20 * adim_s)
            model.actuator_gainprm[i, 0] = kv
            model.actuator_biasprm[i, 2] = -kv
            v = float(ayar["hiz"])
            ctrl[i] = math.radians(v) if jtur == "hinge" else v / 1000.0
        else:
            ctrl[i] = float(ayar.get("tork_Nm", ayar.get("kuvvet_N", 0.0)))
    adim_sayisi = int(round(sure_s / adim_s))
    kayit_her = max(1, adim_sayisi // max(2, int(kare_sayisi)))
    kareler = []
    en_buyuk_kuvvet = {ek: 0.0 for ek in surucu}

    def eklem_oku() -> dict:
        d = {}
        for ek, liste in adlar.items():
            vals = []
            for jad, jtur in liste:
                jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, jad)
                adr = model.jnt_qposadr[jid]
                if jtur == "hinge":
                    vals.append(math.degrees(float(data.qpos[adr])))
                elif jtur == "slide":
                    vals.append(float(data.qpos[adr]) * 1000.0)
                else:
                    q = data.qpos[adr:adr + 4].copy()
                    v = np.zeros(3)
                    mujoco.mju_quat2Vel(v, q, 1.0)
                    vals.append([math.degrees(x) for x in v])
            d[ek] = vals[0] if len(vals) == 1 else vals
        return d

    data.ctrl[:] = ctrl
    for n in range(adim_sayisi + 1):
        if n % kayit_her == 0 or n == adim_sayisi:
            q = eklem_oku()
            K = montaj.konumlar(q)
            kareler.append({"t": round(n * adim_s, 6), "eklemler": q,
                            "konumlar": {k: np.round(M, 9).tolist() for k, M in K.items()}})
        if n == adim_sayisi:
            break
        mujoco.mj_step(model, data)
        for i, ek in enumerate(surucu):
            en_buyuk_kuvvet[ek] = max(en_buyuk_kuvvet[ek], abs(float(data.actuator_force[i])))
        if not np.all(np.isfinite(data.qpos)):
            raise RuntimeError("Benzetim ıraksadı (sayısal patlama); adım süresini küçült ya da sönüm ekle.")
    son = kareler[-1]["eklemler"] if kareler else {}
    sonuc = {"sure_s": sure_s, "adim_s": adim_s, "yercekimi_m_s2": list(yercekimi), "kare_sayisi": len(kareler),
             "son_eklemler": son, "surucu_en_buyuk_tork_ya_da_kuvvet": en_buyuk_kuvvet, "kareler": kareler,
             "mjcf": xml}
    ozet = f"Dinamik benzetim (MuJoCo {mujoco.__version__}): {sure_s:g} s, {len(kareler)} kare; temaslar kapalı."
    return {"tur": "dinamik", "parca": None, "yontem": "mujoco",
            "yontem_aciklama": "MuJoCo katı cisim dinamiği; kütle/eylemsizlik CAD'den; temas yok, eklem ağacı",
            "sonuc": sonuc, "ozet": ozet}
