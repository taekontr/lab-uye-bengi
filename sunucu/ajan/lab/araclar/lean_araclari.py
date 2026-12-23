"""lean (Lean 4 + Mathlib denetimi) ve ispat (plan → Lean kodu → derle → hatayla düzelt) araçları."""
from __future__ import annotations

import re
from typing import Optional

from ._ortak import arac, hata, kirp, model_var, oncelik
from .temel import AracSonucu, Baglam

EN_COK_DUZELTME = 8

LEAN_SISTEM = """You are an expert in Lean 4 and Mathlib. Write complete, compilable Lean 4 code that uses Mathlib.
Rules:
- Start with `import Mathlib` (other imports are ignored) and use `open` lines as needed.
- State exactly ONE main `theorem` (other helper lemmas allowed before it). Never use `sorry`, `admit`, `axiom`,
  `native_decide`, `set_option maxHeartbeats 0` or `@[implemented_by]`.
- Do NOT weaken, change or add hypotheses to the given statement.
- Reply with a single ```lean code block and nothing else."""


def _lean_blogu(metin: str) -> str:
    bloklar = re.findall(r"```(?:lean4?|Lean4?)?\s*\n(.*?)```", metin or "", re.S)
    if bloklar:
        return max(bloklar, key=len).strip()
    return (metin or "").strip()


def _sonuc_metni(s: dict) -> str:
    satir = []
    if s.get("tamam"):
        satir.append("Durum: TAMAM (hatasız derlendi, sorry yok, yalnız standart aksiyomlar).")
    elif s.get("sorry") and not s.get("hatalar"):
        satir.append("Durum: KISMİ (derlendi ama sorry var; ispat tamam değil).")
    else:
        satir.append("Durum: BAŞARISIZ (hata var).")
    if s.get("hatalar"):
        satir.append("Hatalar:\n" + "\n".join(f"- {kirp(h, 1500)}" for h in s["hatalar"][:20]))
    if s.get("hedefler"):
        satir.append("Kalan hedefler:\n" + "\n---\n".join(kirp(h, 1500) for h in s["hedefler"][:10]))
    if s.get("aksiyomlar"):
        satir.append("Aksiyomlar: " + "; ".join(f"{k}: [{', '.join(v)}]" for k, v in s["aksiyomlar"].items()))
    if s.get("cikti"):
        satir.append("Mesajlar:\n" + kirp(s["cikti"], 3000))
    return "\n".join(satir)


def _rozet(s: dict) -> Optional[str]:
    if s.get("tamam"):
        return "ispatlandi"
    if s.get("sorry") and not s.get("hatalar"):
        return "kismi"
    return None


async def _lean(b: Baglam, girdi: dict) -> AracSonucu:
    kod = str(girdi.get("kod") or "")
    if not kod.strip():
        return hata("Lean kodu boş.", "Kod yok")
    lean = b.ek.get("lean")
    if lean is None:
        return hata("Lean şu an çalışmıyor.", "Lean yok")
    await b.cikti("Lean denetliyor (ilk açılışta Mathlib yüklenir, bir dakika sürebilir)…\n")
    s = await lean.kontrol(kod, int(girdi.get("sure_sn") or 180))
    tuval = None
    if girdi.get("kaydet"):
        oge = await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "ispat", str(girdi.get("ad") or "Lean")[:80], kod,
                                        dil="lean", meta={"durum": "tam" if s["tamam"] else
                                                          ("kismi" if _rozet(s) == "kismi" else "basarisiz")},
                                        kimlik=girdi.get("kimlik") or None)
        tuval = oge["kimlik"]
    ozet = {"ispatlandi": "Lean: ispat tamam", "kismi": "Lean: sorry kaldı"}.get(_rozet(s) or "",
                                                                              f"Lean: {len(s.get('hatalar') or [])} hata")
    return AracSonucu(metin=_sonuc_metni(s), ozet=ozet, durum="hata" if s.get("altyapi_hatasi") else "tamam",
                      rozet=_rozet(s), tuval=tuval)


def _ifade_korundu(ifade: str, kod: str) -> bool:
    def n(t: str) -> str:
        t = re.sub(r"\s+", " ", t).strip()
        return re.sub(r":=\s*by\s*(sorry)?\s*$", "", t).strip()
    return n(ifade)[:400] in n(kod)


async def _ispat(b: Baglam, girdi: dict) -> AracSonucu:
    iddia = str(girdi.get("iddia") or "").strip()
    ifade = str(girdi.get("lean_ifade") or "").strip()
    if not iddia and not ifade:
        return hata("İspatlanacak iddia ya da Lean ifadesi verilmedi.", "İddia yok")
    lean = b.ek.get("lean")
    if lean is None:
        return hata("Lean şu an çalışmıyor.", "Lean yok")
    deneme_siniri = max(1, min(EN_COK_DUZELTME, int(girdi.get("en_cok_duzeltme") or EN_COK_DUZELTME)))
    ispat_modeli = "ispat" if model_var(b, "ispat") else "ana"
    pr = oncelik(b)
    # 1) İnsan dilinde plan (ana model)
    await b.cikti("Plan yazılıyor…\n")
    plan = await b.model.tamamla([
        {"role": "system", "content": "You are a research mathematician. Give a short, rigorous informal proof plan "
                                      "(key steps, lemmas, Mathlib names if you know them). No Lean code."},
        {"role": "user", "content": f"Claim:\n{iddia}\n" + (f"\nFormal statement:\n{ifade}\n" if ifade else "")
                                    + (f"\nHint: {girdi.get('ipucu')}" if girdi.get("ipucu") else "")}],
        model="ana", max_tokens=1500, sicaklik=0.3, dusunme=False, oncelik=pr)
    # 2) Lean kodu
    istek = (f"Claim (informal): {iddia}\n" if iddia else "") + \
            (f"Use EXACTLY this formal statement (do not change it):\n```lean\n{ifade}\n```\n" if ifade else
             "First formalize the claim faithfully as a Lean 4 theorem, then prove it.\n") + \
            f"\nProof plan:\n{plan}\n"
    mesajlar = [{"role": "system", "content": LEAN_SISTEM}, {"role": "user", "content": istek}]
    en_iyi: Optional[tuple[int, str, dict]] = None
    gecmis = []
    kod = ""
    s: dict = {}
    for deneme in range(deneme_siniri + 1):
        if b.iptal.is_set():
            break
        await b.cikti(f"Lean kodu yazılıyor (deneme {deneme + 1})…\n")
        cevap = await b.model.tamamla(mesajlar, model=ispat_modeli, max_tokens=6000, sicaklik=0.2 if deneme == 0 else 0.5,
                                      dusunme=False, oncelik=pr)
        kod = _lean_blogu(cevap)
        if not kod:
            mesajlar += [{"role": "assistant", "content": cevap or "(boş)"},
                         {"role": "user", "content": "Reply with a single ```lean code block."}]
            continue
        await b.cikti("Lean derliyor…\n")
        s = await lean.kontrol(kod, int(girdi.get("sure_sn") or 240))
        if s.get("altyapi_hatasi"):
            return hata("Lean çalışmadı: " + "; ".join(s.get("hatalar") or []), "Lean hatası")
        korundu = (not ifade) or _ifade_korundu(ifade, kod)
        if s["tamam"] and not korundu:
            s = dict(s, tamam=False, hatalar=["İspat verilen ifadeyi değiştirmiş; kabul edilmedi."])
        puan = 0 if s["tamam"] else (1 if (s["sorry"] and not s["hatalar"]) else 2 + len(s["hatalar"]))
        if en_iyi is None or puan < en_iyi[0]:
            en_iyi = (puan, kod, s)
        gecmis.append(f"deneme {deneme + 1}: " + ("tamam" if s["tamam"] else
                                                   f"{len(s['hatalar'])} hata" + (", sorry" if s["sorry"] else "")))
        await b.cikti(gecmis[-1] + "\n")
        if s["tamam"]:
            break
        geri = "The code did not fully compile.\n" + _sonuc_metni(s)
        if not korundu:
            geri += "\nYou changed the required formal statement. Use it EXACTLY."
        mesajlar += [{"role": "assistant", "content": f"```lean\n{kod}\n```"},
                     {"role": "user", "content": kirp(geri, 8000) + "\nFix the code. Reply with the full corrected "
                                                                    "```lean block only."}]
    if en_iyi is None:
        return hata("İspat modeli Lean kodu üretemedi.", "Kod üretilemedi")
    puan, kod, s = en_iyi
    durum = "tam" if s["tamam"] else ("kismi" if puan == 1 else "basarisiz")
    ad = str(girdi.get("ad") or (iddia[:60] if iddia else "İspat"))
    oge = await b.depo.tuval_kaydet(b.kullanici.id, b.sohbet, "ispat", ad, kod, dil="lean",
                                    meta={"durum": durum, "iddia": iddia[:4000], "plan": plan[:8000],
                                          "denemeler": gecmis, "ifade_verildi": bool(ifade)},
                                    kimlik=girdi.get("kimlik") or None)
    baslik = {"tam": "İSPAT TAMAM: Lean hatasız derledi (sorry yok, yalnız standart aksiyomlar).",
              "kismi": "KISMİ: Lean derledi ama sorry kaldı; ispat tamam DEĞİL.",
              "basarisiz": "BAŞARISIZ: Lean'de kapanan bir ispat bulunamadı."}[durum]
    uyari = ("" if ifade else "\nNot: Biçimsel ifade modelin çevirisidir; iddiayla birebir aynı anlama geldiğini kontrol et.")
    metin = (f"{baslik}{uyari}\nDenemeler: {', '.join(gecmis)}\n\nPlan:\n{kirp(plan, 3000)}\n\nLean kodu:\n```lean\n"
             f"{kod}\n```\n\n{_sonuc_metni(s)}")
    ozet = {"tam": "İspat tamam (Lean)", "kismi": "Kısmi ispat (sorry var)", "basarisiz": "İspat bulunamadı"}[durum]
    return AracSonucu(metin=metin, ozet=ozet, tuval=oge["kimlik"],
                      rozet={"tam": "ispatlandi", "kismi": "kismi"}.get(durum))


ARACLAR = [
    arac(ad="lean", baslik="Lean denetliyor", gerek=["lean"],
         aciklama=("Check Lean 4 code against Mathlib with the Lean REPL. Returns errors, remaining goals, whether "
                   "`sorry` is used and the axioms each theorem depends on. A proof counts as complete only if status "
                   "is TAMAM. Start the code with `import Mathlib`."),
         sema={"properties": {"kod": {"type": "string", "description": "Lean 4 source"},
                              "kaydet": {"type": "boolean", "description": "Also save as a Canvas proof item"},
                              "ad": {"type": "string"}, "kimlik": {"type": "string", "description": "Canvas item to update"},
                              "sure_sn": {"type": "integer"}},
               "required": ["kod"]},
         calistir=_lean, canli_sure_sn=900, gece_sure_sn=1800),
    arac(ad="ispat", baslik="İspat aranıyor", gerek=["lean"],
         aciklama=("Try to prove a mathematical claim formally: writes an informal plan, generates Lean 4 + Mathlib "
                   "code with the prover model, compiles it and repairs it from compiler errors (up to 8 rounds). "
                   "Result is complete, partial (sorry) or failed; saved as a Canvas proof item. Give `lean_ifade` "
                   "(exact formal statement) when possible so the statement cannot drift."),
         sema={"properties": {"iddia": {"type": "string", "description": "Claim in natural language / LaTeX"},
                              "lean_ifade": {"type": "string",
                                             "description": "Exact Lean theorem statement ending with ':= by' (optional)"},
                              "ipucu": {"type": "string"}, "ad": {"type": "string"},
                              "en_cok_duzeltme": {"type": "integer"}, "kimlik": {"type": "string"}},
               "required": ["iddia"]},
         calistir=_ispat, canli_sure_sn=2400, gece_sure_sn=3600),
]
