-- 2026-12: Laboratuvar (docs/LABORATUVAR.md, includes/laboratuvar.php, laboratuvar/).
-- Fizik, matematik ve bilim araştırma odası. Asıl iş GPU sunucusunda döner; Bengi geçmişin yedeğini tutar,
-- anahtar verir, GPU kapalıyken yedek modelle cevap verir. Ayarlar site_ayarlari'nda lab_ önekiyle.
-- Sohbet içerikleri yalnız sahibine döner; yönetim yalnız sayıları görür.
SET NAMES utf8mb4;

-- lab_modeller ve lab_son_nabiz JSON'ları 255 harfe sığmaz. Genişletmek eski değerlere dokunmaz.
ALTER TABLE site_ayarlari MODIFY deger TEXT NOT NULL;

-- Eşitlenen her şey (Kayit): proje, sohbet, mesaj, tuval, dosya kartı, not, sonuç, gece görevi, beceri.
-- guncelleme UTC'dir (GPU'nun ISO zamanı); aynı kimlik gelince yalnız daha yenisi yazılır.
CREATE TABLE IF NOT EXISTS lab_kayit (
    kimlik VARCHAR(80) NOT NULL PRIMARY KEY,
    tur ENUM('proje','sohbet','mesaj','tuval','dosya','not','sonuc','gece','beceri') NOT NULL,
    ust VARCHAR(80) NULL,
    user_id INT NOT NULL,
    veri MEDIUMTEXT NOT NULL,
    silindi TINYINT(1) NOT NULL DEFAULT 0,
    guncelleme DATETIME(3) NOT NULL,
    kaynak ENUM('gpu','bengi') NOT NULL DEFAULT 'gpu',
    kip ENUM('asil','deneme') NOT NULL DEFAULT 'asil',
    sira INT NULL,                                  -- mesajın sohbet içindeki sırası (veri.sira'nın kopyası)
    bildirildi TINYINT(1) NOT NULL DEFAULT 0,       -- gece raporu sahibine bir kez bildirildi
    KEY idx_labk_kisi (user_id, tur, guncelleme),
    KEY idx_labk_ust (ust),
    KEY idx_labk_imlec (guncelleme, kimlik),
    KEY idx_labk_kip (kip)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 18 yaş beyanı ve açık rıza. Geri alınınca satır kalır (kanıt), geri_at dolar.
CREATE TABLE IF NOT EXISTS lab_riza (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    yas_18 TINYINT(1) NOT NULL DEFAULT 0,
    riza_surum SMALLINT NOT NULL,
    zaman DATETIME NOT NULL,
    geri_at DATETIME NULL,
    KEY idx_labr_kisi (user_id, geri_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- GPU'ya geçmeyi bekleyen dosyalar (uploads/laboratuvar/) ve arXiv/DOI istekleri.
CREATE TABLE IF NOT EXISTS lab_dosya_bekleyen (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    proje VARCHAR(80) NULL,
    ad VARCHAR(255) NOT NULL,
    boyut BIGINT NOT NULL DEFAULT 0,
    tur ENUM('dosya','arxiv') NOT NULL DEFAULT 'dosya',
    kaynak_kimlik VARCHAR(120) NULL,                -- arXiv kimliği ya da DOI
    yol VARCHAR(255) NULL,                          -- uploads/laboratuvar altına göre; arXiv'de boş
    sha256 CHAR(64) NULL,
    durum ENUM('bekliyor','gpu','hata') NOT NULL DEFAULT 'bekliyor',
    olusturma DATETIME NOT NULL,
    alindi_at DATETIME NULL,                        -- GPU aldığını bildirdi
    KEY idx_labd_kisi (user_id, durum),
    KEY idx_labd_durum (durum, olusturma)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Kurulum komutları: anahtarın kendisi değil SHA-256 özeti saklanır. 24 saat geçerli; "saglik tamam" gelince yanar.
CREATE TABLE IF NOT EXISTS lab_kurulum (
    id INT AUTO_INCREMENT PRIMARY KEY,
    anahtar_ozeti CHAR(64) NOT NULL,
    kip ENUM('asil','deneme') NOT NULL DEFAULT 'asil',
    durum ENUM('bekliyor','indirildi','calisiyor','hata','tamam','kapandi','iptal') NOT NULL DEFAULT 'bekliyor',
    olusturma DATETIME NOT NULL,
    gecerlilik DATETIME NOT NULL,                   -- anahtarın son geçerli anı
    indirme DATETIME NULL,                          -- betik en son ne zaman indirildi
    ilk_adim DATETIME NULL,                         -- sunucudan ilk haber (kredi sayacı buradan başlar)
    son_adim VARCHAR(60) NULL,
    saatlik DECIMAL(10,2) NULL,                     -- bu sunucunun saatlik kredisi
    bitis DATETIME NULL,                            -- kurulum bitti (saglik tamam)
    kapanis DATETIME NULL,                          -- kapanış eşitlemesi bitti
    son_haber DATETIME NULL,                        -- sunucudan son adım ya da nabız
    olusturan_id INT NULL,
    UNIQUE KEY uq_labku_ozet (anahtar_ozeti),
    KEY idx_labku_durum (durum, indirme)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Kurulum adımları, kapanış ve nabız özetleri. Kişisel içerik yok.
CREATE TABLE IF NOT EXISTS lab_olay (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    tur ENUM('adim','nabiz','kapanis','esitle','komut') NOT NULL,
    kurulum_id INT NULL,
    ad VARCHAR(60) NOT NULL DEFAULT '',
    durum VARCHAR(20) NOT NULL DEFAULT '',
    mesaj VARCHAR(2000) NULL,
    yuzde TINYINT NULL,
    zaman DATETIME NOT NULL,
    KEY idx_labo_tur (tur, zaman),
    KEY idx_labo_kurulum (kurulum_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Yönetimden "sınırsız kullanım" verilen kişiler.
CREATE TABLE IF NOT EXISTS lab_sinirsiz (
    user_id INT NOT NULL PRIMARY KEY,
    veren_id INT NULL,
    zaman DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Yedek modelin günlük sayacı (gün İstanbul saatine göre).
CREATE TABLE IF NOT EXISTS lab_kullanim (
    user_id INT NOT NULL,
    gun DATE NOT NULL,
    yedek_mesaj INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, gun)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Köprüde aynı imzanın ikinci kez kabul edilmemesi için (10 dakika tutulur).
CREATE TABLE IF NOT EXISTS lab_imza (
    imza CHAR(64) NOT NULL PRIMARY KEY,
    zaman DATETIME NOT NULL,
    KEY idx_labi_zaman (zaman)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
