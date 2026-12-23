"""Basit dayanım analizi.

1) kiris(): Euler-Bernoulli kiriş ve dairesel/dikdörtgen kesitli mil burulma formülleri (kapalı form). Eğilme + burulma +
   eksenel yük, von Mises eşdeğer gerilmesi, güvenlik katsayısı, eksenel basıda Euler burkulması. Kayma gerilmesi
   (enine kuvvetten) ve gerilme yığılmaları hesaba katılmaz.
2) fem(): scikit-fem ile tek parçada doğrusal elastik statik sonlu eleman çözümü (ikinci derece dörtyüzlü, P2).
   Ağ TetGen ile parçanın yüzey ağından üretilir. Sınır koşulları sınır kutusu yüzlerine göre seçilir
   ("xmin", "xmax", "ymin", ...). Mesnet köşelerinde tekil gerilme olabileceği için en büyük değerin yanında %99'luk
   değer de verilir.

Birimler: mm, N, MPa (N/mm²), N·mm.
"""
from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from . import sekil as sk


def _kesit(kesit: dict) -> dict:
    t = str(kesit.get("tur", "daire")).lower()
    if t in ("daire", "dolu", "mil", "circle"):
        d = float(kesit["d"])
        A = math.pi * d ** 2 / 4
        I = math.pi * d ** 4 / 64
        J = math.pi * d ** 4 / 32
        return {"tur": "daire", "A": A, "I": I, "J": J, "c": d / 2, "r": d / 2, "tanim": f"dolu daire d={d:g} mm"}
    if t in ("boru", "tup", "halka", "tube"):
        D, d = float(kesit["D"]), float(kesit["d"])
        if not 0 <= d < D:
            raise ValueError("Boru kesitinde 0 ≤ d < D olmalı.")
        A = math.pi * (D ** 2 - d ** 2) / 4
        I = math.pi * (D ** 4 - d ** 4) / 64
        J = math.pi * (D ** 4 - d ** 4) / 32
        return {"tur": "boru", "A": A, "I": I, "J": J, "c": D / 2, "r": D / 2, "tanim": f"boru D={D:g} d={d:g} mm"}
    if t in ("dikdortgen", "dikdörtgen", "rect", "kare"):
        b = float(kesit["b"])
        h = float(kesit.get("h", b))
        A = b * h
        I = b * h ** 3 / 12                       # eğilme h yönünde (yük h doğrultusunda)
        uzun, kisa = max(b, h), min(b, h)
        # Roark: dikdörtgen burulma, τmax = T (3a + 1.8b) / (a² b²), a uzun kenar, b kısa kenar
        return {"tur": "dikdortgen", "A": A, "I": I, "J": None, "c": h / 2, "uzun": uzun, "kisa": kisa,
                "tanim": f"dikdörtgen b={b:g} h={h:g} mm (yük h doğrultusunda)"}
    raise ValueError("Kesit türü 'daire', 'boru' ya da 'dikdortgen' olmalı.")


def kiris(parca, *, kesit: dict, uzunluk: float, mesnet: str = "ankastre", yuk: Optional[dict] = None,
          tork_Nmm: float = 0.0, eksenel_N: float = 0.0, malzeme: Optional[dict] = None) -> dict:
    """Kiriş/mil formülleriyle dayanım.

    kesit: {"tur": "daire", "d": 20} | {"tur": "boru", "D": 30, "d": 24} | {"tur": "dikdortgen", "b": 20, "h": 40}
    mesnet: "ankastre" (bir ucu sabit, öbürü serbest) | "basit" (iki ucu basit mesnetli)
    yuk: {"F_N": 500, "konum_mm": L} tekil kuvvet (konum verilmezse ankastrede uç, basitte orta) |
         {"q_N_mm": 2.0} yayılı yük
    """
    m = malzeme or parca.malzeme
    E, akma = m.get("E"), m.get("akma")
    if not E:
        raise ValueError("Malzemenin elastisite modülü (E) yok.")
    L = float(uzunluk)
    if L <= 0:
        raise ValueError("Uzunluk pozitif olmalı.")
    k = _kesit(kesit)
    I, c, A = k["I"], k["c"], k["A"]
    yuk = dict(yuk or {})
    mesnet = str(mesnet).lower()
    if mesnet not in ("ankastre", "basit"):
        raise ValueError("mesnet 'ankastre' ya da 'basit' olmalı.")
    M = 0.0
    sehim = 0.0
    yuk_tanim = "yok"
    if "q_N_mm" in yuk:
        q = float(yuk["q_N_mm"])
        if mesnet == "ankastre":
            M, sehim = q * L ** 2 / 2, q * L ** 4 / (8 * E * I)
        else:
            M, sehim = q * L ** 2 / 8, 5 * q * L ** 4 / (384 * E * I)
        yuk_tanim = f"yayılı q={q:g} N/mm"
    elif "F_N" in yuk:
        F = float(yuk["F_N"])
        if mesnet == "ankastre":
            a = float(yuk.get("konum_mm", L))
            if not 0 < a <= L:
                raise ValueError("Kuvvetin konumu 0 < a ≤ L olmalı.")
            M = F * a
            sehim = F * a ** 2 * (3 * L - a) / (6 * E * I)         # serbest uçtaki sehim
        else:
            a = float(yuk.get("konum_mm", L / 2))
            if not 0 < a < L:
                raise ValueError("Kuvvetin konumu 0 < a < L olmalı.")
            b = L - a
            M = F * a * b / L
            bb = min(a, b)
            sehim = F * bb * (L ** 2 - bb ** 2) ** 1.5 / (9 * math.sqrt(3) * E * I * L)   # en büyük sehim
        yuk_tanim = f"tekil F={F:g} N, a={a:g} mm"
    sigma_b = M * c / I
    sigma_a = float(eksenel_N) / A
    sigma = abs(sigma_b) + abs(sigma_a)
    T = float(tork_Nmm)
    if T:
        if k["J"] is not None:
            tau = T * k["r"] / k["J"]
        else:
            a_, b_ = k["uzun"], k["kisa"]
            tau = T * (3 * a_ + 1.8 * b_) / (a_ ** 2 * b_ ** 2)
    else:
        tau = 0.0
    vm = math.sqrt(sigma ** 2 + 3 * tau ** 2)
    sonuc: dict[str, Any] = {
        "kesit": k["tanim"], "uzunluk_mm": L, "mesnet": mesnet, "yuk": yuk_tanim, "tork_Nmm": T, "eksenel_N": eksenel_N,
        "egilme_momenti_Nmm": M, "egilme_gerilmesi_MPa": sigma_b, "eksenel_gerilme_MPa": sigma_a,
        "burulma_gerilmesi_MPa": tau, "von_mises_MPa": vm, "en_buyuk_sehim_mm": sehim,
        "malzeme": m.get("ad"), "akma_MPa": akma,
        "guvenlik_katsayisi": (akma / vm) if (akma and vm > 0) else None,
    }
    if eksenel_N < 0:
        K = 2.0 if mesnet == "ankastre" else 1.0
        Pcr = math.pi ** 2 * E * I / (K * L) ** 2
        sonuc["burkulma_yuku_N"] = Pcr
        sonuc["burkulma_guvenlik"] = Pcr / abs(eksenel_N)
    gk = sonuc["guvenlik_katsayisi"]
    ozet = (f"{parca.ad}: kiriş formülü ({mesnet}), σ_vM = {vm:.3g} MPa, sehim = {sehim:.3g} mm"
            + (f", güvenlik katsayısı = {gk:.2f}" if gk else ""))
    if gk is not None and gk < 1:
        ozet += " (AKMA AŞILIYOR)"
    return {"tur": "gerilme", "parca": parca.kimlik, "yontem": "kiris",
            "yontem_aciklama": "Euler-Bernoulli kiriş ve burulma formülleri (kapalı form); kayma ve gerilme yığılması yok",
            "sonuc": sonuc, "ozet": ozet}


# ---------------------------------------------------------------------- sonlu eleman
def _secici(ad: Any, kmin: np.ndarray, kmax: np.ndarray, tol: float):
    if callable(ad):
        return ad
    s = str(ad).lower()
    eksen = {"x": 0, "y": 1, "z": 2}.get(s[:1])
    if eksen is None or s[1:] not in ("min", "max"):
        raise ValueError("Yüz seçici 'xmin', 'xmax', 'ymin', 'ymax', 'zmin' ya da 'zmax' olmalı "
                         "(ya da x dizisini alıp bool dönen bir fonksiyon).")
    if s.endswith("min"):
        deger = kmin[eksen]
        return lambda x: np.abs(x[eksen] - deger) < tol
    deger = kmax[eksen]
    return lambda x: np.abs(x[eksen] - deger) < tol


def _dortyuzlu_ag(sekil, hedef_eleman: int, tolerans: Optional[float]):
    import tetgen
    import trimesh
    V, F = sk.ag(sekil, tolerans)
    tm = trimesh.Trimesh(V, F, process=True)
    tm.merge_vertices()
    tm.remove_unreferenced_vertices()
    if not tm.is_watertight:
        trimesh.repair.fill_holes(tm)
    if not tm.is_watertight:
        raise RuntimeError("Parçanın yüzey ağı kapalı değil; sonlu eleman ağı üretilemedi.")
    hacim = abs(tm.volume)
    tg = tetgen.TetGen(np.asarray(tm.vertices, dtype=float), np.asarray(tm.faces, dtype=np.int32))
    maxv = hacim / max(200, int(hedef_eleman))
    sonuc = tg.tetrahedralize(order=1, mindihedral=12.0, minratio=1.6, maxvolume=maxv, fixedvolume=True,
                                quality=True, verbose=0)
    dugum, eleman = sonuc[0], sonuc[1]
    return np.asarray(dugum, dtype=float), np.asarray(eleman, dtype=np.int64)


def fem(parca, *, sabit: Any = "xmin", yuk: Optional[dict] = None, hedef_eleman: int = 4000,
        tolerans: Optional[float] = None, malzeme: Optional[dict] = None, derece: int = 2) -> dict:
    """scikit-fem ile statik doğrusal elastik analiz (parçanın kendi koordinatlarında).

    sabit: tamamen sabitlenen yüz ("xmin" vb.) ya da yüz listesi.
    yuk: {"yuz": "xmax", "kuvvet_N": [Fx, Fy, Fz]} (toplam kuvvet yüzeye düzgün yayılır) ya da
         {"yuz": "zmax", "basinc_MPa": p} (yüzeye dik, içe doğru) ya da bunların listesi.
    """
    import skfem
    from skfem.helpers import ddot, sym_grad, trace, eye, dot
    from skfem.models.elasticity import lame_parameters

    m = malzeme or parca.malzeme
    E, nu, akma = float(m["E"]), float(m.get("nu", 0.3)), m.get("akma")
    dugum, eleman = _dortyuzlu_ag(parca.sekil, hedef_eleman, tolerans)
    mesh = skfem.MeshTet(dugum.T.copy(), eleman.T.copy())
    kmin, kmax = dugum.min(axis=0), dugum.max(axis=0)
    tol = 1e-3 * float(np.linalg.norm(kmax - kmin)) + 1e-9
    el = skfem.ElementVector(skfem.ElementTetP2() if derece == 2 else skfem.ElementTetP1())
    ib = skfem.Basis(mesh, el, intorder=2 * derece)
    lam, mu = lame_parameters(E, nu)

    @skfem.BilinearForm
    def elastik(u, v, w):
        eps_u = sym_grad(u)
        sig = 2.0 * mu * eps_u + lam * eye(trace(eps_u), 3)
        return ddot(sig, sym_grad(v))

    K = elastik.assemble(ib)
    f = np.zeros(K.shape[0])
    yukler = yuk if isinstance(yuk, list) else [yuk or {}]
    yuk_tanim = []
    for y in yukler:
        if not y:
            continue
        sec = _secici(y.get("yuz", "xmax"), kmin, kmax, tol)
        yuzler = mesh.facets_satisfying(sec)
        if len(yuzler) == 0:
            raise ValueError(f"Yük yüzü '{y.get('yuz')}' üzerinde ağ yüzü bulunamadı.")
        fb = skfem.FacetBasis(mesh, el, facets=yuzler, intorder=2 * derece)

        @skfem.Functional
        def alan_f(w):
            return 1.0 + 0.0 * w.x[0]
        alan = float(alan_f.assemble(fb))
        if "kuvvet_N" in y:
            t = np.asarray(y["kuvvet_N"], dtype=float) / alan

            @skfem.LinearForm
            def cekme(v, w):
                return t[0] * v[0] + t[1] * v[1] + t[2] * v[2]
            f += cekme.assemble(fb)
            yuk_tanim.append(f"{y.get('yuz')}: toplam kuvvet {[round(float(x), 6) for x in y["kuvvet_N"]]} N, alan {alan:.4g} mm²")
        elif "basinc_MPa" in y:
            p = float(y["basinc_MPa"])

            @skfem.LinearForm
            def basinc(v, w):
                return -p * dot(w.n, v)
            f += basinc.assemble(fb)
            yuk_tanim.append(f"{y.get('yuz')}: basınç {p:g} MPa, alan {alan:.4g} mm²")
    sabitler = sabit if isinstance(sabit, list) else [sabit]
    D = np.concatenate([ib.get_dofs(_secici(s, kmin, kmax, tol)).all() for s in sabitler])
    if D.size == 0:
        raise ValueError("Sabit yüzde ağ düğümü bulunamadı.")
    u = skfem.solve(*skfem.condense(K, f, D=D))
    # Gerilmeler (kareleme noktalarında)
    ui = ib.interpolate(u)
    eps = sym_grad(ui)
    sig = 2.0 * mu * eps + lam * eye(trace(eps), 3)
    s = sig
    vm = np.sqrt(0.5 * ((s[0, 0] - s[1, 1]) ** 2 + (s[1, 1] - s[2, 2]) ** 2 + (s[2, 2] - s[0, 0]) ** 2)
                 + 3.0 * (s[0, 1] ** 2 + s[1, 2] ** 2 + s[0, 2] ** 2))
    vm_max = float(np.max(vm))
    vm_99 = float(np.percentile(vm, 99))
    yer = u[ib.nodal_dofs].T if hasattr(ib, "nodal_dofs") else u.reshape(-1, 3)
    yer_buyuklugu = np.linalg.norm(yer, axis=1)
    sonuc = {
        "eleman_sayisi": int(mesh.t.shape[1]), "dugum_sayisi": int(mesh.p.shape[1]),
        "eleman_turu": "ikinci derece dörtyüzlü (P2)" if derece == 2 else "birinci derece dörtyüzlü (P1)",
        "serbestlik_sayisi": int(K.shape[0]), "sabit": [str(x) for x in sabitler], "yukler": yuk_tanim,
        "en_buyuk_yer_degistirme_mm": float(np.max(yer_buyuklugu)),
        "von_mises_en_buyuk_MPa": vm_max, "von_mises_yuzde99_MPa": vm_99,
        "malzeme": m.get("ad"), "E_MPa": E, "nu": nu, "akma_MPa": akma,
        "guvenlik_katsayisi": (akma / vm_max) if (akma and vm_max > 0) else None,
        "guvenlik_katsayisi_yuzde99": (akma / vm_99) if (akma and vm_99 > 0) else None,
    }
    gk = sonuc["guvenlik_katsayisi"]
    ozet = (f"{parca.ad}: sonlu eleman (scikit-fem, {sonuc['eleman_sayisi']} P{derece} eleman), "
            f"σ_vM,max = {vm_max:.3g} MPa (%99: {vm_99:.3g}), yer değiştirme = {sonuc['en_buyuk_yer_degistirme_mm']:.3g} mm"
            + (f", güvenlik katsayısı = {gk:.2f}" if gk else ""))
    if gk is not None and gk < 1:
        ozet += " (AKMA AŞILIYOR)"
    return {"tur": "gerilme", "parca": parca.kimlik, "yontem": "fem",
            "yontem_aciklama": "scikit-fem doğrusal elastik statik sonlu eleman (TetGen ağı); küçük şekil değiştirme varsayımı",
            "sonuc": sonuc, "ozet": ozet}
