"""not_yaz (proje notları) ve sonuc_ekle (sonuç defteri). sonuc_ekle rozetleri kendi başına denetler:
"hesaplandi" için verilen kod kumda yeniden çalışmalı ve ifadedeki sayıyı üretmeli; "ispatlandi" için verilen Lean kodu
hatasız ve sorry'siz derlenmeli. Denetim geçmezse kayıt "dogrulanmadi" rozetiyle girer (nedeni yazılır)."""
from __future__ import annotations

import time

from ..bilim.sayi import anlamli_sayilar, eslesir
from ._ortak import arac, hata, kirp, kum, kum_calistir, kum_kapat
from .temel import AracSonucu, Baglam

NOT_SINIR = 200_000


async def _not_yaz(b: Baglam, girdi: dict) -> AracSonucu:
    metin = str(girdi.get("metin") or "").strip()
    if not metin:
        return hata("Not metni boş.", "Not yok")
    if not b.proje:
        return hata("Bu sohbet bir projede değil; proje notları yalnız projelerde tutulur.", "Proje yok")
    kip = str(girdi.get("kip") or "ekle")
    try:
        if kip == "degistir":
            yeni = metin
        else:
            eski = await b.depo.not_oku(b.kullanici.id, b.proje)
            zaman = time.strftime("%Y-%m-%d %H:%M")
            yeni = (eski.rstrip() + "\n\n" if eski.strip() else "") + f"### {zaman}\n{metin}"
        if len(yeni) > NOT_SINIR:
            yeni = yeni[-NOT_SINIR:]
        await b.depo.not_yaz(b.kullanici.id, b.proje, yeni)
    except Exception as e:
        return hata(f"Not yazılamadı: {type(e).__name__}", "Yazılamadı")
    return AracSonucu(metin="Proje notlarına yazıldı.", ozet="Not eklendi" if kip != "degistir" else "Notlar güncellendi")


async def _sonuc_ekle(b: Baglam, girdi: dict) -> AracSonucu:
    baslik = str(girdi.get("baslik") or "").strip()[:300]
    ifade = str(girdi.get("ifade") or "").strip()[:20000]
    rozet = str(girdi.get("rozet") or "dogrulanmadi")
    kanit = str(girdi.get("kanit") or "").strip()[:20000]
    if not baslik or not ifade:
        return hata("Başlık ve ifade gerekli.", "Eksik")
    if rozet not in ("hesaplandi", "ispatlandi", "dogrulanmadi"):
        rozet = "dogrulanmadi"
    neden = ""
    if rozet == "hesaplandi":
        kod = str(girdi.get("kod") or "").strip()
        if not kod:
            rozet, neden = "dogrulanmadi", "rozet 'hesaplandi' için sonucu üreten Python kodu verilmedi"
        elif kum(b) is None:
            rozet, neden = "dogrulanmadi", "kod çalıştırma ortamı yok"
        else:
            await b.cikti("Sonuç bağımsız bir çekirdekte yeniden hesaplanıyor…\n")
            s = await kum_calistir(b, kod, sonek="sonuc", sure_sn=300, akis=False)
            await kum_kapat(b, "sonuc")
            cikti = (s.get("stdout") or "") + "\n" + str(s.get("sonuc") or "")
            if s.get("durum") != "tamam":
                rozet, neden = "dogrulanmadi", "kod yeniden çalıştırılınca hata verdi: " + kirp(str(s.get("hata")), 300)
            else:
                sayilar = anlamli_sayilar(ifade)
                tutmayan = [v for v, t in sayilar if not eslesir(v, t, cikti)]
                if sayilar and len(tutmayan) == len(sayilar):
                    rozet, neden = "dogrulanmadi", "kodun çıktısı ifadedeki sayıları üretmedi"
                kanit = (kanit + "\n\n" if kanit else "") + f"Kod:\n{kirp(kod, 6000)}\n\nÇıktı:\n{kirp(cikti.strip(), 3000)}"
    elif rozet == "ispatlandi":
        lean_kod = str(girdi.get("lean") or "").strip()
        lean = b.ek.get("lean")
        if not lean_kod:
            rozet, neden = "dogrulanmadi", "rozet 'ispatlandi' için Lean kodu verilmedi"
        elif lean is None:
            rozet, neden = "dogrulanmadi", "Lean çalışmıyor"
        else:
            await b.cikti("İspat Lean'de yeniden denetleniyor…\n")
            s = await lean.kontrol(lean_kod, 300)
            if not s.get("tamam"):
                rozet, neden = "dogrulanmadi", "Lean denetimi geçmedi: " + kirp("; ".join(s.get("hatalar") or
                                                                                    (["sorry var"] if s.get("sorry") else [])), 300)
            kanit = (kanit + "\n\n" if kanit else "") + f"Lean:\n{kirp(lean_kod, 12000)}"
    try:
        kayit = await b.depo.sonuc_ekle(b.kullanici.id, b.proje, b.sohbet, None, baslik, ifade, rozet, kanit)
    except Exception as e:
        return hata(f"Sonuç defterine yazılamadı: {type(e).__name__}", "Yazılamadı")
    metin = f"Sonuç defterine eklendi ({rozet})."
    if neden:
        metin += f" Not: istenen rozet verilmedi, çünkü {neden}."
    return AracSonucu(metin=metin, ozet=f"Sonuç eklendi: {rozet}",
                      rozet=rozet if rozet in ("hesaplandi", "ispatlandi") else None)


ARACLAR = [
    arac(ad="not_yaz", baslik="Proje notu yazılıyor",
         aciklama=("Append (kip='ekle', default) or replace (kip='degistir') the project's notes file. Use for "
                   "intermediate findings, decisions, open questions in long work."),
         sema={"properties": {"metin": {"type": "string"}, "kip": {"type": "string", "enum": ["ekle", "degistir"]}},
               "required": ["metin"]},
         calistir=_not_yaz, canli_sure_sn=30, gece_sure_sn=30),
    arac(ad="sonuc_ekle", baslik="Sonuç defterine yazılıyor",
         aciklama=("Record a result in the project's results notebook with a badge. rozet='hesaplandi' REQUIRES "
                   "'kod': self-contained Python that recomputes the result from scratch (it is re-run in a fresh "
                   "kernel and must print the numbers in 'ifade'). rozet='ispatlandi' REQUIRES 'lean': complete Lean "
                   "code (re-checked). Otherwise use 'dogrulanmadi'. Failed checks are downgraded automatically."),
         sema={"properties": {"baslik": {"type": "string"}, "ifade": {"type": "string", "description": "Result (LaTeX)"},
                              "rozet": {"type": "string", "enum": ["hesaplandi", "ispatlandi", "dogrulanmadi"]},
                              "kanit": {"type": "string", "description": "Short justification / method"},
                              "kod": {"type": "string"}, "lean": {"type": "string"}},
               "required": ["baslik", "ifade", "rozet"]},
         calistir=_sonuc_ekle, canli_sure_sn=420, gece_sure_sn=600),
]
