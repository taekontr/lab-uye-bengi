---
ad: lean-ispati
aciklama: "Bir matematik iddiasını Lean 4 + Mathlib'de biçimsel olarak ispatla."
---
# Lean ispatı

1. İddiayı tam ve kesin yaz: nicelendiriciler, tanım kümesi, gerekli hipotezler.
2. Mathlib'de karşılığı var mı düşün (adları biliyorsan yaz; bilmiyorsan uydurma, `exact?` / `apply?` taktikleri Lean'de
   önerir).
3. Biçimsel ifadeyi kendin yaz ve kullanıcıya göster: `theorem ad (hipotezler) : sonuç := by`.
4. `ispat` aracını çağır: `iddia` (insan dilinde) ve `lean_ifade` (yazdığın biçimsel ifade). Böylece ifade
   değişmeden kalır.
5. Sonuç:
   - TAMAM: rozet `ispatlandi`. Kodu `sonuc_ekle` ile (`lean` alanına) kaydet.
   - KISMİ (sorry): hangi alt hedeflerin açık kaldığını yaz; kullanıcıya "ispat tamam değil" de.
   - BAŞARISIZ: Lean hatalarını özetle, iddianın yanlış olma ihtimalini de düşün (`python` ile küçük örneklerde dene).
6. Elle düzeltmek için `lean` aracını doğrudan kullanabilirsin (kod + hata mesajı döngüsü).

Asla: `sorry`, `axiom`, `native_decide` ile "ispatlandı" deme. Biçimsel ifadenin iddiayla aynı anlama geldiğini
ayrıca kontrol et.
