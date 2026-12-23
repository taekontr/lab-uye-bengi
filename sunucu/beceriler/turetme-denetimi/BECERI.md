---
ad: turetme-denetimi
aciklama: "Bir türetmeyi ya da hesabı adım adım denetle; her sembolik ve sayısal adımı araçla yeniden yap."
---
# Türetme denetimi

1. Varsayımları ve tanımları yaz (değişkenlerin işareti, gerçel mi karmaşık mı, sınırlar, birimler).
2. Türetmeyi numaralı adımlara böl. Her adımın neyi iddia ettiğini tek satırda yaz.
3. `hakem` aracını çağır: `turetme` olarak tam metni, `baglam` olarak varsayımları ver.
4. Hakem raporunda HATALI ya da ŞÜPHELİ çıkan her adım için:
   - `python` ile SymPy'de adımı sıfırdan yeniden türet (simplify, series, limit, integrate; gerekirse rastgele
     noktalarda sayısal karşılaştırma).
   - Hatanın nerede başladığını ve doğru hâlini göster.
5. Sınır durumlarını dene: parametre 0, 1, sonsuz; bilinen özel çözümler; simetri; boyut tutarlılığı (`birim`).
6. Sonucu şu biçimde ver: doğrulanan adımlar, hatalı adımlar (düzeltmesiyle), denetlenemeyen adımlar (neden).
7. Doğrulanan nihai ifadeyi `sonuc_ekle` ile kaydet (rozet `hesaplandi`, `kod` alanına yeniden hesaplayan kodu koy).

Asla: araçla denetlemediğin bir adıma "doğru" deme; model yargısı doğrulama değildir.
