/* Laboratuvar: gece görevleri. Beş alan (hedef, sınırlar, bitti sayılma ölçütü, durma kuralları, uyanma saati), şablonlar,
 * plan gelince onay, çalışan görevlerin durumu, sabah raporu şeridi. Yalnız anahtarında gece izni olanlara görünür. */
import { el, ikon, dugme, bildir, pencere, tamZaman, sinirla, onayla, yerel, sure, ayikla } from 'lab/arac';
import { S, yay, dinle, geceIzni } from 'lab/durum';
import { gpuGet, gpuPost } from 'lab/api';
import { sohbetAc, serit } from 'lab/sohbet';

const DURUM = {
    planlaniyor: ['Plan hazırlanıyor', 'saat'], onay_bekliyor: ['Onayını bekliyor', 'bilgi'], calisiyor: ['Çalışıyor', 'oynat'],
    bitti: ['Bitti', 'tamam'], durdu: ['Durdu', 'dur'], hata: ['Hata', 'hata'],
};
const ADIM = { bekliyor: 'Sırada', calisiyor: 'Çalışıyor', bitti: 'Bitti', tamam: 'Bitti', hata: 'Hata', atlandi: 'Atlandı', durdu: 'Durdu' };
const SABLONLAR = [
    { ad: 'Literatür taraması', hedef: 'Şu konudaki son beş yılın önemli makalelerini bul, her birini iki cümleyle özetle ve aralarındaki ilişkiyi bir haritada göster: ', bitti: 'En az 10 kaynaklı makale; her biri için kimlik, yıl, ana sonuç. Sonunda açık sorular listesi.', sinir: 'Yalnız hakemli yayınlar ve arXiv. Kaynağı olmayan iddia yazma.' },
    { ad: 'Sayısal deney', hedef: 'Şu modeli farklı parametrelerle sayısal olarak çöz, sonuçları grafiklerle karşılaştır: ', bitti: 'Her parametre için yakınsama kontrolü yapılmış sonuç, hata çubuklu grafik ve tekrar üretilebilir defter.', sinir: 'Tek çalıştırma en çok 10 dakika. Sonuçları sonuç defterine yaz.' },
    { ad: 'İspat denemesi', hedef: 'Şu önermeyi Lean 4 ile ispatlamaya çalış; olmazsa nerede takıldığını yaz: ', bitti: 'sorry içermeyen ve Lean’in kabul ettiği ispat ya da takılan adımların açık listesi.', sinir: 'Mathlib dışı aksiyom ekleme.' },
    { ad: 'Türetme kontrolü', hedef: 'Şu türetmeyi adım adım kontrol et, her adımı SymPy ile doğrula, hatalı adımları işaretle: ', bitti: 'Her adım için doğrulandı ya da hatalı etiketi; hatalıysa düzeltilmiş hali.', sinir: '' },
];

let yoklama = null;

export async function gorevleriYukle() {
    if (!geceIzni() || S.kip !== 'gpu') return;
    try {
        const j = await gpuGet('/gece');
        S.gorevler = j.gorevler || [];
        yay('gece');
        raporSeridi();
        const calisan = S.gorevler.some(g => ['planlaniyor', 'onay_bekliyor', 'calisiyor'].includes(g.veri.durum));
        clearTimeout(yoklama);
        yoklama = setTimeout(gorevleriYukle, calisan ? 20000 : 120000);
    } catch { clearTimeout(yoklama); yoklama = setTimeout(gorevleriYukle, 60000); }
}

function raporSeridi() {
    const okunmamis = S.gorevler.filter(g => g.veri.rapor && g.veri.sohbet && !(yerel.al('rapor-' + g.veri.sohbet, 0) >= Date.parse(g.veri.bitis || g.guncelleme || 0)));
    if (!okunmamis.length) { serit('rapor', null); return; }
    const g = okunmamis[0];
    serit('rapor', `Sabah raporu hazır: ${sinirla(g.veri.hedef, 70)}`, {
        tur: 'bilgi', eylem: { metin: 'Raporu aç', fn: () => { serit('rapor', null); sohbetAc(g.veri.sohbet); } },
    });
}
dinle('rapor-goruldu', () => setTimeout(raporSeridi, 50));

export function geceAc() {
    if (S.kip !== 'gpu') return bildir('Uzun görevler laboratuvar modeli açıkken kurulur.', 'uyari');
    const liste = el('div', { sinif: 'lgc-liste' });
    const form = formCiz();
    const icerik = el('div', { sinif: 'lgc' }, el('section', { sinif: 'lgc-sol', 'aria-label': 'Görevler' }, el('h3', null, 'Görevler'), liste), el('section', { sinif: 'lgc-sag', 'aria-label': 'Yeni gece görevi' }, el('h3', null, 'Yeni görev'), form.kok));
    const p = pencere({ baslik: 'Uzun görevler (gece modu)', icerik, genis: true, sinif: 'lp-gece', kapaninca: () => { clearInterval(z); kapat(); } });
    const ciz = () => listeCiz(liste, p);
    const kapat = dinle('gece', ciz);
    ciz();
    gorevleriYukle();
    const z = setInterval(gorevleriYukle, 15000);
    form.gonderildi = () => { gorevleriYukle(); };
}

function listeCiz(kap, p) {
    const g = [...S.gorevler].sort((a, b) => String(b.guncelleme).localeCompare(String(a.guncelleme)));
    if (!g.length) { kap.replaceChildren(...ayikla(el('p', { sinif: 'lgc-bos' }, 'Henüz uzun görev yok. Saatler sürecek bir araştırmayı tek seferde ver: alt ajanlara bölünüp yürür, istersen uyurken de çalışır ve rapor hazır olunca haber verir.'))); return; }
    kap.replaceChildren(...ayikla(...g.map(x => gorevKarti(x, p))));
}

function gorevKarti(g, p) {
    const v = g.veri;
    const [dAd, dIk] = DURUM[v.durum] || [v.durum, 'bilgi'];
    const plan = v.plan || [];
    const bitmis = plan.filter(a => ['bitti', 'tamam', 'hata', 'atlandi'].includes(a.durum)).length;
    const kart = el('article', { sinif: 'lgc-kart lgc-' + v.durum },
        el('header', null, el('span', { sinif: 'lgc-durum' }, ikon(dIk), dAd), v.uyanma ? el('small', null, 'Uyanma: ' + tamZaman(v.uyanma)) : null),
        el('p', { sinif: 'lgc-hedef' }, sinirla(v.hedef, 260)));
    if (plan.length) {
        kart.appendChild(el('div', { sinif: 'lgc-ilerleme', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': plan.length, 'aria-valuenow': bitmis },
            el('span', { stil: { width: (plan.length ? bitmis / plan.length * 100 : 0) + '%' } })));
        const ol = el('ol', { sinif: 'lgc-plan' }, ...plan.map(a => el('li', { sinif: 'lgc-adim-' + a.durum },
            el('span', { sinif: 'lgc-adim-d' }, ADIM[a.durum] || a.durum), el('span', null, a.baslik || sinirla(a.gorev, 90)),
            a.neden ? el('small', null, a.neden) : null)));
        kart.appendChild(v.durum === 'onay_bekliyor' ? ol : el('details', null, el('summary', null, `Plan: ${plan.length} adım, ${bitmis} tamam`), ol));
    }
    const meta = [];
    if (v.adim_sayisi) meta.push(v.adim_sayisi + ' adım');
    if (v.kullanim && (v.kullanim.cikti || v.kullanim.girdi)) meta.push(Math.round(((v.kullanim.girdi || 0) + (v.kullanim.cikti || 0)) / 1000) + ' bin token');
    if (v.baslangic) meta.push('başladı ' + tamZaman(v.baslangic));
    if (v.bitis && v.baslangic) meta.push(sure(Date.parse(v.bitis) - Date.parse(v.baslangic)));
    if (meta.length) kart.appendChild(el('small', { sinif: 'lgc-meta' }, meta.join(' · ')));
    if (v.neden && ['durdu', 'hata'].includes(v.durum)) kart.appendChild(el('p', { sinif: 'lgc-neden' }, v.neden));
    const d = el('div', { sinif: 'lgc-d' });
    if (v.durum === 'onay_bekliyor' || (v.durum === 'planlaniyor' && plan.length)) d.appendChild(dugme('Planı onayla ve başlat', 'oynat', async () => {
        try { await gpuPost(`/gece/${encodeURIComponent(g.kimlik)}/onayla`, {}); bildir('Uzun görev başladı.', 'tamam'); gorevleriYukle(); }
        catch (e) { bildir(e.message, 'hata'); }
    }, { sinif: 'ld-ana ld-kucuk' }));
    if (['planlaniyor', 'onay_bekliyor', 'calisiyor'].includes(v.durum)) d.appendChild(dugme('Durdur', 'dur', async () => {
        if (!await onayla('Uzun görev durdurulsun mu? O ana kadarki sonuçlar raporlanır.', { evet: 'Durdur', tehlike: true })) return;
        try { await gpuPost(`/gece/${encodeURIComponent(g.kimlik)}/durdur`, {}); gorevleriYukle(); }
        catch (e) { bildir(e.message, 'hata'); }
    }, { sinif: 'ld-kucuk' }));
    if (v.sohbet) d.appendChild(dugme(v.rapor ? 'Raporu aç' : 'Sohbeti aç', v.rapor ? 'ay' : 'sohbet', () => { p.kapat(); sohbetAc(v.sohbet); yay('liste-kapat'); }, { sinif: 'ld-kucuk' }));
    kart.appendChild(d);
    return kart;
}

function yarinSaat(s) {
    const [h, m] = s.split(':').map(Number);
    const t = new Date();
    t.setHours(h, m, 0, 0);
    if (t.getTime() <= Date.now() + 30 * 60000) t.setDate(t.getDate() + 1);
    return t;
}

function formCiz() {
    const proje = el('select', { sinif: 'lg' }, el('option', { value: '' }, 'Projesiz'), ...S.projeler.map(p => el('option', { value: p.kimlik, selected: (S.sohbet && S.sohbet.ust === p.kimlik) || null }, p.veri.ad)));
    const hedef = el('textarea', { sinif: 'lg', rows: 4, required: true, placeholder: 'Ne bitmiş olsun? Ne kadar somut, o kadar iyi.' });
    const sinirMetin = el('textarea', { sinif: 'lg', rows: 2, placeholder: 'Yapmaması gerekenler, kullanmaması gereken kaynaklar…' });
    const sureSa = el('input', { sinif: 'lg', type: 'number', min: 0.5, max: 48, step: 0.5, value: 8, 'aria-label': 'En çok süre (saat)' });
    const token = el('input', { sinif: 'lg', type: 'number', min: 0, step: 100000, placeholder: 'sınırsız', 'aria-label': 'Token bütçesi' });
    const bitti = el('textarea', { sinif: 'lg', rows: 2, placeholder: 'Görev ne zaman bitmiş sayılır?' });
    const ayniHata = el('input', { sinif: 'lg', type: 'number', min: 1, max: 20, value: 3, 'aria-label': 'Aynı hata kaç kez tekrarlanırsa dursun' });
    const sonucsuz = el('input', { sinif: 'lg', type: 'number', min: 10, max: 600, value: 45, 'aria-label': 'Kaç dakika yeni sonuç çıkmazsa dursun' });
    const uyanma = el('input', { sinif: 'lg', type: 'time', value: '', 'aria-label': 'Rapor saati' });
    const uyanmaYazi = el('small', { sinif: 'lgc-uyanma' });
    const uyanmaGuncelle = () => {
        if (!uyanma.value) { uyanmaYazi.textContent = 'Boş bırakırsan görev bitince rapor hazır olur. Uyuyacaksan uyanma saatini yaz.'; return; }
        const t = yarinSaat(uyanma.value); uyanmaYazi.textContent = t.toLocaleString('tr-TR', { weekday: 'long', hour: '2-digit', minute: '2-digit' }) + ' rapor hazır olur';
    };
    uyanma.addEventListener('input', uyanmaGuncelle);
    uyanmaGuncelle();
    const onay = el('input', { type: 'checkbox', checked: true });
    const sablon = el('div', { sinif: 'lgc-sablon' }, el('span', null, 'Şablon:'), ...SABLONLAR.map(s => dugme(s.ad, null, () => {
        hedef.value = s.hedef; bitti.value = s.bitti; sinirMetin.value = s.sinir; hedef.focus(); hedef.setSelectionRange(hedef.value.length, hedef.value.length);
    }, { sinif: 'ld-kucuk ld-cip' })));
    const gonder = dugme('Görevi kur', 'ay', async () => {
        if (!hedef.value.trim()) { hedef.focus(); bildir('Bir hedef yaz.', 'uyari'); return; }
        gonder.disabled = true;
        try {
            const govde = {
                proje: proje.value || null,
                hedef: hedef.value.trim(),
                sinirlar: { sure_dk: Math.round((+sureSa.value || 8) * 60), token: token.value ? +token.value : null, metin: sinirMetin.value.trim() || null },
                bitti_olcutu: bitti.value.trim(),
                durma: { ayni_hata: +ayniHata.value || 3, sonucsuz_dk: +sonucsuz.value || 45 },
                uyanma: uyanma.value ? yarinSaat(uyanma.value).toISOString() : null,
                onay: onay.checked,
            };
            await gpuPost('/gece', govde);
            bildir(onay.checked ? 'Görev kuruldu; plan hazır olunca burada onayını bekleyecek.' : 'Görev kuruldu ve başlıyor.', 'tamam', 5000);
            hedef.value = ''; bitti.value = ''; sinirMetin.value = '';
            nesne.gonderildi && nesne.gonderildi();
        } catch (e) { bildir(e.message, 'hata'); }
        finally { gonder.disabled = false; }
    }, { sinif: 'ld-ana' });
    const alan = (etiket, ...g) => el('label', { sinif: 'lg-etiket' }, el('span', null, etiket), ...g);
    const kok = el('form', { sinif: 'lp-form lgc-form', onsubmit: e => { e.preventDefault(); gonder.click(); } },
        sablon,
        alan('Proje', proje),
        alan('1. Hedef', hedef),
        el('fieldset', { sinif: 'lgc-alanlar' }, el('legend', null, '2. Sınırlar'),
            el('div', { sinif: 'lgc-ikili' }, alan('En çok süre (saat)', sureSa), alan('Token bütçesi', token)), sinirMetin),
        alan('3. Bitti sayılma ölçütü', bitti),
        el('fieldset', { sinif: 'lgc-alanlar' }, el('legend', null, '4. Durma kuralları'),
            el('div', { sinif: 'lgc-ikili' }, alan('Aynı hata tekrarı', ayniHata), alan('Sonuçsuz dakika', sonucsuz)),
            el('small', null, 'Sınır dışı bir adım ya da bütçe aşımı da durdurur. Takılınca nedenini yazıp sıradaki alt göreve geçer.')),
        el('div', { sinif: 'lgc-ikili' }, alan('5. Rapor saati (isteğe bağlı)', uyanma, uyanmaYazi),
            el('label', { sinif: 'lg-onay' }, onay, el('span', null, 'Plan hazır olunca önce bana göster'))),
        el('div', { sinif: 'lgc-gonder' }, gonder));
    const nesne = { kok, gonderildi: null };
    return nesne;
}
