"""OpenAI uyumlu sahte model sunucusu (testler ve elle deneme için).

Çalıştırma: python -m testler.sahte_model --port 8000
Testlerde: sunucu = SahteModel(); url = sunucu.baslat()  (arka planda uvicorn)

Senaryo kuralları sırayla denenir; ilk eşleşen kullanılır:
  sunucu.kural(icerir="...", model="lab-ana", sistem="...", son="...", arac_var=True, kez=1,
               dusunce="...", metin="...", arac=[{"ad": "topla", "girdi": {...}}], think_etiket=False,
               gecikme=0.0, hata=503, json={...}, fn=lambda govde: {...})
"""
from __future__ import annotations

import argparse
import asyncio
import json
import socket
import threading
import time
import uuid
from typing import Any, Callable, Optional

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse


def _metin(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return str(c or "")


class SahteModel:
    def __init__(self):
        self.kurallar: list[dict] = []
        self.istekler: list[dict] = []
        self.kapali = False
        self.varsayilan: dict = {"metin": "Tamam, anladım."}
        self.app = self._uygulama()
        self._sunucu: Optional[uvicorn.Server] = None
        self.url = ""

    # ------------------------------------------------------------------ senaryo
    def sifirla(self) -> None:
        self.kurallar.clear()
        self.istekler.clear()
        self.kapali = False
        self.varsayilan = {"metin": "Tamam, anladım."}

    def kural(self, **k) -> dict:
        self.kurallar.append(k)
        return k

    def _esle(self, govde: dict) -> dict:
        mesajlar = govde.get("messages") or []
        son_kullanici = next((_metin(m) for m in reversed(mesajlar) if m.get("role") == "user"), "")
        sistem = next((_metin(m) for m in mesajlar if m.get("role") == "system"), "")
        son = _metin(mesajlar[-1]) if mesajlar else ""
        for k in list(self.kurallar):
            if k.get("model") and k["model"] != govde.get("model"):
                continue
            if k.get("icerir") and k["icerir"] not in son_kullanici:
                continue
            if k.get("icermez") and k["icermez"] in son_kullanici:
                continue
            if k.get("sistem") and k["sistem"] not in sistem:
                continue
            if k.get("son") and k["son"] not in son:
                continue
            if k.get("son_rol") and (not mesajlar or mesajlar[-1].get("role") != k["son_rol"]):
                continue
            if "arac_var" in k and bool(govde.get("tools")) != bool(k["arac_var"]):
                continue
            if k.get("kez") is not None:
                if k["kez"] <= 0:
                    continue
                k["kez"] -= 1
            if k.get("fn"):
                return k["fn"](govde)
            return k
        return self.varsayilan

    # ------------------------------------------------------------------ sunucu
    def _uygulama(self) -> FastAPI:
        app = FastAPI()
        sahte = self

        @app.get("/v1/models")
        async def modeller():
            if sahte.kapali:
                return JSONResponse({"error": "kapali"}, status_code=503)
            return {"object": "list", "data": [{"id": "lab-ana"}, {"id": "lab-koruma"}]}

        @app.get("/metrics")
        async def metrikler():
            return PlainTextResponse('vllm:num_requests_waiting{model_name="lab-ana"} 0.0\n'
                                     'vllm:num_requests_running{model_name="lab-ana"} 1.0\n')

        @app.post("/v1/chat/completions")
        async def tamamla(request: Request):
            govde = await request.json()
            sahte.istekler.append(govde)
            if sahte.kapali:
                return JSONResponse({"error": "kapali"}, status_code=503)
            c = sahte._esle(govde)
            if c.get("hata"):
                return JSONResponse({"error": {"message": c.get("hata_mesaj", "hata")}}, status_code=int(c["hata"]))
            if govde.get("stream"):
                return StreamingResponse(sahte._akis(govde, c), media_type="text/event-stream")
            return sahte._tam(govde, c)

        return app

    @staticmethod
    def _parcala(s: str, n: int = 8) -> list[str]:
        return [s[i:i + n] for i in range(0, len(s), n)] or []

    def _tam(self, govde: dict, c: dict) -> dict:
        metin = json.dumps(c["json"], ensure_ascii=False) if c.get("json") is not None else (c.get("metin") or "")
        mesaj: dict[str, Any] = {"role": "assistant", "content": metin}
        if c.get("dusunce"):
            mesaj["reasoning_content"] = c["dusunce"]
        return {"id": "s", "object": "chat.completion", "model": govde.get("model"),
                "choices": [{"index": 0, "message": mesaj, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}

    async def _akis(self, govde: dict, c: dict):
        kimlik = "chatcmpl-" + uuid.uuid4().hex[:8]
        gecikme = float(c.get("gecikme") or 0)

        def parca(delta: dict, bitis: Optional[str] = None) -> str:
            return "data: " + json.dumps({"id": kimlik, "object": "chat.completion.chunk", "model": govde.get("model"),
                                          "choices": [{"index": 0, "delta": delta, "finish_reason": bitis}]},
                                         ensure_ascii=False) + "\n\n"

        yield parca({"role": "assistant"})
        dusunce = c.get("dusunce") or ""
        metin = json.dumps(c["json"], ensure_ascii=False) if c.get("json") is not None else (c.get("metin") or "")
        if c.get("think_etiket") and dusunce:
            metin = f"<think>{dusunce}</think>{metin}"
            dusunce = ""
        for p in self._parcala(dusunce):
            yield parca({"reasoning_content": p})
            if gecikme:
                await asyncio.sleep(gecikme)
        for p in self._parcala(metin):
            yield parca({"content": p})
            if gecikme:
                await asyncio.sleep(gecikme)
        araclar = c.get("arac") or []
        for i, a in enumerate(araclar):
            args = a.get("ham") if "ham" in a else json.dumps(a.get("girdi") or {}, ensure_ascii=False)
            yarim = len(args) // 2
            yield parca({"tool_calls": [{"index": i, "id": a.get("id") or f"call_{uuid.uuid4().hex[:8]}", "type": "function",
                                         "function": {"name": a["ad"], "arguments": args[:yarim]}}]})
            yield parca({"tool_calls": [{"index": i, "function": {"arguments": args[yarim:]}}]})
        yield parca({}, "tool_calls" if araclar else "stop")
        tok = max(1, (len(metin) + len(c.get("dusunce") or "")) // 4)
        yield "data: " + json.dumps({"id": kimlik, "object": "chat.completion.chunk", "choices": [],
                                     "usage": {"prompt_tokens": 100, "completion_tokens": tok, "total_tokens": 100 + tok}}) + "\n\n"
        yield "data: [DONE]\n\n"

    def baslat(self, port: int = 0) -> str:
        if port == 0:
            s = socket.socket()
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            s.close()
        config = uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="warning", lifespan="off")
        self._sunucu = uvicorn.Server(config)
        t = threading.Thread(target=self._sunucu.run, daemon=True)
        t.start()
        for _ in range(200):
            if self._sunucu.started:
                break
            time.sleep(0.02)
        self.url = f"http://127.0.0.1:{port}/v1"
        return self.url

    def durdur(self) -> None:
        if self._sunucu:
            self._sunucu.should_exit = True


def main() -> None:
    ap = argparse.ArgumentParser(description="Sahte OpenAI uyumlu model sunucusu")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    s = SahteModel()
    s.varsayilan = {"dusunce": "Kısa bir düşünce.", "metin": "Merhaba! Ben sahte laboratuvar modeliyim. $E=mc^2$"}
    uvicorn.run(s.app, host="127.0.0.1", port=a.port)


if __name__ == "__main__":
    main()
