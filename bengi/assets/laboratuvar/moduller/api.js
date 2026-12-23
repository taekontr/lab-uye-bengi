/* Laboratuvar: Bengi API (laboratuvar/api.php) ve GPU ajan servisi istemcisi, SSE ayrıştırıcı, yüklemeler.
 * Sözleşme: docs/LABORATUVAR.md. GPU'ya her istek Authorization: Bearer <anahtar>; SSE fetch ile okunur. */
import { S, yay } from 'lab/durum';

export class ApiHatasi extends Error {
    constructor(kod, mesaj, durum = 0) {
        super(mesaj || 'Bir şeyler ters gitti.');
        this.kod = kod || 'hata';
        this.durum = durum;
    }
}

const BENGI = (S.ilk.api || 'api.php');

/* ---------------------------------------------------------------- Bengi */
export async function bengi(eylem, veri = null, { yontem } = {}) {
    const post = yontem ? yontem === 'POST' : veri !== null;
    let url = BENGI + (BENGI.includes('?') ? '&' : '?') + 'eylem=' + encodeURIComponent(eylem);
    const secenek = { method: post ? 'POST' : 'GET', credentials: 'same-origin', headers: { 'Accept': 'application/json' } };
    if (post) {
        secenek.headers['X-CSRF-Token'] = S.csrf;
        if (veri instanceof FormData) {
            veri.append('eylem', eylem);
            secenek.body = veri;
        } else {
            const p = new URLSearchParams();
            p.append('eylem', eylem);
            for (const [k, d] of Object.entries(veri || {})) if (d != null) p.append(k, typeof d === 'object' ? JSON.stringify(d) : String(d));
            secenek.body = p;
        }
    } else if (veri) {
        for (const [k, d] of Object.entries(veri)) if (d != null) url += '&' + encodeURIComponent(k) + '=' + encodeURIComponent(d);
    }
    let y;
    try { y = await fetch(url, secenek); } catch {
        throw new ApiHatasi('ag', 'İnternet bağlantısı yok gibi görünüyor.');
    }
    let j = null;
    try { j = await y.json(); } catch { /* boş */ }
    if (!y.ok || !j || j.ok === false) {
        if (y.status === 401 || y.status === 403 && j && j.hata === 'giris') { location.href = (S.ilk.kok || '../') + 'giris.php'; }
        throw new ApiHatasi(j && j.hata, (j && j.mesaj) || 'Sunucu beklenmeyen bir cevap verdi.', y.status);
    }
    return j;
}

/* ---------------------------------------------------------------- anahtar */
let anahtarSozu = null;
export function anahtarYenile(zorla = false) {
    if (!zorla && S.anahtar && S.anahtarExp * 1000 - Date.now() > 5 * 60 * 1000) return Promise.resolve(S.anahtar);
    if (anahtarSozu) return anahtarSozu;
    anahtarSozu = bengi('anahtar', {}).then(j => {
        S.anahtar = j.anahtar;
        S.anahtarExp = +j.exp || Math.floor(Date.now() / 1000) + 3600;
        if (j.adres) S.adres = String(j.adres).replace(/\/+$/, '');
        return S.anahtar;
    }).finally(() => { anahtarSozu = null; });
    return anahtarSozu;
}
setInterval(() => { if (S.anahtar) anahtarYenile(true).catch(() => {}); }, 60 * 60 * 1000);

export const gpuKok = () => (S.adres || '').replace(/\/+$/, '') + '/api';

/* ---------------------------------------------------------------- GPU */
function gpuHatasi(y, j) {
    const kod = (j && j.hata) || ('http_' + y.status);
    let mesaj = j && j.mesaj;
    if (!mesaj) {
        if (y.status === 503) mesaj = 'Laboratuvar modeli şu an hazır değil.';
        else if (y.status === 429) mesaj = 'Sınıra ulaştın. Biraz sonra tekrar dene.';
        else if (y.status >= 500) mesaj = 'GPU sunucusunda bir hata oldu.';
        else mesaj = 'İstek tamamlanamadı.';
    }
    return new ApiHatasi(kod, mesaj, y.status);
}

async function gpuIstek(yol, { yontem = 'GET', govde, sure = 30000, sinyal, basliklar = {} } = {}, tekrar = true) {
    if (!S.adres) throw new ApiHatasi('gpu_yok', 'Laboratuvar sunucusunun adresi henüz yok.');
    await anahtarYenile();
    const ac = new AbortController();
    const zaman = sure ? setTimeout(() => ac.abort(), sure) : null;
    if (sinyal) sinyal.addEventListener('abort', () => ac.abort(), { once: true });
    const h = Object.assign({ 'Authorization': 'Bearer ' + S.anahtar }, basliklar);
    let body;
    if (govde instanceof FormData || govde instanceof Blob) body = govde;
    else if (govde !== undefined) { body = JSON.stringify(govde); h['Content-Type'] = 'application/json'; }
    let y;
    try {
        y = await fetch(gpuKok() + yol, { method: yontem, headers: h, body, signal: ac.signal, mode: 'cors', credentials: 'omit', referrerPolicy: 'no-referrer' });
    } catch (e) {
        clearTimeout(zaman);
        if (sinyal && sinyal.aborted) throw new ApiHatasi('iptal', 'Durduruldu.');
        yay('gpu-ulasilamadi', e);
        throw new ApiHatasi('ag', 'Laboratuvar sunucusuna ulaşılamadı.');
    }
    clearTimeout(zaman);
    if (y.status === 401 && tekrar) {
        await anahtarYenile(true);
        return gpuIstek(yol, { yontem, govde, sure, sinyal, basliklar }, false);
    }
    yay('gpu-ulasildi');
    return y;
}

export async function gpu(yol, secenek = {}) {
    const y = await gpuIstek(yol, secenek);
    let j = null;
    try { j = await y.json(); } catch { /* boş */ }
    if (!y.ok) throw gpuHatasi(y, j);
    return j || {};
}
export const gpuGet = (yol, s) => gpu(yol, s);
export const gpuPost = (yol, govde = {}, s = {}) => gpu(yol, Object.assign({ yontem: 'POST', govde }, s));
export const gpuPatch = (yol, govde = {}) => gpu(yol, { yontem: 'PATCH', govde });
export const gpuPut = (yol, govde = {}) => gpu(yol, { yontem: 'PUT', govde });
export const gpuSil = (yol) => gpu(yol, { yontem: 'DELETE' });

export async function gpuBlob(yol, { sure = 120000 } = {}) {
    const y = await gpuIstek(yol, { sure });
    if (!y.ok) { let j = null; try { j = await y.json(); } catch { /* */ } throw gpuHatasi(y, j); }
    const ad = (y.headers.get('Content-Disposition') || '').match(/filename\*=UTF-8''([^;]+)|filename="([^"]+)"/);
    return { blob: await y.blob(), ad: ad ? decodeURIComponent(ad[1] || ad[2]) : '' };
}

/* ---------------------------------------------------------------- SSE */
/**
 * Olay akışı: POST + JSON gövde; her olay için olay(ad, veri). 15 sn'de bir gelen ": nabiz" yorumları
 * bekçiyi besler; 45 sn hiçbir bayt gelmezse bağlantı kopmuş sayılır ('kopuk' hatası).
 * Dönüş: { bitti: true } ya da istisna (ApiHatasi: kod 'kopuk' | 'iptal' | sunucunun kodu).
 */
export async function sse(yol, govde, olay, { sinyal, bekci = 45000 } = {}) {
    const ac = new AbortController();
    if (sinyal) {
        if (sinyal.aborted) ac.abort();
        sinyal.addEventListener('abort', () => ac.abort(), { once: true });
    }
    const y = await gpuIstek(yol, { yontem: 'POST', govde, sure: 0, sinyal: ac.signal, basliklar: { 'Accept': 'text/event-stream' } });
    if (!y.ok) {
        let j = null; try { j = await y.json(); } catch { /* */ }
        throw gpuHatasi(y, j);
    }
    if (!y.body || !y.body.getReader) throw new ApiHatasi('akis', 'Tarayıcı akışı okuyamıyor.');
    const okuyucu = y.body.getReader();
    const coz = new TextDecoder();
    let tampon = '';
    let sonBayt = Date.now();
    let kopuk = false;
    const zamanlayici = setInterval(() => {
        if (Date.now() - sonBayt > bekci) { kopuk = true; ac.abort(); }
    }, 2000);
    try {
        for (;;) {
            let r;
            try { r = await okuyucu.read(); } catch (e) {
                if (kopuk) throw new ApiHatasi('kopuk', 'Bağlantı koptu.');
                if (sinyal && sinyal.aborted) throw new ApiHatasi('iptal', 'Durduruldu.');
                throw new ApiHatasi('kopuk', 'Bağlantı koptu.');
            }
            if (r.done) break;
            sonBayt = Date.now();
            tampon += coz.decode(r.value, { stream: true }).replace(/\r\n?/g, '\n');
            let i;
            while ((i = tampon.indexOf('\n\n')) !== -1) {
                const blok = tampon.slice(0, i);
                tampon = tampon.slice(i + 2);
                blokCoz(blok, olay);
            }
        }
        tampon += coz.decode();
        if (tampon.trim()) blokCoz(tampon, olay);
        return { bitti: true };
    } finally {
        clearInterval(zamanlayici);
    }
}

export function blokCoz(blok, olay) {
    let ad = 'message';
    const veri = [];
    for (const satir of blok.split('\n')) {
        if (!satir || satir.startsWith(':')) continue;      // yorum (nabız)
        const k = satir.indexOf(':');
        const alan = k === -1 ? satir : satir.slice(0, k);
        let deger = k === -1 ? '' : satir.slice(k + 1);
        if (deger.startsWith(' ')) deger = deger.slice(1);
        if (alan === 'event') ad = deger;
        else if (alan === 'data') veri.push(deger);
    }
    if (!veri.length) return;
    let j;
    try { j = JSON.parse(veri.join('\n')); } catch { j = { metin: veri.join('\n') }; }
    olay(ad, j);
}

/* ---------------------------------------------------------------- yükleme */
/* GPU açıkken: tek istek, çok parçalı form (XHR: ilerleme). */
export async function gpuYukle(dosya, proje, ilerleme, iptal) {
    await anahtarYenile();
    return new Promise((coz, red) => {
        const x = new XMLHttpRequest();
        x.open('POST', gpuKok() + '/dosyalar');
        x.setRequestHeader('Authorization', 'Bearer ' + S.anahtar);
        x.responseType = 'json';
        x.upload.onprogress = e => { if (e.lengthComputable && ilerleme) ilerleme(e.loaded / e.total); };
        x.onload = () => {
            const j = x.response || {};
            if (x.status >= 200 && x.status < 300 && j.dosya) coz(j.dosya);
            else red(new ApiHatasi(j.hata || 'yukleme', j.mesaj || 'Dosya yüklenemedi.', x.status));
        };
        x.onerror = () => red(new ApiHatasi('ag', 'Dosya yüklenirken bağlantı koptu.'));
        x.onabort = () => red(new ApiHatasi('iptal', 'Yükleme durduruldu.'));
        if (iptal) iptal.addEventListener('abort', () => x.abort(), { once: true });
        const f = new FormData();
        f.append('file', dosya, dosya.name || 'dosya');
        if (proje) f.append('proje', proje);
        x.send(f);
    });
}

/* GPU kapalıyken: Bengi'ye parça parça (en çok 1.5 MB'lık parçalar); GPU açılınca köprüyle alınır. */
export async function bengiYukle(dosya, proje, ilerleme, iptal) {
    const PARCA = Math.min(+(S.ilk.sinirlar && S.ilk.sinirlar.parca_bayt) || 1024 * 1024, 1536 * 1024) - 4096;   // form alanlarına pay
    const sayi = Math.max(1, Math.ceil(dosya.size / PARCA));
    const kimlik = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/-/g, '');
    let son = null;
    for (let i = 0; i < sayi; i++) {
        if (iptal && iptal.aborted) throw new ApiHatasi('iptal', 'Yükleme durduruldu.');
        const f = new FormData();
        f.append('yukleme', kimlik);
        f.append('ad', dosya.name || 'dosya');
        f.append('boyut', String(dosya.size));
        f.append('parca_no', String(i));
        f.append('parca_sayisi', String(sayi));
        if (proje) f.append('proje', proje);
        f.append('parca', dosya.slice(i * PARCA, (i + 1) * PARCA), 'parca');
        let deneme = 0;
        for (;;) {
            try { son = await bengi('dosya_parca', f); break; } catch (e) {
                if (++deneme >= 3 || e.kod !== 'ag') throw e;
                await new Promise(r => setTimeout(r, 1500 * deneme));
            }
        }
        if (ilerleme) ilerleme((i + 1) / sayi);
    }
    return son && son.dosya;
}
