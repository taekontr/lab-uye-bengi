/* Laboratuvar: sol bölme. Sohbetler projelere göre gruplu; sabitlenenler üstte; arama (yerelde anında, Enter ile GPU /ara);
 * yeni sohbet, yeni proje, proje talimatı ve notları; okunmamış sabah raporu işareti. */
import { el, ikon, dugme, bildir, yerel, menu, onayla, sor, pencere, goreliZaman, gunGrubu, sinirla, tamZaman, kareBirlestir, ayikla } from 'lab/arac';
import { S, yay, dinle, EFFORT, geceIzni } from 'lab/durum';
import { gpuGet, gpuPost, gpuPatch, gpuSil, gpuPut, bengi } from 'lab/api';
import { sohbetAc, yeniSohbet } from 'lab/sohbet';
import { satir } from 'lab/bicim';

const G = {};
let aramaSonucu = null;
let aramaZaman = null;
const kapali = new Set(yerel.al('kapali-projeler', []));

export function listeGorunumu() {
    G.kok = el('nav', { sinif: 'll', 'aria-label': 'Sohbetler' });
    const geri = el('a', { sinif: 'll-bengi', href: (S.ilk.yol && S.ilk.yol.geri) || '../panel/index.php', title: 'Bengi’ye dön', 'aria-label': 'Bengi’ye dön' },
        el('span', { sinif: 'll-bengi-isaret', 'aria-hidden': 'true' }, 'B'), ikon('geri', 'll-bengi-ok'));
    const baslik = el('div', { sinif: 'll-baslik' }, geri, el('b', null, 'Laboratuvar'),
        el('span', { sinif: 'll-bosluk' }),
        dugme('Yeni proje', 'klasor', () => projeOlustur(), { yalnizIkon: true }),
        dugme('Yeni sohbet', 'kalem', () => { yeniSohbet(null); yay('liste-kapat'); }, { yalnizIkon: true, ipucu: 'Yeni sohbet (Ctrl+Shift+O)' }));
    G.ara = el('input', { type: 'search', sinif: 'll-ara', placeholder: 'Ara', 'aria-label': 'Sohbetlerde ve dosyalarda ara', enterkeyhint: 'search' });
    G.ara.addEventListener('input', () => {
        clearTimeout(aramaZaman);
        aramaSonucu = null;
        ciz();
        if (G.ara.value.trim().length >= 3 && S.kip === 'gpu') aramaZaman = setTimeout(derinAra, 600);
    });
    G.ara.addEventListener('keydown', e => {
        if (e.key === 'Enter') { e.preventDefault(); clearTimeout(aramaZaman); derinAra(); }
        if (e.key === 'Escape') { G.ara.value = ''; aramaSonucu = null; ciz(); G.ara.blur(); }
        if (e.key === 'ArrowDown') { e.preventDefault(); const ilk = G.icerik.querySelector('.ll-oge'); if (ilk) ilk.focus(); }
    });
    const araKap = el('div', { sinif: 'll-ara-kap' }, ikon('ara'), G.ara, el('kbd', { sinif: 'll-ara-kisa' }, '/'));
    G.icerik = el('div', { sinif: 'll-icerik' });
    G.icerik.addEventListener('keydown', e => {
        if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
        const ogeler = [...G.icerik.querySelectorAll('.ll-oge')];
        const i = ogeler.indexOf(document.activeElement);
        if (i === -1) return;
        e.preventDefault();
        const h = ogeler[i + (e.key === 'ArrowDown' ? 1 : -1)];
        if (h) h.focus(); else if (e.key === 'ArrowUp') G.ara.focus();
    });
    G.alt = el('div', { sinif: 'll-alt' });
    G.kok.append(baslik, araKap, G.icerik, G.alt);
    altCiz();
    dinle('liste', () => ciz());
    dinle('aktif', () => ciz());
    dinle('canli', () => ciz());
    dinle('liste-tazele', () => yukle());
    dinle('gece', () => { ciz(); altCiz(); });
    dinle('rapor-goruldu', sid => { yerel.koy('rapor-' + sid, Date.now()); ciz(); });
    dinle('durum', () => altCiz());
    return G.kok;
}

export function aramayaOdaklan() { G.ara.focus(); G.ara.select(); }

/* ---------------------------------------------------------------- veri */
export async function yukle() {
    try {
        if (S.kip === 'gpu') {
            const [p, s] = await Promise.all([gpuGet('/projeler'), gpuGet('/sohbetler')]);
            S.projeler = p.projeler || [];
            S.sohbetler = s.sohbetler || [];
        } else {
            const j = await bengi('liste');
            S.projeler = j.projeler || [];
            S.sohbetler = j.sohbetler || [];
        }
    } catch (e) {
        bildir('Sohbet listesi alınamadı: ' + e.message, 'hata');
    }
    ciz();
}

async function derinAra() {
    const q = G.ara.value.trim();
    if (!q || S.kip !== 'gpu') return;
    G.icerik.setAttribute('aria-busy', 'true');
    try {
        const j = await gpuGet('/ara?q=' + encodeURIComponent(q));
        if (G.ara.value.trim() !== q) return;
        aramaSonucu = { q, ...j };
        ciz();
    } catch (e) { bildir(e.message, 'hata'); }
    finally { G.icerik.removeAttribute('aria-busy'); }
}

/* ---------------------------------------------------------------- çizim */
const sohbetZamani = s => (s.veri && s.veri.son_mesaj_at) || s.guncelleme || '';
const okunmamisRapor = s => S.gorevler.some(g => g.veri && g.veri.sohbet === s.kimlik && g.veri.rapor
    && !(yerel.al('rapor-' + s.kimlik, 0) >= Date.parse(g.veri.bitis || g.guncelleme || 0)));

function oge(s) {
    const v = s.veri || {};
    const aktif = s.kimlik === S.aktif;
    const calisiyor = s.calisiyor || (S.canli && S.canli.sohbet === s.kimlik) || S.yoklaniyor === s.kimlik;
    const rapor = okunmamisRapor(s);
    const b = el('a', {
        sinif: 'll-oge' + (aktif ? ' ll-aktif' : ''), href: '#s=' + s.kimlik, 'aria-current': aktif ? 'page' : null,
        title: (v.baslik || 'Yeni sohbet') + (rapor ? ' · okunmamış sabah raporu' : ''),
    },
        el('span', { sinif: 'll-oge-baslik' }, v.baslik || 'Yeni sohbet'),
        calisiyor ? el('span', { sinif: 'll-calisiyor', 'aria-label': 'yazıyor' }) : null,
        rapor ? el('span', { sinif: 'll-rapor', 'aria-label': 'okunmamış sabah raporu' }, ikon('ay')) : null,
        v.sabit ? ikon('raptiye', 'll-sabit-ik') : null,
        el('time', { sinif: 'll-zaman', datetime: sohbetZamani(s) }, goreliZaman(sohbetZamani(s))));
    b.addEventListener('click', e => {
        if (e.ctrlKey || e.metaKey || e.button === 1) return;
        e.preventDefault();
        sohbetAc(s.kimlik);
        yay('liste-kapat');
    });
    b.addEventListener('contextmenu', e => { e.preventDefault(); sohbetMenusu(b, s); });
    const m = dugme('Seçenekler', 'nokta3', e => { e.preventDefault(); e.stopPropagation(); sohbetMenusu(e.currentTarget, s); }, { yalnizIkon: true, sinif: 'll-oge-menu' });
    return el('div', { sinif: 'll-satir' }, b, m);
}

export const ciz = kareBirlestir(cizHemen, 30);
function cizHemen() {
    if (!G.icerik) return;
    const q = (G.ara.value || '').trim().toLocaleLowerCase('tr');
    const parca = [];
    if (q) {
        const yerelBulunan = S.sohbetler.filter(s => (s.veri.baslik || '').toLocaleLowerCase('tr').includes(q));
        parca.push(grup('Başlıkta', yerelBulunan.map(oge)));
        if (aramaSonucu && aramaSonucu.q === G.ara.value.trim()) {
            const ek = (aramaSonucu.sohbetler || []).filter(s => !yerelBulunan.some(y => y.kimlik === (s.kimlik || s.sohbet)));
            if (ek.length) parca.push(grup('İçerikte', ek.map(x => {
                const s = S.sohbetler.find(y => y.kimlik === (x.kimlik || x.sohbet)) || x;
                const o = oge(s);
                if (x.parca || x.metin) o.appendChild(el('p', { sinif: 'll-parca' }, sinirla(x.parca || x.metin, 140)));
                return o;
            })));
            const pr = aramaSonucu.parcalar || [];
            if (pr.length) parca.push(grup('Dosyalarda', pr.map(p => {
                const b = el('button', { type: 'button', sinif: 'll-oge ll-dosya-sonuc' },
                    el('span', { sinif: 'll-oge-baslik' }, ikon('dosya'), sinirla(p.ad || 'Dosya', 40), p.sayfa ? el('small', null, ' s. ' + p.sayfa) : null));
                b.addEventListener('click', () => { yay('kaynak-ac', p); yay('liste-kapat'); });
                return el('div', { sinif: 'll-satir' }, b, el('p', { sinif: 'll-parca' }, sinirla(p.metin, 160)));
            })));
            if (!ek.length && !pr.length && !yerelBulunan.length) parca.push(el('p', { sinif: 'll-bos' }, 'Hiçbir şey bulunamadı.'));
        } else if (S.kip === 'gpu') {
            parca.push(el('p', { sinif: 'll-ipucu' }, q.length < 3 ? 'İçerikte aramak için en az üç harf yaz.' : 'İçerikte aranıyor…'));
        }
        G.icerik.replaceChildren(...ayikla(...parca));
        return;
    }
    const sohbetler = [...S.sohbetler].sort((a, b) => sohbetZamani(b).localeCompare(sohbetZamani(a)));
    const sabit = sohbetler.filter(s => s.veri.sabit);
    if (sabit.length) parca.push(grup('Sabitlenenler', sabit.map(oge)));
    const projeler = [...S.projeler].sort((a, b) => (b.veri.sabit ? 1 : 0) - (a.veri.sabit ? 1 : 0) || (a.veri.ad || '').localeCompare(b.veri.ad || '', 'tr'));
    projeler.forEach(p => {
        const icindekiler = sohbetler.filter(s => !s.veri.sabit && (s.ust === p.kimlik || s.veri.proje === p.kimlik));
        parca.push(projeGrubu(p, icindekiler));
    });
    const kimsesiz = sohbetler.filter(s => !s.veri.sabit && !S.projeler.some(p => p.kimlik === (s.ust || s.veri.proje)));
    const gunler = new Map();
    kimsesiz.forEach(s => { const g = gunGrubu(sohbetZamani(s)); if (!gunler.has(g)) gunler.set(g, []); gunler.get(g).push(s); });
    for (const [ad, liste] of gunler) parca.push(grup(ad, liste.map(oge)));
    if (!S.sohbetler.length && !S.projeler.length) {
        parca.push(el('div', { sinif: 'll-bos' }, el('p', null, 'Henüz sohbet yok.'),
            el('p', null, 'Bir proje açarsan talimatlarını ve notlarını bütün sohbetleri görür.')));
    }
    G.icerik.replaceChildren(...ayikla(...parca));
}

function grup(baslik, ogeler) {
    return el('section', { sinif: 'll-grup' }, el('h3', null, baslik), ...ogeler);
}

function projeGrubu(p, sohbetler) {
    const kapalimi = kapali.has(p.kimlik);
    const renk = p.veri.renk || '#8fb3a0';
    const bas = el('div', { sinif: 'll-proje-bas' });
    const ac = el('button', { type: 'button', sinif: 'll-proje', 'aria-expanded': String(!kapalimi) },
        ikon(kapalimi ? 'ileri' : 'asagi', 'll-proje-ok'),
        el('span', { sinif: 'll-proje-renk', stil: { background: renk } }),
        el('span', { sinif: 'll-proje-ad' }, p.veri.ad || 'Proje'),
        p.veri.sabit ? ikon('raptiye', 'll-sabit-ik') : null,
        el('span', { sinif: 'll-proje-say' }, String(sohbetler.length)));
    ac.addEventListener('click', () => {
        if (kapali.has(p.kimlik)) kapali.delete(p.kimlik); else kapali.add(p.kimlik);
        yerel.koy('kapali-projeler', [...kapali]);
        ciz();
    });
    bas.append(ac,
        dugme('Bu projede yeni sohbet', 'ekle', () => { yeniSohbet(p.kimlik); yay('liste-kapat'); }, { yalnizIkon: true, sinif: 'll-proje-d' }),
        dugme('Proje seçenekleri', 'nokta3', e => projeMenusu(e.currentTarget, p), { yalnizIkon: true, sinif: 'll-proje-d' }));
    const kap = el('section', { sinif: 'll-grup ll-proje-grup', style: `--proje:${renk}` }, bas);
    if (!kapalimi) {
        if (sohbetler.length) sohbetler.forEach(s => kap.appendChild(oge(s)));
        else kap.appendChild(el('p', { sinif: 'll-ipucu ll-girinti' }, 'Bu projede sohbet yok.'));
    }
    return kap;
}

/* ---------------------------------------------------------------- alt çubuk */
function altCiz() {
    if (!G.alt) return;
    const ben = S.ben || {};
    const avatar = ben.avatar ? el('img', { src: ben.avatar, alt: '', sinif: 'll-avatar', loading: 'lazy', referrerpolicy: 'no-referrer' })
        : el('span', { sinif: 'll-avatar ll-avatar-harf', 'aria-hidden': 'true' }, (ben.ad || '?').slice(0, 1).toLocaleUpperCase('tr'));
    const rolAd = { oncelikli: 'Öncelikli', yonetici: 'Yönetici', sinirsiz: 'Sınırsız', uye: 'Üye' }[S.rol] || '';
    const d = [];
    if (geceIzni()) d.push(dugme('Uzun görevler', 'ay', () => yay('gece-ac'), { yalnizIkon: true, ipucu: 'Uzun görevler (gece modu)' }));
    d.push(dugme('Fiziksel sabitler', 'sabit', () => yay('sabitler-ac'), { yalnizIkon: true, ipucu: 'Fiziksel sabitler (CODATA)' }));
    d.push(dugme('Dosyalar', 'klasor', () => yay('dosyalar-ac'), { yalnizIkon: true }));
    d.push(dugme('Daha fazla', 'nokta3', e => menu(e.currentTarget, [
        { metin: 'Komutlar', ikon: 'klavye', kisa: 'Ctrl K', fn: () => yay('palet-ac') },
        { metin: 'Bütün sohbetleri dışa aktar', ikon: 'indir', fn: () => yay('disa-aktar', null), kapali: S.kip !== 'gpu' },
        { metin: 'Klavye kısayolları', ikon: 'klavye', kisa: '?', fn: () => yay('kisayollar-ac') },
        '-',
        { metin: 'Bengi’ye dön', ikon: 'geri', fn: () => { location.href = (S.ilk.yol && S.ilk.yol.geri) || '../panel/index.php'; } },
    ]), { yalnizIkon: true }));
    G.alt.replaceChildren(...ayikla(el('div', { sinif: 'll-ben' }, avatar, el('span', null, el('b', null, sinirla(ben.ad || ben.kullanici || '', 24)), el('small', null, rolAd))), el('div', { sinif: 'll-alt-d' }, d)));
}

/* ---------------------------------------------------------------- sohbet menüsü */
function sohbetMenusu(capa, s) {
    const gpu = S.kip === 'gpu';
    menu(capa, [
        { metin: 'Yeniden adlandır', ikon: 'kalem', kapali: !gpu, fn: async () => {
            const ad = await sor('Sohbeti yeniden adlandır', { deger: s.veri.baslik || '' });
            if (ad == null || !ad.trim()) return;
            await guncelle(s, { baslik: ad.trim().slice(0, 200) });
        } },
        { metin: s.veri.sabit ? 'Sabitlemeyi kaldır' : 'Sabitle', ikon: 'raptiye', kapali: !gpu, fn: () => guncelle(s, { sabit: !s.veri.sabit }) },
        { metin: 'Projeye taşı', ikon: 'klasor', kapali: !gpu, fn: () => projeyeTasi(s) },
        { metin: 'Dışa aktar', ikon: 'indir', kapali: !gpu, fn: () => yay('disa-aktar', s.ust || null) },
        '-',
        { metin: 'Sil', ikon: 'sil', tehlike: true, kapali: !gpu, fn: async () => {
            if (!await onayla(`“${sinirla(s.veri.baslik || 'Yeni sohbet', 60)}” silinsin mi? Mesajları ve Tuval öğeleri de gider.`, { evet: 'Sil', tehlike: true })) return;
            try {
                await gpuSil('/sohbetler/' + encodeURIComponent(s.kimlik));
                S.sohbetler = S.sohbetler.filter(x => x.kimlik !== s.kimlik);
                ciz();
                yay('sohbet-silindi', s.kimlik);
            } catch (e) { bildir(e.message, 'hata'); }
        } },
    ]);
}

async function guncelle(s, alanlar) {
    try {
        const j = await gpuPatch('/sohbetler/' + encodeURIComponent(s.kimlik), alanlar);
        const i = S.sohbetler.findIndex(x => x.kimlik === s.kimlik);
        if (i >= 0) S.sohbetler[i] = Object.assign({}, j.sohbet, { calisiyor: S.sohbetler[i].calisiyor });
        if (S.sohbet && S.sohbet.kimlik === s.kimlik) S.sohbet = j.sohbet;
        ciz();
        yay('baslik', j.sohbet);
    } catch (e) { bildir(e.message, 'hata'); }
}

function projeyeTasi(s) {
    const sec = el('select', { sinif: 'lg' }, el('option', { value: '' }, 'Projesiz'),
        ...S.projeler.map(p => el('option', { value: p.kimlik, selected: (s.ust || s.veri.proje) === p.kimlik || null }, p.veri.ad)));
    pencere({
        baslik: 'Projeye taşı', icerik: el('label', { sinif: 'lg-etiket' }, el('span', null, 'Proje'), sec),
        dugmeler: [{ metin: 'Vazgeç' }, { metin: 'Taşı', ana: true, fn: () => guncelle(s, { proje: sec.value || null }) }],
    });
}

/* ---------------------------------------------------------------- projeler */
const RENKLER = ['#8fb3a0', '#c9a96e', '#8aa4c8', '#c48b8b', '#a99ac9', '#7fb8b8', '#c2b280', '#9aa3ad'];

export async function projeOlustur() {
    if (S.kip !== 'gpu') return bildir('Proje açmak için laboratuvar modelinin açık olması gerekiyor.', 'uyari');
    const ad = await sor('Yeni proje', { etiket: 'Proje adı', yer: 'Örn. Kuantum kaos, tez bölüm 2', evet: 'Oluştur' });
    if (!ad || !ad.trim()) return;
    try {
        const j = await gpuPost('/projeler', { ad: ad.trim(), talimat: '', renk: RENKLER[S.projeler.length % RENKLER.length] });
        S.projeler.push(j.proje);
        ciz();
        projeAyarlari(j.proje);
    } catch (e) { bildir(e.message, 'hata'); }
}

function projeMenusu(capa, p) {
    menu(capa, [
        { metin: 'Talimat, notlar ve ayarlar', ikon: 'ayar', fn: () => projeAyarlari(p) },
        { metin: 'Sonuç defteri', ikon: 'tamam', fn: () => sonucDefteri(p) },
        { metin: p.veri.sabit ? 'Sabitlemeyi kaldır' : 'Üste sabitle', ikon: 'raptiye', fn: () => projeGuncelle(p, { sabit: !p.veri.sabit }) },
        { metin: 'Projeyi dışa aktar', ikon: 'indir', fn: () => yay('disa-aktar', p.kimlik) },
        '-',
        { metin: 'Projeyi sil', ikon: 'sil', tehlike: true, fn: async () => {
            if (!await onayla(`“${p.veri.ad}” projesi silinsin mi? İçindeki sohbetler projesiz kalır ya da silinir; notlar gider.`, { evet: 'Sil', tehlike: true })) return;
            try {
                await gpuSil('/projeler/' + encodeURIComponent(p.kimlik));
                S.projeler = S.projeler.filter(x => x.kimlik !== p.kimlik);
                yukle();
            } catch (e) { bildir(e.message, 'hata'); }
        } },
    ].map(o => (o === '-' || S.kip === 'gpu') ? o : Object.assign(o, { kapali: true })));
}

async function projeGuncelle(p, alanlar) {
    try {
        const j = await gpuPatch('/projeler/' + encodeURIComponent(p.kimlik), alanlar);
        const i = S.projeler.findIndex(x => x.kimlik === p.kimlik);
        if (i >= 0) S.projeler[i] = j.proje;
        ciz();
        return j.proje;
    } catch (e) { bildir(e.message, 'hata'); return null; }
}

export async function projeAyarlari(p) {
    const ad = el('input', { sinif: 'lg', type: 'text', value: p.veri.ad || '', maxlength: 200 });
    const talimat = el('textarea', { sinif: 'lg lg-uzun', rows: 7, placeholder: 'Bu projedeki her sohbette geçerli talimat. Örn. “Birimler SI, açıklamalar Türkçe, türetmeleri adım adım yaz.”' });
    talimat.value = p.veri.talimat || '';
    const notlar = el('textarea', { sinif: 'lg lg-uzun lg-mono', rows: 10, placeholder: 'Proje notları: tanımlar, kabuller, açık sorular. Model okur ve not_yaz ile ekleyebilir.' });
    notlar.value = 'Yükleniyor…';
    notlar.disabled = true;
    const renk = el('div', { sinif: 'lp-renkler', role: 'radiogroup', 'aria-label': 'Renk' });
    let secRenk = p.veri.renk || RENKLER[0];
    RENKLER.forEach(r => {
        const b = el('button', { type: 'button', sinif: 'lp-renk', role: 'radio', 'aria-checked': String(r === secRenk), 'aria-label': r, stil: { background: r } });
        b.addEventListener('click', () => { secRenk = r; renk.querySelectorAll('.lp-renk').forEach(x => x.setAttribute('aria-checked', String(x === b))); });
        renk.appendChild(b);
    });
    const effort = el('select', { sinif: 'lg' }, ...EFFORT.map(e => el('option', { value: e.ad, selected: (yerel.al('effort-proje-' + p.kimlik, 'normal') === e.ad) || null }, e.etiket + ' · ' + e.aciklama)));
    const icerik = el('div', { sinif: 'lp-form' },
        el('label', { sinif: 'lg-etiket' }, el('span', null, 'Ad'), ad),
        el('div', { sinif: 'lg-etiket' }, el('span', null, 'Renk'), renk),
        el('label', { sinif: 'lg-etiket' }, el('span', null, 'Varsayılan düşünme düzeyi'), effort),
        el('label', { sinif: 'lg-etiket' }, el('span', null, 'Talimat'), talimat),
        el('label', { sinif: 'lg-etiket' }, el('span', null, 'Notlar'), notlar));
    pencere({
        baslik: 'Proje: ' + (p.veri.ad || ''), icerik, genis: true,
        dugmeler: [{ metin: 'Vazgeç' }, { metin: 'Kaydet', ana: true, fn: async () => {
            yerel.koy('effort-proje-' + p.kimlik, effort.value);
            const yeni = await projeGuncelle(p, { ad: ad.value.trim() || p.veri.ad, talimat: talimat.value, renk: secRenk });
            if (!yeni) return false;
            if (!notlar.disabled) {
                try { await gpuPut(`/projeler/${encodeURIComponent(p.kimlik)}/notlar`, { metin: notlar.value }); }
                catch (e) { bildir('Notlar kaydedilemedi: ' + e.message, 'hata'); return false; }
            }
            bildir('Proje kaydedildi.', 'tamam');
        } }],
    });
    try {
        const j = await gpuGet(`/projeler/${encodeURIComponent(p.kimlik)}/notlar`);
        notlar.value = j.metin || '';
        notlar.disabled = false;
    } catch (e) { notlar.value = ''; notlar.placeholder = 'Notlar alınamadı: ' + e.message; }
}

async function sonucDefteri(p) {
    const kap = el('div', { sinif: 'lsd' }, el('p', { sinif: 'll-ipucu' }, 'Yükleniyor…'));
    pencere({ baslik: 'Sonuç defteri: ' + (p.veri.ad || ''), icerik: kap, genis: true });
    try {
        const j = await gpuGet(`/projeler/${encodeURIComponent(p.kimlik)}/sonuclar`);
        const liste = j.sonuclar || [];
        if (!liste.length) { kap.replaceChildren(...ayikla(el('p', { sinif: 'll-ipucu' }, 'Bu projede henüz kayıtlı sonuç yok. Model hesapladığı ya da ispatladığı sonuçları buraya yazar.'))); return; }
        kap.replaceChildren(...ayikla(...liste.map(s => {
            const v = s.veri || {};
            const b = el('article', { sinif: 'lsd-oge' },
                el('header', null, el('b', null, v.baslik || 'Sonuç'), el('span', { sinif: 'lr lr-' + (v.rozet || 'dogrulanmadi') }, { hesaplandi: 'Hesaplandı', ispatlandi: 'İspatlandı', dogrulanmadi: 'Doğrulanmadı' }[v.rozet] || v.rozet || ''),
                    el('time', null, tamZaman(s.guncelleme))),
                satir(v.ifade && /\$/.test(v.ifade) ? v.ifade : (v.ifade ? '$' + v.ifade + '$' : ''), 'div'),
                v.kanit ? el('small', null, sinirla(v.kanit, 400)) : null);
            if (v.sohbet) b.appendChild(dugme('Sohbete git', 'sohbet', () => { sohbetAc(v.sohbet); document.querySelector('.lp-perde .lp-x')?.click(); }, { sinif: 'ld-kucuk' }));
            return b;
        })));
    } catch (e) { kap.replaceChildren(...ayikla(el('p', { sinif: 'll-hata' }, e.message))); }
}
