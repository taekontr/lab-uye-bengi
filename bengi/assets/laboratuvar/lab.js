/* Laboratuvar odası: giriş noktası. Rıza ve yaş beyanı → anahtar → GPU ya da yedek kip → üç bölmeli oda.
 * Sözleşme: docs/LABORATUVAR.md. Modüller: assets/laboratuvar/moduller/ (import haritası laboratuvar/index.php'de). */
import { el, ikon, dugme, bildir, yerel, sayi, menu, sinirla, tamZaman, ayikla } from 'lab/arac';
import { S, yay, dinle, sinirsiz, geceIzni, telefon } from 'lab/durum';
import { bengi, gpuGet, anahtarYenile } from 'lab/api';
import { listeGorunumu, yukle as listeYukle, aramayaOdaklan, projeOlustur } from 'lab/liste';
import { sohbetGorunumu, sohbetAc, yeniSohbet, serit, durdur, sonCevabiKopyala, alta } from 'lab/sohbet';
import { girdiGorunumu, effortSec, matematikAc, odakla } from 'lab/girdi';
import { tuvalGorunumu, tuvalDegistir, tuvalAc, tuvalKapat, tuvalAcikMi, ac as tuvalOgeAc } from 'lab/tuval';
import { geceAc, gorevleriYukle } from 'lab/gece';
import { sabitlerAc, paletAc, kisayollarAc, dosyalarAc, disaAktar, effortKomutlari } from 'lab/ekler';

const kok = document.getElementById('lab');
const G = {};

/* ================================================================ telefon ekranı ve klavye */
function gorunumBoyu() {
    const vv = window.visualViewport;
    const h = vv ? vv.height : innerHeight;
    document.documentElement.style.setProperty('--vvh', Math.round(h) + 'px');
    document.documentElement.style.setProperty('--klavye', Math.max(0, Math.round(innerHeight - h - (vv ? vv.offsetTop : 0))) + 'px');
}
if (window.visualViewport) {
    visualViewport.addEventListener('resize', gorunumBoyu);
    visualViewport.addEventListener('scroll', gorunumBoyu);
}
addEventListener('resize', gorunumBoyu);
gorunumBoyu();

/* ================================================================ rıza ve yaş beyanı */
function rizaEkrani() {
    return new Promise(coz => {
        const yas = el('input', { type: 'checkbox', id: 'lr-yas' });
        const riza = el('input', { type: 'checkbox', id: 'lr-riza' });
        const devam = dugme('Laboratuvara gir', 'ileri', async () => {
            if (!yas.checked || !riza.checked) return;
            devam.disabled = true;
            try {
                await bengi('riza', { yas_18: 1, riza: 1 });
                S.ilk.riza = true; S.ilk.yas = true;
                ekran.remove();
                coz();
            } catch (e) { bildir(e.message, 'hata'); devam.disabled = false; }
        }, { sinif: 'ld-ana ld-buyuk' });
        devam.disabled = true;
        const guncelle = () => { devam.disabled = !(yas.checked && riza.checked); };
        yas.addEventListener('change', guncelle);
        riza.addEventListener('change', guncelle);
        const kvkk = (S.ilk.yol && S.ilk.yol.kvkk) || '../kvkk.php';
        /* Rıza metni Bengi'den gelir (includes/laboratuvar.php lab_riza_metni, sürümlü); yoksa kısa özet. */
        const rm = S.ilk.riza_metni || {};
        const maddeler = Array.isArray(rm.maddeler) && rm.maddeler.length
            ? el('ul', { sinif: 'lr-maddeler lr-maddeler-uzun' }, ...rm.maddeler.map(m => el('li', null, ikon('tamam'), el('span', null, String(m)))))
            : el('ul', { sinif: 'lr-maddeler' },
                el('li', null, ikon('tel'), el('span', null, 'Sohbetlerin, dosyaların ve notların yalnız sana açık. Yöneticiler dahil kimse içeriğini göremez; yalnız sayılar tutulur.')),
                el('li', null, ikon('ispat'), el('span', null, 'Cevaplar araçlarla denetlenir ama yine de yanlış olabilir. Doğrulanmamış iddialar açıkça işaretlenir.')),
                el('li', null, ikon('kaynak'), el('span', null, 'Laboratuvar modeli kapalıyken geçmişin Bengi’de saklanır ve sitenin yedek modeli araçsız cevap verir.')));
        const ekran = el('main', { sinif: 'lr-ekran' },
            el('div', { sinif: 'lr-kart', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'lr-baslik' },
                el('div', { sinif: 'lr-isaret' }, ikon('sigma')),
                el('h1', { id: 'lr-baslik' }, 'Laboratuvar'),
                el('p', null, 'Fizik, matematik ve bilim çalışmaları için açık kaynak bir dil modeliyle çalışan bir oda. Model Bengi’nin kiraladığı bir GPU sunucusunda çalışır.'),
                rm.baslik ? el('h2', { sinif: 'lr-alt-baslik' }, rm.baslik) : null,
                maddeler,
                el('label', { sinif: 'lr-onay', for: 'lr-yas' }, yas, el('span', null, '18 yaşını doldurdum.')),
                el('label', { sinif: 'lr-onay', for: 'lr-riza' }, riza, el('span', null, 'Yukarıdakileri okudum; mesajlarımın ve yüklediğim dosyaların bu amaçla işlenmesine açık rıza veriyorum. Rızamı istediğim zaman geri çekebilirim.')),
                el('p', { sinif: 'lr-kucuk' }, 'Ayrıntılar: ', el('a', { href: kvkk, target: '_blank', rel: 'noopener' }, 'KVKK aydınlatma metni'), rm.surum ? ' · metin sürümü ' + rm.surum : '', '.'),
                el('div', { sinif: 'lr-d' }, el('a', { sinif: 'ld', href: (S.ilk.yol && S.ilk.yol.geri) || '../panel/index.php' }, 'Vazgeç'), devam)));
        kok.replaceChildren(...ayikla(ekran));
        kok.removeAttribute('aria-busy');
        setTimeout(() => yas.focus(), 50);
    });
}

/* ================================================================ oda iskeleti */
function iskelet() {
    G.liste = listeGorunumu();
    G.ust = el('header', { sinif: 'lu', 'aria-label': 'Sohbet başlığı ve durum' });
    G.merkez = el('main', { sinif: 'lmz', id: 'lab-merkez' }, G.ust, sohbetGorunumu(girdiGorunumu()));
    G.tuval = tuvalGorunumu();
    G.perde = el('div', { sinif: 'lab-perde', 'aria-hidden': 'true' });
    G.perde.addEventListener('click', () => { if (telefon() && tuvalAcikMi()) history.back(); });
    G.birak = el('div', { sinif: 'lab-birak', hidden: true, 'aria-hidden': 'true' }, el('div', null, ikon('yukle'), el('b', null, 'Bırak, eklensin'), el('small', null, 'PDF, LaTeX, veri, görsel…')));
    G.pill = el('button', { type: 'button', sinif: 'lab-pill', hidden: true });
    kok.replaceChildren(...ayikla(G.liste, G.merkez, G.tuval, G.perde, G.birak, G.pill));
    kok.removeAttribute('aria-busy');
    if (tuvalAcikMi() && !telefon()) { kok.classList.add('lab-tuval-acik'); }
    else if (tuvalAcikMi()) tuvalKapat();
    ustCiz();
    surukleBirak();
}

/* ---------------------------------------------------------------- üst çubuk */
function baglamSiniri() {
    const s = S.ilk.sinirlar || {};
    return +s.baglam || (S.rol === 'oncelikli' ? 262144 : 131072);
}
function baglamKullanimi() {
    const son = [...S.mesajlar].reverse().find(m => m.veri.rol === 'asistan' && m.veri.kullanim);
    if (!son) return 0;
    const k = son.veri.kullanim;
    return (+k.girdi || 0) + (+k.cikti || 0);
}
function pencereBitis() {
    return (S.durum && S.durum.pencere && S.durum.pencere.bitis_iso) || (S.ilk.pencere && S.ilk.pencere.bitis)
        || (S.bengiDurum && (S.bengiDurum.pencere_bitis || (S.bengiDurum.pencere || {}).bitis)) || null;
}
function denemeMi() {
    const b = S.bengiDurum || {};
    return S.ilk.kip === 'deneme' || b.kip === 'deneme' || (S.durum && S.durum.kip === 'deneme');
}

function ustCiz() {
    const s = S.sohbet;
    const baslik = s ? (s.veri.baslik || 'Yeni sohbet') : 'Yeni sohbet';
    const proje = s ? S.projeler.find(p => p.kimlik === (s.ust || s.veri.proje)) : S.projeler.find(p => p.kimlik === S.yeniProje);
    const geri = dugme('Sohbetler', 'geri', () => listeyeDon(), { yalnizIkon: true, sinif: 'lu-geri' });
    const bas = el('div', { sinif: 'lu-baslik' },
        proje ? el('span', { sinif: 'lu-proje', stil: { '--proje': proje.veri.renk || '#8fb3a0' } }, el('i'), sinirla(proje.veri.ad, 28)) : null,
        el('h1', { title: baslik }, baslik));

    /* durum hapı */
    const gpu = S.kip === 'gpu';
    const model = S.durum && S.durum.model;
    let renk = 'kirmizi', durumYazi = 'Laboratuvar kapalı';
    if (gpu && model) {
        if (model.yedekte) { renk = 'sari'; durumYazi = 'Yedek modelde'; }
        else if (!model.hazir) { renk = 'sari'; durumYazi = 'Model hazırlanıyor'; }
        else if (S.durum.sira_uzunlugu > 0 && !sinirsiz()) { renk = 'sari'; durumYazi = `Sırada ${S.durum.sira_uzunlugu} istek`; }
        else { renk = 'yesil'; durumYazi = model.ad || 'Hazır'; }
    } else if (gpu) { renk = 'sari'; durumYazi = 'Bağlanıyor'; }
    else durumYazi = 'Yedek model';
    const tok = S.canli && S.tokSnCanli ? S.tokSnCanli : (S.tokSn || (model && model.tok_sn) || 0);
    const hap = el('button', { type: 'button', sinif: 'lu-hap lu-' + renk, 'aria-label': 'Durum: ' + durumYazi, title: 'Ayrıntılar' },
        el('span', { sinif: 'lu-nokta' }), el('span', { sinif: 'lu-hap-yazi' }, sinirla(durumYazi, 26)),
        gpu && tok ? el('span', { sinif: 'lu-tok' }, Math.round(tok) + ' tok/sn') : null);
    hap.addEventListener('click', () => durumPenceresi(hap));

    const parca = [geri, bas, el('span', { sinif: 'lu-bosluk' })];
    if (denemeMi()) parca.push(el('span', { sinif: 'lu-deneme', title: 'Küçük GPU’da deneme kurulumu' }, 'Deneme'));
    parca.push(hap);
    /* bağlam halkası */
    const kul = baglamKullanimi();
    if (gpu && kul) {
        const oran = Math.min(1, kul / baglamSiniri());
        const halka = el('span', { sinif: 'lu-baglam' + (oran > 0.85 ? ' lu-baglam-dolu' : oran > 0.6 ? ' lu-baglam-yari' : ''), title: `Bağlam: ${sayi(kul)} / ${sayi(baglamSiniri())} token`, role: 'img', 'aria-label': `Bağlamın yüzde ${Math.round(oran * 100)} kadarı dolu` });
        halka.style.setProperty('--oran', (oran * 100).toFixed(1));
        halka.appendChild(el('span', null, Math.round(oran * 100) + '%'));
        parca.push(halka);
    }
    /* pencere sayacı */
    const bitis = pencereBitis();
    if (bitis) {
        const kalan = Date.parse(bitis) - Date.now();
        const sinif = kalan < 30 * 60000 ? ' lu-sayac-kirmizi' : kalan < 2 * 3600000 ? ' lu-sayac-sari' : '';
        parca.push(el('span', { sinif: 'lu-sayac' + sinif, title: 'Laboratuvar ' + tamZaman(bitis) + ' kapanacak' }, ikon('saat'),
            el('span', null, kalan > 0 ? kalanYaz(kalan) : 'süre doldu')));
    }
    if (S.durum && S.durum.kalan_mesaj != null) parca.push(el('span', { sinif: 'lu-kalan', title: 'Bugün kalan mesaj' }, ikon('sohbet'), String(S.durum.kalan_mesaj)));
    const tuvalD = dugme('Tuval', 'tuval', () => tuvalAcKapat(), { yalnizIkon: true, ipucu: 'Tuval (Ctrl+.)', sinif: 'lu-tuval' + (tuvalAcikMi() ? ' ld-secili' : '') });
    tuvalD.setAttribute('aria-expanded', String(tuvalAcikMi()));
    tuvalD.setAttribute('aria-controls', 'lab-tuval');
    if (S.tuval.length) tuvalD.appendChild(el('span', { sinif: 'lu-tuval-say' }, String(S.tuval.length)));
    parca.push(tuvalD);
    parca.push(dugme('Sohbet seçenekleri', 'nokta3', e => sohbetMenusu(e.currentTarget), { yalnizIkon: true }));
    G.ust.replaceChildren(...ayikla(...parca));
}
function kalanYaz(ms) {
    const d = Math.floor(ms / 60000);
    if (d < 60) return d + ' dk';
    const s = Math.floor(d / 60);
    return s + ' sa ' + (d % 60 ? (d % 60) + ' dk' : '');
}

function sohbetMenusu(capa) {
    const s = S.sohbet;
    menu(capa, [
        { metin: 'Yeni sohbet', ikon: 'kalem', kisa: 'Ctrl ⇧ O', fn: () => yeniSohbet(s ? s.ust : null) },
        s ? { metin: 'Bu projeyi dışa aktar', ikon: 'indir', kapali: S.kip !== 'gpu', fn: () => disaAktar(s.ust || null) } : null,
        { metin: 'Dosyalar', ikon: 'klasor', fn: () => dosyalarAc() },
        { metin: 'Fiziksel sabitler', ikon: 'sabit', fn: () => sabitlerAc() },
        geceIzni() ? { metin: 'Uzun görevler', ikon: 'ay', fn: () => geceAc() } : null,
        '-',
        { metin: 'Son cevabı kopyala', ikon: 'kopyala', kisa: 'Ctrl ⇧ C', fn: () => sonCevabiKopyala() },
        { metin: 'Komutlar', ikon: 'klavye', kisa: 'Ctrl K', fn: () => komutPaleti() },
        { metin: 'Klavye kısayolları', ikon: 'klavye', kisa: '?', fn: () => kisayollarAc() },
    ]);
}

function durumPenceresi(capa) {
    const d = S.durum || {};
    const m = d.model || {};
    const satirlar = [];
    satirlar.push(['Bağlantı', S.kip === 'gpu' ? 'Laboratuvar sunucusu' : 'Yedek model (araçsız)']);
    if (m.ad) satirlar.push(['Model', m.ad + (m.yedekte ? ' (yedekte)' : m.hazir ? '' : ' (hazırlanıyor)')]);
    if (S.tokSn || m.tok_sn) satirlar.push(['Hız', Math.round(S.tokSn || m.tok_sn) + ' token/sn']);
    if (d.sira_uzunlugu != null) satirlar.push(['Sıra', d.sira_uzunlugu ? d.sira_uzunlugu + ' istek bekliyor' : 'boş']);
    const kul = baglamKullanimi();
    if (kul) satirlar.push(['Bu sohbetin bağlamı', `${sayi(kul)} / ${sayi(baglamSiniri())} token`]);
    if (d.kalan_mesaj != null) satirlar.push(['Bugün kalan', d.kalan_mesaj + ' mesaj']);
    const b = pencereBitis();
    if (b) satirlar.push(['Kapanış', tamZaman(b)]);
    if (denemeMi()) satirlar.push(['Kurulum', 'Deneme (küçük GPU)']);
    if (d.araclar) satirlar.push(['Araçlar', d.araclar.length + ' araç açık']);
    const rolAd = { oncelikli: 'Öncelikli', yonetici: 'Yönetici', sinirsiz: 'Sınırsız', uye: 'Üye' }[S.rol];
    satirlar.push(['Rolün', rolAd || S.rol]);
    if (d.koruma) satirlar.push(['Güvenlik denetimi', 'açık']);
    const kap = el('div', { sinif: 'lu-durum-kutu', role: 'dialog', 'aria-label': 'Laboratuvar durumu' },
        el('dl', null, ...satirlar.flatMap(([a, v]) => [el('dt', null, a), el('dd', null, v)])));
    document.body.appendChild(kap);
    const r = capa.getBoundingClientRect();
    kap.style.top = (r.bottom + 6) + 'px';
    kap.style.left = Math.max(8, Math.min(r.right - kap.offsetWidth, innerWidth - kap.offsetWidth - 8)) + 'px';
    const kapat = e => { if (e && e.type === 'keydown' && e.key !== 'Escape') return; if (e && e.type === 'pointerdown' && kap.contains(e.target)) return; kap.remove(); document.removeEventListener('pointerdown', kapat, true); document.removeEventListener('keydown', kapat, true); };
    setTimeout(() => { document.addEventListener('pointerdown', kapat, true); document.addEventListener('keydown', kapat, true); }, 0);
}

/* ---------------------------------------------------------------- telefon: liste ↔ sohbet, Tuval sayfası */
function sohbeteGec() {
    if (!telefon()) return;
    if (kok.dataset.gorunum !== 'sohbet') {
        kok.dataset.gorunum = 'sohbet';
        history.pushState({ lab: 'sohbet' }, '');
    }
}
function listeyeDon() {
    if (telefon() && history.state && history.state.lab === 'sohbet') history.back();
    else kok.dataset.gorunum = 'liste';
}
function tuvalAcKapat() {
    if (telefon()) {
        if (tuvalAcikMi()) history.back();
        else { tuvalAc(); history.pushState({ lab: 'tuval' }, ''); }
    } else tuvalDegistir();
}
addEventListener('popstate', e => {
    const d = e.state && e.state.lab;
    if (tuvalAcikMi() && d !== 'tuval') { tuvalKapat(); return; }
    if (d !== 'sohbet' && d !== 'tuval') kok.dataset.gorunum = 'liste';
});
dinle('liste-kapat', () => sohbeteGec());
dinle('tuval-durum', acik => {
    ustCiz();
    if (telefon() && acik && !(history.state && history.state.lab === 'tuval')) history.pushState({ lab: 'tuval' }, '');
});
dinle('tuval-pill', oge => {
    G.pill.replaceChildren(...ayikla(ikon('tuval'), el('span', null, 'Tuval’de yeni: ' + sinirla(oge.veri.ad || 'öğe', 30))));
    G.pill.hidden = false;
    G.pill.onclick = () => { G.pill.hidden = true; tuvalOgeAc(oge.kimlik); history.pushState({ lab: 'tuval' }, ''); };
    clearTimeout(G.pillZaman);
    G.pillZaman = setTimeout(() => { G.pill.hidden = true; }, 9000);
});
dinle('sohbet-ac', id => { sohbetAc(id); sohbeteGec(); });
dinle('aktif', () => ustCiz());
dinle('sohbet-yuklendi', () => ustCiz());
dinle('baslik', () => ustCiz());
dinle('liste', () => ustCiz());
dinle('tuval-liste', () => ustCiz());
dinle('kullanim', () => ustCiz());
dinle('canli', () => ustCiz());
dinle('gece-ac', () => geceAc());
dinle('sabitler-ac', () => sabitlerAc());
dinle('dosyalar-ac', () => dosyalarAc());
dinle('palet-ac', () => komutPaleti());
dinle('kisayollar-ac', () => kisayollarAc());
dinle('disa-aktar', p => disaAktar(p));

/* ---------------------------------------------------------------- sürükle bırak */
function surukleBirak() {
    let derinlik = 0;
    const dosyaMi = e => e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files');
    G.merkez.addEventListener('dragenter', e => { if (!dosyaMi(e)) return; e.preventDefault(); derinlik++; G.birak.hidden = false; });
    G.merkez.addEventListener('dragover', e => { if (!dosyaMi(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
    G.merkez.addEventListener('dragleave', e => { if (!dosyaMi(e)) return; if (--derinlik <= 0) { derinlik = 0; G.birak.hidden = true; } });
    G.merkez.addEventListener('drop', e => {
        if (!dosyaMi(e)) return;
        e.preventDefault();
        derinlik = 0; G.birak.hidden = true;
        yay('dosya-birak', [...e.dataTransfer.files]);
    });
    /* sayfanın başka yerine bırakılan dosya tarayıcıda açılmasın */
    addEventListener('dragover', e => { if (dosyaMi(e)) e.preventDefault(); });
    addEventListener('drop', e => { if (dosyaMi(e)) e.preventDefault(); });
}

/* ================================================================ kip: GPU ya da yedek */
async function gpuDene() {
    if (!S.adres && !(S.bengiDurum && S.bengiDurum.adres)) return false;
    try {
        await anahtarYenile(true);
        const d = await gpuGet('/durum', { sure: 9000 });
        S.durum = d;
        if (d.gece != null) S.ilk.gece = d.gece;
        return true;
    } catch (e) {
        if (e.kod === 'riza') throw e;
        return false;
    }
}

function kipAyarla(kip) {
    const degisti = S.kip !== kip;
    S.kip = kip;
    S.salt = kip !== 'gpu';
    kok.dataset.kip = kip;
    if (kip === 'gpu') serit('kip', null);
    else serit('kip', 'Laboratuvar modeli kapalı, yedek model araçsız cevaplıyor. Geçmişin salt okunur; model açılınca kendiliğinden geri dönülür.', { tur: 'uyari', kapatilir: false });
    if (degisti) yay('kip', kip);
    ustCiz();
}

let durumZaman = null;
async function durumDongusu() {
    clearTimeout(durumZaman);
    try {
        if (S.kip === 'gpu') {
            S.durum = await gpuGet('/durum', { sure: 10000 });
            yay('durum');
            if (S.durum.kapaniyor) serit('kapanis', 'Laboratuvar kapanıyor: yeni mesaj alınmıyor, her şey Bengi’ye kaydediliyor.', { tur: 'uyari', kapatilir: false });
        } else {
            const b = await bengi('durum');
            S.bengiDurum = b.gpu || {};
            if (b.kalan_yedek != null) S.kalanYedek = b.kalan_yedek;
            if (S.bengiDurum.acik && await gpuDene()) {
                kipAyarla('gpu');
                bildir('Laboratuvar modeli açıldı; araçlarla devam edebilirsin.', 'tamam', 5000);
                listeYukle();
                gorevleriYukle();
            }
        }
    } catch (e) {
        if (S.kip === 'gpu' && (e.kod === 'ag' || e.durum >= 500 && e.durum !== 503)) {
            /* iki kez üst üste ulaşılamazsa yedeğe geç */
            if (G.hataSay = (G.hataSay || 0) + 1, G.hataSay >= 2) {
                G.hataSay = 0;
                kipAyarla('yedek');
                listeYukle();
            }
        }
    }
    if (S.kip === 'gpu') G.hataSay = 0;
    ustCiz();
    durumZaman = setTimeout(durumDongusu, S.kip === 'gpu' ? 30000 : 20000);
}
dinle('gpu-ulasilamadi', () => { clearTimeout(durumZaman); durumZaman = setTimeout(durumDongusu, 1500); });
setInterval(() => { if (pencereBitis()) ustCiz(); }, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { clearTimeout(durumZaman); durumDongusu(); } });
addEventListener('online', () => { clearTimeout(durumZaman); durumDongusu(); });
addEventListener('offline', () => bildir('İnternet bağlantısı koptu. Yazdıkların taslakta duruyor.', 'uyari', 6000));

/* ================================================================ klavye */
function komutPaleti() {
    paletAc([
        { ad: 'Yeni sohbet', ikon: 'kalem', kisa: 'Ctrl ⇧ O', fn: () => { yeniSohbet(S.sohbet ? S.sohbet.ust : null); sohbeteGec(); } },
        { ad: 'Yeni proje', ikon: 'klasor', fn: () => projeOlustur() },
        { ad: 'Sohbetlerde ara', ikon: 'ara', kisa: '/', fn: () => { listeyeDon(); aramayaOdaklan(); } },
        { ad: 'Tuval’i aç ya da kapat', ikon: 'tuval', kisa: 'Ctrl .', fn: () => tuvalAcKapat() },
        { ad: 'Matematik klavyesi', ikon: 'sigma', kisa: 'Ctrl M', fn: () => matematikAc() },
        { ad: 'Fiziksel sabitler', ikon: 'sabit', fn: () => sabitlerAc() },
        { ad: 'Dosyalar', ikon: 'klasor', fn: () => dosyalarAc() },
        geceIzni() ? { ad: 'Uzun görevler', ikon: 'ay', fn: () => geceAc() } : null,
        { ad: 'Bu projeyi dışa aktar', ikon: 'indir', fn: () => disaAktar(S.sohbet ? S.sohbet.ust : null) },
        { ad: 'Son cevabı kopyala', ikon: 'kopyala', kisa: 'Ctrl ⇧ C', fn: () => sonCevabiKopyala() },
        { ad: 'En alta in', ikon: 'asagi', fn: () => alta(true) },
        { ad: 'Klavye kısayolları', ikon: 'klavye', kisa: '?', fn: () => kisayollarAc() },
        ...effortKomutlari(effortSec),
        { ad: 'Bengi’ye dön', ikon: 'geri', fn: () => { location.href = (S.ilk.yol && S.ilk.yol.geri) || '../panel/index.php'; } },
    ].filter(Boolean));
}

document.addEventListener('keydown', e => {
    if (document.querySelector('.lp-perde, .lsb, .lr-ekran')) return;
    const yaziyor = e.target.closest && e.target.closest('input, textarea, select, [contenteditable], math-field');
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); komutPaleti(); return; }
    if (ctrl && e.shiftKey && (e.key === 'O' || e.key === 'o')) { e.preventDefault(); yeniSohbet(S.sohbet ? S.sohbet.ust : null); sohbeteGec(); return; }
    if (ctrl && e.shiftKey && (e.key === 'C' || e.key === 'c') && !window.getSelection().toString()) { e.preventDefault(); sonCevabiKopyala(); return; }
    if (ctrl && e.key === '.') { e.preventDefault(); tuvalAcKapat(); return; }
    if (ctrl && (e.key === 'm' || e.key === 'M') && !e.shiftKey) { e.preventDefault(); matematikAc(); return; }
    if (e.altKey && /^[1-4]$/.test(e.key)) { e.preventDefault(); const ad = ['hizli', 'normal', 'derin', 'maksimum'][+e.key - 1]; effortSec(ad); bildir('Düşünme düzeyi değişti.', 'bilgi', 1200); return; }
    if (e.key === 'Escape' && (S.canli || S.yoklaniyor) && !yaziyor) { durdur(); return; }
    if (yaziyor) return;
    if (e.key === '/') { e.preventDefault(); if (telefon()) listeyeDon(); aramayaOdaklan(); return; }
    if (e.key === '?') { e.preventDefault(); kisayollarAc(); }
});

/* ================================================================ açılış */
function yasEngeli() {
    kok.replaceChildren(el('main', { sinif: 'lr-ekran' }, el('div', { sinif: 'lr-kart' },
        el('div', { sinif: 'lr-isaret' }, ikon('sigma')), el('h1', null, 'Laboratuvar'),
        el('p', null, 'Laboratuvar 18 yaşını doldurmuş üyelere açık. Profilindeki doğum tarihine göre henüz giremiyorsun.'),
        el('div', { sinif: 'lr-d' }, el('a', { sinif: 'ld ld-ana', href: (S.ilk.yol && S.ilk.yol.geri) || '../panel/index.php' }, 'Bengi’ye dön')))));
    kok.removeAttribute('aria-busy');
}

async function ac() {
    if (S.ilk.yas_engel) { yasEngeli(); return; }
    if (!S.ilk.riza || !S.ilk.yas) await rizaEkrani();
    kok.dataset.gorunum = telefon() ? 'liste' : 'sohbet';
    iskelet();
    let gpuVar = false;
    if (S.bengiDurum.acik !== false && (S.adres || S.bengiDurum.adres)) {
        try { gpuVar = await gpuDene(); }
        catch (e) {
            if (e.kod === 'riza') { S.ilk.riza = false; await rizaEkrani(); iskelet(); gpuVar = await gpuDene().catch(() => false); }
        }
    }
    kipAyarla(gpuVar ? 'gpu' : 'yedek');
    await listeYukle();
    const hash = (location.hash.match(/s=([0-9a-f]{8,64})/i) || [])[1];
    const son = hash || yerel.al('son-sohbet', null);
    if (son && S.sohbetler.some(s => s.kimlik === son)) {
        await sohbetAc(son);
        if (hash) sohbeteGec();
    } else yeniSohbet(null);
    if (!telefon()) setTimeout(odakla, 60);
    gorevleriYukle();
    durumZaman = setTimeout(durumDongusu, S.kip === 'gpu' ? 30000 : 15000);
    if (S.kip === 'gpu' && S.durum && S.durum.kapaniyor) serit('kapanis', 'Laboratuvar kapanıyor: yeni mesaj alınmıyor.', { tur: 'uyari', kapatilir: false });
}

/* BengiBicim ve KaTeX "defer" ile yüklenir; modül de ertelenir ama sıra garantisi için bekle. */
function hazirBekle() {
    if (window.BengiBicim) return Promise.resolve();
    return new Promise(r => { const z = setInterval(() => { if (window.BengiBicim || document.readyState === 'complete') { clearInterval(z); r(); } }, 20); });
}
hazirBekle().then(ac).catch(e => {
    console.error(e);
    kok.replaceChildren(...ayikla(el('div', { sinif: 'lab-cokme' }, ikon('hata'), el('h1', null, 'Laboratuvar açılamadı'), el('p', null, e && e.message ? e.message : 'Beklenmeyen bir hata oldu.'),
        el('button', { type: 'button', sinif: 'ld ld-ana', onclick: () => location.reload() }, 'Yeniden dene'))));
});

