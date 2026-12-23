/* Laboratuvar: mesaj yazma alanı. Dosya ekleme (sürükle bırak, yapıştır, fotoğraf, arXiv), effort seçici,
 * matematik klavyesi (MathLive, yalnız açılınca yüklenir), taslak (localStorage), Ctrl+Enter gönderir. */
import { el, ikon, dugme, bildir, yerel, boyut, sinirla, menu, sor, ayikla } from 'lab/arac';
import { S, yay, dinle, EFFORT, telefon } from 'lab/durum';
import { gpuYukle, bengiYukle, gpuGet, gpuPost } from 'lab/api';
import { gonder, durdur } from 'lab/sohbet';

const G = {};
let ekler = [];                 // {id, ad, boyut, durum, ilerleme, kimlik, hata, iptal}
let taslakZaman = null;

const taslakAnahtari = () => 'taslak-' + (S.aktif || ('yeni-' + (S.yeniProje || '')));

export function girdiGorunumu() {
    G.kok = el('div', { sinif: 'lg-kok' });
    G.ekler = el('div', { sinif: 'lg-ekler', hidden: true, 'aria-label': 'Ekler' });
    G.mat = el('div', { sinif: 'lg-mat', hidden: true });
    G.alan = el('textarea', {
        sinif: 'lg-alan', rows: 1, placeholder: 'Bir şey sor ya da yaz…', 'aria-label': 'Mesaj', enterkeyhint: 'enter',
        autocomplete: 'off', spellcheck: 'true',
    });
    G.dosyaSec = el('input', { type: 'file', multiple: true, hidden: true, 'aria-hidden': 'true', tabindex: '-1' });
    G.fotoSec = el('input', { type: 'file', accept: 'image/*', capture: 'environment', hidden: true, 'aria-hidden': 'true', tabindex: '-1' });
    G.ekle = dugme('Dosya ekle', 'atac', e => ekMenusu(e.currentTarget), { yalnizIkon: true, sinif: 'lg-d' });
    G.foto = dugme('Fotoğraf çek ya da seç', 'kamera', () => G.fotoSec.click(), { yalnizIkon: true, sinif: 'lg-d' });
    G.sigma = dugme('Matematik klavyesi', 'sigma', () => matematikAc(), { yalnizIkon: true, sinif: 'lg-d', ipucu: 'Matematik klavyesi (Ctrl+M)' });
    G.effort = el('button', { type: 'button', sinif: 'lg-effort', 'aria-haspopup': 'menu', title: 'Ne kadar düşünsün' });
    G.effort.addEventListener('click', () => effortMenusu());
    G.gonder = dugme('Gönder', 'gonder', () => gonderTikla(), { yalnizIkon: true, sinif: 'lg-gonder', ipucu: 'Gönder (Ctrl+Enter)' });
    G.durdur = dugme('Durdur', 'dur', () => durdur(), { yalnizIkon: true, sinif: 'lg-durdur', ipucu: 'Durdur (Esc)' });
    G.durdur.hidden = true;
    G.not = el('div', { sinif: 'lg-not', 'aria-live': 'polite' });
    G.kutu = el('div', { sinif: 'lg-kutu' }, G.ekler, G.alan,
        el('div', { sinif: 'lg-cubuk' }, G.ekle, G.foto, G.sigma, G.effort, el('span', { sinif: 'lg-bosluk' }), G.durdur, G.gonder));
    G.kok.append(G.mat, G.kutu, G.not, G.dosyaSec, G.fotoSec);

    G.alan.addEventListener('input', () => { boyAyarla(); taslakKaydet(); durumYaz(); });
    G.alan.addEventListener('keydown', e => {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); gonderTikla(); }
        else if (e.key === 'Escape' && S.canli) { e.preventDefault(); durdur(); }
    });
    G.alan.addEventListener('paste', e => {
        const dosyalar = [...(e.clipboardData && e.clipboardData.files || [])];
        if (dosyalar.length) { e.preventDefault(); dosyalar.forEach(ekYukle); }
    });
    G.dosyaSec.addEventListener('change', () => { [...G.dosyaSec.files].forEach(ekYukle); G.dosyaSec.value = ''; });
    G.fotoSec.addEventListener('change', () => { [...G.fotoSec.files].forEach(ekYukle); G.fotoSec.value = ''; });

    dinle('aktif', () => taslakYukle());
    dinle('gonderildi', () => { yerel.sil('taslak-yeni-' + (S.yeniProje || '')); yerel.sil(taslakAnahtari()); });
    dinle('canli', () => durumYaz());
    dinle('kip', () => durumYaz());
    dinle('sohbet-yuklendi', () => { effortYaz(); durumYaz(); });
    dinle('odak-girdi', () => odakla());
    dinle('girdiye-yaz', metin => { G.alan.value = metin; boyAyarla(); taslakKaydet(); odakla(); durumYaz(); });
    dinle('dosya-birak', dosyalar => dosyalar.forEach(ekYukle));
    effortYaz();
    durumYaz();
    return G.kok;
}

export function odakla() {
    if (!G.alan) return;
    if (telefon() && document.activeElement !== G.alan) return;     // telefonda klavye kendiliğinden açılmasın
    G.alan.focus();
}

function boyAyarla() {
    G.alan.style.height = 'auto';
    const en = Math.max(120, Math.round(window.innerHeight * (telefon() ? 0.32 : 0.4)));
    G.alan.style.height = Math.min(G.alan.scrollHeight + 2, en) + 'px';
}

function taslakKaydet() {
    clearTimeout(taslakZaman);
    taslakZaman = setTimeout(() => {
        const m = G.alan.value;
        if (m.trim()) yerel.koy(taslakAnahtari(), { m, t: Date.now() }); else yerel.sil(taslakAnahtari());
    }, 300);
}

function taslakYukle() {
    const t = yerel.al(taslakAnahtari(), null);
    G.alan.value = t && t.m ? t.m : '';
    boyAyarla();
    durumYaz();
    effortYaz();
}

/* ---------------------------------------------------------------- effort */
function seciliEffort() {
    if (S.effort) return S.effort;
    if (S.sohbet && S.sohbet.veri && S.sohbet.veri.effort) return S.sohbet.veri.effort;
    const proje = S.aktif ? (S.sohbet && S.sohbet.ust) : S.yeniProje;
    return (proje && yerel.al('effort-proje-' + proje, null)) || yerel.al('effort', 'normal');
}
function effortYaz() {
    if (!G.effort) return;
    const e = EFFORT.find(x => x.ad === seciliEffort()) || EFFORT[1];
    G.effort.replaceChildren(...ayikla(el('span', { sinif: 'lg-effort-cizgi', veri: { kademe: e.ad } }, el('i'), el('i'), el('i'), el('i')), el('span', null, e.etiket), ikon('asagi')));
    G.effort.setAttribute('aria-label', 'Düşünme düzeyi: ' + e.etiket);
}
export function effortSec(ad) {
    S.effort = ad;
    yerel.koy('effort', ad);
    effortYaz();
}
function effortMenusu() {
    const simdiki = seciliEffort();
    if (acikEffort) { acikEffort.kapat(); return; }
    const kap = el('div', { sinif: 'lg-effort-menu', role: 'listbox', 'aria-label': 'Düşünme düzeyi' });
    EFFORT.forEach((e, i) => {
        const b = el('button', { type: 'button', role: 'option', sinif: 'lg-eo', 'aria-selected': String(e.ad === simdiki) },
            el('span', { sinif: 'lg-effort-cizgi', veri: { kademe: e.ad } }, el('i'), el('i'), el('i'), el('i')),
            el('span', { sinif: 'lg-eo-yazi' }, el('b', null, e.etiket), el('small', null, e.aciklama)),
            el('kbd', null, String(i + 1)));
        b.addEventListener('click', () => { effortSec(e.ad); kapat(); });
        kap.appendChild(b);
    });
    document.body.appendChild(kap);
    const r = G.effort.getBoundingClientRect();
    kap.style.left = Math.max(8, Math.min(r.left, innerWidth - kap.offsetWidth - 8)) + 'px';
    kap.style.top = Math.max(8, r.top - kap.offsetHeight - 6) + 'px';
    const secili = kap.querySelector('[aria-selected="true"]') || kap.firstChild;
    secili.focus();
    const tus = e => {
        const liste = [...kap.children];
        const i = liste.indexOf(document.activeElement);
        if (e.key === 'Escape') { e.preventDefault(); kapat(); G.effort.focus(); }
        else if (e.key === 'ArrowDown') { e.preventDefault(); (liste[i + 1] || liste[0]).focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); (liste[i - 1] || liste[liste.length - 1]).focus(); }
        else if (/^[1-4]$/.test(e.key)) { e.preventDefault(); effortSec(EFFORT[+e.key - 1].ad); kapat(); }
    };
    const dis = e => { if (!kap.contains(e.target) && !G.effort.contains(e.target)) kapat(); };
    document.addEventListener('keydown', tus, true);
    setTimeout(() => document.addEventListener('pointerdown', dis, true), 0);
    function kapat() {
        kap.remove();
        document.removeEventListener('keydown', tus, true);
        document.removeEventListener('pointerdown', dis, true);
        acikEffort = null;
    }
    acikEffort = { kapat };
}
let acikEffort = null;

/* ---------------------------------------------------------------- durum */
function durumYaz() {
    if (!G.gonder) return;
    const yukleniyor = ekler.some(e => e.durum === 'yukleniyor');
    const bos = !G.alan.value.trim();
    const calisiyor = !!(S.canli || S.yoklaniyor);
    G.durdur.hidden = !calisiyor || !!(S.canli && S.canli.yedek);
    G.gonder.hidden = calisiyor && !G.durdur.hidden;
    G.gonder.disabled = bos || yukleniyor || calisiyor;
    G.gonder.title = yukleniyor ? 'Ekler yükleniyor' : 'Gönder (Ctrl+Enter)';
    const gpu = S.kip === 'gpu';
    G.sigma.hidden = false;
    G.effort.hidden = !gpu;
    G.kok.classList.toggle('lg-yedek', !gpu);
    let not = '';
    if (!gpu) not = 'Yedek model araçsız cevaplıyor: hesap, dosya ve Tuval laboratuvar modeli açılınca.' + (S.kalanYedek != null ? ` Bugün ${S.kalanYedek} yedek mesaj hakkın kaldı.` : '');
    else if (S.durum && S.durum.kalan_mesaj != null) not = `Bugün ${S.durum.kalan_mesaj} mesaj hakkın kaldı.`;
    G.not.textContent = not;
    G.not.hidden = !not;
}

async function gonderTikla() {
    const icerik = G.alan.value.trim();
    if (!icerik || G.gonder.disabled) return;
    const hazir = ekler.filter(e => e.kimlik && e.durum !== 'hata' && e.durum !== 'bengide');
    const g = { icerik, effort: seciliEffort(), ekler: hazir.map(e => e.kimlik), ekAdlari: hazir.map(e => e.ad) };
    const eskiEkler = ekler;
    G.alan.value = '';
    boyAyarla();
    ekler = ekler.filter(e => e.durum === 'yukleniyor');
    eklerCiz();
    durumYaz();
    const basladi = await gonder(g);
    if (!basladi && !G.alan.value.trim()) {
        G.alan.value = icerik;
        ekler = eskiEkler;
        eklerCiz();
        boyAyarla();
        taslakKaydet();
    }
    durumYaz();
}

/* Dışarıdan gelen gönderme istekleri (yeniden üret, düzenle). */
dinle('gonder-iste', async g => {
    await gonder(Object.assign({ effort: seciliEffort() }, g));
    durumYaz();
});

/* ---------------------------------------------------------------- ekler */
function ekMenusu(capa) {
    menu(capa, [
        { metin: 'Dosya yükle', ikon: 'yukle', fn: () => G.dosyaSec.click() },
        { metin: 'Fotoğraf (tahta, defter)', ikon: 'kamera', fn: () => G.fotoSec.click() },
        S.kip === 'gpu' ? { metin: 'arXiv ya da DOI ile ekle', ikon: 'kaynak', fn: arxivEkle } : null,
        '-',
        { metin: 'Bu projedeki dosyalar', ikon: 'klasor', fn: () => yay('dosyalar-ac') },
    ]);
}

async function arxivEkle() {
    const k = await sor('arXiv ya da DOI ile ekle', { etiket: 'Kimlik', yer: '2401.01234 ya da 10.1103/PhysRev.47.777', evet: 'Ekle' });
    if (!k || !k.trim()) return;
    const ek = { id: Math.random().toString(36).slice(2), ad: k.trim(), boyut: 0, durum: 'isleniyor', ilerleme: 0 };
    ekler.push(ek); eklerCiz();
    try {
        const j = await gpuPost('/dosyalar/arxiv', { kimlik: k.trim(), proje: projeAl() });
        ek.kimlik = j.dosya.kimlik;
        S.dosyaAd = S.dosyaAd || {}; S.dosyaAd[ek.kimlik] = ek.ad;
        islemeyiIzle(ek);
    } catch (e) { ek.durum = 'hata'; ek.hata = e.message; eklerCiz(); }
}

const projeAl = () => (S.aktif ? (S.sohbet && S.sohbet.ust) : S.yeniProje) || null;

async function ekYukle(dosya) {
    if (!dosya) return;
    const sinirMb = S.kip === 'gpu' ? 200 : ((S.ilk.sinirlar && S.ilk.sinirlar.dosya_mb) || 100);
    if (dosya.size > sinirMb * 1024 * 1024) { bildir(`${sinirla(dosya.name, 40)} çok büyük (en çok ${sinirMb} MB).`, 'uyari'); return; }
    if (dosya.size === 0) { bildir('Dosya boş.', 'uyari'); return; }
    const ek = { id: Math.random().toString(36).slice(2), ad: dosya.name || 'fotoğraf.jpg', boyut: dosya.size, durum: 'yukleniyor', ilerleme: 0, iptal: new AbortController(), dosya };
    ekler.push(ek);
    eklerCiz(); durumYaz();
    const ilerle = p => { ek.ilerleme = p; eklerCiz(); };
    try {
        if (S.kip === 'gpu') {
            const d = await gpuYukle(dosya, projeAl(), ilerle, ek.iptal.signal);
            ek.kimlik = d.kimlik;
            S.dosyaAd = S.dosyaAd || {}; S.dosyaAd[d.kimlik] = ek.ad;
            ek.durum = d.veri && d.veri.durum === 'hazir' ? 'hazir' : 'isleniyor';
            ek.ilerleme = 0;
            islemeyiIzle(ek);
        } else {
            const izinli = S.ilk.uzantilar;
            const ad = (dosya.name || '').toLowerCase();
            if (Array.isArray(izinli) && izinli.length && !izinli.some(u => ad.endsWith('.' + u))) {
                throw Object.assign(new Error('Bu dosya türü laboratuvar kapalıyken saklanamıyor. Laboratuvar açılınca yükle.'), { kod: 'tur' });
            }
            const bengiSinir = (S.ilk.sinirlar && S.ilk.sinirlar.dosya_mb) || 100;
            if (dosya.size > bengiSinir * 1024 * 1024) throw Object.assign(new Error(`Laboratuvar kapalıyken en çok ${bengiSinir} MB saklanabiliyor.`), { kod: 'boyut' });
            await bengiYukle(dosya, projeAl(), ilerle, ek.iptal.signal);
            ek.durum = 'bengide';
            bildir('Dosya saklandı; laboratuvar açılınca işlenecek.', 'bilgi');
        }
    } catch (e) {
        if (e.kod === 'iptal') { ekler = ekler.filter(x => x !== ek); }
        else { ek.durum = 'hata'; ek.hata = e.message; bildir(e.message, 'hata'); }
    }
    delete ek.dosya;
    eklerCiz(); durumYaz();
}

function islemeyiIzle(ek) {
    let tur = 0;
    const yokla = async () => {
        if (!ekler.includes(ek) && !ek.kimlik) return;
        try {
            const j = await gpuGet('/dosyalar/' + encodeURIComponent(ek.kimlik));
            const v = j.dosya.veri || {};
            if (v.ad) { ek.ad = v.ad; S.dosyaAd[ek.kimlik] = v.ad; }
            if (v.durum === 'hazir') { ek.durum = 'hazir'; ek.sayfa = v.sayfa_sayisi; eklerCiz(); return; }
            if (v.durum === 'hata') { ek.durum = 'hata'; ek.hata = v.hata || 'İşlenemedi'; eklerCiz(); return; }
            ek.adim = v.ilerleme || '';
            eklerCiz();
        } catch { /* sonra yine dene */ }
        if (++tur < 300) setTimeout(yokla, tur < 10 ? 1500 : 4000);
    };
    setTimeout(yokla, 800);
}

function eklerCiz() {
    G.ekler.hidden = !ekler.length;
    G.ekler.replaceChildren(...ayikla(...ekler.map(e => {
        const yazi = e.durum === 'yukleniyor' ? `Yükleniyor %${Math.round(e.ilerleme * 100)}`
            : e.durum === 'isleniyor' ? (e.adim ? sinirla(String(e.adim), 32) : 'İşleniyor')
            : e.durum === 'hata' ? (e.hata || 'Hata')
            : e.durum === 'bengide' ? 'Laboratuvar açılınca işlenecek'
            : [boyut(e.boyut), e.sayfa ? e.sayfa + ' sayfa' : ''].filter(Boolean).join(' · ') || 'Hazır';
        const kap = el('div', { sinif: 'lg-ek lg-ek-' + e.durum, title: e.ad },
            el('span', { sinif: 'lg-ek-ik' }, ikon(/\.(png|jpe?g|webp|heic|gif)$/i.test(e.ad) ? 'kamera' : /^\d{4}\.\d{4,5}|^10\./.test(e.ad) ? 'kaynak' : 'dosya')),
            el('span', { sinif: 'lg-ek-yazi' }, el('b', null, sinirla(e.ad, 36)), el('small', null, yazi)),
            dugme('Kaldır', 'kapat', () => {
                if (e.iptal) e.iptal.abort();
                ekler = ekler.filter(x => x !== e);
                eklerCiz(); durumYaz();
            }, { yalnizIkon: true, sinif: 'lg-ek-x' }));
        if (e.durum === 'yukleniyor') kap.style.setProperty('--ilerleme', (e.ilerleme * 100).toFixed(1) + '%');
        return kap;
    })));
}

/* ---------------------------------------------------------------- matematik klavyesi (MathLive) */
let mathSoz = null;
function mathliveYukle() {
    if (mathSoz) return mathSoz;
    const yol = S.ilk.yol || {};
    mathSoz = import(new URL(yol.mathlive, location.href).href).then(m => {
        const MFE = m.MathfieldElement || window.MathfieldElement;
        if (MFE) {
            MFE.fontsDirectory = new URL(yol.mathlive_font + '/', location.href).href;
            MFE.soundsDirectory = null;
            try { MFE.plonkSound = null; MFE.keypressSound = null; } catch { /* eski sürüm */ }
        }
        return m;
    });
    return mathSoz;
}

export async function matematikAc() {
    if (!G.mat.hidden) { matematikKapat(); return; }
    G.mat.hidden = false;
    G.sigma.classList.add('ld-secili');
    G.mat.replaceChildren(...ayikla(el('div', { sinif: 'lg-mat-yuk', role: 'status' }, el('span', { sinif: 'lak-donen' }), 'Matematik klavyesi yükleniyor')));
    try {
        await mathliveYukle();
    } catch {
        G.mat.replaceChildren(...ayikla(el('p', { sinif: 'lg-mat-hata' }, 'Matematik klavyesi yüklenemedi. LaTeX’i doğrudan $…$ içinde yazabilirsin.')));
        return;
    }
    const alan = document.createElement('math-field');
    alan.className = 'lg-mf';
    alan.setAttribute('aria-label', 'Formül');
    alan.setAttribute('math-virtual-keyboard-policy', telefon() ? 'auto' : 'manual');
    const blok = el('label', { sinif: 'lg-mat-blok' }, el('input', { type: 'checkbox' }), el('span', null, 'Ayrı satırda'));
    const ekle = () => {
        const latex = (alan.value || '').trim();
        if (!latex) { matematikKapat(); return; }
        const ayri = blok.querySelector('input').checked;
        ekleImlece(ayri ? `\n$$${latex}$$\n` : `$${latex}$`);
        alan.value = '';
        matematikKapat();
    };
    alan.addEventListener('keydown', e => {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ekle(); }
        if (e.key === 'Escape') { e.preventDefault(); matematikKapat(); }
    });
    const klavye = dugme('Ekran klavyesi', 'klavye', () => {
        try { window.mathVirtualKeyboard.visible ? window.mathVirtualKeyboard.hide() : (alan.focus(), window.mathVirtualKeyboard.show()); } catch { /* yok */ }
    }, { yalnizIkon: true });
    G.mat.replaceChildren(...ayikla(
        el('div', { sinif: 'lg-mat-ust' }, el('b', null, 'Formül'), el('small', null, 'Yaz ya da LaTeX yapıştır; Enter ekler'), el('span', { sinif: 'lg-bosluk' }), blok, klavye,
            dugme('Kapat', 'kapat', () => matematikKapat(), { yalnizIkon: true })),
        alan,
        el('div', { sinif: 'lg-mat-alt' }, dugme('Mesaja ekle', 'ekle', ekle, { sinif: 'ld-ana ld-kucuk' }))));
    setTimeout(() => alan.focus(), 30);
}
function matematikKapat() {
    try { window.mathVirtualKeyboard && window.mathVirtualKeyboard.hide(); } catch { /* yok */ }
    G.mat.hidden = true;
    G.mat.replaceChildren();
    G.sigma.classList.remove('ld-secili');
    G.alan.focus();
}
function ekleImlece(metin) {
    const a = G.alan;
    const bas = a.selectionStart ?? a.value.length, son = a.selectionEnd ?? a.value.length;
    a.value = a.value.slice(0, bas) + metin + a.value.slice(son);
    a.selectionStart = a.selectionEnd = bas + metin.length;
    boyAyarla(); taslakKaydet(); durumYaz();
}
