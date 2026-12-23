<?php
/**
 * laboratuvar/api.php: tarayıcı ↔ Bengi JSON ucu (docs/LABORATUVAR.md > Bengi API; mantık includes/laboratuvar.php).
 *
 *   GET  durum                     GPU açık mı, rol, rıza, yaş, kalan yedek hakkı
 *   POST riza (yas_18, riza)       18 yaş beyanı ve açık rıza
 *   POST riza_geri                 rızayı geri al: Bengi'deki bütün Laboratuvar kayıtları silinir
 *   POST anahtar                   GPU için 12 saatlik imzalı anahtar
 *   GET  liste                     kendi projeleri ve son 300 sohbeti
 *   GET  sohbet (id)               sohbet, mesajlar, Tuval
 *   POST yeni_sohbet (proje?, baslik?)          GPU kapalıyken
 *   POST yedek_mesaj (sohbet, icerik)           GPU kapalıyken yedek model, araçsız
 *   GET  dosyalar                  Bengi'de bekleyen dosyalar
 *   POST dosya_parca (yukleme, ad, boyut, parca_no, parca_sayisi, proje?, parca)   en çok 1.5 MB parça
 *   POST arxiv (kimlikler, proje?) | dosya_sil (id)
 * Yazmalar POST + X-CSRF-Token (ya da csrf_token alanı). Cevap {"ok": true, ...} ya da {"ok": false, "hata", "mesaj"}.
 * Kapı: giriş, oryantasyon, onaylı üye, ozellik('laboratuvar') (süper admin bayrak kapalıyken de girer), 18 yaş engeli yok.
 */
require_once __DIR__ . '/../config.php';
require_once __DIR__ . '/../includes/db.php';
require_once __DIR__ . '/../includes/auth.php';
require_once __DIR__ . '/../includes/functions.php';
require_once __DIR__ . '/../includes/onboarding.php';
require_once __DIR__ . '/../includes/ozellik.php';
require_once __DIR__ . '/../includes/laboratuvar.php';

header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');
ob_start();

function yanit(array $veri, int $kod = 200): never
{
    while (ob_get_level()) ob_end_clean();
    http_response_code($kod);
    echo json_encode($veri, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}
function hata(string $mesaj, string $kod = 'hata', int $http = 200): never
{
    yanit(['ok' => false, 'hata' => $kod, 'mesaj' => $mesaj], $http);
}

$u = aktif_kullanici();
if (!$u) hata('Oturumun kapanmış; sayfayı yenile.', 'oturum', 401);
if (!oryantasyon_tamamlandi_mi($u) || !uye_onayli_mi($u)) hata('Üyeliğin onaylanınca açılır.', 'onay', 403);
if (!lab_hazir()) hata('Laboratuvar kuruluyor; biraz sonra yeniden dene.', 'kurulum', 503);
if (!ozellik('laboratuvar') && !super_admin_mi($u)) hata('Laboratuvar şu an kapalı.', 'kapali', 403);
if (lab_yas_engeli($u)) hata('Laboratuvar 18 yaşını doldurmuş üyeler için.', 'yas', 403);

$uid = (int)$u['id'];
$eylem = (string)($_GET['eylem'] ?? ($_POST['eylem'] ?? ''));
$okumalar = ['durum', 'liste', 'sohbet', 'dosyalar'];
$yontem = $_SERVER['REQUEST_METHOD'] ?? 'GET';

/* JSON gövdesi de kabul edilir (fetch ile application/json) */
$govde = [];
if ($yontem === 'POST' && str_starts_with(strtolower((string)($_SERVER['CONTENT_TYPE'] ?? '')), 'application/json')) {
    $j = json_decode((string)file_get_contents('php://input', false, null, 0, 64 * 1024), true);
    if (is_array($j)) $govde = $j;
}
$g = function (string $k) use ($govde): string {
    $v = $govde[$k] ?? ($_POST[$k] ?? ($_GET[$k] ?? ''));
    return is_scalar($v) ? (string)$v : '';
};
if ($eylem === '' && isset($govde['eylem'])) $eylem = (string)$govde['eylem'];

if (in_array($eylem, $okumalar, true)) {
    if ($yontem !== 'GET' && $yontem !== 'POST') hata('Yöntem desteklenmiyor.', 'yontem', 405);
} else {
    if ($yontem !== 'POST') hata('Bu işlem POST ister.', 'yontem', 405);
    if (!csrf_dogrula($_SERVER['HTTP_X_CSRF_TOKEN'] ?? ($_POST['csrf_token'] ?? ($govde['csrf_token'] ?? null)))) {
        hata('Oturum yenilendi; sayfayı yenileyip tekrar dene.', 'csrf', 400);
    }
}

$rizaSart = function () use ($uid): void {
    if (!lab_riza_var_mi($uid)) hata('Önce Laboratuvar için onay ver.', 'riza', 403);
};

try {
    switch ($eylem) {
        case 'durum':
            yanit(['ok' => true, 'gpu' => lab_gpu_durum(), 'rol' => lab_rol($u), 'riza' => lab_riza_var_mi($uid), 'yas' => lab_riza_var_mi($uid),
                   'kalan_yedek' => lab_kalan_yedek($u), 'pencere' => ['bitis' => lab_pencere()['bitis']], 'kip' => lab_kip()]);

        case 'riza':
            if ($g('yas_18') !== '1' || $g('riza') !== '1') hata('Devam etmek için 18 yaşını doldurduğunu beyan edip onay vermelisin.', 'riza_eksik');
            lab_riza_ver($uid);
            yanit(['ok' => true, 'riza' => true, 'yas' => true]);

        case 'riza_geri':
            $n = lab_riza_geri($uid);
            yanit(['ok' => true, 'riza' => false, 'silinen' => $n]);

        case 'anahtar':
            $rizaSart();
            if (eylem_sayisi('lab_anahtar', 10, $uid) >= 60) hata('Çok sık anahtar istendi; biraz bekle.', 'hiz', 429);
            eylem_kaydet('lab_anahtar', $uid);
            $a = lab_anahtar_uret($u);
            if (!$a['ok']) hata($a['mesaj'], $a['hata'], 503);
            yanit(['ok' => true, 'anahtar' => $a['anahtar'], 'exp' => $a['exp'], 'adres' => $a['adres'], 'rol' => $a['rol']]);

        case 'liste':
            $rizaSart();
            yanit(['ok' => true] + lab_liste($uid));

        case 'sohbet':
            $rizaSart();
            $s = lab_sohbet($uid, $g('id'));
            if (!$s) hata('Bu sohbet bulunamadı.', 'yok', 404);
            yanit(['ok' => true] + $s);

        case 'yeni_sohbet':
            $rizaSart();
            if (eylem_sayisi('lab_sohbet', 10, $uid) >= 60) hata('Biraz yavaş; birkaç saniye sonra tekrar dene.', 'hiz', 429);
            eylem_kaydet('lab_sohbet', $uid);
            $p = $g('proje');
            $s = lab_yeni_sohbet($uid, $p !== '' ? $p : null, $g('baslik'));
            if (!$s['ok']) hata($s['mesaj'], $s['hata']);
            yanit($s);

        case 'yedek_mesaj':
            $rizaSart();
            $r = lab_yedek_mesaj($u, $g('sohbet'), $g('icerik'));
            if (!$r['ok']) hata($r['mesaj'], $r['hata'], (int)($r['http'] ?? 200));
            yanit($r);

        case 'dosyalar':
            $rizaSart();
            yanit(['ok' => true, 'dosyalar' => lab_dosyalar($uid), 'kullanim' => lab_kisi_kullanim($uid), 'kota' => LAB_KISI_KOTA]);

        case 'dosya_parca':
            $rizaSart();
            $r = lab_dosya_parca($uid, [
                'yukleme' => $g('yukleme'), 'ad' => $g('ad'), 'boyut' => $g('boyut'), 'parca_no' => $g('parca_no'),
                'parca_sayisi' => $g('parca_sayisi'), 'proje' => $g('proje'),
            ], $_FILES['parca'] ?? null);
            if (!$r['ok']) hata($r['mesaj'], $r['hata'], (int)($r['http'] ?? 200));
            yanit($r);

        case 'arxiv':
            $rizaSart();
            if (eylem_sayisi('lab_arxiv', 10, $uid) >= 30) hata('Biraz yavaş; birkaç saniye sonra tekrar dene.', 'hiz', 429);
            eylem_kaydet('lab_arxiv', $uid);
            $p = $g('proje');
            $r = lab_arxiv_ekle($uid, $g('kimlikler'), $p !== '' ? $p : null);
            if (!$r['ok']) hata($r['mesaj'], $r['hata']);
            yanit($r);

        case 'dosya_sil':
            $rizaSart();
            if (!lab_dosya_sil($uid, (int)$g('id'))) hata('Bu dosya bulunamadı.', 'yok', 404);
            yanit(['ok' => true]);
    }
} catch (Throwable $h) {
    error_log('[laboratuvar api] ' . $eylem . ': ' . $h->getMessage());
    hata('Bir şeyler ters gitti; tekrar dene.', 'sunucu', 500);
}

hata('Bilinmeyen işlem.', 'eylem', 400);
