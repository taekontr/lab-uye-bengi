#!/usr/bin/env python3
"""Testler için sahte Bengi köprüsü: POST /laboratuvar/kopru.php imzasını bağımsız doğrular, olayları
JSON satırları olarak dosyaya yazar. GET / bir Date başlığı döner.

  python3 sahte_bengi.py <port> <sir> <olay_dosyasi>
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, SIR, OLAYLAR = int(sys.argv[1]), sys.argv[2], sys.argv[3]


class Isleyici(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _cevap(self, kod: int, veri: dict) -> None:
        g = json.dumps(veri).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(g)))
        self.end_headers()
        self.wfile.write(g)

    def do_HEAD(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()

    def do_GET(self):  # noqa: N802
        self._cevap(200, {"ok": True})

    def do_POST(self):  # noqa: N802
        govde = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        zaman = self.headers.get("X-Lab-Zaman", "")
        imza = self.headers.get("X-Lab-Imza", "")
        # PHP: hash_hmac('sha256', $zaman . "\n" . $govde, $sir)
        beklenen = hmac.new(SIR.encode(), (zaman + "\n").encode() + govde, hashlib.sha256).hexdigest()
        gecerli = hmac.compare_digest(beklenen, imza) and abs(time.time() - int(zaman or 0)) <= 300
        kayit = {"gecerli": gecerli, "govde": json.loads(govde or b"{}")}
        with open(OLAYLAR, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        if not gecerli:
            return self._cevap(401, {"ok": False, "hata": "imza"})
        if kayit["govde"].get("eylem") == "teshis":
            # Sahte yapay zeka: pay_degistir varsa sınır dışı miktarla onu, yoksa son seçenekten bir öncekini seçer;
            # denenenlerde "liste_disi" varsa listede olmayan bir id döner
            sec = [x["id"] for x in kayit["govde"].get("secenekler") or []]
            if "liste_disi" in (kayit["govde"].get("denenenler") or []):
                return self._cevap(200, {"ok": True, "secim": "rm_rf", "parametreler": {}, "teshis": "x"})
            if "pay_degistir" in sec:
                return self._cevap(200, {"ok": True, "secim": "pay_degistir", "parametreler": {"miktar": 5}, "teshis": "Bellek payı az."})
            return self._cevap(200, {"ok": True, "secim": sec[-2] if len(sec) > 1 else sec[0], "parametreler": {}, "teshis": "Lean derlemesi düştü."})
        if kayit["govde"].get("eylem") == "guncelleme":
            # Testte OLAYLAR + ".guncelle" dosyası varsa bir kez güncelleme isteği döner
            import os
            istek_dosyasi = OLAYLAR + ".guncelle"
            if os.path.exists(istek_dosyasi):
                with open(istek_dosyasi, encoding="utf-8") as f:
                    istek = json.load(f)
                os.unlink(istek_dosyasi)
                return self._cevap(200, {"ok": True, "guncelle": istek})
            return self._cevap(200, {"ok": True, "guncelle": None})
        if kayit["govde"].get("eylem") == "nabiz":
            return self._cevap(200, {"ok": True, "komutlar": [], "ayar": {}})
        self._cevap(200, {"ok": True})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Isleyici).serve_forever()
