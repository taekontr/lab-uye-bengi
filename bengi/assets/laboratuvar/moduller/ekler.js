/* Laboratuvar: bilim ekleri ve yardımcı pencereler. Fiziksel sabitler (CODATA 2022), komut paleti (Ctrl+K),
 * klavye kısayolları, dosyalar, dışa aktarma (GET /disa-aktar ZIP). */
import { el, ikon, dugme, bildir, pencere, kopyala, boyut, sinirla, indirBlob, onayla, odakTuzagi, ayikla } from 'lab/arac';
import { S, yay, EFFORT } from 'lab/durum';
import { gpuGet, gpuSil, gpuBlob, bengi } from 'lab/api';
import { satir } from 'lab/bicim';

/* CODATA 2022 önerilen değerleri (NIST). "tam" = SI tanımı gereği kesin. */
const SABITLER = [
    ['Işık hızı (boşlukta)', 'c', '299792458', 'm s^{-1}', 'tam'],
    ['Planck sabiti', 'h', '6.62607015e-34', 'J Hz^{-1}', 'tam'],
    ['İndirgenmiş Planck sabiti', '\\hbar', '1.054571817e-34', 'J s', 'tam'],
    ['Temel yük', 'e', '1.602176634e-19', 'C', 'tam'],
    ['Boltzmann sabiti', 'k_B', '1.380649e-23', 'J K^{-1}', 'tam'],
    ['Avogadro sayısı', 'N_A', '6.02214076e23', 'mol^{-1}', 'tam'],
    ['Gaz sabiti', 'R', '8.314462618', 'J mol^{-1} K^{-1}', 'tam'],
    ['Faraday sabiti', 'F', '96485.33212', 'C mol^{-1}', 'tam'],
    ['Stefan–Boltzmann sabiti', '\\sigma', '5.670374419e-8', 'W m^{-2} K^{-4}', 'tam'],
    ['Wien yer değiştirme sabiti', 'b', '2.897771955e-3', 'm K', 'tam'],
    ['Elektronvolt', 'eV', '1.602176634e-19', 'J', 'tam'],
    ['Standart yer çekimi ivmesi', 'g_n', '9.80665', 'm s^{-2}', 'tam'],
    ['Kütle çekim sabiti', 'G', '6.67430e-11', 'm^{3} kg^{-1} s^{-2}', '0.00015e-11'],
    ['Boşluğun elektriksel geçirgenliği', '\\varepsilon_0', '8.8541878188e-12', 'F m^{-1}', '0.0000000014e-12'],
    ['Boşluğun manyetik geçirgenliği', '\\mu_0', '1.25663706127e-6', 'N A^{-2}', '0.00000000020e-6'],
    ['İnce yapı sabiti', '\\alpha', '7.2973525643e-3', '', '0.0000000011e-3'],
    ['Ters ince yapı sabiti', '\\alpha^{-1}', '137.035999177', '', '0.000000021'],
    ['Elektron kütlesi', 'm_e', '9.1093837139e-31', 'kg', '0.0000000028e-31'],
    ['Proton kütlesi', 'm_p', '1.67262192595e-27', 'kg', '0.00000000052e-27'],
    ['Nötron kütlesi', 'm_n', '1.67492750056e-27', 'kg', '0.00000000085e-27'],
    ['Atomik kütle sabiti', 'm_u', '1.66053906892e-27', 'kg', '0.00000000052e-27'],
    ['Rydberg sabiti', 'R_\\infty', '10973731.568157', 'm^{-1}', '0.000012'],
    ['Bohr yarıçapı', 'a_0', '5.29177210544e-11', 'm', '0.00000000082e-11'],
    ['Bohr magnetonu', '\\mu_B', '9.2740100657e-24', 'J T^{-1}', '0.0000000029e-24'],
    ['Klasik elektron yarıçapı', 'r_e', '2.8179403205e-15', 'm', '0.0000000013e-15'],
    ['Compton dalga boyu', '\\lambda_C', '2.42631023538e-12', 'm', '0.00000000076e-12'],
];

function bilimsel(s) {
    const m = String(s).match(/^(-?[\d.]+)e(-?\d+)$/);
    return m ? `${m[1]} \\times 10^{${m[2]}}` : String(s);
}

let sabitPanel = null;
export function sabitlerAc() {
    if (sabitPanel) { sabitPanel.kapat(); return; }
    const once = document.activeElement;
    const ara = el('input', { type: 'search', sinif: 'lg', placeholder: 'Ara: elektron, k_B, Planck…', 'aria-label': 'Sabitlerde ara' });
    const govde = el('div', { sinif: 'lsb-govde' });
    const kap = el('div', { sinif: 'lsb', role: 'dialog', 'aria-label': 'Fiziksel sabitler' },
        el('header', null, ikon('sabit'), el('b', null, 'Fiziksel sabitler'), el('small', null, 'CODATA 2022'),
            dugme('Kapat', 'kapat', () => kapat(), { yalnizIkon: true, sinif: 'ld-kucuk' })),
        ara, govde,
        el('footer', null, 'Değere dokun: sayıyı kopyalar. LaTeX düğmesi: formülü kopyalar. “tam” değerler SI tanımı gereği kesindir.'));
    const ciz = () => {
        const q = ara.value.trim().toLocaleLowerCase('tr');
        const liste = SABITLER.filter(s => !q || (s[0] + ' ' + s[1]).toLocaleLowerCase('tr').includes(q));
        govde.replaceChildren(...ayikla(...liste.map(([ad, sembol, deger, birim, belirsiz]) => {
            const latex = `${sembol} = ${bilimsel(deger)}${birim ? '\\ \\mathrm{' + birim.replace(/ /g, '\\,') + '}' : ''}`;
            return el('div', { sinif: 'lsb-satir' },
                el('div', { sinif: 'lsb-ad' }, satir('$' + sembol + '$'), el('span', null, ad)),
                el('button', { type: 'button', sinif: 'lsb-deger', title: 'Sayıyı kopyala', onclick: e => kopyala(deger, e.currentTarget) },
                    satir('$' + bilimsel(deger) + '$'), birim ? el('small', null, satir('$\\mathrm{' + birim.replace(/ /g, '\\,') + '}$')) : null),
                el('small', { sinif: 'lsb-belirsiz' }, belirsiz === 'tam' ? 'tam' : '± ' + belirsiz.replace(/e(-?\d+)$/, ' × 10^$1')),
                dugme('LaTeX', null, e => kopyala(latex, e.currentTarget), { sinif: 'ld-kucuk' }));
        })));
        if (!liste.length) govde.appendChild(el('p', { sinif: 'll-bos' }, 'Bulunamadı.'));
    };
    ara.addEventListener('input', ciz);
    const tus = e => { if (e.key === 'Escape') { e.preventDefault(); kapat(); } else if (e.key === 'Tab') odakTuzagi(kap, e); };
    kap.addEventListener('keydown', tus);
    document.body.appendChild(kap);
    ciz();
    ara.focus();
    function kapat() { kap.remove(); sabitPanel = null; if (once && once.focus) once.focus(); }
    sabitPanel = { kapat };
}

/* ---------------------------------------------------------------- komut paleti */
export function paletAc(komutlar) {
    const ara = el('input', { type: 'text', sinif: 'lpa-ara', placeholder: 'Komut ya da sohbet adı yaz…', 'aria-label': 'Komut ara', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'lpa-liste' });
    const liste = el('ul', { sinif: 'lpa-liste', role: 'listbox', id: 'lpa-liste' });
    let secili = 0, gorunen = [];
    const tum = () => [
        ...komutlar,
        ...S.sohbetler.slice(0, 200).map(s => ({ ad: s.veri.baslik || 'Yeni sohbet', ikon: 'sohbet', grup: 'Sohbet', fn: () => yay('sohbet-ac', s.kimlik) })),
    ];
    const ciz = () => {
        const q = ara.value.trim().toLocaleLowerCase('tr');
        gorunen = tum().filter(k => !q || puan(k.ad.toLocaleLowerCase('tr'), q) > 0)
            .sort((a, b) => q ? puan(b.ad.toLocaleLowerCase('tr'), q) - puan(a.ad.toLocaleLowerCase('tr'), q) : 0).slice(0, 40);
        secili = Math.min(secili, Math.max(0, gorunen.length - 1));
        liste.replaceChildren(...ayikla(...gorunen.map((k, i) => {
            const li = el('li', { role: 'option', id: 'lpa-' + i, 'aria-selected': String(i === secili), sinif: 'lpa-oge' },
                ikon(k.ikon || 'ileri'), el('span', null, k.ad), k.grup ? el('small', null, k.grup) : null, k.kisa ? el('kbd', null, k.kisa) : null);
            li.addEventListener('mousedown', e => { e.preventDefault(); calistir(k); });
            li.addEventListener('mousemove', () => { if (secili !== i) { secili = i; isaretle(); } });
            return li;
        })));
        if (!gorunen.length) liste.appendChild(el('li', { sinif: 'lpa-bos' }, 'Eşleşen komut yok.'));
        ara.setAttribute('aria-activedescendant', gorunen.length ? 'lpa-' + secili : '');
    };
    const isaretle = () => {
        [...liste.children].forEach((li, i) => li.setAttribute('aria-selected', String(i === secili)));
        const s = liste.children[secili];
        if (s) s.scrollIntoView({ block: 'nearest' });
        ara.setAttribute('aria-activedescendant', 'lpa-' + secili);
    };
    const p = pencere({ baslik: 'Komutlar', icerik: el('div', { sinif: 'lpa' }, ara, liste), sinif: 'lp-palet' });
    const calistir = k => { p.kapat(); setTimeout(() => k.fn(), 10); };
    ara.addEventListener('input', () => { secili = 0; ciz(); });
    ara.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown') { e.preventDefault(); secili = Math.min(gorunen.length - 1, secili + 1); isaretle(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); secili = Math.max(0, secili - 1); isaretle(); }
        else if (e.key === 'Enter') { e.preventDefault(); if (gorunen[secili]) calistir(gorunen[secili]); }
    });
    ciz();
    setTimeout(() => ara.focus(), 40);
}
function puan(metin, q) {
    if (metin.includes(q)) return 100 - metin.indexOf(q);
    let i = 0, p = 0;
    for (const h of q) { const j = metin.indexOf(h, i); if (j === -1) return 0; p += j === i ? 2 : 1; i = j + 1; }
    return p;
}

export function effortKomutlari(sec) {
    return EFFORT.map((e, i) => ({ ad: 'Düşünme düzeyi: ' + e.etiket, ikon: 'beyin', grup: e.aciklama, kisa: 'Alt ' + (i + 1), fn: () => { sec(e.ad); bildir('Düşünme düzeyi: ' + e.etiket, 'bilgi', 1600); } }));
}

/* ---------------------------------------------------------------- kısayollar */
export function kisayollarAc() {
    const K = [
        ['Ctrl + Enter', 'Gönder'], ['Esc', 'Çalışan yanıtı durdur'], ['/', 'Sohbetlerde ara'], ['Ctrl + K', 'Komutlar'],
        ['Ctrl + Shift + O', 'Yeni sohbet'], ['Ctrl + .', 'Tuval’i aç ya da kapat'], ['Ctrl + M', 'Matematik klavyesi'],
        ['Alt + 1…4', 'Düşünme düzeyi'], ['Ctrl + Shift + C', 'Son cevabı kopyala'], ['Shift + Enter', 'Defterde hücreyi çalıştır'],
        ['Ctrl + S', 'Defter hücresini ya da belgeyi kaydet'], ['F', '3B modeli ekrana sığdır'], ['M', '3B modelde ölçüm'], ['?', 'Bu liste'],
    ];
    pencere({ baslik: 'Klavye kısayolları', icerik: el('dl', { sinif: 'lky' }, ...K.flatMap(([t, a]) => [el('dt', null, ...t.split(' + ').flatMap((x, i) => i ? [' + ', el('kbd', null, x)] : [el('kbd', null, x)])), el('dd', null, a)])) });
}

/* ---------------------------------------------------------------- dosyalar */
export async function dosyalarAc() {
    const proje = S.aktif ? (S.sohbet && S.sohbet.ust) : S.yeniProje;
    const ad = proje ? ((S.projeler.find(p => p.kimlik === proje) || {}).veri || {}).ad : null;
    const kap = el('div', { sinif: 'ldo' }, el('p', { sinif: 'll-ipucu' }, 'Yükleniyor…'));
    pencere({ baslik: ad ? 'Dosyalar: ' + ad : 'Dosyalar', icerik: kap, genis: true });
    const ciz = async () => {
        const satirlar = [];
        try {
            if (S.kip === 'gpu') {
                const j = await gpuGet('/dosyalar' + (proje ? '?proje=' + encodeURIComponent(proje) : ''));
                (j.dosyalar || []).forEach(d => satirlar.push({ kaynak: 'gpu', d }));
            }
        } catch (e) { satirlar.push({ hata: e.message }); }
        try {
            const j = await bengi('dosyalar');
            (j.dosyalar || []).filter(d => d.durum !== 'gpu').forEach(d => satirlar.push({ kaynak: 'bengi', d }));
        } catch { /* Bengi'de bekleyen yok ya da uç kapalı */ }
        if (!satirlar.length) { kap.replaceChildren(...ayikla(el('p', { sinif: 'll-bos' }, 'Henüz dosya yok. Mesaj alanındaki ataşla ya da sürükleyip bırakarak ekleyebilirsin.'))); return; }
        kap.replaceChildren(...ayikla(el('table', { sinif: 'ldo-tablo' },
            el('thead', null, el('tr', null, el('th', null, 'Ad'), el('th', null, 'Boyut'), el('th', null, 'Durum'), el('th', null, ''))),
            el('tbody', null, ...satirlar.map(s => {
                if (s.hata) return el('tr', null, el('td', { colspan: 4, sinif: 'll-hata' }, s.hata));
                const d = s.d, v = d.veri || d;
                const durum = s.kaynak === 'bengi' ? (v.durum === 'hata' ? 'Hata' : 'Laboratuvar açılınca işlenecek')
                    : ({ hazir: 'Hazır', isleniyor: 'İşleniyor', bekliyor: 'Sırada', hata: 'Hata' }[v.durum] || v.durum);
                const sil = dugme('Sil', 'sil', async () => {
                    if (!await onayla(`“${sinirla(v.ad, 60)}” silinsin mi?`, { evet: 'Sil', tehlike: true })) return;
                    try { s.kaynak === 'gpu' ? await gpuSil('/dosyalar/' + encodeURIComponent(d.kimlik)) : await bengi('dosya_sil', { id: d.id }); ciz(); }
                    catch (e) { bildir(e.message, 'hata'); }
                }, { yalnizIkon: true, sinif: 'ld-kucuk' });
                const indir = s.kaynak === 'gpu' && v.yol ? dugme('İndir', 'indir', async () => {
                    try { const { blob, ad: a } = await gpuBlob('/dosyalar/' + encodeURIComponent(d.kimlik) + '/ham'); indirBlob(blob, a || v.ad); }
                    catch (e) { bildir(e.message, 'hata'); }
                }, { yalnizIkon: true, sinif: 'ld-kucuk' }) : null;
                return el('tr', null,
                    el('td', null, ikon('dosya'), el('span', { title: v.ad }, sinirla(v.ad, 60)), v.sayfa_sayisi ? el('small', null, ' ' + v.sayfa_sayisi + ' sayfa') : null),
                    el('td', null, boyut(v.boyut)),
                    el('td', { sinif: 'ldo-' + (v.durum || '') }, durum, v.hata ? el('small', null, ' ' + sinirla(v.hata, 80)) : null),
                    el('td', { sinif: 'ldo-d' }, indir, sil));
            })))));
    };
    ciz();
}

/* ---------------------------------------------------------------- dışa aktarma */
export async function disaAktar(proje) {
    if (S.kip !== 'gpu') return bildir('Dışa aktarma laboratuvar modeli açıkken çalışır.', 'uyari');
    bildir('Arşiv hazırlanıyor…', 'bilgi', 2500);
    try {
        const { blob, ad } = await gpuBlob('/disa-aktar' + (proje ? '?proje=' + encodeURIComponent(proje) : ''), { sure: 600000 });
        indirBlob(blob, ad || 'bengi-laboratuvar.zip');
        bildir('Arşiv indirildi (' + boyut(blob.size) + ').', 'tamam');
    } catch (e) { bildir(e.message, 'hata'); }
}


