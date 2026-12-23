---
ad: son-kontrol
aciklama: "Cevabı göndermeden önce son kontrol: sayılar hesaplandı mı, kaynak var mı, birimler tutuyor mu."
---
# Son kontrol

Cevabı yazmadan hemen önce şu listeyi tek tek geç:
1. Cevaptaki her sayı bu sohbette bir araçla (python, birim, sabitler, cad) hesaplandı mı? Hayırsa hesapla ya da
   "doğrulanmadı / tahmin" diye işaretle.
2. Her sembolik sonuç (integral, türev, seri, sadeleştirme) SymPy ile denetlendi mi?
3. Fizik formüllerinin birimleri tutuyor mu? Tutmuyorsa `birim` islem='karsilastir' ile denetle.
4. "İspatladım" diyorsan Lean'de TAMAM sonucu var mı? Yoksa "ispat taslağı" de.
5. Kaynağa dayandırdığın her bilgi için bu sohbette gelen bir kaynak (arXiv/DOI/dosya parçası) var mı?
6. Varsayımlar ve geçerlilik aralığı yazıldı mı? Sınır durumları denendi mi?
7. Emin olmadığın yerleri açıkça yazdın mı?
8. Önemli doğrulanmış sonuçlar sonuç defterine (`sonuc_ekle`) girdi mi?
