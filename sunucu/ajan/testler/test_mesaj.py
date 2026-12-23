"""Uçtan uca mesaj akışı, araç hatası, durdurma, effort, maksimum, dal ve yeniden üretme."""
from __future__ import annotations

import asyncio
import json

from testler.yardimci import basliklar, sse_coz

H = basliklar()


async def sohbet_ac(ist, h=H, **g):
    r = await ist.c.post("/api/sohbetler", json=g, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["sohbet"]["kimlik"]


async def mesaj_at(ist, sid, icerik, h=H, **g):
    r = await ist.c.post(f"/api/sohbetler/{sid}/mesaj", json={"icerik": icerik, **g}, headers=h)
    return r, (sse_coz(r.text) if r.status_code == 200 else [])


def adlar(olaylar):
    return [a for a, _ in olaylar]


def sikistir(seq):
    """Ardışık aynı olayları teke indirir (dusunce, metin parçaları)."""
    out = []
    for a in seq:
        if not out or out[-1] != a:
            out.append(a)
    return out


async def test_uctan_uca_sira(istemci, sahte):
    sahte.kural(son_rol="user", icerir="İki sayıyı", dusunce="Önce hesaplayalım.", metin="Hesaplıyorum. ",
                arac=[{"ad": "topla", "girdi": {"a": 2, "b": 3}}])
    sahte.kural(son_rol="tool", metin="Sonuç $5$.")
    sid = await sohbet_ac(istemci)
    r, olaylar = await mesaj_at(istemci, sid, "İki sayıyı topla: 2 ve 3", effort="normal")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    sira = sikistir(adlar(olaylar))
    assert sira == ["basla", "dusunce", "metin", "arac", "arac_cikti", "arac_bitti", "metin", "bitti"], sira
    arac = dict(olaylar)["arac"]
    assert arac["ad"] == "topla" and arac["girdi"] == {"a": 2, "b": 3} and arac["baslik"] == "topla çalışıyor"
    bitti_arac = [v for a, v in olaylar if a == "arac_bitti"][0]
    assert bitti_arac["durum"] == "tamam" and bitti_arac["rozet"] == "hesaplandi"
    son = dict(olaylar)["bitti"]
    mesaj = son["mesaj"]
    assert mesaj["veri"]["rol"] == "asistan" and mesaj["veri"]["durum"] == "tamam"
    assert mesaj["veri"]["icerik"] == "Hesaplıyorum. Sonuç $5$."
    assert mesaj["veri"]["dusunce"] == "Önce hesaplayalım."
    assert mesaj["veri"]["araclar"][0]["cikti_kisa"] == "5.0"
    assert son["kullanim"]["cikti"] > 0
    # İstekler: düşünme açık, low effort, öncelik oncelikli=0, araç şemaları gitti
    ilk = sahte.istekler[0]
    assert ilk["chat_template_kwargs"] == {"enable_thinking": True}
    assert ilk["reasoning_effort"] == "low" and ilk["priority"] == 0
    assert any(t["function"]["name"] == "topla" for t in ilk["tools"])
    # İkinci istek araç sonucunu taşır
    ikinci = sahte.istekler[1]
    assert ikinci["messages"][-1]["role"] == "tool" and ikinci["messages"][-1]["content"] == "5.0"
    assert ikinci["messages"][-2]["tool_calls"][0]["function"]["name"] == "topla"
    # Kayıt: GET sohbet
    g = (await istemci.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert [m["veri"]["rol"] for m in g["mesajlar"]] == ["kullanici", "asistan"]
    assert g["calisiyor"] is None


async def test_think_etiketi_ayrilir(istemci, sahte):
    sahte.kural(dusunce="gizli düşünce", metin="Açık cevap", think_etiket=True)
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "Merhaba")
    dusunce = "".join(v["metin"] for a, v in olaylar if a == "dusunce")
    metin = "".join(v["metin"] for a, v in olaylar if a == "metin")
    assert dusunce == "gizli düşünce" and metin == "Açık cevap"


async def test_arac_hatasi_cokertmez(istemci, sahte):
    sahte.kural(son_rol="user", arac=[{"ad": "patla", "girdi": {}}, {"ad": "olmayan_arac", "girdi": {}},
                                      {"ad": "topla", "ham": "{bozuk json"}])
    sahte.kural(son_rol="tool", metin="Araç hata verdi, başka yoldan deneyelim.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "dene")
    bitenler = [v for a, v in olaylar if a == "arac_bitti"]
    assert [b["durum"] for b in bitenler] == ["hata", "hata", "hata"]
    assert adlar(olaylar)[-1] == "bitti"
    araclar_mesajlari = [m for m in sahte.istekler[1]["messages"] if m["role"] == "tool"]
    assert "kasıtlı patlama" in araclar_mesajlari[0]["content"] and araclar_mesajlari[0]["content"].startswith("Hata")
    assert "olmayan_arac" in araclar_mesajlari[1]["content"]
    assert "JSON" in araclar_mesajlari[2]["content"]
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["durum"] == "tamam"


async def test_durdur(istemci, sahte):
    sahte.kural(metin="kelime " * 400, gecikme=0.01)
    sid = await sohbet_ac(istemci)
    gorev = asyncio.create_task(mesaj_at(istemci, sid, "uzun yaz"))
    await asyncio.sleep(0.6)
    r = await istemci.c.post(f"/api/sohbetler/{sid}/durdur", headers=H)
    assert r.json() == {"ok": True}
    _, olaylar = await asyncio.wait_for(gorev, 20)
    mesaj = dict(olaylar)["bitti"]["mesaj"]
    assert mesaj["veri"]["durum"] == "durdu"
    assert 0 < len(mesaj["veri"]["icerik"]) < len("kelime " * 400)
    # Kayıtta da durdu
    g = (await istemci.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert g["mesajlar"][-1]["veri"]["durum"] == "durdu"
    # Başkası durduramaz
    assert (await istemci.c.post(f"/api/sohbetler/{sid}/durdur", headers=basliklar(uid=2))).json() == {"ok": False}


async def test_durdur_arac_sirasinda(istemci, sahte):
    sahte.kural(son_rol="user", arac=[{"ad": "yavas", "girdi": {}}])
    sid = await sohbet_ac(istemci)
    gorev = asyncio.create_task(mesaj_at(istemci, sid, "yavaş çalış"))
    await asyncio.sleep(0.5)
    await istemci.c.post(f"/api/sohbetler/{sid}/durdur", headers=H)
    _, olaylar = await asyncio.wait_for(gorev, 10)
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["durum"] == "durdu"
    assert dict(olaylar)["arac_bitti"]["durum"] == "hata"


async def test_effort_adim_siniri(istemci, sahte):
    sahte.kural(arac_var=True, arac=[{"ad": "topla", "girdi": {"a": 1, "b": 1}}])
    sahte.kural(arac_var=False, metin="Sınıra geldim, burada kaldım.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "sonsuz döngü", effort="hizli")
    assert adlar(olaylar).count("arac") == 5
    son_istek = [i for i in sahte.istekler if "başlık yaz" not in str(i["messages"][0]["content"])][-1]
    assert "tools" not in son_istek
    assert "araç adımı sınırına" in son_istek["messages"][-1]["content"]
    assert all(i["chat_template_kwargs"] == {"enable_thinking": False} for i in sahte.istekler)
    assert all("reasoning_effort" not in i for i in sahte.istekler)
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["icerik"].endswith("burada kaldım.")


async def test_uye_adim_siniri_canli(istemci_kur, lab_ayar, sahte):
    lab_ayar["sinirlar"]["canli_arac_adimi"] = 3
    ist = await istemci_kur(lab_ayar)
    sahte.kural(arac_var=True, arac=[{"ad": "topla", "girdi": {"a": 1, "b": 1}}])
    h = basliklar(uid=7, rol="uye", koruma=True, gunluk=10, gece=False)
    sahte.kural(model="lab-koruma", metin="Safety: Safe\nCategories: None")
    sid = await sohbet_ac(ist, h)
    _, olaylar = await mesaj_at(ist, sid, "döngü", h=h, effort="derin")
    assert adlar(olaylar).count("arac") == 3


async def test_maksimum(istemci, sahte):
    sahte.kural(sistem="titiz bir hakemsin", metin="Üç çözüm de 42 buldu, uyuşmazlık yok.")
    sahte.kural(icerir="maksimum kip", metin="Nihai cevap: 42. Çözümler uyuşuyor.")
    sahte.kural(son_rol="user", arac_var=True, arac=[{"ad": "topla", "girdi": {"a": 40, "b": 2}}])
    sahte.kural(son_rol="tool", metin="Sonuç 42.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "40+2 nedir?", effort="maksimum")
    kartlar = [v for a, v in olaylar if a == "arac" and v["ad"] in ("bagimsiz_cozum", "hakem")]
    assert sorted(v["ad"] for v in kartlar) == ["bagimsiz_cozum"] * 3 + ["hakem"]
    tohumlar = {i.get("seed") for i in sahte.istekler if i.get("seed") is not None}
    assert len(tohumlar) == 3
    mesaj = dict(olaylar)["bitti"]["mesaj"]["veri"]
    assert mesaj["icerik"] == "Nihai cevap: 42. Çözümler uyuşuyor."
    adlar_ = [a["ad"] for a in mesaj["araclar"]]
    assert adlar_.count("bagimsiz_cozum") == 3 and "hakem" in adlar_ and adlar_.count("topla") == 3
    # Her çözüm ayrı kum çekirdeği anahtarı kullanır (sahte kum kapatılanları kaydeder)
    kum = istemci.lab.ek["kum"]
    assert sorted(kum.kapatilan) == sorted(f"{sid}~c{i}" for i in (1, 2, 3))
    hakem_istegi = [i for i in sahte.istekler if "titiz bir hakemsin" in i["messages"][0]["content"]][0]
    assert hakem_istegi["messages"][1]["content"].count("<cozum no=") == 3


async def test_derin_hakem_uyarisi(istemci, sahte):
    sahte.kural(sistem="titiz bir hakemsin", json={"uyari": True, "not": "İntegral elle hesaplanmış."})
    sahte.kural(metin="Sonuç yaklaşık 3.14159 çıkar.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "pi kaç", effort="derin")
    icerik = dict(olaylar)["bitti"]["mesaj"]["veri"]["icerik"]
    assert "Hakem notu" in icerik and "İntegral elle" in icerik


async def test_dal_ve_yeniden(istemci, sahte):
    sahte.kural(icerir="düzeltilmiş", metin="cevap yeni", kez=1)
    sahte.kural(icerir="düzeltilmiş", metin="cevap yeni 2")
    sahte.kural(icerir="birinci", metin="cevap bir")
    sahte.kural(icerir="ikinci", metin="cevap iki")
    sid = await sohbet_ac(istemci)
    _, o1 = await mesaj_at(istemci, sid, "birinci soru")
    _, o2 = await mesaj_at(istemci, sid, "ikinci soru")
    m1_asistan = dict(o1)["bitti"]["mesaj"]["kimlik"]
    # Dal: ilk cevaba kadar
    r = await istemci.c.post(f"/api/sohbetler/{sid}/dal", json={"mesaj": m1_asistan}, headers=H)
    dal = r.json()["sohbet"]
    assert dal["veri"]["dal_kaynak"] == {"sohbet": sid, "mesaj": m1_asistan}
    gd = (await istemci.c.get(f"/api/sohbetler/{dal['kimlik']}", headers=H)).json()
    assert [m["veri"]["icerik"] for m in gd["mesajlar"]] == ["birinci soru", "cevap bir"]
    assert [m["veri"]["sira"] for m in gd["mesajlar"]] == [1, 2]
    # Kullanıcı mesajını düzenleyip yeniden üret
    k2 = dict(o2)["basla"]["kullanici_mesaj"]["kimlik"]
    _, o3 = await mesaj_at(istemci, sid, "düzeltilmiş ikinci", yeniden=k2)
    g = (await istemci.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert [m["veri"]["icerik"] for m in g["mesajlar"]] == ["birinci soru", "cevap bir", "düzeltilmiş ikinci", "cevap yeni"]
    # Asistan mesajını yeniden üret (aynı soru)
    son_asistan = dict(o3)["bitti"]["mesaj"]["kimlik"]
    _, o4 = await mesaj_at(istemci, sid, "", yeniden=son_asistan)
    g = (await istemci.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert [m["veri"]["icerik"] for m in g["mesajlar"]][-2:] == ["düzeltilmiş ikinci", "cevap yeni 2"]
    assert len(g["mesajlar"]) == 4


async def test_ayni_sohbette_ikinci_yanit_409(istemci, sahte):
    sahte.kural(metin="yavaş " * 100, gecikme=0.01)
    sid = await sohbet_ac(istemci)
    gorev = asyncio.create_task(mesaj_at(istemci, sid, "bir"))
    await asyncio.sleep(0.3)
    r, _ = await mesaj_at(istemci, sid, "iki")
    assert r.status_code == 409 and r.json()["hata"] == "calisiyor"
    await gorev


async def test_tuval_ve_kaynak_olaylari(istemci, sahte):
    sahte.kural(son_rol="user", arac=[{"ad": "tuval_yap", "girdi": {}}])
    sahte.kural(son_rol="tool", metin="Grafik hazır.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "grafik çiz")
    d = dict(olaylar)
    assert d["tuval"]["oge"]["veri"]["tur"] == "grafik"
    assert d["kaynak"]["parcalar"][0]["ad"] == "makale.pdf"
    assert d["arac_bitti"]["tuval"] == d["tuval"]["oge"]["kimlik"]
    assert d["bitti"]["mesaj"]["veri"]["kaynaklar"][0]["sayfa"] == 3


async def test_uzun_cikti_kirpilir_ve_dosyaya_yazilir(istemci, sahte):
    sahte.kural(son_rol="user", arac=[{"ad": "uzun", "girdi": {}}])
    sahte.kural(son_rol="tool", metin="Okudum.")
    sid = await sohbet_ac(istemci)
    await mesaj_at(istemci, sid, "uzun çıktı")
    arac_mesaji = [m for m in sahte.istekler[1]["messages"] if m["role"] == "tool"][0]["content"]
    assert len(arac_mesaji) < 13000 and "ortası kırpıldı" in arac_mesaji and "ORTA" not in arac_mesaji
    ciktilar = list((istemci.lab.ajan.proje_dizini(1, None) / "ciktilar").iterdir())
    assert len(ciktilar) == 1 and "ORTA" in ciktilar[0].read_text()


async def test_baglam_sikistirma(istemci_kur, lab_ayar, sahte):
    lab_ayar["modeller"]["ana"]["baglam"] = 9000
    lab_ayar["modeller"]["ana"]["baglam_oncelikli"] = 9000
    ist = await istemci_kur(lab_ayar)
    sahte.kural(sistem="araç adımlarını özetliyorsun", metin="ÖZET: uzun çıktılar okundu.")
    sahte.kural(son_rol="tool", arac_var=True, kez=4, arac=[{"ad": "uzun", "girdi": {}}])
    sahte.kural(son_rol="user", arac_var=True, arac=[{"ad": "uzun", "girdi": {}}])
    sahte.kural(metin="Bitti.")
    sid = await sohbet_ac(ist)
    _, olaylar = await mesaj_at(ist, sid, "çok okuma")
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["durum"] == "tamam"
    assert any("önceki araç adımları özetlendi" in json.dumps(i["messages"], ensure_ascii=False) for i in sahte.istekler)


async def test_model_yedege_gecer(istemci_kur, lab_ayar, sahte):
    lab_ayar["modeller"]["ana"]["url"] = "http://127.0.0.1:9/v1"
    lab_ayar["yedek_model"] = {"url": sahte.url, "ad": "yedek-model", "anahtar": "x"}
    ist = await istemci_kur(lab_ayar)
    sahte.kural(model="yedek-model", metin="Yedekten cevap.")
    sid = await sohbet_ac(ist)
    _, olaylar = await mesaj_at(ist, sid, "merhaba")
    assert ("sistem", {"metin": "Laboratuvar modeli geçici olarak yedekte"}) in olaylar
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["icerik"] == "Yedekten cevap."
    yedek_istegi = sahte.istekler[-1]
    assert "priority" not in yedek_istegi


async def test_model_hic_yok_hata_olayi(istemci_kur, lab_ayar, sahte):
    lab_ayar["modeller"]["ana"]["url"] = "http://127.0.0.1:9/v1"
    ist = await istemci_kur(lab_ayar)
    sid = await sohbet_ac(ist)
    _, olaylar = await mesaj_at(ist, sid, "merhaba")
    assert "hata" in adlar(olaylar) and adlar(olaylar)[-1] == "bitti"
    assert dict(olaylar)["bitti"]["mesaj"]["veri"]["durum"] == "hata"


async def test_alt_ajan_ve_beceri(istemci, sahte, lab_ayar):
    from pathlib import Path
    d = Path(lab_ayar["beceri_dizini"]) / "boyut-analizi"
    d.mkdir(parents=True)
    (d / "BECERI.md").write_text("---\nad: boyut-analizi\naciklama: Birim ve boyut denetimi\n---\nHer terimi SI'ya çevir.\n")
    (d / "denetle.py").write_text("print('boyut')\n")
    sahte.kural(sistem="Sen bir ALT AJANSIN", metin="Alt ajan raporu: 42.")
    sahte.kural(son_rol="user", icerir="beceri", arac=[{"ad": "beceri_ac", "girdi": {"ad": "boyut-analizi"}},
                                                      {"ad": "alt_ajan", "girdi": {"gorev": "42'yi doğrula", "rol": "hakem"}}])
    sahte.kural(son_rol="tool", metin="Tamam.")
    sid = await sohbet_ac(istemci)
    _, olaylar = await mesaj_at(istemci, sid, "beceri kullan")
    bitenler = [v for a, v in olaylar if a == "arac_bitti"]
    assert [b["durum"] for b in bitenler] == ["tamam", "tamam"]
    son = [i for i in sahte.istekler if "başlık yaz" not in str(i["messages"][0]["content"])][-1]
    tool_msjlar = [m["content"] for m in son["messages"] if m["role"] == "tool"]
    assert "Her terimi SI'ya çevir" in tool_msjlar[0] and "print('boyut')" in tool_msjlar[0]
    assert "Alt ajan raporu: 42." in tool_msjlar[1]
    alt_istek = [i for i in sahte.istekler if "Sen bir ALT AJANSIN" in i["messages"][0]["content"]][0]
    assert all(t["function"]["name"] != "alt_ajan" for t in alt_istek["tools"])
    # Sistem istemi beceri listesini taşır
    assert "boyut-analizi: Birim ve boyut denetimi" in sahte.istekler[0]["messages"][0]["content"]
