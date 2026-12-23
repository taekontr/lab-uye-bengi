"""Gece modu: plan → adımlar → durma kuralı → hakem → sabah raporu; onay; yetki; yeniden başlatmada devam."""
from __future__ import annotations

import asyncio

from testler.yardimci import basliklar

H = basliklar(uid=1, rol="oncelikli", gece=True)


def senaryo(sahte):
    sahte.kural(sistem="alt göreve böl", json={"alt_gorevler": [
        {"baslik": "Integrali hesapla", "gorev": "INTEGRAL görevi", "bagimli": []},
        {"baslik": "Patlayan adım", "gorev": "PATLA görevi", "bagimli": [0]}]})
    sahte.kural(sistem="titiz bir hakemsin", json={"dogrulandi": True, "not": "Araçla doğrulandı."})
    sahte.kural(sistem="sabah raporunu", metin="Gece özeti: integral bulundu, ikinci adım takıldı.")
    sahte.kural(icerir="ŞİMDİKİ ALT GÖREV (1/2)", son_rol="user", arac=[{"ad": "topla", "girdi": {"a": 1, "b": 2}}])
    sahte.kural(icerir="ŞİMDİKİ ALT GÖREV (1/2)", son_rol="tool", metin="Integral = 3 (hesaplandı).")
    sahte.kural(icerir="ŞİMDİKİ ALT GÖREV (2/2)", arac_var=True, arac=[{"ad": "patla", "girdi": {}}])
    sahte.kural(icerir="ŞİMDİKİ ALT GÖREV (2/2)", metin="Takıldım.")


async def bekle(ist, gid, durumlar, sure=20):
    for _ in range(int(sure / 0.05)):
        g = [x for x in (await ist.c.get("/api/gece", headers=H)).json()["gorevler"] if x["kimlik"] == gid][0]
        if g["veri"]["durum"] in durumlar:
            return g
        await asyncio.sleep(0.05)
    raise AssertionError(f"gece görevi {durumlar} durumuna gelmedi: {g['veri']['durum']}")


async def test_gece_akisi(istemci, sahte):
    senaryo(sahte)
    p = (await istemci.c.post("/api/projeler", json={"ad": "Gece projesi"}, headers=H)).json()["proje"]
    r = await istemci.c.post("/api/gece", json={"proje": p["kimlik"], "hedef": "İntegrali bul ve doğrula",
                                                "bitti_olcutu": "Sonuç defterinde değer", "uyanma": "2099-01-01T08:00"},
                             headers=H)
    assert r.status_code == 200, r.text
    gid = r.json()["gorev"]["kimlik"]
    assert "kullanici" not in r.json()["gorev"]["veri"]
    g = await bekle(istemci, gid, ("bitti",))
    v = g["veri"]
    assert [x["baslik"] for x in v["plan"]] == ["Integrali hesapla", "Patlayan adım"]
    assert v["plan"][0]["durum"] == "tamam"                      # topla 'hesaplandi' + hakem doğruladı
    assert v["plan"][1]["durum"] == "takildi" and "3 kez" in v["plan"][1]["neden"]
    assert "Gece raporu" in v["rapor"] and "Gece özeti" in v["rapor"] and "Takıldı" in v["rapor"]
    assert v["adim_sayisi"] >= 4 and len(v["adimlar"]) == v["adim_sayisi"]
    # Rapor sohbetin başında tek sistem kartı
    s = (await istemci.c.get(f"/api/sohbetler/{v['sohbet']}", headers=H)).json()
    ilk = s["mesajlar"][0]["veri"]
    assert ilk["rol"] == "sistem" and ilk["kart"] == "gece_raporu" and ilk["sira"] == 0
    assert sum(1 for m in s["mesajlar"] if m["veri"].get("kart") == "gece_raporu") == 1
    assert len(s["mesajlar"]) == 3
    # Gece isteklerinin önceliği düşük (canlı her zaman önce)
    gece_istekleri = [i for i in sahte.istekler if "GECE MODUNDASIN" in str(i["messages"][0]["content"])]
    assert gece_istekleri and all(i["priority"] == 50 for i in gece_istekleri)
    # Durum dosyası yazıldı
    assert (istemci.lab.gece.dizin / f"{gid}.json").exists()


async def test_gece_onay_ve_durdur(istemci, sahte):
    sahte.kural(sistem="alt göreve böl", json={"alt_gorevler": [{"baslik": "Uzun iş", "gorev": "YAVAS görevi"}]})
    sahte.kural(icerir="YAVAS", metin="z" * 2000, gecikme=0.02)
    r = await istemci.c.post("/api/gece", json={"hedef": "uzun iş", "onay": True}, headers=H)
    gid = r.json()["gorev"]["kimlik"]
    g = await bekle(istemci, gid, ("onay_bekliyor",))
    assert g["veri"]["plan"][0]["durum"] == "bekliyor"
    await istemci.c.post(f"/api/gece/{gid}/onayla", headers=H)
    await bekle(istemci, gid, ("calisiyor",))
    await asyncio.sleep(0.3)
    r = await istemci.c.post(f"/api/gece/{gid}/durdur", headers=H)
    assert r.json()["gorev"]["veri"]["durum"] == "durdu"
    assert r.json()["gorev"]["veri"]["rapor"]
    assert (await istemci.c.post(f"/api/gece/{gid}/durdur", headers=basliklar(uid=2, gece=True))).status_code == 404


async def test_gece_yetki(istemci):
    r = await istemci.c.post("/api/gece", json={"hedef": "x"}, headers=basliklar(uid=5, rol="uye", gece=True, koruma=True))
    assert r.status_code == 403
    r = await istemci.c.post("/api/gece", json={"hedef": "x"}, headers=basliklar(uid=5, rol="sinirsiz", gece=False))
    assert r.status_code == 403
    r = await istemci.c.post("/api/gece", json={"hedef": ""}, headers=H)
    assert r.status_code == 400


async def test_gece_uyanma_saati_durdurur(istemci, sahte):
    from datetime import datetime, timedelta, timezone
    sahte.kural(sistem="alt göreve böl", json={"alt_gorevler": [{"baslik": "Sonsuz", "gorev": "SONSUZ görevi"}]})
    sahte.kural(icerir="SONSUZ", arac_var=True, arac=[{"ad": "yavas", "girdi": {}}])
    uyanma = (datetime.now(timezone.utc) + timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    gid = (await istemci.c.post("/api/gece", json={"hedef": "sonsuz", "uyanma": uyanma}, headers=H)).json()["gorev"]["kimlik"]
    g = await bekle(istemci, gid, ("bitti", "durdu"), sure=30)
    assert "Uyanma saati" in g["veri"]["rapor"]


async def test_gece_yeniden_baslayinca_devam(istemci_kur, lab_ayar, sahte):
    senaryo(sahte)
    ist = await istemci_kur(lab_ayar)
    # Yarıda kalmış bir görev kaydı: ilk alt görev bitmiş, ikinci "calisiyor" (servis çökmüş)
    s = await ist.lab.depo.sohbet_olustur(1, None, "Gece: devam")
    veri = {"proje": None, "hedef": "devam testi", "sinirlar": {}, "bitti_olcutu": "", "durma": {"ayni_hata": 3, "sonucsuz_dk": 45},
            "uyanma": None, "durum": "calisiyor", "onay_gerek": False, "rapor": None, "adimlar": [], "sohbet": s["kimlik"],
            "baslangic": "2026-12-23T00:00:00.000Z", "kullanim": {"girdi": 0, "cikti": 0, "dusunce": 0}, "adim_sayisi": 0,
            "kullanici": {"id": 1, "rol": "oncelikli", "ad": "B"},
            "plan": [{"no": 0, "baslik": "Bitti", "gorev": "x", "bagimli": [], "durum": "tamam"},
                     {"no": 1, "baslik": "Yarım", "gorev": "PATLA görevi", "bagimli": [0], "durum": "calisiyor"}]}
    g = await ist.lab.depo.gece_kaydet(1, None, veri)
    assert await ist.lab.gece.devam_et() == 1
    for _ in range(400):
        g2 = await ist.lab.depo.gece_getir(1, g["kimlik"])
        if g2["veri"]["durum"] == "bitti":
            break
        await asyncio.sleep(0.05)
    assert g2["veri"]["durum"] == "bitti"
    assert g2["veri"]["plan"][0]["durum"] == "tamam" and g2["veri"]["plan"][1]["durum"] == "takildi"
    assert g2["veri"]["plan"][1]["yeniden"] == 1
