"""Çekirdek servis gerçek araçlarla (sahte model, yerel kum, sahte Lean REPL) açılır; /api/saglik araçları listeler
ve bir mesaj gerçek python aracını kumda çalıştırır."""
from __future__ import annotations

import sys
from pathlib import Path

from testler.yardimci import basliklar, sse_coz

REPL = [sys.executable, str(Path(__file__).with_name("sahte_repl.py"))]
BEKLENEN = {"python", "defter_oku", "lean", "ispat", "hakem", "arxiv_ara", "arxiv_getir", "literatur", "web_ara",
            "web_oku", "oeis", "zbmath", "dlmf", "dosya_ara", "dosya_kart", "dosya_bolum", "dosya_oku", "denklem_bul",
            "tuval_yaz", "sahne_3d", "grafik", "pdf_derle", "not_yaz", "sonuc_ekle", "beceri_ac", "alt_ajan",
            "sabitler", "birim", "cad"}


async def test_saglik_gercek_araclar_ve_mesaj(istemci_kur, lab_ayar, sahte):
    lab_ayar["kum"] = dict(lab_ayar["kum"], arka="yerel")
    lab_ayar["lean"] = {"arka": "yerel", "komut": REPL, "acilis_sn": 20}
    lab_ayar["beceri_dizini"] = str(Path(__file__).resolve().parents[3] / "beceriler")
    ist = await istemci_kur(lab_ayar, ek_override=None, araclar_override=None)
    r = await ist.c.get("/api/saglik")
    j = r.json()
    assert r.status_code == 200 and j["ok"], j
    assert BEKLENEN <= set(j["araclar"]), BEKLENEN - set(j["araclar"])
    assert j["dusen_araclar"] == [] and j["arac_hatalari"] == {} and j["modul_hatalari"] == {}, j
    assert j["saglik"]["kum"] == "tamam" and j["saglik"]["dizin"] == "tamam" and j["saglik"]["lean"].startswith("tamam")
    H = basliklar()
    r = await ist.c.get("/api/beceriler", headers=H)
    adlar = {b["ad"] for b in r.json()["beceriler"]}
    assert {"makine-tasarimi", "turetme-denetimi", "son-kontrol", "lean-ispati"} <= adlar
    # Uçtan uca: model python aracını çağırır, kum gerçekten hesaplar
    sahte.kural(son_rol="user", icerir="karekök", metin="Hesaplıyorum. ",
                arac=[{"ad": "python", "girdi": {"kod": "import math\nprint(math.sqrt(2))"}}])
    sahte.kural(son_rol="tool", metin="Sonuç 1.41421356.")
    sid = (await ist.c.post("/api/sohbetler", json={}, headers=H)).json()["sohbet"]["kimlik"]
    r = await ist.c.post(f"/api/sohbetler/{sid}/mesaj", json={"icerik": "2'nin karekökü?", "effort": "normal"}, headers=H)
    olaylar = sse_coz(r.text)
    bitti = [v for a, v in olaylar if a == "arac_bitti"]
    assert bitti and bitti[0]["durum"] == "tamam" and bitti[0]["rozet"] == "hesaplandi", olaylar
    assert any(a == "arac_cikti" and "1.41421356" in v["parca"] for a, v in olaylar)
    assert any(a == "tuval" and v["oge"]["veri"]["tur"] == "defter" for a, v in olaylar)
    await ist.lab.ek["kum"].hepsini_kapat()
