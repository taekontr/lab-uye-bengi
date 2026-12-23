"""Anahtar doğrulama, depo yalıtımı, yönetim uçları, CORS, sağlık."""
from __future__ import annotations

import time

import pytest

from lab.anahtar import AnahtarHatasi, b64url, dogrula, goruntu_anahtari, goruntu_dogrula, olustur
from lab.depo import Depo
from testler.yardimci import BENGI, SIR, anahtar, basliklar


def test_anahtar_gecerli():
    k = dogrula(anahtar(uid=12, rol="oncelikli", koruma=False, gece=True), SIR)
    assert (k.id, k.rol, k.koruma, k.gece, k.gunluk) == (12, "oncelikli", False, True, 0)
    assert k.sinirsiz_mi


def test_anahtar_php_ile_ayni_bicim():
    # PHP: b64url(json) . "." . b64url(hash_hmac('sha256', json, LAB_SIR, true))
    import hashlib
    import hmac
    j = b'{"u":5,"k":"a","ad":"A","rol":"uye","koruma":false,"gunluk":50,"gece":true,"exp":%d,"n":"r"}' % (int(time.time()) + 60)
    a = b64url(j) + "." + b64url(hmac.new(SIR.encode(), j, hashlib.sha256).digest())
    k = dogrula(a, SIR)
    assert k.rol == "uye" and k.koruma is True and k.gece is False and k.gunluk == 50  # uye: koruma hep açık, gece yok


@pytest.mark.parametrize("bozuk", [
    "", "abc", "a.b.c", anahtar(sir="b" * 64), anahtar(exp=int(time.time()) - 1),
    olustur({"u": 1, "rol": "tanri", "exp": int(time.time()) + 60}, SIR),
    olustur({"u": 0, "rol": "uye", "exp": int(time.time()) + 60}, SIR),
    olustur({"u": 1, "rol": "uye"}, SIR),
])
def test_anahtar_gecersiz(bozuk):
    with pytest.raises(AnahtarHatasi):
        dogrula(bozuk, SIR)


def test_anahtar_imza_degisirse_reddedilir():
    a = anahtar()
    govde, imza = a.split(".")
    with pytest.raises(AnahtarHatasi):
        dogrula(govde[:-2] + ("A" if govde[-2] != "A" else "B") + govde[-1] + "." + imza, SIR)


def test_goruntu_anahtari():
    g = goruntu_anahtari(SIR, 3, "t1")
    assert goruntu_dogrula(SIR, g, "t1") == 3
    with pytest.raises(AnahtarHatasi):
        goruntu_dogrula(SIR, g, "t2")
    with pytest.raises(AnahtarHatasi):
        goruntu_dogrula(SIR, anahtar(), "t1")  # oturum anahtarı görüntü anahtarı yerine geçmez


async def test_401(istemci):
    r = await istemci.c.get("/api/projeler")
    assert r.status_code == 401 and r.json()["hata"] == "anahtar"
    r = await istemci.c.get("/api/projeler", headers={"Authorization": "Bearer bozuk.anahtar"})
    assert r.status_code == 401 and "mesaj" in r.json()


async def test_depo_yalitim(istemci):
    A = basliklar(uid=1)
    B = basliklar(uid=2, rol="sinirsiz")
    Y = basliklar(uid=3, rol="yonetici")
    p = (await istemci.c.post("/api/projeler", json={"ad": "Kuantum", "talimat": "gizli talimat"}, headers=A)).json()["proje"]
    s = (await istemci.c.post("/api/sohbetler", json={"proje": p["kimlik"], "baslik": "A'nın sohbeti"}, headers=A)).json()["sohbet"]
    await istemci.c.put(f"/api/projeler/{p['kimlik']}/notlar", json={"metin": "A notu"}, headers=A)
    for h in (B, Y):
        assert (await istemci.c.get(f"/api/sohbetler/{s['kimlik']}", headers=h)).status_code == 404
        assert (await istemci.c.get(f"/api/projeler/{p['kimlik']}/notlar", headers=h)).status_code == 404
        assert (await istemci.c.get(f"/api/projeler/{p['kimlik']}/sonuclar", headers=h)).status_code == 404
        assert (await istemci.c.patch(f"/api/sohbetler/{s['kimlik']}", json={"baslik": "x"}, headers=h)).status_code == 404
        assert (await istemci.c.delete(f"/api/sohbetler/{s['kimlik']}", headers=h)).status_code == 404
        assert (await istemci.c.post(f"/api/sohbetler/{s['kimlik']}/mesaj", json={"icerik": "x"}, headers=h)).status_code == 404
        assert (await istemci.c.put(f"/api/projeler/{p['kimlik']}/notlar", json={"metin": "x"}, headers=h)).status_code == 404
        assert (await istemci.c.get("/api/sohbetler", headers=h)).json()["sohbetler"] == []
        assert (await istemci.c.get("/api/projeler", headers=h)).json()["projeler"] == []
        assert (await istemci.c.get("/api/ara?q=sohbeti", headers=h)).json()["sohbetler"] == []
        # Başkasının projesine sohbet açamaz
        assert (await istemci.c.post("/api/sohbetler", json={"proje": p["kimlik"]}, headers=h)).status_code == 404
    assert (await istemci.c.get(f"/api/projeler/{p['kimlik']}/notlar", headers=A)).json()["metin"] == "A notu"
    assert len((await istemci.c.get("/api/ara?q=sohbeti", headers=A)).json()["sohbetler"]) == 1
    # Depo düzeyinde de başkasının kaydının üstüne yazılamaz
    from lab.depo import YetkiHatasi
    with pytest.raises(YetkiHatasi):
        await istemci.lab.depo.mesaj_ekle(2, s["kimlik"], {"rol": "kullanici", "icerik": "sızma"})


async def test_yonetim_yalniz_sayilar(istemci):
    A = basliklar(uid=1)
    await istemci.c.post("/api/sohbetler", json={"baslik": "Çok gizli başlık"}, headers=A)
    assert (await istemci.c.get("/api/yonetim/durum", headers=A)).status_code == 403
    assert (await istemci.c.post("/api/yonetim/kapat", headers=basliklar(uid=2, rol="sinirsiz"))).status_code == 403
    r = await istemci.c.get("/api/yonetim/durum", headers=basliklar(uid=9, rol="yonetici"))
    assert r.status_code == 200
    assert "Çok gizli" not in r.text
    assert r.json()["sayilar"]["kayitlar"]["sohbet"] == 1


async def test_durum(istemci):
    r = (await istemci.c.get("/api/durum", headers=basliklar(uid=4, rol="uye", gunluk=50, koruma=True))).json()
    assert r["rol"] == "uye" and r["kalan_mesaj"] == 50 and r["koruma"] is True and r["model"]["hazir"] is True
    r = (await istemci.c.get("/api/durum", headers=basliklar())).json()
    assert r["kalan_mesaj"] is None


async def test_cors(istemci):
    r = await istemci.c.options("/api/projeler", headers={"Origin": BENGI, "Access-Control-Request-Method": "POST",
                                                          "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.headers.get("access-control-allow-origin") == BENGI
    r = await istemci.c.options("/api/projeler", headers={"Origin": "https://kotu.example", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") is None
    r = await istemci.c.get("/api/projeler", headers={"Origin": BENGI, **basliklar()})
    assert r.headers.get("access-control-allow-origin") == BENGI


async def test_saglik_ve_eksik_moduller(istemci):
    r = (await istemci.c.get("/api/saglik")).json()
    assert r["ok"] is True
    assert r["saglik"]["lean"].startswith("hata") and r["saglik"]["kum"] == "tamam"
    assert "anahtar" not in r and "sohbet" not in str(r)
    # Uzaktan (Caddy arkası) yalnız kısa cevap
    r = (await istemci.c.get("/api/saglik", headers={"X-Forwarded-For": "1.2.3.4"})).json()
    assert set(r) == {"ok", "surum"}


async def test_gercek_moduller_yoksa_araclar_duser(istemci_kur, lab_ayar):
    from lab.araclar.temel import Arac, AracSonucu

    async def f(b, g):
        return AracSonucu(metin="")
    araclar = {ad: Arac(ad=ad, baslik=ad, aciklama=ad, sema={}, calistir=f) for ad in ("python", "lean", "dosya_ara", "web_ara")}
    ist = await istemci_kur(lab_ayar, ek_override={"kum": None, "lean": None, "dizin": None}, araclar_override=araclar)
    r = (await ist.c.get("/api/saglik")).json()
    assert r["araclar"] == ["web_ara"]
    assert sorted(r["dusen_araclar"]) == ["dosya_ara", "lean", "python"]


async def test_gercek_modul_yukleme_hatasi_servisi_dusurmez(istemci_kur, lab_ayar):
    # ek_override vermeden: lab.kum / lab.lean / lab.dosya_hatti gerçek modülleri denenir (yoksa ya da hata verirse düşer)
    from lab.ana import uygulama_olustur
    import httpx
    app = uygulama_olustur(lab_ayar)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as c:
            r = (await c.get("/api/saglik")).json()
            assert "kum" in r["saglik"] and "dizin" in r["saglik"]
            assert (await c.get("/api/durum", headers=basliklar())).status_code == 200


async def test_depo_guncelleme_kesin_artar(tmp_path):
    d = Depo(tmp_path)
    p = await d.proje_olustur(1, "P")
    zamanlar = [p["guncelleme"]]
    for i in range(20):
        zamanlar.append((await d.proje_guncelle(1, p["kimlik"], {"ad": f"P{i}"}))["guncelleme"])
    assert zamanlar == sorted(zamanlar) and len(set(zamanlar)) == len(zamanlar)
    d.kapat()


async def test_depo_tuval_surumleri(istemci):
    A = basliklar()
    s = (await istemci.c.post("/api/sohbetler", json={}, headers=A)).json()["sohbet"]
    oge = await istemci.lab.depo.tuval_kaydet(1, s["kimlik"], "kod", "a.py", "print(1)", "python")
    r = await istemci.c.put(f"/api/tuval/{oge['kimlik']}", json={"icerik": "print(2)"}, headers=A)
    assert r.json()["oge"]["veri"]["surum"] == 2
    eski = (await istemci.c.get(f"/api/tuval/{oge['kimlik']}?surum=1", headers=A)).json()["oge"]
    assert eski["veri"]["icerik"] == "print(1)"
    assert (await istemci.c.get(f"/api/tuval/{oge['kimlik']}", headers=basliklar(uid=2))).status_code == 404
    for i in range(25):
        await istemci.lab.depo.tuval_kaydet(1, s["kimlik"], "kod", "a.py", f"print({i})", kimlik=oge["kimlik"])
    son = await istemci.lab.depo.tuval_getir(1, oge["kimlik"])
    assert len(son["veri"]["surumler"]) == 20 and son["veri"]["surum"] == 27
    # İndirme
    r = await istemci.c.get(f"/api/tuval/{oge['kimlik']}/indir?bicim=py", headers=A)
    assert r.status_code == 200 and r.text == "print(24)" and "attachment" in r.headers["content-disposition"]
    assert (await istemci.c.get(f"/api/tuval/{oge['kimlik']}/indir?bicim=lean", headers=A)).status_code == 415
