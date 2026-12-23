/* Laboratuvar: ortak durum ve olay yolu. Modüller birbirini doğrudan çağırmak yerine burada buluşur. */

const ILK = window.LAB_ILK || {};

export const S = {
    ilk: ILK,
    ben: ILK.ben || {},
    rol: ILK.rol || 'uye',
    csrf: ILK.csrf || '',
    /* GPU */
    anahtar: null,
    anahtarExp: 0,
    adres: (ILK.gpu && ILK.gpu.adres) || '',
    gpuAcik: !!(ILK.gpu && ILK.gpu.acik),
    kip: 'gpu',                 // 'gpu' | 'yedek' (GPU kapalı: geçmiş salt okunur, yedek model araçsız)
    durum: null,                // GET /durum
    bengiDurum: ILK.gpu || {},
    /* veri */
    projeler: [],
    sohbetler: [],
    gorevler: [],               // gece görevleri
    aktif: null,                // açık sohbetin kimliği
    sohbet: null,               // açık sohbet kaydı
    mesajlar: [],
    tuval: [],
    canli: null,                // çalışan yanıt (sohbet.js)
    tokSn: 0,
    effort: null,
    kalanYedek: ILK.kalan_yedek ?? null,
};

const dinleyiciler = new Map();
export function dinle(ad, fn) {
    if (!dinleyiciler.has(ad)) dinleyiciler.set(ad, new Set());
    dinleyiciler.get(ad).add(fn);
    return () => dinleyiciler.get(ad).delete(fn);
}
export function yay(ad, veri) {
    const k = dinleyiciler.get(ad);
    if (!k) return;
    for (const fn of [...k]) {
        try { fn(veri); } catch (h) { console.error('[lab] ' + ad, h); }
    }
}

export const EFFORT = [
    { ad: 'hizli', etiket: 'Hızlı', aciklama: 'Düşünmeden, kısa cevap. Basit sorular için.' },
    { ad: 'normal', etiket: 'Normal', aciklama: 'Biraz düşünür, gerekirse araç kullanır.' },
    { ad: 'derin', etiket: 'Derin', aciklama: 'Uzun düşünür; doğrulanmamış sayıya hakem notu düşer.' },
    { ad: 'maksimum', etiket: 'Maksimum', aciklama: 'Üç bağımsız çözüm ve hakem karşılaştırması. Yavaş.' },
];

export const sinirsiz = () => ['oncelikli', 'yonetici', 'sinirsiz'].includes(S.rol);
export const geceIzni = () => !!(S.durum ? S.durum.gece : (S.ilk.gece ?? sinirsiz()));
export const telefon = () => window.matchMedia('(max-width: 820px)').matches;
