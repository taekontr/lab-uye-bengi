"""Model istemcisi: düşünce ayırma, araç parçalarını birleştirme, düşünme bütçesi, bağlam sınırı öğrenme, öncelik desteği."""
from __future__ import annotations

from lab.model import DusunceAyirici, ModelHatasi, ModelIstemcisi, json_coz


def test_dusunce_ayirici_parcali_etiket():
    a = DusunceAyirici()
    cikti = []
    for p in ["önce <th", "ink>iç ses", "</thi", "nk>dış <", "b>ses"]:
        cikti += a.besle(p)
    cikti += a.bitir()
    dus = "".join(m for t, m in cikti if t == "dusunce")
    met = "".join(m for t, m in cikti if t == "metin")
    assert dus == "iç ses" and met == "önce dış <b>ses"


def test_json_coz():
    assert json_coz('```json\n{"a": 1}\n```') == {"a": 1}
    assert json_coz('Cevap: {"k": "x}y", "l": [1, {"m": 2}]} bitti') == {"k": "x}y", "l": [1, {"m": 2}]}


async def test_arac_parcalari_birlesir(lab_ayar, sahte):
    sahte.kural(arac=[{"ad": "topla", "girdi": {"a": 1, "b": 2}}, {"ad": "uzun", "girdi": {"x": "çok uzun bir argüman"}}])
    m = ModelIstemcisi(lab_ayar)
    son = [o async for o in m.akis([{"role": "user", "content": "x"}], araclar=[{"type": "function"}]) if o["tur"] == "son"][0]
    await m.kapat()
    assert [(c["ad"], c["arguments"]) for c in son["arac_cagrilari"]] == [
        ("topla", '{"a": 1, "b": 2}'), ("uzun", '{"x": "çok uzun bir argüman"}')]
    assert son["bitis"] == "tool_calls" and son["kullanim"]["girdi"] == 100


async def test_dusunme_butcesi(lab_ayar, sahte):
    sahte.kural(son_rol="user", icerir="[Laboratuvar notu] Düşünme bütçesi", metin="Kısa cevap.")
    sahte.kural(dusunce="d" * 4000, metin="bu gelmemeli")
    m = ModelIstemcisi(lab_ayar)
    olaylar = [o async for o in m.akis([{"role": "user", "content": "soru"}], dusunme=True, max_dusunce=100)]
    await m.kapat()
    metin = "".join(o["metin"] for o in olaylar if o["tur"] == "metin")
    assert metin == "Kısa cevap."
    assert sahte.istekler[1]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "<dusunce_notlari>" in sahte.istekler[1]["messages"][-1]["content"]


async def test_baglam_siniri_ogrenilir(lab_ayar, sahte):
    sahte.kural(hata=400, hata_mesaj="This model's maximum context length is 32768 tokens.", kez=1)
    m = ModelIstemcisi(lab_ayar)
    try:
        [o async for o in m.akis([{"role": "user", "content": "x"}])]
        raise AssertionError("hata bekleniyordu")
    except ModelHatasi as e:
        assert e.kod == "baglam_asimi"
    assert m.baglam_siniri(True) == 32768
    await m.kapat()


async def test_oncelik_desteklenmiyorsa_tekrar_dener(lab_ayar, sahte):
    sahte.kural(hata=400, hata_mesaj="priority scheduling is not enabled", kez=1)
    sahte.kural(metin="tamam")
    m = ModelIstemcisi(lab_ayar)
    assert await m.tamamla([{"role": "user", "content": "x"}]) == "tamam"
    assert "priority" in sahte.istekler[0] and "priority" not in sahte.istekler[1]
    await m.kapat()


async def test_gecici_hatada_yeniden_dener(lab_ayar, sahte):
    sahte.kural(hata=503, kez=2)
    sahte.kural(metin="sonunda")
    m = ModelIstemcisi(lab_ayar)
    assert await m.tamamla([{"role": "user", "content": "x"}]) == "sonunda"
    assert len(sahte.istekler) == 3
    await m.kapat()


async def test_ajan_baglam_asiminda_kucultup_dener(istemci, sahte):
    from testler.test_mesaj import mesaj_at, sohbet_ac
    sahte.kural(hata=400, hata_mesaj="maximum context length is 60000 tokens", kez=1)
    sahte.kural(metin="küçültülmüş bağlamla cevap")
    sid = await sohbet_ac(istemci)
    _, o = await mesaj_at(istemci, sid, "soru")
    assert dict(o)["bitti"]["mesaj"]["veri"]["icerik"] == "küçültülmüş bağlamla cevap"
    assert istemci.lab.model.baglam_siniri(True) == 60000
    assert sahte.istekler[1]["max_tokens"] <= 60000
