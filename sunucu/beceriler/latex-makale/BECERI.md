---
ad: latex-makale
aciklama: "Bulguları LaTeX makale ya da not olarak yaz ve PDF'e derle."
---
# LaTeX makale

1. Yapı: başlık, özet, giriş, yöntem, sonuçlar, tartışma, kaynakça. Sonuç defterindeki doğrulanmış sonuçları kullan.
2. Kaynakları uydurma: yalnız bu oturumda bulunan (arXiv/DOI kimliği olan) kaynakları ekle; bibtex girdisini
   `literatur` islem='detay' bilgisinden yaz.
3. Grafikler `gorseller/` klasöründeki PNG dosyalarından `\includegraphics{gorseller/...}` ile.
4. Kaynağı `tuval_yaz` ile tur='belge', meta={'bicim': 'latex'} olarak Tuval'e yaz.
5. `pdf_derle` ile derle (kimlik ver). Hata gelirse satır numarasına bakıp düzelt, yeniden derle.
6. Her sayının yanında hesaplandığı kodu/ekini belirt; doğrulanmamış iddiaları metinde açıkça işaretle.
