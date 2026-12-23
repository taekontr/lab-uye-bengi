"""Şekil yardımcıları: CadQuery / build123d / OCP nesnelerini tek türe (cadquery.Shape) çevirir; dönüşüm, kütle
özellikleri, ağ (tessellation), sınır kutusu, kesişim hacmi."""
from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np


def cq():
    import cadquery
    return cadquery


def sekle_cevir(nesne: Any):
    """CadQuery Workplane/Shape/Assembly, build123d Part/Solid/Compound/BuildPart ya da OCP TopoDS_Shape → cq.Shape."""
    c = cq()
    if nesne is None:
        raise TypeError("Şekil boş (None).")
    # build123d BuildPart bağlamı
    if hasattr(nesne, "part") and not isinstance(nesne, (c.Workplane, c.Shape)) and getattr(nesne, "part", None) is not None:
        nesne = nesne.part
    if isinstance(nesne, c.Workplane):
        degerler = [v for v in nesne.vals() if isinstance(v, c.Shape)]
        if not degerler:
            raise TypeError("Workplane içinde katı yok (önce bir katı oluştur: box, extrude, revolve ...).")
        if len(degerler) == 1:
            return degerler[0]
        return c.Compound.makeCompound(degerler)
    if isinstance(nesne, c.Assembly):
        return nesne.toCompound()
    if isinstance(nesne, c.Shape):
        return nesne
    sarili = getattr(nesne, "wrapped", None)
    if sarili is not None:
        if type(sarili).__module__.startswith("OCP"):
            return c.Shape.cast(sarili)
        return _baska_baglamadan(nesne)
    from OCP.TopoDS import TopoDS_Shape
    if isinstance(nesne, TopoDS_Shape):
        return c.Shape.cast(nesne)
    if isinstance(nesne, (list, tuple)) and nesne:
        return c.Compound.makeCompound([sekle_cevir(x) for x in nesne])
    raise TypeError(f"Şekle çevrilemedi: {type(nesne).__name__}. CadQuery Workplane/Shape ya da build123d Part ver.")


def _baska_baglamadan(nesne):
    """build123d bazı sürümlerde OpenCascade'e başka bir bağlama (nanocct) üzerinden erişir; nesneler doğrudan
    CadQuery'ye (OCP) geçmez. BRep dosyası üzerinden aktarılır (kayıpsız)."""
    import os
    import tempfile
    import build123d as bd
    with tempfile.TemporaryDirectory() as d:
        yol = os.path.join(d, "parca.brep")
        if not isinstance(nesne, bd.Shape):
            nesne = bd.Shape.cast(nesne.wrapped) if hasattr(bd.Shape, "cast") else bd.Compound(nesne.wrapped)
        if not bd.export_brep(nesne, yol) and not os.path.isfile(yol):
            raise RuntimeError("build123d şekli BRep olarak yazılamadı.")
        return cq().importers.importBrep(yol).val()


# ---------------------------------------------------------------------- dönüşümler
def dondurme_matrisi(eksen: Sequence[float], aci_derece: float) -> np.ndarray:
    u = np.asarray(eksen, dtype=float)
    n = np.linalg.norm(u)
    if n < 1e-12:
        raise ValueError("Dönme ekseni sıfır vektör olamaz.")
    u = u / n
    a = math.radians(float(aci_derece))
    K = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def konum(oteleme: Sequence[float] = (0, 0, 0), eksen: Sequence[float] = (0, 0, 1), aci: float = 0.0,
          merkez: Sequence[float] = (0, 0, 0)) -> np.ndarray:
    """4x4 konum matrisi: önce `merkez` etrafında `eksen` boyunca `aci` derece döndür, sonra `oteleme` kadar kaydır."""
    M = np.eye(4)
    R = dondurme_matrisi(eksen, aci) if aci else np.eye(3)
    c = np.asarray(merkez, dtype=float)
    M[:3, :3] = R
    M[:3, 3] = c - R @ c + np.asarray(oteleme, dtype=float)
    return M


def matris(M: Any) -> np.ndarray:
    if M is None:
        return np.eye(4)
    A = np.asarray(M, dtype=float)
    if A.shape == (3, 4):
        A = np.vstack([A, [0, 0, 0, 1]])
    if A.shape != (4, 4):
        raise ValueError("Konum 4x4 (ya da 3x4) bir matris olmalı.")
    R = A[:3, :3]
    if not np.allclose(R @ R.T, np.eye(3), atol=1e-6) or np.linalg.det(R) < 0:
        raise ValueError("Konum matrisinin dönme kısmı dik (ortonormal) ve sağ elli olmalı; ölçekleme kullanılmaz.")
    return A


def donustur(sekil, M: np.ndarray):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    if np.allclose(M, np.eye(4)):
        return sekil
    t = gp_Trsf()
    t.SetValues(*[float(M[i, j]) for i in range(3) for j in range(4)])
    return cq().Shape.cast(BRepBuilderAPI_Transform(sekil.wrapped, t, True).Shape())


# ---------------------------------------------------------------------- özellikler
def hacim_ozellikleri(sekil) -> dict:
    """Birim yoğunlukla: hacim (mm³), ağırlık merkezi (mm), ağırlık merkezine göre eylemsizlik matrisi (mm⁵)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(sekil.wrapped, p)
    V = p.Mass()
    g = p.CentreOfMass()
    I = p.MatrixOfInertia()
    Im = np.array([[I.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])
    return {"hacim": V, "merkez": np.array([g.X(), g.Y(), g.Z()]), "I": Im}


def sinir_kutusu(sekil) -> tuple[np.ndarray, np.ndarray]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    b = Bnd_Box()
    BRepBndLib.Add_s(sekil.wrapped, b, True)
    if b.IsVoid():
        return np.zeros(3), np.zeros(3)
    x0, y0, z0, x1, y1, z1 = b.Get()
    gap = b.GetGap()
    return np.array([x0 + gap, y0 + gap, z0 + gap]), np.array([x1 - gap, y1 - gap, z1 - gap])


def kesisim_hacmi(s1, s2) -> float:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    op = BRepAlgoAPI_Common(s1.wrapped, s2.wrapped)
    if not op.IsDone():
        raise RuntimeError("Kesişim hesaplanamadı.")
    sonuc = op.Shape()
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(sonuc, p)
    return abs(p.Mass())


def en_kisa_mesafe(s1, s2) -> float:
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    d = BRepExtrema_DistShapeShape(s1.wrapped, s2.wrapped)
    if not d.IsDone():
        return float("nan")
    return float(d.Value())


def ag(sekil, tolerans: float | None = None, aci: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    """Üçgen ağ: (köşeler N×3, üçgenler M×3). Tolerans verilmezse boyuta göre seçilir."""
    if tolerans is None:
        a, b = sinir_kutusu(sekil)
        tolerans = max(0.005, 0.0015 * float(np.linalg.norm(b - a)))
    kose, ucgen = sekil.tessellate(tolerans, aci)
    V = np.array([[v.x, v.y, v.z] for v in kose], dtype=float).reshape(-1, 3)
    F = np.array(ucgen, dtype=np.int64).reshape(-1, 3)
    return V, F


def renk_coz(renk: Any) -> tuple[float, float, float, float]:
    if renk is None:
        return (0.7, 0.72, 0.75, 1.0)
    if isinstance(renk, str):
        s = renk.strip().lstrip("#")
        if len(s) in (3, 4):
            s = "".join(ch * 2 for ch in s)
        if len(s) not in (6, 8):
            raise ValueError(f"Renk '#rrggbb' biçiminde olmalı: {renk}")
        d = [int(s[i:i + 2], 16) / 255 for i in range(0, len(s), 2)]
        return (d[0], d[1], d[2], d[3] if len(d) > 3 else 1.0)
    r = [float(x) for x in renk]
    if max(r) > 1:
        r = [x / 255 for x in r]
    return (r[0], r[1], r[2], r[3] if len(r) > 3 else 1.0)


def renk_hex(renk: Any) -> str:
    r, g, b, _ = renk_coz(renk)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))
