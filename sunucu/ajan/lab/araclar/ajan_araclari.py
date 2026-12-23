"""Çekirdeğin kendi araçları: beceri_ac ve alt_ajan."""
from __future__ import annotations

import json

from lab.araclar.temel import Arac, AracSonucu, Baglam


async def _beceri_ac(b: Baglam, girdi: dict) -> AracSonucu:
    ad = str(girdi.get("ad") or "").strip()
    bec = b.ek.get("beceriler")
    if not ad:
        return AracSonucu(metin="Beceri adı verilmedi.", ozet="Ad yok", durum="hata")
    if bec is None:
        return AracSonucu(metin="Beceri sistemi şu an çalışmıyor.", ozet="Beceriler yok", durum="hata")
    b_ = await bec.ac(b.kullanici.id, ad)
    if not b_:
        adlar = ", ".join(x["ad"] for x in await bec.liste(b.kullanici.id))
        return AracSonucu(metin=f"'{ad}' adlı beceri yok. Var olanlar: {adlar or 'hiç'}", ozet="Bulunamadı", durum="hata")
    parcalar = [f"# Beceri: {b_['ad']}", b_.get("aciklama", ""), "", b_.get("govde", "")]
    for bt in b_.get("betikler") or []:
        if bt.get("icerik") is not None:
            parcalar.append(f"\n--- betik: {bt['yol']} ---\n{bt['icerik']}")
        else:
            parcalar.append(f"\n--- dosya: {bt['yol']} ({bt.get('boyut', 0)} bayt, içerik eklenmedi) ---")
    return AracSonucu(metin="\n".join(parcalar), ozet=f"{b_['ad']} açıldı")


async def _alt_ajan(b: Baglam, girdi: dict) -> AracSonucu:
    gorev = str(girdi.get("gorev") or "").strip()
    if not gorev:
        return AracSonucu(metin="Görev metni boş.", ozet="Görev yok", durum="hata")
    fn = b.ek.get("alt_ajan")
    if fn is None:
        return AracSonucu(metin="Alt ajan içinden yeni bir alt ajan açılamaz (derinlik 1).", ozet="Derinlik sınırı",
                          durum="hata")
    araclar = girdi.get("araclar")
    if isinstance(araclar, str):
        try:
            araclar = json.loads(araclar)
        except Exception:
            araclar = [a.strip() for a in araclar.split(",") if a.strip()]
    if araclar is not None and not isinstance(araclar, list):
        araclar = None
    rol = str(girdi.get("rol") or "yardımcı araştırmacı")[:300]
    sonuc = await fn(gorev, rol, araclar)
    ilk = (sonuc or "").strip().splitlines()[0][:120] if (sonuc or "").strip() else "Boş sonuç"
    return AracSonucu(metin=sonuc or "(alt ajan boş döndü)", ozet=ilk)


ARACLAR = [
    Arac(ad="beceri_ac", baslik="Beceri açılıyor",
         aciklama="Adı verilen becerinin tam talimatını ve varsa betiklerini getirir. Görev listedeki bir beceriye "
                  "uyuyorsa işe başlamadan önce çağır.",
         sema={"properties": {"ad": {"type": "string", "description": "Becerinin adı"}}, "required": ["ad"]},
         calistir=_beceri_ac, canli_sure_sn=30, gece_sure_sn=30),
    Arac(ad="alt_ajan", baslik="Alt ajan çalışıyor",
         aciklama="Bağımsız bir alt görevi kendi araç döngüsüyle çalışan bir alt ajana verir ve sonucunu metin olarak "
                  "döner. Uzun bir literatür taraması, ayrı bir hesap ya da bağımsız doğrulama için kullan. "
                  "Görevi tek başına anlaşılır yaz (alt ajan sohbeti görmez).",
         sema={"properties": {
             "gorev": {"type": "string", "description": "Alt ajanın görevi, tüm gerekli bağlamla"},
             "rol": {"type": "string", "description": "Kısa uzmanlık tarifi, örn. 'hakem', 'literatür tarayıcı'"},
             "araclar": {"type": "array", "items": {"type": "string"},
                         "description": "İzin verilen araç adları (boşsa hepsi)"}},
             "required": ["gorev"]},
         calistir=_alt_ajan, canli_sure_sn=1800, gece_sure_sn=3600),
]
