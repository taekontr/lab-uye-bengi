"""Kurulum betiklerinin GPU'suz testleri.  Çalıştır:  python3 -m pytest -q laboratuvar/sunucu/kurulum/testler"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import pytest

KURULUM = Path(__file__).resolve().parent.parent
SUNUCU = KURULUM.parent
TESTLER = KURULUM / "testler"
SIR = "0123456789abcdef" * 4
sys.path.insert(0, str(KURULUM))


def bos_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def bekle_port(port: int, sure: float = 10) -> None:
    bas = time.time()
    while time.time() - bas < sure:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("sunucu açılmadı")


@pytest.fixture
def bengi(tmp_path):
    port = bos_port()
    olay = tmp_path / "olaylar.jsonl"
    p = subprocess.Popen([sys.executable, str(TESTLER / "sahte_bengi.py"), str(port), SIR, str(olay)])
    bekle_port(port)
    yield {"kok": f"http://127.0.0.1:{port}", "olay": olay}
    p.terminate()


@pytest.fixture
def hf():
    port = bos_port()
    p = subprocess.Popen([sys.executable, str(TESTLER / "sahte_hf.py"), str(port)])
    bekle_port(port)
    yield f"http://127.0.0.1:{port}"
    p.terminate()


@pytest.fixture
def kok(tmp_path, bengi):
    k = tmp_path / "bengi-lab"
    (k / "durum").mkdir(parents=True)
    (k / "ayar.json").write_text(json.dumps({"bengi": {"kok": bengi["kok"], "sir": SIR},
                                             "modeller": {"ana": {"baglam": 131072, "baglam_oncelikli": 262144}}}))
    return k


def ortam(kok: Path, **ek) -> dict:
    e = dict(os.environ)
    e.pop("HF_TOKEN", None)
    e.update({"BENGI_LAB_KOK": str(kok), "LAB_AYAR": str(kok / "ayar.json"), "BENGI_DISK_GB": "500", "BENGI_RAM_GB": "64"})
    e.update({k: str(v) for k, v in ek.items()})
    return e


def olaylar(bengi) -> list[dict]:
    if not bengi["olay"].exists():
        return []
    return [json.loads(x) for x in bengi["olay"].read_text().splitlines() if x.strip()]


def gpu_yaz(kok: Path, vram: int, hesap: str = "12.0", k: str = "asil") -> None:
    (kok / "durum" / "kip").write_text(k)
    d = json.loads((kok / "durum" / "kurulum.json").read_text()) if (kok / "durum" / "kurulum.json").exists() else {}
    d["gpu"] = {"vram_mb": vram, "hesap": hesap}
    (kok / "durum" / "kurulum.json").write_text(json.dumps(d))


# ----------------------------------------------------------------------------- köprü ve imza
def test_imza_php_ile_ayni():
    import kopru
    zaman, govde = "1767000000", '{"eylem":"adim","adim":"x"}'
    beklenen = hmac.new(SIR.encode(), f"{zaman}\n{govde}".encode(), hashlib.sha256).hexdigest()
    assert kopru.imza(SIR, zaman, govde.encode()) == beklenen
    # openssl ile de aynı (bash tarafında bağımsız hesap)
    r = subprocess.run(["openssl", "dgst", "-sha256", "-hmac", SIR], input=f"{zaman}\n{govde}", capture_output=True,
                       text=True, check=True)
    assert r.stdout.split()[-1] == beklenen


def test_bash_bildir_sahte_bengiye_imzali_gider(kok, bengi):
    r = subprocess.run(["bash", "-c", f'source "{KURULUM}/ortak.sh"; bildir on_kontrol uyari "deneme sir={SIR} hf_ABCDEFGHIJKLMNOPQRSTU" 42'],
                       env=ortam(kok), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    o = olaylar(bengi)
    assert len(o) == 1 and o[0]["gecerli"]
    g = o[0]["govde"]
    assert g == {"eylem": "adim", "adim": "on_kontrol", "durum": "uyari", "mesaj": g["mesaj"], "yuzde": 42}
    assert SIR not in g["mesaj"] and "hf_ABC" not in g["mesaj"] and "deneme" in g["mesaj"]


def test_yanlis_sir_401_kurulumu_durdurmaz(kok, bengi):
    a = json.loads((kok / "ayar.json").read_text())
    a["bengi"]["sir"] = "f" * 64
    (kok / "ayar.json").write_text(json.dumps(a))
    r = subprocess.run([sys.executable, str(KURULUM / "kopru.py"), "adim", "x", "tamam", "m", "100"], env=ortam(kok),
                       capture_output=True, text=True)
    assert r.returncode == 0 and "401" in r.stderr
    assert olaylar(bengi)[0]["gecerli"] is False


def test_bengi_yoksa_sessizce_gecer(kok):
    a = json.loads((kok / "ayar.json").read_text())
    a["bengi"]["kok"] = f"http://127.0.0.1:{bos_port()}"
    (kok / "ayar.json").write_text(json.dumps(a))
    bas = time.time()
    r = subprocess.run([sys.executable, str(KURULUM / "kopru.py"), "adim", "x", "tamam", "m"],
                       env=ortam(kok, BENGI_KOPRU_SURE=2), capture_output=True, text=True)
    assert r.returncode == 0 and "ulaşılamadı" in r.stderr and time.time() - bas < 15


# ----------------------------------------------------------------------------- ayar
def test_kalici_ayar_kur_php_yeniden_yazsa_da_kalir(kok):
    e = ortam(kok)
    py = [sys.executable, str(KURULUM / "ayar_arac.py")]
    subprocess.run(py + ["kalici", "modeller.ana.hf", '"Qwen/Qwen3-32B-FP8"'], env=e, check=True)
    subprocess.run(py + ["kalici", "adres", '"https://srv1.hstgr.cloud"'], env=e, check=True)
    assert stat.S_IMODE((kok / "ayar.json").stat().st_mode) == 0o600
    # kur.php ayarı baştan yazar
    (kok / "ayar.json").write_text(json.dumps({"bengi": {"kok": "https://uye.bengi.org.tr", "sir": SIR},
                                               "modeller": {"ana": {"baglam": 131072}}}))
    subprocess.run(py + ["uygula"], env=e, check=True)
    a = json.loads((kok / "ayar.json").read_text())
    assert a["modeller"]["ana"] == {"baglam": 131072, "hf": "Qwen/Qwen3-32B-FP8"}
    assert a["adres"] == "https://srv1.hstgr.cloud" and a["bengi"]["kok"] == "https://uye.bengi.org.tr"
    assert subprocess.run(py + ["al", "modeller.ana.hf"], env=e, capture_output=True, text=True).stdout.strip() == "Qwen/Qwen3-32B-FP8"


def test_ayar_denetle(kok):
    py = [sys.executable, str(KURULUM / "ayar_arac.py"), "denetle"]
    assert subprocess.run(py, env=ortam(kok)).returncode == 0
    (kok / "ayar.json").write_text(json.dumps({"bengi": {"kok": "http://kotu.example", "sir": "kisa"}}))
    r = subprocess.run(py, env=ortam(kok), capture_output=True, text=True)
    assert r.returncode == 1 and "bengi.kok" in r.stdout and "bengi.sir" in r.stdout


# ----------------------------------------------------------------------------- model ön kontrolü
def kontrol(kok, hf, **ek):
    return subprocess.run([sys.executable, str(KURULUM / "modeller.py"), "kontrol"],
                          env=ortam(kok, HF_ENDPOINT=hf, **ek), capture_output=True, text=True)


def test_kontrol_asil_ilk_var_olani_secer(kok, hf, bengi):
    gpu_yaz(kok, 97887)
    r = kontrol(kok, hf)
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.loads((kok / "durum" / "secim.json").read_text())
    ro = s["roller"]
    # anahtarsız: sansürsüz FP8 kilitli; bf16 sansürsüz 96 GB'ta OCR'ı kapattıracağı için atlanır; sansürsüz 4 bit seçilir
    assert ro["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP"
    assert ro["ana"]["sablon"]["arac"] == "qwen3_coder" and ro["ana"]["sablon"]["dusunme"] == "qwen3"
    assert ro["ocr"]["hf"] and ro["ispat"]["hf"] == "Goedel-LM/Goedel-Prover-V2-8B" and ro["gomme"]["hf"] == "Qwen/Qwen3-Embedding-0.6B"
    assert all("alternatifler" not in v for v in ro.values())
    assert ro["ana"]["boyut"] < 18 * 1024 ** 3                  # MTP ağırlığı belleğe sayılmaz
    a = json.loads((kok / "ayar.json").read_text())
    assert a["modeller"]["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP" and a["modeller"]["ana"]["url"] == "http://127.0.0.1:8000/v1"
    assert a["modeller"]["gomme"]["ad"] == "lab-gomme"
    mesajlar = [o["govde"]["mesaj"] for o in olaylar(bengi)]
    assert any("twolven" in m and "orcarouter" in m for m in mesajlar)
    assert all(o["gecerli"] for o in olaylar(bengi))


def test_kontrol_disk_darsa_istege_baglilar_birakilir(kok, hf, bengi):
    """100 GB diskli boyut: imajlara pay ayrılınca OCR ve ayrı ispat modeli bırakılır, koruma küçük adaya iner."""
    r = kontrol(kok, hf, BENGI_DISK_GB="95")
    assert r.returncode == 0, r.stdout + r.stderr
    ro = json.loads((kok / "durum" / "secim.json").read_text())["roller"]
    assert not ro["ocr"]["hf"]
    assert not ro["ispat"]["hf"] and ro["ispat"]["ortak"] == "ana"
    assert ro["ana"]["hf"] and ro["gomme"]["hf"]
    a = json.loads((kok / "ayar.json").read_text())
    assert a["modeller"]["ispat"]["url"] == "http://127.0.0.1:8000/v1" and a["modeller"]["ocr"]["acik"] is False
    assert any("bırakılanlar" in o["govde"]["mesaj"] for o in olaylar(bengi))


def test_kontrol_16gb_ramde_ocr_acilmaz(kok, hf):
    """Eser'in seçtiği boyut: 8 çekirdek, 16 GB RAM, 200 GB disk."""
    r = kontrol(kok, hf, BENGI_DISK_GB="190", BENGI_RAM_GB="16")
    assert r.returncode == 0, r.stdout + r.stderr
    ro = json.loads((kok / "durum" / "secim.json").read_text())["roller"]
    assert not ro["ocr"]["hf"] and ro["ispat"]["hf"] and ro["koruma"]["hf"] and ro["gomme"]["hf"]


def test_kontrol_gpu_bilinmiyorsa_ilk_adaylar(kok, hf):
    r = kontrol(kok, hf)
    assert r.returncode == 0, r.stdout
    ro = json.loads((kok / "durum" / "secim.json").read_text())["roller"]
    assert ro["koruma"]["hf"] == "Qwen/Qwen3Guard-Gen-4B" and ro["ocr"]["hf"] == "allenai/olmOCR-7B-0725-FP8"


def test_kontrol_deneme_sigmayan_ana_yerine_sonraki_aday(kok, hf, bengi):
    gpu_yaz(kok, 23552, "8.6", "deneme")      # 23 GB Ampere: 14B AWQ'ya bağlam kalmaz, 8B FP8 seçilir
    r = kontrol(kok, hf)
    assert r.returncode == 0, r.stdout
    assert json.loads((kok / "durum" / "secim.json").read_text())["roller"]["ana"]["hf"] == "Qwen/Qwen3-8B-FP8"
    assert any("sığmıyor" in o["govde"]["mesaj"] for o in olaylar(bengi))


def test_kontrol_hf_anahtariyla_kilitli_model(kok, hf):
    gpu_yaz(kok, 97887)
    r = kontrol(kok, hf, HF_TOKEN="hf_" + "x" * 30)
    assert r.returncode == 0, r.stdout
    ana = json.loads((kok / "durum" / "secim.json").read_text())["roller"]["ana"]
    assert ana["hf"] == "orcarouter/Qwen3.8-27B-Uncensored-FP8" and ana["sablon"]["arac"] == "qwen3_coder"


def test_kontrol_ana_yoksa_net_hata(kok, hf):
    gpu_yaz(kok, 97887)
    a = json.loads((kok / "ayar.json").read_text())
    a["modeller"]["ana"]["adaylar"] = ["Yok/Boyle-Bir-Model", "Qwen/Qwen3.8-27B-FP8"]
    (kok / "ayar.json").write_text(json.dumps(a))
    r = kontrol(kok, hf)
    assert r.returncode == 1
    assert "ana modeli için uygun aday bulunamadı" in r.stdout and "erişim izni" in r.stdout


def test_kontrol_deneme(kok, hf):
    gpu_yaz(kok, 24564, "8.9", "deneme")
    r = kontrol(kok, hf)
    assert r.returncode == 0, r.stdout
    ro = json.loads((kok / "durum" / "secim.json").read_text())["roller"]
    assert ro["ana"]["hf"] == "Qwen/Qwen3-14B-AWQ" and ro["ispat"]["ortak"] == "ana" and not ro["ocr"]["hf"]
    a = json.loads((kok / "ayar.json").read_text())
    assert a["modeller"]["ispat"]["url"] == "http://127.0.0.1:8000/v1" and a["modeller"]["ispat"]["ad"] == "lab-ana"
    assert a["modeller"]["ocr"]["acik"] is False and a["modeller"]["koruma"]["hf"] == "Qwen/Qwen3Guard-Gen-0.6B"


# ----------------------------------------------------------------------------- VRAM planı
def ana_adaylari_yaz(kok, adaylar):
    a = json.loads((kok / "ayar.json").read_text())
    a["modeller"]["ana"]["adaylar"] = adaylar
    (kok / "ayar.json").write_text(json.dumps(a))


def plan_yap(kok, hf, vram, hesap, k):
    gpu_yaz(kok, vram, hesap, k)
    assert kontrol(kok, hf).returncode == 0
    r = subprocess.run([sys.executable, str(KURULUM / "modeller.py"), "plan"], env=ortam(kok, BENGI_KURU=1),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads((kok / "durum" / "plan.json").read_text())


def test_plan_deneme_32gb_27b_sigar(kok, hf):
    """RTX 5090 (32 GB): sansürsüz Qwen3.8 27B 4 bit seçilir, MTP dosyası belleğe sayılmaz, bağlam yeterli."""
    p = plan_yap(kok, hf, 32607, "12.0", "deneme")
    s = p["servisler"]
    assert s["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP" and s["ana"]["sablon"]["arac"] == "qwen3_coder"
    assert 17.4 < s["ana"]["agirlik_gb"] < 19.0
    assert p["toplam_pay"] <= 0.94 + 1e-9 and s["ana"]["baglam"] >= 32768 and s["ana"]["kv_fp8"]
    assert set(s) == {"ana", "koruma", "gomme"}


def test_plan_deneme_48gb_fp8_27b(kok, hf):
    """L40S (48 GB, Ada): anahtar varsa sansürsüz 27B FP8; yoksa sansürsüz 4 bit."""
    gpu_yaz(kok, 46068, "8.9", "deneme")
    assert kontrol(kok, hf, HF_TOKEN="hf_" + "x" * 30).returncode == 0
    r = subprocess.run([sys.executable, str(KURULUM / "modeller.py"), "plan"], env=ortam(kok, BENGI_KURU=1),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    p = json.loads((kok / "durum" / "plan.json").read_text())
    s = p["servisler"]
    assert s["ana"]["hf"] == "orcarouter/Qwen3.8-27B-Uncensored-FP8" and s["ana"]["kv_fp8"] and s["ana"]["baglam"] >= 65536
    assert p["toplam_pay"] <= 0.94 + 1e-9 and set(s) == {"ana", "koruma", "gomme"}


def test_plan_deneme_48gb_anahtarsiz_int4(kok, hf):
    p = plan_yap(kok, hf, 46068, "8.9", "deneme")
    assert p["servisler"]["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP" and p["servisler"]["ana"]["baglam"] >= 131072


def test_plan_deneme_24gb_14b_e_duser(kok, hf):
    p = plan_yap(kok, hf, 24564, "8.9", "deneme")
    assert p["servisler"]["ana"]["hf"] == "Qwen/Qwen3-14B-AWQ" and p["toplam_pay"] <= 0.90 + 1e-9


def test_plan_asil_96gb(kok, hf):
    ana_adaylari_yaz(kok, ["Qwen/Qwen3-32B-FP8"])   # yarn ile bağlam uzatma yolu
    p = plan_yap(kok, hf, 97887, "12.0", "asil")
    s = p["servisler"]
    assert p["toplam_pay"] <= 0.93 + 1e-9
    assert set(s) >= {"ana", "koruma", "gomme", "ispat"}
    assert s["ana"]["baglam"] >= 102_000 and s["ana"]["kv_fp8"] and s["ana"]["yarn"]["rope_parameters"]["factor"] == 4.0
    assert s["ana"]["sablon"]["arac"] == "hermes"
    # her servis ağırlığından fazla bellek almalı
    for rol, v in s.items():
        assert v["pay"] * p["vram_gb"] > v["agirlik_gb"], rol
    # VRAM yetmediği için OCR kapandıysa ayar da kapalı olmalı ve Bengi'ye not gitmeli
    sec = json.loads((kok / "durum" / "secim.json").read_text())["roller"]
    if "ocr" not in s:
        assert not sec["ocr"]["hf"]
        assert json.loads((kok / "ayar.json").read_text())["modeller"]["ocr"]["acik"] is False


def test_plan_deneme_24gb_ada(kok, hf):
    p = plan_yap(kok, hf, 24564, "8.9", "deneme")
    s = p["servisler"]
    assert set(s) == {"ana", "koruma", "gomme"}
    assert p["toplam_pay"] <= 0.90 + 1e-9
    assert s["ana"]["baglam"] >= 16384 and s["koruma"]["hevesli"] and s["ana"]["kv_fp8"]


def test_plan_deneme_24gb_ampere_fp8siz(kok, hf):
    p = plan_yap(kok, hf, 24564, "8.6", "deneme")
    assert not p["servisler"]["ana"]["kv_fp8"] and p["servisler"]["ana"]["baglam"] >= 4096


def test_plan_sigmazsa_net_hata(kok, hf):
    gpu_yaz(kok, 12000, "8.9", "deneme")
    r = kontrol(kok, hf)
    assert r.returncode == 1 and "VRAM" in r.stdout


def test_compose_docker_compose_config_ile_gecerli(kok, hf):
    if not shutil.which("docker"):
        pytest.skip("docker yok")
    ana_adaylari_yaz(kok, ["Qwen/Qwen3-32B-FP8"])
    plan_yap(kok, hf, 97887, "12.0", "asil")
    yml = kok / "compose" / "modeller.yml"
    r = subprocess.run(["docker", "compose", "-f", str(yml), "config", "--format", "json"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    c = json.loads(r.stdout)
    ana = c["services"]["ana"]
    k = ana["command"]
    assert k[k.index("--host") + 1] == "127.0.0.1" and ana["network_mode"] == "host"
    for b in ("--enable-prefix-caching", "--scheduling-policy", "--reasoning-parser", "--enable-auto-tool-choice",
              "--kv-cache-dtype", "--hf-overrides", "--disable-uvicorn-access-log"):
        assert b in k, b
    assert json.loads(k[k.index("--hf-overrides") + 1])["rope_parameters"]["rope_type"] == "yarn"
    assert "--runner" in c["services"]["gomme"]["command"]
    assert ana["restart"] == "unless-stopped" and ana["deploy"]["resources"]["reservations"]["devices"][0]["driver"] == "nvidia"
    # hizmetler
    r = subprocess.run(["bash", str(KURULUM / "hizmetler.sh"), "yaz"], env=ortam(kok), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(["docker", "compose", "-f", str(kok / "compose" / "hizmetler.yml"), "config", "--format", "json"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    h = json.loads(r.stdout)["services"]
    assert h["searxng"]["ports"][0]["host_ip"] == "127.0.0.1" and h["caddy"]["network_mode"] == "host"


def test_vllm_bayraklari_surume_gore():
    import modeller
    s = {"hf": "a/b", "port": 8004, "pay": 0.05, "baglam": 8192}
    eski = "--max-model-len --task --disable-log-requests --disable-uvicorn-access-log"
    a = modeller.vllm_argumanlari("gomme", s, eski)
    assert "--task" in a and "--runner" not in a and "--disable-log-requests" in a
    yeni = "--max-model-len --runner --disable-uvicorn-access-log --enable-log-requests"
    a = modeller.vllm_argumanlari("gomme", s, yeni)
    assert "--runner" in a and "--disable-log-requests" not in a
    s2 = dict(s, kaldir=["--disable-uvicorn-access-log", "--runner"])
    a = modeller.vllm_argumanlari("gomme", s2, yeni)
    assert "--disable-uvicorn-access-log" not in a and "--runner" not in a and "pooling" not in a


def test_vllm_gunluk_tanilari():
    import modeller
    assert modeller.tani("vllm serve: error: unrecognized arguments: --foo-bar") == ("bayrak", "--foo-bar")
    assert modeller.tani("ValueError: To serve at least one request with the models's max seq len (262144), "
                         "(32.0 GiB KV cache is needed")[0] == "baglam"
    assert modeller.tani("ValueError: Free memory on device (10.1/95.6 GiB) on startup is less than desired")[0] == "bellek"
    assert modeller.tani("torch.OutOfMemoryError: CUDA out of memory.")[0] == "bellek"
    assert modeller.tani("bir şey oldu")[0] == "bilinmiyor"
    assert modeller.tani("ValueError: User-specified max_model_len (131072) is greater than the derived max_model_len "
                         "(max_position_embeddings=40960 or model_max_length=None in model's config.json).")[0] == "yarn"


def test_kv_hesabi():
    import modeller
    cfg = {"num_hidden_layers": 64, "num_attention_heads": 64, "num_key_value_heads": 8, "head_dim": 128}
    assert modeller.kv_bayt_token(cfg, 2) == 2 * 64 * 8 * 128 * 2
    vl = {"text_config": {"num_hidden_layers": 28, "num_attention_heads": 28, "num_key_value_heads": 4, "hidden_size": 3584}}
    assert modeller.kv_bayt_token(vl, 1) == 2 * 28 * 4 * 128
    hib = dict(cfg, layer_types=["linear_attention"] * 48 + ["full_attention"] * 16)
    assert modeller.kv_bayt_token(hib, 2) == 2 * 16 * 8 * 128 * 2


# ----------------------------------------------------------------------------- indirme (sahte snapshot)
def test_indirme_kaldigi_yerden_ve_dogrulama(kok, hf, monkeypatch):
    gpu_yaz(kok, 24564, "8.9", "deneme")
    assert kontrol(kok, hf).returncode == 0
    monkeypatch.setenv("BENGI_LAB_KOK", str(kok))
    monkeypatch.setenv("LAB_AYAR", str(kok / "ayar.json"))
    monkeypatch.delenv("BENGI_KURU", raising=False)
    import ayar_arac
    import kopru
    import modeller
    for m in (kopru, ayar_arac, modeller):
        importlib.reload(m)
    cagri = []

    def sahte_snapshot(repo_id, local_dir, allow_patterns, **kw):
        cagri.append(repo_id)
        v = next(x for x in modeller.indirilecek_modeller(modeller.jdosya(modeller.SECIM)) if x["hf"] == repo_id)
        Path(local_dir).mkdir(parents=True, exist_ok=True)
        for ad, boyut in v["dosyalar"].items():
            if modeller._eslesir(ad, allow_patterns):
                with open(Path(local_dir) / ad, "wb") as f:
                    f.truncate(boyut)   # seyrek dosya: diskte yer kaplamaz
        return local_dir

    monkeypatch.setattr(modeller.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10 ** 13, 0, 10 ** 13))
    assert modeller.indir(snapshot=sahte_snapshot) == 0
    assert sorted(cagri) == sorted(["Qwen/Qwen3-14B-AWQ", "Qwen/Qwen3Guard-Gen-0.6B", "Qwen/Qwen3-Embedding-0.6B"])
    assert not (kok / "modeller" / "Qwen" / "Qwen3-14B-AWQ" / "original").exists()
    cagri.clear()
    assert modeller.indir(snapshot=sahte_snapshot) == 0 and cagri == []       # ikinci çalışmada atlar
    f = next((kok / "modeller" / "Qwen" / "Qwen3-14B-AWQ").glob("*.safetensors"))
    with open(f, "r+b") as h:
        h.truncate(10)                                                         # yarım kalmış dosya
    assert modeller.indir(snapshot=sahte_snapshot) == 0 and cagri == ["Qwen/Qwen3-14B-AWQ"]
    monkeypatch.setattr(modeller.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10 ** 13, 0, 10 * 1024 ** 3))
    shutil.rmtree(kok / "modeller")
    assert modeller.indir(snapshot=sahte_snapshot) == 1                        # disk yetmez


# ----------------------------------------------------------------------------- diğerleri
def test_adres_ad_denetimi():
    import adres
    assert adres.gecerli_ad("srv123456.hstgr.cloud")
    assert not adres.gecerli_ad("localhost") and not adres.gecerli_ad("ubuntu.localdomain")
    assert not adres.gecerli_ad("1.2.3.4") and not adres.gecerli_ad("kotu_ad.example.com")


def test_adres_adaylari_sslip_ile_biter(kok):
    r = subprocess.run([sys.executable, str(KURULUM / "adres.py")], env=ortam(kok, BENGI_GENEL_IP="203.0.113.7"),
                       capture_output=True, text=True)
    satir = r.stdout.split()
    assert satir[-2:] == ["203-0-113-7.sslip.io", "203-0-113-7.nip.io"]


def test_ocr_png_gecerli():
    import saglik
    png = saglik.png_yazi("BENGI 2026")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    gen, yuk = struct.unpack(">II", png[16:24])
    i = png.index(b"IDAT")
    uzun = struct.unpack(">I", png[i - 4:i])[0]
    ham = zlib.decompress(png[i + 4:i + 4 + uzun])
    assert len(ham) == (gen + 1) * yuk and 0 in ham and 255 in ham


def test_caddyfile_caddy_validate():
    if not shutil.which("docker"):
        pytest.skip("docker yok")
    imaj = json.loads((KURULUM / "surumler.json").read_text())["caddy_imaj"]
    if subprocess.run(["docker", "pull", "-q", imaj], capture_output=True).returncode != 0:
        pytest.skip("caddy imajı çekilemedi")
    d = Path("/tmp/bengi-caddy-test")
    d.mkdir(exist_ok=True)
    (d / "Caddyfile").write_text((KURULUM / "sablonlar" / "Caddyfile").read_text().replace("@@ADRES@@", "203-0-113-7.sslip.io"))
    r = subprocess.run(["docker", "run", "--rm", "-v", f"{d}:/etc/caddy:ro", imaj, "caddy", "validate", "--config",
                        "/etc/caddy/Caddyfile"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]


def test_vendor_onizlenin_bekledigi_yollar(tmp_path):
    try:
        socket.create_connection(("registry.npmjs.org", 443), timeout=5).close()
    except OSError:
        pytest.skip("npm erişimi yok")
    hedef = tmp_path / "vendor"
    r = subprocess.run([sys.executable, str(KURULUM / "vendor.py"), str(hedef)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    sys.path.insert(0, str(SUNUCU / "ajan"))
    from lab.onizle import ADAYLAR, Onizleyici
    o = Onizleyici({"vendor_dizini": str(hedef)})
    for ad in ADAYLAR:
        assert o.bul(ad), ad
    assert (hedef / "three" / "three.core.js").is_file()            # three.module.js bunu göreli içe aktarır
    assert (hedef / "three" / "addons" / "loaders" / "GLTFLoader.js").is_file()
    assert (hedef / "three" / "addons" / "utils" / "BufferGeometryUtils.js").is_file()
    assert (hedef / "katex" / "fonts").is_dir()


def test_vendor_butunluk_bozuksa_reddeder(tmp_path, monkeypatch):
    import vendor
    assert vendor.butunluk_dogru(b"abc", "sha512-" + base64.b64encode(hashlib.sha512(b"abc").digest()).decode())
    assert not vendor.butunluk_dogru(b"abd", "sha512-" + base64.b64encode(hashlib.sha512(b"abc").digest()).decode())


def test_gozcu_kurulum_calisirken_dokunmaz_ajan_yoksa_nabiz(kok, bengi, tmp_path):
    import fcntl
    kilit = tmp_path / "kilit"
    e = ortam(kok, BENGI_KURU=1)
    kod = (f"import sys; sys.path.insert(0, {str(KURULUM)!r}); import gozcu; from pathlib import Path; "
           f"gozcu.KILIT = Path({str(kilit)!r}); sys.exit(gozcu.main())")
    fd = os.open(kilit, os.O_CREAT | os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    assert subprocess.run([sys.executable, "-c", kod], env=e).returncode == 0
    assert olaylar(bengi) == [] and not (kok / "durum" / "gozcu.json").exists()
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    e["BENGI_AJAN_PORT_YOK"] = "1"
    r = subprocess.run([sys.executable, "-c", kod.replace("sys.exit(gozcu.main())",
                        "import urllib.request; gozcu.http_tamam = lambda u, zaman=5: (False, None); sys.exit(gozcu.main())")],
                       env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    o = [x for x in olaylar(bengi) if x["govde"].get("eylem") != "guncelleme"]
    assert len(o) == 1 and o[0]["gecerli"] and o[0]["govde"]["eylem"] == "nabiz"
    d = o[0]["govde"]["durum"]
    assert d["gozcu"] is True and d["saglik"]["ajan"].startswith("hata")
    g = (kok / "gunluk" / "gozcu.log").read_text()
    assert "[kuru] systemctl restart --no-block bengi-lab-ajan" in g


def test_gozcu_ana_dusunce_yedek_dosyasi(kok, bengi, monkeypatch):
    monkeypatch.setenv("BENGI_LAB_KOK", str(kok))
    monkeypatch.setenv("BENGI_KURU", "1")
    import gozcu
    importlib.reload(gozcu)
    (kok / "durum" / "plan.json").write_text(json.dumps({"servisler": {"ana": {"port": bos_port()}}}))
    monkeypatch.setattr(gozcu, "kap_bilgisi", lambda ad: {"Status": "running", "StartedAt": "2020-01-01T00:00:00.1Z"})
    d: dict = {}
    t0 = time.time()
    gozcu.vllm_denetle(d, t0)
    assert not (kok / "durum" / "yedek.json").exists()
    gozcu.vllm_denetle(d, t0 + 200)
    assert json.loads((kok / "durum" / "yedek.json").read_text())["yedek"] is True
    gozcu.vllm_denetle(d, t0 + 260)
    assert "[kuru] docker restart bengi-lab-ana" in (kok / "gunluk" / "gozcu.log").read_text()


def test_kapanis_anahtari_ajan_tarafindan_kabul_edilir(kok):
    r = subprocess.run([sys.executable, str(KURULUM / "kopru.py"), "yonetici_anahtari"], env=ortam(kok),
                       capture_output=True, text=True, check=True)
    anahtar = r.stdout.strip()
    kod = ("import sys; sys.path.insert(0, sys.argv[1]); from lab.anahtar import dogrula; "
           "k = dogrula(sys.argv[2], sys.argv[3]); print(k.rol, k.id)")
    r = subprocess.run([sys.executable, "-c", kod, str(SUNUCU / "ajan"), anahtar, SIR], capture_output=True, text=True)
    if "ModuleNotFoundError" in r.stderr:
        pytest.skip("ajan bağımlılıkları kurulu değil: " + r.stderr.strip().splitlines()[-1])
    assert r.returncode == 0, r.stderr
    assert r.stdout.split()[0] == "yonetici"


# ----------------------------------------------------------------------------- kurulum doktoru
def test_doktor_secimi_denetler_ve_kirpar(kok, bengi, monkeypatch):
    monkeypatch.setenv("BENGI_LAB_KOK", str(kok))
    monkeypatch.setenv("LAB_AYAR", str(kok / "ayar.json"))
    import kopru
    import doktor
    importlib.reload(kopru)
    importlib.reload(doktor)
    modeller = importlib.import_module("modeller")
    s = {"baglam": 8192, "pay": 0.05}
    sc = modeller.vllm_secenekleri("gomme", s, "vllm/vllm-openai:v0.32.0-cu129", ["--model", "x", "--runner", "pooling"])
    ids = [x["id"] for x in sc]
    assert ids[0] == "yeniden_dene" and ids[-1] == "vazgec" and "yama" in ids and "bayrak_kaldir" in ids
    c = doktor.sor("vllm gomme", f"hata sir={SIR}", sc, [])
    assert c["id"] == "pay_degistir" and c["parametreler"]["miktar"] == 0.06 and c["teshis"]
    giden = [o["govde"] for o in olaylar(bengi) if o["govde"].get("eylem") == "teshis"][0]
    assert SIR not in giden["gunluk"]           # gizli silinmiş gider
    assert doktor.sor("vllm gomme", "x", sc, ["liste_disi"]) is None   # liste dışı seçim yok sayılır


def test_doktor_cli_adim(kok, bengi, tmp_path):
    g = tmp_path / "imajlar.log"
    g.write_text("lake build: error\n")
    r = subprocess.run([sys.executable, str(KURULUM / "doktor.py"), "adim", "imajlar", str(g)], env=ortam(kok),
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "lean_kapat", r.stderr
    assert any(o["govde"].get("eylem") == "adim" and "Teşhis" in o["govde"].get("mesaj", "") for o in olaylar(bengi))


def test_doktor_bengi_yoksa_once_tekrar_sonra_vazgec(kok, tmp_path):
    a = json.loads((kok / "ayar.json").read_text())
    a["bengi"]["kok"] = f"http://127.0.0.1:{bos_port()}"
    (kok / "ayar.json").write_text(json.dumps(a))
    g = tmp_path / "x.log"
    g.write_text("hata\n")
    e = ortam(kok, BENGI_KOPRU_SURE=2)
    r1 = subprocess.run([sys.executable, str(KURULUM / "doktor.py"), "adim", "searxng", str(g)], env=e, capture_output=True, text=True)
    r2 = subprocess.run([sys.executable, str(KURULUM / "doktor.py"), "adim", "searxng", str(g), ";tekrar"], env=e,
                        capture_output=True, text=True)
    assert r1.stdout.strip() == "tekrar" and r2.stdout.strip() == "vazgec"


def test_vllm_tanisi_bellek_yarisi():
    import modeller
    assert modeller.tani("AssertionError: Error in memory profiling. Initial free memory 17.15 GiB, current free memory "
                         "18.12 GiB. This happens when other processes sharing the same container release GPU memory "
                         "while vLLM is profiling during init")[0] == "yaris"
    assert modeller.tani("OSError: Could not load this library: /x/torchcodec/libtorchcodec_image.so")[0] == "imaj"


def test_turev_imaj_adlari(kok, monkeypatch):
    import modeller
    importlib.reload(modeller)
    assert modeller.kok_imaj("bengi-lab-vllm:v0.32.0-cu129-sessiz-yama") == "vllm/vllm-openai:v0.32.0-cu129"
    assert modeller.kok_imaj("bengi-lab-vllm:v0.32.0-cu129-yama") == "vllm/vllm-openai:v0.32.0-cu129"
    assert modeller.sonraki_imaj("bengi-lab-vllm:v0.35.0-sessiz-yama") == "vllm/vllm-openai:v0.32.0-cu129"
    yapilan = []

    class R:
        returncode = 1
        stdout = stderr = ""

    def sahte_run(komut, **kw):
        yapilan.append((komut, kw.get("input", "")))
        r = R()
        r.returncode = 1 if komut[:3] == ["docker", "image", "inspect"] else 0
        return r
    monkeypatch.setattr(modeller.subprocess, "run", sahte_run)
    # eski torchcodec'li yama türevi verilince resmi imajdan torchcodec'siz yama türetilir
    assert modeller.yama_turet("bengi-lab-vllm:v0.32.0-cu129-yama") == "bengi-lab-vllm:v0.32.0-cu129-sessiz-yama"
    df = yapilan[-1][1]
    assert df.startswith("FROM vllm/vllm-openai:v0.32.0-cu129\n") and "uninstall -y torchcodec" in df
    assert modeller.yama_turet("bengi-lab-vllm:v0.32.0-cu129-sessiz-yama") == "bengi-lab-vllm:v0.32.0-cu129-sessiz-yama"
    assert modeller.torchcodec_turet("bengi-lab-vllm:v0.32.0-cu129-yama") == "bengi-lab-vllm:v0.32.0-cu129-sessiz-yama"
    assert modeller.torchcodec_turet("bengi-lab-vllm:v0.32.0-cu129-sessiz-yama") is None


def test_plan_h200_anahtarsiz_bf16_sansursuz(kok, hf):
    """141 GB: anahtar yoksa sansürsüz bf16 hiçbir modeli kapattırmadan sığar."""
    p = plan_yap(kok, hf, 143771, "9.0", "asil")
    s = p["servisler"]
    assert s["ana"]["hf"] == "huihui-ai/Huihui-Qwen3.8-27B-abliterated" and set(s) == {"ana", "ispat", "ocr", "koruma", "gomme"}
    assert s["ana"]["baglam"] >= 131072


def test_fp4_yalniz_blackwellde(kok, hf):
    gpu_yaz(kok, 32607, "8.9", "deneme")
    a = json.loads((kok / "ayar.json").read_text())
    a["deneme_adaylar"] = {"ana": ["sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4", "RedHatAI/Qwen3.8-27B-INT4"]}
    (kok / "ayar.json").write_text(json.dumps(a))
    assert kontrol(kok, hf).returncode == 0
    assert json.loads((kok / "durum" / "secim.json").read_text())["roller"]["ana"]["hf"] == "RedHatAI/Qwen3.8-27B-INT4"
    gpu_yaz(kok, 32607, "12.0", "deneme")
    assert kontrol(kok, hf).returncode == 0
    assert json.loads((kok / "durum" / "secim.json").read_text())["roller"]["ana"]["hf"] == "sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4"


def test_hf_anahtari_ayardan(kok, monkeypatch):
    import kopru
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setenv("BENGI_LAB_KOK", str(kok))
    importlib.reload(kopru)
    a = json.loads((kok / "ayar.json").read_text())
    a["hf_token"] = "hf_" + "A" * 30
    (kok / "ayar.json").write_text(json.dumps(a))
    assert kopru.hf_anahtari() == "hf_" + "A" * 30
    assert "AAAAAAAA" not in kopru.arindir("anahtar hf_" + "A" * 30 + " bitti")
    a["hf_token"] = "kotu deger"
    (kok / "ayar.json").write_text(json.dumps(a))
    assert kopru.hf_anahtari() == ""


def test_ana_acilmazsa_siradaki_adaya_gecer(kok, hf, bengi):
    plan_yap(kok, hf, 32607, "12.0", "deneme")
    sec = json.loads((kok / "durum" / "secim.json").read_text())
    assert sec["roller"]["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP"
    assert [x["hf"] for x in sec["ana_yedekler"]][:2] == ["sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4", "RedHatAI/Qwen3.8-27B-INT4"]
    kod = "import modeller,sys; sys.exit(0 if modeller.sonraki_ana('deneme') else 1)"
    r = subprocess.run([sys.executable, "-c", kod], cwd=KURULUM, env=ortam(kok, BENGI_KURU=1, HF_ENDPOINT=hf),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    sec = json.loads((kok / "durum" / "secim.json").read_text())
    assert sec["roller"]["ana"]["hf"] == "sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4"
    assert json.loads((kok / "durum" / "plan.json").read_text())["servisler"]["ana"]["hf"] == sec["roller"]["ana"]["hf"]
    assert json.loads((kok / "ayar.json").read_text())["modeller"]["ana"]["hf"] == sec["roller"]["ana"]["hf"]
    assert "ana model değişti" in r.stdout


def motor_yaz(kok, motor):
    a = json.loads((kok / "ayar.json").read_text())
    a["motor"] = motor
    (kok / "ayar.json").write_text(json.dumps(a))


def test_llamacpp_5090_q5_secilir(kok, hf):
    motor_yaz(kok, "llamacpp")
    p = plan_yap(kok, hf, 32607, "12.0", "deneme")
    a = p["servisler"]["ana"]
    # koruma ve gömme işlemcide: GPU'da yalnız ana kalır, ona daha büyük nicemleme sığar
    assert a["motor"] == "llamacpp" and a["dosya"] == "Huihui-Qwen3.8-27B-abliterated-Q6_K.gguf"
    assert a["baglam"] >= 32768 and a["paralel"] >= 1 and a["baglam_toplam"] >= a["baglam"]
    assert set(p["servisler"]) == {"ana", "koruma", "gomme"} and p["motor"] == "llamacpp"
    k, g = p["servisler"]["koruma"], p["servisler"]["gomme"]
    assert k["motor"] == g["motor"] == "llamacpp_cpu" and k["pay"] == g["pay"] == 0.0
    assert k["dosya"] == "Qwen3Guard-Gen-0.6B.Q8_0.gguf" and g["dosya"] == "Qwen3-Embedding-0.6B-Q8_0.gguf"
    yml = (kok / "compose" / "modeller.yml").read_text()
    assert "ghcr.io/ggml-org/llama.cpp:server-cuda" in yml and "--jinja" in yml and "lab-ana" in yml
    assert "/modeller/huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF/Huihui-Qwen3.8-27B-abliterated-Q6_K.gguf" in yml
    assert "ghcr.io/ggml-org/llama.cpp:server\"" in yml and "--embedding" in yml and "--pooling" in yml
    blok = yml.split("  koruma:")[1].split("\n  ana:")[0].split("\n  gomme:")[0]
    assert "driver: nvidia" not in blok and "\"-ngl\"\n      - \"0\"" in blok
    a2 = json.loads((kok / "ayar.json").read_text())["modeller"]["ana"]
    assert a2["sunucu_baglam"] == a["baglam"] and a2["oncelik_destek"] is False and a2["motor"] == "llamacpp"
    import importlib as il
    sec = json.loads((kok / "durum" / "secim.json").read_text())
    kod = "import modeller,json; print(json.dumps([v['hf'] for v in modeller.indirilecek_modeller(modeller.jdosya(modeller.SECIM))]))"
    r = subprocess.run([sys.executable, "-c", kod], cwd=KURULUM, env=ortam(kok, BENGI_KURU=1), capture_output=True, text=True)
    hepsi = json.loads(r.stdout.strip().splitlines()[-1])
    assert hepsi[0] == "huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF" and sec["roller"]["ana"]["hf"] not in hepsi
    assert "Qwen/Qwen3-Embedding-0.6B-GGUF" in hepsi and "Qwen/Qwen3-Embedding-0.6B" not in hepsi


def test_llamacpp_48gb_q8(kok, hf):
    motor_yaz(kok, "llamacpp")
    p = plan_yap(kok, hf, 46068, "8.9", "deneme")
    assert p["servisler"]["ana"]["dosya"].endswith("-Q8_0.gguf") and p["servisler"]["ana"]["baglam"] >= 65536


def test_llamacpp_geri_dusus_vllm_hizli(kok, hf):
    motor_yaz(kok, "llamacpp")
    plan_yap(kok, hf, 32607, "12.0", "deneme")
    kod = "import modeller,sys; sys.exit(0 if modeller.llama_geri_dus('deneme') else 1)"
    r = subprocess.run([sys.executable, "-c", kod], cwd=KURULUM, env=ortam(kok, BENGI_KURU=1, HF_ENDPOINT=hf),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    p = json.loads((kok / "durum" / "plan.json").read_text())
    assert p["motor"] == "vllm_hizli" and "motor" not in p["servisler"]["ana"]
    assert all(v["hevesli"] for v in p["servisler"].values())
    assert p["servisler"]["ana"]["hf"] == "twolven/Qwen3.8-27B-abliterated-AWQ-MTP"


def test_vllm_hizli_hepsi_derlemesiz(kok, hf):
    motor_yaz(kok, "vllm_hizli")
    p = plan_yap(kok, hf, 97887, "12.0", "asil")
    assert p["motor"] == "vllm_hizli" and all(v["hevesli"] for v in p["servisler"].values())


# ----------------------------------------------------------------------------- kod deposu (depo.py, gözcü güncellemesi)
def _sahte_github(tmp_path, anahtar: str = "ghp_" + "a" * 36, kotu: bool = True):
    """Sahte GitHub API: /repos/s/lab/commits/main ve /repos/s/lab/tarball/<sha>. Anahtar zorunlu."""
    import io
    import tarfile
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    sha = "0123456789abcdef0123456789abcdef01234567"
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as t:
        def ekle(ad, icerik: bytes, kip=0o644):
            u = tarfile.TarInfo(ad); u.size = len(icerik); u.mode = kip
            t.addfile(u, io.BytesIO(icerik))
        ekle("s-lab-0123456/README.md", b"x")
        ekle("s-lab-0123456/sunucu/kurulum/kur.sh", b"#!/bin/bash\necho yeni-kur\n", 0o755)
        ekle("s-lab-0123456/sunucu/ajan/lab/yeni.py", b"YENI = 1\n")
        ekle("s-lab-0123456/sunucu/ajan/testler/test_x.py", b"x")
        if kotu:
            ekle("s-lab-0123456/sunucu/../../kacak.txt", b"x")
        u = tarfile.TarInfo("s-lab-0123456/sunucu/bag"); u.type = tarfile.SYMTYPE; u.linkname = "/etc/passwd"; t.addfile(u)
        ekle("s-lab-0123456/bengi/includes/laboratuvar.php", b"<?php")
    arsiv = tampon.getvalue()

    class I(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            if self.headers.get("Authorization") != "Bearer " + anahtar:
                self.send_response(401); self.end_headers(); return
            if self.path == "/repos/s/lab/commits/main":
                g = json.dumps({"sha": sha, "commit": {"message": "Ajan düzeltmesi\n\nayrıntı"}}).encode()
            elif self.path in (f"/repos/s/lab/tarball/{sha}", "/repos/s/lab/tarball/main"):
                g = arsiv
            else:
                self.send_response(404); self.end_headers(); return
            self.send_response(200); self.send_header("Content-Length", str(len(g))); self.end_headers()
            self.wfile.write(g)
    sunucu = ThreadingHTTPServer(("127.0.0.1", 0), I)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    return sunucu, f"http://127.0.0.1:{sunucu.server_address[1]}", sha, anahtar


def test_depo_guncelle_sunucu_klasorunu_kopyalar(kok, bengi, tmp_path):
    sunucu, api, sha, anahtar = _sahte_github(tmp_path)
    try:
        a = json.loads((kok / "ayar.json").read_text())
        a["depo"] = {"ad": "s/lab", "dal": "main", "anahtar": anahtar}
        (kok / "ayar.json").write_text(json.dumps(a))
        (kok / "kurulum").mkdir()
        (kok / "kurulum" / "kur.sh").write_text("eski")
        r = subprocess.run([sys.executable, str(KURULUM / "depo.py"), "guncelle", "--kurmadan"],
                           env=ortam(kok, BENGI_GITHUB_API=api), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr + r.stdout
        assert "yeni-kur" in (kok / "kurulum" / "kur.sh").read_text()
        assert os.access(kok / "kurulum" / "kur.sh", os.X_OK)
        assert (kok / "ajan" / "lab" / "yeni.py").exists()
        assert not (kok / "ajan" / "testler").exists() and not (kok / "bag").exists()
        assert not (tmp_path / "kacak.txt").exists() and not (kok.parent / "kacak.txt").exists()
        assert not (kok / "README.md").exists() and not (kok / "bengi").exists()
        d = json.loads((kok / "durum" / "kurulum.json").read_text())
        assert d["kod"]["sha"] == sha and d["kod"]["depo"] == "s/lab"
        o = [x["govde"] for x in olaylar(bengi) if x["govde"].get("adim") == "guncelleme"]
        assert [x["durum"] for x in o] == ["basladi", "tamam"] and "0123456" in o[1]["mesaj"]
        assert anahtar not in bengi["olay"].read_text()
        # Yanlış anahtar: net uyarı, dosyalara dokunulmaz
        a["depo"]["anahtar"] = "ghp_" + "b" * 36
        (kok / "ayar.json").write_text(json.dumps(a))
        r = subprocess.run([sys.executable, str(KURULUM / "depo.py"), "guncelle", "--kurmadan"],
                           env=ortam(kok, BENGI_GITHUB_API=api), capture_output=True, text=True)
        assert r.returncode == 1 and "reddetti" in r.stdout
        assert olaylar(bengi)[-1]["govde"]["durum"] == "uyari"
    finally:
        sunucu.shutdown()


def test_gozcu_bengi_isterse_guncellemeyi_baslatir(kok, bengi, tmp_path):
    istek = {"id": "abc", "depo": {"ad": "s/lab", "dal": "main", "anahtar": "ghp_" + "c" * 36}}
    Path(str(bengi["olay"]) + ".guncelle").write_text(json.dumps(istek))
    kod = (f"import sys; sys.path.insert(0, {str(KURULUM)!r}); import gozcu; from pathlib import Path; "
           f"gozcu.KILIT = Path({str(tmp_path / 'kilit')!r}); sys.exit(gozcu.main())")
    r = subprocess.run([sys.executable, "-c", kod], env=ortam(kok, BENGI_KURU=1), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    g = (kok / "gunluk" / "gozcu.log").read_text()
    assert "kod güncellemesi istedi: s/lab" in g and "[kuru] depo.py guncelle" in g
    assert "ghp_" not in g
    # İkinci çalışmada istek yok: normal denetime devam eder
    r = subprocess.run([sys.executable, "-c", kod], env=ortam(kok, BENGI_KURU=1), capture_output=True, text=True)
    assert r.returncode == 0 and (kok / "durum" / "gozcu.json").exists()
