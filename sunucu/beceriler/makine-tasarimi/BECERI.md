---
ad: makine-tasarimi
aciklama: "Bir makineyi ya da mekanizmayı uçtan uca tasarla: gereksinim, parametrik CAD, montaj, kinematik, dayanım, üretim çıktıları."
---
# Makine tasarımı

1. Gereksinimler: işlev, yükler (N, N·mm), hızlar, boyut sınırları, malzeme/üretim yöntemi (CNC, 3B baskı, döküm),
   güvenlik katsayısı hedefi (genelde 1.5 ile 3). Eksik bilgi varsa varsayımı açıkça yaz.
2. Parça listesi: her parça için kimlik, işlev, malzeme, yaklaşık ölçü. Standart elemanları (rulman, cıvata, dişli
   modülü) gerçek standart ölçülerle seç.
3. Parametrik model: bütün ölçüleri `parametreler` sözlüğünde topla (kodda P['mil_cap'] gibi kullan). Parçaları
   CadQuery ya da build123d ile kendi koordinatlarında çiz; `montaj.parca(..., konum=konum(...))` ile yerleştir.
4. Montaj ve bağlantılar: her hareketli ilişki için `montaj.baglanti` (donel, kayar, silindirik, kuresel, sabit,
   disli + oran). Eksen ve merkezi montaj koordinatlarında ver; sınırları (derece/mm) yaz.
5. `cad` aracını çalıştır. Çıktıda kontrol et:
   - Serbestlik derecesi beklenen mi? (Grübler; kapalı zincirlerde gerçek hareketle karşılaştır.)
   - Montaj konumunda çakışma var mı? Hareket boyunca çakışma var mı? Varsa boşluk ver ya da sınırı daralt.
   - Kütle ve ağırlık merkezi makul mü?
6. Dayanım: kritik parçalar için önce `montaj.dayanim(..., yontem='kiris')` (mil, kol, kiriş), şüpheli geometride
   `yontem='fem'`. Güvenlik katsayısı hedefin altındaysa ölçüyü büyüt ya da malzemeyi değiştir, `cad`'i kimlik +
   yeni parametrelerle yeniden çalıştır. FEM'de mesnet köşesindeki tekil gerilme için %99 değerine de bak.
7. Dinamik (gerekirse): `montaj.dinamik(...)` ile tork/hız ihtiyacını tahmin et; motor seçimini buna göre yap.
8. Üretim çıktıları: her parçanın STEP (CNC/CAD), STL (3B baskı) dosyaları Tuval'den indirilebilir. Kritik ölçü
   ve toleransları (geçmeler: H7/g6 gibi) metinde listele.
9. Bütün sayılar araç çıktısından gelmeli; tasarım kararlarını ve varsayımları `not_yaz` ile kaydet.
