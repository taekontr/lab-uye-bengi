"""Malzeme tablosu: yoğunluk (kg/m³), elastisite modülü E (MPa), Poisson oranı, akma dayanımı (MPa).

Değerler tipik oda sıcaklığı değerleridir (oda sıcaklığında, tavlanmamış/T6 gibi yaygın durumlar). Gerçek bir tasarımda
üreticinin malzeme sertifikası esas alınmalı; bu tablo ön boyutlandırma içindir.
"""
from __future__ import annotations

MALZEMELER: dict[str, dict] = {
    "AL6061":     {"ad": "Alüminyum 6061-T6", "yogunluk": 2700, "E": 68900, "nu": 0.33, "akma": 276, "renk": "#9aa3ad"},
    "AL7075":     {"ad": "Alüminyum 7075-T6", "yogunluk": 2810, "E": 71700, "nu": 0.33, "akma": 503, "renk": "#a7afb8"},
    "AL5083":     {"ad": "Alüminyum 5083-H111", "yogunluk": 2660, "E": 70300, "nu": 0.33, "akma": 145, "renk": "#a0a8b0"},
    "S235":       {"ad": "Yapı çeliği S235", "yogunluk": 7850, "E": 210000, "nu": 0.30, "akma": 235, "renk": "#6b7178"},
    "S355":       {"ad": "Yapı çeliği S355", "yogunluk": 7850, "E": 210000, "nu": 0.30, "akma": 355, "renk": "#666c73"},
    "C45":        {"ad": "Islah çeliği C45 (1045)", "yogunluk": 7850, "E": 205000, "nu": 0.29, "akma": 370, "renk": "#5f656c"},
    "42CRMO4":    {"ad": "42CrMo4 (4140) ıslah", "yogunluk": 7850, "E": 205000, "nu": 0.29, "akma": 650, "renk": "#5a6067"},
    "PASLANMAZ304": {"ad": "Paslanmaz çelik 304", "yogunluk": 8000, "E": 193000, "nu": 0.29, "akma": 215, "renk": "#c0c6cc"},
    "PASLANMAZ316": {"ad": "Paslanmaz çelik 316", "yogunluk": 8000, "E": 193000, "nu": 0.30, "akma": 205, "renk": "#bcc2c8"},
    "DOKME_DEMIR": {"ad": "Gri dökme demir GG25", "yogunluk": 7200, "E": 110000, "nu": 0.26, "akma": 165, "renk": "#4b4f54"},
    "TI6AL4V":    {"ad": "Titanyum Ti-6Al-4V", "yogunluk": 4430, "E": 113800, "nu": 0.34, "akma": 880, "renk": "#8c8f94"},
    "PIRINC":     {"ad": "Pirinç CuZn37", "yogunluk": 8440, "E": 110000, "nu": 0.34, "akma": 200, "renk": "#c9a84c"},
    "BRONZ":      {"ad": "Kalay bronzu CuSn8", "yogunluk": 8800, "E": 115000, "nu": 0.34, "akma": 250, "renk": "#b08d57"},
    "BAKIR":      {"ad": "Bakır Cu-ETP", "yogunluk": 8960, "E": 117000, "nu": 0.34, "akma": 70, "renk": "#b87333"},
    "PLA":        {"ad": "PLA (3B baskı)", "yogunluk": 1240, "E": 3500, "nu": 0.36, "akma": 50, "renk": "#e8e1d0"},
    "ABS":        {"ad": "ABS", "yogunluk": 1040, "E": 2100, "nu": 0.35, "akma": 40, "renk": "#efefef"},
    "PETG":       {"ad": "PETG", "yogunluk": 1270, "E": 2100, "nu": 0.38, "akma": 50, "renk": "#d6e6ef"},
    "PA6":        {"ad": "Naylon PA6", "yogunluk": 1140, "E": 2800, "nu": 0.39, "akma": 70, "renk": "#f2efe6"},
    "POM":        {"ad": "POM (asetal)", "yogunluk": 1410, "E": 2900, "nu": 0.35, "akma": 65, "renk": "#f7f7f2"},
    "PTFE":       {"ad": "PTFE (teflon)", "yogunluk": 2200, "E": 500, "nu": 0.46, "akma": 10, "renk": "#fafafa"},
    "KARBON_EPOKSI": {"ad": "Karbon fiber/epoksi (yarı izotrop)", "yogunluk": 1600, "E": 50000, "nu": 0.30,
                      "akma": 500, "renk": "#2b2b2b"},
    "MESE":       {"ad": "Meşe (lif yönünde)", "yogunluk": 700, "E": 11000, "nu": 0.35, "akma": 50, "renk": "#a0784a"},
    "BETON":      {"ad": "Beton C30 (basınç)", "yogunluk": 2400, "E": 33000, "nu": 0.20, "akma": 30, "renk": "#a9a9a9"},
    "CAM":        {"ad": "Soda kireç camı", "yogunluk": 2500, "E": 70000, "nu": 0.22, "akma": 40, "renk": "#cfe8ef"},
    "KAUCUK":     {"ad": "Kauçuk (NBR, yaklaşık)", "yogunluk": 1200, "E": 5, "nu": 0.49, "akma": 10, "renk": "#222222"},
}

TAKMA_ADLAR = {
    "ALUMINYUM": "AL6061", "AL": "AL6061", "6061": "AL6061", "7075": "AL7075",
    "CELIK": "S235", "ÇELIK": "S235", "ÇELİK": "S235", "STEEL": "S235", "1045": "C45", "4140": "42CRMO4",
    "PASLANMAZ": "PASLANMAZ304", "304": "PASLANMAZ304", "316": "PASLANMAZ316", "INOX": "PASLANMAZ304",
    "TITANYUM": "TI6AL4V", "TITANIUM": "TI6AL4V", "BRASS": "PIRINC", "PİRİNÇ": "PIRINC", "COPPER": "BAKIR",
    "NAYLON": "PA6", "NYLON": "PA6", "DELRIN": "POM", "ASETAL": "POM", "TEFLON": "PTFE", "KARBON": "KARBON_EPOKSI",
    "AHSAP": "MESE", "AHŞAP": "MESE", "WOOD": "MESE", "DOKME": "DOKME_DEMIR", "GG25": "DOKME_DEMIR",
}


def malzeme(kod: str | dict | None) -> dict:
    """Malzeme kodu (ör. "AL6061") ya da özel sözlük ({"ad", "yogunluk", "E", "nu", "akma"}) → özellik sözlüğü."""
    if kod is None:
        kod = "AL6061"
    if isinstance(kod, dict):
        gerekli = {"yogunluk"}
        if not gerekli <= set(kod):
            raise ValueError("Özel malzeme en az 'yogunluk' (kg/m³) içermeli.")
        m = {"ad": "Özel malzeme", "E": None, "nu": 0.3, "akma": None, "renk": "#999999"}
        m.update(kod)
        m.setdefault("kod", m.get("ad", "OZEL"))
        return m
    k = str(kod).strip().upper().replace("-", "").replace(" ", "_")
    k = TAKMA_ADLAR.get(k, k)
    if k not in MALZEMELER:
        raise ValueError(f"Bilinmeyen malzeme '{kod}'. Bilinenler: {', '.join(sorted(MALZEMELER))} "
                         "(ya da sözlük ver: {'ad':..., 'yogunluk': kg/m3, 'E': MPa, 'nu':..., 'akma': MPa}).")
    m = dict(MALZEMELER[k])
    m["kod"] = k
    return m
