"""Kum imajı sağlık denetimi: imaj derlenirken ve kurulumda çalışır. Her ana paketi içe aktarır ve küçük bir gerçek
işlem yapar. Bir şey bozuksa sıfırdan farklı kodla çıkar.

SAGLIK_GEVSEK=1 ise (yalnız geliştirme) ekransız 3B çizim denetimi uyarıya düşer.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback

GEVSEK = os.environ.get("SAGLIK_GEVSEK") == "1"
sonuclar: dict[str, str] = {}
hatali = False


def dene(ad: str, fn, kati: bool = True) -> None:
    global hatali
    t0 = time.monotonic()
    try:
        fn()
        sonuclar[ad] = f"tamam ({time.monotonic() - t0:.1f} sn)"
    except Exception as e:
        sonuclar[ad] = f"HATA: {type(e).__name__}: {str(e)[:200]}"
        if kati:
            hatali = True
            traceback.print_exc()


def bilimsel():
    import numpy as np, scipy.linalg, scipy.integrate, mpmath, sympy as sp
    x = sp.symbols("x")
    assert sp.integrate(sp.exp(-x ** 2), (x, -sp.oo, sp.oo)) == sp.sqrt(sp.pi)
    assert abs(scipy.integrate.quad(lambda t: np.exp(-t * t), -np.inf, np.inf)[0] - np.sqrt(np.pi)) < 1e-9
    assert abs(float(mpmath.zeta(2)) - np.pi ** 2 / 6) < 1e-12
    import flint
    assert int(flint.fmpz(2) ** 100) == 2 ** 100


def derleyiciler():
    import numba, numpy as np, jax, jax.numpy as jnp

    @numba.njit(cache=False)
    def topla(a):
        s = 0.0
        for v in a:
            s += v
        return s
    assert abs(topla(np.arange(10.0)) - 45.0) < 1e-12
    assert float(jax.grad(lambda t: jnp.sin(t))(0.0)) == 1.0


def fizik():
    import qutip, astropy.units as u, pint, uncertainties, fipy
    assert abs(qutip.expect(qutip.sigmaz(), qutip.basis(2, 0)) - 1.0) < 1e-12
    assert abs((1 * u.km).to(u.m).value - 1000) < 1e-9
    ur = pint.UnitRegistry()
    assert abs((1 * ur.eV).to("J").magnitude - 1.602176634e-19) < 1e-28
    import pyscf.gto
    mol = pyscf.gto.M(atom="H 0 0 0; H 0 0 0.74", basis="sto-3g", verbose=0)
    assert mol.nelectron == 2
    import openfermion
    assert openfermion.FermionOperator("1^ 0") is not None


def veri():
    import pandas, polars, statsmodels.api, sklearn.linear_model, h5py, networkx
    with tempfile.TemporaryDirectory() as d:
        with h5py.File(os.path.join(d, "a.h5"), "w") as f:
            f["x"] = [1, 2, 3]


def gorsel():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    with tempfile.TemporaryDirectory() as d:
        fig.savefig(os.path.join(d, "a.png"))
    import plotly.graph_objects as go
    import plotly.io as pio
    png = pio.to_image(go.Figure(go.Scatter(x=[0, 1], y=[0, 1])), format="png", width=200, height=150)
    assert png[:4] == b"\x89PNG"
    import ipywidgets, ipykernel, jupyter_client  # noqa: F401


def uc_boyut_cizim():
    import pyvista as pv
    pv.OFF_SCREEN = True
    p = pv.Plotter(off_screen=True, window_size=(120, 90))
    p.add_mesh(pv.Sphere())
    with tempfile.TemporaryDirectory() as d:
        p.screenshot(os.path.join(d, "a.png"))
    p.close()


def cad():
    import cadquery as cq
    import build123d as bd
    import trimesh, pygltflib, skfem, tetgen, mujoco  # noqa: F401
    import lab_cad
    m = lab_cad.Montaj("deneme")
    m.parca("kutu", cq.Workplane("XY").box(10, 10, 10), malzeme="AL6061")
    m.parca("top", bd.Sphere(3), malzeme="S235", konum=lab_cad.konum(oteleme=(0, 0, 20)))
    m.baglanti("j", "donel", a="kutu", b="top", eksen=(0, 0, 1), merkez=(0, 0, 0))
    with tempfile.TemporaryDirectory() as d:
        j = m.disari_aktar(os.path.join(d, "cad"))
        assert os.path.isfile(os.path.join(d, "cad", "montaj.glb"))
        assert abs(j["parcalar"][0]["kutle_kg"] - 1000 * 2700e-9) < 1e-9


DENETIMLER = [("bilimsel", bilimsel, True), ("derleyiciler", derleyiciler, True), ("fizik", fizik, True),
              ("veri", veri, True), ("gorsel", gorsel, True), ("uc_boyut_cizim", uc_boyut_cizim, not GEVSEK),
              ("cad", cad, True)]

if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Tek denetim (ayrı süreçte: yerel kütüphane çökerse ana denetimi düşürmesin)
        ad = sys.argv[1]
        fn = {a: f for a, f, _ in DENETIMLER}[ad]
        dene(ad, fn)
        print(json.dumps(sonuclar, ensure_ascii=False))
        sys.exit(1 if hatali else 0)
    import subprocess
    for ad, _, kati in DENETIMLER:
        t0 = time.monotonic()
        try:
            p = subprocess.run([sys.executable, os.path.abspath(__file__), ad], capture_output=True, text=True,
                               timeout=600)
            if p.returncode == 0:
                sonuclar[ad] = f"tamam ({time.monotonic() - t0:.1f} sn)"
            else:
                son = (p.stdout.strip().splitlines() or [""])[-1]
                sonuclar[ad] = f"HATA (çıkış {p.returncode}): {son[:300] or p.stderr.strip()[-300:]}"
                if kati:
                    hatali = True
                    sys.stderr.write(p.stderr[-3000:])
        except subprocess.TimeoutExpired:
            sonuclar[ad] = "HATA: zaman aşımı"
            if kati:
                hatali = True
    print(json.dumps(sonuclar, ensure_ascii=False, indent=1))
    sys.exit(1 if hatali else 0)
