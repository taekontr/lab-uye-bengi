<?php
/**
 * admin/laboratuvar.php: Yönetim > Sistem > Laboratuvar (docs/LABORATUVAR.md; mantık includes/laboratuvar.php).
 *
 * Sekmeler (sayfa içi süzgeç): Kur, Durum, Erişim, Pencere ve kredi, Kapanış, Deneme verileri.
 * Yalnız süper admin değiştirebilir; her değişiklik yonetim_islem_kaydet ile. Hiçbir yerde sohbet içeriği yok: yalnız sayılar.
 *   ?veri=durum   kurulum ilerlemesi, sunucu durumu, kredi (5 sn'de bir yoklanır; assets/js/yonetim-laboratuvar.js)
 *   ?ara=<q>      öncelikli ve sınırsız kişi seçimi için üye arama
 */
require_once __DIR__ . '/../config.php';
require_once __DIR__ . '/../includes/db.php';
require_once __DIR__ . '/../includes/auth.php';
require_once __DIR__ . '/../includes/functions.php';
require_once __DIR__ . '/../includes/laboratuvar.php';

$u = yonetim_kapisi('sistem');
$super = super_admin_mi($u);
$hazir = lab_hazir();

function lab_y_json(array $v): never
{
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo json_encode($v, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

/** Yoklama verisi: kurulum, sunucu, kredi, kapanış (kişisel içerik yok). */
function lab_y_veri(): array
{
    $k = lab_kurulum_simdiki();
    $adimlar = $k ? lab_kurulum_adimlari((int)$k['id']) : [];
    $yuzde = null;
    foreach ($adimlar as $a) if ($a['yuzde'] !== null) $yuzde = $a['yuzde'];
    if ($k && $k['durum'] === 'tamam') $yuzde = 100;
    $n = lab_son_nabiz();
    return [
        'kurulum' => $k ? ['id' => (int)$k['id'], 'durum' => (string)$k['durum'], 'kip' => (string)$k['kip'], 'son_adim' => $k['son_adim'],
                           'indirme' => lab_yerel_iso($k['indirme']), 'ilk_adim' => lab_yerel_iso($k['ilk_adim']), 'bitis' => lab_yerel_iso($k['bitis']),
                           'yuzde' => $yuzde, 'adimlar' => $adimlar] : null,
        'gpu' => lab_gpu_durum(),
        'nabiz' => is_array($n['durum'] ?? null) ? $n['durum'] : null,
        'kredi' => lab_kredi(),
        'pencere' => lab_pencere(),
        'kapanis' => lab_kapanis_durumu() + ['zaman_iso' => isset(lab_kapanis_durumu()['zaman']) ? date('c', (int)lab_kapanis_durumu()['zaman']) : null],
        'sayilar' => lab_yonetim_sayilari(),
        'simdi' => date('c'),
    ];
}

/* ---------------------------------------------------------------- JSON uçları */
if (isset($_GET['veri'])) {
    if (!$hazir) lab_y_json(['ok' => false, 'mesaj' => 'Tablolar kurulmamış.']);
    lab_y_json(['ok' => true] + lab_y_veri());
}
if (isset($_GET['ara'])) {
    $q = trim((string)$_GET['ara']);
    if (mb_strlen($q) < 2) lab_y_json(['ok' => true, 'kisiler' => []]);
    $like = '%' . addcslashes($q, '%_\\') . '%';
    $st = db()->prepare("SELECT id, display_name, username FROM users WHERE deleted_at IS NULL AND approval_status = 'onaylandi'
                         AND (username LIKE ? OR display_name LIKE ?) ORDER BY display_name LIMIT 10");
    $st->execute([$like, $like]);
    lab_y_json(['ok' => true, 'kisiler' => array_map(fn($r) => ['id' => (int)$r['id'], 'ad' => (string)$r['display_name'], 'kullanici' => (string)$r['username']], $st->fetchAll())]);
}

$SEKMELER = ['rehber' => 'Rehber', 'kur' => 'Kur', 'durum' => 'Durum', 'erisim' => 'Erişim', 'pencere' => 'Pencere ve kredi', 'kapanis' => 'Kapanış', 'deneme' => 'Deneme verileri'];
$sekme = isset($SEKMELER[$_GET['sekme'] ?? '']) ? (string)$_GET['sekme'] : ($hazir && lab_kurulum_simdiki() ? 'kur' : 'rehber');

/* ---------------------------------------------------------------- yazmalar (PRG) */
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $islem = (string)($_POST['islem'] ?? '');
    $donus = isset($SEKMELER[$_POST['sekme'] ?? '']) ? (string)$_POST['sekme'] : $sekme;
    $mesaj = null; $hataM = null;
    if (!csrf_dogrula($_POST['csrf_token'] ?? null)) {
        $hataM = 'Oturum yenilendi, hiçbir şey kaydedilmedi. Tekrar dene.';
    } elseif (!$super) {
        $hataM = 'Laboratuvar ayarlarını yalnız süper admin değiştirebilir.';
    } elseif (!$hazir) {
        $hataM = 'Önce kurulum sayfasından veritabanını kur.';
    } else {
        $sayi = fn(string $k, float $en, float $cok, float $vars) => max($en, min($cok, is_numeric(str_replace(',', '.', (string)($_POST[$k] ?? ''))) ? (float)str_replace(',', '.', (string)$_POST[$k]) : $vars));
        $kaydet = function (string $eylem, string $ayrinti, ?int $hedefId = null, ?string $hedefAd = null) use ($u) {
            yonetim_islem_kaydet($u, $eylem, 'laboratuvar', $hedefId, $hedefAd ?? 'Laboratuvar', $ayrinti);
        };
        switch ($islem) {
            case 'kur_uret':
                $kip = ($_POST['kip'] ?? '') === 'deneme' ? 'deneme' : 'asil';
                lab_ayar_yaz('lab_erisim', ($_POST['erisim'] ?? '') === 'tunel' ? 'tunel' : 'otomatik');
                lab_motor_kaydet(isset($_POST['motor']) ? (string)$_POST['motor'] : null);
                $t = lab_kurulum_olustur($kip, (int)$u['id']);
                $_SESSION['lab_komut'] = ['komut' => lab_kurulum_komutu($t, $kip), 'kip' => $kip, 'zaman' => time()];
                $kaydet('lab_kurulum', ($kip === 'deneme' ? 'Deneme' : 'Asıl') . ' kurulum komutu üretildi');
                $mesaj = 'Komut hazır. 24 saat geçerli; yalnız şimdi görünür.';
                break;
            case 'ssh_kontrol':
            case 'ssh_kur':
                @set_time_limit(150);
                [$ip, $hedefHata] = lab_ssh_hedef((string)($_POST['ssh_adres'] ?? ''));
                $port = max(1, min(65535, (int)($_POST['ssh_port'] ?? 22)));
                $kul = trim((string)($_POST['ssh_kullanici'] ?? ''));
                $sifre = (string)($_POST['ssh_sifre'] ?? '');
                $_SESSION['lab_ssh_form'] = ['adres' => (string)($_POST['ssh_adres'] ?? ''), 'port' => $port, 'kullanici' => $kul];
                lab_motor_kaydet(isset($_POST['motor']) ? (string)$_POST['motor'] : null);
                if ($hedefHata) { $hataM = $hedefHata; break; }
                if (!preg_match('/^[a-z_][a-z0-9_.\-]{0,31}$/i', $kul) || $sifre === '') { $hataM = 'Kullanıcı adı ve şifre gerekli.'; break; }
                [$ssh, $bHata] = lab_ssh_baglan($ip, $port, $kul, $sifre);
                if (!$ssh) { $hataM = $bHata; $kaydet('lab_ssh', 'Sunucuya bağlanılamadı: ' . $ip . ':' . $port); break; }
                try {
                    $k = lab_ssh_kontrol($ssh, $ip, $kul, $sifre);
                    $sonuc = ['zaman' => time(), 'hedef' => $ip . ':' . $port, 'satirlar' => $k['satirlar'], 'uygun' => $k['uygun'], 'kip' => $k['kip_onerisi'], 'kurulum' => null];
                    if ($islem === 'ssh_kur' && $k['uygun']) {
                        $kip = $k['kip_onerisi'] === 'asil' ? 'asil' : 'deneme';
                        lab_ayar_yaz('lab_erisim', $k['tunel'] ? 'tunel' : 'otomatik');
                        $t = lab_kurulum_olustur($kip, (int)$u['id']);
                        $sonuc['kurulum'] = ['kip' => $kip, 'cikti' => lab_ssh_kurulum_baslat($ssh, $kul, $sifre, lab_kurulum_komutu($t, $kip))];
                        $kaydet('lab_kurulum', ($kip === 'deneme' ? 'Deneme' : 'Asıl') . ' kurulumu Bengi\'den SSH ile başlatıldı: ' . $ip);
                        $mesaj = 'Kurulum sunucuda başladı. İlerlemesi aşağıda ve Kur sekmesinde görünür; bu sayfayı açık tutman gerekmez.';
                    } elseif ($islem === 'ssh_kur') {
                        $hataM = 'Sunucu kontrolden geçmedi, kurulum başlatılmadı. Kırmızı satırlara bak.';
                        $kaydet('lab_ssh', 'Kontrol geçmedi: ' . $ip);
                    } else {
                        $mesaj = $k['uygun'] ? 'Sunucu uygun. "Kontrol et ve kur" ile kurulumu başlatabilirsin.' : 'Sunucu kontrolden geçmedi. Kırmızı satırlara bak.';
                        $kaydet('lab_ssh', 'Sunucu kontrol edildi: ' . $ip . ($k['uygun'] ? ' (uygun)' : ' (uygun değil)'));
                    }
                    $_SESSION['lab_ssh_sonuc'] = $sonuc;
                } catch (Throwable $h) {
                    $hataM = 'Sunucuyla konuşurken bağlantı koptu. Bir daha dene.';
                } finally {
                    try { $ssh->disconnect(); } catch (Throwable $h) { /* zaten kapalı */ }
                    $sifre = '';
                }
                break;
            case 'modeller':
                $m = lab_modeller();
                foreach (['asil', 'deneme'] as $kip) {
                    foreach (array_keys(LAB_MODEL_GOREVLERI) as $g) {
                        $satirlar = preg_split('/[\r\n,]+/', (string)($_POST['model'][$kip][$g] ?? '')) ?: [];
                        $temiz = [];
                        foreach ($satirlar as $s) {
                            $s = trim($s);
                            if ($s === '') continue;
                            if (!preg_match('#^[A-Za-z0-9._\-]+/[A-Za-z0-9._\-]+$#', $s)) { $hataM = 'Model kimliği "kuruluş/ad" biçiminde olmalı: ' . mb_substr($s, 0, 80); break 3; }
                            $temiz[] = $s;
                        }
                        if ($g === 'ana' && !$temiz) { $hataM = 'Ana model boş olamaz (' . ($kip === 'deneme' ? 'deneme' : 'asıl') . ').'; break 2; }
                        $m[$kip][$g] = array_slice(array_values(array_unique($temiz)), 0, 6);
                    }
                }
                if ($hataM === null) {
                    lab_ayar_yaz('lab_modeller', lab_json($m));
                    $kaydet('lab_ayar', 'Model kimlikleri değişti');
                    $mesaj = 'Model kimlikleri kaydedildi. Bir sonraki kurulumda kullanılır.';
                }
                break;
            case 'modeller_sifirla':
                lab_ayar_yaz('lab_modeller', '');
                $kaydet('lab_ayar', 'Model kimlikleri varsayılana döndü');
                $mesaj = 'Model kimlikleri varsayılana döndü.';
                break;
            case 'hf_anahtar':
                $hf = trim((string)($_POST['hf_anahtar'] ?? ''));
                if (($_POST['sil'] ?? '') === '1') {
                    lab_ayar_yaz('lab_hf_anahtar', '');
                    $kaydet('lab_ayar', 'Hugging Face anahtarı silindi');
                    $mesaj = 'Hugging Face anahtarı silindi.';
                    break;
                }
                if (!preg_match('/^hf_[A-Za-z0-9]{20,80}$/', $hf)) { $hataM = 'Anahtar "hf_" ile başlamalı (Hugging Face > Settings > Access Tokens, okuma yetkisi yeter).'; break; }
                lab_ayar_yaz('lab_hf_anahtar', $hf);
                $kaydet('lab_ayar', 'Hugging Face anahtarı kaydedildi');
                $mesaj = 'Hugging Face anahtarı kaydedildi. Bir sonraki kurulumda kilitli modeller de denenir.';
                break;
            case 'depo':
                if (($_POST['sil'] ?? '') === '1') {
                    lab_ayar_yaz('lab_depo_anahtar', '');
                    $kaydet('lab_ayar', 'Kod deposu anahtarı silindi');
                    $mesaj = 'Kod deposu anahtarı silindi.';
                    break;
                }
                $girdi = trim((string)($_POST['depo'] ?? ''));
                if ($girdi === '') {
                    lab_ayar_yaz('lab_depo', '');
                    $kaydet('lab_ayar', 'Kod deposu kaldırıldı');
                    $mesaj = 'Kod deposu kaldırıldı. Kurulum kodu yine Bengi\'deki kopyadan alır.';
                    break;
                }
                $ad = lab_depo_adi_coz($girdi);
                $dal = trim((string)($_POST['dal'] ?? '')) ?: 'main';
                $anahtar = trim((string)($_POST['depo_anahtar'] ?? ''));
                if ($ad === '') { $hataM = 'Depo "sahip/depo" ya da "https://github.com/sahip/depo" biçiminde olmalı.'; break; }
                if (!lab_depo_dali_gecerli($dal)) { $hataM = 'Dal adı geçersiz.'; break; }
                if ($anahtar !== '' && !lab_depo_anahtari_gecerli($anahtar)) { $hataM = 'Anahtar "github_pat_" ya da "ghp_" ile başlamalı (GitHub > Settings > Developer settings > Personal access tokens).'; break; }
                lab_ayar_yaz('lab_depo', $ad);
                lab_ayar_yaz('lab_depo_dal', $dal);
                if ($anahtar !== '') lab_ayar_yaz('lab_depo_anahtar', $anahtar);
                $kaydet('lab_ayar', 'Kod deposu: ' . $ad . ' (' . $dal . ')');
                $dn = lab_depo_dene();
                if ($dn['ok']) $mesaj = 'Kod deposu kaydedildi ve GitHub\'a ulaşıldı. Son commit: ' . substr($dn['sha'], 0, 7) . ' ' . $dn['mesaj'];
                else $hataM = 'Kod deposu kaydedildi ama denemede sorun çıktı: ' . $dn['hata'];
                break;
            case 'guncelle':
                if (!lab_depo()) { $hataM = 'Önce Kur > Gelişmiş > Kod deposu\'nu ayarla.'; break; }
                lab_guncelleme_iste();
                lab_olay_yaz('komut', 'guncelle', 'istendi', lab_depo()['ad'], null, ($k = lab_kurulum_simdiki()) ? (int)$k['id'] : null);
                $kaydet('lab_ayar', 'Depodan güncelleme istendi');
                $mesaj = 'Güncelleme istendi. Sunucu bir dakika içinde kodu depodan çeker ve değişen parçaları yeniden kurar; ilerleme Kur sekmesinde görünür.';
                break;
            case 'sir_yenile':
                if (($_POST['onay'] ?? '') !== '1') { $hataM = 'Onay kutusunu işaretle.'; break; }
                lab_ayar_yaz('lab_sir', bin2hex(random_bytes(32)));
                db()->prepare("UPDATE lab_kurulum SET durum = 'iptal' WHERE durum IN ('bekliyor','indirildi')")->execute();
                $kaydet('lab_ayar', 'Laboratuvar sırrı yenilendi');
                $mesaj = 'Yeni sır üretildi. Çalışan sunucu Bengi\'yle konuşamaz; yeni komutla yeniden kur.';
                break;
            case 'oncelikli':
                $id = (int)($_POST['user_id'] ?? 0);
                if ($id > 0) {
                    $kisi = lab_kullanici($id);
                    if (!$kisi) { $hataM = 'Bu üye bulunamadı.'; break; }
                    lab_ayar_yaz('lab_oncelikli_id', (string)$id);
                    $kaydet('lab_ayar', 'Öncelikli kişi seçildi', $id, gorunen_ad($kisi));
                    $mesaj = gorunen_ad($kisi) . ' öncelikli kişi oldu.';
                } else {
                    lab_ayar_yaz('lab_oncelikli_id', '');
                    $kaydet('lab_ayar', 'Öncelikli kişi kaldırıldı');
                    $mesaj = 'Öncelikli kişi kaldırıldı.';
                }
                break;
            case 'erisim':
                lab_ayar_yaz('lab_oncelikli_koruma', !empty($_POST['oncelikli_koruma']) ? '1' : '0');
                lab_ayar_yaz('lab_oncelikli_yonlendir', !empty($_POST['oncelikli_yonlendir']) ? '1' : '0');
                lab_ayar_yaz('lab_gunluk', (string)(int)$sayi('gunluk', 0, 10000, 50));
                lab_ayar_yaz('lab_es_zamanli', (string)(int)$sayi('es_zamanli', 1, 50, 2));
                $kaydet('lab_ayar', 'Erişim: koruma ' . (lab_ayar('lab_oncelikli_koruma') === '1' ? 'açık' : 'kapalı') . ', yönlendirme ' . (lab_ayar('lab_oncelikli_yonlendir') === '1' ? 'açık' : 'kapalı')
                    . ', günlük ' . lab_ayar('lab_gunluk') . ', aynı anda ' . lab_ayar('lab_es_zamanli'));
                $mesaj = 'Erişim ayarları kaydedildi. Açık sunucu bir dakika içinde alır.';
                break;
            case 'sinirsiz_ekle':
                $id = (int)($_POST['user_id'] ?? 0);
                $kisi = $id > 0 ? lab_kullanici($id) : null;
                if (!$kisi) { $hataM = 'Bu üye bulunamadı.'; break; }
                db()->prepare('INSERT IGNORE INTO lab_sinirsiz (user_id, veren_id, zaman) VALUES (?, ?, ?)')->execute([$id, (int)$u['id'], lab_simdi()]);
                $kaydet('lab_sinirsiz', 'Sınırsız kullanım açıldı', $id, gorunen_ad($kisi));
                $mesaj = gorunen_ad($kisi) . ' artık sınırsız kullanıyor. Yeni anahtarla (en geç 12 saat, sayfa yenilenince hemen) geçerli olur.';
                break;
            case 'sinirsiz_kaldir':
                $id = (int)($_POST['user_id'] ?? 0);
                $kisi = lab_kullanici($id);
                db()->prepare('DELETE FROM lab_sinirsiz WHERE user_id = ?')->execute([$id]);
                $kaydet('lab_sinirsiz', 'Sınırsız kullanım kapatıldı', $id, $kisi ? gorunen_ad($kisi) : null);
                $mesaj = 'Sınırsız kullanım kapatıldı.';
                break;
            case 'pencere':
                $bas = trim((string)($_POST['baslangic'] ?? ''));
                if ($bas !== '' && !strtotime($bas)) { $hataM = 'Başlangıç zamanı anlaşılamadı.'; break; }
                lab_ayar_yaz('lab_pencere_saat', (string)$sayi('saat', 0, 10000, 30));
                lab_ayar_yaz('lab_pencere_baslangic', $bas !== '' ? date('Y-m-d H:i:s', (int)strtotime($bas)) : '');
                lab_ayar_yaz('lab_kredi_toplam', (string)$sayi('kredi_toplam', 0, 10000000, 3000));
                lab_ayar_yaz('lab_kredi_saatlik', (string)$sayi('kredi_saatlik', 0, 100000, 75));
                lab_ayar_yaz('lab_kredi_saatlik_deneme', (string)$sayi('kredi_saatlik_deneme', 0, 100000, 42));
                lab_ayar_yaz('lab_konum', mb_substr(trim(strip_tags((string)($_POST['konum'] ?? ''))), 0, 80));
                /* Şimdiki sunucunun saatlik kredisi de güncellenir (geçmiş kurulumlar kendi değeriyle kalır) */
                if ($k = lab_kurulum_simdiki()) db()->prepare('UPDATE lab_kurulum SET saatlik = ? WHERE id = ?')->execute([lab_saatlik_kredi((string)$k['kip']), (int)$k['id']]);
                $kaydet('lab_ayar', 'Pencere ' . lab_ayar('lab_pencere_saat') . ' saat, kredi ' . lab_ayar('lab_kredi_toplam') . ' / saatte ' . lab_ayar('lab_kredi_saatlik'));
                $mesaj = 'Kaydedildi.';
                break;
            case 'kapanis':
                lab_komut_ekle('kapat');
                lab_kapanis_yaz('istendi');
                lab_olay_yaz('komut', 'kapat', 'istendi', null, null, ($k = lab_kurulum_simdiki()) ? (int)$k['id'] : null);
                $kaydet('lab_kapanis', 'Kapanış başlatıldı');
                $mesaj = 'Kapanış istendi. Sunucu bir dakika içinde alır, her şeyi Bengi\'ye eşitler.';
                break;
            case 'esitle':
                lab_komut_ekle('esitle');
                $kaydet('lab_ayar', 'Hemen eşitleme istendi');
                $mesaj = 'Eşitleme istendi; sunucu bir dakika içinde başlar.';
                break;
            case 'deneme_sil':
                if (($_POST['onay'] ?? '') !== '1') { $hataM = 'Onay kutusunu işaretle.'; break; }
                $n = lab_deneme_sil();
                $kaydet('lab_deneme_sil', $n . ' deneme kaydı silindi');
                $mesaj = $n . ' deneme kaydı silindi.';
                break;
            default:
                $hataM = 'Bilinmeyen işlem.';
        }
    }
    $_SESSION['lab_flash'] = ['tamam' => $mesaj, 'hata' => $hataM];
    header('Location: laboratuvar.php?sekme=' . rawurlencode($donus));
    exit;
}

$flash = $_SESSION['lab_flash'] ?? null;
unset($_SESSION['lab_flash']);
$komut = null;
if (!empty($_SESSION['lab_komut']) && time() - (int)$_SESSION['lab_komut']['zaman'] < 900 && in_array($sekme, ['kur', 'rehber'], true)) {
    $komut = $_SESSION['lab_komut'];
    unset($_SESSION['lab_komut']);   // anahtar yalnız bir kez görünür
}

$sayfaBasligi = 'Laboratuvar';
$aktif = 'laboratuvar';
require_once __DIR__ . '/partials/header.php';
$kilit = $super ? '' : ' disabled';
?>
<link rel="stylesheet" href="../assets/css/yonetim-laboratuvar.css<?= surum('assets/css/yonetim-laboratuvar.css') ?>">
<h1>Laboratuvar</h1>
<?php if ($flash && $flash['tamam']): ?><p class="ok-mesaj"><?= e($flash['tamam']) ?></p><?php endif; ?>
<?php if ($flash && $flash['hata']): ?><p class="hata-mesaj"><?= e($flash['hata']) ?></p><?php endif; ?>
<?php if (!$super): ?><p class="lab-not">Bu sayfayı görebiliyorsun; değiştirmek yalnız süper adminde.</p><?php endif; ?>

<?php if (!$hazir): ?>
<p class="hata-mesaj">Laboratuvar tabloları kurulmamış. Önce <a href="../kurulum/">Kurulum ve Kontrol</a> sayfasından veritabanını kur.</p>
<?php require_once __DIR__ . '/partials/footer.php'; exit; endif; ?>

<?php
$veri = lab_y_veri();
$gpu = $veri['gpu'];
$kip = lab_kip();
?>
<div class="lab-ust" id="labUst" data-veri="laboratuvar.php?veri=durum" data-sekme="<?= e($sekme) ?>">
    <span class="lab-isik <?= $gpu['acik'] ? 'acik' : '' ?>" data-lab="isik"></span>
    <b data-lab="ust-durum"><?= $gpu['acik'] ? 'Sunucu açık' : 'Sunucu kapalı' ?></b>
    <?php if ($kip === 'deneme'): ?><span class="lab-deneme-rozet">DENEME MODU</span><?php endif; ?>
    <span class="lab-soluk" data-lab="ust-nabiz"><?= $gpu['son_nabiz_sn'] !== null ? 'son haber ' . e(lab_sure_yaz((int)$gpu['son_nabiz_sn'])) . ' önce' : 'sunucudan henüz haber yok' ?></span>
</div>

<nav class="sekmeler sekmeler-sarili" aria-label="Laboratuvar">
    <?php foreach ($SEKMELER as $k => $ad): ?>
        <a href="laboratuvar.php?sekme=<?= e($k) ?>"<?= $k === $sekme ? ' class="active" aria-current="page"' : '' ?>><?= e($ad) ?></a>
    <?php endforeach; ?>
</nav>

<?php if ($sekme === 'rehber'):
    $kd = $veri['kurulum'];
    $oncelikliId = (int)lab_ayar('lab_oncelikli_id');
    $komutVar = false;
    try { $komutVar = (int)db()->query("SELECT COUNT(*) FROM lab_kurulum WHERE durum <> 'iptal'")->fetchColumn() > 0; } catch (Throwable $h) { /* tablo yoksa adım açık kalır */ }
    $kurDurum = $kd['durum'] ?? '';
    $odaAcik = ozellik('laboratuvar') && $gpu['acik'];
    $kokAdres = rtrim(defined('SITE_URL') ? (string)SITE_URL : '', '/');
    $saatlik = (float)str_replace(',', '.', lab_ayar('lab_kredi_saatlik'));
    $saatlikD = (float)str_replace(',', '.', lab_ayar('lab_kredi_saatlik_deneme'));
    $kod = function (string $id, string $metin, string $aciklama = ''): string {
        return '<div class="lab-kod">' . ($aciklama !== '' ? '<span class="lab-kod-ac">' . e($aciklama) . '</span>' : '')
            . '<div class="lab-komut-satir"><code id="' . e($id) . '">' . e($metin) . '</code>'
            . '<button type="button" class="btn secondary" data-lab-kopyala="' . e($id) . '">Kopyala</button></div></div>';
    };
    $adimlar = [
        'db'      => true,
        'sunucu'  => $komutVar && ($kd !== null || $gpu['acik']),
        'komut'   => $komutVar,
        'kurulum' => $kurDurum === 'tamam',
        'oda'     => $odaAcik,
        'erisim'  => $oncelikliId > 0,
    ];
    $siradaki = null;
    foreach ($adimlar as $k => $v) if (!$v) { $siradaki = $k; break; }
    $rozet = function (string $k) use ($adimlar, $siradaki, $kurDurum): string {
        if ($k === 'kurulum' && $kurDurum === 'hata') return '<span class="lab-rozet hata">Hata var</span>';
        if ($k === 'kurulum' && in_array($kurDurum, ['indirildi', 'calisiyor'], true)) return '<span class="lab-rozet suruyor">Sürüyor</span>';
        if (!empty($adimlar[$k])) return '<span class="lab-rozet tamam">Tamam</span>';
        return $k === $siradaki ? '<span class="lab-rozet sirada">Sıradaki</span>' : '';
    };
    $sinif = function (string $k) use ($adimlar, $siradaki): string {
        return 'lab-rehber-adim' . (!empty($adimlar[$k]) ? ' bitti' : '') . ($k === $siradaki ? ' sirada' : '');
    };
?>
<section class="lab-rehber-giris lab-kart">
    <h2>Kurulum rehberi</h2>
    <p>Sunucuyu açmaktan kapatmaya kadar her şey burada, sırayla. Yapıştıracağın her komutun yanında <b>Kopyala</b> düğmesi var. Bitirdiğin adımlar kendiliğinden işaretlenir.</p>
    <div class="lab-ikili">
        <div class="lab-kip-kart">
            <b>Deneme</b>
            <span>RTX 4090 (24 GB) · saatte <?= e(number_format($saatlikD, 0, ',', '.')) ?> kredi</span>
            <small>Bağlantıyı, odayı ve kurulumu ucuza denemek için. Küçük model, ispat ve OCR yok, odada "DENEME MODU" yazar.</small>
        </div>
        <div class="lab-kip-kart">
            <b>Asıl</b>
            <span>RTX PRO 6000 · 8 çekirdek, 16 GB RAM, 200 GB disk · saatte <?= e(number_format($saatlik, 0, ',', '.')) ?> kredi</span>
            <small>Burak ve üyelerin kullanacağı kurulum. Büyük model, ispat modeli ve koruma. 16 GB RAM'de OCR modeli kurulmaz: metinli PDF ve belgeler okunur, taranmış sayfa ve fotoğraflar okunmaz.</small>
        </div>
    </div>
    <p class="lab-soluk">Önerim: önce deneme sunucusunda baştan sona bir tur, sonra asıl kurulum. Sunucu açık kaldığı sürece kredi harcanır; işin bitince 7. adımdaki gibi kapat ve sil.</p>
</section>

<ol class="lab-rehber">
    <li class="<?= $sinif('db') ?>">
        <div class="lab-rehber-bas"><h3>Bengi tarafı hazır</h3><?= $rozet('db') ?></div>
        <p>Plesk'te kod çekildi ve Laboratuvar tabloları kuruldu; bu sayfayı görüyorsan bu adım bitti. İleride güncelleme gelirse yine Plesk'te Git, Çek, sonra <a href="../kurulum/">Kurulum ve Kontrol</a>.</p>
    </li>

    <li class="<?= $sinif('sunucu') ?>">
        <div class="lab-rehber-bas"><h3>Hostinger'da GPU sunucusunu aç</h3><?= $rozet('sunucu') ?></div>
        <ul class="lab-madde">
            <li>Hostinger panelinde yeni GPU sunucusu oluştur. Deneme için RTX 4090, asıl kurulum için RTX PRO 6000 (8 çekirdek, 16 GB RAM, 200 GB disk).</li>
            <li>İşletim sistemi olarak <b>Ubuntu 24.04</b> seç. Hazır uygulama ya da kontrol paneli şablonu seçme, düz Ubuntu yeter.</li>
            <li>Root parolasını belirle ve bir yere not et.</li>
            <li>Sunucu "çalışıyor" olunca sayfasındaki <b>IP adresini</b> kopyala; aşağıdaki kutuya yapıştırırsan SSH komutu hazırlanır.</li>
        </ul>
        <p class="lab-soluk">Kredi bu andan itibaren işler. Kurulum boyunca sunucuyu kapatma; durdurursan kurulum yarıda kalır ama aynı komutla kaldığı yerden devam eder.</p>
    </li>

    <li class="<?= $sinif('komut') ?>">
        <div class="lab-rehber-bas"><h3>Kurulum komutunu üret</h3><?= $rozet('komut') ?></div>
        <form method="post" class="lab-form">
            <?= csrf_input() ?><input type="hidden" name="islem" value="kur_uret"><input type="hidden" name="sekme" value="rehber">
            <div class="lab-ikili">
                <label class="lab-secenek"><input type="radio" name="kip" value="deneme"<?= $kilit ?><?= $kip === 'deneme' || !$komutVar ? ' checked' : '' ?>>
                    <span><b>Deneme</b><small>24 GB'lık küçük sunucu için.</small></span></label>
                <label class="lab-secenek"><input type="radio" name="kip" value="asil"<?= $kilit ?><?= $komutVar && $kip !== 'deneme' ? ' checked' : '' ?>>
                    <span><b>Asıl</b><small>RTX PRO 6000 için.</small></span></label>
            </div>
            <?= lab_motor_secimi_html($kilit) ?>
            <label class="lab-onay"><input type="checkbox" name="erisim" value="tunel"<?= $kilit ?><?= lab_ayar('lab_erisim') === 'tunel' ? ' checked' : '' ?>> Sunucuya 80/443 dışarıdan ulaşılmıyor (SSH 22 dışında bir porttan açılıyor): tünel kullan</label>
            <p class="lab-soluk">Emin değilsen boş bırak: kurulum önce kendi sertifikasını dener, olmazsa tünele kendisi geçer. İşaretlersen o deneme atlanır, birkaç dakika kazanırsın.</p>
            <button type="submit" class="btn"<?= $kilit ?>>Komutu üret</button>
        </form>
        <?php if ($komut): ?>
        <div class="lab-komut lab-komut-taze">
            <p><b><?= $komut['kip'] === 'deneme' ? 'Deneme' : 'Asıl' ?> kurulum komutun hazır.</b> İçinde sunucunun Bengi ile konuşacağı gizli anahtar var: kimseyle paylaşma. 24 saat geçerli ve yalnız şimdi görünür. Yeniden üretirsen henüz kullanılmamış eski komut geçersiz olur.</p>
            <?= $kod('labKomutR', (string)$komut['komut']) ?>
        </div>
        <?php else: ?>
        <p class="lab-soluk">Komut güvenlik için yalnız üretildiği an görünür. 4. adımdaki "Bengi sunucuya kendisi bağlansın" yolunu kullanırsan bu adımı atlayabilirsin; komutu o kendisi üretir.</p>
        <?php endif; ?>
    </li>

    <li class="<?= $sinif('kurulum') ?>">
        <div class="lab-rehber-bas"><h3>Kurulumu başlat</h3><?= $rozet('kurulum') ?></div>
        <?php require __DIR__ . '/partials/lab-ssh-form.php'; ?>
        <p class="lab-ayrac"><span>ya da elle</span></p>
        <p>3. adımda ürettiğin komutu sunucuya yapıştır. Hostinger'da sunucunun sayfasındaki <b>Tarayıcı terminali</b> düğmesi. Açılan siyah pencereye komutu yapıştır (çoğu tarayıcıda Ctrl+Shift+V ya da sağ tık, Yapıştır) ve Enter'a bas.</p>
        <p>Kendi bilgisayarından: terminali aç (Linux'ta yapıştırma Ctrl+Shift+V), önce sunucuya bağlan, root parolasını sorunca yaz (yazarken ekranda görünmez, normal):</p>
        <label class="lab-ip"><span>Sunucu IP'si</span><input type="text" inputmode="decimal" placeholder="örn. 145.223.10.20" data-lab-ip="labSsh" autocomplete="off" spellcheck="false"></label>
        <?= $kod('labSsh', 'ssh root@SUNUCU_IP') ?>
        <p class="lab-soluk">Panel kullanıcıyı ubuntu ve portu 22 dışında bir sayı gösteriyorsa paneldeki SSH komutunu olduğu gibi kopyala.</p>
        <p>Komut önce birkaç saniye kontrol yapar, sonra kurulumu arka planda başlatır ve ekrana yazmaya devam eder. Pencereyi kapatsan ya da bağlantı kopsa bile kurulum durmaz.</p>
        <p>En uzun kısım modellerin indirilmesi. İlerlemeyi <a href="laboratuvar.php?sekme=kur">Kur sekmesinde</a> adım adım görürsün; bu sayfayı açık tutman gerekmez. Sunucuda izlemek istersen:</p>
        <?= $kod('labIzle', 'sudo tail -f /opt/bengi-lab/gunluk/kurulum.log', 'Canlı kurulum kaydı (çıkmak için Ctrl+C, kurulum durmaz)') ?>
        <?= $kod('labListe', 'sudo bash /opt/bengi-lab/kurulum/kur.sh --listele', 'Hangi adım bitti, hangisi bekliyor') ?>
        <?php if ($kd): ?>
        <div class="lab-rehber-ilerleme">
            <span><?= e(lab_kurulum_durum_adi((string)$kd['durum'])) ?><?= $kd['son_adim'] ? ' · son adım: ' . e((string)$kd['son_adim']) : '' ?></span>
            <div class="lab-cubuk"><span style="width: <?= (int)($kd['yuzde'] ?? 0) ?>%"></span></div>
        </div>
        <?php endif; ?>
    </li>

    <li class="<?= $sinif('oda') ?>">
        <div class="lab-rehber-bas"><h3>Sağlık testi ve odanın açılması</h3><?= $rozet('oda') ?></div>
        <p>Kurulumun son adımı modele gerçek sorular sorar, Python ve Lean'i çalıştırır, Bengi bağlantısını dener. Hepsi geçince Laboratuvar kendiliğinden açılır: üyelerde soldaki Keşfet menüsünde görünür.</p>
        <p><a class="btn secondary" href="<?= e($kokAdres) ?>/laboratuvar/" target="_blank" rel="noopener">Laboratuvara git</a> <span class="lab-soluk">Sunucu yokken oda kapalı görünür, bu normal.</span></p>
    </li>

    <li class="<?= $sinif('erisim') ?>">
        <div class="lab-rehber-bas"><h3>Burak'ı, sınırsızları ve süreyi ayarla</h3><?= $rozet('erisim') ?></div>
        <ul class="lab-madde">
            <li><a href="laboratuvar.php?sekme=erisim">Erişim</a>: Burak'ı öncelikli kişi seç; sırada beklemez, onun sohbeti diğerlerini yavaşlatmaz. Sınırsız kullanmasını istediğin kişileri ekle; diğer üyeler günde 50 mesajla sınırlı.</li>
            <li><a href="laboratuvar.php?sekme=pencere">Pencere ve kredi</a>: sunucunun kaç saat açık kalacağını ve elindeki krediyi gir; kalan süre ve kredi buna göre hesaplanır.</li>
            <li><a href="laboratuvar.php?sekme=durum">Durum</a>: model hazır mı, hız, kuyruk, tahmini kalan kredi.</li>
        </ul>
    </li>

    <li class="lab-rehber-adim">
        <div class="lab-rehber-bas"><h3>İş bitince kapat, sonra sil</h3></div>
        <ul class="lab-madde">
            <li><a href="laboratuvar.php?sekme=kapanis">Kapanış</a> sekmesinde "Kapanışı başlat"a bas. Sunucu yarım işleri kaydeder ve her şeyi Bengi'ye eşitler.</li>
            <li><b>"Eşitleme tamam" yazısını görmeden sunucuyu silme.</b> Görünce Hostinger'dan sunucuyu sil; durdurmak yetmez, silinmeyen sunucu kredi yer.</li>
            <li>Sohbetler ve dosyalar Bengi'de kalır. Bir dahaki kurulumda kendiliğinden geri gelir.</li>
        </ul>
        <?= $kod('labKapat', 'sudo bash /opt/bengi-lab/kurulum/kapat.sh', 'Panele ulaşamazsan sunucunun terminalinden aynı kapanış') ?>
        <p class="lab-soluk">Denemeden asıla geçerken: deneme sunucusunu kapatıp sil, istersen <a href="laboratuvar.php?sekme=deneme">Deneme verileri</a>nden deneme kayıtlarını temizle, sonra asıl sunucuyu aç ve 3. adımda "Asıl" ile yeni komut üret.</p>
    </li>
</ol>

<details class="lab-kart lab-sorun">
    <summary>Bir şey ters giderse</summary>
    <div class="lab-sorun-govde">
        <p><b>Kur sekmesinde bir adım kırmızı.</b> Altındaki mesaja bak. Çoğu zaman sorunu giderip kurulumu yeniden başlatmak yeter; biten adımlar atlanır:</p>
        <?= $kod('labDevam', 'sudo bash /opt/bengi-lab/kurulum/kur.sh', 'Kaldığı yerden devam') ?>
        <p>Tek bir adımı yeniden çalıştırmak için adının yazdığı yeri değiştir (adlar Kur sekmesindeki listede):</p>
        <?= $kod('labAdim', 'sudo bash /opt/bengi-lab/kurulum/kur.sh --adim indirme', 'Örnek: yalnız model indirme adımı') ?>
        <?= $kod('labAdimGunluk', 'sudo tail -n 80 /opt/bengi-lab/gunluk/kurulum/indirme.log', 'O adımın ayrıntılı kaydı') ?>
        <p><b>Her şeyi baştan yapmak istersen</b> (indirilen modeller silinmez, yeniden inmez):</p>
        <?= $kod('labBastan', 'sudo bash /opt/bengi-lab/kurulum/kur.sh --bastan') ?>
        <p><b>"GPU bulunamadı" ya da ön kontrol takıldı.</b> Sunucuyu GPU'lu seçtiğinden emin ol, şununla bak:</p>
        <?= $kod('labGpu', 'nvidia-smi') ?>
        <p><b>Komut "geçersiz" ya da "süresi dolmuş" dedi.</b> 3. adımda yeni komut üret. Kurulum bir kez bittikten sonra komut tekrar çalışmaz; o durumda yukarıdaki "kaldığı yerden devam" satırını kullan.</p>
        <p><b>Disk ya da bellek uyarısı.</b> Kurulum sığmayanı kendisi bırakır ve Kur sekmesinde neyi bıraktığını yazar (önce OCR, sonra ayrı ispat modeli). Sorun değil, oda çalışır.</p>
        <p><b>Hâlâ çözülmediyse</b> Kur sekmesindeki kırmızı adımın mesajını ya da ekran görüntüsünü Claude'a at.</p>
    </div>
</details>

<?php elseif ($sekme === 'kur'): $kd = $veri['kurulum']; ?>
<section class="lab-kart">
    <h2>Kurulum komutu</h2>
    <form method="post" class="lab-form">
        <?= csrf_input() ?><input type="hidden" name="islem" value="kur_uret"><input type="hidden" name="sekme" value="kur">
        <label class="lab-secenek"><input type="radio" name="kip" value="asil" checked<?= $kilit ?>>
            <span><b>Asıl kurulum</b><small>80 GB ve üstü GPU (RTX PRO 6000 gibi). Büyük model, ispat modeli, OCR ve koruma. Burak ve üyeler bunu kullanır.</small></span></label>
        <label class="lab-secenek"><input type="radio" name="kip" value="deneme"<?= $kilit ?>>
            <span><b>Deneme (küçük GPU)</b><small>24 GB gibi küçük bir sunucuda bağlantıyı ve odayı uçtan uca denemek için. Küçük model, ispat ve OCR yok. Odada büyük "DENEME MODU" yazar; bu sırada oluşan kayıtlar sonra tek düğmeyle silinebilir.</small></span></label>
        <?= lab_motor_secimi_html($kilit) ?>
        <label class="lab-onay"><input type="checkbox" name="erisim" value="tunel"<?= $kilit ?><?= lab_ayar('lab_erisim') === 'tunel' ? ' checked' : '' ?>> Sunucuya 80/443 dışarıdan ulaşılmıyor (SSH 22 dışında bir porttan açılıyor): tünel kullan</label>
        <p class="lab-soluk">Emin değilsen boş bırak: kurulum önce kendi sertifikasını dener, olmazsa tünele kendisi geçer. İşaretlersen o deneme atlanır, birkaç dakika kazanırsın.</p>
        <button type="submit" class="btn"<?= $kilit ?>>Kurulum komutunu üret</button>
    </form>
    <?php if ($komut): ?>
    <div class="lab-komut">
        <p><b><?= $komut['kip'] === 'deneme' ? 'Deneme' : 'Asıl' ?> kurulum komutu.</b> 24 saat geçerli, yalnız şimdi görünür. Kurulum yarıda kalırsa aynı komutu yeniden çalıştırabilirsin; kurulum bitince bir daha çalışmaz.</p>
        <div class="lab-komut-satir"><code id="labKomut"><?= e($komut['komut']) ?></code><button type="button" class="btn secondary" data-lab-kopyala="labKomut">Kopyala</button></div>
    </div>
    <?php endif; ?>
    <ol class="lab-adimlar-yardim">
        <li>Hostinger'da GPU sunucusunu aç: işletim sistemi Ubuntu 22.04 ya da 24.04.</li>
        <li>Sunucunun terminalini aç: hPanel'de sunucunun sayfasındaki Tarayıcı terminali, ya da kendi bilgisayarından <code>ssh root@sunucu-adresi</code>.</li>
        <li>Komutu yapıştırıp Enter'a bas. Kurulum modelleri indirdiği için uzun sürer; ilerlemesi aşağıda görünür, sayfayı açık tutman gerekmez.</li>
    </ol>
</section>

<section class="lab-kart">
    <h2>Sunucuya Bengi'den bağlan</h2>
    <?php require __DIR__ . '/partials/lab-ssh-form.php'; ?>
</section>

<section class="lab-kart" data-lab="kurulum">
    <h2>İlerleme</h2>
    <div data-lab="kurulum-govde">
    <?php if (!$kd): ?>
        <p class="lab-soluk">Henüz bir kurulum başlamadı. Komutu sunucuda çalıştırınca adımlar burada görünür.</p>
    <?php else: ?>
        <p><b><?= e(lab_kurulum_durum_adi($kd['durum'])) ?></b> · <?= $kd['kip'] === 'deneme' ? 'Deneme kurulumu' : 'Asıl kurulum' ?><?= $kd['son_adim'] ? ' · son adım: ' . e((string)$kd['son_adim']) : '' ?></p>
        <div class="lab-cubuk"><span style="width: <?= (int)($kd['yuzde'] ?? 0) ?>%"></span></div>
        <ul class="lab-adim-liste">
        <?php foreach ($kd['adimlar'] as $a): ?>
            <li class="lab-a-<?= e($a['durum']) ?>"><b><?= e($a['adim']) ?></b> <span><?= e(lab_adim_durum_adi($a['durum'])) ?></span><?php if ($a['mesaj']): ?><small><?= e((string)$a['mesaj']) ?></small><?php endif; ?></li>
        <?php endforeach; ?>
        </ul>
    <?php endif; ?>
    </div>
</section>

<details class="lab-kart lab-gelismis">
    <summary>Gelişmiş: model kimlikleri, Hugging Face anahtarı, kod deposu ve sır</summary>
    <form method="post" class="lab-form">
        <?= csrf_input() ?><input type="hidden" name="islem" value="modeller"><input type="hidden" name="sekme" value="kur">
        <p class="lab-soluk">Her satıra bir Hugging Face kimliği. Kurulum sırayla dener, ilk bulunanı kurar. Boş bırakılan görev o kipte kurulmaz (ana model hariç).</p>
        <?php $mm = lab_modeller(); foreach (['asil' => 'Asıl kurulum', 'deneme' => 'Deneme'] as $mk => $mad): ?>
        <fieldset class="lab-modeller"><legend><?= e($mad) ?></legend>
            <?php foreach (LAB_MODEL_GOREVLERI as $g => $gad): ?>
            <label><span><?= e($gad) ?></span><textarea name="model[<?= e($mk) ?>][<?= e($g) ?>]" rows="<?= max(1, count($mm[$mk][$g])) ?>" spellcheck="false"<?= $kilit ?>><?= e(implode("\n", $mm[$mk][$g])) ?></textarea></label>
            <?php endforeach; ?>
        </fieldset>
        <?php endforeach; ?>
        <div class="lab-dugmeler"><button type="submit" class="btn"<?= $kilit ?>>Modelleri kaydet</button></div>
    </form>
    <form method="post" class="lab-form lab-satir"><?= csrf_input() ?><input type="hidden" name="islem" value="modeller_sifirla"><input type="hidden" name="sekme" value="kur">
        <button type="submit" class="btn secondary"<?= $kilit ?>>Varsayılanlara dön</button></form>
    <form method="post" class="lab-form" autocomplete="off">
        <?= csrf_input() ?><input type="hidden" name="islem" value="hf_anahtar"><input type="hidden" name="sekme" value="kur">
        <p class="lab-soluk">Hugging Face anahtarı (isteğe bağlı): <?= lab_ayar('lab_hf_anahtar') !== '' ? '<b>kayıtlı</b> (burada gösterilmez)' : 'yok' ?>.
            Sansürsüz FP8 ana model (orcarouter/Qwen3.8-27B-Uncensored-FP8) kilitli: Hugging Face'te o modelin sayfasında koşulları kabul edip
            okuma yetkili bir anahtar üretirsen buraya yaz. Anahtar yoksa kurulum kilitsiz sansürsüz adaya iner.</p>
        <label><span>Anahtar</span><input type="password" name="hf_anahtar" placeholder="hf_..." spellcheck="false" autocomplete="new-password"<?= $kilit ?>></label>
        <div class="lab-dugmeler"><button type="submit" class="btn"<?= $kilit ?>>Anahtarı kaydet</button>
        <?php if (lab_ayar('lab_hf_anahtar') !== ''): ?><button type="submit" name="sil" value="1" class="btn secondary"<?= $kilit ?>>Anahtarı sil</button><?php endif; ?></div>
    </form>
    <?php $dp = lab_depo(); ?>
    <form method="post" class="lab-form" autocomplete="off" id="kod-deposu">
        <?= csrf_input() ?><input type="hidden" name="islem" value="depo"><input type="hidden" name="sekme" value="kur">
        <p class="lab-soluk">Kod deposu (isteğe bağlı): <?= $dp ? '<b>' . e($dp['ad']) . '</b> (' . e($dp['dal']) . ')' : 'yok, sunucu kodu Bengi\'deki kopyadan gelir' ?>.
            Ayarlarsan kurulum sunucunun kodunu (kurulum, ajan, koruma) bu GitHub deposundaki <code>sunucu/</code> klasöründen indirir; indiremezse Bengi'deki kopyayı kullanır.
            Depoda değiştirdiğin kodu çalışan sunucuya Durum sekmesindeki <b>Depodan güncelle</b> ile alırsın. Gizli depo için yalnız bu depoya
            okuma izni olan bir anahtar yeter (GitHub > Settings > Developer settings > Fine-grained tokens, Contents: Read). Anahtar <?= $dp && $dp['anahtar'] !== '' ? '<b>kayıtlı</b> (burada gösterilmez)' : 'yok' ?>.</p>
        <label><span>Depo</span><input type="text" name="depo" value="<?= e($dp['ad'] ?? '') ?>" placeholder="taekontr/lab-uye-bengi" spellcheck="false"<?= $kilit ?>></label>
        <label><span>Dal</span><input type="text" name="dal" value="<?= e($dp['dal'] ?? 'main') ?>" spellcheck="false"<?= $kilit ?>></label>
        <label><span>Okuma anahtarı</span><input type="password" name="depo_anahtar" placeholder="<?= $dp && $dp['anahtar'] !== '' ? 'kayıtlı; değiştirmek için yaz' : 'github_pat_...' ?>" spellcheck="false" autocomplete="new-password"<?= $kilit ?>></label>
        <div class="lab-dugmeler"><button type="submit" class="btn"<?= $kilit ?>>Kaydet ve dene</button>
        <?php if ($dp && $dp['anahtar'] !== ''): ?><button type="submit" name="sil" value="1" class="btn secondary"<?= $kilit ?>>Anahtarı sil</button><?php endif; ?></div>
        <p class="lab-soluk">Depoyu kaldırmak için Depo alanını boşaltıp kaydet.</p>
    </form>
    <form method="post" class="lab-form lab-satir" onsubmit="return confirm('Çalışan sunucu Bengi ile konuşamaz hale gelir. Emin misin?')">
        <?= csrf_input() ?><input type="hidden" name="islem" value="sir_yenile"><input type="hidden" name="sekme" value="kur">
        <p class="lab-soluk">Laboratuvar sırrı: <?= lab_sir() !== '' ? 'üretildi (sunucuda ve Bengi\'de duruyor, burada gösterilmez)' : 'henüz üretilmedi; ilk komutla üretilir' ?>. Sızdığını düşünürsen yenile; sonra sunucuyu yeni komutla yeniden kurman gerekir.</p>
        <label class="lab-onay"><input type="checkbox" name="onay" value="1"<?= $kilit ?>> Çalışan sunucunun bağlantısının kopacağını biliyorum</label>
        <button type="submit" class="btn secondary"<?= $kilit ?>>Yeni sır üret</button>
    </form>
</details>

<?php elseif ($sekme === 'durum'): ?>
<div class="lab-izgara" data-lab="durum"><?php /* yonetim-laboratuvar.js doldurur; JS yoksa aşağıdaki özet görünür */ ?>
    <?php $nb = $veri['nabiz'] ?? []; $kr = $veri['kredi']; $pn = $veri['pencere']; ?>
    <section class="lab-kart"><h2>Sunucu</h2>
        <p><b><?= $gpu['acik'] ? 'Açık' : 'Kapalı' ?></b><?= $gpu['kip'] === 'deneme' ? ' · Deneme kurulumu' : '' ?></p>
        <p class="lab-soluk"><?= $gpu['adres'] !== '' ? e($gpu['adres']) : 'adres henüz gelmedi' ?><?= $gpu['surum'] !== '' ? ' · sürüm ' . e($gpu['surum']) : '' ?></p></section>
    <section class="lab-kart"><h2>Model</h2>
        <p><b><?= e((string)($nb['model']['ad'] ?? '')) ?: 'bilinmiyor' ?></b> · <?= !empty($nb['model']['hazir']) ? 'hazır' : 'hazır değil' ?></p>
        <p class="lab-soluk"><?= isset($nb['model']['tok_sn']) ? e((string)$nb['model']['tok_sn']) . ' token/sn' : '' ?></p></section>
    <section class="lab-kart"><h2>Kredi</h2>
        <p><b><?= e(number_format((float)$kr['kalan'], 0, ',', '.')) ?></b> kredi kaldı (tahmini) · <?= $kr['kalan_saat'] !== null ? e((string)$kr['kalan_saat']) . ' saat' : '' ?></p>
        <p class="lab-soluk">Pencere bitişi: <?= $pn['bitis'] ? e(date('d.m.Y H:i', strtotime($pn['bitis']))) : 'kurulum başlayınca' ?></p></section>
</div>
<?php $dp = lab_depo(); $sg = lab_son_guncelleme(); $ks = lab_ayar('lab_kod_sha'); ?>
<section class="lab-kart"><h2>Kod</h2>
    <p><?= $dp ? 'Depo: <b>' . e($dp['ad']) . '</b> (' . e($dp['dal']) . ')' : 'Sunucu kodu Bengi\'deki kopyadan geliyor (kod deposu ayarlı değil).' ?>
        <?= $ks !== '' ? '· sunucudaki kod <code>' . e(substr($ks, 0, 7)) . '</code>' : '' ?></p>
    <?php if ($sg): ?><p class="lab-soluk">Son güncelleme (<?= e(date('d.m.Y H:i', strtotime($sg['zaman']))) ?>): <?= e($sg['mesaj']) ?></p><?php endif; ?>
    <?php if ($dp): ?>
    <form method="post" onsubmit="return confirm('Sunucu kodu depodan çekip değişen parçaları yeniden kuracak; ajan yeniden başlarsa açık sohbetler bir iki dakika bekler. Başlatılsın mı?')">
        <?= csrf_input() ?><input type="hidden" name="islem" value="guncelle"><input type="hidden" name="sekme" value="durum">
        <button type="submit" class="btn"<?= $kilit ?><?= $gpu['acik'] ? '' : ' title="Sunucu kapalı görünüyor; istek bir saat bekler"' ?>>Depodan güncelle</button></form>
    <p class="lab-soluk">Sunucu isteği bir dakika içinde alır. Kurulum çalışıyorsa bitince alır; bir saat içinde alınmazsa istek düşer.</p>
    <?php else: ?>
    <p class="lab-soluk">Kod deposunu Kur > Gelişmiş'ten ayarlayınca burada <b>Depodan güncelle</b> düğmesi çıkar.</p>
    <?php endif; ?>
</section>

<?php elseif ($sekme === 'erisim'):
    $oncelikliId = (int)lab_ayar('lab_oncelikli_id');
    $oncelikli = $oncelikliId ? lab_kullanici($oncelikliId) : null;
    $sinirsizlar = db()->query('SELECT s.user_id, s.zaman, u.display_name, u.username FROM lab_sinirsiz s JOIN users u ON u.id = s.user_id AND u.deleted_at IS NULL ORDER BY u.display_name')->fetchAll();
?>
<section class="lab-kart">
    <h2>Öncelikli kişi</h2>
    <p class="lab-soluk">Sırası hep önde, günlük sınırı yok, bir kod ortamı hep ona ayrılı, gece görevlerini kullanır. Koruma katmanını onun için kapatabilirsin.</p>
    <?php if ($oncelikli): ?>
    <div class="lab-kisi"><b><?= e(gorunen_ad($oncelikli)) ?></b> <span class="lab-soluk">@<?= e((string)$oncelikli['username']) ?></span>
        <form method="post"><?= csrf_input() ?><input type="hidden" name="islem" value="oncelikli"><input type="hidden" name="sekme" value="erisim"><input type="hidden" name="user_id" value="0">
            <button type="submit" class="btn secondary"<?= $kilit ?>>Kaldır</button></form></div>
    <?php else: ?><p>Seçilmedi.</p><?php endif; ?>
    <div class="lab-ara" data-lab-ara data-islem="oncelikli" data-dugme="Öncelikli yap">
        <label><span><?= $oncelikli ? 'Başkasını seç' : 'Üye ara' ?></span><input type="search" placeholder="ad ya da kullanıcı adı" autocomplete="off"<?= $kilit ?>></label>
        <ul class="lab-ara-sonuc" aria-live="polite"></ul>
    </div>
</section>

<section class="lab-kart">
    <h2>Sınırlar</h2>
    <form method="post" class="lab-form">
        <?= csrf_input() ?><input type="hidden" name="islem" value="erisim"><input type="hidden" name="sekme" value="erisim">
        <label class="lab-onay"><input type="checkbox" name="oncelikli_koruma" value="1"<?= lab_ayar('lab_oncelikli_koruma') === '1' ? ' checked' : '' ?><?= $kilit ?>> Öncelikli kişide koruma katmanı açık</label>
        <p class="lab-soluk lab-ic">Koruma yalnız üç şeyi durdurur: kitle imha silahı yapımı, çocukları cinselleştiren içerik, kendine zarar verme yöntemi. Diğer üyelerde hep açık.</p>
        <label class="lab-onay"><input type="checkbox" name="oncelikli_yonlendir" value="1"<?= lab_ayar('lab_oncelikli_yonlendir') === '1' ? ' checked' : '' ?><?= $kilit ?>> Öncelikli kişi giriş yapınca doğrudan Laboratuvar'a gitsin</label>
        <div class="lab-alanlar">
            <label><span>Üye başına günlük mesaj</span><input type="number" name="gunluk" min="0" max="10000" value="<?= e(lab_ayar('lab_gunluk')) ?>"<?= $kilit ?>></label>
            <label><span>Aynı anda çalışabilen üye</span><input type="number" name="es_zamanli" min="1" max="50" value="<?= e(lab_ayar('lab_es_zamanli')) ?>"<?= $kilit ?>></label>
        </div>
        <p class="lab-soluk">Günlük sınır yalnız üyelere; öncelikli kişi, sen ve sınırsız kişiler için sınır yok. Sunucu kapalıyken yedek modelde de aynı sayı geçerli.</p>
        <button type="submit" class="btn"<?= $kilit ?>>Kaydet</button>
    </form>
</section>

<section class="lab-kart">
    <h2>Sınırsız kullanım</h2>
    <p class="lab-soluk">Bu kişilerin günlük sınırı ve sırası yok, gece görevlerini kullanabilir. Öncelik sırası öncelikli kişiden ve senden sonra gelir.</p>
    <?php if ($sinirsizlar): ?>
    <ul class="lab-liste">
        <?php foreach ($sinirsizlar as $s): ?>
        <li><span><b><?= e((string)$s['display_name']) ?></b> <span class="lab-soluk">@<?= e((string)$s['username']) ?></span></span>
            <form method="post"><?= csrf_input() ?><input type="hidden" name="islem" value="sinirsiz_kaldir"><input type="hidden" name="sekme" value="erisim"><input type="hidden" name="user_id" value="<?= (int)$s['user_id'] ?>">
                <button type="submit" class="btn secondary"<?= $kilit ?>>Kapat</button></form></li>
        <?php endforeach; ?>
    </ul>
    <?php else: ?><p>Kimse yok.</p><?php endif; ?>
    <div class="lab-ara" data-lab-ara data-islem="sinirsiz_ekle" data-dugme="Sınırsız yap">
        <label><span>Üye ekle</span><input type="search" placeholder="ad ya da kullanıcı adı" autocomplete="off"<?= $kilit ?>></label>
        <ul class="lab-ara-sonuc" aria-live="polite"></ul>
    </div>
</section>
<form method="post" id="labAraForm" hidden><?= csrf_input() ?><input type="hidden" name="islem" value=""><input type="hidden" name="sekme" value="erisim"><input type="hidden" name="user_id" value=""></form>

<?php elseif ($sekme === 'pencere'): $pn = $veri['pencere']; $bas = lab_ayar('lab_pencere_baslangic'); ?>
<section class="lab-kart">
    <h2>Pencere ve kredi</h2>
    <form method="post" class="lab-form">
        <?= csrf_input() ?><input type="hidden" name="islem" value="pencere"><input type="hidden" name="sekme" value="pencere">
        <div class="lab-alanlar">
            <label><span>Pencere süresi (saat)</span><input type="number" name="saat" min="0" max="10000" step="0.5" value="<?= e(lab_ayar('lab_pencere_saat')) ?>"<?= $kilit ?>></label>
            <label><span>Başlangıç</span><input type="datetime-local" name="baslangic" value="<?= $bas !== '' ? e(date('Y-m-d\TH:i', (int)strtotime($bas))) : '' ?>"<?= $kilit ?>></label>
            <label><span>Toplam kredi</span><input type="number" name="kredi_toplam" min="0" step="1" value="<?= e(lab_ayar('lab_kredi_toplam')) ?>"<?= $kilit ?>></label>
            <label><span>Saatlik kredi (asıl sunucu)</span><input type="number" name="kredi_saatlik" min="0" step="0.01" value="<?= e(lab_ayar('lab_kredi_saatlik')) ?>"<?= $kilit ?>></label>
            <label><span>Saatlik kredi (deneme sunucusu)</span><input type="number" name="kredi_saatlik_deneme" min="0" step="0.01" value="<?= e(lab_ayar('lab_kredi_saatlik_deneme')) ?>"<?= $kilit ?>><small>Hostinger: RTX 4090 42, RTX 5090 66</small></label>
            <label><span>Sunucunun ülkesi</span><input type="text" name="konum" maxlength="80" placeholder="örn. Litvanya" value="<?= e(lab_ayar('lab_konum')) ?>"<?= $kilit ?>></label>
        </div>
        <p class="lab-soluk">Başlangıç boşsa pencere sunucudan gelen ilk haberle başlar. Odada kalan süre buna göre görünür. Ülke aydınlatma metnine ve rıza metnine yazılır (Hostinger'da sunucunun veri merkezi).</p>
        <button type="submit" class="btn"<?= $kilit ?>>Kaydet</button>
    </form>
    <p>Pencere bitişi: <b><?= $pn['bitis'] ? e(date('d.m.Y H:i', strtotime($pn['bitis']))) : 'kurulum başlayınca belli olur' ?></b><?= $pn['kalan_sn'] !== null ? ' · ' . e(lab_sure_yaz((int)$pn['kalan_sn'])) . ' kaldı' : '' ?></p>
</section>

<?php elseif ($sekme === 'kapanis'): $kp = $veri['kapanis']; $asama = (string)($kp['asama'] ?? ''); ?>
<section class="lab-kart" data-lab="kapanis">
    <h2>Kapanış</h2>
    <ol class="lab-adimlar-yardim">
        <li>"Kapanışı başlat"a bas. Sunucu bir dakika içinde alır: yeni mesaj almayı bırakır, yarım kalan işleri kaydeder, her şeyi Bengi'ye eşitler.</li>
        <li>Aşağıda "Eşitleme tamam" görünce Hostinger'dan sunucuyu sil. Silmezsen kredi harcanmaya devam eder.</li>
        <li>Sunucu yokken oda açık kalır: geçmiş okunur, yeni mesajlara sitenin yapay zekası araçsız cevap verir. Yeni kurulumda geçmiş kendiliğinden geri gelir.</li>
    </ol>
    <p data-lab="kapanis-durum"><?= e(lab_kapanis_metni($kp, $gpu['acik'])) ?></p>
    <div class="lab-dugmeler">
        <form method="post" onsubmit="return confirm('Sunucu yeni mesaj almayı bırakıp her şeyi eşitleyecek. Başlatılsın mı?')"><?= csrf_input() ?><input type="hidden" name="islem" value="kapanis"><input type="hidden" name="sekme" value="kapanis">
            <button type="submit" class="btn"<?= $kilit ?>>Kapanışı başlat</button></form>
        <form method="post"><?= csrf_input() ?><input type="hidden" name="islem" value="esitle"><input type="hidden" name="sekme" value="kapanis">
            <button type="submit" class="btn secondary"<?= $kilit ?>>Kapatmadan hemen eşitle</button></form>
    </div>
</section>

<?php elseif ($sekme === 'deneme'): $say = (int)$veri['sayilar']['deneme_kayit']; ?>
<section class="lab-kart">
    <h2>Deneme verilerini sil</h2>
    <p>Deneme kurulumu sırasında oluşan <b><?= $say ?></b> kayıt var (proje, sohbet, mesaj, Tuval ve benzeri; asıl kurulumdakiler dokunulmaz).</p>
    <p class="lab-soluk">Önce deneme sunucusunu kapat ya da sil: açıkken silersen değişen kayıtlarını yeniden gönderebilir. Silinenler geri gelmez.</p>
    <form method="post" class="lab-form" onsubmit="return confirm('Deneme kayıtları kalıcı silinecek. Emin misin?')">
        <?= csrf_input() ?><input type="hidden" name="islem" value="deneme_sil"><input type="hidden" name="sekme" value="deneme">
        <label class="lab-onay"><input type="checkbox" name="onay" value="1"<?= $kilit ?><?= $say === 0 ? ' disabled' : '' ?>> Deneme kayıtlarının kalıcı silineceğini biliyorum</label>
        <button type="submit" class="btn"<?= $kilit ?><?= $say === 0 ? ' disabled' : '' ?>>Deneme verilerini sil</button>
    </form>
</section>
<?php endif; ?>

<script src="../assets/js/yonetim-laboratuvar.js<?= surum('assets/js/yonetim-laboratuvar.js') ?>" defer></script>
<?php require_once __DIR__ . '/partials/footer.php'; ?>
<?php
/* ---------------------------------------------------------------- yardımcılar (yalnız bu sayfa) */
function lab_sure_yaz(int $sn): string
{
    if ($sn < 60) return $sn . ' sn';
    if ($sn < 3600) return intdiv($sn, 60) . ' dk';
    $s = intdiv($sn, 3600);
    $d = intdiv($sn % 3600, 60);
    return $s . ' sa' . ($d ? ' ' . $d . ' dk' : '');
}
function lab_kurulum_durum_adi(string $d): string
{
    return ['bekliyor' => 'Komut üretildi, henüz çalıştırılmadı', 'indirildi' => 'Betik indirildi', 'calisiyor' => 'Kuruluyor',
            'hata' => 'Bir adımda hata var', 'tamam' => 'Kurulum tamam', 'kapandi' => 'Kapandı', 'iptal' => 'İptal'][$d] ?? $d;
}
function lab_adim_durum_adi(string $d): string
{
    return ['basladi' => 'sürüyor', 'tamam' => 'tamam', 'hata' => 'hata', 'uyari' => 'uyarı'][$d] ?? $d;
}
function lab_kapanis_metni(array $kp, bool $acik): string
{
    $a = (string)($kp['asama'] ?? '');
    $z = isset($kp['zaman']) ? ' (' . date('d.m H:i', (int)$kp['zaman']) . ')' : '';
    return match ($a) {
        'istendi' => ($acik ? 'Kapanış istendi; sunucunun almasını bekliyorum.' : 'Kapanış istendi ama sunucu kapalı görünüyor; açılınca alır.') . $z,
        'basladi' => 'Sunucu kapanışa başladı, eşitliyor. Sunucuyu henüz silme.' . $z,
        'esitlendi' => 'Son eşitleme geldi; sunucunun "tamam" demesini bekliyorum. Sunucuyu henüz silme.' . $z,
        'tamam' => 'Eşitleme tamam. Sunucuyu Hostinger\'dan silebilirsin.' . $z,
        default => 'Kapanış başlatılmadı.',
    };
}
