"""Bengi köprüsü: esitle, geri_yukle, nabız komutları, bekleyen dosyalar, kapanış (sahte Bengi, HMAC doğrulamalı)."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from lab.esitleme import KopruHatasi
from testler.sahte_bengi import SahteBengi
from testler.test_mesaj import mesaj_at, sohbet_ac
from testler.yardimci import SIR, basliklar

H = basliklar()


@pytest.fixture
def bengi():
    return SahteBengi(SIR)


@pytest.fixture
def kopru_ayar(lab_ayar):
    lab_ayar["esitleme"] = {"acik": False}   # döngüler kapalı; eylemler elle çağrılır
    return lab_ayar


async def kur(istemci_kur, ayar, bengi):
    return await istemci_kur(ayar, kopru_transport=httpx.ASGITransport(app=bengi.app))


async def test_esitle_ve_geri_yukle(istemci_kur, kopru_ayar, bengi, sahte, tmp_path):
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    sahte.kural(metin="Cevap burada.")
    p = (await ist.c.post("/api/projeler", json={"ad": "Kozmoloji"}, headers=H)).json()["proje"]
    sid = await sohbet_ac(ist, proje=p["kimlik"])
    await mesaj_at(ist, sid, "Hubble sabiti?")
    await asyncio.sleep(0.3)   # başlık üretimi arka planda biter
    n = await ist.lab.esitleyici.esitle()
    assert n >= 4 and ist.lab.depo and await ist.lab.depo.bekleyen_sayisi() == 0
    turler = sorted({k["tur"] for k in bengi.kayitlar.values()})
    assert turler == ["mesaj", "proje", "sohbet"]
    assert all(k["kaynak"] == "gpu" and k["user_id"] == 1 for k in bengi.kayitlar.values())
    assert await ist.lab.esitleyici.esitle() == 0       # ikinci kez gönderilecek bir şey yok
    # Bir değişiklik → yalnız o gider
    await ist.c.patch(f"/api/sohbetler/{sid}", json={"baslik": "Yeni başlık"}, headers=H)
    assert await ist.lab.esitleyici.esitle() == 1

    # Sunucu yeniden kuruldu: boş veritabanı, geçmiş Bengi'den gelir
    ayar2 = dict(kopru_ayar, veri=str(tmp_path / "yeni_sunucu"))
    ist2 = await kur(istemci_kur, ayar2, bengi)
    assert await ist2.lab.depo.bos_mu()
    n = await ist2.lab.esitleyici.geri_yukle("hepsi")
    assert n == len(bengi.kayitlar)
    g = (await ist2.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert g["sohbet"]["veri"]["baslik"] == "Yeni başlık"
    assert [m["veri"]["icerik"] for m in g["mesajlar"]] == ["Hubble sabiti?", "Cevap burada."]
    # Geri yüklenenler yeniden Bengi'ye gönderilmez
    assert await ist2.lab.esitleyici.esitle() == 0
    # Arama indeksi de geri gelir
    assert (await ist2.c.get("/api/ara?q=Hubble", headers=H)).json()["sohbetler"]


async def test_bengi_yedek_mesajlarini_ceker(istemci_kur, kopru_ayar, bengi):
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    sid = await sohbet_ac(ist)
    await ist.lab.esitleyici.esitle()
    await ist.lab.esitleyici.geri_yukle("hepsi")
    # GPU kapalıyken Bengi'de yedek modelle yazılmış iki mesaj
    for i, (rol, icerik) in enumerate((("kullanici", "GPU kapalıyken sordum"), ("asistan", "Yedek cevap"))):
        kimlik = f"bengi{i:028d}"
        bengi.kayitlar[kimlik] = {"tur": "mesaj", "kimlik": kimlik, "ust": sid, "user_id": 1, "silindi": False,
                                  "guncelleme": f"2099-01-01T00:00:0{i}.000Z", "kaynak": "bengi",
                                  "veri": {"rol": rol, "icerik": icerik, "sira": 10 + i, "durum": "tamam"}}
    # Başka kullanıcının sohbetine sızmaya çalışan kayıt (aynı kimlikle) yazılmaz
    bengi.kayitlar[sid + "x"] = {"tur": "sohbet", "kimlik": sid, "ust": None, "user_id": 99, "silindi": False,
                                 "guncelleme": "2099-01-01T00:00:09.000Z", "kaynak": "bengi", "veri": {"baslik": "ele geçir"}}
    n = await ist.lab.esitleyici.bengi_cek()
    assert n == 2
    g = (await ist.c.get(f"/api/sohbetler/{sid}", headers=H)).json()
    assert [m["veri"]["icerik"] for m in g["mesajlar"]] == ["GPU kapalıyken sordum", "Yedek cevap"]
    assert g["sohbet"]["veri"]["baslik"] != "ele geçir"
    assert await ist.lab.esitleyici.bengi_cek() == 0     # imleç ilerledi


async def test_buyuk_esitleme_parcalara_bolunur(istemci_kur, kopru_ayar, bengi):
    kopru_ayar["esitleme"]["parca_bayt"] = 60_000
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    sid = await sohbet_ac(ist)
    for i in range(30):
        await ist.lab.depo.mesaj_ekle(1, sid, {"rol": "kullanici", "icerik": f"{i} " + "ç" * 5000})
    # Tek başına sınırı aşan bir Tuval öğesi (sürümlerle) küçültülerek gider
    for i in range(5):
        await ist.lab.depo.tuval_kaydet(1, sid, "kod", "büyük.py", "x" * 20_000 + str(i),
                                        kimlik=(None if i == 0 else oge["kimlik"]))
        oge = (await ist.lab.depo.tuvaller(1, sid))[0]
    n = await ist.lab.esitleyici.esitle(son=True)
    assert n == 30 + 1 + 1
    assert len(bengi.esitle_cagrilari) > 3
    assert max(bengi.govde_boyutlari) <= 60_000
    assert bengi.esitle_cagrilari[-1]["son"] is True and all(not c["son"] for c in bengi.esitle_cagrilari[:-1])
    tuval = [k for k in bengi.kayitlar.values() if k["tur"] == "tuval"][0]
    assert tuval["veri"]["icerik"].endswith("4") or tuval["veri"].get("esitleme_kirpildi")


async def test_imza_yanlissa_veri_kaybolmaz(istemci_kur, kopru_ayar, bengi):
    bengi.sir = "b" * 64
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    await sohbet_ac(ist)
    with pytest.raises(KopruHatasi):
        await ist.lab.esitleyici.esitle()
    assert await ist.lab.depo.bekleyen_sayisi() == 1
    bengi.sir = SIR
    assert await ist.lab.esitleyici.esitle() == 1
    assert await ist.lab.depo.bekleyen_sayisi() == 0


async def test_nabiz_ve_komutlar(istemci_kur, kopru_ayar, bengi, sahte):
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    sid = await sohbet_ac(ist)
    sahte.kural(metin="gizli cevap içeriği")
    await mesaj_at(ist, sid, "GİZLİ SORU")
    bengi.komutlar = ["esitle"]
    komutlar = await ist.lab.esitleyici.nabiz()
    assert komutlar == ["esitle"] and ist.lab.esitleyici._simdi_esitle.is_set()
    durum = bengi.nabizlar[-1]
    assert set(durum) >= {"model", "gpu", "ram", "kum", "gece", "kullanici", "acik_sn", "surum", "saglik"}
    assert durum["model"]["hazir"] is True and durum["kullanici"]["bugun_mesaj"] == 1
    assert "GİZLİ" not in str(durum) and "gizli cevap" not in str(durum)
    assert ist.lab.sira.es_zamanli == 3                  # Bengi ayarından
    # kapat komutu: kapanış akışı (gece durdur, son eşitleme, bildir)
    bengi.komutlar = ["kapat"]
    await ist.lab.esitleyici.nabiz()
    for _ in range(100):
        if ist.lab.kapanis_bitti:
            break
        await asyncio.sleep(0.05)
    assert bengi.kapanis == ["basladi", "tamam"]
    assert await ist.lab.depo.bekleyen_sayisi() == 0
    r, _ = await mesaj_at(ist, sid, "kapanınca")
    assert r.status_code == 503


async def test_bekleyen_dosyalar(istemci_kur, kopru_ayar, bengi):
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    p = (await ist.c.post("/api/projeler", json={"ad": "P"}, headers=H)).json()["proje"]
    bengi.dosya_ekle(7, 1, "notlar.txt", b"Schrodinger denklemi notlari", proje=p["kimlik"])
    bengi.dosya_ekle(8, 1, "2401.01234", b"", tur="arxiv")
    n = await ist.lab.esitleyici.bekleyen_dosyalar()
    assert n == 2 and sorted(bengi.alindi) == [7, 8]
    await asyncio.wait_for(ist.lab.dosya_kuyrugu._kuyruk.join(), 10)
    dosyalar = (await ist.c.get("/api/dosyalar", headers=H)).json()["dosyalar"]
    ada_gore = {d["veri"]["ad"]: d for d in dosyalar}
    assert ada_gore["notlar.txt"]["veri"]["durum"] == "hazir" and ada_gore["notlar.txt"]["ust"] == p["kimlik"]
    assert "Schrodinger" in ada_gore["notlar.txt"]["veri"]["kart"]
    assert ada_gore["arXiv 2401.01234"]["veri"]["kaynak"] == "arxiv"
    ham = await ist.c.get(f"/api/dosyalar/{ada_gore['notlar.txt']['kimlik']}/ham", headers=H)
    assert ham.content == b"Schrodinger denklemi notlari"
    # Tekrar sorulursa yeniden indirilmez
    assert await ist.lab.esitleyici.bekleyen_dosyalar() == 0
    # Başka kullanıcı göremez
    assert (await ist.c.get("/api/dosyalar", headers=basliklar(uid=2))).json()["dosyalar"] == []


async def test_bozuk_sha_reddedilir(istemci_kur, kopru_ayar, bengi):
    ist = await kur(istemci_kur, kopru_ayar, bengi)
    bengi.dosya_ekle(9, 1, "a.txt", b"asil")
    bengi.dosyalar[9] = (dict(bengi.dosyalar[9][0], sha256="0" * 64), b"asil")
    assert await ist.lab.esitleyici.bekleyen_dosyalar() == 0
    assert bengi.alindi == []
    assert (await ist.c.get("/api/dosyalar", headers=H)).json()["dosyalar"] == []


async def test_acilista_geri_yukleme_ve_dongu(istemci_kur, lab_ayar, bengi):
    lab_ayar["esitleme"] = {"acik": True, "aralik_sn": 0.2, "nabiz_sn": 0.2, "cek_sn": 0.2, "dosya_sn": 0.2}
    bengi.kayitlar["p" * 32] = {"tur": "proje", "kimlik": "p" * 32, "ust": None, "user_id": 1, "silindi": False,
                                "guncelleme": "2026-12-01T00:00:00.000Z", "kaynak": "gpu", "veri": {"ad": "Eski proje"}}
    ist = await kur(istemci_kur, lab_ayar, bengi)
    for _ in range(100):
        if ist.lab.esitleyici.geri_yuklendi and bengi.nabizlar:
            break
        await asyncio.sleep(0.05)
    assert [p["veri"]["ad"] for p in (await ist.c.get("/api/projeler", headers=H)).json()["projeler"]] == ["Eski proje"]
    await ist.c.post("/api/projeler", json={"ad": "Yeni"}, headers=H)
    bengi.komutlar = ["esitle"]
    for _ in range(100):
        if any(k["veri"].get("ad") == "Yeni" for k in bengi.kayitlar.values()):
            break
        await asyncio.sleep(0.05)
    assert any(k["veri"].get("ad") == "Yeni" for k in bengi.kayitlar.values())
