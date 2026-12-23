/* Laboratuvar: küçük yardımcılar (DOM, simgeler, biçim, bildirim, pencere, menü). HTML hiç yorumlanmaz. */

export function el(etiket, ozellik, ...cocuklar) {
    const e = document.createElement(etiket);
    if (ozellik) {
        for (const [k, d] of Object.entries(ozellik)) {
            if (d == null || d === false) continue;
            if (k === 'sinif') e.className = d;
            else if (k === 'metin') e.textContent = d;
            else if (k === 'veri') Object.assign(e.dataset, d);
            else if (k === 'stil') Object.assign(e.style, d);
            else if (k.startsWith('on') && typeof d === 'function') e.addEventListener(k.slice(2), d);
            else if (d === true) e.setAttribute(k, '');
            else e.setAttribute(k, String(d));
        }
    }
    for (const c of cocuklar.flat()) {
        if (c == null || c === false) continue;
        e.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c);
    }
    return e;
}

export function temizle(e) { while (e && e.firstChild) e.removeChild(e.firstChild); return e; }

/* Tek renk çizgi simgeler (24x24, stroke currentColor). */
const YOL = {
    ekle: '<path d="M12 5v14M5 12h14"/>',
    kalem: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    ara: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    sohbet: '<path d="M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H10l-4 3.5V16H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/>',
    klasor: '<path d="M3.5 7a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    raptiye: '<path d="M9 4h6l-1 5 3 3v2H7v-2l3-3z"/><path d="M12 14v6"/>',
    nokta3: '<circle cx="6" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="18" cy="12" r="1.3"/>',
    gonder: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    dur: '<rect x="7" y="7" width="10" height="10" rx="1.5"/>',
    atac: '<path d="M20 11.5l-7.8 7.8a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>',
    kamera: '<path d="M4 8h3l1.5-2.5h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
    sigma: '<path d="M17 5H7l6 7-6 7h10"/>',
    tuval: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M14 4.5v15"/>',
    kapat: '<path d="M6 6l12 12M18 6L6 18"/>',
    geri: '<path d="M15 18l-6-6 6-6"/>',
    ileri: '<path d="M9 6l6 6-6 6"/>',
    asagi: '<path d="M6 9l6 6 6-6"/>',
    kopyala: '<rect x="8.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
    yenile: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
    dal: '<circle cx="6.5" cy="5.5" r="2"/><circle cx="6.5" cy="18.5" r="2"/><circle cx="17.5" cy="8.5" r="2"/><path d="M6.5 7.5v9M17.5 10.5c0 4-11 2.5-11 6"/>',
    tamam: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    hata: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5.5M12 16.3v.2"/>',
    uyari: '<path d="M12 4l9 16H3z"/><path d="M12 10v4.5M12 17.3v.2"/>',
    bilgi: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.7v.2"/>',
    kod: '<path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5"/>',
    defter: '<path d="M6 3.5h11a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H6z"/><path d="M6 3.5v17M9.5 8h6M9.5 11.5h6"/>',
    grafik: '<path d="M4 19.5h16"/><path d="M5 16l4.5-5 3.5 3 6-7.5"/>',
    kup: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    belge: '<path d="M6.5 3.5h8l4 4v12a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M14.5 3.5v4h4M8.5 12h7M8.5 15.5h7"/>',
    ispat: '<path d="M12 3.5l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9v-5z"/><path d="M8.8 12l2.2 2.2 4.3-4.4"/>',
    kaynak: '<path d="M4.5 5.5c2.5-1 5-1 7.5.5 2.5-1.5 5-1.5 7.5-.5v13c-2.5-1-5-1-7.5.5-2.5-1.5-5-1.5-7.5-.5z"/><path d="M12 6v13"/>',
    python: '<path d="M8 8.5h8M8 12h5"/><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 15.5h3"/>',
    web: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
    dosya: '<path d="M7 3.5h7l4 4v13H7a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M14 3.5v4h4"/>',
    ay: '<path d="M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5z"/>',
    gunes: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4"/>',
    tablo: '<rect x="3.5" y="5" width="17" height="14" rx="1.2"/><path d="M3.5 9.5h17M3.5 14h17M9.5 9.5V19"/>',
    indir: '<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>',
    yukle: '<path d="M12 20V9M7 13.5l5-5 5 5M5 4.5h14"/>',
    ayar: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
    sil: '<path d="M5 7h14M10 7V4.5h4V7M7 7l1 12.5h8L17 7"/>',
    oynat: '<path d="M8 5.5v13l10-6.5z"/>',
    duraklat: '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
    olcu: '<path d="M4 15.5L15.5 4 20 8.5 8.5 20z"/><path d="M8 12l1.5 1.5M10.5 9.5l1.5 1.5M13 7l1.5 1.5"/>',
    kesit: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M3 13h18" stroke-dasharray="2 2"/>',
    patlat: '<rect x="9" y="9" width="6" height="6" rx=".8"/><path d="M4 4l3 3M20 4l-3 3M4 20l3-3M20 20l-3-3"/>',
    hedef: '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="2.5"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3"/>',
    tel: '<rect x="4" y="9" width="16" height="10" rx="1.5"/><path d="M8 9V6.5a4 4 0 0 1 8 0V9"/>',
    disari: '<path d="M14 4.5h5.5V10M19.5 4.5L11 13M18 13.5V19a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5.5"/>',
    klavye: '<rect x="3" y="6.5" width="18" height="11" rx="1.5"/><path d="M7 10h.01M10.5 10h.01M14 10h.01M17.5 10h.01M8 14h8"/>',
    saat: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    sabit: '<path d="M5 19.5V4.5h14v15M9 8.5h6M9 12h6M9 15.5h3"/>',
    beyin: '<path d="M9 4.5a3 3 0 0 0-3 3 3 3 0 0 0-1.5 5.3A3.2 3.2 0 0 0 9 18.5a2.5 2.5 0 0 0 3 1V6a2.5 2.5 0 0 0-3-1.5zM15 4.5a3 3 0 0 1 3 3 3 3 0 0 1 1.5 5.3 3.2 3.2 0 0 1-4.5 5.7 2.5 2.5 0 0 1-3 1"/>',
    katman: '<path d="M12 4l8.5 4.5L12 13 3.5 8.5z"/><path d="M3.5 12.5L12 17l8.5-4.5M3.5 16L12 20.5l8.5-4.5"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    goz: '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    gozkapali: '<path d="M4 4l16 16M10 6c.6-.1 1.3-.2 2-.2 6 0 9.5 6.2 9.5 6.2a16 16 0 0 1-3 3.6M6.3 7.6A16 16 0 0 0 2.5 12s3.5 6.5 9.5 6.5c1.5 0 2.8-.3 4-.9"/>',
    zincir: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7L11.5 6.8"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.5-1.5"/>',
};
export function ikon(ad, sinif) {
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    s.setAttribute('viewBox', '0 0 24 24');
    s.setAttribute('aria-hidden', 'true');
    s.setAttribute('class', 'ik' + (sinif ? ' ' + sinif : ''));
    s.setAttribute('focusable', 'false');
    /* Simge yolları bu dosyadaki sabitlerden gelir; dışarıdan metin girmez. */
    s.innerHTML = YOL[ad] || YOL.bilgi;
    return s;
}

export function dugme(etiket, ikonAd, fn, ek = {}) {
    const b = el('button', Object.assign({ type: 'button', sinif: 'ld' + (ek.sinif ? ' ' + ek.sinif : '') }, ek.oz || {}));
    if (ikonAd) b.appendChild(ikon(ikonAd));
    if (etiket && !ek.yalnizIkon) b.appendChild(el('span', null, etiket));
    if (ek.yalnizIkon) { b.setAttribute('aria-label', etiket); b.title = ek.ipucu || etiket; b.classList.add('ld-ikon'); }
    else if (ek.ipucu) b.title = ek.ipucu;
    if (fn) b.addEventListener('click', fn);
    return b;
}

/* ---------------------------------------------------------------- biçim */
const SAYI = new Intl.NumberFormat('tr-TR');
export function sayi(n) { return n == null || isNaN(n) ? '' : SAYI.format(Math.round(n)); }
export function kisaSayi(n) {
    if (n == null || isNaN(n)) return '';
    if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace('.', ',') + ' Mn';
    if (n >= 1e4) return Math.round(n / 1e3) + ' bin';
    return sayi(n);
}
export function boyut(b) {
    if (!b && b !== 0) return '';
    if (b < 1024) return b + ' B';
    if (b < 1024 * 1024) return (b / 1024).toFixed(b < 10240 ? 1 : 0).replace('.', ',') + ' KB';
    if (b < 1024 ** 3) return (b / 1024 / 1024).toFixed(1).replace('.', ',') + ' MB';
    return (b / 1024 ** 3).toFixed(2).replace('.', ',') + ' GB';
}
export function sure(ms) {
    if (ms == null) return '';
    if (ms < 1000) return ms + ' ms';
    const s = ms / 1000;
    if (s < 60) return s.toFixed(s < 10 ? 1 : 0).replace('.', ',') + ' sn';
    const d = Math.floor(s / 60);
    if (d < 60) return d + ' dk ' + Math.round(s % 60) + ' sn';
    return Math.floor(d / 60) + ' sa ' + (d % 60) + ' dk';
}
export function tarih(iso) {
    const t = iso ? new Date(iso) : null;
    return t && !isNaN(t) ? t : null;
}
export function goreliZaman(iso) {
    const t = tarih(iso);
    if (!t) return '';
    const fark = (Date.now() - t.getTime()) / 1000;
    if (fark < 50) return 'şimdi';
    if (fark < 3600) return Math.round(fark / 60) + ' dk';
    const bugun = new Date(); bugun.setHours(0, 0, 0, 0);
    if (t >= bugun) return t.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    const dun = new Date(bugun.getTime() - 864e5);
    if (t >= dun) return 'dün';
    if (fark < 6 * 864e2 * 100) return t.toLocaleDateString('tr-TR', { weekday: 'short' });
    return t.toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' });
}
export function tamZaman(iso) {
    const t = tarih(iso);
    return t ? t.toLocaleString('tr-TR', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) : '';
}
export function gunGrubu(iso) {
    const t = tarih(iso);
    if (!t) return 'Daha eski';
    const bugun = new Date(); bugun.setHours(0, 0, 0, 0);
    if (t >= bugun) return 'Bugün';
    if (t >= new Date(bugun.getTime() - 864e5)) return 'Dün';
    if (t >= new Date(bugun.getTime() - 6 * 864e5)) return 'Bu hafta';
    if (t >= new Date(bugun.getTime() - 29 * 864e5)) return 'Bu ay';
    return 'Daha eski';
}

/* ---------------------------------------------------------------- kayıt (localStorage, sessiz) */
export const yerel = {
    al(k, v) { try { const x = localStorage.getItem('lab-' + k); return x == null ? v : JSON.parse(x); } catch { return v; } },
    koy(k, v) { try { localStorage.setItem('lab-' + k, JSON.stringify(v)); } catch { /* dolu */ } },
    sil(k) { try { localStorage.removeItem('lab-' + k); } catch { /* yok */ } },
};

/* ---------------------------------------------------------------- hareket */
export const azHareket = () => window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ---------------------------------------------------------------- bildirim (toast) */
let bildirimKutu = null;
export function bildir(metin, tur = 'bilgi', ms = 3800) {
    if (!bildirimKutu) {
        bildirimKutu = el('div', { sinif: 'lb-kutu', 'aria-live': 'polite', role: 'status' });
        document.body.appendChild(bildirimKutu);
    }
    const b = el('div', { sinif: 'lb lb-' + tur }, ikon(tur === 'hata' ? 'hata' : tur === 'tamam' ? 'tamam' : tur === 'uyari' ? 'uyari' : 'bilgi'), el('span', null, metin));
    bildirimKutu.appendChild(b);
    setTimeout(() => { b.classList.add('lb-git'); setTimeout(() => b.remove(), 300); }, ms);
}

/* ---------------------------------------------------------------- pencere (diyalog) */
export function pencere({ baslik, icerik, dugmeler = [], genis = false, sinif = '', kapaninca } = {}) {
    const once = document.activeElement;
    const kap = el('div', { sinif: 'lp-perde' });
    const kutu = el('div', { sinif: 'lp' + (genis ? ' lp-genis' : '') + (sinif ? ' ' + sinif : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': baslik || 'Pencere' });
    const ust = el('div', { sinif: 'lp-ust' }, el('h2', null, baslik || ''));
    const x = dugme('Kapat', 'kapat', () => kapat(), { yalnizIkon: true, sinif: 'lp-x' });
    ust.appendChild(x);
    const govde = el('div', { sinif: 'lp-govde' });
    if (icerik) govde.appendChild(icerik);
    const alt = el('div', { sinif: 'lp-alt' });
    const nesne = { kutu, govde, kapat };
    dugmeler.forEach(d => {
        const b = dugme(d.metin, d.ikon, async () => {
            if (d.fn) {
                b.disabled = true;
                try { const r = await d.fn(nesne); if (r !== false) kapat(); } finally { b.disabled = false; }
            } else kapat();
        }, { sinif: d.ana ? 'ld-ana' : d.tehlike ? 'ld-tehlike' : '' });
        alt.appendChild(b);
    });
    kutu.append(ust, govde);
    if (dugmeler.length) kutu.appendChild(alt);
    kap.appendChild(kutu);
    document.body.appendChild(kap);
    requestAnimationFrame(() => kap.classList.add('acik'));
    function tus(e) {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); kapat(); }
        else if (e.key === 'Tab') odakTuzagi(kutu, e);
    }
    let kapandi = false;
    function kapat() {
        if (kapandi) return;
        kapandi = true;
        document.removeEventListener('keydown', tus, true);
        kap.classList.remove('acik');
        setTimeout(() => kap.remove(), azHareket() ? 0 : 160);
        if (kapaninca) kapaninca();
        if (once && once.focus && document.contains(once)) once.focus();
    }
    document.addEventListener('keydown', tus, true);
    kap.addEventListener('mousedown', e => { if (e.target === kap) kapat(); });
    setTimeout(() => {
        const ilk = kutu.querySelector('[autofocus], textarea, input:not([type=hidden]), select') || x;
        ilk.focus();
    }, 30);
    return nesne;
}

export function odakTuzagi(kutu, e) {
    const odaklar = [...kutu.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
        .filter(x => !x.disabled && x.offsetParent !== null);
    if (!odaklar.length) return;
    const ilk = odaklar[0], son = odaklar[odaklar.length - 1];
    if (e.shiftKey && document.activeElement === ilk) { e.preventDefault(); son.focus(); }
    else if (!e.shiftKey && document.activeElement === son) { e.preventDefault(); ilk.focus(); }
}

export function onayla(metin, { evet = 'Evet', tehlike = false, baslik = 'Emin misin?' } = {}) {
    return new Promise(coz => {
        let sonuc = false;
        pencere({
            baslik, icerik: el('p', { sinif: 'lp-metin' }, metin),
            dugmeler: [{ metin: 'Vazgeç' }, { metin: evet, ana: !tehlike, tehlike, fn: () => { sonuc = true; } }],
            kapaninca: () => coz(sonuc),
        });
    });
}

export function sor(baslik, { deger = '', etiket = '', cok = false, yer = '', evet = 'Kaydet' } = {}) {
    return new Promise(coz => {
        let sonuc = null;
        const g = cok ? el('textarea', { sinif: 'lg', rows: 8, placeholder: yer }) : el('input', { sinif: 'lg', type: 'text', placeholder: yer });
        g.value = deger;
        const kap = el('label', { sinif: 'lg-etiket' }, etiket ? el('span', null, etiket) : null, g);
        const p = pencere({
            baslik, icerik: kap,
            dugmeler: [{ metin: 'Vazgeç' }, { metin: evet, ana: true, fn: () => { sonuc = g.value; } }],
            kapaninca: () => coz(sonuc),
        });
        if (!cok) g.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); sonuc = g.value; p.kapat(); } });
    });
}

/* ---------------------------------------------------------------- açılır menü */
let acikMenu = null;
export function menu(capa, ogeler) {
    if (acikMenu) acikMenu.kapat();
    const m = el('div', { sinif: 'lmn', role: 'menu' });
    ogeler.filter(Boolean).forEach(o => {
        if (o === '-') { m.appendChild(el('div', { sinif: 'lmn-ayrac', role: 'separator' })); return; }
        const b = el('button', { type: 'button', sinif: 'lmn-oge' + (o.tehlike ? ' lmn-tehlike' : ''), role: 'menuitem', disabled: o.kapali || null },
            o.ikon ? ikon(o.ikon) : null, el('span', null, o.metin), o.kisa ? el('kbd', null, o.kisa) : null);
        b.addEventListener('click', () => { kapat(); o.fn && o.fn(); });
        m.appendChild(b);
    });
    document.body.appendChild(m);
    const r = capa.getBoundingClientRect();
    const mr = m.getBoundingClientRect();
    let sol = Math.min(r.right - mr.width, window.innerWidth - mr.width - 8);
    if (sol < 8) sol = 8;
    let ust = r.bottom + 4;
    if (ust + mr.height > window.innerHeight - 8) ust = Math.max(8, r.top - mr.height - 4);
    m.style.left = sol + 'px'; m.style.top = ust + 'px';
    const oge = m.querySelector('.lmn-oge:not([disabled])');
    if (oge) oge.focus();
    function tus(e) {
        const liste = [...m.querySelectorAll('.lmn-oge:not([disabled])')];
        const i = liste.indexOf(document.activeElement);
        if (e.key === 'Escape') { e.preventDefault(); kapat(); capa.focus(); }
        else if (e.key === 'ArrowDown') { e.preventDefault(); (liste[i + 1] || liste[0]).focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); (liste[i - 1] || liste[liste.length - 1]).focus(); }
        else if (e.key === 'Tab') kapat();
    }
    function dis(e) { if (!m.contains(e.target) && e.target !== capa && !capa.contains(e.target)) kapat(); }
    function kapat() {
        m.remove();
        document.removeEventListener('keydown', tus, true);
        document.removeEventListener('pointerdown', dis, true);
        if (acikMenu && acikMenu.m === m) acikMenu = null;
    }
    document.addEventListener('keydown', tus, true);
    setTimeout(() => document.addEventListener('pointerdown', dis, true), 0);
    acikMenu = { m, kapat };
    return acikMenu;
}

/* ---------------------------------------------------------------- pano */
export async function kopyala(metin, b) {
    try {
        if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(metin);
        else {
            const t = el('textarea'); t.value = metin; document.body.appendChild(t); t.select();
            document.execCommand('copy'); t.remove();
        }
        if (b) { b.classList.add('ld-oldu'); setTimeout(() => b.classList.remove('ld-oldu'), 1400); }
        bildir('Kopyalandı', 'tamam', 1600);
    } catch { bildir('Kopyalanamadı', 'hata'); }
}

export function indirBlob(blob, ad) {
    const a = el('a', { href: URL.createObjectURL(blob), download: ad });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/* Tek bir kare içinde birden çok istek birleşsin (akış çizimi). */
export function kareBirlestir(fn, enAz = 50) {
    let bekliyor = false, son = 0;
    return function () {
        if (bekliyor) return;
        bekliyor = true;
        const kalan = Math.max(0, enAz - (performance.now() - son));
        setTimeout(() => requestAnimationFrame(() => { bekliyor = false; son = performance.now(); fn(); }), kalan);
    };
}

export function sinirla(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }

/* ANSI renk kodlarını temizler (Jupyter hata izleri). */
export function ansiTemizle(s) { return String(s || '').replace(/\x1b\[[0-9;]*[A-Za-z]/g, ''); }

/* replaceChildren null ve false'u "null" yazısına çevirir: önce ayıkla. */
export function ayikla(...c) { return c.flat().filter(x => x != null && x !== false).map(x => typeof x === 'string' || typeof x === 'number' ? document.createTextNode(String(x)) : x); }
