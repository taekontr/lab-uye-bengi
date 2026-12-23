# Örnek: iki milli, tek kademeli dişli kutusu (cad aracına 'kod' olarak verilebilir).
# Parametreler P sözlüğünden okunur; cad aracında parametreler={"modul": 2, "z1": 20, "z2": 40, ...} ile değiştirilebilir.
import math
import cadquery as cq
from lab_cad import Montaj, konum

m_ = P.get("modul", 2.0)            # dişli modülü (mm)
z1, z2 = int(P.get("z1", 20)), int(P.get("z2", 40))
b = P.get("dis_genislik", 12.0)     # diş genişliği (mm)
d_mil = P.get("mil_cap", 12.0)
a = m_ * (z1 + z2) / 2              # eksenler arası mesafe
d1, d2 = m_ * z1, m_ * z2           # bölüm daireleri

def disli(z, d):
    # Basitleştirilmiş dişli: bölüm dairesi çapında disk + mil deliği (diş profili kinematik için gerekmez)
    return cq.Workplane("XY").circle(d / 2 + m_).circle(d_mil / 2).extrude(b)

L = a + d2 / 2 + d1 / 2 + 30
govde = (cq.Workplane("XY").box(L, d2 + 30, 10).translate((a / 2, 0, -15)))
mil = cq.Workplane("XY").circle(d_mil / 2).extrude(60).translate((0, 0, -20))

montaj = Montaj("Dişli kutusu")
montaj.parca("govde", govde, ad="Gövde", malzeme="AL6061")
montaj.parca("mil1", mil, ad="Giriş mili", malzeme="C45")
montaj.parca("mil2", mil, ad="Çıkış mili", malzeme="C45", konum=konum(oteleme=(a, 0, 0)))
montaj.parca("disli1", disli(z1, d1), ad="Pinyon", malzeme="42CRMO4", konum=konum(oteleme=(0, 0, 5)))
montaj.parca("disli2", disli(z2, d2), ad="Çark", malzeme="C45", konum=konum(oteleme=(a, 0, 5)))
montaj.baglanti("j1", "donel", a="govde", b="mil1", eksen=(0, 0, 1), merkez=(0, 0, 0))
montaj.baglanti("j2", "donel", a="govde", b="mil2", eksen=(0, 0, 1), merkez=(a, 0, 0))
montaj.baglanti("k1", "sabit", a="mil1", b="disli1")
montaj.baglanti("k2", "sabit", a="mil2", b="disli2")
montaj.baglanti("g", "disli", a="disli1", b="disli2", oran=-z1 / z2, bagli=("j1", "j2"))
# Giriş mili: 20 N·m tork, iki yatak arası 40 mm, ortadan yük
montaj.dayanim("mil1", yontem="kiris", kesit={"tur": "daire", "d": d_mil}, uzunluk=40, mesnet="basit",
               yuk={"F_N": 2 * 20000 / d1}, tork_Nmm=20000)
