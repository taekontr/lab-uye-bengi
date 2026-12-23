#!/usr/bin/env python3
"""Testler için sahte Hugging Face API'si (HF_ENDPOINT ile). Depolar aşağıdaki DEPOLAR sözlüğünde.

  python3 sahte_hf.py <port>
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

GB = 1024 ** 3
QWEN_SABLON = "{% if enable_thinking %}<think>{% endif %}<tool_call>\n{\"name\": ...}</tool_call>"
QWEN_XML_SABLON = "{% if enable_thinking %}<think>{% endif %}<tool_call>\n<function=x>\n</function>\n</tool_call>"


def depo(boyut_gb: float, cfg: dict, sablon: str | None = None, kilitli: bool = False, parca: int = 4) -> dict:
    dosyalar = {"config.json": 1500, "tokenizer.json": 11_000_000, "tokenizer_config.json": 9000,
                "generation_config.json": 200, "model.safetensors.index.json": 60_000,
                "original/consolidated.pth": 99 * GB}
    for i in range(parca):
        dosyalar[f"model-{i + 1:05d}-of-{parca:05d}.safetensors"] = int(boyut_gb * GB / parca)
    if sablon:
        dosyalar["chat_template.jinja"] = len(sablon)
    return {"cfg": cfg, "dosyalar": dosyalar, "sablon": sablon, "kilitli": kilitli}


def qwen(katman: int, kv: int, bas: int, gizli: int, uzun: int = 40960, tur: str = "qwen3") -> dict:
    return {"architectures": ["Qwen3ForCausalLM"], "model_type": tur, "num_hidden_layers": katman,
            "num_attention_heads": bas, "num_key_value_heads": kv, "head_dim": 128, "hidden_size": gizli,
            "max_position_embeddings": uzun}


DEPOLAR = {
    # asıl kip: ilk aday yok, ikincisi kilitli, üçüncüsü var
    "Qwen/Qwen3.8-27B-FP8": depo(28.5, qwen(64, 8, 40, 5120, 262144), QWEN_XML_SABLON, kilitli=True),
    "Qwen/Qwen3-32B-FP8": depo(33.0, qwen(64, 8, 64, 5120, 40960), QWEN_SABLON, parca=7),
    "Goedel-LM/Goedel-Prover-V2-8B": depo(16.4, qwen(36, 8, 32, 4096, 40960)),
    "allenai/olmOCR-7B-0725-FP8": depo(9.2, {"architectures": ["Qwen2_5_VLForConditionalGeneration"],
                                             "model_type": "qwen2_5_vl", "vision_config": {"depth": 32},
                                             "num_hidden_layers": 28, "num_attention_heads": 28,
                                             "num_key_value_heads": 4, "hidden_size": 3584,
                                             "max_position_embeddings": 128000}),
    "Qwen/Qwen3Guard-Gen-4B": depo(8.1, qwen(36, 8, 32, 2560, 32768), QWEN_SABLON, parca=2),
    "Qwen/Qwen3Guard-Gen-0.6B": depo(1.5, qwen(28, 8, 16, 1024, 32768), QWEN_SABLON, parca=1),
    "Qwen/Qwen3-Embedding-0.6B": depo(1.2, qwen(28, 8, 16, 1024, 32768), parca=1),
    # deneme kipi
    "RedHatAI/Qwen3.8-27B-INT4": depo(18.6, {
        "architectures": ["Qwen3_5ForConditionalGeneration"], "model_type": "qwen3_5", "vision_config": {"depth": 27},
        "text_config": {"num_hidden_layers": 64, "num_attention_heads": 24, "num_key_value_heads": 4, "head_dim": 256,
                        "hidden_size": 5120, "max_position_embeddings": 262144,
                        "layer_types": (["linear_attention"] * 3 + ["full_attention"]) * 16}}, QWEN_XML_SABLON, parca=1),
    "Qwen/Qwen3-14B-AWQ": depo(9.9, qwen(40, 8, 40, 5120, 40960), QWEN_SABLON, parca=2),
    "Qwen/Qwen3-8B-FP8": depo(8.8, qwen(36, 8, 32, 4096, 40960), QWEN_SABLON, parca=2),
}
DEPOLAR["RedHatAI/Qwen3.8-27B-INT4"]["dosyalar"]["model_mtp.safetensors"] = int(0.85 * GB)
_HIBRIT = DEPOLAR["RedHatAI/Qwen3.8-27B-INT4"]["cfg"]


def _hibrit(boyut_gb: float, nicem: dict | None = None, kilitli: bool = False) -> dict:
    cfg = json.loads(json.dumps(_HIBRIT))
    if nicem:
        cfg["quantization_config"] = nicem
    d = depo(boyut_gb, cfg, QWEN_XML_SABLON, kilitli=kilitli, parca=1)
    d["dosyalar"]["model-mtp.safetensors"] = int(0.85 * GB)
    return d


# sansürsüz adaylar (boyutlar Hugging Face'teki gerçek depolara yakın, GiB)
DEPOLAR["orcarouter/Qwen3.8-27B-Uncensored-FP8"] = _hibrit(28.0, {"quant_method": "fp8", "weight_block_size": [128, 128]}, kilitli=True)
DEPOLAR["huihui-ai/Huihui-Qwen3.8-27B-abliterated"] = _hibrit(51.0)
DEPOLAR["twolven/Qwen3.8-27B-abliterated-AWQ-MTP"] = _hibrit(17.4, {"quant_method": "compressed-tensors", "format": "pack-quantized"})
DEPOLAR["sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4"] = _hibrit(18.3, {"quant_method": "compressed-tensors",
                                                                             "config_groups": {"g0": {"format": "nvfp4-pack-quantized"}}})


def _gguf(dosyalar: dict) -> dict:
    return {"cfg": {}, "dosyalar": {".gitattributes": 7000, **{k: int(v * 1e9) for k, v in dosyalar.items()}},
            "sablon": None, "kilitli": False}


_H = "Huihui-Qwen3.8-27B-abliterated"
DEPOLAR["huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF"] = _gguf({
    f"{_H}-Q8_0.gguf": 29.0, f"{_H}-Q8_0_L.gguf": 38.8, f"{_H}-Q6_K.gguf": 22.4, f"{_H}-Q5_K.gguf": 19.5,
    f"{_H}-Q4_K.gguf": 16.8, f"{_H}-UD-IQ2_S-MTP.gguf": 8.78, f"{_H}-Ternary-Bonsai-PQ2_0.gguf": 7.7})
DEPOLAR["QuantFactory/Qwen3Guard-Gen-0.6B-GGUF"] = _gguf({"Qwen3Guard-Gen-0.6B.Q4_K_M.gguf": 0.48,
                                                          "Qwen3Guard-Gen-0.6B.Q8_0.gguf": 0.8})
DEPOLAR["Qwen/Qwen3-Embedding-0.6B-GGUF"] = _gguf({"Qwen3-Embedding-0.6B-Q8_0.gguf": 0.64, "Qwen3-Embedding-0.6B-f16.gguf": 1.2})
DEPOLAR["unsloth/Qwen3.8-27B-GGUF"] = _gguf({"Qwen3.8-27B-UD-Q4_K_XL.gguf": 17.4,
                                            "BF16/Qwen3.8-27B-BF16-00001-of-00002.gguf": 30.0})


class Isleyici(BaseHTTPRequestHandler):
    def log_message(self, *a):  # sessiz
        pass

    def _json(self, kod: int, veri) -> None:
        g = json.dumps(veri).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(g)))
        self.end_headers()
        self.wfile.write(g)

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        yol = unquote(u.path)
        if yol.startswith("/api/models/"):
            repo = yol[len("/api/models/"):]
            d = DEPOLAR.get(repo)
            if not d:
                return self._json(401, {"error": "Repository Not Found"})
            return self._json(200, {"id": repo, "sha": "a" * 40, "gated": "manual" if d["kilitli"] else False,
                                    "siblings": [{"rfilename": k, "size": v} for k, v in d["dosyalar"].items()]})
        parca = yol.strip("/").split("/")
        if len(parca) >= 5 and parca[2] == "resolve":
            repo, dosya = "/".join(parca[:2]), "/".join(parca[4:])
            d = DEPOLAR.get(repo)
            if not d:
                return self._json(401, {"error": "Repository Not Found"})
            if d["kilitli"] and "authorization" not in {k.lower() for k in self.headers.keys()}:
                return self._json(401, {"error": "gated"})
            if dosya == "config.json":
                return self._json(200, d["cfg"])
            if dosya == "chat_template.jinja" and d["sablon"]:
                g = d["sablon"].encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(g)))
                self.end_headers()
                self.wfile.write(g)
                return
            if dosya == "tokenizer_config.json":
                return self._json(200, {"chat_template": d["sablon"] or ""})
            return self._json(404, {"error": "yok"})
        return self._json(404, {"error": "yok"})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Isleyici).serve_forever()

