"""Veri katmanı: SQLite (WAL), tek tablo Kayit modeli + FTS5 arama + eşitleme izleme.

Kurallar:
- Her okuma ve yazma user_id ile süzülür. Yönetici için ayrı bir yol yoktur; yönetim yalnız sayıları görür.
- Her yazma `degisim` sayacını artırır ve `esitlendi=0` yapar; eşitleyici bunları Bengi'ye taşır.
- `guncelleme` aynı kayıt için hep kesin artar (Bengi "son yazan kazanır" kuralı için).
"""
from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

TURLER = ("proje", "sohbet", "mesaj", "tuval", "dosya", "not", "sonuc", "gece", "beceri")
SURUM_SAKLA = 20

_SEMA = """
CREATE TABLE IF NOT EXISTS kayit (
  kimlik TEXT PRIMARY KEY,
  tur TEXT NOT NULL,
  ust TEXT,
  user_id INTEGER NOT NULL,
  veri TEXT NOT NULL,
  silindi INTEGER NOT NULL DEFAULT 0,
  guncelleme TEXT NOT NULL,
  kaynak TEXT NOT NULL DEFAULT 'gpu',
  sira INTEGER,
  olusturma TEXT NOT NULL,
  degisim INTEGER NOT NULL DEFAULT 0,
  esitlendi INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_kayit_kullanici ON kayit(user_id, tur, silindi);
CREATE INDEX IF NOT EXISTS ix_kayit_ust ON kayit(user_id, ust, tur);
CREATE INDEX IF NOT EXISTS ix_kayit_esit ON kayit(esitlendi, degisim);
CREATE TABLE IF NOT EXISTS meta (anahtar TEXT PRIMARY KEY, deger TEXT);
CREATE TABLE IF NOT EXISTS sayac (user_id INTEGER NOT NULL, gun TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,
                                  PRIMARY KEY (user_id, gun));
CREATE VIRTUAL TABLE IF NOT EXISTS ara_fts USING fts5(
  metin, kimlik UNINDEXED, user_id UNINDEXED, sohbet UNINDEXED, tur UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2');
"""


def yeni_kimlik() -> str:
    return uuid.uuid4().hex


def simdi_iso(dt: Optional[datetime] = None) -> str:
    dt = dt or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def iso_coz(s: str) -> Optional[datetime]:
    if not s:
        return None
    s = str(s).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def iso_normal(s: str) -> str:
    dt = iso_coz(s)
    return simdi_iso(dt) if dt else simdi_iso()


class YetkiHatasi(Exception):
    """Kayıt başka bir kullanıcıya ait ya da yok."""


class Depo:
    def __init__(self, veri_dizini: str | Path):
        self.dizin = Path(veri_dizini)
        self.dizin.mkdir(parents=True, exist_ok=True)
        self.yol = self.dizin / "lab.sqlite3"
        self._kilit = threading.RLock()
        self._db = sqlite3.connect(str(self.yol), check_same_thread=False, isolation_level=None, timeout=30)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("PRAGMA foreign_keys=OFF")
        self._db.executescript(_SEMA)
        r = self._db.execute("SELECT COALESCE(MAX(degisim), 0) FROM kayit").fetchone()
        self._sayac = int(r[0])

    # ------------------------------------------------------------------ altyapı
    async def _calis(self, fn, *a, **k):
        return await asyncio.to_thread(self._kilitli, fn, *a, **k)

    def _kilitli(self, fn, *a, **k):
        with self._kilit:
            return fn(*a, **k)

    def kapat(self) -> None:
        with self._kilit:
            try:
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
            self._db.close()

    @staticmethod
    def _satir(r: sqlite3.Row) -> dict:
        return {"tur": r["tur"], "kimlik": r["kimlik"], "ust": r["ust"], "user_id": r["user_id"],
                "veri": json.loads(r["veri"]), "silindi": bool(r["silindi"]), "guncelleme": r["guncelleme"],
                "kaynak": r["kaynak"]}

    def _yaz_s(self, kimlik: str, tur: str, ust: Optional[str], user_id: int, veri: dict, *,
               silindi: bool = False, kaynak: str = "gpu", sira: Optional[int] = None) -> dict:
        eski = self._db.execute("SELECT user_id, guncelleme, olusturma FROM kayit WHERE kimlik=?", (kimlik,)).fetchone()
        if eski is not None and int(eski["user_id"]) != int(user_id):
            raise YetkiHatasi(kimlik)
        simdi = datetime.now(timezone.utc)
        simdi = simdi.replace(microsecond=(simdi.microsecond // 1000) * 1000)
        if eski is not None:
            onceki = iso_coz(eski["guncelleme"])
            if onceki and simdi <= onceki:
                simdi = onceki + timedelta(milliseconds=1)
        g = simdi_iso(simdi)
        olusturma = eski["olusturma"] if eski is not None else g
        self._sayac += 1
        self._db.execute(
            "INSERT INTO kayit (kimlik, tur, ust, user_id, veri, silindi, guncelleme, kaynak, sira, olusturma, degisim, esitlendi)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,0)"
            " ON CONFLICT(kimlik) DO UPDATE SET tur=excluded.tur, ust=excluded.ust, veri=excluded.veri,"
            " silindi=excluded.silindi, guncelleme=excluded.guncelleme, kaynak=excluded.kaynak, sira=excluded.sira,"
            " degisim=excluded.degisim, esitlendi=0",
            (kimlik, tur, ust, user_id, json.dumps(veri, ensure_ascii=False), int(silindi), g, kaynak, sira, olusturma,
             self._sayac))
        self._fts_guncelle(kimlik, tur, ust, user_id, veri, silindi)
        return {"tur": tur, "kimlik": kimlik, "ust": ust, "user_id": user_id, "veri": veri, "silindi": silindi,
                "guncelleme": g, "kaynak": kaynak}

    def _fts_guncelle(self, kimlik, tur, ust, user_id, veri, silindi) -> None:
        if tur not in ("mesaj", "sohbet"):
            return
        self._db.execute("DELETE FROM ara_fts WHERE kimlik=?", (kimlik,))
        if silindi:
            return
        if tur == "mesaj":
            metin = str(veri.get("icerik") or "")
            sohbet = ust
        else:
            metin = str(veri.get("baslik") or "")
            sohbet = kimlik
        if metin.strip():
            self._db.execute("INSERT INTO ara_fts (metin, kimlik, user_id, sohbet, tur) VALUES (?,?,?,?,?)",
                             (metin[:200_000], kimlik, user_id, sohbet, tur))

    def _getir_s(self, user_id: int, kimlik: str, tur: Optional[str] = None, silinmis: bool = False) -> Optional[dict]:
        q = "SELECT * FROM kayit WHERE kimlik=? AND user_id=?"
        p: list = [kimlik, user_id]
        if tur:
            q += " AND tur=?"
            p.append(tur)
        if not silinmis:
            q += " AND silindi=0"
        r = self._db.execute(q, p).fetchone()
        return self._satir(r) if r else None

    def _liste_s(self, user_id: int, tur: str, ust: Any = ..., sinir: int = 10000, sirala: str = "guncelleme DESC") -> list[dict]:
        q = "SELECT * FROM kayit WHERE user_id=? AND tur=? AND silindi=0"
        p: list = [user_id, tur]
        if ust is not ...:
            if ust is None:
                q += " AND ust IS NULL"
            else:
                q += " AND ust=?"
                p.append(ust)
        q += f" ORDER BY {sirala} LIMIT ?"
        p.append(int(sinir))
        return [self._satir(r) for r in self._db.execute(q, p).fetchall()]

    def _guncelle_s(self, user_id: int, kimlik: str, tur: str, degisiklik: dict, ust: Any = ...) -> Optional[dict]:
        k = self._getir_s(user_id, kimlik, tur)
        if not k:
            return None
        veri = dict(k["veri"])
        veri.update(degisiklik)
        sira = veri.get("sira") if tur == "mesaj" else None
        return self._yaz_s(kimlik, tur, k["ust"] if ust is ... else ust, user_id, veri, sira=sira)

    def _sil_s(self, user_id: int, kimlik: str, tur: str) -> bool:
        k = self._getir_s(user_id, kimlik, tur)
        if not k:
            return False
        self._yaz_s(kimlik, tur, k["ust"], user_id, k["veri"], silindi=True,
                    sira=k["veri"].get("sira") if tur == "mesaj" else None)
        return True

    # ------------------------------------------------------------------ meta / sayaç
    async def meta_oku(self, anahtar: str, varsayilan: Optional[str] = None) -> Optional[str]:
        def f():
            r = self._db.execute("SELECT deger FROM meta WHERE anahtar=?", (anahtar,)).fetchone()
            return r[0] if r else varsayilan
        return await self._calis(f)

    async def meta_yaz(self, anahtar: str, deger: Optional[str]) -> None:
        def f():
            if deger is None:
                self._db.execute("DELETE FROM meta WHERE anahtar=?", (anahtar,))
            else:
                self._db.execute("INSERT INTO meta (anahtar, deger) VALUES (?,?) ON CONFLICT(anahtar) DO UPDATE SET deger=excluded.deger",
                                 (anahtar, deger))
        await self._calis(f)

    async def sayac_oku(self, user_id: int, gun: str) -> int:
        def f():
            r = self._db.execute("SELECT n FROM sayac WHERE user_id=? AND gun=?", (user_id, gun)).fetchone()
            return int(r[0]) if r else 0
        return await self._calis(f)

    async def sayac_artir(self, user_id: int, gun: str) -> int:
        def f():
            self._db.execute("INSERT INTO sayac (user_id, gun, n) VALUES (?,?,1) ON CONFLICT(user_id, gun) DO UPDATE SET n=n+1",
                             (user_id, gun))
            return int(self._db.execute("SELECT n FROM sayac WHERE user_id=? AND gun=?", (user_id, gun)).fetchone()[0])
        return await self._calis(f)

    # ------------------------------------------------------------------ proje
    async def proje_olustur(self, user_id: int, ad: str, talimat: str = "", renk: Optional[str] = None) -> dict:
        return await self._calis(self._yaz_s, yeni_kimlik(), "proje", None, user_id,
                                 {"ad": ad, "talimat": talimat, "renk": renk, "sabit": False})

    async def projeler(self, user_id: int) -> list[dict]:
        return await self._calis(self._liste_s, user_id, "proje")

    async def proje_getir(self, user_id: int, kimlik: str) -> Optional[dict]:
        return await self._calis(self._getir_s, user_id, kimlik, "proje")

    async def proje_guncelle(self, user_id: int, kimlik: str, alanlar: dict) -> Optional[dict]:
        izinli = {k: v for k, v in alanlar.items() if k in ("ad", "talimat", "renk", "sabit")}
        return await self._calis(self._guncelle_s, user_id, kimlik, "proje", izinli)

    async def proje_sil(self, user_id: int, kimlik: str) -> bool:
        """Proje silinir; sohbetleri ve dosyaları projesiz kalır (hiçbir şey kaybolmaz)."""
        def f():
            if not self._sil_s(user_id, kimlik, "proje"):
                return False
            for tur in ("sohbet", "dosya"):
                for k in self._liste_s(user_id, tur, ust=kimlik):
                    v = dict(k["veri"])
                    v["proje"] = None
                    self._yaz_s(k["kimlik"], tur, None, user_id, v)
            return True
        return await self._calis(f)

    # ------------------------------------------------------------------ not / sonuç
    async def not_oku(self, user_id: int, proje: str) -> str:
        def f():
            k = self._getir_s(user_id, f"{proje}n", "not")
            return str(k["veri"].get("metin", "")) if k else ""
        return await self._calis(f)

    async def not_yaz(self, user_id: int, proje: str, metin: str) -> None:
        def f():
            p = self._getir_s(user_id, proje, "proje")
            if not p:
                raise YetkiHatasi(proje)
            self._yaz_s(f"{proje}n", "not", proje, user_id, {"proje": proje, "metin": metin})
        await self._calis(f)

    async def sonuc_ekle(self, user_id: int, proje: str, sohbet: str, mesaj: Optional[str], baslik: str, ifade: str,
                         rozet: str, kanit: str) -> dict:
        if rozet not in ("hesaplandi", "ispatlandi", "dogrulanmadi"):
            rozet = "dogrulanmadi"
        return await self._calis(self._yaz_s, yeni_kimlik(), "sonuc", proje, user_id,
                                 {"proje": proje, "sohbet": sohbet, "mesaj": mesaj, "baslik": baslik, "ifade": ifade,
                                  "rozet": rozet, "kanit": kanit})

    async def sonuclar(self, user_id: int, proje: Optional[str]) -> list[dict]:
        """proje None ise kişinin bütün sonuçları."""
        return await self._calis(self._liste_s, user_id, "sonuc", proje if proje else ..., 5000, "olusturma ASC")

    async def son_sonuc_zamani(self, user_id: int, proje: Optional[str]) -> Optional[str]:
        def f():
            q = "SELECT MAX(olusturma) FROM kayit WHERE user_id=? AND tur='sonuc' AND silindi=0"
            p: list = [user_id]
            if proje:
                q += " AND ust=?"
                p.append(proje)
            r = self._db.execute(q, p).fetchone()
            return r[0] if r else None
        return await self._calis(f)

    # ------------------------------------------------------------------ sohbet / mesaj
    async def sohbet_olustur(self, user_id: int, proje: Optional[str], baslik: str = "", effort: str = "normal",
                             dal_kaynak: Optional[dict] = None) -> dict:
        def f():
            if proje and not self._getir_s(user_id, proje, "proje"):
                raise YetkiHatasi(proje)
            return self._yaz_s(yeni_kimlik(), "sohbet", proje, user_id,
                               {"baslik": baslik or "Yeni sohbet", "proje": proje, "sabit": False, "effort": effort,
                                "dal_kaynak": dal_kaynak, "son_mesaj_at": simdi_iso()})
        return await self._calis(f)

    async def sohbetler(self, user_id: int, proje: Any = ..., sinir: int = 200) -> list[dict]:
        def f():
            q = "SELECT * FROM kayit WHERE user_id=? AND tur='sohbet' AND silindi=0"
            p: list = [user_id]
            if proje is not ...:
                if proje is None:
                    q += " AND ust IS NULL"
                else:
                    q += " AND ust=?"
                    p.append(proje)
            q += (" ORDER BY COALESCE(json_extract(veri,'$.sabit'),0) DESC,"
                  " COALESCE(json_extract(veri,'$.son_mesaj_at'), guncelleme) DESC LIMIT ?")
            p.append(int(sinir))
            return [self._satir(r) for r in self._db.execute(q, p).fetchall()]
        return await self._calis(f)

    async def sohbet_getir(self, user_id: int, kimlik: str) -> Optional[dict]:
        return await self._calis(self._getir_s, user_id, kimlik, "sohbet")

    async def sohbet_guncelle(self, user_id: int, kimlik: str, alanlar: dict) -> Optional[dict]:
        def f():
            izinli = {k: v for k, v in alanlar.items() if k in ("baslik", "sabit", "proje", "effort", "son_mesaj_at")}
            ust = ...
            if "proje" in izinli:
                if izinli["proje"] and not self._getir_s(user_id, izinli["proje"], "proje"):
                    raise YetkiHatasi(str(izinli["proje"]))
                ust = izinli["proje"] or None
            return self._guncelle_s(user_id, kimlik, "sohbet", izinli, ust=ust)
        return await self._calis(f)

    async def sohbet_sil(self, user_id: int, kimlik: str) -> bool:
        return await self._calis(self._sil_s, user_id, kimlik, "sohbet")

    def _sonraki_sira_s(self, sohbet: str) -> int:
        r = self._db.execute("SELECT COALESCE(MAX(sira), 0) FROM kayit WHERE tur='mesaj' AND ust=?", (sohbet,)).fetchone()
        return int(r[0]) + 1

    async def mesaj_ekle(self, user_id: int, sohbet: str, veri: dict, sira: Optional[int] = None,
                         kimlik: Optional[str] = None) -> dict:
        def f():
            s = self._getir_s(user_id, sohbet, "sohbet")
            if not s:
                raise YetkiHatasi(sohbet)
            v = {"rol": "kullanici", "icerik": "", "dusunce": "", "araclar": [], "ekler": [], "kaynaklar": [],
                 "effort": None, "model": None, "kullanim": None, "sure_ms": None, "durum": "tamam"}
            v.update(veri)
            v["sira"] = sira if sira is not None else self._sonraki_sira_s(sohbet)
            k = self._yaz_s(kimlik or yeni_kimlik(), "mesaj", sohbet, user_id, v, sira=v["sira"])
            sv = dict(s["veri"])
            sv["son_mesaj_at"] = k["guncelleme"]
            self._yaz_s(sohbet, "sohbet", s["ust"], user_id, sv)
            return k
        return await self._calis(f)

    async def mesaj_guncelle(self, user_id: int, kimlik: str, alanlar: dict) -> Optional[dict]:
        return await self._calis(self._guncelle_s, user_id, kimlik, "mesaj", alanlar)

    async def mesaj_getir(self, user_id: int, kimlik: str) -> Optional[dict]:
        return await self._calis(self._getir_s, user_id, kimlik, "mesaj")

    async def mesajlar(self, user_id: int, sohbet: str) -> list[dict]:
        return await self._calis(self._liste_s, user_id, "mesaj", sohbet, 100000, "sira ASC, olusturma ASC")

    async def mesajlari_kes(self, user_id: int, sohbet: str, sira_baslangic: int) -> int:
        """sira >= sira_baslangic olan mesajları siler (silindi işaretli kalır, eşitlenir)."""
        def f():
            n = 0
            for k in self._liste_s(user_id, "mesaj", sohbet, 100000, "sira ASC"):
                if int(k["veri"].get("sira") or 0) >= sira_baslangic:
                    self._yaz_s(k["kimlik"], "mesaj", sohbet, user_id, k["veri"], silindi=True, sira=k["veri"].get("sira"))
                    n += 1
            return n
        return await self._calis(f)

    async def dal_ac(self, user_id: int, sohbet: str, mesaj: str) -> dict:
        def f():
            s = self._getir_s(user_id, sohbet, "sohbet")
            m = self._getir_s(user_id, mesaj, "mesaj")
            if not s or not m or m["ust"] != sohbet:
                raise YetkiHatasi(mesaj)
            sv = s["veri"]
            yeni = self._yaz_s(yeni_kimlik(), "sohbet", s["ust"], user_id,
                               {"baslik": f"{sv.get('baslik') or 'Sohbet'} (dal)", "proje": sv.get("proje"),
                                "sabit": False, "effort": sv.get("effort", "normal"),
                                "dal_kaynak": {"sohbet": sohbet, "mesaj": mesaj}, "son_mesaj_at": simdi_iso()})
            sinir = int(m["veri"].get("sira") or 0)
            sira = 0
            for k in self._liste_s(user_id, "mesaj", sohbet, 100000, "sira ASC, olusturma ASC"):
                if int(k["veri"].get("sira") or 0) > sinir:
                    break
                sira += 1
                v = dict(k["veri"])
                v["sira"] = sira
                self._yaz_s(yeni_kimlik(), "mesaj", yeni["kimlik"], user_id, v, sira=sira)
            return yeni
        return await self._calis(f)

    # ------------------------------------------------------------------ tuval
    async def tuval_kaydet(self, kullanici_id: int, sohbet: str, tur: str, ad: str, icerik: str,
                           dil: str = "", meta: Optional[dict] = None, kimlik: Optional[str] = None) -> dict:
        def f():
            zaman = simdi_iso()
            eski = self._getir_s(kullanici_id, kimlik, "tuval") if kimlik else None
            if eski:
                v = dict(eski["veri"])
                surum = int(v.get("surum") or 1) + 1
                surumler = list(v.get("surumler") or [])
            else:
                v = {}
                surum = 1
                surumler = []
            surumler.append({"surum": surum, "icerik": icerik, "zaman": zaman})
            surumler = surumler[-SURUM_SAKLA:]
            v.update({"sohbet": sohbet if sohbet else v.get("sohbet"), "tur": tur or v.get("tur", "belge"),
                      "ad": ad or v.get("ad", ""), "surum": surum, "icerik": icerik,
                      "dil": dil if dil else v.get("dil", ""),
                      "meta": meta if meta is not None else v.get("meta", {}), "surumler": surumler})
            # Yeni öğe için çağıranın verdiği kimlik de kabul edilir (CAD önce kimliği alıp dosyaları ona göre adlandırır);
            # başka bir kullanıcının kaydına denk gelirse _yaz_s YetkiHatasi atar.
            gecerli = bool(kimlik) and re.fullmatch(r"[0-9a-f]{32}", str(kimlik)) is not None
            k = kimlik if (eski or gecerli) else yeni_kimlik()
            return self._yaz_s(k, "tuval", v.get("sohbet"), kullanici_id, v)
        return await self._calis(f)

    async def tuval_getir(self, kullanici_id: int, kimlik: str, surum: Optional[int] = None) -> Optional[dict]:
        k = await self._calis(self._getir_s, kullanici_id, kimlik, "tuval")
        if k and surum is not None:
            for s in k["veri"].get("surumler") or []:
                if int(s.get("surum", -1)) == int(surum):
                    k = dict(k)
                    k["veri"] = dict(k["veri"], icerik=s["icerik"], surum=s["surum"], eski_surum=True)
                    return k
            return None
        return k

    async def tuvaller(self, user_id: int, sohbet: str) -> list[dict]:
        return await self._calis(self._liste_s, user_id, "tuval", sohbet, 1000, "olusturma ASC")

    async def tum_tuvaller(self, user_id: int) -> list[dict]:
        return await self._calis(self._liste_s, user_id, "tuval", ..., 100000, "olusturma ASC")

    # ------------------------------------------------------------------ dosya
    async def dosya_kaydet(self, user_id: int, proje: Optional[str], veri: dict, kimlik: Optional[str] = None) -> dict:
        def f():
            v = {"ad": "", "tur": "", "boyut": 0, "sha256": "", "durum": "bekliyor", "kart": "", "hata": None,
                 "sayfa_sayisi": None, "kaynak": "yukleme", "proje": proje}
            v.update(veri)
            return self._yaz_s(kimlik or yeni_kimlik(), "dosya", proje, user_id, v)
        return await self._calis(f)

    async def dosya_guncelle(self, user_id: int, kimlik: str, alanlar: dict) -> Optional[dict]:
        return await self._calis(self._guncelle_s, user_id, kimlik, "dosya", alanlar)

    async def dosya_getir(self, kullanici_id: int, kimlik: str) -> Optional[dict]:
        return await self._calis(self._getir_s, kullanici_id, kimlik, "dosya")

    async def dosyalar(self, kullanici_id: int, proje: Optional[str] = None) -> list[dict]:
        """proje None ya da boşsa kişinin bütün dosyaları."""
        if not proje:
            proje = ...
        return await self._calis(self._liste_s, kullanici_id, "dosya", proje)

    async def dosya_sil(self, user_id: int, kimlik: str) -> bool:
        return await self._calis(self._sil_s, user_id, kimlik, "dosya")

    async def islenecek_dosyalar(self) -> list[dict]:
        """Yeniden başlatmada yarım kalan dosyalar (iç kullanım, API'ye açılmaz)."""
        def f():
            rs = self._db.execute("SELECT * FROM kayit WHERE tur='dosya' AND silindi=0 AND"
                                  " json_extract(veri,'$.durum') IN ('bekliyor','isleniyor')").fetchall()
            return [self._satir(r) for r in rs]
        return await self._calis(f)

    async def proje_boyutu(self, user_id: int, proje: Optional[str]) -> int:
        def f():
            q = "SELECT COALESCE(SUM(json_extract(veri,'$.boyut')),0) FROM kayit WHERE user_id=? AND tur='dosya' AND silindi=0"
            p: list = [user_id]
            if proje:
                q += " AND ust=?"
                p.append(proje)
            else:
                q += " AND ust IS NULL"
            return int(self._db.execute(q, p).fetchone()[0] or 0)
        return await self._calis(f)

    # ------------------------------------------------------------------ beceri
    async def beceriler(self, kullanici_id: int) -> list[dict]:
        return await self._calis(self._liste_s, kullanici_id, "beceri", ..., 500, "olusturma ASC")

    async def beceri_ekle(self, user_id: int, ad: str, aciklama: str, govde: str) -> dict:
        def f():
            for k in self._liste_s(user_id, "beceri", ..., 500):
                if k["veri"].get("ad") == ad:
                    return self._yaz_s(k["kimlik"], "beceri", None, user_id, {"ad": ad, "aciklama": aciklama, "govde": govde})
            return self._yaz_s(yeni_kimlik(), "beceri", None, user_id, {"ad": ad, "aciklama": aciklama, "govde": govde})
        return await self._calis(f)

    async def beceri_sil(self, user_id: int, kimlik: str) -> bool:
        return await self._calis(self._sil_s, user_id, kimlik, "beceri")

    # ------------------------------------------------------------------ gece
    async def gece_kaydet(self, user_id: int, proje: Optional[str], veri: dict, kimlik: Optional[str] = None) -> dict:
        return await self._calis(self._yaz_s, kimlik or yeni_kimlik(), "gece", proje, user_id, veri)

    async def gece_getir(self, user_id: int, kimlik: str) -> Optional[dict]:
        return await self._calis(self._getir_s, user_id, kimlik, "gece")

    async def gece_listesi(self, user_id: int) -> list[dict]:
        return await self._calis(self._liste_s, user_id, "gece", ..., 200)

    async def gece_suren(self) -> list[dict]:
        """Servis yeniden başlarken devam edecek gece görevleri (iç kullanım)."""
        def f():
            rs = self._db.execute("SELECT * FROM kayit WHERE tur='gece' AND silindi=0 AND"
                                  " json_extract(veri,'$.durum') IN ('planlaniyor','onay_bekliyor','calisiyor')").fetchall()
            return [self._satir(r) for r in rs]
        return await self._calis(f)

    # ------------------------------------------------------------------ arama
    @staticmethod
    def _fts_sorgu(q: str) -> str:
        parcalar = re.findall(r"\w+", q, flags=re.UNICODE)[:12]
        return " ".join(f'"{p}"*' for p in parcalar)

    async def ara(self, user_id: int, q: str, sinir: int = 30) -> list[dict]:
        sorgu = self._fts_sorgu(q or "")
        if not sorgu:
            return []

        def f():
            try:
                rs = self._db.execute(
                    "SELECT kimlik, sohbet, tur, snippet(ara_fts, 0, '[', ']', '…', 14) AS parca, bm25(ara_fts) AS puan"
                    " FROM ara_fts WHERE ara_fts MATCH ? AND user_id = ? ORDER BY puan LIMIT ?",
                    (sorgu, user_id, int(sinir) * 3)).fetchall()
            except sqlite3.OperationalError:
                return []
            sonuc, gorulen = [], set()
            for r in rs:
                s = self._getir_s(user_id, r["sohbet"], "sohbet")
                if not s:
                    continue
                anahtar = (r["sohbet"], r["kimlik"])
                if anahtar in gorulen:
                    continue
                gorulen.add(anahtar)
                sonuc.append({"sohbet": r["sohbet"], "baslik": s["veri"].get("baslik"), "proje": s["ust"],
                              "mesaj": r["kimlik"] if r["tur"] == "mesaj" else None, "parca": r["parca"],
                              "puan": -float(r["puan"])})
                if len(sonuc) >= sinir:
                    break
            return sonuc
        return await self._calis(f)

    # ------------------------------------------------------------------ eşitleme
    async def degisenler(self, sinir: int = 500) -> list[tuple[dict, int]]:
        def f():
            rs = self._db.execute("SELECT * FROM kayit WHERE esitlendi=0 ORDER BY degisim ASC LIMIT ?", (sinir,)).fetchall()
            return [(self._satir(r), int(r["degisim"])) for r in rs]
        return await self._calis(f)

    async def bekleyen_sayisi(self) -> int:
        return await self._calis(lambda: int(self._db.execute("SELECT COUNT(*) FROM kayit WHERE esitlendi=0").fetchone()[0]))

    async def esitlendi_isaretle(self, ciftler: Iterable[tuple[str, int]]) -> None:
        def f():
            for kimlik, degisim in ciftler:
                self._db.execute("UPDATE kayit SET esitlendi=1 WHERE kimlik=? AND degisim=?", (kimlik, degisim))
        await self._calis(f)

    async def disaridan_yaz(self, kayitlar: list[dict]) -> int:
        """Bengi'den gelen kayıtlar: yalnız daha yeniyse yazılır, eşitlenmiş sayılır (geri gönderilmez)."""
        def f():
            n = 0
            for k in kayitlar:
                try:
                    kimlik = str(k["kimlik"])
                    tur = str(k["tur"])
                    uid = int(k["user_id"])
                    veri = k.get("veri") or {}
                    if isinstance(veri, str):
                        veri = json.loads(veri)
                    if tur not in TURLER or not isinstance(veri, dict) or not re.fullmatch(r"[0-9a-zA-Z_\-]{1,80}", kimlik):
                        continue
                    ust = k.get("ust")
                    if ust is not None and not re.fullmatch(r"[0-9a-zA-Z_\-]{1,80}", str(ust)):
                        continue
                    g = iso_normal(k.get("guncelleme") or "")
                except Exception:
                    continue
                eski = self._db.execute("SELECT user_id, guncelleme, olusturma FROM kayit WHERE kimlik=?", (kimlik,)).fetchone()
                if eski is not None:
                    if int(eski["user_id"]) != uid:
                        continue
                    if (iso_coz(eski["guncelleme"]) or datetime.min.replace(tzinfo=timezone.utc)) >= iso_coz(g):
                        continue
                sira = veri.get("sira") if tur == "mesaj" else None
                self._sayac += 1
                self._db.execute(
                    "INSERT INTO kayit (kimlik, tur, ust, user_id, veri, silindi, guncelleme, kaynak, sira, olusturma, degisim, esitlendi)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,1)"
                    " ON CONFLICT(kimlik) DO UPDATE SET tur=excluded.tur, ust=excluded.ust, veri=excluded.veri,"
                    " silindi=excluded.silindi, guncelleme=excluded.guncelleme, kaynak=excluded.kaynak, sira=excluded.sira,"
                    " degisim=excluded.degisim, esitlendi=1",
                    (kimlik, tur, k.get("ust"), uid, json.dumps(veri, ensure_ascii=False), int(bool(k.get("silindi"))), g,
                     str(k.get("kaynak") or "bengi"), sira, eski["olusturma"] if eski is not None else g, self._sayac))
                self._fts_guncelle(kimlik, tur, k.get("ust"), uid, veri, bool(k.get("silindi")))
                n += 1
            return n
        return await self._calis(f)

    async def bos_mu(self) -> bool:
        return await self._calis(lambda: self._db.execute("SELECT COUNT(*) FROM kayit").fetchone()[0] == 0)

    # ------------------------------------------------------------------ yönetim (yalnız sayılar)
    async def sayilar(self, gun: str) -> dict:
        def f():
            turler = {r[0]: int(r[1]) for r in self._db.execute(
                "SELECT tur, COUNT(*) FROM kayit WHERE silindi=0 GROUP BY tur").fetchall()}
            kullanici = int(self._db.execute("SELECT COUNT(DISTINCT user_id) FROM kayit").fetchone()[0])
            bugun = self._db.execute("SELECT COUNT(*), COALESCE(SUM(n),0) FROM sayac WHERE gun=?", (gun,)).fetchone()
            bekleyen = int(self._db.execute("SELECT COUNT(*) FROM kayit WHERE esitlendi=0").fetchone()[0])
            return {"kayitlar": turler, "kullanici_sayisi": kullanici, "bugun_aktif": int(bugun[0]),
                    "bugun_mesaj": int(bugun[1]), "esitlenmemis": bekleyen}
        return await self._calis(f)
