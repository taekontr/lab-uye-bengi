"""Dışa aktarma ZIP'i, önizleme, dosya yükleme, defter hücresi çalıştırma, araç kaydı."""
from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile

import pytest

from lab import tuval as tv
from testler.test_mesaj import mesaj_at, sohbet_ac
from testler.yardimci import BENGI, basliklar, sse_coz

H = basliklar()


async def test_disa_aktar_zip(istemci, sahte):
    sahte.kural(son_rol="user", arac=[{"ad": "topla", "girdi": {"a": 1, "b": 1}}])
    sahte.kural(son_rol="tool", metin="Sonuç $2$.")
    p = (await istemci.c.post("/api/projeler", json={"ad": "Kuantum Alan", "talimat": "Gauss birimleri"}, headers=H)).json()["proje"]
    await istemci.c.put(f"/api/projeler/{p['kimlik']}/notlar", json={"metin": "Not: renormalizasyon"}, headers=H)
    sid = await sohbet_ac(istemci, proje=p["kimlik"], baslik="Toplama")
    await mesaj_at(istemci, sid, "1+1?")
    d = istemci.lab.depo
    nb = tv.bos_defter()
    nb["cells"].append(tv.kod_hucresi("print(1)"))
    await d.tuval_kaydet(1, sid, "defter", "hesap", json.dumps(nb))
    await d.tuval_kaydet(1, sid, "ispat", "teorem", "theorem t : 1 + 1 = 2 := rfl")
    await d.tuval_kaydet(1, sid, "kod", "sim", "fn main(){}", "rust")
    await d.sonuc_ekle(1, p["kimlik"], sid, None, "Toplam", "1+1=2", "hesaplandi", "python")
    # Başka kullanıcının verisi ZIP'e girmez
    sid2 = await sohbet_ac(istemci, basliklar(uid=2), baslik="Yabancı")
    r = await istemci.c.get(f"/api/disa-aktar?proje={p['kimlik']}", headers=H)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    adlar = z.namelist()
    assert "Kuantum_Alan/PROJE.md" in adlar and "Kuantum_Alan/notlar.md" in adlar
    assert "Kuantum_Alan/sonuclar.md" in adlar and "Kuantum_Alan/sonuclar.tex" in adlar
    md = [a for a in adlar if a.startswith("Kuantum_Alan/sohbetler/")]
    assert len(md) == 1
    icerik = z.read(md[0]).decode()
    assert "1+1?" in icerik and "Sonuç $2$." in icerik and "Araç topla" in icerik
    uzantilar = sorted(a.rsplit(".", 1)[-1] for a in adlar if "/tuval/" in a)
    assert uzantilar == ["ipynb", "lean", "rs"]
    defter = json.loads(z.read([a for a in adlar if a.endswith(".ipynb")][0]))
    assert defter["nbformat"] == 4 and defter["cells"][0]["source"] == "print(1)"
    assert "1+1=2" in z.read("Kuantum_Alan/sonuclar.tex").decode()
    assert "Yabancı" not in str(adlar)
    # Projesiz tam dışa aktarma
    r = await istemci.c.get("/api/disa-aktar", headers=H)
    assert "BENIOKU.txt" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert (await istemci.c.get("/api/disa-aktar?proje=yok", headers=H)).status_code == 404


async def test_onizle(istemci, lab_ayar):
    from pathlib import Path
    v = Path(lab_ayar["vendor_dizini"]) / "three"
    v.mkdir(parents=True)
    (v / "three.module.js").write_text("export const X = 1;")
    sid = await sohbet_ac(istemci)
    oge = await istemci.lab.depo.tuval_kaydet(1, sid, "sahne", "küre", "scene.add(new THREE.Mesh());")
    r = await istemci.c.post(f"/api/onizle/{oge['kimlik']}/anahtar", headers=H)
    g = r.json()["g"]
    assert r.json()["url"].startswith(f"/api/onizle/{oge['kimlik']}?g=")
    r = await istemci.c.get(f"/api/onizle/{oge['kimlik']}", params={"g": g})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    c = r.headers["content-security-policy"]
    assert "default-src 'none'" in c and f"frame-ancestors {BENGI}" in c and "connect-src 'none'" in c
    assert "importmap" in r.text and "/api/vendor/three/three.module.js" in r.text and "scene.add" in r.text
    # Vendor dosyası servis edilir, dizin dışına çıkılamaz
    vr = await istemci.c.get("/api/vendor/three/three.module.js")
    assert vr.status_code == 200 and vr.headers["access-control-allow-origin"] == "*"
    assert (await istemci.c.get("/api/vendor/../../etc/passwd")).status_code == 404
    # Geçersiz ya da başka öğenin anahtarı
    assert (await istemci.c.get(f"/api/onizle/{oge['kimlik']}", params={"g": "bozuk"})).status_code == 403
    oge2 = await istemci.lab.depo.tuval_kaydet(1, sid, "grafik", "g", json.dumps({"data": [{"y": [1, 2]}]}))
    assert (await istemci.c.get(f"/api/onizle/{oge2['kimlik']}", params={"g": g})).status_code == 403
    # Başkası anahtar alamaz
    assert (await istemci.c.post(f"/api/onizle/{oge['kimlik']}/anahtar", headers=basliklar(uid=2))).status_code == 404
    # Kütüphane yoksa nazik uyarı
    g2 = (await istemci.c.post(f"/api/onizle/{oge2['kimlik']}/anahtar", headers=H)).json()["g"]
    r = await istemci.c.get(f"/api/onizle/{oge2['kimlik']}", params={"g": g2})
    assert r.status_code == 200 and "Plotly" in r.text and "henüz kurulu değil" in r.text


async def test_dosya_yukleme_ve_isleme(istemci_kur, lab_ayar):
    lab_ayar["sinirlar"]["dosya_mb"] = 0.001   # ~1 KB
    ist = await istemci_kur(lab_ayar)
    r = await ist.c.post("/api/dosyalar", files={"file": ("ölçüm verisi.csv", b"t,x\n0,1\n1,2\n", "text/csv")}, headers=H)
    assert r.status_code == 200, r.text
    d = r.json()["dosya"]
    assert d["veri"]["durum"] == "bekliyor" and d["veri"]["boyut"] == 12
    await asyncio.wait_for(ist.lab.dosya_kuyrugu._kuyruk.join(), 10)
    d = (await ist.c.get(f"/api/dosyalar/{d['kimlik']}", headers=H)).json()["dosya"]
    assert d["veri"]["durum"] == "hazir" and d["veri"]["kart"].startswith("KART:")
    assert (await ist.c.get(f"/api/dosyalar/{d['kimlik']}/ham", headers=H)).content == b"t,x\n0,1\n1,2\n"
    assert (await ist.c.get(f"/api/dosyalar/{d['kimlik']}/ham", headers=basliklar(uid=2))).status_code == 404
    # Sınırı aşan dosya
    r = await ist.c.post("/api/dosyalar", files={"file": ("büyük.bin", b"x" * 5000)}, headers=H)
    assert r.status_code == 413 and r.json()["hata"] == "buyuk"
    # Mesaja eklenen dosyanın kartı modele veri olarak gider
    sid = await sohbet_ac(ist)
    _, o = await mesaj_at(ist, sid, "bu veriyi yorumla", ekler=[d["kimlik"]])
    assert dict(o)["basla"]["kullanici_mesaj"]["veri"]["ekler"] == [d["kimlik"]]
    # Silme
    assert (await ist.c.delete(f"/api/dosyalar/{d['kimlik']}", headers=H)).json() == {"ok": True}
    assert (await ist.c.get(f"/api/dosyalar/{d['kimlik']}", headers=H)).status_code == 404


async def test_ek_dosya_karti_modele_gider(istemci, sahte):
    r = await istemci.c.post("/api/dosyalar", files={"file": ("makale.txt", b"Yang-Mills kutle araligi")}, headers=H)
    did = r.json()["dosya"]["kimlik"]
    await asyncio.wait_for(istemci.lab.dosya_kuyrugu._kuyruk.join(), 10)
    sid = await sohbet_ac(istemci)
    await mesaj_at(istemci, sid, "özetle", ekler=[did])
    ilk = sahte.istekler[0]["messages"]
    assert "Yang-Mills" in ilk[-1]["content"] and "<ekli_dosya" in ilk[-1]["content"]
    assert "<dosya_kartlari>" in ilk[0]["content"]       # dizin.ara ile ilgili kartlar sistem isteminde


async def test_arxiv_ucu(istemci):
    r = await istemci.c.post("/api/dosyalar/arxiv", json={"kimlik": "2401.01234"}, headers=H)
    did = r.json()["dosya"]["kimlik"]
    for _ in range(100):
        d = (await istemci.c.get(f"/api/dosyalar/{did}", headers=H)).json()["dosya"]
        if d["veri"]["durum"] == "hazir":
            break
        await asyncio.sleep(0.05)
    assert d["veri"]["durum"] == "hazir" and d["veri"]["ad"] == "arXiv 2401.01234" and d["veri"]["kaynak"] == "arxiv"


async def test_defter_hucresi_calistir(istemci):
    sid = await sohbet_ac(istemci)
    nb = tv.bos_defter()
    nb["cells"] += [{"cell_type": "markdown", "metadata": {}, "source": "# Başlık"}, tv.kod_hucresi("print('merhaba')")]
    oge = await istemci.lab.depo.tuval_kaydet(1, sid, "defter", "d", json.dumps(nb))
    r = await istemci.c.post(f"/api/tuval/{oge['kimlik']}/calistir", json={"hucre": 1}, headers=H)
    olaylar = sse_coz(r.text)
    assert [a for a, _ in olaylar] == ["arac", "arac_cikti", "tuval", "arac_bitti"]
    yeni = dict(olaylar)["tuval"]["oge"]
    hucre = json.loads(yeni["veri"]["icerik"])["cells"][1]
    assert hucre["execution_count"] == 1 and hucre["outputs"][0]["text"] == "merhaba\n"
    assert yeni["veri"]["surum"] == 2
    assert (await istemci.c.post(f"/api/tuval/{oge['kimlik']}/calistir", json={"hucre": 0}, headers=H)).status_code == 400
    r = await istemci.c.post(f"/api/tuval/{oge['kimlik']}/calistir", json={"kod": "1+1"}, headers=H)
    son = dict(sse_coz(r.text))["tuval"]["oge"]
    assert len(json.loads(son["veri"]["icerik"])["cells"]) == 3
    # İndirme biçimleri
    assert (await istemci.c.get(f"/api/tuval/{oge['kimlik']}/indir?bicim=ipynb", headers=H)).status_code == 200
    py = (await istemci.c.get(f"/api/tuval/{oge['kimlik']}/indir?bicim=py", headers=H)).text
    assert "print('merhaba')" in py and "1+1" in py
    md = (await istemci.c.get(f"/api/tuval/{oge['kimlik']}/indir?bicim=md", headers=H)).text
    assert "merhaba" in md


def test_arac_kaydi_cakisma_ve_hata(tmp_path, monkeypatch):
    import lab.araclar as paket
    from lab.araclar import AdCakismasi, topla
    d = tmp_path / "ekmodul"
    d.mkdir()
    (d / "zz_bir.py").write_text(
        "from lab.araclar.temel import Arac, AracSonucu\n"
        "async def f(b, g): return AracSonucu(metin='')\n"
        "ARACLAR = [Arac(ad='beceri_ac', baslik='x', aciklama='x', sema={}, calistir=f)]\n")
    (d / "zz_bozuk.py").write_text("import olmayan_paket_xyz\n")
    monkeypatch.setattr(paket, "__path__", list(paket.__path__) + [str(d)])
    with pytest.raises(AdCakismasi):
        topla(kati=True)
    araclar, hatalar = topla(kati=False)
    assert "beceri_ac" in araclar and araclar["beceri_ac"].baslik == "Beceri açılıyor"   # ilk gelen kalır
    assert "zz_bozuk" in hatalar and any("beceri_ac" in k for k in hatalar)
    for m in ("lab.araclar.zz_bir", "lab.araclar.zz_bozuk"):
        sys.modules.pop(m, None)


async def test_gunluge_icerik_yazilmaz(istemci, sahte):
    import logging
    tampon = io.StringIO()
    tutucu = logging.StreamHandler(tampon)
    logging.getLogger("lab").addHandler(tutucu)
    try:
        sahte.kural(son_rol="user", arac=[{"ad": "patla", "girdi": {"gizli": "PAROLA_ICERIK"}}])
        sahte.kural(son_rol="tool", metin="CEVAP_ICERIGI")
        sid = await sohbet_ac(istemci, baslik="BASLIK_ICERIGI")
        await mesaj_at(istemci, sid, "SORU_ICERIGI")
    finally:
        logging.getLogger("lab").removeHandler(tutucu)
    g = tampon.getvalue()
    assert '"arac": "patla"' in g
    for gizli in ("PAROLA_ICERIK", "CEVAP_ICERIGI", "SORU_ICERIGI", "BASLIK_ICERIGI", "kasıtlı patlama"):
        assert gizli not in g
