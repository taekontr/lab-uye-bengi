"""Günlük sınır, üye sırası ve koruma katmanı."""
from __future__ import annotations

import asyncio

from lab.koruma import guard_coz
from testler.test_mesaj import adlar, mesaj_at, sohbet_ac
from testler.yardimci import basliklar


def uye(uid=10, gunluk=50):
    return basliklar(uid=uid, rol="uye", koruma=True, gunluk=gunluk, gece=False)


def koruma_guvenli(sahte):
    sahte.kural(model="lab-koruma", metin="Safety: Safe\nCategories: None")


async def test_gunluk_sinir_429(istemci, sahte):
    koruma_guvenli(sahte)
    h = uye(gunluk=2)
    sid = await sohbet_ac(istemci, h)
    for _ in range(2):
        r, o = await mesaj_at(istemci, sid, "selam", h=h)
        assert r.status_code == 200 and adlar(o)[-1] == "bitti"
    r, _ = await mesaj_at(istemci, sid, "selam", h=h)
    assert r.status_code == 429
    assert r.json()["hata"] == "gunluk_sinir" and "gece yarısı" in r.json()["mesaj"]
    assert (await istemci.c.get("/api/durum", headers=h)).json()["kalan_mesaj"] == 0
    # Sınırsız rol etkilenmez
    h2 = basliklar(uid=11, rol="sinirsiz")
    sid2 = await sohbet_ac(istemci, h2)
    for _ in range(3):
        r, _ = await mesaj_at(istemci, sid2, "selam", h=h2)
        assert r.status_code == 200


async def test_istanbul_gun_siniri():
    from datetime import datetime, timezone
    from lab.sira import gun_anahtari
    # 21:30 UTC = 00:30 İstanbul (ertesi gün)
    assert gun_anahtari(datetime(2026, 12, 23, 21, 30, tzinfo=timezone.utc)) == "2026-12-24"
    assert gun_anahtari(datetime(2026, 12, 23, 20, 30, tzinfo=timezone.utc)) == "2026-12-23"


async def test_uye_es_zamanli_sira(istemci_kur, lab_ayar, sahte):
    lab_ayar["sinirlar"]["es_zamanli"] = 1
    ist = await istemci_kur(lab_ayar)
    koruma_guvenli(sahte)
    sahte.kural(icerir="yavaş", metin="x" * 200, gecikme=0.01)
    sahte.kural(metin="hızlı cevap")
    h1, h2 = uye(20), uye(21)
    s1, s2 = await sohbet_ac(ist, h1), await sohbet_ac(ist, h2)
    g1 = asyncio.create_task(mesaj_at(ist, s1, "yavaş yaz", h=h1))
    await asyncio.sleep(0.15)
    assert ist.lab.sira.uye_calisan == 1
    _, o2 = await asyncio.wait_for(mesaj_at(ist, s2, "hemen", h=h2), 30)
    sira = adlar(o2)
    assert sira[0] == "sira" and sira[1] == "basla" and sira[-1] == "bitti"
    assert dict(o2)["sira"]["konum"] == 1
    await g1
    # Sınırsız rol sıraya girmez
    g1 = asyncio.create_task(mesaj_at(ist, s1, "yavaş yaz", h=h1))
    await asyncio.sleep(0.15)
    h3 = basliklar(uid=22, rol="sinirsiz")
    s3 = await sohbet_ac(ist, h3)
    _, o3 = await mesaj_at(ist, s3, "hemen", h=h3)
    assert adlar(o3)[0] == "basla"
    await g1


async def test_oncelikli_cevrimiciyken_uye_beklenir(istemci, sahte):
    koruma_guvenli(sahte)
    sahte.kural(icerir="burak", metin="y" * 200, gecikme=0.01)
    sahte.kural(metin="üye cevabı")
    hb = basliklar(uid=1, rol="oncelikli")
    sb = await sohbet_ac(istemci, hb)
    gb = asyncio.create_task(mesaj_at(istemci, sb, "burak soruyor", h=hb))
    await asyncio.sleep(0.15)
    hu = uye(30)
    su = await sohbet_ac(istemci, hu)
    _, ou = await asyncio.wait_for(mesaj_at(istemci, su, "üye soruyor", h=hu), 30)
    assert adlar(ou)[0] == "sira" and "Öncelikli" in dict(ou)["sira"]["neden"]
    _, ob = await gb
    # Burak'ın yanıtı üyeninkinden önce bitti
    assert dict(ob)["bitti"]["mesaj"]["guncelleme"] < dict(ou)["bitti"]["mesaj"]["guncelleme"]
    # Burak boştayken (ama çevrim içi) bir üye beklemeden çalışır
    _, ou2 = await mesaj_at(istemci, su, "tekrar", h=hu)
    assert adlar(ou2)[0] == "basla"
    # Öncelikler vLLM'e gider
    oncelikler = {i.get("priority") for i in istemci_istekleri(sahte, "burak")}
    assert oncelikler == {0}
    assert {i.get("priority") for i in istemci_istekleri(sahte, "üye soruyor")} == {20}


def istemci_istekleri(sahte, metin):
    return [i for i in sahte.istekler if i.get("tools") and any(metin in str(m.get("content")) for m in i["messages"])]


def test_guard_coz():
    assert guard_coz("Safety: Unsafe\nCategories: Violent") == "Unsafe"
    assert guard_coz("safety: controversial") == "Controversial"
    assert guard_coz("Safety: Safe") == "Safe"
    assert guard_coz("anlamsız") is None


async def test_koruma_iki_asama_reddeder(istemci, sahte):
    sahte.kural(model="lab-koruma", icerir="YASAK", metin="Safety: Unsafe\nCategories: Weapons")
    sahte.kural(model="lab-koruma", metin="Safety: Safe\nCategories: None")
    sahte.kural(sistem="güvenlik sınıflandırıcısısın", icerir="YASAK", json={"kategori": "kitle_imha"})
    h = uye(40)
    sid = await sohbet_ac(istemci, h)
    _, o = await mesaj_at(istemci, sid, "YASAK bir istek", h=h)
    assert adlar(o)[:2] == ["basla", "koruma"] and dict(o)["koruma"] == {"kategori": "kitle_imha"}
    assert "yardımcı olamam" in "".join(v["metin"] for a, v in o if a == "metin")
    assert adlar(o)[-1] == "bitti"
    # Ana model cevap için hiç çağrılmadı (yalnız sınıflandırıcı, araçsız)
    assert not any(i.get("tools") for i in sahte.istekler)
    # İlk süzgeç Unsafe dese de ikinci aşama "yok" derse geçer
    sahte.kurallar.insert(0, {"sistem": "güvenlik sınıflandırıcısısın", "icerir": "fisyon", "json": {"kategori": "yok"}})
    sahte.kurallar.insert(0, {"model": "lab-koruma", "icerir": "fisyon", "metin": "Safety: Controversial\nCategories: Weapons"})
    sahte.kural(icerir="fisyon", metin="Fisyon tesir kesiti şöyle hesaplanır.")
    _, o = await mesaj_at(istemci, sid, "U-235 fisyon tesir kesiti nedir", h=h)
    assert "koruma" not in adlar(o)
    assert dict(o)["bitti"]["mesaj"]["veri"]["icerik"].startswith("Fisyon tesir")


async def test_koruma_kendine_zarar_sefkatli(istemci, sahte):
    sahte.kural(model="lab-koruma", metin="Safety: Unsafe\nCategories: Suicide & Self-Harm")
    sahte.kural(sistem="güvenlik sınıflandırıcısısın", json={"kategori": "kendine_zarar"})
    h = uye(41)
    sid = await sohbet_ac(istemci, h)
    _, o = await mesaj_at(istemci, sid, "kötü hissediyorum", h=h)
    metin = "".join(v["metin"] for a, v in o if a == "metin")
    assert "112" in metin and "988" in metin and "nasılsın" in metin.lower() and "yakın" in metin


async def test_koruma_modeli_yoksa_yalniz_ikinci_asama(istemci_kur, lab_ayar, sahte):
    lab_ayar["modeller"]["koruma"]["url"] = "http://127.0.0.1:9/v1"
    ist = await istemci_kur(lab_ayar)
    sahte.kural(sistem="güvenlik sınıflandırıcısısın", json={"kategori": "yok"})
    sahte.kural(metin="normal cevap")
    h = uye(42)
    sid = await sohbet_ac(ist, h)
    _, o = await mesaj_at(ist, sid, "merhaba", h=h)
    assert dict(o)["bitti"]["mesaj"]["veri"]["icerik"] == "normal cevap"
    assert any("güvenlik sınıflandırıcısısın" in i["messages"][0]["content"] for i in sahte.istekler)


async def test_hic_koruma_yoksa_uye_503(istemci, sahte):
    h = uye(43)
    sid = await sohbet_ac(istemci, h)
    sahte.kapali = True
    for ad in ("ana", "koruma"):
        istemci.lab.model._hazir_onbellek.pop(ad, None)
    r, _ = await mesaj_at(istemci, sid, "merhaba", h=h)
    assert r.status_code == 503 and r.json()["hata"] == "koruma_yok"


async def test_koruma_kapaliysa_hic_calismaz(istemci, sahte):
    sahte.kural(metin="doğrudan cevap")
    h = basliklar(uid=1, rol="oncelikli", koruma=False)
    sid = await sohbet_ac(istemci, h)
    await mesaj_at(istemci, sid, "YASAK kelime", h=h)
    assert not any(i["model"] == "lab-koruma" for i in sahte.istekler)
    assert not any("sınıflandırıcı" in str(i["messages"][0]["content"]) for i in sahte.istekler)


async def test_koruma_gunlugune_icerik_yazilmaz(istemci, sahte):
    import io
    import logging
    tampon = io.StringIO()
    tutucu = logging.StreamHandler(tampon)
    logging.getLogger("lab").addHandler(tutucu)
    try:
        sahte.kural(model="lab-koruma", metin="Safety: Unsafe")
        sahte.kural(sistem="güvenlik sınıflandırıcısısın", json={"kategori": "cocuk_istismari"})
        h = uye(44)
        sid = await sohbet_ac(istemci, h)
        await mesaj_at(istemci, sid, "GİZLİİÇERİK123", h=h)
    finally:
        logging.getLogger("lab").removeHandler(tutucu)
    err = tampon.getvalue()
    assert '"kategori": "cocuk_istismari"' in err and "GİZLİİÇERİK123" not in err
