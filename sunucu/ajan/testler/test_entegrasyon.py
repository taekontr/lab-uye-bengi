"""Parçaları birbirine bağlayan uçlar: doğrulama katmanı, paralel alt ajan/araç çağrıları, CAD dosya ucu, pencere ayarı."""
from __future__ import annotations

import asyncio
import json
import sys
import time
import types

from lab.araclar.temel import Arac, AracSonucu
from testler.test_mesaj import adlar, mesaj_at, sohbet_ac
from testler.yardimci import basliklar, sahte_araclar

H = basliklar()


def _sahte_dogrulama(monkeypatch, sonuclar: list[dict]):
    """lab.dogrulama yerine sırayla verilen sonuçları döndüren modül."""
    mod = types.ModuleType("lab.dogrulama")
    mod.DURUMLAR = ("dogrulandi", "hesaplandi", "ispatlandi", "kaynakli", "dogrulanmadi", "celiski")
    cagri = []

    async def denetle(b, metin, araclar, kaynaklar):
        cagri.append(metin)
        return sonuclar[min(len(cagri) - 1, len(sonuclar) - 1)]
    mod.denetle = denetle
    monkeypatch.setitem(sys.modules, "lab.dogrulama", mod)
    import lab
    monkeypatch.setattr(lab, "dogrulama", mod, raising=False)
    return cagri


def _ozet(**k):
    o = {a: 0 for a in ("dogrulandi", "hesaplandi", "ispatlandi", "kaynakli", "dogrulanmadi", "celiski")}
    o.update(k)
    return o


async def test_dogrulama_etiketi_kaydedilir(istemci_kur, lab_ayar, sahte, monkeypatch):
    lab_ayar["dogrulama"] = {"acik": True}
    sonuc = {"iddialar": [{"metin": "2+3=5", "tur": "sayisal", "durum": "dogrulandi", "kanit": "kumda 5", "arac": "python"}],
             "ozet": _ozet(dogrulandi=1)}
    cagri = _sahte_dogrulama(monkeypatch, [sonuc])
    ist = await istemci_kur(lab_ayar)
    sahte.kural(son_rol="user", icerir="topla", metin="Sonuç 5 çıkar, bunu hesapladım.")
    sid = await sohbet_ac(ist)
    r, olaylar = await mesaj_at(ist, sid, "2 ile 3'ü topla", effort="normal")
    assert r.status_code == 200
    a = adlar(olaylar)
    assert "dogrulama" in a and a.index("dogrulama") < a.index("bitti")
    dg = [v for n, v in olaylar if n == "dogrulama"]
    assert dg[0]["durum"] == "calisiyor" and dg[-1]["durum"] == "tamam"
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["dogrulama"]["ozet"]["dogrulandi"] == 1
    assert cagri == ["Sonuç 5 çıkar, bunu hesapladım."]
    # kalıcı: sohbeti yeniden okuyunca etiket orada
    g = (await ist.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    son = [m for m in g["mesajlar"] if m["veri"]["rol"] == "asistan"][-1]
    assert son["veri"]["dogrulama"]["iddialar"][0]["durum"] == "dogrulandi"


async def test_hizli_effortta_dogrulama_yok(istemci_kur, lab_ayar, sahte, monkeypatch):
    lab_ayar["dogrulama"] = {"acik": True}
    cagri = _sahte_dogrulama(monkeypatch, [{"iddialar": [], "ozet": _ozet()}])
    ist = await istemci_kur(lab_ayar)
    sahte.kural(son_rol="user", metin="Tamam.")
    sid = await sohbet_ac(ist)
    _, olaylar = await mesaj_at(ist, sid, "merhaba", effort="hizli")
    assert "dogrulama" not in adlar(olaylar) and cagri == []


async def test_celiskide_duzeltme_turu(istemci_kur, lab_ayar, sahte, monkeypatch):
    lab_ayar["dogrulama"] = {"acik": True}
    ilk = {"iddialar": [{"metin": "7*8=54", "tur": "sayisal", "durum": "celiski", "kanit": "kumda 56", "arac": "python"}],
           "ozet": _ozet(celiski=1)}
    ikinci = {"iddialar": [{"metin": "7*8=56", "tur": "sayisal", "durum": "dogrulandi", "kanit": "kumda 56", "arac": "python"}],
              "ozet": _ozet(dogrulandi=1)}
    cagri = _sahte_dogrulama(monkeypatch, [ilk, ikinci])
    ist = await istemci_kur(lab_ayar)
    sahte.kural(son="[Doğrulama katmanı]", metin="Haklısın, doğrusu 56.")
    sahte.kural(son_rol="user", icerir="çarp", metin="7 kere 8, 54 eder.")
    sid = await sohbet_ac(ist)
    _, olaylar = await mesaj_at(ist, sid, "7 ile 8'i çarp", effort="derin")
    mesaj = dict(olaylar)["bitti"]["mesaj"]["veri"]
    assert "Düzeltme (doğrulama katmanı)" in mesaj["icerik"] and mesaj["icerik"].endswith("Haklısın, doğrusu 56.")
    assert mesaj["dogrulama"]["duzeltildi"] is True and mesaj["dogrulama"]["ozet"]["dogrulandi"] == 1
    assert mesaj["dogrulama"]["ilk"]["celiski"] == 1
    assert len(cagri) == 2 and "Uyarı" not in mesaj["icerik"]


async def test_paralel_arac_cagrilari(istemci_kur, lab_ayar, sahte):
    """Aynı turdaki bağımsız aramalar aynı anda koşar ve sonuçlar çağrı sırasıyla modele döner."""
    acik = {"n": 0, "en_cok": 0}

    async def ara(b, g):
        acik["n"] += 1
        acik["en_cok"] = max(acik["en_cok"], acik["n"])
        await asyncio.sleep(0.3)
        acik["n"] -= 1
        return AracSonucu(metin=f"sonuç {g.get('q')}", ozet="tamam")
    araclar = sahte_araclar()
    araclar["web_ara"] = Arac(ad="web_ara", baslik="Web aranıyor", aciklama="ara", sema={"properties": {"q": {"type": "string"}}},
                              calistir=ara, canli_sure_sn=30, gece_sure_sn=30)
    ist = await istemci_kur(lab_ayar, araclar_override=araclar)
    sahte.kural(son_rol="user", icerir="üç konu", metin="Arıyorum. ",
                arac=[{"ad": "web_ara", "girdi": {"q": "a"}}, {"ad": "web_ara", "girdi": {"q": "b"}},
                      {"ad": "web_ara", "girdi": {"q": "c"}}])
    sahte.kural(son_rol="tool", metin="Üçü de bulundu.")
    sid = await sohbet_ac(ist)
    t0 = time.monotonic()
    _, olaylar = await mesaj_at(ist, sid, "üç konuyu araştır", effort="normal")
    sure = time.monotonic() - t0
    assert acik["en_cok"] == 3 and sure < 0.85, (acik, sure)
    araclar_kaydi = dict(olaylar)["bitti"]["mesaj"]["veri"]["araclar"]
    assert [a["girdi"]["q"] for a in araclar_kaydi] == ["a", "b", "c"]
    tool_mesajlari = [m for m in sahte.istekler[-1]["messages"] if m.get("role") == "tool"]
    assert [m["content"] for m in tool_mesajlari] == ["sonuç a", "sonuç b", "sonuç c"]


async def test_cad_dosya_ucu(istemci, tmp_path):
    lab = istemci.lab
    sid = (await istemci.c.post("/api/sohbetler", json={}, headers=H)).json()["sohbet"]["kimlik"]
    kimlik = "a" * 32
    proje_dizini = lab.ajan.proje_dizini(1, None)
    (proje_dizini / f"cad/{kimlik}").mkdir(parents=True, exist_ok=True)
    (proje_dizini / f"cad/{kimlik}/govde.glb").write_bytes(b"glTF\x02\x00\x00\x00")
    (proje_dizini / f"cad/{kimlik}/montaj.step").write_text("ISO-10303-21;")
    (proje_dizini / "gizli.txt").write_text("başka dosya")
    icerik = {"birim": "mm", "parcalar": [{"kimlik": "govde", "ad": "Gövde", "dosyalar": {"glb": f"cad/{kimlik}/govde.glb"}}],
              "montaj": {"step": f"cad/{kimlik}/montaj.step"}, "baglantilar": []}
    oge = await lab.depo.tuval_kaydet(1, sid, "cad", "Menteşe", json.dumps(icerik), meta={"kod": "print(1)"}, kimlik=kimlik)
    assert oge["kimlik"] == kimlik and oge["veri"]["surum"] == 1
    r = await istemci.c.get(f"/api/tuval/{kimlik}/dosya", params={"yol": f"cad/{kimlik}/govde.glb"}, headers=H)
    assert r.status_code == 200 and r.content.startswith(b"glTF") and r.headers["content-type"] == "model/gltf-binary"
    r = await istemci.c.get(f"/api/tuval/{kimlik}/dosya", params={"yol": "gizli.txt"}, headers=H)
    assert r.status_code == 404
    r = await istemci.c.get(f"/api/tuval/{kimlik}/dosya", params={"yol": f"cad/{kimlik}/../../gizli.txt"}, headers=H)
    assert r.status_code == 404
    # başka kullanıcı göremez
    r = await istemci.c.get(f"/api/tuval/{kimlik}/dosya", params={"yol": f"cad/{kimlik}/govde.glb"},
                            headers=basliklar(uid=2, rol="uye"))
    assert r.status_code == 404
    r = await istemci.c.get(f"/api/tuval/{kimlik}/indir", params={"bicim": "step"}, headers=H)
    assert r.status_code == 200 and r.content.startswith(b"ISO-10303")
    r = await istemci.c.get(f"/api/tuval/{kimlik}/indir", headers=H)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"


async def test_pencere_bengiden_guncellenir(istemci):
    istemci.lab._bengi_ayari({"es_zamanli": 3, "pencere": {"bitis": "2027-01-05T18:00:00Z"}})
    d = (await istemci.c.get("/api/durum", headers=H)).json()
    assert d["pencere"]["bitis_iso"] == "2027-01-05T18:00:00Z"
    istemci.lab._bengi_ayari({"pencere": {"bitis": None}})
    d = (await istemci.c.get("/api/durum", headers=H)).json()
    assert d["pencere"]["bitis_iso"] is None
