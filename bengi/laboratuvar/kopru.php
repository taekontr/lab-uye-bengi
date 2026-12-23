<?php
/**
 * laboratuvar/kopru.php: GPU sunucusu → Bengi (docs/LABORATUVAR.md > Köprü; mantık includes/laboratuvar.php).
 *
 * POST: başlıklar X-Lab-Zaman (unix) ve X-Lab-Imza = hex(hmac_sha256(zaman + "\n" + gövde, LAB_SIR)); gövde JSON {"eylem": ...}.
 *   adim | adres | nabiz | esitle | geri_yukle | bekleyen_dosyalar | dosya_alindi | kapanis
 * GET  ?eylem=dosya_indir&id=N&zaman=T&imza=hex(hmac(T + "\nindir:" + id))  dosyanın baytları
 * İmza sabit zamanlı karşılaştırılır, saat farkı en çok 300 sn, aynı imza 10 dakika içinde ikinci kez kabul edilmez.
 * Gövde en çok 4 MB. Cevap hep {"ok": true|false, ...}. Bengi GPU'yu hiç çağırmaz; komutlar nabız cevabında gider.
 */
require_once __DIR__ . '/../config.php';
require_once __DIR__ . '/../includes/db.php';
require_once __DIR__ . '/../includes/auth.php';
require_once __DIR__ . '/../includes/functions.php';
require_once __DIR__ . '/../includes/laboratuvar.php';

/* GPU çerez taşımaz: config.php'nin her istekte açtığı boş oturum diskte birikmesin (çerezli bir tarayıcının oturumuna dokunulmaz) */
if (session_status() === PHP_SESSION_ACTIVE && empty($_COOKIE[session_name()])) {
    session_destroy();
    header_remove('Set-Cookie');
}

header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');
ob_start();

function kopru_yanit(array $veri, int $kod = 200): never
{
    while (ob_get_level()) ob_end_clean();
    http_response_code($kod);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($veri, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}
function kopru_hata(string $kod, int $http = 400): never
{
    kopru_yanit(['ok' => false, 'hata' => $kod], $http);
}

if (!lab_hazir()) kopru_hata('kurulum', 503);
$yontem = $_SERVER['REQUEST_METHOD'] ?? 'GET';

/* ---------------------------------------------------------------- GET dosya_indir */
if ($yontem === 'GET') {
    if (($_GET['eylem'] ?? '') !== 'dosya_indir') kopru_hata('eylem', 400);
    $id = (string)($_GET['id'] ?? '');
    $zaman = (string)($_GET['zaman'] ?? '');
    $imza = strtolower((string)($_GET['imza'] ?? ''));
    if (!preg_match('/^\d{1,12}$/', $id)) kopru_hata('id', 400);
    $sir = lab_sir();
    if ($sir === '') kopru_hata('kurulum', 503);
    if (!preg_match('/^\d{9,11}$/', $zaman) || abs(time() - (int)$zaman) > 300) kopru_hata('zaman', 401);
    if (!preg_match('/^[0-9a-f]{64}$/', $imza) || !hash_equals(hash_hmac('sha256', $zaman . "\nindir:" . $id, $sir), $imza)) kopru_hata('imza', 401);
    if (lab_imza_tekrar_mi($imza)) kopru_hata('tekrar', 401);
    $d = lab_indirilecek((int)$id);
    if (!$d) kopru_hata('yok', 404);
    while (ob_get_level()) ob_end_clean();
    @set_time_limit(0);
    header('Content-Type: application/octet-stream');
    header('Content-Length: ' . (string)filesize($d['yol']));
    header('Content-Disposition: attachment; filename="dosya-' . (int)$id . '.bin"');
    $f = fopen($d['yol'], 'rb');
    while (!feof($f)) {
        $b = fread($f, 1048576);
        if ($b === false) break;
        echo $b;
        flush();
    }
    fclose($f);
    exit;
}

if ($yontem !== 'POST') kopru_hata('yontem', 405);

/* ---------------------------------------------------------------- POST: imza, boyut, tekrar */
$uzunluk = (int)($_SERVER['CONTENT_LENGTH'] ?? 0);
if ($uzunluk > LAB_GOVDE_EN_COK) kopru_hata('buyuk', 413);
$govde = (string)file_get_contents('php://input', false, null, 0, LAB_GOVDE_EN_COK + 1);
if (strlen($govde) > LAB_GOVDE_EN_COK) kopru_hata('buyuk', 413);
$imza = strtolower((string)($_SERVER['HTTP_X_LAB_IMZA'] ?? ''));
$neden = lab_kopru_dogrula((string)($_SERVER['HTTP_X_LAB_ZAMAN'] ?? ''), $govde, $imza);
if ($neden !== null) kopru_hata($neden, $neden === 'kurulum' ? 503 : 401);
if (lab_imza_tekrar_mi($imza)) kopru_hata('tekrar', 401);

$j = json_decode($govde, true);
if (!is_array($j)) kopru_hata('json', 400);
$eylem = (string)($j['eylem'] ?? '');

try {
    switch ($eylem) {
        case 'adim':
            $r = lab_adim($j);
            $r['ok'] ? kopru_yanit($r) : kopru_hata($r['hata']);

        case 'adres':
            $r = lab_adres_yaz((string)($j['url'] ?? ''), (string)($j['surum'] ?? ''));
            $r['ok'] ? kopru_yanit($r) : kopru_hata($r['hata']);

        case 'nabiz':
            kopru_yanit(lab_nabiz(is_array($j['durum'] ?? null) ? $j['durum'] : []));

        case 'esitle':
            if (!is_array($j['kayitlar'] ?? null)) kopru_hata('kayitlar');
            kopru_yanit(['ok' => true, 'alindi' => lab_esitle($j['kayitlar'], !empty($j['son']))]);

        case 'geri_yukle':
            $r = lab_geri_yukle((string)($j['imlec'] ?? ''), ($j['kaynak'] ?? 'hepsi') === 'bengi' ? 'bengi' : 'hepsi', (int)($j['sinir'] ?? 500));
            $r['ok'] ? kopru_yanit($r) : kopru_hata($r['hata']);

        case 'bekleyen_dosyalar':
            kopru_yanit(['ok' => true, 'dosyalar' => lab_bekleyen_dosyalar()]);

        case 'dosya_alindi':
            kopru_yanit(lab_dosya_alindi((int)($j['id'] ?? 0)));

        case 'teshis':
            @set_time_limit(90);
            $r = lab_teshis($j);
            $r['ok'] ? kopru_yanit($r) : kopru_hata($r['hata']);

        case 'guncelleme':
            kopru_yanit(lab_guncelleme_sor($j));

        case 'kapanis':
            $r = lab_kapanis((string)($j['asama'] ?? ''));
            $r['ok'] ? kopru_yanit($r) : kopru_hata($r['hata']);
    }
} catch (Throwable $h) {
    error_log('[laboratuvar köprü] ' . $eylem . ': ' . $h->getMessage());
    kopru_hata('sunucu', 500);
}
kopru_hata('eylem', 400);
