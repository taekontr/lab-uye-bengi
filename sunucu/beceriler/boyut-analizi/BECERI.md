---
ad: boyut-analizi
aciklama: "Bir fizik ifadesinin ya da modelin boyut analizini yap; boyutsuz grupları çıkar."
---
# Boyut analizi

1. Her değişkenin birimini SI cinsinden yaz.
2. Denklemin her teriminin boyutunu `birim` islem='boyut' ile hesapla; terimler aynı boyutta olmalı
   (`birim` islem='karsilastir').
3. Buckingham π: n değişken, k temel boyut → n−k boyutsuz grup. Boyut matrisini `python` ile kur
   (sympy Matrix, nullspace) ve grupları bul.
4. Bilinen boyutsuz sayılarla (Re, Fr, Ma, Pr, Nu, Bi, St ...) eşleştir; fiziksel anlamını yaz.
5. Ölçekleme yasası çıkarıyorsan sayısal ya da deneysel veriyle en az bir noktada denetle.
6. Boyut tutmuyorsa cevabı düzelt; asla tutmayan bir formülü sonuç olarak verme.
