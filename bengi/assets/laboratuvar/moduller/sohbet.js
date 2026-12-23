/* Laboratuvar: açık sohbet. Mesajları çizer, yanıtı SSE ile akıtır, durdurur, düzenleyip yeniden üretir, dal açar.
 * Bağlantı koparsa ya da sayfa yenilenirse çalışan yanıtı GET /sohbetler/{id} ile yoklayarak izler.
 * GPU kapalıyken geçmiş Bengi'den salt okunur gelir, yeni mesaj yedek modele gider. */
import { el, ikon, dugme, bildir, kopyala, yerel, ayikla } from 'lab/arac';
import { S, yay, dinle } from 'lab/durum';
import { gpuGet, gpuPost, bengi, sse } from 'lab/api';
import { mesajCiz, CanliMesaj } from 'lab/mesaj';
import { ciz } from 'lab/bicim';

const G = {};               // görünüm öğeleri
let akisDenetim = null;     // çalışan SSE'nin AbortController'ı
let yoklama = null;         // yoklama zamanlayıcısı
let altaYapis = true;       // kullanıcı yukarı kaydırmadıysa alta yapış

/* ---------------------------------------------------------------- görünüm */
export function sohbetGorunumu(girdiKok) {
    G.kok = el('section', { sinif: 'ls', 'aria-label': 'Sohbet' });
    G.serit = el('div', { sinif: 'ls-seritler' });
    G.akis = el('div', { sinif: 'ls-akis', tabindex: '-1' });
    G.sutun = el('div', { sinif: 'ls-sutun', role: 'log', 'aria-live': 'polite', 'aria-relevant': 'additions' });
    G.akis.appendChild(G.sutun);
    G.asagi = dugme('En alta in', 'asagi', () => alta(true), { yalnizIkon: true, sinif: 'ls-asagi' });
    G.asagi.hidden = true;
    G.kok.append(G.serit, G.akis, G.asagi, girdiKok);
    G.akis.addEventListener('scroll', () => {
        const fark = G.akis.scrollHeight - G.akis.scrollTop - G.akis.clientHeight;
        altaYapis = fark < 80;
        G.asagi.hidden = altaYapis;
    }, { passive: true });
    /* yazı akarken içerik büyüdükçe alta yapış */
    new ResizeObserver(() => { if (altaYapis) G.akis.scrollTop = G.akis.scrollHeight; }).observe(G.sutun);
    /* "En alta in" düğmesi yazma alanının hemen üstünde dursun */
    new ResizeObserver(() => G.kok.style.setProperty('--girdi-boy', girdiKok.offsetHeight + 'px')).observe(girdiKok);
    bosCiz();
    return G.kok;
}

export function alta(yumusak) {
    altaYapis = true;
    G.akis.scrollTo({ top: G.akis.scrollHeight, behavior: yumusak ? 'smooth' : 'auto' });
}

function bosCiz() {
    const proje = S.yeniProje ? S.projeler.find(p => p.kimlik === S.yeniProje) : null;
    const ad = (S.ben.ad || '').split(' ')[0];
    G.sutun.replaceChildren(...ayikla(el('div', { sinif: 'ls-bos' },
        el('div', { sinif: 'ls-bos-isaret' }, ikon('sigma')),
        el('h1', null, ad ? `Merhaba ${ad}, ne üzerinde çalışalım?` : 'Ne üzerinde çalışalım?'),
        proje ? el('p', { sinif: 'ls-bos-proje' }, ikon('klasor'), proje.veri.ad) : null,
        el('p', null, 'Soru sor, makale ya da veri ekle, bir hesap ya da ispat iste. Yazdığın her şey yalnız sana açık.'),
        el('ul', { sinif: 'ls-bos-ipucu' },
            el('li', null, el('kbd', null, 'Ctrl'), '+', el('kbd', null, 'Enter'), ' gönderir'),
            el('li', null, el('kbd', null, '/'), ' sohbetlerde arar'),
            el('li', null, el('kbd', null, 'Ctrl'), '+', el('kbd', null, 'K'), ' komutlar')))));
}

/* ---------------------------------------------------------------- şeritler (üstte) */
const seritler = new Map();
export function serit(ad, metin, { tur = 'uyari', kapatilir = true, eylem } = {}) {
    if (!G.serit) return;
    const eski = seritler.get(ad);
    if (!metin) { if (eski) { eski.remove(); seritler.delete(ad); } return; }
    const s = el('div', { sinif: 'ls-serit ls-serit-' + tur, role: 'status' }, ikon(tur === 'hata' ? 'hata' : tur === 'bilgi' ? 'bilgi' : 'uyari'), el('span', null, metin));
    if (eylem) s.appendChild(dugme(eylem.metin, null, eylem.fn, { sinif: 'ld-kucuk' }));
    if (kapatilir) s.appendChild(dugme('Kapat', 'kapat', () => { s.remove(); seritler.delete(ad); }, { yalnizIkon: true, sinif: 'ls-serit-x' }));
    if (eski) eski.replaceWith(s); else G.serit.appendChild(s);
    seritler.set(ad, s);
}

/* ---------------------------------------------------------------- mesaj eylemleri */
const eylem = {
    duzenle: m => duzenle(m),
    yeniden: m => {
        if (S.canli) return bildir('Önce çalışan yanıtın bitmesini bekle ya da durdur.', 'uyari');
        yay('gonder-iste', { yeniden: m.kimlik, icerik: '' });
    },
    dal: async m => {
        if (S.kip !== 'gpu') return bildir('Dal açmak için laboratuvar modelinin açık olması gerekiyor.', 'uyari');
        try {
            const j = await gpuPost(`/sohbetler/${S.aktif}/dal`, { mesaj: m.kimlik });
            S.sohbetler.unshift(j.sohbet);
            yay('liste');
            bildir('Bu noktadan yeni bir dal açıldı.', 'tamam');
            sohbetAc(j.sohbet.kimlik);
        } catch (e) { bildir(e.message, 'hata'); }
    },
    tuvalAc: id => yay('tuval-ac', id),
    kaynakAc: p => yay('kaynak-ac', p),
    tekrar: () => {
        const son = [...S.mesajlar].reverse().find(m => m.veri.rol === 'kullanici');
        if (son) yay('gonder-iste', { yeniden: son.kimlik, icerik: son.veri.icerik });
    },
};

function duzenle(m) {
    if (S.canli) return bildir('Önce çalışan yanıtın bitmesini bekle ya da durdur.', 'uyari');
    const dugum = G.sutun.querySelector(`[data-kimlik="${CSS.escape(m.kimlik)}"]`);
    if (!dugum) return;
    const t = el('textarea', { sinif: 'lm-duzen-alan', rows: 3, 'aria-label': 'Mesajı düzenle' });
    t.value = m.veri.icerik || '';
    const vazgec = () => { kutu.replaceWith(dugum); };
    const gonder = () => {
        const yeni = t.value.trim();
        if (!yeni) return;
        kutu.replaceWith(dugum);
        yay('gonder-iste', { yeniden: m.kimlik, icerik: yeni });
    };
    const kutu = el('div', { sinif: 'lm lm-kullanici lm-duzen' }, t,
        el('div', { sinif: 'lm-duzen-alt' },
            el('small', null, 'Bu mesajdan sonrası silinir ve yeniden üretilir.'),
            dugme('Vazgeç', null, vazgec), dugme('Gönder', 'gonder', gonder, { sinif: 'ld-ana' })));
    t.addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.preventDefault(); vazgec(); }
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); gonder(); }
    });
    dugum.replaceWith(kutu);
    const boy = () => { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 420) + 'px'; };
    t.addEventListener('input', boy);
    boy(); t.focus(); t.setSelectionRange(t.value.length, t.value.length);
}

/* ---------------------------------------------------------------- çizim */
function mesajlariCiz() {
    if (!S.aktif) { bosCiz(); return; }
    const sirali = [...S.mesajlar].sort((a, b) => (a.veri.sira || 0) - (b.veri.sira || 0));
    /* sabah raporu en üstte */
    const raporlar = sirali.filter(m => m.veri.kart === 'gece_raporu');
    const digerleri = sirali.filter(m => m.veri.kart !== 'gece_raporu');
    const parca = [];
    const s = S.sohbet && S.sohbet.veri;
    if (s && s.dal_kaynak && s.dal_kaynak.sohbet) {
        const k = S.sohbetler.find(x => x.kimlik === s.dal_kaynak.sohbet);
        parca.push(el('div', { sinif: 'ls-dal-not' }, ikon('dal'), el('span', null, 'Bu sohbet bir daldır: '),
            k ? el('button', { type: 'button', sinif: 'ls-bag', onclick: () => sohbetAc(k.kimlik) }, k.veri.baslik || 'önceki sohbet') : el('span', null, 'kaynağı silinmiş')));
    }
    raporlar.forEach(m => parca.push(mesajCiz(m, eylem)));
    digerleri.forEach(m => parca.push(m.veri.durum === 'calisiyor' ? yaziyorCiz(m) : mesajCiz(m, eylem)));
    if (!parca.length) { bosCiz(); return; }
    G.sutun.replaceChildren(...ayikla(...parca));
    if (raporlar.length) yay('rapor-goruldu', S.aktif);
}

/* Sayfa yenilendi ya da bağlantı koptu: sunucuda süren yanıtın ara kaydı. */
function yaziyorCiz(m) {
    const k = mesajCiz(Object.assign({}, m, { veri: Object.assign({}, m.veri, { durum: 'tamam' }) }), {});
    k.classList.add('lm-yoklaniyor');
    k.setAttribute('aria-busy', 'true');
    k.appendChild(el('div', { sinif: 'lm-bekle' }, el('span', { sinif: 'lm-imlec' }), el('span', { sinif: 'lm-bekle-yazi' }, 'Hâlâ yazıyor')));
    return k;
}

/* ---------------------------------------------------------------- yükleme */
export async function sohbetAc(kimlik, { sessiz = false } = {}) {
    akisiBirak();
    clearTimeout(yoklama);
    S.aktif = kimlik;
    S.yeniProje = null;
    yerel.koy('son-sohbet', kimlik);
    yay('aktif', kimlik);
    if (!kimlik) { S.sohbet = null; S.mesajlar = []; S.tuval = []; bosCiz(); yay('tuval-liste'); yay('sohbet-yuklendi'); return; }
    if (!sessiz) G.sutun.replaceChildren(...ayikla(el('div', { sinif: 'ls-yukleniyor', role: 'status' }, el('span', { sinif: 'lak-donen' }), 'Sohbet açılıyor')));
    try {
        const j = S.kip === 'gpu' ? await gpuGet('/sohbetler/' + encodeURIComponent(kimlik)) : await bengi('sohbet', { id: kimlik });
        if (S.aktif !== kimlik) return;
        S.sohbet = j.sohbet;
        S.mesajlar = j.mesajlar || [];
        S.tuval = j.tuval || [];
        mesajlariCiz();
        alta(false);
        yay('tuval-liste');
        yay('sohbet-yuklendi');
        const calisan = j.calisiyor || (S.mesajlar.find(m => m.veri.durum === 'calisiyor') || {}).kimlik;
        if (calisan && S.kip === 'gpu') yoklamaBaslat(kimlik);
    } catch (e) {
        if (S.aktif !== kimlik) return;
        if (e.durum === 404 && sessiz) { yeniSohbet(); return; }   // kip değişti, kayıt henüz eşitlenmedi
        if (e.durum === 404) {
            G.sutun.replaceChildren(...ayikla(el('div', { sinif: 'ls-bos' }, el('h1', null, 'Bu sohbet bulunamadı'), el('p', null, 'Silinmiş olabilir.'))));
            S.aktif = null; yerel.sil('son-sohbet');
        } else {
            G.sutun.replaceChildren(...ayikla(el('div', { sinif: 'ls-bos' }, el('h1', null, 'Sohbet açılamadı'), el('p', null, e.message),
                dugme('Tekrar dene', 'yenile', () => sohbetAc(kimlik), { sinif: 'ld-ana' }))));
        }
    }
}

export function yeniSohbet(proje = null) {
    sohbetAc(null);
    S.yeniProje = proje;
    bosCiz();
    yay('odak-girdi');
}

function yoklamaBaslat(kimlik) {
    clearTimeout(yoklama);
    S.yoklaniyor = kimlik;
    yay('canli', true);
    const tur = async () => {
        if (S.aktif !== kimlik || S.kip !== 'gpu') { S.yoklaniyor = null; yay('canli', false); return; }
        try {
            const j = await gpuGet('/sohbetler/' + encodeURIComponent(kimlik));
            if (S.aktif !== kimlik) return;
            S.mesajlar = j.mesajlar || [];
            S.tuval = j.tuval || S.tuval;
            const altta = altaYapis;
            mesajlariCiz();
            if (altta) alta(false);
            yay('tuval-liste');
            if (j.calisiyor) { yoklama = setTimeout(tur, 2500); return; }
            S.yoklaniyor = null;
            yay('canli', false);
            yay('liste-tazele');
        } catch { yoklama = setTimeout(tur, 5000); }
    };
    yoklama = setTimeout(tur, 1200);
}

/* Açık SSE'yi bırak (sunucu yanıtı tamamlayıp kaydeder; geri gelince yoklanır). */
function akisiBirak() {
    if (akisDenetim) { akisDenetim.abort(); akisDenetim = null; }
    if (S.canli) { S.canli = null; yay('canli', false); }
}

/* ---------------------------------------------------------------- gönder */
/**
 * g: { icerik, ekler, effort, yeniden }. Başarılı başlangıçta true döner (girdi temizlenebilir);
 * başlamadan biterse false (taslak yerinde kalır).
 */
export async function gonder(g) {
    if (S.canli) { bildir('Önce çalışan yanıtın bitmesini bekle ya da durdur.', 'uyari'); return false; }
    if (S.kip !== 'gpu') return yedekGonder(g);
    let sid = S.aktif;
    if (!sid) {
        try {
            const j = await gpuPost('/sohbetler', { proje: S.yeniProje || null, effort: g.effort });
            sid = j.sohbet.kimlik;
            S.sohbetler.unshift(j.sohbet);
            S.aktif = sid; S.sohbet = j.sohbet; S.mesajlar = []; S.tuval = [];
            yerel.koy('son-sohbet', sid);
            yay('liste'); yay('aktif', sid);
            G.sutun.replaceChildren();
        } catch (e) { bildir(e.message, 'hata'); return false; }
    }
    /* yeniden üretme: kesilecek mesajları ekrandan kaldır */
    let geciciKullanici = null;
    if (g.yeniden) {
        const hedef = S.mesajlar.find(m => m.kimlik === g.yeniden);
        if (hedef) {
            const sira = hedef.veri.sira || 0;
            const kullaniciMi = hedef.veri.rol === 'kullanici';
            S.mesajlar = S.mesajlar.filter(m => (m.veri.sira || 0) < sira || m.veri.kart === 'gece_raporu');
            mesajlariCiz();
            if (kullaniciMi) geciciKullanici = geciciBalon(g.icerik || hedef.veri.icerik);
        }
    } else {
        geciciKullanici = geciciBalon(g.icerik, g.ekAdlari);
    }
    const canli = new CanliMesaj(eylem);
    G.sutun.appendChild(canli.kok);
    alta(false);
    S.canli = { sohbet: sid, canli };
    yay('canli', true);
    const ac = new AbortController();
    akisDenetim = ac;
    let basladi = false, bittiMesaj = null;
    const olay = (ad, v) => {
        if (S.aktif !== sid) return;
        switch (ad) {
            case 'sira': canli.sira(v); break;
            case 'basla': {
                basladi = true;
                canli.basla();
                yay('gonderildi', sid);
                const km = v.kullanici_mesaj;
                if (km) {
                    if (!S.mesajlar.some(m => m.kimlik === km.kimlik)) S.mesajlar.push(km);
                    const yeni = mesajCiz(km, eylem);
                    if (geciciKullanici) geciciKullanici.replaceWith(yeni);
                    else if (!G.sutun.querySelector(`[data-kimlik="${CSS.escape(km.kimlik)}"]`)) G.sutun.insertBefore(yeni, canli.kok);
                    geciciKullanici = null;
                }
                break;
            }
            case 'dusunce': canli.dusunceEkle(v.metin || ''); break;
            case 'metin': canli.metinEkle(v.metin || ''); break;
            case 'arac': canli.arac(v); break;
            case 'arac_cikti': canli.aracCikti(v); break;
            case 'arac_bitti': canli.aracBitti(v); break;
            case 'tuval': if (v.oge) { tuvalEkle(v.oge); yay('tuval-yeni', v.oge); } break;
            case 'kaynak': canli.kaynak(v); break;
            case 'koruma': canli.koruma(v); break;
            case 'sistem': serit('sistem', v.metin, { tur: 'uyari' }); break;
            case 'dogrulama': canli.dogrulama(v); break;
            case 'hata': canli.hata(v); if (!basladi) bildir(v.mesaj, 'hata'); break;
            case 'bitti': {
                bittiMesaj = v.mesaj;
                if (v.kullanim && v.kullanim.tok_sn) { S.tokSn = v.kullanim.tok_sn; }
                yay('kullanim', v.kullanim);
                break;
            }
        }
    };
    try {
        await sse(`/sohbetler/${encodeURIComponent(sid)}/mesaj`,
            { icerik: g.icerik || '', effort: g.effort, ekler: g.ekler || [], yeniden: g.yeniden || undefined }, olay, { sinyal: ac.signal });
    } catch (e) {
        if (S.aktif !== sid || e.kod === 'iptal') { /* sohbet değişti: sunucu sürdürür */ }
        else if (e.kod === 'kopuk' || e.kod === 'ag') {
            if (basladi) { canli.kopuk(); bitir(); yoklamaBaslat(sid); return true; }
            canli.hata({ kod: e.kod, mesaj: 'Laboratuvara ulaşılamadı. Mesajın taslakta duruyor.' });
        } else {
            canli.hata({ kod: e.kod, mesaj: e.message });
            if (!basladi) bildir(e.message, e.durum === 429 ? 'uyari' : 'hata');
        }
    }
    bitir();
    function bitir() {
        if (akisDenetim === ac) akisDenetim = null;
        if (S.canli && S.canli.canli === canli) { S.canli = null; yay('canli', false); }
        canli.bitir();
    }
    if (S.aktif !== sid) return basladi;
    if (bittiMesaj) {
        const i = S.mesajlar.findIndex(m => m.kimlik === bittiMesaj.kimlik);
        if (i >= 0) S.mesajlar[i] = bittiMesaj; else S.mesajlar.push(bittiMesaj);
        const yeni = mesajCiz(bittiMesaj, eylem);
        /* akış sırasında açılmış araç kartlarının açık/kapalı durumu korunur */
        canli.kok.replaceWith(yeni);
        guncelleListe(sid);
    } else if (!basladi) {
        if (geciciKullanici) geciciKullanici.remove();
        if (!canli.kok.querySelector('.lm-hata')) canli.kok.remove();
    }
    return basladi;
}

function geciciBalon(metin, ekAdlari) {
    const b = el('article', { sinif: 'lm lm-kullanici lm-gecici' },
        el('div', { sinif: 'lm-balon' },
            ekAdlari && ekAdlari.length ? el('div', { sinif: 'lm-ekler' }, ekAdlari.map(a => el('span', { sinif: 'lm-ek' }, ikon('dosya'), a))) : null,
            ciz(metin || '')));
    G.sutun.appendChild(b);
    return b;
}

function tuvalEkle(oge) {
    const i = S.tuval.findIndex(t => t.kimlik === oge.kimlik);
    if (i >= 0) S.tuval[i] = oge; else S.tuval.push(oge);
}

function guncelleListe(sid) {
    const s = S.sohbetler.find(x => x.kimlik === sid);
    if (s) { s.veri.son_mesaj_at = new Date().toISOString(); s.guncelleme = s.veri.son_mesaj_at; }
    yay('liste');
    /* başlık arka planda üretilir: birkaç saniye sonra listeyi tazele */
    if (s && (!s.veri.baslik || s.veri.baslik === 'Yeni sohbet')) setTimeout(() => yay('liste-tazele'), 4000);
}

export async function durdur() {
    if (!S.canli && !S.yoklaniyor) return;
    const sid = S.canli ? S.canli.sohbet : S.yoklaniyor;
    try { await gpuPost(`/sohbetler/${encodeURIComponent(sid)}/durdur`, {}); }
    catch (e) { bildir(e.message, 'hata'); }
}

/* ---------------------------------------------------------------- yedek model (GPU kapalı) */
async function yedekGonder(g) {
    if (g.yeniden) { bildir('Yeniden üretme laboratuvar modeli açıkken çalışır.', 'uyari'); return false; }
    if (g.ekler && g.ekler.length) bildir('Ekler GPU açılınca işlenecek; yedek model onları göremez.', 'bilgi');
    let sid = S.aktif;
    try {
        if (!sid) {
            const j = await bengi('yeni_sohbet', { proje: S.yeniProje || '' });
            sid = j.sohbet.kimlik;
            S.sohbetler.unshift(j.sohbet);
            S.aktif = sid; S.sohbet = j.sohbet; S.mesajlar = []; S.tuval = [];
            yay('liste'); yay('aktif', sid);
            G.sutun.replaceChildren();
        }
    } catch (e) { bildir(e.message, 'hata'); return false; }
    const gecici = geciciBalon(g.icerik);
    const canli = new CanliMesaj(eylem);
    canli.bekleYaz('Yedek model cevaplıyor');
    G.sutun.appendChild(canli.kok);
    alta(false);
    S.canli = { sohbet: sid, canli, yedek: true };
    yay('canli', true);
    try {
        const j = await bengi('yedek_mesaj', { sohbet: sid, icerik: g.icerik });
        if (j.kalan_yedek !== undefined) S.kalanYedek = j.kalan_yedek;
        if (j.sohbet) { const i = S.sohbetler.findIndex(x => x.kimlik === sid); if (i >= 0) S.sohbetler[i] = j.sohbet; S.sohbet = j.sohbet; }
        yay('gonderildi', sid);
        if (S.aktif !== sid) return true;
        S.mesajlar.push(j.kullanici_mesaj, j.yanit);
        gecici.replaceWith(mesajCiz(j.kullanici_mesaj, eylem));
        canli.kok.replaceWith(mesajCiz(j.yanit, eylem));
        guncelleListe(sid);
        return true;
    } catch (e) {
        gecici.remove();
        canli.bitir();
        canli.kok.remove();
        bildir(e.message, e.kod === 'kota' ? 'uyari' : 'hata');
        return false;
    } finally {
        S.canli = null;
        yay('canli', false);
    }
}

/* ---------------------------------------------------------------- dış olaylar */
dinle('kip', () => { if (S.aktif) sohbetAc(S.aktif, { sessiz: true }); else bosCiz(); });
dinle('mesajlar-yenile', () => { if (S.aktif) sohbetAc(S.aktif, { sessiz: true }); });
dinle('sohbet-silindi', kimlik => { if (S.aktif === kimlik) yeniSohbet(); });

/* Ctrl+Shift+C: son cevabı kopyala */
export function sonCevabiKopyala() {
    const son = [...S.mesajlar].reverse().find(m => m.veri.rol === 'asistan');
    if (son) kopyala(son.veri.icerik || '');
}

export { mesajlariCiz };
