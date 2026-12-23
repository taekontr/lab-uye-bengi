#!/usr/bin/env python3
"""Gözcü: systemd zamanlayıcısıyla dakikada bir çalışır (bengi-lab-gozcu.timer).

- vLLM servislerinin /health ucu, ajanın /api/saglik ucu, SearXNG ve Caddy kapları denetlenir.
- Düşen kap yeniden açılır (bekleme süreleriyle; model yüklenirken dokunulmaz).
- Ana model 3 dakikadır cevap vermiyorsa durum/yedek.json yazılır: {"yedek": true, ...}; düzelince false.
- Ajana ulaşılamıyorsa gözcü kendi kısa nabzını Bengi'ye (kopru.php, eylem nabiz) gönderir; ajan çalışırken
  nabzı zaten ajan gönderir. Kişisel içerik hiçbir yere yazılmaz.
- Bengi'de "Depodan güncelle"ye basıldıysa (kopru eylem guncelleme) depo bilgisini ayar.json'a yazar ve depo.py'yi
  ayrı bir systemd birimi (bengi-lab-guncelle) olarak başlatır: kod GitHub deposundan gelir, değişen adımlar yeniden kurulur.
- Kurulum çalışırken ya da kapanıştan sonra hiçbir şey yapmaz.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
import ayar_arac  # noqa: E402
import kopru  # noqa: E402

KOK = Path(os.environ.get("BENGI_LAB_KOK", "/opt/bengi-lab"))
DURUM = KOK / "durum"
DURUM_DOSYASI = DURUM / "gozcu.json"
YEDEK_DOSYASI = DURUM / "yedek.json"
GUNLUK = KOK / "gunluk" / "gozcu.log"
KILIT = Path("/run/lock/bengi-lab-kur.lock") if Path("/run/lock").is_dir() else KOK / ".kur.lock"
COMPOSE_M = KOK / "compose" / "modeller.yml"
COMPOSE_H = KOK / "compose" / "hizmetler.yml"

YEDEK_SN = 180           # ana model bu kadar cevapsızsa yedeğe geç
YUKLEME_SN = 1500        # yeni açılan vLLM kabına bu kadar dokunma (model yükleniyor)
SAGLIKSIZ_SN = 240       # çalışan ama cevapsız kap bu kadar sonra yeniden başlatılır
BEKLEME_SN = 300         # aynı servisi iki yeniden başlatma arası en az
AJAN_BEKLEME_SN = 120


def kayit(mesaj: str) -> None:
    GUNLUK.parent.mkdir(parents=True, exist_ok=True)
    with GUNLUK.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + mesaj + "\n")


def kurulum_calisiyor() -> bool:
    try:
        fd = os.open(str(KILIT), os.O_RDONLY | os.O_CREAT, 0o600)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def http_tamam(url: str, zaman: float = 5) -> tuple[bool, dict | None]:
    try:
        with urllib.request.urlopen(url, timeout=zaman) as r:
            govde = r.read(200_000)
            try:
                return r.status == 200, json.loads(govde or b"{}")
            except Exception:
                return r.status == 200, None
    except Exception:
        return False, None


def calistir(*arg: str, zaman: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(arg), capture_output=True, text=True, timeout=zaman)
    except Exception as e:  # zaman aşımı ya da komut yok
        return subprocess.CompletedProcess(list(arg), 1, "", str(e))


KURU = os.environ.get("BENGI_KURU") == "1"


def eylem(*arg: str, zaman: int = 120) -> None:
    """Sistemi değiştiren komut; kuru kipte yalnız günlüğe yazılır."""
    if KURU:
        kayit("[kuru] " + " ".join(arg))
        return
    calistir(*arg, zaman=zaman)


def kap_bilgisi(ad: str) -> dict:
    r = calistir("docker", "inspect", "-f", "{{json .State}}", ad, zaman=20)
    if r.returncode != 0:
        return {"Status": "yok"}
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"Status": "bilinmiyor"}


def baslama_zamani(state: dict) -> float:
    """Docker StartedAt (ör. 2026-12-23T01:30:12.123456789Z) → unix zamanı."""
    from calendar import timegm
    try:
        return float(timegm(time.strptime(str(state.get("StartedAt") or "")[:19], "%Y-%m-%dT%H:%M:%S")))
    except Exception:
        return 0.0


def durum_oku() -> dict:
    try:
        return json.loads(DURUM_DOSYASI.read_text(encoding="utf-8"))
    except Exception:
        return {}


def yedek_yaz(yedek: bool, neden: str = "") -> None:
    onceki = {}
    try:
        onceki = json.loads(YEDEK_DOSYASI.read_text(encoding="utf-8"))
    except Exception:
        pass
    if bool(onceki.get("yedek")) == yedek and onceki:
        return
    ayar_arac.yaz_atomik(str(YEDEK_DOSYASI), {"yedek": yedek, "neden": neden, "zaman": int(time.time())}, 0o644)
    kayit(("ana model düştü, yedeğe geçiş önerildi: " + neden) if yedek else "ana model yeniden hazır, yedek kapandı")


def vllm_denetle(d: dict, simdi: float) -> dict:
    plan = {}
    try:
        plan = json.loads((DURUM / "plan.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    saglik: dict[str, str] = {}
    sv = d.setdefault("servisler", {})
    for rol, s in (plan.get("servisler") or {}).items():
        st = sv.setdefault(rol, {})
        ok, _ = http_tamam(f"http://127.0.0.1:{s['port']}/health")
        if ok:
            if st.get("ilk_hata"):
                kayit(f"{rol} yeniden hazır")
            st["ilk_hata"] = None
            saglik[rol] = "tamam"
            if rol == "ana":
                yedek_yaz(False)
            continue
        st["ilk_hata"] = st.get("ilk_hata") or simdi
        sure = simdi - st["ilk_hata"]
        saglik[rol] = f"hata: {int(sure)} sn cevapsız"
        kap = kap_bilgisi(f"bengi-lab-{rol}")
        durum = kap.get("Status")
        son = float(st.get("son_yeniden") or 0)
        if rol == "ana" and sure >= YEDEK_SN:
            yedek_yaz(True, f"ana model {int(sure)} saniyedir cevap vermiyor")
        if simdi - son < BEKLEME_SN:
            continue
        if durum in ("exited", "dead", "yok", "created"):
            kayit(f"{rol} kabı {durum}; yeniden açılıyor")
            eylem("docker", "compose", "-p", "bengi-lab-modeller", "-f", str(COMPOSE_M), "up", "-d", "--no-deps", rol)
            st["son_yeniden"] = simdi
        elif durum == "running":
            yas = simdi - baslama_zamani(kap)
            if yas > YUKLEME_SN and sure >= SAGLIKSIZ_SN:
                kayit(f"{rol} çalışıyor ama {int(sure)} sn cevapsız; yeniden başlatılıyor")
                eylem("docker", "restart", f"bengi-lab-{rol}")
                st["son_yeniden"] = simdi
    return saglik


TUNEL_BIRIMI = Path("/etc/systemd/system/bengi-lab-tunel.service")
TUNEL_METRIK = "http://127.0.0.1:20241/quicktunnel"


def tunel_kipi() -> bool:
    return TUNEL_BIRIMI.exists() and str(ayar_arac.al(ayar_arac.ayar(), "erisim_gercek", "")) == "tunel"


def tunel_denetle(d: dict, simdi: float) -> dict:
    """Tünel kipinde: servis ayakta mı, adres değişti mi. Değiştiyse ayara yazılır, Bengi'ye bildirilir, ajan yenilenir."""
    st = d.setdefault("servisler", {}).setdefault("tunel", {})
    etkin = calistir("systemctl", "is-active", "bengi-lab-tunel", zaman=10).stdout.strip() == "active"
    if not etkin:
        if simdi - float(st.get("son_yeniden") or 0) >= 60:
            kayit("tünel kapalı; yeniden açılıyor")
            eylem("systemctl", "restart", "bengi-lab-tunel", zaman=30)
            st["son_yeniden"] = simdi
        return {"tunel": "hata: kapalı"}
    ok, cevap = http_tamam(TUNEL_METRIK, zaman=5)
    ad = str((cevap or {}).get("hostname") or "") if ok else ""
    if not ad:
        return {"tunel": "hata: adres yok"}
    yeni = "https://" + ad
    ayar = ayar_arac.ayar()
    if str(ayar.get("adres") or "") != yeni:
        kayit(f"tünel adresi değişti: {yeni}")
        if not KURU:
            ayar_arac.kalici("adres", yeni)
            ayar = ayar_arac.ayar()
            kopru.gonder("adres", {"url": yeni, "surum": str(ayar_arac.durum().get("ajan_surum") or "")}, deneme=2, ayar=ayar)
            eylem("systemctl", "restart", "--no-block", "bengi-lab-ajan", zaman=30)
    return {"tunel": "tamam"}


def hizmet_denetle(d: dict, simdi: float) -> dict:
    saglik = {}
    kaplar = [("bengi-lab-searxng", "searxng")]
    if tunel_kipi():
        saglik.update(tunel_denetle(d, simdi))
    else:
        kaplar.append(("bengi-lab-caddy", "caddy"))
    for ad, servis in kaplar:
        kap = kap_bilgisi(ad)
        if kap.get("Status") == "running":
            saglik[servis] = "tamam"
            continue
        saglik[servis] = f"hata: {kap.get('Status')}"
        st = d.setdefault("servisler", {}).setdefault(servis, {})
        if COMPOSE_H.exists() and simdi - float(st.get("son_yeniden") or 0) >= BEKLEME_SN:
            kayit(f"{servis} kabı {kap.get('Status')}; yeniden açılıyor")
            eylem("docker", "compose", "-p", "bengi-lab-hizmet", "-f", str(COMPOSE_H), "up", "-d", servis)
            st["son_yeniden"] = simdi
    return saglik


def gpu_durumu() -> dict:
    r = calistir("nvidia-smi", "--query-gpu=memory.total,memory.used,utilization.gpu", "--format=csv,noheader,nounits",
                 zaman=15)
    try:
        t, k, y = [int(float(x)) for x in r.stdout.splitlines()[0].split(",")]
        return {"bellek_mb": t, "kullanim_mb": k, "yuzde": y}
    except Exception:
        return {}


def ram_durumu() -> dict:
    try:
        m = {}
        for satir in Path("/proc/meminfo").read_text().splitlines():
            k, v = satir.split(":", 1)
            m[k] = int(v.split()[0]) // 1024
        return {"toplam_mb": m.get("MemTotal", 0), "bos_mb": m.get("MemAvailable", 0)}
    except Exception:
        return {}


def guncelleme_denetle() -> bool:
    """Bengi'de güncelleme istendiyse başlatır; başlattıysa True."""
    if calistir("systemctl", "is-active", "--quiet", "bengi-lab-guncelle", zaman=10).returncode == 0:
        return True
    kod = ayar_arac.durum().get("kod") or ayar_arac.oku(str(DURUM / "kod_ilk.json"))
    yanit = kopru.gonder("guncelleme", {"sha": str(kod.get("sha") or "")[:40]}, deneme=1)
    istek = (yanit or {}).get("guncelle")
    if not isinstance(istek, dict) or not isinstance(istek.get("depo"), dict):
        return False
    depo = {k: str(istek["depo"].get(k) or "") for k in ("ad", "dal", "anahtar")}
    kayit(f"Bengi kod güncellemesi istedi: {depo['ad']} ({depo['dal'] or 'main'})")
    if KURU:
        kayit("[kuru] depo.py guncelle")
        return True
    ayar_arac.kalici("depo", depo)
    komut = ["/usr/bin/python3", str(BURASI / "depo.py"), "guncelle"]
    if Path("/run/systemd/system").is_dir():
        calistir("systemctl", "reset-failed", "bengi-lab-guncelle", zaman=10)
        r = calistir("systemd-run", "--quiet", "--unit=bengi-lab-guncelle", "--collect",
                     f"--setenv=BENGI_LAB_KOK={KOK}", *komut, zaman=30)
        if r.returncode == 0:
            return True
        kayit("systemd-run başarısız: " + (r.stderr or "").strip()[:300])
    subprocess.Popen(komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=dict(os.environ, BENGI_LAB_KOK=str(KOK)))
    return True


def main() -> int:
    if kurulum_calisiyor() or (DURUM / "kapaniyor").exists() or (DURUM / "kapandi").exists():
        return 0
    try:
        if guncelleme_denetle():
            return 0
    except Exception as e:  # güncelleme denetimi gözcünün asıl işini durdurmasın
        kayit(f"güncelleme denetimi hata: {type(e).__name__}")
    simdi = time.time()
    d = durum_oku()
    saglik = vllm_denetle(d, simdi)
    saglik.update(hizmet_denetle(d, simdi))
    ok, cevap = http_tamam("http://127.0.0.1:7000/api/saglik", zaman=10)
    aj = d.setdefault("ajan", {})
    if ok:
        if aj.get("ilk_hata"):
            kayit("ajan yeniden hazır")
        aj["ilk_hata"] = None
    else:
        aj["ilk_hata"] = aj.get("ilk_hata") or simdi
        if simdi - float(aj.get("son_yeniden") or 0) >= AJAN_BEKLEME_SN:
            kayit("ajan cevap vermiyor; yeniden başlatılıyor")
            eylem("systemctl", "restart", "--no-block", "bengi-lab-ajan", zaman=30)
            aj["son_yeniden"] = simdi
        # Ajan nabız atamıyor: Bengi'ye kısa nabız
        ayar = ayar_arac.ayar()
        saglik["ajan"] = f"hata: {int(simdi - aj['ilk_hata'])} sn cevapsız"
        nabiz = {"model": {"ad": ((ayar.get("modeller") or {}).get("ana") or {}).get("hf", ""),
                           "hazir": saglik.get("ana") == "tamam", "tok_sn": 0, "bekleyen": 0, "calisan": 0},
                 "gpu": gpu_durumu(), "ram": ram_durumu(), "saglik": saglik, "gozcu": True,
                 "surum": str(ayar_arac.durum().get("ajan_surum") or ""), "acik_sn": 0}
        yanit = kopru.gonder("nabiz", {"durum": nabiz}, deneme=1, ayar=ayar)
        komutlar = (yanit or {}).get("komutlar") or []
        if "kapat" in komutlar and not (DURUM / "kapaniyor").exists():
            kayit("Bengi kapanış istedi (ajan çalışmıyor); kapanış başlatılıyor")
            if KURU:
                kayit("[kuru] kapat.sh --evet")
            else:
                subprocess.Popen(["/bin/bash", str(BURASI / "kapat.sh"), "--evet"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    d["son"] = int(simdi)
    d["saglik"] = saglik
    ayar_arac.yaz_atomik(str(DURUM_DOSYASI), d, 0o644)
    return 0


if __name__ == "__main__":
    sys.exit(main())
