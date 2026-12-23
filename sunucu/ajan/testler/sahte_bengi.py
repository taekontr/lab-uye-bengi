"""Sahte Bengi köprüsü (laboratuvar/kopru.php'nin sözleşmedeki davranışı), HMAC doğrulamalı."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response


class SahteBengi:
    def __init__(self, sir: str):
        self.sir = sir
        self.kayitlar: dict[str, dict] = {}
        self.eylemler: list[str] = []
        self.govde_boyutlari: list[int] = []
        self.esitle_cagrilari: list[dict] = []
        self.komutlar: list[str] = []
        self.nabizlar: list[dict] = []
        self.dosyalar: dict[int, tuple[dict, bytes]] = {}
        self.alindi: list = []
        self.kapanis: list[str] = []
        self.adimlar: list[dict] = []
        self.ayar = {"gunluk": 50, "es_zamanli": 3, "oncelikli_koruma": False, "uye_koruma": True}
        self.app = self._uygulama()

    def _imza_dogru(self, zaman: str, govde: bytes, imza: str) -> bool:
        beklenen = hmac.new(self.sir.encode(), zaman.encode() + b"\n" + govde, hashlib.sha256).hexdigest()
        return hmac.compare_digest(beklenen, imza or "")

    def _uygulama(self) -> FastAPI:
        app = FastAPI()
        b = self

        @app.post("/laboratuvar/kopru.php")
        async def kopru(request: Request):
            govde = await request.body()
            zaman = request.headers.get("x-lab-zaman", "")
            if not zaman.isdigit() or abs(time.time() - int(zaman)) > 300:
                return JSONResponse({"ok": False, "hata": "zaman"}, status_code=401)
            if not b._imza_dogru(zaman, govde, request.headers.get("x-lab-imza", "")):
                return JSONResponse({"ok": False, "hata": "imza"}, status_code=401)
            if len(govde) > 4 * 1024 * 1024:
                return JSONResponse({"ok": False, "hata": "buyuk"}, status_code=413)
            j = json.loads(govde)
            e = j.get("eylem")
            b.eylemler.append(e)
            if e == "esitle":
                b.govde_boyutlari.append(len(govde))
                b.esitle_cagrilari.append({"adet": len(j["kayitlar"]), "son": j.get("son")})
                n = 0
                for k in j["kayitlar"]:
                    eski = b.kayitlar.get(k["kimlik"])
                    if eski is None or k["guncelleme"] > eski["guncelleme"]:
                        b.kayitlar[k["kimlik"]] = k
                        n += 1
                return {"ok": True, "alindi": n}
            if e == "geri_yukle":
                imlec = j.get("imlec") or ""
                liste = sorted(b.kayitlar.values(), key=lambda k: (k["guncelleme"], k["kimlik"]))
                if j.get("kaynak") == "bengi":
                    liste = [k for k in liste if k.get("kaynak") == "bengi"]
                liste = [k for k in liste if f"{k['guncelleme']}|{k['kimlik']}" > imlec]
                parca = liste[:int(j.get("sinir") or 500)]
                yeni = f"{parca[-1]['guncelleme']}|{parca[-1]['kimlik']}" if parca else imlec
                return {"ok": True, "kayitlar": parca, "imlec": yeni, "bitti": len(parca) == len(liste)}
            if e == "nabiz":
                b.nabizlar.append(j["durum"])
                k, b.komutlar = b.komutlar, []
                return {"ok": True, "komutlar": k, "ayar": b.ayar}
            if e == "bekleyen_dosyalar":
                return {"ok": True, "dosyalar": [m for i, (m, _) in b.dosyalar.items() if i not in b.alindi]}
            if e == "dosya_alindi":
                b.alindi.append(j["id"])
                return {"ok": True}
            if e == "kapanis":
                b.kapanis.append(j["asama"])
                return {"ok": True}
            if e == "adim":
                b.adimlar.append(j)
                return {"ok": True}
            return JSONResponse({"ok": False, "hata": "eylem"}, status_code=400)

        @app.get("/laboratuvar/kopru.php")
        async def indir(eylem: str, id: int, zaman: str, imza: str):
            beklenen = hmac.new(b.sir.encode(), f"{zaman}\nindir:{id}".encode(), hashlib.sha256).hexdigest()
            if eylem != "dosya_indir" or not hmac.compare_digest(beklenen, imza) or abs(time.time() - int(zaman)) > 300:
                return JSONResponse({"ok": False}, status_code=401)
            if id not in b.dosyalar:
                return JSONResponse({"ok": False}, status_code=404)
            return Response(b.dosyalar[id][1], media_type="application/octet-stream")

        return app

    def dosya_ekle(self, id: int, user_id: int, ad: str, veri: bytes, proje=None, tur: str = "") -> None:
        self.dosyalar[id] = ({"id": id, "user_id": user_id, "proje": proje, "ad": ad, "boyut": len(veri),
                              "tur": tur or ad.rsplit(".", 1)[-1], "sha256": hashlib.sha256(veri).hexdigest()}, veri)
