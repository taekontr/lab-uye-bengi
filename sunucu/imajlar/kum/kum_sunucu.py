"""Kum içi çekirdek sunucusu.

Bir Jupyter çekirdeği (ipykernel) açar ve stdin/stdout üzerinden JSON satırlarıyla konuşur. Ağ gerekmez:
servis bu süreci `docker run -i --network none ...` (ya da yerelde doğrudan alt süreç) olarak başlatır.

Gelen komutlar (stdin, her satır bir JSON nesnesi):
  {"tur": "calistir", "id": "...", "kod": "..."}
  {"tur": "kes"}                      çalışan hücreyi keser (çekirdeğe SIGINT)
  {"tur": "yeniden"}                  çekirdeği sıfırlar (değişkenler gider)
  {"tur": "ping"}
  {"tur": "kapat"}

Giden mesajlar (stdout, her satır bir JSON nesnesi):
  {"tur": "hazir", "surum": "...", "python": "..."}
  {"tur": "akis", "id", "akis": "stdout"|"stderr", "metin"}
  {"tur": "gorsel", "id", "yol", "bicim": "png"|"svg"|"plotly"}    yol çalışma dizinine göre
  {"tur": "bitti", "id", "durum": "tamam"|"hata"|"kesildi"|"oldu", "sonuc", "hata", "sure_ms"}
  {"tur": "pong"} ; {"tur": "uyari", "metin"}

Çekirdeğin kendi stdout/stderr'i protokol kanalına karışmaz (ayrı dosyaya gider).
"""
from __future__ import annotations

import base64
import json
import os
import queue
import re
import sys
import threading
import time
import traceback

SURUM = "1"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
GORSEL_DIZINI = "gorseller"
EN_COK_GORSEL = 20
EN_COK_GORSEL_BAYT = 8 * 1024 * 1024

# Protokol kanalı: asıl stdout. Python'un kendi print'leri stderr'e gider.
_PROTO = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1, encoding="utf-8")
sys.stdout = sys.stderr
_YAZ_KILIT = threading.Lock()


def yaz(mesaj: dict) -> None:
    satir = json.dumps(mesaj, ensure_ascii=False)
    with _YAZ_KILIT:
        _PROTO.write(satir + "\n")
        _PROTO.flush()


BASLANGIC_KODU = r'''
import os as _os, sys as _sys, warnings as _w
_os.chdir(%(dizin)r)
if %(dizin)r not in _sys.path:
    _sys.path.insert(0, %(dizin)r)
try:
    import matplotlib as _mpl
    _mpl.use("module://matplotlib_inline.backend_inline")
    from matplotlib_inline.backend_inline import set_matplotlib_formats as _smf
    _smf("png")
    _mpl.rcParams["figure.dpi"] = 110
    _mpl.rcParams["savefig.dpi"] = 110
    _mpl.rcParams["figure.figsize"] = (7.0, 4.5)
except Exception:
    pass
try:
    import plotly.io as _pio
    _pio.renderers.default = "plotly_mimetype"
except Exception:
    pass
try:
    import pyvista as _pv
    _pv.OFF_SCREEN = True
except Exception:
    pass
del _w
'''


class Sunucu:
    def __init__(self, dizin: str, kayit_yolu: str):
        self.dizin = os.path.abspath(dizin)
        self.kayit_yolu = kayit_yolu
        self.km = None
        self.kc = None
        self.komutlar: "queue.Queue[dict]" = queue.Queue()
        self.calisan_id: str | None = None
        self.kesildi = False
        self._sayac = 0
        self._kayit = None

    # ------------------------------------------------------------------ çekirdek
    def cekirdek_ac(self) -> None:
        from jupyter_client import KernelManager

        if self._kayit is None:
            self._kayit = open(self.kayit_yolu, "ab")
        km = KernelManager(kernel_name="python3")
        ortam = dict(os.environ)
        ortam.setdefault("MPLBACKEND", "module://matplotlib_inline.backend_inline")
        ortam["PYTHONUNBUFFERED"] = "1"
        km.start_kernel(cwd=self.dizin, env=ortam, stdout=self._kayit, stderr=self._kayit)
        kc = km.blocking_client()
        kc.start_channels()
        kc.wait_for_ready(timeout=90)
        self.km, self.kc = km, kc
        self._sessiz(BASLANGIC_KODU % {"dizin": self.dizin})

    def cekirdek_kapat(self) -> None:
        try:
            if self.kc is not None:
                self.kc.stop_channels()
        except Exception:
            pass
        try:
            if self.km is not None:
                self.km.shutdown_kernel(now=True)
        except Exception:
            pass
        self.km = self.kc = None

    def _sessiz(self, kod: str) -> None:
        mid = self.kc.execute(kod, silent=True, store_history=False)
        son = time.monotonic() + 60
        while time.monotonic() < son:
            try:
                m = self.kc.get_shell_msg(timeout=1)
            except queue.Empty:
                continue
            if m.get("parent_header", {}).get("msg_id") == mid:
                return

    def canli_mi(self) -> bool:
        try:
            return bool(self.km is not None and self.km.is_alive())
        except Exception:
            return False

    # ------------------------------------------------------------------ görseller
    def _gorsel_kaydet(self, kimlik: str, veri: dict) -> None:
        if self._sayac >= EN_COK_GORSEL * 50:
            return
        os.makedirs(os.path.join(self.dizin, GORSEL_DIZINI), exist_ok=True)
        zaman = time.strftime("%Y%m%d-%H%M%S")
        kok = f"{zaman}_{kimlik[-6:]}_{self._sayac:03d}"
        if "application/vnd.plotly.v1+json" in veri:
            self._sayac += 1
            fig = veri["application/vnd.plotly.v1+json"]
            rel = os.path.join(GORSEL_DIZINI, kok + ".plotly.json")
            with open(os.path.join(self.dizin, rel), "w", encoding="utf-8") as f:
                json.dump(fig, f, ensure_ascii=False)
            yaz({"tur": "gorsel", "id": kimlik, "yol": rel, "bicim": "plotly"})
            png = self._plotly_png(fig)
            if png:
                rel2 = os.path.join(GORSEL_DIZINI, kok + ".png")
                with open(os.path.join(self.dizin, rel2), "wb") as f:
                    f.write(png)
                yaz({"tur": "gorsel", "id": kimlik, "yol": rel2, "bicim": "png", "kaynak": rel})
            return
        if "image/png" in veri:
            self._sayac += 1
            ham = base64.b64decode(veri["image/png"])
            if len(ham) > EN_COK_GORSEL_BAYT:
                yaz({"tur": "uyari", "metin": "Bir görsel çok büyük olduğu için kaydedilmedi."})
                return
            rel = os.path.join(GORSEL_DIZINI, kok + ".png")
            with open(os.path.join(self.dizin, rel), "wb") as f:
                f.write(ham)
            yaz({"tur": "gorsel", "id": kimlik, "yol": rel, "bicim": "png"})
            return
        if "image/svg+xml" in veri:
            self._sayac += 1
            svg = veri["image/svg+xml"]
            svg = "".join(svg) if isinstance(svg, list) else str(svg)
            rel = os.path.join(GORSEL_DIZINI, kok + ".svg")
            with open(os.path.join(self.dizin, rel), "w", encoding="utf-8") as f:
                f.write(svg)
            yaz({"tur": "gorsel", "id": kimlik, "yol": rel, "bicim": "svg"})

    @staticmethod
    def _plotly_png(fig: dict) -> bytes | None:
        try:
            import plotly.io as pio
        except Exception:
            return None
        sonuc: list = []

        def is_():
            try:
                sonuc.append(pio.to_image(fig, format="png", width=900, height=560, scale=1))
            except Exception:
                pass

        t = threading.Thread(target=is_, daemon=True)
        t.start()
        t.join(45)
        return sonuc[0] if sonuc else None

    # ------------------------------------------------------------------ çalıştırma
    def calistir(self, kimlik: str, kod: str) -> None:
        t0 = time.monotonic()
        if not self.canli_mi():
            try:
                self.cekirdek_kapat()
                self.cekirdek_ac()
                yaz({"tur": "uyari", "metin": "Çekirdek yeniden başlatıldı; önceki değişkenler yok."})
            except Exception as e:
                yaz({"tur": "bitti", "id": kimlik, "durum": "hata", "sonuc": None,
                     "hata": f"Çekirdek açılamadı: {e}", "sure_ms": 0})
                return
        self.calisan_id = kimlik
        self.kesildi = False
        mid = self.kc.execute(kod, store_history=True, allow_stdin=False, stop_on_error=True)
        sonuc = None
        hata = None
        durum = "tamam"
        bitti = False
        olum = False
        son_canli = time.monotonic()
        while not bitti:
            try:
                m = self.kc.get_iopub_msg(timeout=0.25)
            except queue.Empty:
                if time.monotonic() - son_canli > 2:
                    son_canli = time.monotonic()
                    if not self.canli_mi():
                        olum = True
                        break
                continue
            except Exception:
                if not self.canli_mi():
                    olum = True
                    break
                continue
            if m.get("parent_header", {}).get("msg_id") != mid:
                continue
            tur = m.get("msg_type")
            c = m.get("content", {})
            if tur == "stream":
                yaz({"tur": "akis", "id": kimlik, "akis": "stderr" if c.get("name") == "stderr" else "stdout",
                     "metin": c.get("text", "")})
            elif tur in ("display_data", "update_display_data"):
                veri = c.get("data", {})
                if any(k in veri for k in ("image/png", "image/svg+xml", "application/vnd.plotly.v1+json")):
                    try:
                        self._gorsel_kaydet(kimlik, veri)
                    except Exception as e:
                        yaz({"tur": "uyari", "metin": f"Görsel kaydedilemedi: {type(e).__name__}"})
                elif "text/plain" in veri:
                    yaz({"tur": "akis", "id": kimlik, "akis": "stdout", "metin": str(veri["text/plain"]) + "\n"})
            elif tur == "execute_result":
                veri = c.get("data", {})
                if any(k in veri for k in ("image/png", "image/svg+xml", "application/vnd.plotly.v1+json")):
                    try:
                        self._gorsel_kaydet(kimlik, veri)
                    except Exception:
                        pass
                sonuc = veri.get("text/plain")
            elif tur == "error":
                iz = "\n".join(ANSI.sub("", s) for s in c.get("traceback", []))
                hata = iz or f"{c.get('ename')}: {c.get('evalue')}"
                durum = "kesildi" if (c.get("ename") == "KeyboardInterrupt" and self.kesildi) else "hata"
            elif tur == "status" and c.get("execution_state") == "idle":
                bitti = True
        if olum:
            durum = "oldu"
            hata = ("Çekirdek çöktü (büyük olasılıkla bellek sınırı aşıldı ya da süreç öldürüldü). "
                    "Değişkenler sıfırlandı.")
            try:
                self.cekirdek_kapat()
                self.cekirdek_ac()
            except Exception:
                pass
        self.calisan_id = None
        yaz({"tur": "bitti", "id": kimlik, "durum": durum, "sonuc": sonuc, "hata": hata,
             "sure_ms": int((time.monotonic() - t0) * 1000)})

    # ------------------------------------------------------------------ döngü
    def okuyucu(self) -> None:
        for satir in sys.stdin:
            satir = satir.strip()
            if not satir:
                continue
            try:
                k = json.loads(satir)
            except Exception:
                yaz({"tur": "uyari", "metin": "Geçersiz komut satırı."})
                continue
            tur = k.get("tur")
            if tur == "kes":
                if self.calisan_id and self.km is not None:
                    self.kesildi = True
                    try:
                        self.km.interrupt_kernel()
                    except Exception:
                        pass
                continue
            if tur == "ping":
                yaz({"tur": "pong", "calisiyor": self.calisan_id})
                continue
            self.komutlar.put(k)
        self.komutlar.put({"tur": "kapat"})

    def calis(self) -> int:
        try:
            self.cekirdek_ac()
        except Exception as e:
            yaz({"tur": "hata", "metin": f"Çekirdek açılamadı: {type(e).__name__}: {e}"})
            return 2
        yaz({"tur": "hazir", "surum": SURUM, "python": sys.version.split()[0]})
        threading.Thread(target=self.okuyucu, daemon=True).start()
        while True:
            k = self.komutlar.get()
            tur = k.get("tur")
            if tur == "kapat":
                break
            if tur == "yeniden":
                self.cekirdek_kapat()
                try:
                    self.cekirdek_ac()
                    yaz({"tur": "yeniden_tamam"})
                except Exception as e:
                    yaz({"tur": "hata", "metin": f"Çekirdek açılamadı: {e}"})
                continue
            if tur == "calistir":
                try:
                    self.calistir(str(k.get("id") or ""), str(k.get("kod") or ""))
                except Exception:
                    yaz({"tur": "bitti", "id": k.get("id"), "durum": "hata", "sonuc": None,
                         "hata": "Kum sunucusu hatası: " + traceback.format_exc()[-1500:], "sure_ms": 0})
        self.cekirdek_kapat()
        return 0


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--dizin", default=os.environ.get("KUM_DIZIN", "/calisma"))
    ap.add_argument("--kayit", default=os.environ.get("KUM_KAYIT", "/tmp/cekirdek.log"))
    a = ap.parse_args()
    os.makedirs(a.dizin, exist_ok=True)
    return Sunucu(a.dizin, a.kayit).calis()


if __name__ == "__main__":
    sys.exit(main())
