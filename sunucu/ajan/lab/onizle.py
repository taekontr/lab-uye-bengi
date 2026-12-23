"""Tuval önizlemesi: sahne, grafik, belge ve HTML öğelerini kendi CSP'siyle, ağsız, tek başına bir HTML belge olarak sunar.

Vendor dosyaları ayar.vendor_dizini altından (/api/vendor/...) gelir; kurulum indirir. Beklenen yollar:
  three/three.module.js (ya da three.module.min.js), three/OrbitControls.js
  plotly/plotly.min.js, 3dmol/3Dmol-min.js, katex/katex.min.js, katex/katex.min.css, katex/auto-render.min.js
Biri yoksa sayfa bunu nazikçe söyler.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Optional

ADAYLAR = {
    "three": ["three/three.module.min.js", "three/three.module.js", "three.module.min.js", "three.module.js"],
    "orbit": ["three/OrbitControls.js", "three/addons/controls/OrbitControls.js", "OrbitControls.js"],
    "plotly": ["plotly/plotly.min.js", "plotly.min.js", "plotly-strict.min.js"],
    "3dmol": ["3dmol/3Dmol-min.js", "3Dmol-min.js", "3dmol/3Dmol.js"],
    "katex": ["katex/katex.min.js", "katex.min.js"],
    "katex_css": ["katex/katex.min.css", "katex.min.css"],
    "katex_auto": ["katex/auto-render.min.js", "katex/contrib/auto-render.min.js", "auto-render.min.js"],
}

STIL = """<style>
html,body{margin:0;height:100%;background:#0f1115;color:#e6e6e6;font:15px/1.55 system-ui,sans-serif}
#kap{position:fixed;inset:0}
.uyari{position:fixed;left:12px;bottom:12px;right:12px;padding:10px 14px;background:#2a2116;color:#f3d9a4;border-radius:8px;font-size:13px}
.belge{max-width:820px;margin:0 auto;padding:28px 22px;white-space:pre-wrap}
pre{white-space:pre-wrap}
</style>"""


def csp(bengi_kok: str) -> str:
    kok = re.sub(r"[^\w:/.\-]", "", bengi_kok or "'none'") or "'none'"
    return ("default-src 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; frame-ancestors {kok}; "
            "base-uri 'none'; form-action 'none'")


class Onizleyici:
    def __init__(self, ayar: dict):
        self.dizin = Path(ayar.get("vendor_dizini") or "/opt/bengi-lab/vendor")
        self.on_ek = "/api/vendor/"

    def bul(self, ad: str) -> Optional[str]:
        for aday in ADAYLAR.get(ad, []):
            if (self.dizin / aday).is_file():
                return aday
        return None

    def vendor_yolu(self, rel: str) -> Optional[Path]:
        try:
            p = (self.dizin / rel).resolve()
            if p.is_file() and self.dizin.resolve() in p.parents:
                return p
        except Exception:
            return None
        return None

    def _betik(self, ad: str, satir_ici: bool, modul: bool = False) -> tuple[str, bool]:
        rel = self.bul(ad)
        if not rel:
            return "", False
        tur = ' type="module"' if modul else ""
        if satir_ici:
            metin = (self.dizin / rel).read_text(encoding="utf-8", errors="replace").replace("</script", "<\\/script")
            return f"<script{tur}>{metin}</script>", True
        return f'<script{tur} src="{self.on_ek}{rel}"></script>', True

    def _uyari(self, metin: str) -> str:
        return f'<div class="uyari">{html.escape(metin)}</div>'

    @staticmethod
    def _js_dize(s: str) -> str:
        return json.dumps(s).replace("</", "<\\/")

    def belge(self, oge: dict, satir_ici: bool = False) -> str:
        v = oge["veri"]
        tur = v.get("tur")
        icerik = str(v.get("icerik") or "")
        meta = v.get("meta") or {}
        bicim = str(meta.get("bicim") or "").lower()
        baslik = html.escape(str(v.get("ad") or "Tuval"))
        if re.match(r"^\s*(<!doctype html|<html)", icerik, re.I) or bicim == "html" or str(v.get("dil")).lower() == "html":
            return self._tam_html(icerik, satir_ici)
        if tur == "sahne" and (bicim == "3dmol" or meta.get("molekul_bicim")):
            return self._molekul(baslik, icerik, meta, satir_ici)
        if tur == "grafik" or (tur == "sahne" and bicim == "plotly") or self._plotly_mu(icerik):
            if bicim == "svg" or icerik.lstrip().startswith("<svg"):
                return f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}</head><body>{icerik}</body></html>"
            return self._plotly(baslik, icerik, satir_ici)
        if tur == "sahne":
            return self._three(baslik, icerik, satir_ici)
        return self._metin(baslik, icerik, satir_ici)

    @staticmethod
    def _plotly_mu(icerik: str) -> bool:
        try:
            j = json.loads(icerik)
            return isinstance(j, dict) and "data" in j
        except Exception:
            return False

    def _tam_html(self, icerik: str, satir_ici: bool) -> str:
        ekler = []
        for ad in ("plotly", "3dmol"):
            if re.search({"plotly": r"\bPlotly\.", "3dmol": r"\$3Dmol\b"}[ad], icerik):
                b, _ = self._betik(ad, satir_ici)
                ekler.append(b)
        three = self.bul("three")
        if three and re.search(r"from\s+['\"]three['\"]|\bTHREE\b", icerik):
            ekler.append(self._importmap(satir_ici))
        enjekte = "".join(ekler)
        if re.search(r"<head[^>]*>", icerik, re.I):
            return re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + enjekte, icerik, count=1, flags=re.I)
        return enjekte + icerik

    def _importmap(self, satir_ici: bool) -> str:
        three, orbit = self.bul("three"), self.bul("orbit")
        if not three:
            return ""
        if satir_ici:
            def veri_url(rel):
                import base64
                return "data:text/javascript;base64," + base64.b64encode((self.dizin / rel).read_bytes()).decode()
            harita = {"three": veri_url(three)}
            if orbit:
                harita["three/addons/controls/OrbitControls.js"] = veri_url(orbit)
        else:
            harita = {"three": self.on_ek + three}
            if orbit:
                harita["three/addons/controls/OrbitControls.js"] = self.on_ek + orbit
        return '<script type="importmap">' + json.dumps({"imports": harita}) + "</script>"

    def _three(self, baslik: str, kod: str, satir_ici: bool) -> str:
        if not self.bul("three"):
            return self._eksik(baslik, "3B sahne kütüphanesi (three.js) bu sunucuda henüz kurulu değil.")
        orbit_var = bool(self.bul("orbit"))
        orbit_import = "import { OrbitControls } from 'three/addons/controls/OrbitControls.js';" if orbit_var else ""
        orbit_kur = "const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true;" if orbit_var \
            else "const controls = { update(){} };"
        betik = f"""
import * as THREE from 'three';
{orbit_import}
const container = document.getElementById('kap');
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0f1115);
const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 0.01, 10000);
camera.position.set(4, 3, 6);
const renderer = new THREE.WebGLRenderer({{ antialias: true, preserveDrawingBuffer: true }});
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
container.appendChild(renderer.domElement);
{orbit_kur}
scene.add(new THREE.AmbientLight(0xffffff, 0.6));
const isik = new THREE.DirectionalLight(0xffffff, 1.0); isik.position.set(5, 10, 7); scene.add(isik);
window.THREE = THREE; window.scene = scene; window.camera = camera; window.renderer = renderer; window.controls = controls;
addEventListener('resize', () => {{ camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); }});
try {{
  const kullanici = new Function('THREE', 'scene', 'camera', 'renderer', 'controls', 'container', {self._js_dize(kod)});
  kullanici(THREE, scene, camera, renderer, controls, container);
}} catch (e) {{
  const d = document.createElement('div'); d.className = 'uyari'; d.textContent = 'Sahne kodu hata verdi: ' + e.message; document.body.appendChild(d);
}}
const saat = new THREE.Clock();
renderer.setAnimationLoop(() => {{ const t = saat.getElapsedTime(); if (typeof window.guncelle === 'function') {{ try {{ window.guncelle(t); }} catch (e) {{}} }} controls.update(); renderer.render(scene, camera); }});
"""
        betik = betik.replace("</script", "<\\/script")
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}"
                f"{self._importmap(satir_ici)}</head><body><div id='kap'></div>"
                f"<script type='module'>{betik}</script></body></html>")

    def _plotly(self, baslik: str, icerik: str, satir_ici: bool) -> str:
        b, var = self._betik("plotly", satir_ici)
        if not var:
            return self._eksik(baslik, "Grafik kütüphanesi (Plotly) bu sunucuda henüz kurulu değil.")
        try:
            fig = json.loads(icerik)
        except Exception:
            return self._metin(baslik, icerik, satir_ici)
        fig_js = json.dumps(fig).replace("</", "<\\/")
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}{b}</head><body>"
                "<div id='kap'></div><script>"
                f"const fig = {fig_js};"
                "const yer = Object.assign({paper_bgcolor:'#0f1115', plot_bgcolor:'#0f1115', font:{color:'#e6e6e6'}}, fig.layout||{});"
                "Plotly.newPlot('kap', fig.data||[], yer, Object.assign({responsive:true, displaylogo:false}, fig.config||{}));"
                "</script></body></html>")

    def _molekul(self, baslik: str, icerik: str, meta: dict, satir_ici: bool) -> str:
        b, var = self._betik("3dmol", satir_ici)
        if not var:
            return self._eksik(baslik, "Molekül görüntüleyici (3Dmol) bu sunucuda henüz kurulu değil.")
        mb = str(meta.get("molekul_bicim") or "pdb").lower()
        stil = json.dumps(meta.get("stil") or {"stick": {}, "sphere": {"scale": 0.25}})
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}{b}</head><body>"
                "<div id='kap'></div><script>"
                "const v = $3Dmol.createViewer(document.getElementById('kap'), {backgroundColor: '#0f1115'});"
                f"v.addModel({self._js_dize(icerik)}, {json.dumps(mb)}); v.setStyle({{}}, {stil}); v.zoomTo(); v.render();"
                "</script></body></html>")

    def _metin(self, baslik: str, icerik: str, satir_ici: bool) -> str:
        css_rel = self.bul("katex_css")
        katex, k_var = self._betik("katex", satir_ici)
        auto, a_var = self._betik("katex_auto", satir_ici)
        css = ""
        if css_rel:
            if satir_ici:
                css = "<style>" + (self.dizin / css_rel).read_text(encoding="utf-8", errors="replace") + "</style>"
            else:
                css = f'<link rel="stylesheet" href="{self.on_ek}{css_rel}">'
        render = ("<script>addEventListener('load',()=>{try{renderMathInElement(document.body,{delimiters:["
                  "{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false},"
                  "{left:'\\\\[',right:'\\\\]',display:true},{left:'\\\\(',right:'\\\\)',display:false}],throwOnError:false})}catch(e){}});</script>"
                  if (k_var and a_var) else "")
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}{css}{katex}{auto}{render}"
                f"</head><body><div class='belge'>{html.escape(icerik)}</div></body></html>")

    def _eksik(self, baslik: str, mesaj: str) -> str:
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{baslik}</title>{STIL}</head><body>"
                f"{self._uyari(mesaj + ' Kurulum tamamlanınca bu önizleme açılacak. Öğeyi yine de indirebilirsin.')}</body></html>")
