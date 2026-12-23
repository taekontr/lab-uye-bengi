# Bengi Laboratuvarı GPU sunucusu

Bu klasör GPU sunucusunda çalışan her şeyi taşır: ajan servisi (`ajan/`), araç imajları (`imajlar/`), hazır
beceriler (`beceriler/`) ve kurulum (`kurulum/`). Web'den erişilemez; Bengi'deki `laboratuvar/kur.php` bu ağacı
sunucuda `/opt/bengi-lab/` altına açar.

## Eser için: nasıl kurulur

1. Hostinger'da GPU sunucusunu aç. İşletim sistemi **Ubuntu 24.04** olsun (22.04 da olur).
2. Bengi > Yönetim > Laboratuvar > Kur sayfasında kipi seç (**Asıl kurulum** ya da **Deneme (küçük GPU)**) ve
   "Kurulum komutunu üret"e bas.
3. Sunucuya SSH ile bağlan, komutu yapıştır:
   ```
   curl -fsSL "https://uye.bengi.org.tr/laboratuvar/kur.php?t=..." | sudo bash
   ```
   Kilitli (lisans onayı isteyen) bir Hugging Face modeli kullanılacaksa anahtarı şöyle ver:
   `curl -fsSL "...kur.php?t=..." | sudo HF_TOKEN=hf_... bash` (anahtar sunucuda saklanır, Bengi'ye gitmez).
4. Gerisi kendiliğinden olur. Kurulum arka planda çalışır: **SSH bağlantın koparsa durmaz**. İlerleme hem ekranda
   hem Bengi'nin Kur sayfasında görünür. Bitince ekranda adres, kip, modeller ve süre yazar:
   "Bengi'de Laboratuvar açıldı".

Süre kabaca: asıl kurulumda 40 ile 70 dakika (en uzunu model indirme ve ilk açılış), denemede 20 ile 40 dakika.

### Ne olur (sırayla)

| Adım | Ne yapar |
|---|---|
| Ön kontrol | Ubuntu sürümü, NVIDIA sürücüsü, VRAM, disk, RAM, internet. Asıl kip istenmiş ama VRAM 80 GB altındaysa ekranda büyük **DENEME MODU** yazar ve deneme kipine geçer. Sürücü yoksa ya da eskiyse kurar, sunucuyu **bir kez yeniden başlatır** ve açılınca kendiliğinden devam eder. |
| Temel paketler | apt paketleri, kurulum araçları |
| Takas alanı | 32 GB (denemede 8 GB) |
| Güvenlik duvarı | Yalnız SSH ve 443 açık. 80 yalnız sertifika alınırken birkaç dakika açılır. |
| Docker | Docker ve NVIDIA Container Toolkit; GPU'nun kaplardan göründüğü sınanır |
| Model ön kontrolü | Her rolün aday listesinden Hugging Face'te var olan ve **bu GPU'ya sığan** ilk model seçilir |
| İndirme | Modeller paralel iner, kopan indirme kaldığı yerden sürer. Kum ve Lean imajları bu sırada arka planda hazırlanır. |
| Model sunucuları | vLLM: ana model, ispat, OCR, koruma, gömme; sırayla açılır, sığmazsa kendini ayarlar |
| SearXNG, önizleme kütüphaneleri, ajan servisi | |
| Caddy | Herkese açık https adresi (önce sunucunun kendi adı, olmazsa `<ip>.sslip.io`) ve sertifika |
| Gözcü | Dakikada bir bakar, düşen servisi yeniden açar |
| Sağlık testi | Ana model, düşünme, araç çağrısı, uzun bağlam, kum, Lean, OCR, koruma, gömme, dışarıdan erişim. Geçince Bengi'de Laboratuvar açılır. |

### Bir şey bozulursa

- Ekranda ve Bengi'de **hangi adımda ve neden** durduğu yazar (son 20 satır günlük; gizli anahtarlar hiçbir zaman gitmez).
- Sorunu giderip **aynı komutu yeniden çalıştır**. Kur sayfasındaki komut kurulum bitene kadar geçerli; o da
  olmazsa sunucuda: `sudo bash /opt/bengi-lab/kurulum/kur.sh`. Biten adımlar atlanır, inen modeller yeniden inmez.
- Yalnız bir adımı yeniden denemek: `sudo bash /opt/bengi-lab/kurulum/kur.sh --adim vllm`
- Adımların durumu: `sudo bash /opt/bengi-lab/kurulum/kur.sh --listele`
- Her şeyi baştan (modeller ve veriler kalır): `sudo bash /opt/bengi-lab/kurulum/kur.sh --bastan`
- Günlükler: `/opt/bengi-lab/gunluk/kurulum.log`, adım adım `/opt/bengi-lab/gunluk/kurulum/<adım>.log`,
  gözcü `/opt/bengi-lab/gunluk/gozcu.log`, ajan `journalctl -u bengi-lab-ajan`, modeller `docker logs bengi-lab-ana`.
- İzlemeyi bıraktıysan yeniden izlemek: `sudo tail -f /opt/bengi-lab/gunluk/kurulum.log`

### Kapatma

Bengi > Yönetim > Laboratuvar > Kapanış ya da sunucuda `sudo bash /opt/bengi-lab/kurulum/kapat.sh`.
Çalışan yanıtlar ve gece görevleri durur, her şey Bengi'ye eşitlenir, servisler durur. **Sunucuyu silmez**:
silmek Hostinger panelinde senin işin; sunucu silinene kadar kredi işler. Yeniden açmak için
`sudo bash /opt/bengi-lab/kurulum/kur.sh` yeter.

## Geliştirici için: mimari notu

```
kurulum/
  kur.sh            yönetici: kip, adım tablosu, işaretler (/opt/bengi-lab/.kurulum/<adım>.tamam), zaman aşımı,
                    hata raporu, systemd altında arka plana alma, yeniden başlatmadan sonra devam birimi
  ortak.sh          bash yardımcıları (bildir, calistir/kuru kip, apt, bekleme)
  adimlar/<ad>.sh   her adım ayrı süreç; `timeout` ile çalışır, 0 = tamam, 10 = yeniden başlatma gerekli
  kopru.py          Bengi köprüsü (HMAC, arındırma), yerel yönetici anahtarı (kapanış için)
  ayar_arac.py      ayar.json okuma/yazma; kurulumun kendi kararları durum/kurulum.json > ayar_ek'te saklanır ve
                    kur.php ayar.json'u yeniden yazsa da her çalışmada yeniden uygulanır
  modeller.py       HF ön kontrol, indirme (huggingface_hub), VRAM planı, compose üretimi, sıralı başlatma ve
                    vLLM günlüğüne göre kendini düzeltme (bağlam küçültme, pay kaydırma, tanınmayan bayrağı düşürme)
  saglik.py         uçtan uca testler (Bengi'ye saglik_<test> adımları, sonunda adres)
  gozcu.py          dakikalık denetim (systemd timer); ana model 3 dk düşükse durum/yedek.json
  adres.py          herkese açık ad adayları; vendor.py npm'den önizleme kütüphaneleri (sha512 doğrulamalı)
  hizmetler.sh      compose/hizmetler.yml (SearXNG, Caddy)
  kapat.sh          kapanış
  surumler.json     sabit sürümler (vLLM imajı sürücünün CUDA sürümüne göre seçilir), modeller.json aday listeleri ve VRAM planı
  sablonlar/        Caddyfile, systemd birimleri, SearXNG ayarı
  testler/          pytest (GPU'suz) ve kur_kuru_testi.sh (ubuntu:24.04 kabında kuru uçtan uca)
```

- **Sözleşme** `docs/LABORATUVAR.md`'dedir. Kurulum Bengi'ye `adim` (her adım için `basladi` + yüzde, `tamam`,
  `hata`, `uyari`; sağlık testleri `saglik_<test>`), sonda `adres`; gözcü yalnız ajana ulaşılamazsa `nabiz` gönderir.
- **VRAM planı**: payların toplamı bütçeyi (asıl 0.93, deneme 0.90) geçmez. Küçük servisler ağırlık + bağlam KV'si
  kadar pay alır, ana model kalanı. Ana model `modeller.ana.baglam` hedefine sığmazsa önce koruma küçük adaya iner,
  sonra OCR kapanır; en az bağlama (32K) da sığmazsa ispat modeli kapanır ve ispat aracı ana modeli kullanır
  (`modeller.ispat.ortak = "ana"`). Gerçek bağlam `modeller.ana.baglam_oncelikli`'ye yazılır. FP8 KV önbellek
  hesaplama yeteneği 8.9 ve üstü kartlarda açılır.
- **Modeller** `/opt/bengi-lab/modeller/<org>/<ad>` altında; vLLM kapları `network_mode: host`, `--host 127.0.0.1`.
  Kurulumun ayar.json'a yazdığı ek anahtarlar: `kip`, `adres`, `modeller.<rol>.hf|url|ad|acik|ortak|gorsel`,
  `modeller.ana.baglam|baglam_oncelikli`. Aday listeleri `modeller.<rol>.adaylar` (ya da `hf`) ve
  denemede `deneme_adaylar.<rol>`.
- Testler: `python3 -m pytest -q laboratuvar/sunucu/kurulum/testler` ve
  `bash laboratuvar/sunucu/kurulum/testler/kur_kuru_testi.sh` (docker gerekir).
