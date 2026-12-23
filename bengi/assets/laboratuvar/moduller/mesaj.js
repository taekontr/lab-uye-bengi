/* Laboratuvar: tek bir mesajın görünümü (bitmiş ya da akan). Araç kartları metindeki konumlarına yerleşir
 * (AracKaydi.konum), doğrulama şeridi ve kaynaklar cevabın altında durur. */
import { el, ikon, dugme, sayi, kisaSayi, sure, kopyala, tamZaman, ansiTemizle, sinirla, kareBirlestir, ayikla } from 'lab/arac';
import { ciz, satir, AkisCizici } from 'lab/bicim';
import { S, EFFORT } from 'lab/durum';

const ARAC_IKON = {
    python: 'python', defter_oku: 'defter', lean: 'ispat', ispat: 'ispat', hakem: 'goz', arxiv_ara: 'kaynak',
    arxiv_getir: 'kaynak', literatur: 'kaynak', zbmath: 'kaynak', oeis: 'tablo', dlmf: 'kaynak', web_ara: 'web',
    web_oku: 'web', dosya_ara: 'dosya', dosya_kart: 'dosya', dosya_bolum: 'dosya', dosya_oku: 'dosya',
    denklem_bul: 'sigma', tuval_yaz: 'tuval', sahne_3d: 'kup', cad: 'kup', grafik: 'grafik', pdf_derle: 'belge',
    not_yaz: 'kalem', sonuc_ekle: 'tamam', beceri_ac: 'katman', alt_ajan: 'dal', bagimsiz_cozum: 'dal', sabitler: 'sabit',
};
export const ROZET = {
    hesaplandi: 'Hesaplandı', ispatlandi: 'İspatlandı', kismi: 'Kısmi', dogrulandi: 'Doğrulandı', kaynakli: 'Kaynaklı',
    dogrulanmadi: 'Doğrulanmadı', celiski: 'Çelişki',
};
/* Koruma notu: kendine zarar kategorisinde not yok, cevabın kendisi yeterince açık ve sıcak. */
const KORUMA = { kitle_imha: 'Güvenlik kuralı: bu isteğin bir kısmına cevap verilmedi.', cocuk_istismari: 'Güvenlik kuralı: bu isteğe cevap verilmedi.', kendine_zarar: null };
const effortAd = a => (EFFORT.find(e => e.ad === a) || {}).etiket || '';

export function rozet(ad, ek = '') {
    return el('span', { sinif: 'lr lr-' + ad + (ek ? ' ' + ek : '') }, ROZET[ad] || ad);
}

/* ================================================================ araç kartı */
export class AracKarti {
    constructor(k, eylem) {
        this.k = Object.assign({}, k);
        this.eylem = eylem || {};
        this.cikti = '';
        this.baslangic = performance.now();
        this.kok = el('div', { sinif: 'lak', veri: { durum: k.durum || 'calisiyor', ad: k.ad || '' } });
        this.bas = el('button', { type: 'button', sinif: 'lak-bas', 'aria-expanded': 'false' });
        this.govde = el('div', { sinif: 'lak-govde', hidden: true });
        this.bas.addEventListener('click', () => this.ac(this.govde.hidden));
        this.kok.append(this.bas, this.govde);
        this._bas();
        this._govde();
        if (this.k.durum === 'calisiyor' || !this.k.durum) {
            this.zaman = setInterval(() => this._sureYaz(), 250);
            if (this.k.ad === 'python' || this.k.ad === 'alt_ajan' || this.k.ad === 'bagimsiz_cozum') this.ac(true);
        }
        this._cizCikti = kareBirlestir(() => this._ciktiYaz(), 80);
    }
    ac(acik) {
        this.govde.hidden = !acik;
        this.bas.setAttribute('aria-expanded', String(!!acik));
        this.kok.classList.toggle('lak-acik', !!acik);
    }
    _bas() {
        const k = this.k;
        const calisiyor = !k.durum || k.durum === 'calisiyor';
        const durumIk = calisiyor ? el('span', { sinif: 'lak-donen', 'aria-label': 'Çalışıyor' })
            : ikon(k.durum === 'hata' ? 'hata' : 'tamam', 'lak-durum-ik');
        this.sureEl = el('span', { sinif: 'lak-sure' }, k.sure_ms != null ? sure(k.sure_ms) : '');
        this.bas.replaceChildren(...ayikla(
            el('span', { sinif: 'lak-ik' }, ikon(ARAC_IKON[k.ad] || 'ayar')),
            el('span', { sinif: 'lak-yazi' },
                el('b', null, calisiyor ? (k.baslik || k.ad) : (aracAd(k))),
                k.ozet ? el('span', { sinif: 'lak-ozet' }, sinirla(k.ozet, 160)) : null),
            k.rozet ? rozet(k.rozet) : null,
            this.sureEl, durumIk,
            ikon('asagi', 'lak-ok')));
        this.bas.setAttribute('aria-label', (k.baslik || k.ad) + (calisiyor ? ', çalışıyor' : k.durum === 'hata' ? ', hata' : ', bitti'));
    }
    _govde() {
        const k = this.k;
        const parca = [];
        const g = k.girdi || {};
        const kod = g.kod || g.kaynak || g.code || (k.ad === 'lean' || k.ad === 'ispat' ? g.lean || g.ifade : null);
        if (kod) parca.push(el('pre', { sinif: 'lak-kod' }, el('code', null, String(kod))));
        else if (g && Object.keys(g).length) {
            const satirlar = Object.entries(g).filter(([a]) => !a.startsWith('_')).map(([a, d]) =>
                el('div', { sinif: 'lak-girdi-s' }, el('span', null, a), el('code', null, sinirla(typeof d === 'string' ? d : JSON.stringify(d), 400))));
            if (satirlar.length) parca.push(el('div', { sinif: 'lak-girdi' }, satirlar));
        }
        this.ciktiEl = el('pre', { sinif: 'lak-cikti', 'aria-live': 'off' });
        if (k.cikti_kisa) this.ciktiEl.textContent = ansiTemizle(k.cikti_kisa);
        parca.push(this.ciktiEl);
        this.altEl = el('div', { sinif: 'lak-alt' });
        parca.push(this.altEl);
        this._alt();
        this.govde.replaceChildren(...ayikla(...parca));
        this.ciktiEl.hidden = !this.ciktiEl.textContent;
    }
    _alt() {
        const k = this.k;
        const d = [];
        if (k.tuval && this.eylem.tuvalAc) d.push(dugme('Tuval’de aç', 'tuval', () => this.eylem.tuvalAc(k.tuval), { sinif: 'ld-kucuk' }));
        if (this.cikti || k.cikti_kisa) d.push(dugme('Çıktıyı kopyala', 'kopyala', e => kopyala(this.cikti || k.cikti_kisa || '', e.currentTarget), { sinif: 'ld-kucuk' }));
        if (k.izinsiz) d.push(el('span', { sinif: 'lak-not' }, 'Bu araç bu görevde izinli değildi.'));
        this.altEl.replaceChildren(...ayikla(...d));
        this.altEl.hidden = !d.length;
    }
    _sureYaz() { this.sureEl.textContent = sure(Math.round(performance.now() - this.baslangic)); }
    ciktiEkle(parca, akis) {
        if (akis === 'stderr') this.hataVar = true;
        this.cikti += parca;
        if (this.cikti.length > 200000) this.cikti = '…\n' + this.cikti.slice(-150000);
        this._cizCikti();
    }
    _ciktiYaz() {
        const alt = this.ciktiEl.scrollHeight - this.ciktiEl.scrollTop - this.ciktiEl.clientHeight < 24;
        this.ciktiEl.textContent = ansiTemizle(this.cikti);
        this.ciktiEl.hidden = !this.cikti;
        this.ciktiEl.classList.toggle('lak-stderr', !!this.hataVar);
        if (alt) this.ciktiEl.scrollTop = this.ciktiEl.scrollHeight;
    }
    bitti(v) {
        clearInterval(this.zaman);
        Object.assign(this.k, v);
        this.kok.dataset.durum = v.durum || 'tamam';
        this._bas();
        this._alt();
        if (v.durum !== 'hata' && this.k.ad !== 'python') this.ac(false);
        if (v.durum === 'hata') this.ac(true);
    }
    durdur() { clearInterval(this.zaman); }
}
function aracAd(k) {
    if (k.baslik) return k.baslik.replace(/ çalışıyor$| yapılıyor$| aranıyor$/, '');
    const ad = { python: 'Python', lean: 'Lean', ispat: 'İspat', hakem: 'Hakem', web_ara: 'Web araması', web_oku: 'Sayfa okundu',
        arxiv_ara: 'arXiv araması', literatur: 'Literatür', grafik: 'Grafik', tuval_yaz: 'Tuval', cad: 'CAD', sahne_3d: '3D sahne',
        pdf_derle: 'PDF', sonuc_ekle: 'Sonuç defteri', not_yaz: 'Proje notu', alt_ajan: 'Alt ajan', sabitler: 'Sabitler' };
    return ad[k.ad] || k.ad;
}

/* ================================================================ doğrulama şeridi */
export function dogrulamaCiz(d) {
    if (d && d.durum === 'calisiyor') {
        return el('div', { sinif: 'ldg ldg-bekliyor', role: 'status' }, ikon('ispat'),
            el('b', null, 'Doğrulama'), el('span', null, 'İddialar araçlarla denetleniyor'));
    }
    if (!d || !Array.isArray(d.iddialar) || !d.iddialar.length) return null;
    const say = {};
    d.iddialar.forEach(i => { say[i.durum] = (say[i.durum] || 0) + 1; });
    const sorunlu = (say.celiski || 0) + (say.dogrulanmadi || 0);
    const kap = el('details', { sinif: 'ldg' + (say.celiski ? ' ldg-celiski' : sorunlu ? ' ldg-eksik' : ' ldg-temiz') });
    if (sorunlu) kap.open = true;
    const ozet = el('summary', { sinif: 'ldg-ozet' },
        ikon(say.celiski ? 'uyari' : sorunlu ? 'bilgi' : 'ispat'),
        el('b', null, 'Doğrulama'),
        ...['dogrulandi', 'hesaplandi', 'ispatlandi', 'kaynakli', 'dogrulanmadi', 'celiski'].filter(a => say[a])
            .map(a => el('span', { sinif: 'ldg-say lr-' + a }, say[a] + ' ' + ROZET[a].toLocaleLowerCase('tr'))),
        ikon('asagi', 'ldg-ok'));
    kap.appendChild(ozet);
    const liste = el('ol', { sinif: 'ldg-liste' });
    const sira = { celiski: 0, dogrulanmadi: 1, kaynakli: 2, hesaplandi: 3, dogrulandi: 4, ispatlandi: 5 };
    [...d.iddialar].sort((a, b) => (sira[a.durum] ?? 5) - (sira[b.durum] ?? 5)).forEach(i => {
        const li = el('li', { sinif: 'ldg-oge ldg-' + i.durum },
            rozet(i.durum),
            el('div', { sinif: 'ldg-metin' }, satir(i.metin || ''),
                i.kanit || i.arac ? el('small', null, [i.arac ? '(' + i.arac + ') ' : '', i.kanit ? sinirla(i.kanit, 600) : ''].join('')) : null));
        liste.appendChild(li);
    });
    kap.appendChild(liste);
    if (sorunlu) kap.appendChild(el('p', { sinif: 'ldg-not' },
        say.celiski ? 'Çelişen iddiaları kullanmadan önce kendin kontrol et.' : 'Doğrulanmamış iddialar tahmin olabilir; önemliyse hesaplat ya da kaynak iste.'));
    return kap;
}

/* ================================================================ kaynaklar */
export function kaynaklarCiz(parcalar, eylem) {
    if (!parcalar || !parcalar.length) return null;
    const tekil = [];
    const gor = new Set();
    parcalar.forEach(p => {
        const a = (p.dosya || p.ad) + '|' + (p.sayfa || '') + '|' + (p.denklem || '');
        if (!gor.has(a)) { gor.add(a); tekil.push(p); }
    });
    const kap = el('div', { sinif: 'lks' }, el('span', { sinif: 'lks-bas' }, ikon('kaynak'), 'Kaynaklar'));
    tekil.slice(0, 12).forEach((p, i) => {
        const b = el('button', { type: 'button', sinif: 'lks-oge', title: sinirla(p.metin || '', 300) },
            el('span', { sinif: 'lks-no' }, String(i + 1)),
            el('span', null, sinirla(p.ad || 'Kaynak', 48)),
            p.sayfa ? el('small', null, 's. ' + p.sayfa) : null,
            p.denklem ? el('small', null, '(' + p.denklem + ')') : null);
        b.addEventListener('click', () => eylem && eylem.kaynakAc && eylem.kaynakAc(p));
        kap.appendChild(b);
    });
    if (tekil.length > 12) kap.appendChild(el('span', { sinif: 'lks-fazla' }, '+' + (tekil.length - 12)));
    return kap;
}

/* ================================================================ mesaj */
function govdeCiz(govde, icerik, araclar, eylem, kartlar) {
    const sirali = [...(araclar || [])].sort((a, b) => (a.konum ?? 1e9) - (b.konum ?? 1e9));
    let bas = 0;
    const m = String(icerik || '');
    for (const a of sirali) {
        const k = Math.max(bas, Math.min(m.length, a.konum ?? m.length));
        if (m.slice(bas, k).trim()) govde.appendChild(ciz(m.slice(bas, k)));
        const kart = new AracKarti(a, eylem);
        if (kartlar) kartlar.set(a.id, kart);
        govde.appendChild(kart.kok);
        bas = k;
    }
    if (m.slice(bas).trim()) govde.appendChild(ciz(m.slice(bas)));
}

function altCubuk(m, eylem, asistan) {
    const v = m.veri || {};
    const meta = [];
    if (asistan) {
        if (v.effort) meta.push(effortAd(v.effort));
        if (v.sure_ms) meta.push(sure(v.sure_ms));
        const ku = v.kullanim || {};
        if (ku.cikti) meta.push(kisaSayi(ku.cikti) + ' token');
        if (v.model === 'yedek' || m.kaynak === 'bengi') meta.push('yedek model');
        if ((v.araclar || []).some(a => a.rozet === 'hesaplandi')) meta.push('__hesap');
    }
    const kap = el('div', { sinif: 'lm-alt' });
    const eyl = el('div', { sinif: 'lm-eylem' });
    eyl.appendChild(dugme('Kopyala', 'kopyala', e => kopyala(v.icerik || '', e.currentTarget), { yalnizIkon: true }));
    if (!S.salt) {
        if (!asistan && eylem.duzenle) eyl.appendChild(dugme('Düzenle', 'kalem', () => eylem.duzenle(m), { yalnizIkon: true }));
        if (asistan && eylem.yeniden) eyl.appendChild(dugme('Yeniden üret', 'yenile', () => eylem.yeniden(m), { yalnizIkon: true }));
        if (eylem.dal) eyl.appendChild(dugme('Buradan dal aç', 'dal', () => eylem.dal(m), { yalnizIkon: true }));
    }
    kap.appendChild(eyl);
    if (meta.length) {
        kap.appendChild(el('span', { sinif: 'lm-meta', title: tamZaman(m.guncelleme) },
            meta.map((x, i) => x === '__hesap' ? rozet('hesaplandi', 'lr-kucuk') : el('span', null, (i ? '· ' : '') + x))));
    }
    return kap;
}

function dusunceKutusu(metin, tok, sn, canli) {
    const d = el('details', { sinif: 'ldu' + (canli ? ' ldu-canli' : '') });
    const ozet = el('summary', { sinif: 'ldu-ozet' });
    const govde = el('div', { sinif: 'ldu-govde' });
    d.append(ozet, govde);
    const yaz = (m, t, s, c) => {
        const parca = [];
        parca.push(c ? 'Düşünüyor' : 'Düşündü');
        if (s) parca.push(Math.round(s) + ' sn');
        if (t) parca.push(sayi(t) + ' token');
        ozet.replaceChildren(...ayikla(ikon('beyin'), el('span', null, parca.join(' · ')), c ? el('span', { sinif: 'ldu-nokta' }) : null, ikon('asagi', 'ldu-ok')));
        govde.textContent = m || '';
    };
    yaz(metin, tok, sn, canli);
    d.yaz = yaz;
    return d;
}

function sistemKarti(m) {
    const v = m.veri || {};
    if (v.kart === 'gece_raporu') {
        return el('section', { sinif: 'lm-rapor', 'aria-label': 'Sabah raporu' },
            el('header', null, ikon('ay'), el('b', null, 'Sabah raporu'), el('small', null, tamZaman(m.guncelleme))),
            ciz(v.icerik || ''));
    }
    return el('div', { sinif: 'lm-sistem' }, ikon('bilgi'), ciz(v.icerik || ''));
}

export function mesajCiz(m, eylem = {}) {
    const v = m.veri || {};
    if (v.rol === 'sistem') return sistemKarti(m);
    const asistan = v.rol === 'asistan';
    const kok = el('article', { sinif: 'lm ' + (asistan ? 'lm-asistan' : 'lm-kullanici'), veri: { kimlik: m.kimlik }, 'aria-label': asistan ? 'Laboratuvar cevabı' : 'Senin mesajın' });
    if (!asistan) {
        const balon = el('div', { sinif: 'lm-balon' }, ciz(v.icerik || ''));
        if (v.ekler && v.ekler.length) balon.prepend(el('div', { sinif: 'lm-ekler' }, v.ekler.map(e => {
            const d = (S.dosyaAd && S.dosyaAd[e]) || 'Ek dosya';
            return el('span', { sinif: 'lm-ek' }, ikon('dosya'), sinirla(d, 40));
        })));
        kok.append(balon, altCubuk(m, eylem, false));
        return kok;
    }
    if (v.dusunce) kok.appendChild(dusunceKutusu(v.dusunce, (v.kullanim || {}).dusunce || Math.round(v.dusunce.length / 4), v.dusunce_ms ? v.dusunce_ms / 1000 : 0, false));
    const govde = el('div', { sinif: 'lm-govde' });
    kok.kartlar = new Map();
    govdeCiz(govde, v.icerik, v.araclar, eylem, kok.kartlar);
    kok.appendChild(govde);
    if (v.durum === 'durdu') kok.appendChild(el('p', { sinif: 'lm-durum' }, ikon('dur'), 'Durduruldu'));
    if (v.durum === 'hata' && !v.icerik) kok.appendChild(el('p', { sinif: 'lm-durum lm-durum-hata' }, ikon('hata'), 'Cevap tamamlanamadı.'));
    const dg = dogrulamaCiz(v.dogrulama);
    if (dg) kok.appendChild(dg);
    const ks = kaynaklarCiz(v.kaynaklar, eylem);
    if (ks) kok.appendChild(ks);
    kok.appendChild(altCubuk(m, eylem, true));
    return kok;
}

/* ================================================================ akan mesaj */
export class CanliMesaj {
    constructor(eylem) {
        this.eylem = eylem;
        this.metin = '';
        this.dusunce = '';
        this.kartlar = new Map();
        this.kaynaklar = [];
        this.kok = el('article', { sinif: 'lm lm-asistan lm-canli', 'aria-label': 'Laboratuvar cevabı yazılıyor', 'aria-busy': 'true' });
        this.notlar = el('div', { sinif: 'lm-notlar' });
        this.govde = el('div', { sinif: 'lm-govde' });
        this.bekle = el('div', { sinif: 'lm-bekle' }, el('span', { sinif: 'lm-imlec' }), el('span', { sinif: 'lm-bekle-yazi' }, 'Hazırlanıyor'));
        this.kok.append(this.notlar, this.govde, this.bekle);
        this.segmentBasla();
        this.ciz = kareBirlestir(() => this.cizici.guncelle(this.metin.slice(this.segBas)), 60);
        this.dusunceCiz = kareBirlestir(() => this._dusunceYaz(), 120);
    }
    segmentBasla() {
        this.segBas = this.metin.length;
        const kap = el('div', { sinif: 'lm-seg' });
        this.govde.appendChild(kap);
        this.cizici = new AkisCizici(kap);
    }
    segmentBitir() {
        const m = this.metin.slice(this.segBas);
        if (m.trim()) this.cizici.bitir(m); else this.cizici.kap.remove();
    }
    bekleYaz(yazi) {
        if (!this.bekle) return;
        this.bekle.querySelector('.lm-bekle-yazi').textContent = yazi;
    }
    sira(v) {
        this.bekleYaz(v.konum ? `Sıradasın: ${v.konum}. sıra` + (v.neden ? ' · ' + v.neden : '') : 'Sırada bekliyor');
        this.bekle.classList.add('lm-bekle-sira');
    }
    basla() { this.bekleYaz('Düşünüyor'); this.bekle.classList.remove('lm-bekle-sira'); }
    dusunceEkle(p) {
        if (!this.dusKutu) {
            this.dusBas = performance.now();
            this.dusKutu = dusunceKutusu('', 0, 0, true);
            this.kok.insertBefore(this.dusKutu, this.govde);
            this.dusSaat = setInterval(() => this.dusunceCiz(), 1000);
        }
        this.dusunce += p;
        this.dusunceCiz();
    }
    _dusunceYaz() {
        if (!this.dusKutu) return;
        const sn = ((this.dusBit || performance.now()) - this.dusBas) / 1000;
        this.dusKutu.yaz(this.dusunce, Math.round(this.dusunce.length / 4), sn, !this.dusBit);
        if (this.dusKutu.open) { const g = this.dusKutu.querySelector('.ldu-govde'); g.scrollTop = g.scrollHeight; }
    }
    _dusunceKapat() {
        if (this.dusKutu && !this.dusBit) {
            this.dusBit = performance.now();
            clearInterval(this.dusSaat);
            this.dusKutu.classList.remove('ldu-canli');
            this._dusunceYaz();
        }
    }
    metinEkle(p) {
        this._dusunceKapat();
        if (this.bekle) { this.bekle.remove(); this.bekle = null; }
        this.metin += p;
        this.ciz();
    }
    arac(v) {
        this._dusunceKapat();
        if (this.bekle) this.bekleYaz(v.baslik || 'Araç çalışıyor');
        this.segmentBitir();
        const kart = new AracKarti({ id: v.id, ad: v.ad, girdi: v.girdi, baslik: v.baslik, durum: 'calisiyor', konum: this.metin.length }, this.eylem);
        this.kartlar.set(v.id, kart);
        this.govde.appendChild(kart.kok);
        this.segmentBasla();
        if (this.bekle) this.kok.appendChild(this.bekle);
    }
    aracCikti(v) { const k = this.kartlar.get(v.id); if (k) k.ciktiEkle(v.parca || '', v.akis); }
    aracBitti(v) {
        const k = this.kartlar.get(v.id);
        if (k) k.bitti(v);
        if (this.bekle) this.bekleYaz('Düşünüyor');
    }
    kaynak(v) {
        this.kaynaklar.push(...(v.parcalar || []));
        const eski = this.kok.querySelector(':scope > .lks');
        const yeni = kaynaklarCiz(this.kaynaklar, this.eylem);
        if (eski) eski.replaceWith(yeni); else this.kok.appendChild(yeni);
    }
    not(tur, metin) {
        this.notlar.appendChild(el('div', { sinif: 'lm-not lm-not-' + tur, role: 'note' }, ikon(tur === 'koruma' ? 'ispat' : 'bilgi'), el('span', null, metin)));
    }
    koruma(v) {
        const n = v.kategori in KORUMA ? KORUMA[v.kategori] : 'Güvenlik kuralı: bu isteğe cevap verilmedi.';
        if (n) this.not('koruma', n);
    }
    dogrulama(v) {
        const eski = this.kok.querySelector(':scope > .ldg');
        const yeni = dogrulamaCiz(v);
        if (!yeni) { if (eski) eski.remove(); return; }
        if (eski) eski.replaceWith(yeni); else this.govde.after(yeni);
    }
    hata(v) {
        this._dusunceKapat();
        if (this.bekle) { this.bekle.remove(); this.bekle = null; }
        const p = el('div', { sinif: 'lm-hata', role: 'alert' }, ikon('hata'), el('span', null, v.mesaj || 'Bir hata oldu.'));
        if (this.eylem.tekrar && v.kod !== 'iptal') p.appendChild(dugme('Tekrar dene', 'yenile', () => this.eylem.tekrar(), { sinif: 'ld-kucuk' }));
        this.kok.appendChild(p);
    }
    kopuk() {
        this.bekleYaz('Bağlantı koptu; yanıt sunucuda sürüyor, yeniden bağlanıyor');
        if (!this.bekle) {
            this.bekle = el('div', { sinif: 'lm-bekle lm-bekle-sira' }, el('span', { sinif: 'lm-imlec' }), el('span', { sinif: 'lm-bekle-yazi' }, 'Bağlantı koptu; yanıt sunucuda sürüyor, yeniden bağlanıyor'));
            this.kok.appendChild(this.bekle);
        }
    }
    bitir() {
        this._dusunceKapat();
        clearInterval(this.dusSaat);
        this.kartlar.forEach(k => k.durdur());
        this.segmentBitir();
        if (this.bekle) { this.bekle.remove(); this.bekle = null; }
        this.kok.classList.remove('lm-canli');
        this.kok.removeAttribute('aria-busy');
    }
}
