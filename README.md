# Beni oku: Bengi Laboratuvarı

Bengi üye sitesindeki (uye.bengi.org.tr) **Laboratuvar** odasının kodu. Laboratuvar, fizik ve matematik için bir
araştırma odası: üye soru sorar, kiralanan bir GPU sunucusundaki açık kaynak model düşünür, hesaplar, kendi işini
doğrular, gerekirse internette arar, alt ajanlara iş bölüştürür, Lean ile ispat denetler ve 3B parça tasarlayabilir.
Sohbetler ve dosyalar 15 dakikada bir Bengi'ye eşitlenir; sunucu kapanınca bir şey kaybolmaz.

Bu depo Bengi'nin ana deposundaki (`taekontr/uye.bengi.org`) Laboratuvar dosyalarından çıktı. Bengi, sunucunun kodunu
bu depodan alacak şekilde ayarlanabilir (aşağıda "Bengi'ye bağlamak"). Ayrıntılı teknik belge: [docs/LABORATUVAR.md](docs/LABORATUVAR.md).

---

## Nasıl çalışıyor

```
Üye (tarayıcı)                Bengi (uye.bengi.org.tr, PHP)              GPU sunucusu (/opt/bengi-lab)
──────────────                ─────────────────────────────              ─────────────────────────────
laboratuvar/ odası  ───────▶  oturum, yaş ve hak kontrolü      ───────▶  ajan (127.0.0.1:7000, FastAPI)
                              kopru.php (imzalı köprü)  ◀───────────────  │  koruma filtresi
                              sohbet ve dosya yedekleri                    │  araçlar: kum (Python), Lean, arama,
                              Yönetim > Laboratuvar                        │  CAD, alt ajanlar, doğrulama
                                                                           └─ modeller: ana, koruma, gömme
                                                                              (llama.cpp ya da vLLM)
```

- **Bengi tarafı** üyeyi tanır, kimin ne kadar kullanacağını (günlük sınır, sınırsız kişiler, öncelikli kişi) ve
  18 yaş altını kapatmayı yönetir, sohbetlerin yedeğini tutar. Sunucuyla konuşması `kopru.php` üzerinden, ortak bir
  sırla imzalı (HMAC) isteklerle olur.
- **GPU sunucusu** modelleri ve ajanı çalıştırır. Sunucu Bengi'ye kurulum ilerlemesini, nabzını ve adresini bildirir.
  Dışarıya 80/443 açık değilse Cloudflare tüneliyle ulaşılır.

## Koruma filtresi ("kapı")

`sunucu/ajan/lab/koruma.py`. Laboratuvarın ana modeli sansürsüzdür; bu ince filtre yalnız üç şeyi engeller:
kitle imha silahı yapımı, çocukları cinselleştiren içerik ve kendine zarar verme yöntemleri. Küçük bir sınıflandırma
modeli (Qwen3Guard) mesajları okur. Bengi tarafındaki ayarlar `bengi/includes/laboratuvar.php` ve yönetim sayfasında.

## Klasörler ve dosyalar

### `sunucu/`: GPU sunucusunda çalışan her şey (kurulunca `/opt/bengi-lab`)

| Yol | Ne |
|---|---|
| `kurulum/kur.sh` | Kurulumun ana betiği. Adımları sırayla çalıştırır, biteni işaretler, yarıda kalırsa kaldığı yerden devam eder. `--listele`, `--adim <ad>`, `--bastan` seçenekleri var. |
| `kurulum/adimlar/` | Adımlar: `on_kontrol` (GPU, disk, RAM), `paketler`, `takas`, `guvenlik_duvari`, `docker`, `modeller` (model seçimi), `indirme`, `vllm` (model sunucuları), `imajlar` (kum ve Lean), `searxng` (arama), `vendor`, `ajan`, `caddy` (HTTPS ya da tünel), `gozcu`, `saglik` (uçtan uca test). |
| `kurulum/modeller.py`, `modeller.json` | Karta göre model seçimi ve GPU bellek planı. Ana model önce sansürsüz adaylardan seçilir; motor llama.cpp ya da vLLM. Açılmayan modelde sıradaki adaya geçer. |
| `kurulum/doktor.py` | Kurulum doktoru: bir adım düşerse günlüğü Bengi'nin yapay zekasına sorar, yalnız güvenli bir listeden düzeltme seçtirir. |
| `kurulum/saglik.py` | Kurulum sonu testleri (ana model, düşünme, araç çağrısı, uzun bağlam, kum, Lean, koruma, gömme, ajan, arama). |
| `kurulum/kopru.py`, `gozcu.py`, `tunel.sh`, `kapat.sh` | Bengi'ye bildirim, nöbetçi (çöken servisi kaldırır, tünel adresini izler, Bengi'den gelen güncelleme isteğini başlatır), Cloudflare tüneli, kapanış ve son eşitleme. |
| `kurulum/depo.py` | "Depodan güncelle": son kodu bu depodan indirir, `/opt/bengi-lab` altına koyar, değişen adımları yeniden kurar. |
| `kurulum/surumler.json` | Sabitlenmiş sürümler (vLLM, llama.cpp, SearXNG, Caddy imajları). |
| `ajan/lab/` | Ajan: `ajan.py` (sohbet döngüsü), `model.py` (model istemcisi), `koruma.py`, `dogrulama.py`, `sira.py` (sıra ve sınırlar), `esitleme.py` (Bengi'ye yedek), `araclar/`, `bilim/`, `cad/`, `lean/`, `kum/`, `dosya_hatti/`. |
| `beceriler/` | Ajanın beceri yönergeleri (Lean ispatı, türetme denetimi, makale okuma, makine tasarımı vb.). |
| `imajlar/kum`, `imajlar/lean` | Kod çalıştırma kumu (Python, SymPy, ağsız) ve Lean + Mathlib imajları. |
| `*/testler/` | Testler (sahte GPU ve sahte Bengi ile). |

### `bengi/`: Bengi sitesindeki parçalar (PHP)

| Yol | Ne |
|---|---|
| `laboratuvar/index.php`, `api.php` | Üyenin gördüğü oda ve onun API'si. |
| `laboratuvar/kopru.php` | Sunucuyla imzalı köprü (kurulum adımları, nabız, adres, eşitleme, kurulum doktoru). |
| `laboratuvar/kur.php` | Kurulum adresi: tek satırlık kurulum betiğini verir. |
| `includes/laboratuvar.php` | Ortak işlevler: ayarlar, sınırlar, model listeleri, SSH ile kurulum, kurulum doktorunun Bengi tarafı. |
| `admin/laboratuvar.php`, `admin/partials/lab-ssh-form.php` | Yönetim > Laboratuvar: Rehber, Kur, Durum, Erişim, Pencere ve kredi, Kapanış. |
| `assets/` | Oda ve yönetim sayfasının stilleri ve betikleri; 3B ve grafik kütüphaneleri (three.js, Plotly, MathLive). |
| `sql/146-laboratuvar.sql` | Veritabanı tabloları. |

`bengi/` altındaki dosyalar Bengi'nin geri kalanına (oturum, veritabanı, tema) bağlıdır, tek başına çalışmaz. Burada
okumak ve değişiklik hazırlamak için durur; Bengi'de geçerli olması için ana depoya alınması gerekir.

## Bengi'ye bağlamak: kod buradan gelsin

Bengi > Yönetim > Laboratuvar > Kur > **Gelişmiş > Kod deposu**:

- **Depo:** `taekontr/lab-uye-bengi`
- **Dal:** `main`
- **Okuma anahtarı:** depo gizli olduğu için GitHub'da yalnız bu depoya okuma izni olan bir anahtar üret
  (GitHub > Settings > Developer settings > Fine-grained tokens > Repository access: yalnız bu depo,
  Permissions > Contents: Read-only) ve buraya yapıştır. Bengi'de saklanır, sayfada gösterilmez.

**Kaydet ve dene**'ye basınca Bengi GitHub'a ulaşıp son commit'i gösterir. Bundan sonra:

- **Kurulum** (Rehber formu, Kur sekmesindeki komut ya da aşağıdaki `kur.sh`) sunucunun kodunu bu depodaki `sunucu/`
  klasöründen indirir. İndiremezse Bengi'deki kopyayı kullanır ve bunu kurulum ekranına yazar.
- **Güncelleme:** kodu burada değiştirip `main`'e gönder, sonra Bengi > Yönetim > Laboratuvar > **Durum > Depodan güncelle**'ye
  bas. Çalışan sunucu bir dakika içinde son kodu çeker, yalnız değişen parçaları yeniden kurar ve sağlık testini koşar.
  İlerleme Kur sekmesinde görünür. SSH gerekmez.

`bengi/` altındaki PHP dosyaları bu yoldan güncellenmez: Bengi'nin sayfaları ana depodan Plesk ile gelir.

## Kurulum: SSH ile bu depodan

> Bu yol, Bengi'de kurulum adresinin "yalnız ayar" seçeneği (`kur.php?...&bicim=ayar`) yayına alınınca çalışır.

1. Bengi > Yönetim > Laboratuvar > **Kur**'da kipi ve model motorunu seç, **Kurulum komutunu üret**'e bas. Çıkan
   komuttaki adresi kopyala (`https://uye.bengi.org.tr/laboratuvar/kur.php?t=...&kip=...`). 24 saat geçerli.
2. GPU sunucusuna SSH ile bağlan, depoyu indir:
   ```
   git clone https://github.com/taekontr/lab-uye-bengi.git
   cd lab-uye-bengi
   ```
   Depo gizli olduğu için GitHub giriş ister. Şifre yerine bir **kişisel erişim anahtarı** (GitHub > Settings >
   Developer settings > Personal access tokens, yalnız bu depo, "Contents: Read") ya da sunucuya özel bir **deploy key**
   kullan. Anahtarı kimseyle paylaşma, sohbetlere yapıştırma.
3. Kur:
   ```
   sudo ./kur.sh "https://uye.bengi.org.tr/laboratuvar/kur.php?t=...&kip=deneme"
   ```

Dosyalar bu depodan `/opt/bengi-lab` altına kopyalanır; Bengi yalnız bağlantı ayarını verir (Bengi adresi, Laboratuvar
sırrı, model ve motor seçimi). İlerleme Bengi'de Kur sekmesinde görünür. Yarıda kalırsa aynı komut 24 saat içinde yeniden
çalıştırılabilir, biten adımlar atlanır.

Bengi'deki **Rehber** formu (Bengi sunucuya kendisi bağlanır) ve Bengi'nin ürettiği tek satırlık `curl ... | sudo bash`
komutu ise dosyaları bu depodan değil, Bengi'nin kendi kopyasından getirir.

## Güncelleme: SSH ile

Bengi'deki **Depodan güncelle** düğmesi en kolay yol. SSH ile yapmak istersen:

1. Değişikliği bu depoya gönder (GitHub'da düzenle ya da kendi bilgisayarında değiştirip `git push`).
2. Sunucuda, deponun klasöründe:
   ```
   sudo ./guncelle.sh
   ```
   Depodan son kodu çeker, `/opt/bengi-lab` altına kopyalar ve yalnız dosyası değişen kurulum adımlarını yeniden
   çalıştırır (örneğin ajan kodu değiştiyse ajan yeniden kurulup başlatılır). Yeni kurulum adresi gerekmez; bu,
   sunucu Bengi'nin formuyla kurulmuş olsa da çalışır (önce depoyu sunucuya `git clone` ile indir).
   Sunucudaki klasörde elle değişiklik yaptıysan `sudo ./guncelle.sh --cekme` çekmeden kopyalar.

Bir adımı zorla yeniden çalıştırmak için: `sudo bash /opt/bengi-lab/kurulum/kur.sh --adim ajan`.
Adımların durumunu görmek için: `sudo bash /opt/bengi-lab/kurulum/kur.sh --listele`.
Kurulum günlüğü: `sudo tail -f /opt/bengi-lab/gunluk/kurulum.log`.

## Ana depoyla ilişki

- `sunucu/`: Bengi'de Kod deposu ayarlıyken kurulum ve güncelleme buradan gelir; burası esas kaynak olur. Bengi'nin
  içindeki `laboratuvar/sunucu/` kopyası yalnız depo indirilemezse kullanılır.
- `bengi/`: buradaki PHP dosyaları Bengi'de kendiliğinden geçerli olmaz. Bir değişikliği Bengi'ye almak için ana depoda
  aynı yola kopyalamak gerekir.

## Testler

```
python3 -m pip install pytest
python3 -m pytest -q sunucu/kurulum/testler
```
Ajan testleri Python 3.11+ ister: `pip install -r sunucu/ajan/gereksinimler.txt`, sonra
`python3 -m pytest -q sunucu/ajan/testler`.

## Güvenlik

- Depoya sır koyma: `ayar.json` (Laboratuvar sırrını içerir), `config.php`, `.env` ve anahtar dosyaları `.gitignore`'da.
- Sunucudaki `/opt/bengi-lab/ayar.json` yalnız root tarafından okunur; sızdığını düşünürsen Bengi > Yönetim >
  Laboratuvar > Gelişmiş'ten sırrı yenile ve yeniden kur.
- Koruma filtresinin üç yasağı (kitle imha silahı, çocuk cinsel içeriği, kendine zarar verme yöntemi) kalmalı.
