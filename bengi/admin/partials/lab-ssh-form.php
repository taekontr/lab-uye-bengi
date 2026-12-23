<?php
if (!isset($kilit, $sekme)) { http_response_code(404); exit; }
/* Bengi'den sunucuya bağlanıp kontrol eden ve kuran form; Rehber ve Kur sekmelerinde ortak. */
$sshForm = $_SESSION['lab_ssh_form'] ?? ['adres' => '', 'port' => 22, 'kullanici' => 'root'];
$sshSonuc = (!empty($_SESSION['lab_ssh_sonuc']) && time() - (int)$_SESSION['lab_ssh_sonuc']['zaman'] < 1800) ? $_SESSION['lab_ssh_sonuc'] : null;
?>
<div class="lab-ssh">
    <p><b>Kolay yol: Bengi sunucuya kendisi bağlansın.</b> Hostinger panelindeki bağlantı bilgilerini gir. Bengi önce sunucunun uygun olup olmadığını kontrol eder, uygunsa kurulumu kendisi başlatır. Şifre yalnız bu işlem için kullanılır, hiçbir yere kaydedilmez.</p>
    <form method="post" class="lab-form" data-lab-ssh>
        <?= csrf_input() ?><input type="hidden" name="sekme" value="<?= e($sekme) ?>">
        <div class="lab-ssh-alanlar">
            <label><span>Sunucu IP'si</span><input type="text" name="ssh_adres" value="<?= e((string)$sshForm['adres']) ?>" placeholder="117.55.199.85" required autocomplete="off" spellcheck="false"<?= $kilit ?>></label>
            <label><span>Port</span><input type="number" name="ssh_port" value="<?= (int)$sshForm['port'] ?>" min="1" max="65535" required<?= $kilit ?>></label>
            <label><span>Kullanıcı</span><input type="text" name="ssh_kullanici" value="<?= e((string)$sshForm['kullanici']) ?>" required autocomplete="off" spellcheck="false"<?= $kilit ?>></label>
            <label><span>Şifre</span><input type="password" name="ssh_sifre" required autocomplete="new-password"<?= $kilit ?>></label>
        </div>
        <?= lab_motor_secimi_html($kilit) ?>
        <p class="lab-soluk">Paneldeki SSH komutu <code>ssh ubuntu@117.55.199.85 -p 30853</code> gibiyse: kullanıcı <b>ubuntu</b>, IP <b>117.55.199.85</b>, port <b>30853</b>.</p>
        <div class="lab-dugmeler">
            <button type="submit" name="islem" value="ssh_kontrol" class="btn secondary"<?= $kilit ?>>Yalnız kontrol et</button>
            <button type="submit" name="islem" value="ssh_kur" class="btn"<?= $kilit ?>>Kontrol et ve kur</button>
        </div>
        <p class="lab-ssh-bekle" hidden>Sunucuyla konuşuluyor, bu yarım dakika kadar sürebilir…</p>
    </form>
    <?php if ($sshSonuc): ?>
    <div class="lab-ssh-sonuc <?= $sshSonuc['uygun'] ? 'uygun' : 'degil' ?>">
        <p><b><?= $sshSonuc['uygun'] ? 'Sunucu uygun' : 'Sunucu kontrolden geçmedi' ?></b> · <?= e((string)$sshSonuc['hedef']) ?></p>
        <ul class="lab-adim-liste">
        <?php foreach ($sshSonuc['satirlar'] as [$ad, $d, $metin]): ?>
            <li class="lab-a-<?= $d === 'tamam' ? 'tamam' : ($d === 'uyari' ? 'uyari' : 'hata') ?>"><b><?= e($ad) ?></b> <span><?= e($metin) ?></span></li>
        <?php endforeach; ?>
        </ul>
        <?php if (!empty($sshSonuc['kurulum'])): ?>
        <p><?= $sshSonuc['kurulum']['kip'] === 'deneme' ? 'Deneme' : 'Asıl' ?> kurulumu başladı. Sunucunun ilk yazdıkları:</p>
        <pre class="lab-ssh-cikti"><?= e((string)$sshSonuc['kurulum']['cikti']) ?></pre>
        <?php endif; ?>
    </div>
    <?php endif; ?>
</div>
