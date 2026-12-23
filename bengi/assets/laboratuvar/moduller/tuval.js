/* Laboratuvar: Tuval (sağ bölme; telefonda alttan açılan sayfa). Sekmeler: Defter, Grafik, 3D, Belge, İspat, Kaynaklar.
 * Her öğede sürümler ve dışa aktarma. Defter hücreleri elle düzenlenip çalıştırılır (POST /tuval/{id}/calistir, SSE).
 * Biçimler: laboratuvar/sunucu/ajan/lab/tuval.py başı; CAD: docs/LABORATUVAR.md > CAD ve mühendislik. */
import { el, ikon, dugme, bildir, yerel, menu, sinirla, tamZaman, indirBlob, ansiTemizle, kopyala, onayla, azHareket, ayikla } from 'lab/arac';
import { S, yay, dinle, telefon } from 'lab/durum';
import { gpuGet, gpuPut, gpuPost, gpuBlob, sse, gpuKok } from 'lab/api';
import { ciz as mdCiz, satir } from 'lab/bicim';

const SEKMELER = [
    { ad: 'defter', etiket: 'Defter', ikon: 'defter', turler: ['defter', 'kod'] },
    { ad: 'grafik', etiket: 'Grafik', ikon: 'grafik', turler: ['grafik'] },
    { ad: 'uc', etiket: '3D', ikon: 'kup', turler: ['sahne', 'cad'] },
    { ad: 'belge', etiket: 'Belge', ikon: 'belge', turler: ['belge'] },
    { ad: 'ispat', etiket: 'İspat', ikon: 'ispat', turler: ['ispat'] },
    { ad: 'kaynak', etiket: 'Kaynaklar', ikon: 'kaynak', turler: [] },
];
const BICIMLER = {
    defter: [['ipynb', 'Jupyter defteri (.ipynb)'], ['py', 'Python (.py)'], ['md', 'Markdown (.md)'], ['tex', 'LaTeX (.tex)'], ['pdf', 'PDF']],
    kod: [['', 'Kaynak dosya'], ['md', 'Markdown (.md)']],
    grafik: [['png', 'Görsel (.png)'], ['svg', 'SVG'], ['json', 'Plotly JSON'], ['html', 'Etkileşimli sayfa (.html)']],
    sahne: [['html', 'Tek başına sayfa (.html)'], ['json', 'Sahne verisi (.json)']],
    belge: [['md', 'Markdown (.md)'], ['tex', 'LaTeX (.tex)'], ['pdf', 'PDF'], ['html', 'Sayfa (.html)']],
    ispat: [['lean', 'Lean (.lean)'], ['md', 'Markdown (.md)']],
};
const sekmeBul = tur => SEKMELER.find(s => s.turler.includes(tur)) || SEKMELER[0];

const T = {
    acik: yerel.al('tuval-acik', false),
    sekme: yerel.al('tuval-sekme', 'defter'),
    secili: {},              // sekme → öğe kimliği
    surum: null,             // gösterilen eski sürüm {kimlik, surum, oge}
    vurgu: null,             // vurgulanan kaynak parçası
    cad: null,               // açık CAD görüntüleyici
};
const G = {};

export function tuvalGorunumu() {
    G.kok = el('aside', { sinif: 'lt', 'aria-label': 'Tuval', id: 'lab-tuval' });
    G.tutamac = el('div', { sinif: 'lt-tutamac', role: 'separator', 'aria-orientation': 'vertical', 'aria-label': 'Tuval genişliği', tabindex: '0' });
    G.sayfaTut = el('div', { sinif: 'lt-sayfa-tut', 'aria-hidden': 'true' }, el('span'));
    G.sekmeler = el('div', { sinif: 'lt-sekmeler', role: 'tablist', 'aria-label': 'Tuval sekmeleri' });
    G.kapat = dugme('Tuval’i kapat', 'kapat', () => tuvalKapat(), { yalnizIkon: true, sinif: 'lt-kapat' });
    G.cubuk = el('div', { sinif: 'lt-cubuk' });
    G.govde = el('div', { sinif: 'lt-govde', role: 'tabpanel', tabindex: '-1' });
    G.kok.append(G.tutamac, G.sayfaTut, el('div', { sinif: 'lt-ust' }, G.sekmeler, G.kapat), G.cubuk, G.govde);
    genislikAyari();
    sayfaSurukle();
    dinle('tuval-liste', () => { if (T.cad && !S.tuval.some(t => t.kimlik === T.cad.kimlik)) cadKapat(); ciz(); });
    dinle('tuval-yeni', oge => yeniOge(oge));
    dinle('tuval-ac', id => ac(id));
    dinle('kaynak-ac', p => { T.vurgu = p; T.sekme = 'kaynak'; tuvalAc(); ciz(); });
    dinle('kaynak-guncel', () => { if (T.sekme === 'kaynak') ciz(); });
    dinle('kip', () => ciz());
    ciz();
    return G.kok;
}

/* ---------------------------------------------------------------- aç / kapat, genişlik */
export function tuvalAcikMi() { return T.acik; }
export function tuvalAc() {
    T.acik = true; yerel.koy('tuval-acik', true);
    document.getElementById('lab').classList.add('lab-tuval-acik');
    yay('tuval-durum', true);
    if (telefon()) document.documentElement.classList.add('lab-sayfa-acik');
    ciz();
}
export function tuvalKapat() {
    T.acik = false; yerel.koy('tuval-acik', false);
    document.getElementById('lab').classList.remove('lab-tuval-acik');
    document.documentElement.classList.remove('lab-sayfa-acik');
    yay('tuval-durum', false);
    cadKapat();
}
export function tuvalDegistir() { T.acik ? tuvalKapat() : tuvalAc(); }

function genislikAyari() {
    const uygula = g => document.documentElement.style.setProperty('--tuval-gen', Math.round(g) + 'px');
    let gen = yerel.al('tuval-gen', Math.max(420, Math.round(innerWidth * 0.42)));
    uygula(gen);
    const sinirla_ = g => Math.max(340, Math.min(innerWidth - 560, g));
    G.tutamac.addEventListener('pointerdown', e => {
        e.preventDefault();
        G.tutamac.setPointerCapture(e.pointerId);
        document.body.classList.add('lab-suruklen');
        const bas = e.clientX, ilk = gen;
        const hareket = m => { gen = sinirla_(ilk + (bas - m.clientX)); uygula(gen); };
        const bit = () => {
            G.tutamac.removeEventListener('pointermove', hareket);
            document.body.classList.remove('lab-suruklen');
            yerel.koy('tuval-gen', gen);
            window.dispatchEvent(new Event('resize'));
        };
        G.tutamac.addEventListener('pointermove', hareket);
        G.tutamac.addEventListener('pointerup', bit, { once: true });
        G.tutamac.addEventListener('pointercancel', bit, { once: true });
    });
    G.tutamac.addEventListener('keydown', e => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
        e.preventDefault();
        gen = sinirla_(gen + (e.key === 'ArrowLeft' ? 40 : -40));
        uygula(gen); yerel.koy('tuval-gen', gen);
    });
    G.tutamac.addEventListener('dblclick', () => { gen = Math.round(innerWidth * 0.42); uygula(gen); yerel.koy('tuval-gen', gen); });
}

/* Telefonda alttan sayfa: tutamaçtan aşağı çekince kapanır. */
function sayfaSurukle() {
    let bas = null, fark = 0;
    G.sayfaTut.addEventListener('pointerdown', e => { bas = e.clientY; fark = 0; G.sayfaTut.setPointerCapture(e.pointerId); G.kok.classList.add('lt-cekiliyor'); });
    G.sayfaTut.addEventListener('pointermove', e => {
        if (bas == null) return;
        fark = Math.max(0, e.clientY - bas);
        G.kok.style.transform = `translateY(${fark}px)`;
    });
    const bit = () => {
        if (bas == null) return;
        bas = null;
        G.kok.classList.remove('lt-cekiliyor');
        G.kok.style.transform = '';
        if (fark > 120) tuvalKapat();
    };
    G.sayfaTut.addEventListener('pointerup', bit);
    G.sayfaTut.addEventListener('pointercancel', bit);
    G.sayfaTut.addEventListener('click', () => { if (fark < 5) tuvalKapat(); });
}

/* ---------------------------------------------------------------- öğeler */
function ogeler(sekme) {
    const s = SEKMELER.find(x => x.ad === sekme);
    return S.tuval.filter(t => s.turler.includes(t.veri.tur)).sort((a, b) => String(b.guncelleme).localeCompare(String(a.guncelleme)));
}
function kaynaklar() {
    const liste = [];
    S.mesajlar.forEach(m => (m.veri.kaynaklar || []).forEach(p => liste.push(p)));
    if (S.canli && S.canli.canli) (S.canli.canli.kaynaklar || []).forEach(p => liste.push(p));
    const gor = new Set();
    return liste.filter(p => { const a = (p.dosya || p.ad) + '|' + p.sayfa + '|' + p.denklem + '|' + (p.metin || '').slice(0, 40); if (gor.has(a)) return false; gor.add(a); return true; });
}

function yeniOge(oge) {
    const sek = sekmeBul(oge.veri.tur);
    T.secili[sek.ad] = oge.kimlik;
    T.surum = null;
    if (!T.acik) {
        if (!telefon()) { T.sekme = sek.ad; tuvalAc(); return; }
        yay('tuval-pill', oge);
        return;
    }
    if (T.sekme === sek.ad || !document.hasFocus()) { T.sekme = sek.ad; }
    if (T.cad && T.cad.kimlik === oge.kimlik) { T.cad.guncelle(oge); }
    ciz();
}

export function ac(id) {
    const oge = S.tuval.find(t => t.kimlik === id);
    if (!oge) {
        gpuGet('/tuval/' + encodeURIComponent(id)).then(j => { S.tuval.push(j.oge); ac(id); }).catch(e => bildir(e.message, 'hata'));
        return;
    }
    const sek = sekmeBul(oge.veri.tur);
    T.sekme = sek.ad; T.secili[sek.ad] = id; T.surum = null;
    yerel.koy('tuval-sekme', T.sekme);
    if (!T.acik) tuvalAc(); else ciz();
}

/* ---------------------------------------------------------------- çizim */
function ciz() {
    if (!G.kok) return;
    const sayilar = Object.fromEntries(SEKMELER.map(s => [s.ad, s.ad === 'kaynak' ? kaynaklar().length : ogeler(s.ad).length]));
    G.sekmeler.replaceChildren(...ayikla(...SEKMELER.map(s => {
        const b = el('button', {
            type: 'button', role: 'tab', sinif: 'lt-sekme' + (sayilar[s.ad] ? '' : ' lt-sekme-bos'), id: 'lt-sekme-' + s.ad,
            'aria-selected': String(T.sekme === s.ad), tabindex: T.sekme === s.ad ? '0' : '-1',
        }, ikon(s.ikon), el('span', null, s.etiket), sayilar[s.ad] ? el('small', null, String(sayilar[s.ad])) : null);
        b.addEventListener('click', () => { T.sekme = s.ad; T.surum = null; yerel.koy('tuval-sekme', s.ad); ciz(); });
        b.addEventListener('keydown', e => {
            const i = SEKMELER.findIndex(x => x.ad === T.sekme);
            if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                e.preventDefault();
                const h = SEKMELER[(i + (e.key === 'ArrowRight' ? 1 : SEKMELER.length - 1)) % SEKMELER.length];
                T.sekme = h.ad; T.surum = null; ciz();
                G.sekmeler.querySelector('#lt-sekme-' + h.ad).focus();
            }
        });
        return b;
    })));
    G.govde.setAttribute('aria-labelledby', 'lt-sekme-' + T.sekme);
    if (!T.acik) return;
    if (T.sekme === 'kaynak') { cadKapat(); G.gosterilen = null; G.cubuk.replaceChildren(); G.cubuk.hidden = true; kaynakCiz(); return; }
    const liste = ogeler(T.sekme);
    if (!liste.length) {
        cadKapat();
        G.gosterilen = null;
        G.cubuk.hidden = true;
        const s = SEKMELER.find(x => x.ad === T.sekme);
        const ipucu = {
            defter: 'Model Python çalıştırdığında hücreler burada birikir; düzenleyip yeniden çalıştırabilirsin.',
            grafik: 'Çizilen grafikler burada yakınlaştırılıp döndürülebilir.',
            uc: 'Sahne, molekül ve CAD modelleri burada açılır. Parçaları seçip ölçebilir, eklemleri oynatabilirsin.',
            belge: 'Uzun yazılar, raporlar ve LaTeX belgeleri burada durur.',
            ispat: 'Lean ispatları burada; hedefler ve hatalar yanında görünür.',
        }[T.sekme];
        G.govde.replaceChildren(...ayikla(el('div', { sinif: 'lt-bos' }, ikon(s.ikon), el('p', null, S.aktif ? 'Bu sohbette henüz ' + s.etiket.toLocaleLowerCase('tr') + ' yok.' : 'Bir sohbet aç.'), el('small', null, ipucu))));
        return;
    }
    let id = T.secili[T.sekme];
    if (!liste.some(t => t.kimlik === id)) id = T.secili[T.sekme] = liste[0].kimlik;
    const oge = T.surum && T.surum.kimlik === id ? T.surum.oge : liste.find(t => t.kimlik === id);
    cubukCiz(liste, liste.find(t => t.kimlik === id), oge);
    if (oge.veri.tur !== 'cad') cadKapat();
    ogeCiz(oge, !!(T.surum && T.surum.kimlik === id));
}

function cubukCiz(liste, guncel, gosterilen) {
    G.cubuk.hidden = false;
    const v = guncel.veri;
    const parca = [];
    if (liste.length > 1) {
        const sec = el('select', { sinif: 'lt-sec', 'aria-label': 'Öğe' }, ...liste.map(t => el('option', { value: t.kimlik, selected: t.kimlik === guncel.kimlik || null }, (t.veri.ad || turAd(t.veri.tur)) + (t.veri.tur === 'kod' ? ' (' + (t.veri.dil || 'kod') + ')' : ''))));
        sec.addEventListener('change', () => { T.secili[T.sekme] = sec.value; T.surum = null; ciz(); });
        parca.push(sec);
    } else {
        parca.push(el('b', { sinif: 'lt-ad', title: v.ad || '' }, sinirla(v.ad || turAd(v.tur), 60)));
    }
    const surumler = (v.surumler || []).map(s => s.surum).filter(n => n != null);
    if (!surumler.includes(v.surum)) surumler.push(v.surum);
    surumler.sort((a, b) => b - a);
    if (surumler.length > 1) {
        const gs = gosterilen.veri.surum;
        const ss = el('select', { sinif: 'lt-surum', 'aria-label': 'Sürüm' }, ...surumler.map(n => el('option', { value: n, selected: n === gs || null }, 'v' + n + (n === v.surum ? ' (son)' : ''))));
        ss.addEventListener('change', () => surumGoster(guncel, +ss.value));
        parca.push(ss);
    } else if (v.surum) parca.push(el('span', { sinif: 'lt-rozet' }, 'v' + v.surum));
    parca.push(el('span', { sinif: 'lt-bosluk' }));
    parca.push(el('time', { sinif: 'lt-zaman', title: tamZaman(gosterilen.guncelleme) }, tamZaman(gosterilen.guncelleme)));
    parca.push(dugme('Dışa aktar', 'indir', e => disaAktarMenusu(e.currentTarget, gosterilen), { yalnizIkon: true }));
    G.cubuk.replaceChildren(...ayikla(...parca));
}

const turAd = t => ({ defter: 'Defter', kod: 'Kod', grafik: 'Grafik', sahne: 'Sahne', cad: 'CAD modeli', belge: 'Belge', ispat: 'İspat' })[t] || 'Öğe';

async function surumGoster(guncel, n) {
    if (n === guncel.veri.surum) { T.surum = null; ciz(); return; }
    try {
        const j = await gpuGet(`/tuval/${encodeURIComponent(guncel.kimlik)}?surum=${n}`);
        T.surum = { kimlik: guncel.kimlik, surum: n, oge: j.oge };
        ciz();
    } catch (e) { bildir(e.message, 'hata'); }
}

function disaAktarMenusu(capa, oge) {
    const v = oge.veri;
    if (v.tur === 'cad') { yay('cad-indir', capa); return; }
    const bicimler = (BICIMLER[v.tur] || [['', 'Dosya']]).filter(([b]) => {
        if (v.tur === 'grafik') {
            const svg = (v.meta || {}).bicim === 'svg';
            if (b === 'svg') return svg;
            if (b === 'json' || b === 'html') return !svg || b === 'html';
            if (b === 'png') return !!(v.meta || {}).png;
        }
        if (v.tur === 'kod' && b === 'py') return /^(python|py)?$/i.test(v.dil || '');
        return true;
    });
    menu(capa, [
        ...bicimler.map(([b, ad]) => ({ metin: ad, ikon: 'indir', fn: () => indir(oge, b) })),
        '-',
        { metin: 'İçeriği kopyala', ikon: 'kopyala', fn: () => kopyala(String(v.icerik || '')) },
    ]);
}

async function indir(oge, bicim) {
    if (S.kip !== 'gpu') return bildir('Dışa aktarma laboratuvar modeli açıkken çalışır.', 'uyari');
    try {
        const q = new URLSearchParams();
        if (bicim) q.set('bicim', bicim);
        if (T.surum && T.surum.kimlik === oge.kimlik) q.set('surum', T.surum.surum);
        const { blob, ad } = await gpuBlob(`/tuval/${encodeURIComponent(oge.kimlik)}/indir?${q}`);
        indirBlob(blob, ad || ((oge.veri.ad || 'tuval') + (bicim ? '.' + bicim : '')));
    } catch (e) { bildir(e.message, 'hata'); }
}

function ogeCiz(oge, eskiSurum) {
    const v = oge.veri;
    const anahtar = [oge.kimlik, v.surum, oge.guncelleme, eskiSurum, S.kip].join('|');
    if (G.gosterilen === anahtar && G.govde.firstChild) return;
    /* elle düzenlenmiş, kaydedilmemiş hücre varken yeni sürüm gelirse üstüne yazma: sor */
    if (G.gosterilenKimlik === oge.kimlik && G.govde.querySelector('.ldh-kirli, .lbe-alan')) {
        if (!G.govde.querySelector('.lt-yeni-surum')) {
            G.govde.prepend(el('div', { sinif: 'lt-eski lt-yeni-surum' }, ikon('bilgi'), el('span', null, 'Bu öğenin yeni bir sürümü geldi. Kaydedilmemiş değişikliklerin var.'),
                dugme('Yeni sürümü göster', 'yenile', () => { G.gosterilen = null; G.govde.replaceChildren(); ciz(); }, { sinif: 'ld-kucuk' })));
        }
        return;
    }
    G.gosterilen = anahtar;
    G.gosterilenKimlik = oge.kimlik;
    const ust = [];
    if (eskiSurum) {
        ust.push(el('div', { sinif: 'lt-eski' }, ikon('saat'), el('span', null, `v${v.surum} gösteriliyor (eski sürüm).`),
            dugme('Bunu geri yükle', 'yenile', async () => {
                if (!await onayla('Bu sürüm yeni bir sürüm olarak kaydedilsin mi? Önceki sürümler silinmez.', { evet: 'Geri yükle' })) return;
                try { const j = await gpuPut('/tuval/' + encodeURIComponent(oge.kimlik), { icerik: String(v.icerik || '') }); yerlestir(j.oge); T.surum = null; zorlaCiz(); bildir('Geri yüklendi.', 'tamam'); }
                catch (e) { bildir(e.message, 'hata'); }
            }, { sinif: 'ld-kucuk' }),
            dugme('Son sürüme dön', null, () => { T.surum = null; ciz(); }, { sinif: 'ld-kucuk' })));
    }
    let icerik;
    try {
        if (v.tur === 'defter' || v.tur === 'kod') icerik = defterCiz(oge, eskiSurum);
        else if (v.tur === 'grafik') icerik = grafikCiz(oge);
        else if (v.tur === 'sahne') icerik = sahneCiz(oge);
        else if (v.tur === 'cad') icerik = cadCiz(oge);
        else if (v.tur === 'belge') icerik = belgeCiz(oge, eskiSurum);
        else if (v.tur === 'ispat') icerik = ispatCiz(oge);
        else icerik = el('pre', { sinif: 'lt-ham' }, String(v.icerik || ''));
    } catch (e) {
        icerik = el('div', { sinif: 'lt-hata' }, ikon('hata'), el('span', null, 'Bu öğe gösterilemedi: ' + (e.message || e)));
    }
    if (icerik === G.govde.firstChild && !ust.length) return;
    G.govde.replaceChildren(...ayikla(...ust, icerik));
}

function zorlaCiz() { G.gosterilen = null; G.govde.replaceChildren(); ciz(); }

function yerlestir(oge) {
    const i = S.tuval.findIndex(t => t.kimlik === oge.kimlik);
    if (i >= 0) S.tuval[i] = oge; else S.tuval.push(oge);
}

/* ================================================================ Defter */
function defterCoz(icerik) {
    try {
        const j = JSON.parse(icerik || '');
        if (j && Array.isArray(j.cells)) return j;
        if (Array.isArray(j)) return { cells: j.map(h => typeof h === 'string' ? { cell_type: 'code', source: h, outputs: [] } : h), metadata: {}, nbformat: 4, nbformat_minor: 5 };
    } catch { /* düz kod */ }
    return { cells: icerik && icerik.trim() ? [{ cell_type: 'code', source: icerik, outputs: [], execution_count: null, metadata: {} }] : [], metadata: {}, nbformat: 4, nbformat_minor: 5 };
}
const kaynakMetni = h => Array.isArray(h.source) ? h.source.join('') : String(h.source || '');

function defterCiz(oge, salt) {
    const v = oge.veri;
    const kod = v.tur === 'kod';
    const nb = kod ? { cells: [{ cell_type: 'code', source: v.icerik || '', outputs: [] }] } : defterCoz(v.icerik);
    const kap = el('div', { sinif: 'ldf' + (kod ? ' ldf-kod' : '') });
    const calisabilir = !salt && S.kip === 'gpu' && (!kod || /^(python|py)?$/i.test(v.dil || ''));
    const kirli = new Set();
    nb.cells.forEach((h, i) => kap.appendChild(hucreCiz(oge, nb, h, i, { salt, calisabilir, kirli, kod })));
    if (!salt && !kod) {
        const yeni = el('textarea', { sinif: 'ldf-yeni', rows: 2, placeholder: 'Yeni hücre: Python yaz, Shift+Enter çalıştırır', spellcheck: 'false', 'aria-label': 'Yeni hücre' });
        yeni.addEventListener('keydown', e => {
            tabGirinti(e, yeni);
            if (e.key === 'Enter' && (e.shiftKey || e.ctrlKey || e.metaKey) && yeni.value.trim()) { e.preventDefault(); calistir(oge, { kod: yeni.value }, null, yeni); }
        });
        yeni.addEventListener('input', () => otoBoy(yeni));
        kap.appendChild(el('div', { sinif: 'ldf-ekle' }, yeni,
            calisabilir ? dugme('Ekle ve çalıştır', 'oynat', () => yeni.value.trim() && calistir(oge, { kod: yeni.value }, null, yeni), { sinif: 'ld-kucuk' }) : null));
    }
    if (!S.ilk || S.kip !== 'gpu') kap.prepend(el('p', { sinif: 'ldf-not' }, 'Laboratuvar modeli kapalıyken defter yalnız okunur.'));
    return kap;
}

function otoBoy(t) { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight + 2, 900) + 'px'; }
function tabGirinti(e, t) {
    if (e.key !== 'Tab' || e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.shiftKey) return;     // Shift+Tab odaktan çıkar
    e.preventDefault();
    const b = t.selectionStart, s = t.selectionEnd;
    t.value = t.value.slice(0, b) + '    ' + t.value.slice(s);
    t.selectionStart = t.selectionEnd = b + 4;
    t.dispatchEvent(new Event('input'));
}

function hucreCiz(oge, nb, h, i, { salt, calisabilir, kirli, kod }) {
    const tur = h.cell_type || 'code';
    const kap = el('section', { sinif: 'ldh ldh-' + tur, 'aria-label': `Hücre ${i + 1}` });
    if (tur === 'markdown') {
        const g = mdCiz(kaynakMetni(h));
        g.classList.add('ldh-md');
        kap.appendChild(g);
        return kap;
    }
    if (tur === 'raw') { kap.appendChild(el('pre', { sinif: 'ldh-ham' }, kaynakMetni(h))); return kap; }
    const sayac = el('span', { sinif: 'ldh-sayac', title: 'Çalışma sırası' }, '[' + (h.execution_count ?? ' ') + ']');
    const alan = el('textarea', { sinif: 'ldh-kod', spellcheck: 'false', autocapitalize: 'off', readonly: salt || null, 'aria-label': `Hücre ${i + 1} kodu` });
    alan.value = kaynakMetni(h);
    requestAnimationFrame(() => otoBoy(alan));
    const cikti = el('div', { sinif: 'ldh-ciktilar' }, ...(h.outputs || []).map(ciktiCiz));
    const kaydetD = dugme('Kaydet', null, () => kaydet(oge, nb, i, alan.value), { sinif: 'ld-kucuk ldh-kaydet' });
    kaydetD.hidden = true;
    const calD = calisabilir ? dugme('Çalıştır', 'oynat', () => hucreCalistir(), { yalnizIkon: true, sinif: 'ldh-cal', ipucu: 'Çalıştır (Shift+Enter)' }) : null;
    const kopD = dugme('Kopyala', 'kopyala', e => kopyala(alan.value, e.currentTarget), { yalnizIkon: true, sinif: 'ldh-kop' });
    alan.addEventListener('input', () => {
        otoBoy(alan);
        const degisti = alan.value !== kaynakMetni(h);
        kaydetD.hidden = !degisti || kod;
        kap.classList.toggle('ldh-kirli', degisti);
        if (degisti) kirli.add(i); else kirli.delete(i);
    });
    alan.addEventListener('keydown', e => {
        tabGirinti(e, alan);
        if (e.key === 'Enter' && (e.shiftKey || e.ctrlKey || e.metaKey) && calisabilir) { e.preventDefault(); hucreCalistir(); }
        if (e.key === 's' && (e.ctrlKey || e.metaKey) && !kod) { e.preventDefault(); kaydet(oge, nb, i, alan.value); }
    });
    async function hucreCalistir() {
        if (kod) { calistir(oge, { kod: alan.value }, cikti, null); return; }
        if (alan.value !== kaynakMetni(h)) {
            const yeni = await kaydet(oge, nb, i, alan.value, true);
            if (!yeni) return;
        }
        calistir(oge, { hucre: i }, cikti, null, kap);
    }
    kap.append(el('div', { sinif: 'ldh-sol' }, sayac, calD), el('div', { sinif: 'ldh-sag' }, alan, el('div', { sinif: 'ldh-d' }, kaydetD, kopD), cikti));
    return kap;
}

function ciktiCiz(c) {
    const t = c.output_type;
    if (t === 'stream') return el('pre', { sinif: 'ldc ldc-' + (c.name === 'stderr' ? 'hata' : 'metin') }, ansiTemizle(Array.isArray(c.text) ? c.text.join('') : c.text));
    if (t === 'error') return el('pre', { sinif: 'ldc ldc-hata' }, ansiTemizle([c.ename + ': ' + c.evalue, ...(c.traceback || [])].join('\n')));
    if (t === 'execute_result' || t === 'display_data') {
        const d = c.data || {};
        if (d['image/png']) return el('img', { sinif: 'ldc-gorsel', alt: 'Çıktı görseli', src: 'data:image/png;base64,' + String(d['image/png']).replace(/\s/g, '') });
        if (d['image/jpeg']) return el('img', { sinif: 'ldc-gorsel', alt: 'Çıktı görseli', src: 'data:image/jpeg;base64,' + String(d['image/jpeg']).replace(/\s/g, '') });
        if (d['image/svg+xml']) {
            const svg = Array.isArray(d['image/svg+xml']) ? d['image/svg+xml'].join('') : d['image/svg+xml'];
            /* SVG resim olarak açılır: içindeki betik çalışmaz */
            return el('img', { sinif: 'ldc-gorsel ldc-svg', alt: 'Çıktı görseli', src: 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg) });
        }
        if (d['text/latex']) return satir(Array.isArray(d['text/latex']) ? d['text/latex'].join('') : d['text/latex'], 'div');
        if (d['text/markdown']) return mdCiz(Array.isArray(d['text/markdown']) ? d['text/markdown'].join('') : d['text/markdown']);
        const duz = d['text/plain'];
        if (duz != null) return el('pre', { sinif: 'ldc ldc-sonuc' }, ansiTemizle(Array.isArray(duz) ? duz.join('') : duz));
    }
    return el('pre', { sinif: 'ldc' }, '');
}

async function kaydet(oge, nb, i, kaynak, sessiz) {
    if (S.kip !== 'gpu') { bildir('Kaydetmek için laboratuvar modelinin açık olması gerekiyor.', 'uyari'); return null; }
    nb.cells[i].source = kaynak;
    try {
        const j = await gpuPut('/tuval/' + encodeURIComponent(oge.kimlik), { icerik: JSON.stringify(nb) });
        yerlestir(j.oge);
        if (!sessiz) { bildir('Kaydedildi (v' + j.oge.veri.surum + ').', 'tamam', 1800); zorlaCiz(); }
        else G.govde.querySelectorAll('.ldh-kirli').forEach(x => x.classList.remove('ldh-kirli'));
        return j.oge;
    } catch (e) { bildir(e.message, 'hata'); return null; }
}

let calisan = null;
async function calistir(oge, govde, ciktiKap, yeniAlan, hucreKap) {
    if (calisan) return bildir('Bir hücre zaten çalışıyor.', 'uyari');
    const canli = el('pre', { sinif: 'ldc ldc-canli', 'aria-live': 'polite' });
    const durum = el('div', { sinif: 'ldh-durum' }, el('span', { sinif: 'lak-donen' }), el('span', null, 'Çalışıyor'));
    if (ciktiKap) ciktiKap.replaceChildren(...ayikla(durum, canli));
    else if (yeniAlan) yeniAlan.parentElement.after(el('div', { sinif: 'ldh-ciktilar ldh-gecici' }, durum, canli));
    if (hucreKap) hucreKap.classList.add('ldh-calisiyor');
    calisan = oge.kimlik;
    const bas = performance.now();
    let yeni = null, hata = null, bitti = null;
    try {
        await sse(`/tuval/${encodeURIComponent(oge.kimlik)}/calistir`, govde, (ad, v) => {
            if (ad === 'arac_cikti') { canli.textContent += ansiTemizle(v.parca || ''); if (v.akis === 'stderr') canli.classList.add('ldc-hata'); }
            else if (ad === 'tuval') yeni = v.oge;
            else if (ad === 'arac_bitti') bitti = v;
            else if (ad === 'hata') hata = v.mesaj;
        }, { bekci: 15 * 60 * 1000 });
    } catch (e) { hata = e.message; }
    calisan = null;
    if (hucreKap) hucreKap.classList.remove('ldh-calisiyor');
    if (yeni) { yerlestir(yeni); if (yeniAlan) yeniAlan.value = ''; zorlaCiz(); return; }
    durum.replaceChildren(...ayikla(ikon(hata || (bitti && bitti.durum === 'hata') ? 'hata' : 'tamam'),
        el('span', null, hata || (bitti ? (bitti.ozet || 'Bitti') + ' · ' + Math.round(performance.now() - bas) + ' ms' : 'Bitti'))));
    durum.classList.toggle('ldh-durum-hata', !!hata || (bitti && bitti.durum === 'hata'));
}

/* ================================================================ Grafik */
let plotlySoz = null;
function plotlyYukle() {
    if (window.Plotly) return Promise.resolve(window.Plotly);
    if (plotlySoz) return plotlySoz;
    plotlySoz = new Promise((coz, red) => {
        const s = el('script', { src: (S.ilk.yol || {}).plotly });
        s.onload = () => coz(window.Plotly);
        s.onerror = () => { plotlySoz = null; red(new Error('Grafik kütüphanesi yüklenemedi.')); };
        document.head.appendChild(s);
    });
    return plotlySoz;
}
const KOYU = {
    paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'Inter, system-ui, sans-serif', color: '#d9ddd6', size: 13 },
    colorway: ['#8fd0b4', '#e2c47a', '#8fb1e3', '#e3928f', '#b9a4e3', '#7fcfd0', '#d6b98c', '#a7b0b9'],
    xaxis: { gridcolor: 'rgba(230,235,225,.08)', zerolinecolor: 'rgba(230,235,225,.25)', linecolor: 'rgba(230,235,225,.25)' },
    yaxis: { gridcolor: 'rgba(230,235,225,.08)', zerolinecolor: 'rgba(230,235,225,.25)', linecolor: 'rgba(230,235,225,.25)' },
    margin: { l: 56, r: 24, t: 48, b: 48 },
};
function birlestir(hedef, kaynak) {
    for (const [k, d] of Object.entries(kaynak)) {
        if (d && typeof d === 'object' && !Array.isArray(d) && hedef[k] && typeof hedef[k] === 'object') birlestir(hedef[k], d);
        else if (!(k in hedef)) hedef[k] = d;
    }
    return hedef;
}
function grafikCiz(oge) {
    const v = oge.veri, meta = v.meta || {};
    const icerik = String(v.icerik || '');
    if (meta.bicim === 'svg' || icerik.trim().startsWith('<svg')) {
        return el('div', { sinif: 'lgr lgr-svg' }, el('img', { alt: v.ad || 'Grafik', src: 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(icerik) }));
    }
    if (/^data:image\/png;base64,/.test(icerik.trim())) return el('div', { sinif: 'lgr lgr-svg' }, el('img', { alt: v.ad || 'Grafik', src: icerik.trim() }));
    let fig;
    try { fig = JSON.parse(icerik); } catch { throw new Error('Grafik verisi okunamadı.'); }
    const kap = el('div', { sinif: 'lgr' });
    const cizim = el('div', { sinif: 'lgr-cizim', role: 'img', 'aria-label': v.ad || 'Grafik' });
    const yuk = el('div', { sinif: 'lt-yuk', role: 'status' }, el('span', { sinif: 'lak-donen' }), 'Grafik hazırlanıyor');
    kap.append(yuk, cizim);
    plotlyYukle().then(P => {
        yuk.remove();
        const layout = birlestir(JSON.parse(JSON.stringify(fig.layout || {})), JSON.parse(JSON.stringify(KOYU)));
        layout.autosize = true;
        for (const ek of ['scene']) if (layout[ek] || (fig.data || []).some(d => /3d|surface|mesh/.test(d.type || ''))) {
            layout.scene = birlestir(layout.scene || {}, { xaxis: KOYU.xaxis, yaxis: KOYU.yaxis, zaxis: KOYU.yaxis, bgcolor: 'rgba(0,0,0,0)' });
        }
        P.newPlot(cizim, fig.data || [], layout, { responsive: true, displaylogo: false, scrollZoom: true, locale: 'tr', modeBarButtonsToRemove: ['sendDataToCloud'] });
        new ResizeObserver(() => { try { P.Plots.resize(cizim); } catch { /* kaldırıldı */ } }).observe(cizim);
    }).catch(e => { yuk.replaceChildren(...ayikla(ikon('hata'), el('span', null, e.message))); });
    return kap;
}

/* ================================================================ Sahne (yalıtılmış önizleme) */
function sahneCiz(oge) {
    const kap = el('div', { sinif: 'lsa' });
    if (S.kip !== 'gpu') { kap.appendChild(el('div', { sinif: 'lt-bos' }, ikon('kup'), el('p', null, 'Sahne önizlemesi laboratuvar modeli açıkken çalışır.'))); return kap; }
    const yuk = el('div', { sinif: 'lt-yuk', role: 'status' }, el('span', { sinif: 'lak-donen' }), 'Sahne açılıyor');
    kap.appendChild(yuk);
    gpuPost(`/onizle/${encodeURIComponent(oge.kimlik)}/anahtar`, {}).then(j => {
        const kok = gpuKok().replace(/\/api$/, '');
        const url = (j.url && j.url.startsWith('/') ? kok + j.url : gpuKok() + `/onizle/${encodeURIComponent(oge.kimlik)}?g=${encodeURIComponent(j.g)}`)
            + (T.surum && T.surum.kimlik === oge.kimlik ? '&surum=' + T.surum.surum : '');
        const f = el('iframe', { sinif: 'lsa-cerceve', sandbox: 'allow-scripts', referrerpolicy: 'no-referrer', title: oge.veri.ad || 'Sahne', src: url, allow: 'fullscreen' });
        f.addEventListener('load', () => yuk.remove(), { once: true });
        kap.append(f, el('div', { sinif: 'lsa-alt' },
            dugme('Tam ekran', 'disari', () => { try { f.requestFullscreen(); } catch { /* yok */ } }, { sinif: 'ld-kucuk' }),
            dugme('Yenile', 'yenile', () => { f.src = f.src; }, { sinif: 'ld-kucuk' })));
    }).catch(e => { yuk.replaceChildren(...ayikla(ikon('hata'), el('span', null, e.message))); });
    return kap;
}

/* ================================================================ CAD (cad.js, yalnız gerekince yüklenir) */
function cadCiz(oge) {
    if (T.cad && T.cad.kimlik === oge.kimlik) { T.cad.guncelle(oge); return T.cad.kok; }
    cadKapat();
    const kap = el('div', { sinif: 'lcad-kap' }, el('div', { sinif: 'lt-yuk', role: 'status' }, el('span', { sinif: 'lak-donen' }), 'Model yükleniyor'));
    import('lab/cad').then(m => {
        if (!kap.isConnected) return;
        T.cad = m.cadGoruntuleyici(oge);
        kap.replaceWith(T.cad.kok);
        T.cad.baslat();
    }).catch(e => { kap.replaceChildren(...ayikla(el('div', { sinif: 'lt-hata' }, ikon('hata'), el('span', null, '3D görüntüleyici yüklenemedi: ' + e.message)))); });
    return kap;
}
function cadKapat() { if (T.cad) { T.cad.kapat(); T.cad = null; } }

/* ================================================================ Belge */
function belgeCiz(oge, salt) {
    const v = oge.veri, meta = v.meta || {};
    const latex = meta.bicim === 'latex' || /\\documentclass/.test(v.icerik || '');
    const kap = el('div', { sinif: 'lbe' });
    const ust = el('div', { sinif: 'lbe-ust' });
    const govde = el('div', { sinif: 'lbe-govde' });
    let duzen = false;
    const goster = () => {
        if (duzen) {
            const t = el('textarea', { sinif: 'lbe-alan', spellcheck: 'true', 'aria-label': 'Belge kaynağı' });
            t.value = v.icerik || '';
            const k = dugme('Kaydet', 'tamam', async () => {
                try { const j = await gpuPut('/tuval/' + encodeURIComponent(oge.kimlik), { icerik: t.value }); yerlestir(j.oge); bildir('Kaydedildi (v' + j.oge.veri.surum + ').', 'tamam', 1800); zorlaCiz(); }
                catch (e) { bildir(e.message, 'hata'); }
            }, { sinif: 'ld-ana ld-kucuk' });
            t.addEventListener('keydown', e => { if (e.key === 's' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); k.click(); } });
            govde.replaceChildren(...ayikla(t, el('div', { sinif: 'lbe-kaydet' }, k)));
            requestAnimationFrame(() => { t.style.height = Math.max(400, t.scrollHeight) + 'px'; t.focus(); });
        } else if (latex) {
            govde.replaceChildren(...ayikla(el('pre', { sinif: 'lbe-latex' }, el('code', null, v.icerik || ''))));
        } else {
            const c = mdCiz(v.icerik || '');
            c.classList.add('lbe-makale');
            govde.replaceChildren(...ayikla(c));
        }
    };
    if (!salt && S.kip === 'gpu') {
        const d = dugme('Düzenle', 'kalem', () => { duzen = !duzen; d.querySelector('span').textContent = duzen ? 'Önizleme' : 'Düzenle'; goster(); }, { sinif: 'ld-kucuk' });
        ust.appendChild(d);
    }
    if (meta.pdf || latex) ust.appendChild(dugme('PDF indir', 'indir', () => indir(oge, 'pdf'), { sinif: 'ld-kucuk' }));
    if (latex) ust.appendChild(el('span', { sinif: 'lt-rozet' }, 'LaTeX'));
    kap.append(ust, govde);
    goster();
    return kap;
}

/* ================================================================ İspat (Lean) */
function leanMesajlari(meta) {
    const ham = meta.hatalar || meta.mesajlar || meta.messages || [];
    return ham.map(m => ({
        satir: m.satir ?? m.line ?? (m.pos && m.pos.line) ?? null,
        sutun: m.sutun ?? m.column ?? (m.pos && m.pos.column) ?? null,
        ciddiyet: String(m.ciddiyet || m.severity || 'error').toLowerCase().replace('hata', 'error').replace('uyari', 'warning'),
        metin: m.metin || m.mesaj || m.data || m.message || '',
    }));
}
function leanHedefleri(meta) {
    const ham = meta.hedefler || meta.goals || meta.sorries || [];
    return ham.map(h => typeof h === 'string' ? { satir: null, metin: h } : ({ satir: h.satir ?? h.line ?? (h.pos && h.pos.line) ?? null, metin: h.metin || h.hedef || h.goal || '' }));
}
function ispatCiz(oge) {
    const v = oge.veri, meta = v.meta || {};
    const kaynak = String(v.icerik || '');
    const mesajlar = leanMesajlari(meta);
    const hedefler = leanHedefleri(meta);
    const sorry = /\bsorry\b|\badmit\b/.test(kaynak.replace(/--[^\n]*/g, ''));
    const hataVar = mesajlar.some(m => m.ciddiyet === 'error');
    let durum = meta.durum || (meta.denendi === false ? 'denenmedi' : hataVar ? 'hata' : sorry ? 'sorry' : (meta.denendi || mesajlar.length || meta.durum === 'tam') ? 'tam' : 'denenmedi');
    if (durum === 'tamam' || durum === 'ispatlandi') durum = 'tam';
    const DURUM = {
        tam: ['tamam', 'İspat tam: Lean kabul etti.', 'lis-tam'],
        sorry: ['uyari', 'Eksik adım var (sorry): ispat tamamlanmadı.', 'lis-sorry'],
        hata: ['hata', 'Lean hata verdi.', 'lis-hata'],
        denenmedi: ['bilgi', 'Henüz Lean’de denenmedi.', 'lis-denenmedi'],
    }[durum] || ['bilgi', durum, 'lis-denenmedi'];
    const kap = el('div', { sinif: 'lis ' + DURUM[2] });
    kap.appendChild(el('div', { sinif: 'lis-durum', role: 'status' }, ikon(DURUM[0]), el('span', null, DURUM[1]),
        meta.sure_ms ? el('small', null, Math.round(meta.sure_ms) + ' ms') : null));
    const satirlar = kaynak.split('\n');
    const isaret = new Map();
    mesajlar.forEach(m => { if (m.satir) { const a = isaret.get(m.satir) || []; a.push(m); isaret.set(m.satir, a); } });
    const sorrySatir = new Set();
    satirlar.forEach((s, i) => { if (/\bsorry\b/.test(s.replace(/--.*$/, ''))) sorrySatir.add(i + 1); });
    const kod = el('ol', { sinif: 'lis-kod', 'aria-label': 'Lean kaynağı' }, ...satirlar.map((s, i) => {
        const n = i + 1, m = isaret.get(n);
        const cid = m ? (m.some(x => x.ciddiyet === 'error') ? 'error' : m.some(x => x.ciddiyet === 'warning') ? 'warning' : 'info') : sorrySatir.has(n) ? 'sorry' : '';
        return el('li', { sinif: cid ? 'lis-s-' + cid : null, veri: { n } }, el('code', null, s || ' '));
    }));
    const yan = el('div', { sinif: 'lis-yan' });
    if (hedefler.length) {
        yan.appendChild(el('h4', null, 'Açık hedefler'));
        hedefler.forEach(h => yan.appendChild(el('div', { sinif: 'lis-hedef' }, h.satir ? el('button', { type: 'button', sinif: 'lis-git', onclick: () => satiraGit(kod, h.satir) }, 'satır ' + h.satir) : null, el('pre', null, h.metin))));
    }
    if (mesajlar.length) {
        yan.appendChild(el('h4', null, 'Lean mesajları'));
        mesajlar.forEach(m => yan.appendChild(el('div', { sinif: 'lis-mesaj lis-m-' + m.ciddiyet },
            m.satir ? el('button', { type: 'button', sinif: 'lis-git', onclick: () => satiraGit(kod, m.satir) }, m.satir + (m.sutun != null ? ':' + m.sutun : '')) : null,
            el('pre', null, m.metin))));
    }
    if (!hedefler.length && !mesajlar.length) yan.appendChild(el('p', { sinif: 'lis-bos' }, durum === 'tam' ? 'Açık hedef yok.' : 'Hedef ya da hata bilgisi yok.'));
    kap.append(el('div', { sinif: 'lis-ic' }, el('div', { sinif: 'lis-kod-kap' }, kod), yan));
    return kap;
}
function satiraGit(kod, n) {
    const li = kod.querySelector(`[data-n="${n}"]`);
    if (!li) return;
    li.scrollIntoView({ block: 'center', behavior: azHareket() ? 'auto' : 'smooth' });
    li.classList.add('lis-vurgu');
    setTimeout(() => li.classList.remove('lis-vurgu'), 1600);
}

/* ================================================================ Kaynaklar */
function kaynakCiz() {
    const liste = kaynaklar();
    if (T.vurgu && !liste.some(p => p === T.vurgu || (p.dosya === T.vurgu.dosya && p.sayfa === T.vurgu.sayfa && p.metin === T.vurgu.metin))) liste.unshift(T.vurgu);
    if (!liste.length) {
        G.govde.replaceChildren(...ayikla(el('div', { sinif: 'lt-bos' }, ikon('kaynak'), el('p', null, 'Bu sohbette henüz kaynak parçası yok.'),
            el('small', null, 'Model eklediğin dosyalardan ya da makalelerden alıntı yaptığında sayfa ve denklem numarasıyla burada görünür.'))));
        return;
    }
    const kartlar = liste.map((p, i) => {
        const vurgu = T.vurgu && (p === T.vurgu || (p.dosya === T.vurgu.dosya && p.sayfa === T.vurgu.sayfa && p.metin === T.vurgu.metin));
        const k = el('article', { sinif: 'lka' + (vurgu ? ' lka-vurgu' : ''), tabindex: '-1' },
            el('header', null, el('span', { sinif: 'lks-no' }, String(i + 1)), el('b', null, p.ad || 'Kaynak'),
                p.sayfa ? el('span', { sinif: 'lt-rozet' }, 'sayfa ' + p.sayfa) : null,
                p.denklem ? el('span', { sinif: 'lt-rozet' }, 'denklem ' + p.denklem) : null,
                p.puan != null ? el('small', { title: 'Uygunluk' }, '%' + Math.round(Math.min(1, +p.puan) * 100)) : null),
            mdCiz(p.metin || ''),
            el('div', { sinif: 'lka-alt' },
                dugme('Alıntıyı kopyala', 'kopyala', e => kopyala(`${p.metin || ''}\n(${p.ad || ''}${p.sayfa ? ', s. ' + p.sayfa : ''}${p.denklem ? ', (' + p.denklem + ')' : ''})`, e.currentTarget), { sinif: 'ld-kucuk' }),
                p.dosya && S.kip === 'gpu' ? dugme('Dosyayı indir', 'indir', async () => {
                    try { const { blob, ad } = await gpuBlob('/dosyalar/' + encodeURIComponent(p.dosya) + '/ham'); indirBlob(blob, ad || p.ad || 'dosya'); }
                    catch (e) { bildir(e.message, 'hata'); }
                }, { sinif: 'ld-kucuk' }) : null));
        return k;
    });
    G.govde.replaceChildren(...ayikla(el('div', { sinif: 'lka-liste' }, ...kartlar)));
    const v = G.govde.querySelector('.lka-vurgu');
    if (v) { v.scrollIntoView({ block: 'start' }); v.focus({ preventScroll: true }); }
}
