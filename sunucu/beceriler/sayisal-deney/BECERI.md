---
ad: sayisal-deney
aciklama: "Sayısal bir deney ya da benzetim tasarla, çalıştır, yakınsamasını ve hatasını denetle."
---
# Sayısal deney

1. Amaç: hangi nicelik, hangi parametreler, beklenen davranış (varsa analitik sınır).
2. Yöntemi seç ve gerekçelendir (ör. scipy.integrate.solve_ivp RK45/Radau, sonlu fark, spektral, Monte Carlo).
3. `python` ile önce küçük bir çalıştırma yap; çıktının makul olduğunu kontrol et.
4. Yakınsama: ızgara/adım boyunu en az iki kez yarıla (ya da örnek sayısını 4 katına çıkar); sonucun nasıl değiştiğini
   tablo olarak ver; Richardson tahmini ya da hata çubuğu.
5. Doğrulama: bilinen bir analitik çözüme ya da korunan niceliğe (enerji, kütle, norm) karşı test et.
6. Grafikleri matplotlib ya da plotly ile çiz (`plt.show()` / `fig.show()` Tuval'e gider). Eksenlere birim yaz.
7. Tohumları (seed) sabitle; kodu tekrar üretilebilir bırak.
8. Sonucu belirsizliğiyle ver ve `sonuc_ekle` ile kaydet (kod alanında yeniden hesaplayan kod).
