<?php
/**
 * laboratuvar/index.php: Laboratuvar odası. Kendi ekranı olan bir uygulama (izle/oda.php gibi): site menüsü,
 * üst çubuğu ve bildirimleri yok; sol üstte küçük Bengi işareti geri götürür.
 * Sözleşme: docs/LABORATUVAR.md. İlk durum lab_ilk_durum($u) ile gelir (includes/laboratuvar.php), sayfaya
 * window.LAB_ILK olarak basılır. Bütün iş assets/laboratuvar/lab.js ve moduller/ altında; sohbet doğrudan GPU'ya gider.
 * CSP laboratuvar/.htaccess'te (connect-src https:, frame-src https:, worker-src blob:, img-src blob: data: https:).
 */
require_once __DIR__ . '/../config.php';
require_once __DIR__ . '/../includes/db.php';
require_once __DIR__ . '/../includes/auth.php';
require_once __DIR__ . '/../includes/functions.php';
require_once __DIR__ . '/../includes/ozellik.php';
require_once __DIR__ . '/../includes/onboarding.php';
require_once __DIR__ . '/../includes/uygulama.php';
require_once __DIR__ . '/../includes/laboratuvar.php';

$u = girisi_zorunlu_kil('uye', '../giris.php');
oryantasyon_kapisi($u);
/* Bayrak kapalıyken (kurulum ve deneme sırasında) süper admin yine girer. */
if (!super_admin_mi($u)) {
    ozellik_kapisi('laboratuvar', '../panel/index.php');
}

$ilk = lab_ilk_durum($u);
$ilk['csrf'] = $ilk['csrf'] ?? csrf_token();
$ilk['kok'] = '../';
$ilk['uygulama'] = uygulama_icinde_mi();

$v = fn(string $yol) => '../' . $yol . surum($yol);
/* Modüller import haritasıyla sürümlenir: her dosya kendi değişme zamanını taşır, eski önbellek takılı kalmaz. */
$moduller = ['arac', 'durum', 'api', 'bicim', 'liste', 'mesaj', 'sohbet', 'girdi', 'tuval', 'cad', 'gece', 'ekler'];
$harita = ['imports' => [
    'three' => $v('assets/laboratuvar/vendor/three/three.module.js'),
    'three/addons/loaders/GLTFLoader.js' => $v('assets/laboratuvar/vendor/three/addons/loaders/GLTFLoader.js'),
    'three/addons/controls/OrbitControls.js' => $v('assets/laboratuvar/vendor/three/addons/controls/OrbitControls.js'),
    'three/addons/utils/BufferGeometryUtils.js' => $v('assets/laboratuvar/vendor/three/addons/utils/BufferGeometryUtils.js'),
    'three/addons/utils/SkeletonUtils.js' => $v('assets/laboratuvar/vendor/three/addons/utils/SkeletonUtils.js'),
]];
foreach ($moduller as $m) {
    $harita['imports']['lab/' . $m] = $v('assets/laboratuvar/moduller/' . $m . '.js');
}
/* three.module.js çekirdeğini göreli yoldan (./three.core.js) alır; çözülen adres de aynı sürümle eşlenir. */
$harita['imports']['../assets/laboratuvar/vendor/three/three.core.js'] = $v('assets/laboratuvar/vendor/three/three.core.js');
$ilk['yol'] = [
    'plotly' => $v('assets/laboratuvar/vendor/plotly/plotly-strict.min.js'),
    'mathlive' => $v('assets/laboratuvar/vendor/mathlive/mathlive.min.mjs'),
    'mathlive_font' => '../assets/laboratuvar/vendor/mathlive/fonts',
    'kvkk' => '../kvkk.php',
    'geri' => '../panel/index.php',
];
$json = fn($x) => json_encode($x, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT);

header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');
?><!DOCTYPE html>
<html lang="tr" data-lab="koyu">
<head>
<meta charset="UTF-8">
<title>Laboratuvar · Bengi</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="robots" content="noindex">
<meta name="theme-color" content="#111513">
<meta name="color-scheme" content="dark">
<link rel="icon" type="image/png" sizes="32x32" href="<?= e($v('assets/img/favicon-32.png')) ?>">
<link rel="apple-touch-icon" sizes="180x180" href="<?= e($v('assets/img/favicon-180.png')) ?>">
<link rel="stylesheet" href="<?= e($v('assets/vendor/katex/katex.min.css')) ?>">
<link rel="stylesheet" href="<?= e($v('assets/laboratuvar/lab.css')) ?>">
<script type="importmap"><?= $json($harita) ?></script>
<script>window.LAB_ILK = <?= $json($ilk) ?>;</script>
<script src="<?= e($v('assets/vendor/katex/katex.min.js')) ?>" defer></script>
<script src="<?= e($v('assets/js/matematik.js')) ?>" defer></script>
<script src="<?= e($v('assets/js/asistan-bicim.js')) ?>" defer></script>
<script type="module" src="<?= e($v('assets/laboratuvar/lab.js')) ?>"></script>
<?php if ($ilk['uygulama']): ?><script src="<?= e($v('assets/js/uygulama.js')) ?>" defer></script><?php endif; ?>
</head>
<body class="lab-govde">
<div id="lab" class="lab" data-gorunum="liste" aria-busy="true">
    <div class="lab-acilis" id="lab-acilis" role="status">
        <svg class="lab-acilis-isaret" viewBox="0 0 32 32" aria-hidden="true"><path d="M12 4h8M14 4v8.5L7.2 24.4A2.4 2.4 0 0 0 9.3 28h13.4a2.4 2.4 0 0 0 2.1-3.6L18 12.5V4"/><path d="M10.5 19h11"/></svg>
        <span>Laboratuvar açılıyor</span>
    </div>
</div>
<noscript><p class="lab-noscript">Laboratuvar JavaScript olmadan çalışmıyor.</p></noscript>
</body>
</html>
