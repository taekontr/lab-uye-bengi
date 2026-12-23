"""CAD servis tarafı: lab_cad kütüphanesinin yeri, kumda çalışacak sarmalayıcı kod ve Tuval `cad` JSON denetimi.

lab_cad kütüphanesinin kendisi kumda çalışır ve kum imajının derleme bağlamında durur:
laboratuvar/sunucu/imajlar/kum/lab_cad (Dockerfile onu /opt/kum/lab_cad olarak kopyalar; yerel kum arka ucu
PYTHONPATH'e ekler). Servis süreci CAD kütüphanelerini (OCP) yüklemez.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LAB_CAD_DIZINI = Path(__file__).resolve().parents[3] / "imajlar" / "kum"
GEREKLI_ANAHTARLAR = ("birim", "parcalar", "baglantilar", "montaj", "kinematik", "analiz", "parametreler")


def kernel_kodu(kod: str, dizin: str, parametreler: dict, kareler: Any, hareket_cakisma: bool, isaret: str) -> str:
    """Modelin CAD kodunu sohbetin çekirdeğinde çalıştırıp lab_cad ile dışa aktaran sarmalayıcı."""
    if not isinstance(kareler, (int, list)):
        kareler = 24
    if isinstance(kareler, int):
        kareler = max(2, min(240, kareler))
    return (
        "import json as __bj\n"
        "import lab_cad as __blc\n"
        "from lab_cad import Montaj, konum\n"
        f"parametreler = P = __bj.loads({json.dumps(json.dumps(parametreler, ensure_ascii=False))})\n"
        "__blc.montaj._SON_MONTAJ.clear()\n"
        "montaj = None\n"
        f"exec(compile({kod!r}, '<cad>', 'exec'), globals())\n"
        "__bm = montaj if isinstance(montaj, __blc.Montaj) else __blc.son_montaj()\n"
        "if __bm is None:\n"
        "    raise RuntimeError('Kod bir lab_cad.Montaj oluşturmadı: montaj = Montaj(\"ad\") yaz ve parçaları ekle.')\n"
        f"__bs = __bm.disari_aktar({dizin!r}, parametreler=P, kareler={kareler!r}, hareket_cakisma={bool(hareket_cakisma)!r})\n"
        f"print({isaret!r} + __bs['_json_yolu'])\n"
        "del __bs, __bm\n"
    )


def cad_json_dogrula(j: dict, proje_dizini: Path) -> list[str]:
    """Sözleşmedeki alanlar var mı, dosyalar gerçekten oluşmuş mu, GLB başlığı doğru mu?"""
    sorunlar = []
    if not isinstance(j, dict):
        return ["JSON nesne değil"]
    for a in GEREKLI_ANAHTARLAR:
        if a not in j:
            sorunlar.append(f"'{a}' alanı yok")
    kok = proje_dizini.resolve()

    def dosya_var(rel: str, glb: bool = False) -> bool:
        try:
            p = (kok / rel).resolve()
            if kok not in p.parents or not p.is_file() or p.stat().st_size == 0:
                return False
            if glb:
                with open(p, "rb") as f:
                    return f.read(4) == b"glTF"
            return True
        except Exception:
            return False

    for p in j.get("parcalar") or []:
        for tur, rel in (p.get("dosyalar") or {}).items():
            if not dosya_var(rel, glb=(tur == "glb")):
                sorunlar.append(f"{p.get('kimlik')}: {tur} dosyası yok ya da bozuk")
        M = p.get("konum")
        if not (isinstance(M, list) and len(M) == 4 and all(isinstance(r, list) and len(r) == 4 for r in M)):
            sorunlar.append(f"{p.get('kimlik')}: konum 4x4 değil")
    m = j.get("montaj") or {}
    if not dosya_var(str(m.get("glb") or ""), glb=True):
        sorunlar.append("montaj GLB dosyası yok ya da bozuk")
    if not dosya_var(str(m.get("step") or "")):
        sorunlar.append("montaj STEP dosyası yok")
    if not j.get("parcalar"):
        sorunlar.append("hiç parça yok")
    return sorunlar
