<?php
/**
 * laboratuvar/kur.php?t=<anahtar>&kip=asil|deneme: tek satırlık kurulumun indirdiği bash betiği.
 *
 *   curl -fsSL "https://uye.bengi.org.tr/laboratuvar/kur.php?t=...&kip=asil" | sudo bash
 *
 * Anahtar Yönetim > Laboratuvar > Kur'da üretilir, 24 saat geçerlidir, sunucuda yalnız SHA-256 özeti durur. Kurulum yarıda
 * kalırsa aynı komut 24 saat içinde yeniden çalıştırılabilir; sunucu "saglik tamam" deyince anahtar yanar.
 * Betik laboratuvar/sunucu/ altındaki dosyaları (testler ve önbellekler hariç) base64 gömülü taşır, /opt/bengi-lab/ayar.json'u
 * yazar ve kurulum/kur.sh'yi çalıştırır (includes/laboratuvar.php > lab_kurulum_betigi).
 */
require_once __DIR__ . '/../config.php';
require_once __DIR__ . '/../includes/db.php';
require_once __DIR__ . '/../includes/auth.php';
require_once __DIR__ . '/../includes/functions.php';
require_once __DIR__ . '/../includes/laboratuvar.php';

if (session_status() === PHP_SESSION_ACTIVE && empty($_COOKIE[session_name()])) {
    session_destroy();
    header_remove('Set-Cookie');
}
header('Content-Type: text/plain; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');

/** Geçersiz istekte de bash'in anlayacağı kısa bir betik döner: kullanıcı ekranında nedeni görür. */
function kur_red(string $mesaj, int $kod = 200): never
{
    http_response_code($kod);
    echo "#!/usr/bin/env bash\necho " . lab_bash_dizge('Bengi Laboratuvarı: ' . $mesaj) . " >&2\nexit 1\n";
    exit;
}

if (!lab_hazir()) kur_red('Bengi\'de Laboratuvar tabloları kurulmamış. Önce kurulum sayfasından veritabanını kur.');
if (eylem_sayisi('lab_kur', 10) >= 30) kur_red('Çok fazla deneme oldu; birkaç dakika sonra yeniden dene.');
eylem_kaydet('lab_kur');

$t = (string)($_GET['t'] ?? '');
$k = lab_kurulum_dogrula($t);
if (!$k) kur_red('Bu kurulum bağlantısı geçersiz, kullanılmış ya da süresi dolmuş. Yönetim > Laboratuvar > Kur\'dan yeni komut üret.');
$kip = in_array($_GET['kip'] ?? '', ['asil', 'deneme'], true) ? (string)$_GET['kip'] : (string)$k['kip'];
if (!is_file(__DIR__ . '/sunucu/kurulum/kur.sh')) kur_red('Sunucu dosyaları Bengi\'de eksik (laboratuvar/sunucu/kurulum/kur.sh yok). GitHub\'dan yeniden çek.');

/* Ayrı depodan kurulum (bengi-laboratuvar deposundaki kur.sh): dosyalar depodan gelir, Bengi yalnız ayar.json'u verir */
if (($_GET['bicim'] ?? '') === 'ayar') {
    $ayar = json_encode(lab_kurulum_ayari($kip), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_PRETTY_PRINT);
    db()->prepare("UPDATE lab_kurulum SET indirme = ?, kip = ?, durum = IF(durum = 'bekliyor', 'indirildi', durum) WHERE id = ?")
        ->execute([lab_simdi(), $kip, (int)$k['id']]);
    lab_olay_yaz('adim', 'indirme', 'tamam', 'Kurulum ayarı ayrı depodan kurulum için indirildi (' . ($kip === 'deneme' ? 'deneme' : 'asıl') . ')', null, (int)$k['id']);
    header('Content-Type: application/json; charset=utf-8');
    echo $ayar . "\n";
    exit;
}

$betik = lab_kurulum_betigi($kip);
db()->prepare("UPDATE lab_kurulum SET indirme = ?, kip = ?, durum = IF(durum = 'bekliyor', 'indirildi', durum) WHERE id = ?")
    ->execute([lab_simdi(), $kip, (int)$k['id']]);
lab_olay_yaz('adim', 'indirme', 'tamam', 'Kurulum betiği indirildi (' . ($kip === 'deneme' ? 'deneme' : 'asıl') . ')', null, (int)$k['id']);
header('Content-Length: ' . strlen($betik));
echo $betik;
