---
ad: istatistik-ve-veri
aciklama: "Bir veri dosyasını incele, uygun istatistiksel modeli kur, belirsizliği doğru raporla."
---
# İstatistik ve veri

1. `dosya_kart` ile veri dosyasının şema özetini oku (sütunlar, türler, boyut).
2. `python`: pandas/polars ile yükle (dosyalar/ klasöründe), eksik değerleri ve aykırıları raporla.
3. Keşif: özet istatistikler, dağılım grafikleri, korelasyonlar.
4. Modeli soruya göre seç (statsmodels OLS/GLM, scikit-learn, scipy.stats testleri). Varsayımları denetle
   (artıkların dağılımı, değişen varyans, bağımsızlık).
5. Belirsizlik: güven aralıkları, bootstrap; çoklu karşılaştırma düzeltmesi; etki büyüklüğü.
6. p değerini tek başına sonuç gibi sunma. Ölçme hatalarını `uncertainties` ile yay.
7. Analizi tekrar üretilebilir bırak (seed, sürümler) ve sonucu `sonuc_ekle` ile kaydet.
