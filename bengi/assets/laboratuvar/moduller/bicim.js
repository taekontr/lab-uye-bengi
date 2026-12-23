/* Laboratuvar: metin biçimlendirme. Bengi'nin BengiBicim'i (assets/js/asistan-bicim.js) ve KaTeX'i (matematik.js) kullanılır;
 * HTML hiç yorumlanmaz. Akış sırasında yalnız son paragraf yeniden çizilir; kapanmamış $…$ / $$…$$ tamponlanır. */
import { el, ayikla } from 'lab/arac';

function matematik(kutu) {
    if (window.BengiMatematik && window.katex) {
        try { window.BengiMatematik.ciz(kutu); } catch { /* kaynak olduğu gibi kalır */ }
    }
}

/* Tam metni çizer (bitmiş mesaj, belge). */
export function ciz(metin) {
    if (!window.BengiBicim) return el('div', { sinif: 'a-bicim lb-duz' }, String(metin || ''));
    const k = window.BengiBicim.metin(String(metin || ''), matematik);
    if (k.matematik) k.matematik();
    return k;
}

/* Tek satır (başlık, iddia): **kalın**, `kod`, $formül$. */
export function satir(metin, etiket = 'span') {
    const s = el(etiket, { sinif: 'lb-satir' });
    if (window.BengiBicim && window.BengiBicim.satir) window.BengiBicim.satir(s, String(metin || ''));
    else s.textContent = String(metin || '');
    if (String(metin || '').indexOf('$') !== -1) matematik(s);
    return s;
}

/* Kod bloğu ya da $$ içinde olup olmadığımızı bilerek, güvenle bölünebilecek son paragraf sınırını bulur. */
export function kararliSinir(m) {
    let cit = false, blok = false, sinir = 0;
    const satirlar = m.split('\n');
    let konum = 0;
    for (let i = 0; i < satirlar.length; i++) {
        const s = satirlar[i];
        if (/^\s*```/.test(s)) cit = !cit;
        else if (!cit) {
            const say = (s.match(/(^|[^\\])\$\$/g) || []).length;
            if (say % 2) blok = !blok;
        }
        konum += s.length + 1;
        /* boş satır, ardından gelen satır da yazılmışsa (son satır hâlâ akıyor olabilir) */
        if (!cit && !blok && !s.trim() && i < satirlar.length - 1) sinir = konum;
    }
    return Math.min(sinir, m.length);
}

/* Akan kuyruk: açık kalmış bir kod çiti varsa ondan önceki kısım biçimlenir, kod düz metin olarak akar
 * (her karede önizleme çerçevesi kurulmasın diye). HTML çitinde "hazırlanıyor" kartı (BengiBicim.akisCiz). */
function kuyrukCiz(kalan) {
    const B = window.BengiBicim;
    const kap = el('div', { sinif: 'lb-canli' });
    const citler = [...kalan.matchAll(/^\s*```([\w+-]*)\s*$/gm)];
    if (citler.length % 2 === 1) {
        const son = citler[citler.length - 1];
        const once = kalan.slice(0, son.index);
        const dil = (son[1] || '').toLowerCase();
        if (once.trim()) kap.appendChild(ciz(B ? B.akis(once) : once));
        const kod = kalan.slice(son.index + son[0].length).replace(/^\n/, '');
        if (/^(html|htm|xhtml|svg)$/.test(dil) && B && B.akisCiz) {
            const h = el('div', { sinif: 'a-bicim' });
            B.akisCiz(h, '```' + dil + '\n' + kod);
            kap.appendChild(h);
        } else {
            kap.appendChild(el('pre', { sinif: 'a-kod lb-akan-kod', 'data-dil': dil || null }, el('code', null, kod)));
        }
        return kap;
    }
    const guvenli = B ? B.akis(kalan) : kalan;
    if (guvenli.trim()) kap.appendChild(ciz(guvenli));
    return kap;
}

/**
 * Akan metin çizici. kap içine: [kararlı kısım][kuyruk]. guncelle(metin) her çağrıldığında yalnız gerekeni çizer.
 * bitir(metin) tam ve tek seferlik çizim yapar.
 */
export class AkisCizici {
    constructor(kap) {
        this.kap = kap;
        this.kararli = el('div', { sinif: 'lb-kararli' });
        this.kuyruk = el('div', { sinif: 'lb-kuyruk' });
        kap.append(this.kararli, this.kuyruk);
        this.kararliUzunluk = 0;
    }
    guncelle(metin) {
        const m = String(metin || '');
        const s = kararliSinir(m);
        if (s > this.kararliUzunluk) {
            /* yeni tamamlanan paragrafları ekle (öncekilere dokunmadan) */
            const parca = m.slice(this.kararliUzunluk, s);
            if (parca.trim()) this.kararli.appendChild(ciz(parca));
            this.kararliUzunluk = s;
        }
        const kalan = m.slice(this.kararliUzunluk);
        this.kuyruk.replaceChildren(...ayikla(kuyrukCiz(kalan)));
    }
    bitir(metin) {
        this.kap.replaceChildren(...ayikla(ciz(metin)));
    }
}
