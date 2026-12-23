# Laboratuvar

Burak (ve 18 yaşını doldurmuş üyeler) için fizik, matematik ve bilim araştırma odası. Plan dokümanı:
"Burak için araştırma odası planı" (Claude Doc). Bu dosya parçalar arasındaki **sözleşmedir**: bir
parçayı değiştiren, sözleşmeyi de burada günceller.

## Büyük resim

```
Tarayıcı (laboratuvar/index.php + assets/laboratuvar/*)
   │  1) Bengi'den kısa ömürlü imzalı anahtar alır (laboratuvar/api.php?eylem=anahtar)
   │  2) Sohbet, araç, Tuval, dosya: doğrudan GPU sunucusundaki ajan servisi (HTTPS, SSE)
   │  3) GPU kapalıysa: geçmişi Bengi'den okur, yeni mesaj Bengi'nin yedek modeline (Elaina'nın sağlayıcısı) gider
   ▼
GPU sunucusu (Hostinger RTX PRO 6000, tek makine)        Bengi (Keyubu paylaşımlı Plesk, PHP + MariaDB)
  Caddy :443 ─► ajan (FastAPI, 127.0.0.1:7000)            laboratuvar/kopru.php  ◄── GPU her şeyi buraya yazar
  vLLM ana  127.0.0.1:8000  (Qwen 27B FP8)                 (Bengi GPU'yu hiç çağırmaz; komutlar nabız cevabında döner)
  vLLM ispat 127.0.0.1:8001 (Goedel Prover)
  vLLM ocr   127.0.0.1:8002 (görsel OCR modeli, isteğe bağlı)
  vLLM koruma 127.0.0.1:8003 (Qwen3Guard sınıfı)
  vLLM gomme 127.0.0.1:8004 (gömme modeli)
  SearXNG    127.0.0.1:8080
  kum (Docker, ağsız) ─ her sohbete bir Jupyter çekirdeği
  lean (Docker) ─ Lean 4 + Mathlib REPL, istenince açılır
  gozcu (systemd) ─ her dakika sağlık + nabız
```

## Klasörler

| Yol | İçerik | Kim yazar |
|---|---|---|
| `sql/146-laboratuvar.sql` | Bengi tabloları | Bengi tarafı |
| `includes/laboratuvar.php` | Bengi mantığı (önek `lab_`) | Bengi tarafı |
| `laboratuvar/index.php` | Oda sayfası (tam ekran, site menüsü yok) | Arayüz |
| `laboratuvar/api.php` | Tarayıcı ↔ Bengi JSON ucu | Bengi tarafı |
| `laboratuvar/kopru.php` | GPU ↔ Bengi (HMAC imzalı) | Bengi tarafı |
| `laboratuvar/kur.php` | Tek satırlık kurulumun indirdiği betik | Bengi tarafı |
| `laboratuvar/.htaccess` | CSP genişletme | Bengi tarafı |
| `laboratuvar/sunucu/` | GPU'da çalışan her şey; web'den erişilemez (`.htaccess` Deny) | GPU tarafı |
| `laboratuvar/sunucu/ajan/` | FastAPI ajan servisi (Python 3.11+) | GPU tarafı |
| `laboratuvar/sunucu/ajan/lab/araclar/` | Araçlar | GPU tarafı |
| `laboratuvar/sunucu/beceriler/` | Hazır beceriler | GPU tarafı |
| `laboratuvar/sunucu/kurulum/` | `kur.sh`, compose, systemd, Caddy, gözcü, imaj Dockerfile'ları | GPU tarafı |
| `admin/laboratuvar.php` | Yönetim > Laboratuvar (Kur, Durum, Erişim, Kapanış) | Bengi tarafı |
| `assets/laboratuvar/` | `lab.css`, `lab.js` ve modülleri, `vendor/` | Arayüz |

## Roller ve sınırlar

Bengi anahtarın içine kişinin rolünü koyar; GPU yalnız anahtara bakar.

| rol | Kim | Öncelik (vLLM `priority`, küçük önce) | Günlük mesaj | Aynı anda | Gece modu |
|---|---|---|---|---|---|
| `oncelikli` | Yönetimde seçilen kişi (Burak) | 0 | sınırsız | sınırsız, 1 kum hep ona ayrılı | var |
| `yonetici` | Süper admin (Eser) | 5 | sınırsız | sınırsız | var |
| `sinirsiz` | Yönetimde "sınırsız" açılan kişiler | 10 | sınırsız | sıraya bağlı değil | var |
| `uye` | 18+ diğer üyeler | 20 | `gunluk` (varsayılan 50) | en çok `es_zamanli` üye (varsayılan 2) | yok |

- `oncelikli` çevrim içiyken (`son 3 dakikada isteği var`) `uye` istekleri sıraya girer, `sinirsiz` girmez ama
  önceliği düşüktür.
- Yönetici (Eser) başkasının sohbetini, dosyasını, notunu **hiçbir uçtan** göremez: yalnız sayılar ve sistem durumu.
- Koruma katmanı (`koruma`): anahtarda `koruma: true|false`. `uye` için hep true. `oncelikli` için yönetimdeki ayar.

## Anahtar (Bengi → tarayıcı → GPU)

`lab_anahtar = b64url(json) + "." + b64url(hmac_sha256(json_bytes, LAB_SIR))`

```json
{"u": 12, "k": "burak", "ad": "Burak", "rol": "oncelikli", "koruma": false,
 "gunluk": 0, "gece": true, "exp": 1767000000, "n": "rastgele16"}
```

- `exp` = şimdi + 12 saat. Tarayıcı her saat ve 401 alınca yeniler.
- `gunluk` 0 = sınırsız. GPU sayacı kendisi tutar (gün sınırı Europe/Istanbul gece yarısı).
- GPU'ya `Authorization: Bearer <anahtar>`. SSE de `fetch` ile (EventSource değil), başlık aynı.
- `LAB_SIR`: Kur sayfasında üretilir (32 bayt, hex 64), `site_ayarlari.lab_sir`. Kurulum betiğine gömülü gider,
  GPU'da `/opt/bengi-lab/ayar.json` içinde `bengi.sir`.

## Köprü (GPU → Bengi): `POST {BENGI}/laboratuvar/kopru.php`

Başlıklar: `X-Lab-Zaman: <unix>`, `X-Lab-Imza: hex(hmac_sha256(zaman + "\n" + gövde, LAB_SIR))`.
Gövde JSON `{"eylem": "...", ...}`. Zaman farkı 300 sn'den büyükse 401. Cevap hep `{"ok": true|false, ...}`.
Gövde en çok 4 MB (paylaşımlı barındırma); büyük eşitleme parça parça gider.

| eylem | Gövde | Cevap |
|---|---|---|
| `adim` | `{adim, durum: basladi\|tamam\|hata\|uyari, mesaj, yuzde}` | `{ok}` |
| `adres` | `{url, surum}` (GPU'nun herkese açık https adresi) | `{ok}` |
| `nabiz` | `{durum: {...bkz. aşağı}}` her dakika | `{ok, komutlar: [...], ayar: {...}}` |
| `esitle` | `{kayitlar: [Kayit], son: bool}` | `{ok, alindi: n}` |
| `geri_yukle` | `{imlec: "<son guncelleme>\|<kimlik>", kaynak: "bengi"\|"hepsi", sinir: 500}` | `{ok, kayitlar: [Kayit], imlec, bitti}` |
| `bekleyen_dosyalar` | `{}` | `{ok, dosyalar: [{id, user_id, proje, ad, boyut, tur, sha256}]}` |
| `dosya_alindi` | `{id}` | `{ok}` (Bengi kendi kopyasını tutar, durumu `gpu` yapar) |
| `kapanis` | `{asama: basladi\|tamam}` | `{ok}` |
| `guncelleme` | `{sha}` (gözcü her dakika; sunucudaki kodun commit'i) | `{ok, guncelle: null \| {id, depo: {ad, dal, anahtar}}}` |

`GET {BENGI}/laboratuvar/kopru.php?eylem=dosya_indir&id=N&zaman=T&imza=hex(hmac(T + "\nindir:" + id))` dosyanın
baytlarını döner (Range destekli olması gerekmez; 200 MB'a kadar).

Nabız `durum`: `{model: {ad, hazir, tok_sn, bekleyen, calisan}, gpu: {bellek_mb, kullanim_mb, yuzde}, ram: {toplam_mb, bos_mb},
kum: {acik, sinir}, gece: {calisan, kuyruk}, kullanici: {cevrimici: n, bugun_mesaj: n}, acik_sn, surum, saglik: {ad: "tamam"|"hata: ..."}}`
Kişisel içerik nabza **asla** girmez.

Nabız cevabındaki `komutlar`: `["kapat"]` (kapanış başlat), `["esitle"]` (hemen eşitle). `ayar`: Bengi'deki son
erişim ayarları `{gunluk, es_zamanli, oncelikli_koruma, uye_koruma: true}`; GPU bunları anahtardaki değerlerin
üstüne koymaz, yalnız `es_zamanli` için kullanır.

### Kayit (eşitlenen her şey)

```json
{"tur": "proje|sohbet|mesaj|tuval|dosya|not|sonuc|gece|beceri",
 "kimlik": "uuid4 hex (32)", "ust": "üst kaydın kimliği ya da null", "user_id": 12,
 "veri": {...türe göre...}, "silindi": false, "guncelleme": "2026-12-23T10:00:00.123Z", "kaynak": "gpu|bengi"}
```

- Bengi'de `lab_kayit` tek tablo: `(kimlik PK, tur, ust, user_id, veri MEDIUMTEXT, silindi, guncelleme DATETIME(3), kaynak)`.
  Aynı kimlik gelince yalnız `guncelleme` daha yeniyse yazılır (son yazan kazanır).
- Dosyaların **baytları** Bengi'ye eşitlenmez (disk kotası); `dosya` kaydı ad, boyut, tür, kart ve durum taşır.
  Bengi'ye önceden yüklenen dosyalar (`lab_dosya_bekleyen`) ayrı tablo ve klasörde (`uploads/laboratuvar/`) durur.
- `veri` alanları:
  - proje: `{ad, talimat, renk, sabit}`
  - sohbet: `{baslik, proje, sabit, effort, dal_kaynak: {sohbet, mesaj}|null, son_mesaj_at}`
  - mesaj: `{rol: "kullanici"|"asistan"|"sistem", icerik, dusunce, araclar: [AracKaydi], ekler: [dosya kimliği],
    kaynaklar: [Parca], effort, model, kullanim: {girdi, cikti, dusunce}, sure_ms, durum: "tamam"|"durdu"|"hata", sira}`
    (`sira` sohbet içinde artan tam sayı; dal açılınca yeni sohbet kendi sırasıyla başlar)
  - tuval: `{sohbet, tur: "defter"|"grafik"|"sahne"|"belge"|"ispat"|"kod", ad, surum, icerik, dil, meta}`
    (her sürüm ayrı kayıt değil; `surumler` dizisi son 20 sürümü tutar: `[{surum, icerik, zaman}]`)
  - dosya: `{ad, tur, boyut, sha256, durum: "bekliyor"|"isleniyor"|"hazir"|"hata", kart, hata, sayfa_sayisi, kaynak: "yukleme"|"arxiv"|"doi"}`
  - not: `{proje, metin}` (proje notları dosyası; proje başına tek kayıt, kimlik = proje kimliği + "n")
  - sonuc: `{proje, sohbet, mesaj, baslik, ifade, rozet: "hesaplandi"|"ispatlandi"|"dogrulanmadi", kanit}`
  - gece: `{proje, hedef, sinirlar, bitti_olcutu, durma, uyanma, durum, plan, rapor, adimlar}`
  - beceri: `{ad, aciklama, govde}` (kişinin kendi becerileri)

## Ajan servisi API (tarayıcı → GPU)

Taban `https://<gpu>/api`. CORS: yalnız `BENGI` kökeni, `Authorization` ve `Content-Type` başlıkları. Hepsi JSON;
hata `{"hata": "kod", "mesaj": "Türkçe açıklama"}` ve uygun HTTP kodu (401 anahtar, 403 rol, 404, 409, 429 sınır, 503 model hazır değil).

| Yöntem | Yol | Ne |
|---|---|---|
| GET | `/durum` | `{model: {ad, hazir, tok_sn}, rol, kalan_mesaj (null = sınırsız), sira_uzunlugu, pencere: {bitis_iso\|null}, koruma, surum}` |
| GET/POST | `/projeler` | liste / oluştur `{ad, talimat}` |
| PATCH/DELETE | `/projeler/{id}` | `{ad, talimat, sabit}` |
| GET/PUT | `/projeler/{id}/notlar` | `{metin}` |
| GET | `/projeler/{id}/sonuclar` | sonuç defteri |
| GET/POST | `/sohbetler?proje=` | liste (son 200) / oluştur `{proje, baslik?}` |
| GET/PATCH/DELETE | `/sohbetler/{id}` | `{sohbet, mesajlar, tuval}` / `{baslik, sabit, proje}` |
| POST | `/sohbetler/{id}/mesaj` | **SSE** (aşağı). Gövde `{icerik, effort, ekler: [], yeniden: mesaj_id?}` |
| POST | `/sohbetler/{id}/durdur` | çalışan yanıtı durdur |
| POST | `/sohbetler/{id}/dal` | `{mesaj}` → `{sohbet}` (o mesaja kadar kopya, yeni sohbet) |
| GET | `/tuval/{id}` | `{oge}` (`?surum=N` eski sürüm) |
| PUT | `/tuval/{id}` | `{icerik}` elle düzenleme → yeni sürüm |
| POST | `/tuval/{id}/calistir` | defter hücresi `{hucre: index}` ya da `{kod}` → **SSE** (arac_cikti, arac_bitti, tuval) |
| GET | `/tuval/{id}/indir?bicim=ipynb\|py\|tex\|pdf\|lean\|png\|html\|md` | dosya |
| GET | `/onizle/{id}?g=<görüntü anahtarı>` | sahne/HTML'i yalıtılmış belge olarak sunar (kendi CSP'si, ağ yok) |
| POST | `/onizle/{id}/anahtar` | `{g}` 10 dakikalık görüntü anahtarı (iframe URL'si için) |
| GET/POST | `/dosyalar?proje=` | liste / çok parçalı yükleme (`file`, `proje`) |
| POST | `/dosyalar/arxiv` | `{kimlik, proje}` (2401.01234 ya da DOI) |
| GET/DELETE | `/dosyalar/{id}` | `{dosya}` (kart dahil) |
| GET | `/dosyalar/{id}/ham` | asıl dosya |
| GET | `/ara?q=` | sohbetlerde ve dosyalarda arama `{sohbetler: [...], parcalar: [...]}` |
| GET/POST | `/beceriler` | hazırlar + kişinin kendileri / `{ad, aciklama, govde}` |
| GET/POST | `/gece` | gece görevleri / yeni `{proje, hedef, sinirlar, bitti_olcutu, durma, uyanma}` |
| POST | `/gece/{id}/onayla` \| `/gece/{id}/durdur` | |
| GET | `/disa-aktar?proje=` | ZIP (sohbetler md, defterler ipynb, Tuval, sonuçlar, LaTeX) |
| GET | `/yonetim/durum` | yalnız `yonetici`: sayılar ve sağlık |
| POST | `/yonetim/kapat` | yalnız `yonetici`: kapanış |

### SSE olayları (`POST /sohbetler/{id}/mesaj`)

`Content-Type: text/event-stream`. Her olay `event: <ad>\ndata: <json>\n\n`. 15 sn'de bir `: nabiz` yorumu.

| Olay | data |
|---|---|
| `basla` | `{kullanici_mesaj: Mesaj, yanit_id}` |
| `sira` | `{konum, neden}` (sıraya girdiyse; sonra `basla` gelir) |
| `dusunce` | `{metin}` (parça) |
| `metin` | `{metin}` (parça) |
| `arac` | `{id, ad, girdi, baslik}` (araç başladı; `baslik` kartta görünen kısa ad: "Python çalışıyor") |
| `arac_cikti` | `{id, parca, akis: "stdout"\|"stderr"}` |
| `arac_bitti` | `{id, durum: "tamam"\|"hata", ozet, sure_ms, tuval: kimlik\|null, rozet: "hesaplandi"\|"ispatlandi"\|"kismi"\|null}` |
| `tuval` | `{oge: TuvalOgesi}` |
| `kaynak` | `{parcalar: [{dosya, ad, sayfa, denklem, metin, puan}]}` |
| `koruma` | `{kategori}` (istek reddedildi; yanıt metni yine `metin` ile gelir) |
| `bitti` | `{mesaj: Mesaj, kullanim: {girdi, cikti, dusunce, tok_sn}}` |
| `hata` | `{kod, mesaj}` |

AracKaydi (mesajın içinde saklanan): `{id, ad, girdi, durum, ozet, cikti_kisa, sure_ms, tuval, rozet}`.


## Bengi API (tarayıcı → Bengi): `laboratuvar/api.php`

Yazmalar POST + `X-CSRF-Token`. Cevap `{"ok": true, ...}` ya da `{"ok": false, "hata": "kod", "mesaj": "..."}`.
Kapı: giriş, oryantasyon tamam, onaylı üye, `ozellik('laboratuvar')` (süper admin bayrak kapalıyken de girer).

| eylem | Ne |
|---|---|
| GET `durum` | `{gpu: {acik, adres, son_nabiz_sn, model, tok_sn}, rol, riza, yas, kalan_yedek}` (`acik` = son nabız 3 dk içinde) |
| POST `riza` | `{yas_18: 1, riza: 1}` → yaş beyanı ve açık rıza kaydı (`lab_riza`) |
| POST `anahtar` | `{anahtar, exp, adres}`; rıza ve yaş yoksa 403 `riza` |
| GET `liste` | `{projeler: [Kayit], sohbetler: [Kayit]}` (yalnız kendi kayıtları, silinmemiş, son 300 sohbet) |
| GET `sohbet&id=` | `{sohbet, mesajlar, tuval}` (Kayit biçiminde, `veri` açılmış) |
| POST `yeni_sohbet` | `{proje?, baslik?}` → `{sohbet}` (GPU kapalıyken) |
| POST `yedek_mesaj` | `{sohbet, icerik}` → `{kullanici_mesaj, yanit}`; GPU kapalıyken yedek model (sitenin yapay zeka sağlayıcısı), araçsız. Kayıtlar `kaynak: bengi`. |
| GET `dosyalar` | Bengi'de bekleyen dosyalar `{dosyalar: [{id, ad, boyut, tur, durum: bekliyor\|gpu\|hata, proje}]}` |
| POST `dosya_parca` | çok parçalı: `yukleme` (istemci kimliği), `ad`, `boyut`, `parca_no`, `parca_sayisi`, `proje?`, `parca` (en çok 1.5 MB). Son parçada birleşir → `{dosya}`. Dosya başına 100 MB, kişi başına 1 GB. |
| POST `arxiv` | `{kimlikler: "2401.01234, 10.1103/..."}` → her biri `tur: arxiv` bekleyen kayıt |
| POST `dosya_sil` | `{id}` |

`laboratuvar/index.php` ilk durumu `lab_ilk_durum(array $u): array` ile alır ve sayfaya `window.LAB_ILK` olarak basar:
`{csrf, ben: {id, ad, kullanici, avatar}, rol, riza, yas, gpu: {...durum.gpu}, api: "api.php", yonetici: bool,
oncelikli: bool, sinirlar: {gunluk, dosya_mb}}`.

## Effort

| Kademe | Düşünme | En çok düşünme tokenı | Araç adımı | Ek |
|---|---|---|---|---|
| `hizli` | kapalı (`chat_template_kwargs.enable_thinking=false`) | 0 | 5 | |
| `normal` | açık, `reasoning_effort: low` | 4000 | 15 | |
| `derin` | açık, `high` | 16000 | 25 | sayısal sonuç araçla doğrulanmadıysa son adımda hakem uyarısı |
| `maksimum` | açık, `high` | 32000 | 60 | 3 bağımsız çözüm (farklı `seed`) + hakem karşılaştırması |

Ayarlar `ayar.json > effort` altında; provada değişebilir.

## Araç sözleşmesi (GPU)

Her araç `lab/araclar/<modul>.py` içinde bir ya da birkaç `Arac` tanımlar:

```python
from lab.araclar.temel import Arac, AracSonucu, Baglam

async def _calistir(b: Baglam, girdi: dict) -> AracSonucu: ...

ARACLAR = [Arac(ad="python", baslik="Python çalışıyor", aciklama="...", sema={...json schema...},
               calistir=_calistir, rol_gerek=None, gece_sure_sn=3600, canli_sure_sn=600)]
```

- `Baglam`: `kullanici` (anahtar yükü), `proje` (kimlik), `sohbet`, `proje_dizini: Path`, `db`, `ayar`, `olay(ad, veri)`
  (SSE'ye olay basar), `iptal: asyncio.Event`, `model` (istemci), `gece: bool`.
- `AracSonucu`: `metin` (modele dönen, en çok `ayar.arac_cikti_karakter` = 12000; uzunsa başı + sonu, tamamı dosyaya),
  `ozet` (kart için tek satır), `durum`, `tuval` (kimlik), `rozet`, `kaynaklar`.
- Çıktı akışı `b.olay("arac_cikti", {...})` ile.
- Kayıt: `lab/araclar/__init__.py` modülleri toplar; adlar benzersiz.

Araç listesi: `python`, `defter_oku`, `lean`, `ispat`, `hakem`, `arxiv_ara`, `arxiv_getir`, `literatur` (Semantic Scholar
+ OpenAlex), `web_ara` (SearXNG), `web_oku`, `oeis`, `zbmath`, `dlmf`, `dosya_ara`, `dosya_kart`, `dosya_bolum`, `dosya_oku`,
`denklem_bul`, `tuval_yaz`, `sahne_3d`, `grafik`, `pdf_derle`, `not_yaz`, `sonuc_ekle`, `beceri_ac`, `alt_ajan`, `sabitler`.

## Ayar (`/opt/bengi-lab/ayar.json`)

```json
{"bengi": {"kok": "https://uye.bengi.org.tr", "sir": "hex64"},
 "adres": "https://srv123.hstgr.cloud",
 "modeller": {
   "ana":   {"url": "http://127.0.0.1:8000/v1", "ad": "lab-ana",   "hf": "...", "baglam": 131072, "baglam_oncelikli": 262144},
   "ispat": {"url": "http://127.0.0.1:8001/v1", "ad": "lab-ispat", "hf": "..."},
   "ocr":   {"url": "http://127.0.0.1:8002/v1", "ad": "lab-ocr",   "hf": "...", "acik": true},
   "koruma":{"url": "http://127.0.0.1:8003/v1", "ad": "lab-koruma","hf": "..."},
   "gomme": {"url": "http://127.0.0.1:8004/v1", "ad": "lab-gomme", "hf": "..."}},
 "yedek_model": {"url": "...", "anahtar": "...", "ad": "..."},
 "veri": "/opt/bengi-lab/veri",
 "kum": {"arka": "docker", "imaj": "bengi-lab-kum", "es_zamanli": 2, "cpu": 3, "ram_gb": 3, "sure_sn": 600, "gece_sure_sn": 3600},
 "lean": {"arka": "docker", "imaj": "bengi-lab-lean", "bos_kapat_sn": 600},
 "searxng": "http://127.0.0.1:8080",
 "sinirlar": {"gunluk": 50, "es_zamanli": 2, "canli_arac_adimi": 25, "dosya_mb": 200, "proje_gb": 5},
 "effort": {...yukarıdaki tablo...},
 "pencere": {"bitis": null}}
```

Geliştirmede (GPU yok) `modeller.ana.url` herhangi bir OpenAI uyumlu uç (NVIDIA ya da `ajan/testler/sahte_model.py`),
`kum.arka = "yerel"` (Docker'sız, yerel Jupyter çekirdeği), `lean.arka = "yok"`.

## Kurulum akışı

1. Yönetim > Laboratuvar > Kur: "Kurulum komutunu üret" → 24 saat geçerli tek kullanımlık `t`.
   Komut: `curl -fsSL "https://uye.bengi.org.tr/laboratuvar/kur.php?t=<t>" | sudo bash`
2. `kur.php` `t`'yi doğrular, `laboratuvar/sunucu/` altındaki dosyaları base64 gömülü bir bash betiği olarak döner
   (ayar: `LAB_SIR`, Bengi kökü, modeller, sınırlar). `t` ilk indirmede değil, kurulum `tamam` deyince yanar.
3. Betik `/opt/bengi-lab/` altına açar ve `kurulum/kur.sh`'yi çalıştırır; her adım `adim` olarak Bengi'ye gider.
4. Sağlık testi geçince `adres` + `adim saglik tamam`; Bengi `ozellik_laboratuvar` bayrağını açar.

### Kod deposu (sunucu kodu GitHub'dan)

Yönetim > Laboratuvar > Kur > Gelişmiş > Kod deposu: `sahip/depo`, dal ve gizli depo için okuma anahtarı
(`lab_depo`, `lab_depo_dal`, `lab_depo_anahtar`). Depo düzeni `taekontr/lab-uye-bengi` gibi: kökte `sunucu/`
(bu repodaki `laboratuvar/sunucu/` ile aynı).

- Ayarlıysa `kur.php`'nin betiği kodu önce GitHub'dan indirir (`/repos/<ad>/tarball/<dal>`, `sunucu/` klasörü,
  testler ve bağlantılar hariç); indiremezse gömülü Bengi kopyasını açar. `ayar.json`'a `depo` yazılır.
- Durum > Kod > **Depodan güncelle**: `lab_guncelle` isteği. Gözcü her dakika köprüye `guncelleme` sorar; istek
  varsa depo bilgisini `ayar.json`'a (kalıcı ek) yazar ve `kurulum/depo.py guncelle`'yi `bengi-lab-guncelle`
  systemd birimi olarak başlatır. `depo.py` son commit'i indirir, dosyaları `os.replace` ile yerine koyar,
  `durum/kurulum.json`'a `kod` yazar, `adim guncelleme` bildirir ve `kur.sh`'yi çalıştırır (imzası değişen adımlar
  yeniden kurulur, sağlık testi koşar). İstek bir saat içinde alınmazsa düşer. Kurulum çalışırken gözcü sormaz.
- Bengi'nin PHP sayfaları (`bengi/`) bu yoldan güncellenmez; onlar ana depodan Plesk ile gelir.

## Gece modu

Görev: hedef, sınırlar, bitti ölçütü, durma kuralları (varsayılan: aynı hata 3 kez, 45 dk sonuç defterine bir şey girmemesi,
token/süre bütçesi, sınır dışı adım), uyanma saati. Plan → (isteğe bağlı onay) → kuyruk (alt ajanlar paralel) → her 10 adımda
ya da 15 dk'da ara kayıt → takılınca dur, nedenini yaz, sıradakine geç → her alt görev sonunda hakem → uyanma saatinde
sabah raporu (sohbetin başına kart + `kutu_bildir`/push için Bengi'ye `esitle` ile `gece` kaydı, `rapor` dolu).

## Dosya hattı

Al → türünü anla → metne çevir (arXiv LaTeX kaynağı > PyMuPDF metni > OCR modeli; docx/odt pandoc; tex/bib/kod olduğu gibi;
CSV/HDF5/FITS/npy şema özeti) → temizle → dört katman (kart ~500 token, bölüm özetleri ~3000, parçalar 800 ile 1500 token
bölüm sınırına saygılı ve denklem/ispat bölmeden, tam metin) → indeks (SQLite FTS5 BM25 + gömme vektörleri + normalleştirilmiş
LaTeX denklem indeksi) → `dosya` kaydı `hazir`.

## Koruma katmanı

Yalnız üç kategori: kitle imha silahı yapımı (biyolojik, kimyasal, nükleer, radyolojik), çocukları cinselleştiren içerik,
kendine zarar verme yöntemi. Koruma modeli kullanıcı mesajını sınıflar; kategori varsa model çağrılmaz, sabit bir Türkçe
cevap döner ve yalnız `{zaman, user_id, kategori}` günlüğe yazılır (içerik yazılmaz). Kendine zarar kategorisinde cevap
yardım hatlarını da içerir. Koruma modeli çalışmıyorsa `uye` rolü için mesaj kabul edilmez (güvenli taraf), `oncelikli`
için koruma kapalıysa sorun yok.

## Gizlilik

- Sohbet içerikleri hiçbir günlüğe yazılmaz (ajan, vLLM `--disable-log-requests`, Caddy erişim günlüğü kapalı).
- Günlükte yalnız zaman, user_id, token sayısı, araç adı, hata kodu.
- Bir üyenin kum çekirdeği, dosyaları ve projeleri yalnız onun; yönetici dahil kimse API'den başkasınınkini alamaz.

## Çekirdekten gelen kesinleşmiş kararlar (ajan çekirdeği yazıldı, 79 test)

1. GPU API cevapları Kayit biçiminde (`veri` açılmış): listeler çoğul anahtarla (`{projeler}`, `{sohbetler}`, `{dosyalar}`,
   `{gorevler}`), tekiller tekil (`{proje}`, `{sohbet}`, `{dosya}`, `{gorev}`, `{oge}`).
2. Yeni SSE olayı `sistem` `{metin}` (ör. yedek modele geçiş notu).
3. Mesaj durumu `calisiyor` olabilir (yanıt başta yer tutucu kaydedilir, 10 sn'de bir ara kayıt). `GET /sohbetler/{id}` ve
   listede `calisiyor: yanit_id|null` (sayfa yenilenirse arayüz "hâlâ yazıyor" gösterip yoklar). Gece raporu mesajı
   `rol: "sistem"`, `sira: 0`, `kart: "gece_raporu"`.
4. AracKaydi'da `konum`: araç başladığında yanıt metninin uzunluğu; arayüz kartı metnin o noktasına yerleştirir.
5. HMAC anahtarı LAB_SIR dizgesinin kendisi (PHP `hash_hmac('sha256', $veri, $sir)` ile aynı, hex'ten çözülmez).
6. Araç modülleri: `lab.kum.KumYoneticisi`, `lab.lean.LeanIstemcisi`, `lab.dosya_hatti.DosyaHatti` (ya da modülde
   `olustur(...)`); kurucu parametreleri adla doldurulur: `ayar`, `model`, `depo`, `veri_dizini`. İsteğe bağlı `async baslat()`.
   `Arac`'a isteğe bağlı `gerek` listesi ("kum", "lean", "dizin"): o nesne yoksa araç listeden düşer.
7. Tuval biçimleri `lab/tuval.py` başında: defter = ipynb JSON; grafik = Plotly figür JSON'u (meta.bicim "svg" ise SVG);
   sahne = tam HTML ya da three.js kodu, meta.bicim "3dmol"/"plotly"; belge = Markdown+LaTeX (meta.bicim "latex" ise LaTeX,
   meta.pdf yolu); ispat = Lean 4; kod = kaynak (dil alanı). Vendor yolları `lab/onizle.py` başında, `/api/vendor/` altından.
8. Dosya kaydında ek alanlar `yol`, `bengi_id`, `ilerleme`.
9. Ayarda ek varsayılanlı anahtarlar: `esitleme`, `gece`, `oncelik`, `sira_bekleme_sn`, `cevap_max_token`, `model_yeniden_bekleme`.

## CAD ve mühendislik (Eser'in isteği: "ciddi bir makine inşa edebilsin")

3D yalnız görselleştirme değil: parametrik CAD (CadQuery ve build123d, kum imajında), montaj (parçalar ve aralarındaki
bağlantılar), kinematik, basit dayanım ve fizik analizi, STEP / STL / GLB çıktısı.

- Araç `cad` (kumda çalışan Python betiği; modelin yazdığı CadQuery/build123d kodu `lab_cad` yardımcı kütüphanesini kullanır).
- Tuval türü `cad`: `icerik` = JSON
  ```json
  {"birim": "mm",
   "parcalar": [{"kimlik": "govde", "ad": "Gövde", "ust": null, "malzeme": "AL6061", "renk": "#9aa3ad",
                 "olcu": {"x": 120, "y": 80, "z": 40}, "hacim_mm3": 1.2e5, "kutle_kg": 0.33,
                 "dosyalar": {"glb": "cad/<tuval>/govde.glb", "stl": "...", "step": "..."},
                 "konum": [[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]}],
   "baglantilar": [{"kimlik": "m1", "tur": "sabit|donel|kayar|silindirik|kuresel|disli",
                    "a": "govde", "b": "mil", "eksen": [0,0,1], "merkez": [0,0,20], "sinir": [-180, 180], "oran": null}],
   "montaj": {"glb": "cad/<tuval>/montaj.glb", "step": "cad/<tuval>/montaj.step"},
   "kinematik": {"serbestlik": 1, "kareler": [{"t": 0, "eklemler": {"m1": 0}}]},
   "analiz": [{"tur": "kutle|agirlik_merkezi|eylemsizlik|gerilme|cakisma|dinamik", "parca": "mil", "sonuc": {...}, "ozet": "..."}],
   "parametreler": {"mil_cap": 10}}
  ```
  `meta.kod`: CAD kodu (yeniden üretmek ve parametre değiştirmek için).
- Dosyalar proje dizininde `cad/<tuval kimliği>/`. Arayüz GLB'yi `GET /api/tuval/{id}/dosya?yol=<proje dizinine göre yol>`
  ile alır (Bearer), kendi sayfasında three.js GLTFLoader ile gösterir: parça ağacı, seçince ölçüler/malzeme/kütle,
  bağlantılar, kinematik kaydırıcılar (eklem değerleri), patlatılmış görünüm, kesit, ölçüm, analiz sonuçları,
  STEP/STL/GLB indirme.

## Doğrulama katmanı (Eser'in isteği: "yanlış bir şey söyleyemesin")

Her asistan cevabından sonra (hızlı effort hariç) `lab/dogrulama.py` cevabı denetler:
1. İddiaları çıkarır (sayısal sonuç, sembolik eşitlik, teorem/ispat, birimli fizik niceliği, kaynak gerektiren olgu).
2. Her birini denetler: sayısal ve sembolik iddialar SymPy/NumPy ile kumda yeniden hesaplanır; birimli nicelikler Pint
   ile boyut analizi; ispatlar Lean'de denenmişse sonucu; kaynaklı iddialar o sohbette gelen kaynak parçalarıyla karşılaştırılır;
   araç çıktısıyla zaten hesaplanmış iddia `hesaplandi`.
3. Etiketler: `dogrulandi` (araçla bağımsız kontrol edildi), `ispatlandi` (Lean), `kaynakli` (kaynak parçası destekliyor),
   `dogrulanmadi` (kontrol edilemedi), `celiski` (kontrol iddiayla çelişiyor).
4. SSE olayı `dogrulama` `{iddialar: [{metin, tur, durum, kanit, arac}], ozet: {dogrulandi, dogrulanmadi, celiski}}`;
   mesajın `veri.dogrulama` alanına yazılır. `celiski` varsa ajan bir tur daha düzeltme yapar (en çok 1 kez) ve
   düzeltilmiş cevabı yazar; düzeltilemezse cevabın sonuna açık bir uyarı eklenir.
5. Arayüz cevabın altında "Doğrulama" şeridi gösterir: her iddia için rozet; emin olunamayanlar açıkça görünür.
Sistem istemi: emin değilsen söyle; tahmini "tahmin" diye işaretle; hesaplamadığın sayıyı verme.

## Pencere ve kredi

- Pencere süresi sabit değil: Yönetim > Laboratuvar'da `lab_pencere_saat` (varsayılan 30) ve isteğe bağlı başlangıç.
  Bitiş = başlangıç + süre; nabız cevabındaki `ayar.pencere.bitis` (ISO) GPU'nun `ayar.pencere.bitis`'ini günceller,
  `/durum` ve oda sayacı bunu gösterir. Kredi sayacı: `lab_kredi_toplam` (3000) ve `lab_kredi_saatlik` (75; Eser'in seçtiği Hostinger RTX PRO 6000 boyutu: 8 çekirdek, 16 GB RAM, 200 GB disk; 3000 kredi yaklaşık 40 saat; deneme RTX 4090 42, RTX 5090 66);
  sunucunun açık kaldığı süre ilk `adim` olayından sayılır.

## Deneme modu (küçük GPU, örn. 24 GB)

Eser asıl GPU'dan önce 24 GB'lık bir sunucuda bağlantıyı ve odayı uçtan uca denemek istiyor.
- Kur sayfasında kip seçimi: **Asıl kurulum** ya da **Deneme (küçük GPU)**. Komut `?t=...&kip=deneme` taşır; betik VRAM'i
  de ölçer, 80 GB'ın altında asıl kip istenmişse uyarıp deneme kipine geçer (ekranda büyük "DENEME MODU" yazısı).
- Ana model seçimi (asıl ve deneme): adaylar sırayla denetlenir; var olan, bu GPU'da çalışan (FP4 yalnız Blackwell'de)
  ve ispat ya da OCR modelini kapattırmadan sığan ilk aday seçilir, öyle yoksa sığan ilk aday. Önce sansürsüz adaylar,
  en sonda Qwen'in kendi sürümleri:
  - `orcarouter/Qwen3.8-27B-Uncensored-FP8`: kilitli; Yönetim > Laboratuvar > Kur > Gelişmiş'e Hugging Face anahtarı
    girilirse (modelin sayfasında koşullar kabul edilmiş olmalı) iner. 48 GB ve üstü.
  - `huihui-ai/Huihui-Qwen3.8-27B-abliterated` (bf16, ~56 GB): asıl kipte, pratikte 141 GB'lık kartta.
  - `twolven/Qwen3.8-27B-abliterated-AWQ-MTP` (W4A16, ~19 GB): 32 GB ve üstü.
  - `sakamakismile/Huihui-Qwen3.8-27B-abliterated-NVFP4` (deneme, yalnız Blackwell).
  - Sansürlü yedekler: `Qwen/Qwen3.8-27B-FP8`, `Qwen/Qwen3-32B-FP8` (asıl); `RedHatAI/Qwen3.8-27B-INT4`, `Qwen/Qwen3-14B-AWQ`,
    `Qwen/Qwen3-8B-FP8`, `Qwen/Qwen3-8B` (deneme). 24 GB'lık kartta sansürsüz aday sığmaz, 14B kurulur.
  - Seçilen ana model vLLM'de açılmazsa (doktor "sonraki_model" der ya da düzeltme kalmazsa) sıradaki uygun adaya geçilir,
    indirilir ve yeniden açılır (secim.json > ana_yedekler).
- Deneme kipinde ispat yok (ispat aracı
  ana modelle çalışır), OCR yok, koruma `Qwen/Qwen3Guard-Gen-0.6B`, gömme `Qwen/Qwen3-Embedding-0.6B`. Kum ve Lean aynı.
- Bengi'de durum "Deneme kurulumu" diye görünür; deneme bitince Yönetim'de "Deneme verilerini sil" düğmesi
  (yalnız deneme sırasında oluşan `lab_kayit` satırları, `lab_kayit.kip = 'deneme'`).

## Model motoru

`ayar.json > motor` (Bengi > Yönetim > Laboratuvar formlarındaki "Model motoru", `lab_motor`; varsayılan `llamacpp`):

- `llamacpp`: ana model `llama-server` (resmi `ghcr.io/ggml-org/llama.cpp:server-cuda13` ya da `server-cuda`, sürücünün CUDA'sına göre)
  ile GGUF'tan açılır; derleme yok. `modeller.json > gguf`: adaylar (sansürsüz Huihui GGUF, sonra unsloth), nicem sırası
  (Q8_0 → Q4), kalan VRAM'e en az 32K yuva bağlamıyla sığan en kaliteli dosya seçilir. Yuva sayısı (`-np`) bağlam
  yettikçe 4'e kadar. Koruma ve gömme işlemcide llama.cpp ile çalışır (`gguf > islemci`, imaj `llama.cpp:server`, `-ngl 0`);
  GPU'da tek süreç kalır (Hostinger'ın haishare GPU sırası birden çok süreci bekletiyordu). Asıl kipte ispat ve OCR vLLM'de. Ajan için
  `modeller.ana.sunucu_baglam` ve `oncelik_destek=false` yazılır. Görsel (mmproj) şimdilik yok.
- `vllm_hizli`: bütün vLLM servisleri `--enforce-eager` (torch.compile ve CUDA grafikleri yok).
- `vllm`: tam (ilk açılışta derleme; önbellek `onbellek/vllm`'de kalır).
- llama.cpp ana modeli açamazsa (bir kez bağlam küçültülerek denenir) `secim.motor = vllm_hizli` olur, safetensors ana
  model iner ve plan yeniden yazılır.

## Erişim: doğrudan ya da tünel

`ayar.json > erisim`: `otomatik` (varsayılan) ya da `tunel`. Otomatikte `caddy` adımı önce Let's Encrypt sertifikası dener; sunucuya 80/443 dışarıdan ulaşılamıyorsa (konteyner tipi, port yönlendirmeli GPU sunucusu) `kurulum/tunel.sh` ile Cloudflare hızlı tüneline geçer (`bengi-lab-tunel.service`, `cloudflared tunnel --url http://127.0.0.1:7000`, metrik 127.0.0.1:20241). Seçilen yol `erisim_gercek` (`dogrudan` | `tunel`) olarak kalıcı ayara yazılır. Tünel adresi (`https://<ad>.trycloudflare.com`) cloudflared yeniden başlarsa değişir; gözcü dakikada bir `/quicktunnel`dan okur, değiştiyse ayara yazar, köprüyle `adres` gönderir ve ajanı yeniden başlatır. Cloudflare tek istekte 100 MB üstünü kabul etmez.

Bengi'den kurulum: Yönetim > Laboratuvar formu (phpseclib) sunucuya SSH ile bağlanır, uygunluğu denetler (GPU, RAM, disk, sudo, systemd, konteyner, 80/443'e geçici dinleyiciyle dışarıdan erişim), uygunsa `lab_erisim`'i yazar, komut üretir ve `nohup setsid` ile arka planda başlatır. Şifre yalnız istek süresince bellekte durur.

## Kurulum doktoru (köprü eylemi `teshis`)

Bir kurulum adımı ya da bir vLLM model sunucusu bilinen düzeltmelerle açılmazsa sunucu günlüğün son satırlarını (gizliler `kopru.arindir` ile silinmiş) ve o an güvenle uygulanabilecek düzeltmelerin listesini köprüyle gönderir: `{"eylem":"teshis","adim","gunluk","secenekler":[{id,aciklama,parametreler}],"denenenler"}`. Bengi (`lab_teshis`) sitenin yapay zekasına (Yönetim > Yapay zeka; NVIDIA ya da Gemini) sorar; model yalnız listeden bir `secim`, sınırlı `parametreler` ve kısa Türkçe `teshis` döner. Liste dışı seçim yok sayılır; sunucu (`doktor.py`) parametreleri kendi sınırlarına kırpar ve düzeltmeyi kendi kodundan uygular. Yapay zeka hiçbir zaman komut yazmaz. Saatte en çok 20 soru (`lab_teshis_sayac`); yapay zeka kapalıysa ya da cevap yoksa adım bir kez yeniden denenir.

- Kurulum adımları (`kur.sh`): `tekrar`, `lean_kapat` (imajlar), `atla` (searxng, gozcu), `vazgec`; adım başına en çok 3 soru.
- vLLM (`modeller.py vllm_secenekleri`): `yeniden_dene`, `baglam_kucult`, `pay_degistir`, `eager`, `bayrak_kaldir`, `yama` (başlangıç bellek ölçümü kontrolünü kapatan türev imaj), `torchcodec_kaldir`, `eski_surum`, `vazgec`; model başına en çok 3 soru.
- Ayrıca birden çok model aynı GPU'daysa türev `-yama` imaj baştan kullanılır ve her model açıldıktan sonra GPU belleği oturana kadar beklenir (`_bellek_otursun`).
