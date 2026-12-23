"""Ayar okuma: /opt/bengi-lab/ayar.json (ya da LAB_AYAR ortam değişkeni).

Eksik anahtarlara sözleşmedeki (docs/LABORATUVAR.md > Ayar) varsayılanlar konur.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from . import gunluk

VARSAYILAN_YOL = "/opt/bengi-lab/ayar.json"
_AJAN_DIZINI = Path(__file__).resolve().parent.parent          # laboratuvar/sunucu/ajan
_SUNUCU_DIZINI = _AJAN_DIZINI.parent                            # laboratuvar/sunucu

VARSAYILAN: dict[str, Any] = {
    "bengi": {"kok": "https://uye.bengi.org.tr", "sir": ""},
    "adres": "",
    "modeller": {
        "ana": {"url": "http://127.0.0.1:8000/v1", "ad": "lab-ana", "hf": "", "baglam": 131072,
                "baglam_oncelikli": 262144, "gorsel": False, "anahtar": ""},
        "ispat": {"url": "http://127.0.0.1:8001/v1", "ad": "lab-ispat", "hf": ""},
        "ocr": {"url": "http://127.0.0.1:8002/v1", "ad": "lab-ocr", "hf": "", "acik": True},
        "koruma": {"url": "http://127.0.0.1:8003/v1", "ad": "lab-koruma", "hf": ""},
        "gomme": {"url": "http://127.0.0.1:8004/v1", "ad": "lab-gomme", "hf": ""},
    },
    "yedek_model": {"url": "", "anahtar": "", "ad": ""},
    "veri": "/opt/bengi-lab/veri",
    "kum": {"arka": "docker", "imaj": "bengi-lab-kum", "es_zamanli": 2, "cpu": 3, "ram_gb": 3,
            "sure_sn": 600, "gece_sure_sn": 3600},
    "lean": {"arka": "docker", "imaj": "bengi-lab-lean", "bos_kapat_sn": 600},
    "searxng": "http://127.0.0.1:8080",
    "sinirlar": {"gunluk": 50, "es_zamanli": 2, "canli_arac_adimi": 25, "dosya_mb": 200, "proje_gb": 5},
    "effort": {
        "hizli": {"dusunme": False, "reasoning_effort": None, "max_dusunce": 0, "adim": 5},
        "normal": {"dusunme": True, "reasoning_effort": "low", "max_dusunce": 4000, "adim": 15},
        "derin": {"dusunme": True, "reasoning_effort": "high", "max_dusunce": 16000, "adim": 25, "hakem_uyari": True},
        "maksimum": {"dusunme": True, "reasoning_effort": "high", "max_dusunce": 32000, "adim": 60, "cozum_sayisi": 3},
    },
    "pencere": {"bitis": None},
    # Çekirdeğin kendi ayarları (sözleşmede yok, hepsinin varsayılanı var)
    "arac_cikti_karakter": 12000,
    "paralel_arac": 4,
    "dogrulama": {"acik": True, "sure_sn": 150, "en_cok_iddia": 12},
    "cevap_max_token": 8192,
    "vendor_dizini": "/opt/bengi-lab/vendor",
    "beceri_dizini": str(_SUNUCU_DIZINI / "beceriler"),
    "model_zaman_asimi_sn": 600,
    "model_baglanti_sn": 10,
    "model_yeniden_bekleme": [1.0, 2.0, 4.0],
    "sira_bekleme_sn": 900,
    "cevrimici_sn": 180,
    "esitleme": {"aralik_sn": 900, "nabiz_sn": 60, "cek_sn": 120, "dosya_sn": 60, "parca_bayt": 3_800_000,
                 "zaman_asimi_sn": 60, "acik": True},
    "gece": {"paralel": 4, "ayni_hata": 3, "sonucsuz_dk": 45, "ara_kayit_adim": 10, "ara_kayit_dk": 15,
             "alt_gorev_adim": 40, "canli_bekle_sn": 120, "en_cok_alt_gorev": 12},
    "oncelik": {"oncelikli": 0, "yonetici": 5, "sinirsiz": 10, "uye": 20, "gece_ek": 50},
}


def _birlestir(taban: dict, ust: dict) -> dict:
    sonuc = copy.deepcopy(taban)
    for k, v in (ust or {}).items():
        if isinstance(v, dict) and isinstance(sonuc.get(k), dict):
            sonuc[k] = _birlestir(sonuc[k], v)
        else:
            sonuc[k] = copy.deepcopy(v)
    return sonuc


def yukle(yol: str | os.PathLike | None = None, ek: dict | None = None) -> dict:
    """Ayarı oku, varsayılanlarla birleştir. Dosya yoksa ya da bozuksa varsayılanlarla açılır."""
    yol = yol or os.environ.get("LAB_AYAR") or VARSAYILAN_YOL
    okunan: dict = {}
    p = Path(yol)
    if p.exists():
        try:
            okunan = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(okunan, dict):
                raise ValueError("ayar bir nesne değil")
        except Exception as e:  # bozuk ayar servisi düşürmesin
            gunluk.hata("ayar_okunamadi", hata=gunluk.hata_turu(e))
            okunan = {}
    else:
        gunluk.uyari("ayar_yok")
    ayar = _birlestir(VARSAYILAN, okunan)
    if ek:
        ayar = _birlestir(ayar, ek)
    return ayar


def birlestir(taban: dict, ust: dict) -> dict:
    return _birlestir(taban, ust)


def effort_ayari(ayar: dict, kademe: str | None) -> tuple[str, dict]:
    tablo = ayar.get("effort") or VARSAYILAN["effort"]
    if kademe not in tablo:
        kademe = "normal"
    return kademe, dict(tablo[kademe])
