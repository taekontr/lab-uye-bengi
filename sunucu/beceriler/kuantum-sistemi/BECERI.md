---
ad: kuantum-sistemi
aciklama: "Kuantum mekaniksel bir sistemi (spektrum, dinamik, açık sistem) sayısal ve sembolik olarak incele."
---
# Kuantum sistemi

1. Hamiltoniyeni ve Hilbert uzayını tanımla (boyut, kesme, birimler: ħ=1 mi SI mi açıkça yaz).
2. Analitik olarak çözülebilen sınırları belirle (harmonik osilatör, iki seviyeli sistem, serbest parçacık).
3. `python`: QuTiP (qutip.Qobj, mesolve, sesolve, steadystate), NumPy/SciPy (eigh, expm), gerekirse PySCF/OpenFermion.
4. Kesme bağımlılığını test et: Hilbert uzayı boyutunu artırıp özdeğerlerin yakınsadığını göster.
5. Korunan nicelikleri ve izi, hermitikliği, normu denetle.
6. Sayısal sonucu analitik sınırla karşılaştır; farkı ver.
7. Grafikler: spektrum, zaman evrimi, Wigner fonksiyonu (qutip.wigner).
8. Sabitler için `sabitler`, birimler için `birim` kullan.
