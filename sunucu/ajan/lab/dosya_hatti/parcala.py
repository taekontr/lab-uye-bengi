"""Bölümleme, parçalama (800 ile 1500 token, bölüm sınırına saygılı, denklem/ispat ortadan bölünmez, üst üste binen)
ve LaTeX denklem çıkarma/normalleştirme."""
from __future__ import annotations

import bisect
import re
from typing import Optional

TOKEN_KARAKTER = 3.5
EN_AZ = 800
EN_COK = 1500
BINDIRME = 120          # token

_ORTAM = re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|flalign|split|proof|theorem|lemma|"
                    r"proposition|corollary|definition|displaymath|math)\*?\}.*?\\end\{\1\*?\}", re.S)
_BLOK_MAT = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]", re.S)


def token(s: str) -> int:
    return int(len(s) / TOKEN_KARAKTER) + 1


def bolumler(metin: str) -> list[dict]:
    """Markdown başlıklarına (#, ##, ###) göre bölümler: [{no, baslik, seviye, bas, son}]."""
    satirlar = list(re.finditer(r"^(#{1,4})\s+(.+)$", metin, re.M))
    sonuc = []
    if not satirlar or satirlar[0].start() > 200:
        sonuc.append({"no": 0, "baslik": "Giriş", "seviye": 2, "bas": 0,
                      "son": satirlar[0].start() if satirlar else len(metin)})
    for i, m in enumerate(satirlar):
        son = satirlar[i + 1].start() if i + 1 < len(satirlar) else len(metin)
        sonuc.append({"no": len(sonuc), "baslik": m.group(2).strip()[:200], "seviye": len(m.group(1)),
                      "bas": m.start(), "son": son})
    # boş/çok kısa bölümleri (yalnız başlık, başlık sayfası) bir sonrakine kat
    temiz: list[dict] = []
    bekleyen_bas = None
    for i, b in enumerate(sonuc):
        if (b["son"] - b["bas"]) < 60 and i + 1 < len(sonuc):
            if bekleyen_bas is None:
                bekleyen_bas = b["bas"]
            continue
        if bekleyen_bas is not None:
            b = dict(b, bas=bekleyen_bas)
            bekleyen_bas = None
        temiz.append(b)
    for i, b in enumerate(temiz):
        b["no"] = i
        if i + 1 < len(temiz):
            b["son"] = temiz[i + 1]["bas"]
    return temiz


def _bolunmez_araliklar(metin: str) -> list[tuple[int, int]]:
    aralik = [(m.start(), m.end()) for m in _ORTAM.finditer(metin)] + \
             [(m.start(), m.end()) for m in _BLOK_MAT.finditer(metin)]
    aralik.sort()
    birlesik: list[list[int]] = []
    for a, b in aralik:
        if birlesik and a <= birlesik[-1][1]:
            birlesik[-1][1] = max(birlesik[-1][1], b)
        else:
            birlesik.append([a, b])
    return [(a, b) for a, b in birlesik]


def _kesme_noktasi(metin: str, bas: int, hedef: int, en_son: int, korunan: list[tuple[int, int]]) -> int:
    """bas..en_son arasında hedefe yakın, paragraf/cümle sonunda ve korunan aralık dışında kesme noktası."""
    def korunuyor(i: int) -> Optional[tuple[int, int]]:
        j = bisect.bisect_right(korunan, (i, 10 ** 12)) - 1
        if j >= 0 and korunan[j][0] < i < korunan[j][1]:
            return korunan[j]
        return None
    en_iyi = None
    for desen in ("\n\n", "\n", ". ", " "):
        i = metin.rfind(desen, bas + 1, min(hedef + 400, en_son))
        while i > bas:
            k = i + len(desen)
            if not korunuyor(k) and k - bas >= EN_AZ * TOKEN_KARAKTER * 0.6:
                en_iyi = k
                break
            i = metin.rfind(desen, bas + 1, i)
        if en_iyi:
            break
    if en_iyi is None:
        en_iyi = min(hedef, en_son)
        k = korunuyor(en_iyi)
        if k:
            # ortamın tamamını al (çok büyükse yine de böl)
            en_iyi = k[1] if k[1] - bas <= EN_COK * TOKEN_KARAKTER * 2 else en_iyi
    return en_iyi


def parcala(metin: str, bolum_listesi: list[dict], sayfa_baslari: list[tuple[int, int]]) -> list[dict]:
    korunan = _bolunmez_araliklar(metin)
    sayfa_konum = [b for _, b in sayfa_baslari]
    parcalar = []
    for bl in bolum_listesi:
        bas, son = bl["bas"], bl["son"]
        if son - bas <= 0:
            continue
        i = bas
        while i < son:
            kalan = son - i
            if kalan <= EN_COK * TOKEN_KARAKTER:
                kes = son
            else:
                hedef = i + int((EN_AZ + EN_COK) / 2 * TOKEN_KARAKTER)
                kes = _kesme_noktasi(metin, i, hedef, min(son, i + int(EN_COK * TOKEN_KARAKTER * 1.3)), korunan)
                # kalan çok kısaysa son parçaya kat
                if son - kes < EN_AZ * TOKEN_KARAKTER * 0.5:
                    kes = son
            metin_parca = metin[i:kes].strip()
            if metin_parca:
                sayfa = None
                if sayfa_baslari:
                    j = bisect.bisect_right(sayfa_konum, i) - 1
                    sayfa = sayfa_baslari[max(0, j)][0]
                parcalar.append({"sira": len(parcalar), "bolum": bl["baslik"], "bolum_no": bl["no"], "sayfa": sayfa,
                                 "bas": i, "son": kes, "metin": metin_parca})
            if kes >= son:
                break
            # üst üste binme: bir önceki parçanın sonundan BINDIRME token geri (paragraf başına hizalı)
            geri = max(i + 1, kes - int(BINDIRME * TOKEN_KARAKTER))
            p = metin.find("\n", geri, kes)
            yeni = p + 1 if p != -1 else geri
            j = bisect.bisect_right(korunan, (yeni, 10 ** 12)) - 1
            if j >= 0 and korunan[j][0] < yeni < korunan[j][1]:
                yeni = korunan[j][1] if korunan[j][1] < kes else kes
            i = yeni if yeni > i else kes
    return parcalar


# ---------------------------------------------------------------------- denklemler
_DENKLEM = re.compile(
    r"\\begin\{(equation|align|gather|multline|eqnarray|displaymath|flalign)\*?\}(?P<a>.*?)\\end\{\1\*?\}"
    r"|\$\$(?P<b>.*?)\$\$|\\\[(?P<c>.*?)\\\]|(?<![\\$])\$(?P<d>[^$\n]{6,400}?)\$(?!\$)", re.S)


def denklemler(metin: str) -> list[dict]:
    sonuc = []
    for m in _DENKLEM.finditer(metin):
        ham = (m.group("a") or m.group("b") or m.group("c") or m.group("d") or "").strip()
        if not ham:
            continue
        satir_ici = m.group("d") is not None
        if satir_ici and not re.search(r"[=<>\\^_]", ham):
            continue
        etiket = None
        lm = re.search(r"\\label\{([^}]+)\}", ham)
        if lm:
            etiket = lm.group(1)
        else:
            sonrasi = metin[m.end():m.end() + 30]
            nm = re.match(r"\s*\((\d+(?:\.\d+)*[a-z]?)\)", sonrasi)
            if nm:
                etiket = nm.group(1)
            tm = re.search(r"\\tag\{([^}]+)\}", ham)
            if tm:
                etiket = tm.group(1)
        sonuc.append({"ham": ham[:4000], "normal": normallestir(ham), "etiket": etiket, "konum": m.start(),
                      "satir_ici": satir_ici})
    return sonuc


_SIL = re.compile(r"\\(left|right|big|Big|bigg|Bigg|bigl|bigr|Bigl|Bigr|biggl|biggr|displaystyle|textstyle|"
                  r"scriptstyle|nonumber|notag|quad|qquad|,|;|!|:)(?![a-zA-Z])|\\label\{[^}]*\}|\\tag\{[^}]*\}|&|\\\\")


def normallestir(tex: str) -> str:
    t = _SIL.sub("", tex)
    t = re.sub(r"\\[dt]frac", r"\\frac", t)
    t = re.sub(r"\\mathrm\{d\}", "d", t)
    t = re.sub(r"\\(mathrm|mathbf|mathit|boldsymbol|bm|vec|mathsf|text|operatorname)\{([^{}]*)\}", r"\2", t)
    t = t.replace("\\cdot", "*").replace("\\times", "*").replace("\\le", "<=").replace("\\ge", ">=")
    t = re.sub(r"\s+", "", t)
    t = re.sub(r"\{\}", "", t)
    t = re.sub(r"[.,;]+$", "", t)
    return t


def jetonlar(normal: str) -> list[str]:
    return re.findall(r"\\[A-Za-z]+|[A-Za-z]|\d+|\S", normal)


def benzerlik(a: str, b: str) -> float:
    ja, jb = jetonlar(a), jetonlar(b)
    if not ja or not jb:
        return 0.0

    def ngram(j, n):
        return {tuple(j[i:i + n]) for i in range(max(1, len(j) - n + 1))}

    def jacc(x, y):
        return len(x & y) / max(1, len(x | y))
    s1 = 0.5 * jacc(ngram(ja, 2), ngram(jb, 2)) + 0.5 * jacc(ngram(ja, 3), ngram(jb, 3))
    # değişken adlarından bağımsız yapı benzerliği
    va = ["v" if (len(x) == 1 and x.isalpha()) else x for x in ja]
    vb = ["v" if (len(x) == 1 and x.isalpha()) else x for x in jb]
    s2 = jacc(ngram(va, 3), ngram(vb, 3))
    return round(0.75 * s1 + 0.25 * s2, 4)
