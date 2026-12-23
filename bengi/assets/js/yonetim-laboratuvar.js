/* assets/js/yonetim-laboratuvar.js: Yönetim > Laboratuvar (admin/laboratuvar.php).
 * Kopyala düğmesi, üye arama (öncelikli kişi, sınırsız kullanım), kurulum ilerlemesi ve sunucu durumunun yoklanması.
 * Yoklama yalnız sayılar döner (?veri=durum); her şey textContent ile basılır. */
(function () {
    'use strict';
    var ust = document.getElementById('labUst');
    if (!ust) return;
    var sekme = ust.getAttribute('data-sekme');
    var veriAdres = ust.getAttribute('data-veri');

    function el(etiket, sinif, metin) {
        var e = document.createElement(etiket);
        if (sinif) e.className = sinif;
        if (metin !== undefined && metin !== null) e.textContent = String(metin);
        return e;
    }
    function sure(sn) {
        sn = Math.max(0, Math.round(sn || 0));
        if (sn < 60) return sn + ' sn';
        if (sn < 3600) return Math.floor(sn / 60) + ' dk';
        var s = Math.floor(sn / 3600), d = Math.floor((sn % 3600) / 60);
        if (s >= 48) return Math.floor(s / 24) + ' gün ' + (s % 24) + ' sa';
        return s + ' sa' + (d ? ' ' + d + ' dk' : '');
    }
    function tarih(iso) {
        if (!iso) return '';
        var d = new Date(iso);
        if (isNaN(d)) return '';
        return d.toLocaleString('tr-TR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    }
    function sayi(v, ond) {
        if (v === null || v === undefined || v === '') return '';
        return Number(v).toLocaleString('tr-TR', { maximumFractionDigits: ond || 0 });
    }

    /* ---- Kopyala */
    document.querySelectorAll('[data-lab-kopyala]').forEach(function (b) {
        b.addEventListener('click', function () {
            var kaynak = document.getElementById(b.getAttribute('data-lab-kopyala'));
            if (!kaynak) return;
            var metin = kaynak.textContent;
            var bitti = function () { var eski = b.textContent; b.textContent = 'Kopyalandı'; setTimeout(function () { b.textContent = eski; }, 1800); };
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(metin).then(bitti, function () { secVeKopyala(kaynak); bitti(); });
            } else { secVeKopyala(kaynak); bitti(); }
        });
    });
    function secVeKopyala(kaynak) {
        var r = document.createRange();
        r.selectNodeContents(kaynak);
        var s = window.getSelection();
        s.removeAllRanges(); s.addRange(r);
        try { document.execCommand('copy'); } catch (e) { /* elle kopyalanır */ }
    }

    /* ---- Rehber: IP yazılınca SSH komutu dolar */
    document.querySelectorAll('[data-lab-ip]').forEach(function (girdi) {
        var hedef = document.getElementById(girdi.getAttribute('data-lab-ip'));
        if (!hedef) return;
        var ilk = hedef.textContent;
        girdi.addEventListener('input', function () {
            var ip = girdi.value.trim().replace(/[^0-9A-Za-z.:\-\[\]]/g, '');
            hedef.textContent = ip ? ilk.replace('SUNUCU_IP', ip) : ilk;
        });
    });

    /* ---- Sunucuya bağlan formu: gönderince düğmeler kilitlenir, bekleme notu görünür */
    document.querySelectorAll('form[data-lab-ssh]').forEach(function (f) {
        f.addEventListener('submit', function (olay) {
            var basilan = olay.submitter;
            if (basilan && basilan.name) {
                var gizli = document.createElement('input');
                gizli.type = 'hidden'; gizli.name = basilan.name; gizli.value = basilan.value;
                f.appendChild(gizli);
            }
            f.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
            var not = f.querySelector('.lab-ssh-bekle');
            if (not) not.hidden = false;
        });
    });

    /* ---- Üye arama: sonuçtaki düğme gizli formu doldurup gönderir */
    var araForm = document.getElementById('labAraForm');
    document.querySelectorAll('[data-lab-ara]').forEach(function (kutu) {
        var girdi = kutu.querySelector('input[type=search]');
        var liste = kutu.querySelector('.lab-ara-sonuc');
        var zaman = null, son = '';
        if (!girdi || !liste || !araForm) return;
        girdi.addEventListener('input', function () {
            clearTimeout(zaman);
            zaman = setTimeout(ara, 250);
        });
        function ara() {
            var q = girdi.value.trim();
            if (q === son) return;
            son = q;
            liste.textContent = '';
            if (q.length < 2) return;
            fetch('laboratuvar.php?ara=' + encodeURIComponent(q), { credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (j) {
                    if (q !== son) return;
                    liste.textContent = '';
                    if (!j.ok || !j.kisiler.length) { liste.appendChild(el('li', 'lab-soluk', 'Kimse bulunamadı.')); return; }
                    j.kisiler.forEach(function (k) {
                        var li = el('li');
                        var ad = el('span');
                        ad.appendChild(el('b', null, k.ad));
                        ad.appendChild(document.createTextNode(' '));
                        ad.appendChild(el('span', 'lab-soluk', '@' + k.kullanici));
                        var d = el('button', 'btn secondary', kutu.getAttribute('data-dugme'));
                        d.type = 'button';
                        d.addEventListener('click', function () {
                            araForm.querySelector('[name=islem]').value = kutu.getAttribute('data-islem');
                            araForm.querySelector('[name=user_id]').value = k.id;
                            araForm.submit();
                        });
                        li.appendChild(ad); li.appendChild(d);
                        liste.appendChild(li);
                    });
                })
                .catch(function () { liste.textContent = ''; liste.appendChild(el('li', 'lab-soluk', 'Arama yapılamadı; tekrar dene.')); });
        }
    });

    /* ---- Yoklama */
    var aralik = { rehber: 15000, kur: 5000, durum: 15000, kapanis: 10000 }[sekme] || 30000;
    var DURUM = { bekliyor: 'Komut üretildi, henüz çalıştırılmadı', indirildi: 'Betik indirildi', calisiyor: 'Kuruluyor', hata: 'Bir adımda hata var',
                  tamam: 'Kurulum tamam', kapandi: 'Kapandı', iptal: 'İptal' };
    var ADIM = { basladi: 'sürüyor', tamam: 'tamam', hata: 'hata', uyari: 'uyarı' };

    function ustYaz(v) {
        var g = v.gpu;
        var isik = ust.querySelector('[data-lab=isik]');
        if (isik) isik.classList.toggle('acik', !!g.acik);
        var d = ust.querySelector('[data-lab=ust-durum]');
        if (d) d.textContent = g.acik ? 'Sunucu açık' : 'Sunucu kapalı';
        var n = ust.querySelector('[data-lab=ust-nabiz]');
        if (n) n.textContent = g.son_nabiz_sn !== null ? 'son haber ' + sure(g.son_nabiz_sn) + ' önce' : 'sunucudan henüz haber yok';
    }

    function kurulumYaz(v) {
        var kap = document.querySelector('[data-lab=kurulum-govde]');
        if (!kap) return;
        var k = v.kurulum;
        kap.textContent = '';
        if (!k) { kap.appendChild(el('p', 'lab-soluk', 'Henüz bir kurulum başlamadı. Komutu sunucuda çalıştırınca adımlar burada görünür.')); return; }
        var p = el('p');
        p.appendChild(el('b', null, DURUM[k.durum] || k.durum));
        p.appendChild(document.createTextNode(' · ' + (k.kip === 'deneme' ? 'Deneme kurulumu' : 'Asıl kurulum') + (k.son_adim ? ' · son adım: ' + k.son_adim : '')));
        kap.appendChild(p);
        var cubuk = el('div', 'lab-cubuk'); var dolu = el('span');
        dolu.style.width = Math.max(0, Math.min(100, k.yuzde || 0)) + '%';
        cubuk.appendChild(dolu); kap.appendChild(cubuk);
        var ul = el('ul', 'lab-adim-liste');
        k.adimlar.forEach(function (a) {
            var li = el('li', 'lab-a-' + a.durum);
            li.appendChild(el('b', null, a.adim));
            li.appendChild(document.createTextNode(' '));
            li.appendChild(el('span', null, (ADIM[a.durum] || a.durum) + (a.yuzde !== null && a.durum === 'basladi' ? ' %' + a.yuzde : '')));
            if (a.mesaj) li.appendChild(el('small', null, a.mesaj));
            ul.appendChild(li);
        });
        kap.appendChild(ul);
        if (k.durum === 'tamam') kap.appendChild(el('p', 'ok-mesaj', 'Kurulum bitti, Laboratuvar açıldı. Durum sekmesinden sunucuyu izleyebilirsin.'));
    }

    function kart(baslik, satirlar) {
        var s = el('section', 'lab-kart');
        s.appendChild(el('h2', null, baslik));
        satirlar.forEach(function (r) {
            if (!r) return;
            if (r.nodeType) { s.appendChild(r); return; }
            var p = el('p', r[2] || null);
            if (r[0] !== null) p.appendChild(el('b', null, r[0]));
            if (r[1]) p.appendChild(document.createTextNode((r[0] !== null ? ' ' : '') + r[1]));
            s.appendChild(p);
        });
        return s;
    }
    function cubuk(yuzde) {
        var c = el('div', 'lab-cubuk'); var d = el('span');
        d.style.width = Math.max(0, Math.min(100, yuzde || 0)) + '%';
        c.appendChild(d); return c;
    }

    function durumYaz(v) {
        var kap = document.querySelector('[data-lab=durum]');
        if (!kap) return;
        var g = v.gpu, n = v.nabiz || {}, kr = v.kredi, pn = v.pencere, s = v.sayilar;
        var m = n.model || {}, gp = n.gpu || {}, ram = n.ram || {}, kum = n.kum || {}, gece = n.gece || {}, ki = n.kullanici || {};
        var kartlar = [];
        kartlar.push(kart('Sunucu', [
            [g.acik ? 'Açık' : 'Kapalı', g.kip === 'deneme' ? '· Deneme kurulumu' : ''],
            [null, g.son_nabiz_sn !== null ? 'Son nabız ' + sure(g.son_nabiz_sn) + ' önce' : 'Henüz nabız gelmedi', 'lab-soluk'],
            [null, (g.adres || 'adres henüz gelmedi') + (g.surum ? ' · sürüm ' + g.surum : ''), 'lab-soluk'],
            n.acik_sn ? [null, 'Ajan ' + sure(n.acik_sn) + 'dir açık', 'lab-soluk'] : null
        ]));
        kartlar.push(kart('Model', [
            [m.ad || 'bilinmiyor', m.hazir ? '· hazır' : '· hazır değil'],
            [null, (m.tok_sn !== null && m.tok_sn !== undefined ? sayi(m.tok_sn, 1) + ' token/sn' : 'hız bilinmiyor')
                + (m.calisan !== null && m.calisan !== undefined ? ' · çalışan ' + m.calisan : '') + (m.bekleyen !== null && m.bekleyen !== undefined ? ' · bekleyen ' + m.bekleyen : ''), 'lab-soluk']
        ]));
        var gy = gp.yuzde !== null && gp.yuzde !== undefined ? gp.yuzde : (gp.bellek_mb ? 100 * (gp.kullanim_mb || 0) / gp.bellek_mb : null);
        kartlar.push(kart('GPU belleği', [
            [gy !== null ? '%' + sayi(gy) : 'bilinmiyor', gp.bellek_mb ? sayi((gp.kullanim_mb || 0) / 1024, 1) + ' / ' + sayi(gp.bellek_mb / 1024, 1) + ' GB' : ''],
            gy !== null ? cubuk(gy) : null,
            ram.toplam_mb ? [null, 'RAM: ' + sayi((ram.toplam_mb - (ram.bos_mb || 0)) / 1024, 1) + ' / ' + sayi(ram.toplam_mb / 1024, 1) + ' GB dolu', 'lab-soluk'] : null
        ]));
        kartlar.push(kart('Kod ortamları ve gece', [
            [null, 'Açık kod ortamı: ' + (kum.acik !== undefined && kum.acik !== null ? kum.acik : '?') + (kum.sinir ? ' / ' + kum.sinir : '')],
            [null, 'Gece görevi: ' + (gece.calisan || 0) + ' çalışıyor, ' + (gece.kuyruk || 0) + ' sırada']
        ]));
        kartlar.push(kart('Kişiler', [
            [String(ki.cevrimici !== undefined && ki.cevrimici !== null ? ki.cevrimici : 0), 'kişi şu an çevrimiçi'],
            [null, 'Bugün sunucuda ' + (ki.bugun_mesaj || 0) + ' mesaj · yedek modelde ' + (s.yedek_bugun || 0), 'lab-soluk'],
            [null, s.riza + ' kişi onay verdi', 'lab-soluk']
        ]));
        var sag = n.saglik || {};
        var sagUl = el('ul', 'lab-adim-liste');
        Object.keys(sag).forEach(function (ad) {
            var tamam = sag[ad] === 'tamam';
            var li = el('li', tamam ? 'lab-a-tamam' : 'lab-a-hata');
            li.appendChild(el('b', null, ad));
            li.appendChild(document.createTextNode(' '));
            li.appendChild(el('span', null, tamam ? 'tamam' : sag[ad]));
            sagUl.appendChild(li);
        });
        kartlar.push(kart('Sağlık', [Object.keys(sag).length ? sagUl : [null, 'Sunucudan sağlık bilgisi gelmedi.', 'lab-soluk']]));
        var krY = kr.toplam > 0 ? 100 * kr.harcanan / kr.toplam : 0;
        kartlar.push(kart('Kredi (tahmini)', [
            [sayi(kr.kalan), 'kredi kaldı' + (kr.kalan_saat !== null ? ' · yaklaşık ' + sayi(kr.kalan_saat, 1) + ' saat' : '')],
            cubuk(krY),
            [null, 'Harcanan ' + sayi(kr.harcanan) + ' / ' + sayi(kr.toplam) + ' · saatte ' + sayi(kr.saatlik, 2), 'lab-soluk'],
            [null, 'Sunucular toplam ' + sure(kr.acik_sn) + ' açık kaldı' + (kr.simdiki_sn ? ' (şimdiki ' + sure(kr.simdiki_sn) + ')' : ''), 'lab-soluk'],
            [null, pn.bitis ? 'Pencere bitişi ' + tarih(pn.bitis) + (pn.kalan_sn !== null ? ' · ' + sure(pn.kalan_sn) + ' kaldı' : '') : 'Pencere kurulum başlayınca başlar', 'lab-soluk']
        ]));
        kartlar.push(kart('Bengi\'deki yedek', [
            [null, s.proje + ' proje · ' + s.sohbet + ' sohbet · ' + s.mesaj + ' mesaj'],
            [null, s.bekleyen_dosya + ' dosya sunucuya geçmeyi bekliyor', 'lab-soluk'],
            [null, s.son_esitleme ? 'Son değişiklik ' + tarih(s.son_esitleme) : 'Henüz eşitleme yok', 'lab-soluk']
        ]));
        kap.textContent = '';
        kartlar.forEach(function (k) { kap.appendChild(k); });
    }

    var KAPANIS = {
        istendi: function (a) { return a ? 'Kapanış istendi; sunucunun almasını bekliyorum.' : 'Kapanış istendi ama sunucu kapalı görünüyor; açılınca alır.'; },
        basladi: function () { return 'Sunucu kapanışa başladı, eşitliyor. Sunucuyu henüz silme.'; },
        esitlendi: function () { return 'Son eşitleme geldi; sunucunun "tamam" demesini bekliyorum. Sunucuyu henüz silme.'; },
        tamam: function () { return 'Eşitleme tamam. Sunucuyu Hostinger\'dan silebilirsin.'; }
    };
    function kapanisYaz(v) {
        var p = document.querySelector('[data-lab=kapanis-durum]');
        if (!p) return;
        var a = v.kapanis && v.kapanis.asama;
        var f = KAPANIS[a];
        p.textContent = f ? f(v.gpu.acik) + (v.kapanis.zaman_iso ? ' (' + tarih(v.kapanis.zaman_iso) + ')' : '') : 'Kapanış başlatılmadı.';
        p.className = a === 'tamam' ? 'ok-mesaj' : '';
    }

    var calisiyor = false;
    function yokla() {
        if (calisiyor || document.hidden) return;
        calisiyor = true;
        fetch(veriAdres, { credentials: 'same-origin', cache: 'no-store' })
            .then(function (r) { return r.json(); })
            .then(function (v) {
                if (!v || !v.ok) return;
                ustYaz(v);
                if (sekme === 'kur') kurulumYaz(v);
                if (sekme === 'durum') durumYaz(v);
                if (sekme === 'kapanis') kapanisYaz(v);
            })
            .catch(function () { /* bir sonraki turda yeniden */ })
            .then(function () { calisiyor = false; });
    }
    yokla();
    setInterval(yokla, aralik);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) yokla(); });
})();
