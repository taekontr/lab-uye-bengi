"""lab_cad: Bengi Laboratuvarı CAD yardımcı kütüphanesi (kumda çalışır).

Kullanım (CadQuery ya da build123d ile):

    import cadquery as cq
    from lab_cad import Montaj, konum

    m = Montaj("Menteşe")
    m.parca("govde", cq.Workplane("XY").box(60, 40, 8), malzeme="AL6061")
    m.parca("kanat", cq.Workplane("XY").box(60, 40, 4), malzeme="S235", konum=konum(oteleme=(0, 0, 10)))
    m.baglanti("mafsal", "donel", a="govde", b="kanat", eksen=(1, 0, 0), merkez=(0, 20, 6), sinir=(0, 120))
    m.dayanim("kanat", yontem="kiris", kesit={"tur": "dikdortgen", "b": 40, "h": 4}, uzunluk=60,
              mesnet="ankastre", yuk={"F_N": 50})
    sonuc = m.disari_aktar("cad/deneme")      # dosyalar + Tuval 'cad' JSON'u

Birimler: mm, kg, N, MPa, derece. Konumlar 4x4 matris (konum() yardımcısı), bağlantı eksen ve merkezleri montaj
koordinatlarında (bütün eklemler sıfırken).
"""
from .malzeme import MALZEMELER, malzeme
from .montaj import BAGLANTI_TURLERI, Baglanti, Montaj, Parca, son_montaj
from .sekil import konum, sekle_cevir

__all__ = ["Montaj", "Parca", "Baglanti", "konum", "malzeme", "MALZEMELER", "BAGLANTI_TURLERI", "sekle_cevir",
           "son_montaj"]
__version__ = "1.0"
