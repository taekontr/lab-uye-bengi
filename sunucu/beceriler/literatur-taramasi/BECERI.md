---
ad: literatur-taramasi
aciklama: "Bir konu için literatür taraması yap: bul, sırala, atıf ağını çıkar, kaynakla özetle."
---
# Literatür taraması

1. Konuyu 2-4 arama sorgusuna böl (eş anlamlılar, İngilizce terimler, temel makale adları).
2. `arxiv_ara` (yeni ön baskılar) ve `literatur` islem='ara' (Semantic Scholar + OpenAlex, atıf sayılarıyla) çalıştır.
   Matematik için `zbmath`, diziler için `oeis`, özel fonksiyonlar için `dlmf`.
3. En önemli 3-5 makale için `literatur` islem='atif' (kim alıntılamış) ve islem='kaynakca' ile ağı genişlet.
4. Kritik makaleleri `arxiv_getir` ile projeye al; `dosya_kart`, `dosya_bolum` ile oku.
5. Özet tablo: makale, yıl, ana sonuç, yöntem, ilişki. Her satırda kimlik (arXiv/DOI) olsun.
6. Bulamadığın şeyi uydurma; "bulunamadı" de. Atıf sayıları kaynağa göre değişir; hangi kaynaktan geldiğini yaz.
7. Uzun taramada ara bulguları `not_yaz` ile proje notlarına ekle.
