"""Montaj: parçalar, bağlantılar, kütle özellikleri, çakışma, serbestlik derecesi ve kinematik.

Birimler: uzunluk mm, kütle kg, açı derece, kuvvet N, gerilme MPa (N/mm²).
Konum ve bağlantı eksen/merkezleri montaj (dünya) koordinatlarında, bütün eklemler sıfırdayken verilir.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

import numpy as np

from . import sekil as sk
from .malzeme import malzeme as malzeme_bul

BAGLANTI_TURLERI = ("sabit", "donel", "kayar", "silindirik", "kuresel", "disli")
# Uzaysal (6 - f) ve düzlemsel (3 - f) kısıt sayıları
KISIT_UZAY = {"sabit": 6, "donel": 5, "kayar": 5, "silindirik": 4, "kuresel": 3, "disli": 1}
KISIT_DUZLEM = {"sabit": 3, "donel": 2, "kayar": 2, "disli": 1}
_SON_MONTAJ: list = []


def _kimlik_denetle(k: str) -> str:
    import re
    k = str(k).strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,60}", k):
        raise ValueError(f"Kimlik yalnız harf, rakam, _ ve - içermeli (en çok 60): '{k}'")
    return k


@dataclass
class Parca:
    kimlik: str
    ad: str
    sekil: Any                    # cq.Shape (parçanın kendi koordinatlarında)
    malzeme: dict
    renk: str
    konum: np.ndarray             # 4x4, montajdaki yeri (eklemler sıfırken)
    ust: Optional[str] = None
    _ozellik: Optional[dict] = field(default=None, repr=False)

    def ozellikler(self) -> dict:
        if self._ozellik is None:
            h = sk.hacim_ozellikleri(self.sekil)
            if h["hacim"] <= 1e-9:
                raise ValueError(f"'{self.kimlik}' parçasının hacmi sıfır: kapalı bir katı (solid) değil.")
            rho = float(self.malzeme["yogunluk"]) * 1e-9          # kg/mm³
            a, b = sk.sinir_kutusu(self.sekil)
            self._ozellik = {
                "hacim_mm3": h["hacim"], "kutle_kg": h["hacim"] * rho, "merkez_yerel": h["merkez"],
                "I_yerel_kgmm2": h["I"] * rho, "kutu_min": a, "kutu_max": b,
            }
        return self._ozellik

    def dunya_sekli(self, M: Optional[np.ndarray] = None):
        return sk.donustur(self.sekil, self.konum if M is None else M)


@dataclass
class Baglanti:
    kimlik: str
    tur: str
    a: str
    b: str
    eksen: np.ndarray
    merkez: np.ndarray
    sinir: Optional[tuple] = None
    oran: Optional[float] = None
    bagli: Optional[tuple] = None          # disli: (süren eklem, sürülen eklem)
    sinir_kayar: Optional[tuple] = None    # silindirik: kayma sınırı (mm)

    def json(self) -> dict:
        d = {"kimlik": self.kimlik, "tur": self.tur, "a": self.a, "b": self.b,
             "eksen": [round(float(x), 9) for x in self.eksen], "merkez": [round(float(x), 6) for x in self.merkez],
             "sinir": list(self.sinir) if self.sinir is not None else None,
             "oran": self.oran}
        if self.bagli:
            d["bagli"] = list(self.bagli)
        if self.sinir_kayar is not None:
            d["sinir_kayar"] = list(self.sinir_kayar)
        return d


class Montaj:
    def __init__(self, ad: str = "Montaj", birim: str = "mm"):
        if birim != "mm":
            raise ValueError("Şimdilik yalnız 'mm' birimi destekleniyor (kütle kg, kuvvet N, gerilme MPa).")
        self.ad = str(ad)
        self.birim = birim
        self.parcalar: dict[str, Parca] = {}
        self.baglantilar: dict[str, Baglanti] = {}
        self.analizler: list[dict] = []
        _SON_MONTAJ[:] = [self]

    # ------------------------------------------------------------------ tanım
    def parca(self, kimlik: str, sekil: Any, ad: Optional[str] = None, malzeme: Any = "AL6061",
              renk: Any = None, konum: Any = None, ust: Optional[str] = None) -> Parca:
        kimlik = _kimlik_denetle(kimlik)
        if kimlik in self.parcalar:
            raise ValueError(f"'{kimlik}' adlı parça zaten var.")
        m = malzeme_bul(malzeme)
        p = Parca(kimlik=kimlik, ad=str(ad or kimlik), sekil=sk.sekle_cevir(sekil), malzeme=m,
                  renk=sk.renk_hex(renk if renk is not None else m.get("renk")), konum=sk.matris(konum), ust=ust)
        p.ozellikler()   # katı mı, hemen denetle
        self.parcalar[kimlik] = p
        return p

    def baglanti(self, kimlik: str, tur: str, a: str, b: str, eksen: Sequence[float] = (0, 0, 1),
                 merkez: Sequence[float] = (0, 0, 0), sinir: Optional[Sequence[float]] = None,
                 oran: Optional[float] = None, bagli: Optional[Sequence[str]] = None,
                 sinir_kayar: Optional[Sequence[float]] = None) -> Baglanti:
        kimlik = _kimlik_denetle(kimlik)
        tur = str(tur).lower().replace("ö", "o").replace("ü", "u").replace("ı", "i").replace("ş", "s").replace("ç", "c")
        es = {"donen": "donel", "revolute": "donel", "hinge": "donel", "prismatic": "kayar", "slider": "kayar",
              "fixed": "sabit", "cylindrical": "silindirik", "spherical": "kuresel", "ball": "kuresel", "gear": "disli"}
        tur = es.get(tur, tur)
        if tur not in BAGLANTI_TURLERI:
            raise ValueError(f"Bağlantı türü şunlardan biri olmalı: {', '.join(BAGLANTI_TURLERI)}")
        if kimlik in self.baglantilar:
            raise ValueError(f"'{kimlik}' adlı bağlantı zaten var.")
        for p in (a, b):
            if p not in self.parcalar:
                raise ValueError(f"Bağlantı '{kimlik}': '{p}' adlı parça yok (önce parca() ile tanımla).")
        if a == b:
            raise ValueError("Bir parça kendisine bağlanamaz.")
        e = np.asarray(eksen, dtype=float)
        if np.linalg.norm(e) < 1e-12:
            raise ValueError("Eksen sıfır vektör olamaz.")
        e = e / np.linalg.norm(e)
        if tur == "disli":
            if oran is None or float(oran) == 0:
                raise ValueError("Dişli bağlantısı için sıfırdan farklı 'oran' gerekli (sürülen açı = oran × süren açı).")
            if bagli is None:
                bagli = self._disli_eklemleri(a, b)
            bagli = tuple(bagli)
            if len(bagli) != 2 or any(j not in self.baglantilar for j in bagli):
                raise ValueError("Dişli için 'bagli' iki eklemin kimliği olmalı: (süren eklem, sürülen eklem).")
            for j in bagli:
                if self.baglantilar[j].tur not in ("donel", "kayar", "silindirik"):
                    raise ValueError("Dişli yalnız dönel, kayar ya da silindirik eklemleri bağlar.")
        bg = Baglanti(kimlik=kimlik, tur=tur, a=a, b=b, eksen=e, merkez=np.asarray(merkez, dtype=float),
                      sinir=tuple(float(x) for x in sinir) if sinir is not None else None,
                      oran=float(oran) if oran is not None else None, bagli=bagli,
                      sinir_kayar=tuple(float(x) for x in sinir_kayar) if sinir_kayar is not None else None)
        if bg.sinir is not None and len(bg.sinir) != 2:
            raise ValueError("sinir iki sayı olmalı: (alt, üst).")
        self.baglantilar[kimlik] = bg
        if tur != "disli" and self.parcalar[b].ust is None:
            self.parcalar[b].ust = a
        return bg

    def _disli_eklemleri(self, a: str, b: str) -> tuple:
        ja = [j.kimlik for j in self.baglantilar.values() if j.b == a and j.tur in ("donel", "kayar", "silindirik")]
        jb = [j.kimlik for j in self.baglantilar.values() if j.b == b and j.tur in ("donel", "kayar", "silindirik")]
        if len(ja) != 1 or len(jb) != 1:
            raise ValueError("Dişli eklemleri bulunamadı: 'bagli=(süren_eklem, sürülen_eklem)' ver ya da önce iki dişliyi "
                             "dönel eklemlerle tanımla.")
        return (ja[0], jb[0])

    # ------------------------------------------------------------------ kütle
    def kutle_ozellikleri(self) -> dict:
        toplam = 0.0
        moment = np.zeros(3)
        parcalar = {}
        for p in self.parcalar.values():
            o = p.ozellikler()
            R, t = p.konum[:3, :3], p.konum[:3, 3]
            g = R @ o["merkez_yerel"] + t
            I_d = R @ o["I_yerel_kgmm2"] @ R.T
            parcalar[p.kimlik] = (o["kutle_kg"], g, I_d)
            toplam += o["kutle_kg"]
            moment += o["kutle_kg"] * g
        G = moment / toplam if toplam > 0 else np.zeros(3)
        I = np.zeros((3, 3))
        for m, g, I_d in parcalar.values():
            d = g - G
            I += I_d + m * (np.dot(d, d) * np.eye(3) - np.outer(d, d))       # paralel eksen teoremi
        I_m = I * 1e-6                                                        # kg·mm² → kg·m²
        asal, _ = np.linalg.eigh(I_m)
        return {"kutle_kg": toplam, "agirlik_merkezi_mm": G.tolist(), "eylemsizlik_kgm2": I_m.tolist(),
                "asal_eylemsizlik_kgm2": sorted(float(x) for x in asal),
                "parcalar": {k: {"kutle_kg": v[0], "agirlik_merkezi_mm": v[1].tolist()} for k, v in parcalar.items()}}

    # ------------------------------------------------------------------ çakışma
    def cakisma(self, konumlar: Optional[dict] = None, tolerans_mm3: Optional[float] = None,
                ciftler: Optional[list] = None) -> list[dict]:
        """Parça çiftleri arasındaki girişim (ortak hacim). konumlar verilmezse montaj (sıfır) konumu."""
        dunya = {}
        kutular = {}
        for k, p in self.parcalar.items():
            M = konumlar.get(k, p.konum) if konumlar else p.konum
            s = p.dunya_sekli(np.asarray(M))
            dunya[k] = s
            kutular[k] = sk.sinir_kutusu(s)
        anahtarlar = list(self.parcalar)
        sonuc = []
        for i, ka in enumerate(anahtarlar):
            for kb in anahtarlar[i + 1:]:
                if ciftler is not None and (ka, kb) not in ciftler and (kb, ka) not in ciftler:
                    continue
                (a0, a1), (b0, b1) = kutular[ka], kutular[kb]
                if np.any(a1 < b0 - 1e-6) or np.any(b1 < a0 - 1e-6):
                    continue
                v = sk.kesisim_hacmi(dunya[ka], dunya[kb])
                tol = tolerans_mm3 if tolerans_mm3 is not None else max(1e-3, 1e-6 * min(
                    self.parcalar[ka].ozellikler()["hacim_mm3"], self.parcalar[kb].ozellikler()["hacim_mm3"]))
                if v > tol:
                    sonuc.append({"a": ka, "b": kb, "hacim_mm3": v})
        return sonuc

    # ------------------------------------------------------------------ serbestlik
    def serbestlik(self) -> dict:
        n = len(self.parcalar) + 1                         # + sabit zemin
        kokler = [k for k, p in self.parcalar.items() if not any(j.b == k and j.tur != "disli"
                                                                 for j in self.baglantilar.values())]
        eklemler = list(self.baglantilar.values())
        uzay = 6 * (n - 1) - 6 * len(kokler) - sum(KISIT_UZAY[j.tur] for j in eklemler)
        duzlem = None
        normal = None
        hareketli = [j for j in eklemler if j.tur != "sabit"]
        if hareketli and all(j.tur in KISIT_DUZLEM for j in eklemler):
            donel = [j for j in eklemler if j.tur == "donel"]
            if donel:
                normal = donel[0].eksen
            elif len([j for j in eklemler if j.tur == "kayar"]) >= 2:
                k = [j for j in eklemler if j.tur == "kayar"]
                c = np.cross(k[0].eksen, k[1].eksen)
                normal = c / np.linalg.norm(c) if np.linalg.norm(c) > 1e-9 else None
            uygun = normal is not None
            for j in eklemler:
                if j.tur == "donel" and abs(abs(np.dot(j.eksen, normal)) - 1) > 1e-6:
                    uygun = False
                if j.tur == "kayar" and normal is not None and abs(np.dot(j.eksen, normal)) > 1e-6:
                    uygun = False
            if uygun:
                duzlem = 3 * (n - 1) - 3 * len(kokler) - sum(KISIT_DUZLEM[j.tur] for j in eklemler)
        bagimsiz = self._bagimsiz_eklemler()
        dongu = self._donguler()
        if duzlem is not None:
            m, yontem = duzlem, "düzlemsel Grübler (Kutzbach) formülü: M = 3(n-1) - Σ(3 - f)"
        else:
            m, yontem = uzay, "uzaysal Grübler (Kutzbach) formülü: M = 6(n-1) - Σ(6 - f)"
        notlar = []
        if dongu:
            notlar.append("Kapalı kinematik zincir var; Grübler formülü özel geometrilerde (paralel eksenler, artık kısıtlar) "
                          "yanılabilir, sonucu mekanizmanın gerçek hareketiyle karşılaştır.")
        if m < 0:
            notlar.append("Serbestlik derecesi negatif: aşırı kısıtlı (statik belirsiz) yapı.")
        return {"serbestlik": int(m), "yontem": yontem, "uzaysal": int(uzay),
                "duzlemsel": int(duzlem) if duzlem is not None else None,
                "cisim_sayisi": n, "kok_parcalar": kokler, "bagimsiz_eklemler": bagimsiz,
                "kapali_zincir": bool(dongu), "notlar": notlar}

    def _donguler(self) -> bool:
        ebeveyn: dict[str, list] = {}
        for j in self.baglantilar.values():
            if j.tur != "disli":
                ebeveyn.setdefault(j.b, []).append(j.a)
        return any(len(v) > 1 for v in ebeveyn.values()) or self._dongu_var(ebeveyn)

    @staticmethod
    def _dongu_var(ebeveyn: dict) -> bool:
        for bas in ebeveyn:
            gorulen = set()
            k = bas
            while k in ebeveyn:
                if k in gorulen:
                    return True
                gorulen.add(k)
                k = ebeveyn[k][0]
        return False

    def _bagimsiz_eklemler(self) -> list[str]:
        surulen = {j.bagli[1] for j in self.baglantilar.values() if j.tur == "disli" and j.bagli}
        return [j.kimlik for j in self.baglantilar.values() if j.tur not in ("sabit", "disli") and j.kimlik not in surulen]

    # ------------------------------------------------------------------ kinematik
    @staticmethod
    def _eklem_hareketi(j: Baglanti, q: Any) -> np.ndarray:
        c = j.merkez
        if j.tur == "sabit" or q is None:
            return np.eye(4)
        if j.tur == "donel":
            return sk.konum(eksen=j.eksen, aci=float(q), merkez=c)
        if j.tur == "kayar":
            return sk.konum(oteleme=j.eksen * float(q))
        if j.tur == "silindirik":
            if isinstance(q, dict):
                aci, kay = float(q.get("aci", 0)), float(q.get("kayma", 0))
            elif isinstance(q, (list, tuple)):
                aci, kay = float(q[0]), float(q[1] if len(q) > 1 else 0)
            else:
                aci, kay = float(q), 0.0
            return sk.konum(oteleme=j.eksen * kay) @ sk.konum(eksen=j.eksen, aci=aci, merkez=c)
        if j.tur == "kuresel":
            v = np.asarray(q, dtype=float).reshape(-1)
            if v.size == 1:
                v = j.eksen * v[0]
            aci = float(np.linalg.norm(v))
            if aci < 1e-12:
                return np.eye(4)
            return sk.konum(eksen=v / aci, aci=aci, merkez=c)
        return np.eye(4)

    def eklem_degerleri(self, verilen: Optional[dict] = None) -> dict:
        """Bağımsız eklem değerlerinden dişliyle sürülenleri de içeren tam eklem sözlüğü."""
        q = {k: v for k, v in (verilen or {}).items() if k in self.baglantilar}
        for _ in range(len(self.baglantilar) + 1):
            for j in self.baglantilar.values():
                if j.tur == "disli" and j.bagli:
                    suren, surulen = j.bagli
                    if suren in q:
                        v = q[suren]
                        if isinstance(v, (list, tuple)):
                            v = v[0]
                        q[surulen] = float(j.oran) * float(v)
        return q

    def konumlar(self, eklemler: Optional[dict] = None) -> dict[str, np.ndarray]:
        q = self.eklem_degerleri(eklemler)
        hareket: dict[str, np.ndarray] = {}
        cocuk_eklem = {}
        for j in self.baglantilar.values():
            if j.tur != "disli" and j.b not in cocuk_eklem:
                cocuk_eklem[j.b] = j

        def D(k: str, yol: tuple = ()) -> np.ndarray:
            if k in hareket:
                return hareket[k]
            j = cocuk_eklem.get(k)
            if j is None or k in yol:
                hareket[k] = np.eye(4)
            else:
                hareket[k] = D(j.a, yol + (k,)) @ self._eklem_hareketi(j, q.get(j.kimlik))
            return hareket[k]

        return {k: D(k) @ p.konum for k, p in self.parcalar.items()}

    def kareler(self, n: int = 24, eklemler: Optional[list] = None) -> list[dict]:
        """Kinematik kareler. eklemler verilirse [{"t":..., "eklemler": {...}}] listesi kullanılır; yoksa her bağımsız
        eklem sınırı boyunca birlikte süpürülür."""
        if eklemler:
            girdi = [(float(k.get("t", i)), dict(k.get("eklemler") or {})) for i, k in enumerate(eklemler)]
        else:
            n = max(2, int(n))
            girdi = []
            for i in range(n):
                t = i / (n - 1)
                d = {}
                for jk in self._bagimsiz_eklemler():
                    j = self.baglantilar[jk]
                    if j.tur in ("donel", "silindirik"):
                        lo, hi = j.sinir if j.sinir else (0.0, 360.0)
                        aci = lo + (hi - lo) * t
                        if j.tur == "silindirik" and j.sinir_kayar:
                            d[jk] = [aci, j.sinir_kayar[0] + (j.sinir_kayar[1] - j.sinir_kayar[0]) * t]
                        else:
                            d[jk] = aci
                    elif j.tur == "kayar":
                        lo, hi = j.sinir if j.sinir else (0.0, 0.0)
                        d[jk] = lo + (hi - lo) * t
                    elif j.tur == "kuresel":
                        mx = (j.sinir[1] if j.sinir else 30.0)
                        d[jk] = (j.eksen * mx * math.sin(2 * math.pi * t)).tolist()
                girdi.append((round(t, 6), d))
        kareler = []
        for t, d in girdi:
            tam = self.eklem_degerleri(d)
            K = self.konumlar(tam)
            kareler.append({"t": t, "eklemler": {k: (v if isinstance(v, (int, float)) else list(v)) for k, v in tam.items()},
                            "konumlar": {k: np.round(M, 9).tolist() for k, M in K.items()}})
        return kareler

    def hareket_cakismasi(self, kareler: list[dict], en_cok: int = 8) -> list[dict]:
        """Hareket boyunca girişim: karelerden en çok `en_cok` tanesinde çakışma ara."""
        if not kareler:
            return []
        adim = max(1, math.ceil(len(kareler) / en_cok))
        sonuc = []
        for k in kareler[::adim]:
            K = {p: np.asarray(M) for p, M in k["konumlar"].items()}
            for c in self.cakisma(K):
                c = dict(c, t=k["t"], eklemler=k["eklemler"])
                sonuc.append(c)
        return sonuc

    # ------------------------------------------------------------------ analizler (dayanim.py, dinamik.py)
    def dayanim(self, parca: str, yontem: str = "kiris", **kw) -> dict:
        from . import dayanim
        if parca not in self.parcalar:
            raise ValueError(f"'{parca}' adlı parça yok.")
        if yontem in ("kiris", "kiriş", "mil", "formul"):
            s = dayanim.kiris(self.parcalar[parca], **kw)
        elif yontem in ("fem", "sonlu_eleman", "skfem"):
            s = dayanim.fem(self.parcalar[parca], **kw)
        else:
            raise ValueError("yontem 'kiris' ya da 'fem' olmalı.")
        self.analizler.append(s)
        print(s["ozet"])
        return s

    def dinamik(self, **kw) -> dict:
        from . import dinamik
        s = dinamik.benzet(self, **kw)
        self.analizler.append(s)
        print(s["ozet"])
        return s

    def disari_aktar(self, dizin: str, **kw) -> dict:
        from .disari import disari_aktar
        return disari_aktar(self, dizin, **kw)


def son_montaj() -> Optional[Montaj]:
    return _SON_MONTAJ[0] if _SON_MONTAJ else None
