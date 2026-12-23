"""Araç sözleşmesi (docs/LABORATUVAR.md > Araç sözleşmesi).

Bu dosya ajan çekirdeği ile araçlar arasındaki tek ortak yüzeydir. Burada bir şey değişirse
sözleşme dokümanı da değişir.

Baglam.ek içinde çekirdeğin verdiği nesneler:
  ek["kum"]   lab.kum.KumYoneticisi
      async calistir(kullanici: Kullanici, sohbet: str, proje_dizini: Path, kod: str,
                     cikti: Callable[[str, str], Awaitable[None]], sure_sn: int, iptal: asyncio.Event)
          -> {"durum": "tamam"|"hata"|"zaman_asimi"|"iptal", "stdout": str, "stderr": str,
              "gorseller": [Path], "sonuc": str|None, "hata": str|None, "sure_ms": int}
      async kapat(sohbet: str) ; async hepsini_kapat() ; durum() -> {"acik": n, "sinir": n}
  ek["lean"]  lab.lean.LeanIstemcisi
      async kontrol(kod: str, sure_sn: int = 120) -> {"tamam": bool, "sorry": bool, "hatalar": [str],
                                                     "hedefler": [str], "cikti": str}
      async kapat() ; hazir() -> bool
  ek["dizin"] lab.dosya_hatti.DosyaHatti
      async isle(kullanici_id: int, proje: str|None, kimlik: str, asil_yol: Path, ad: str,
                 model: ModelIstemcisi, ilerleme: Callable[[str], Awaitable[None]]) -> dict
          # dosya kaydının yeni veri alanları: {"durum", "kart", "sayfa_sayisi", "hata", "tur"}
      async arxiv_getir(kimlik: str, hedef_dizin: Path) -> tuple[Path, str]    # (asıl dosya, görünen ad)
      async ara(kullanici_id: int, proje: str|None, soru: str, k: int = 8) -> list[dict]   # parçalar
      async kart(kullanici_id: int, kimlik: str) -> str|None
      async bolum(kullanici_id: int, kimlik: str, bolum: str|int) -> str|None
      async oku(kullanici_id: int, kimlik: str, bas: int, son: int) -> str|None
      async denklem_bul(kullanici_id: int, proje: str|None, latex: str, k: int = 8) -> list[dict]
      async sil(kullanici_id: int, kimlik: str) -> None
  ek["alt_ajan"] çekirdeğin verdiği: async (gorev: str, rol: str, araclar: list[str]|None) -> str
  ek["kaydet_dosya"] çekirdeğin verdiği: async (ad: str, icerik: bytes) -> Path   (uzun çıktıları projeye yazar)
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, Protocol


@dataclass
class Kullanici:
    """Bengi anahtarının yükü (doğrulanmış)."""
    id: int
    kullanici_adi: str
    ad: str
    rol: str               # oncelikli | yonetici | sinirsiz | uye
    koruma: bool
    gunluk: int            # 0 = sınırsız
    gece: bool
    exp: int

    @property
    def sinirsiz_mi(self) -> bool:
        return self.rol in ("oncelikli", "yonetici", "sinirsiz")


@dataclass
class AracSonucu:
    metin: str                       # modele dönen metin (çekirdek uzunsa kırpar, tamamını dosyaya yazar)
    ozet: str = ""                   # araç kartında görünen tek satır
    durum: str = "tamam"             # tamam | hata
    tuval: Optional[str] = None      # oluşturulan/güncellenen Tuval öğesinin kimliği
    rozet: Optional[str] = None      # hesaplandi | ispatlandi | kismi | None
    kaynaklar: list[dict] = field(default_factory=list)   # [{dosya, ad, sayfa, denklem, metin, puan}]
    ekler: list[dict] = field(default_factory=list)       # modele görsel vermek için [{tur: "png", yol}]


class Depo(Protocol):
    """Çekirdeğin veri katmanı (lab/depo.py). Araçlar yalnız bunlarla yazar."""

    async def tuval_kaydet(self, kullanici_id: int, sohbet: str, tur: str, ad: str, icerik: str,
                           dil: str = "", meta: Optional[dict] = None, kimlik: Optional[str] = None) -> dict: ...
    async def tuval_getir(self, kullanici_id: int, kimlik: str) -> Optional[dict]: ...
    async def not_oku(self, kullanici_id: int, proje: str) -> str: ...
    async def not_yaz(self, kullanici_id: int, proje: str, metin: str) -> None: ...
    async def sonuc_ekle(self, kullanici_id: int, proje: str, sohbet: str, mesaj: Optional[str],
                         baslik: str, ifade: str, rozet: str, kanit: str) -> dict: ...
    async def dosya_getir(self, kullanici_id: int, kimlik: str) -> Optional[dict]: ...
    async def dosyalar(self, kullanici_id: int, proje: Optional[str]) -> list[dict]: ...
    async def beceriler(self, kullanici_id: int) -> list[dict]: ...


class ModelIstemcisi(Protocol):
    """OpenAI uyumlu istemci (lab/model.py)."""

    async def tamamla(self, mesajlar: list[dict], *, model: str = "ana", max_tokens: int = 2048,
                      sicaklik: float = 0.6, dusunme: bool = False, oncelik: int = 20,
                      json_kip: bool = False, seed: Optional[int] = None) -> str: ...


@dataclass
class Baglam:
    kullanici: Kullanici
    proje: Optional[str]
    sohbet: Optional[str]
    proje_dizini: Path               # kişinin projesinin dosya klasörü (kum buraya bağlanır)
    depo: Depo
    model: ModelIstemcisi
    ayar: dict
    olay: Callable[[str, dict], Awaitable[None]]   # SSE'ye olay basar
    iptal: asyncio.Event = field(default_factory=asyncio.Event)
    gece: bool = False
    arac_id: str = ""                # o anki araç çağrısının kimliği (arac_cikti olaylarında kullan)
    ek: dict[str, Any] = field(default_factory=dict)   # çekirdeğin araçlara verdiği başka şeyler (kum, lean, dizin)

    async def cikti(self, parca: str, akis: str = "stdout") -> None:
        await self.olay("arac_cikti", {"id": self.arac_id, "parca": parca, "akis": akis})


Calistir = Callable[[Baglam, dict], Awaitable[AracSonucu]]


@dataclass
class Arac:
    ad: str
    baslik: str                      # kartta: "Python çalışıyor"
    aciklama: str                    # modele giden açıklama (Türkçe ya da İngilizce, kısa ve net)
    sema: dict                       # JSON şema (properties/required)
    calistir: Calistir
    rol_gerek: Optional[str] = None  # None herkes; "sinirsiz" → sinirsiz_mi olanlar
    canli_sure_sn: int = 600
    gece_sure_sn: int = 3600

    def openai_semasi(self) -> dict:
        sema = dict(self.sema)
        sema.setdefault("type", "object")
        sema.setdefault("properties", {})
        return {"type": "function", "function": {"name": self.ad, "description": self.aciklama, "parameters": sema}}
