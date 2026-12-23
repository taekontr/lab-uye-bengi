/* Laboratuvar: CAD görüntüleyici (three.js, kendi sayfamızda). Sözleşme: docs/LABORATUVAR.md > CAD ve mühendislik.
 * GLB'ler GET /api/tuval/{id}/dosya?yol= ile Bearer'la alınır. Parça ağacı, seçim ve ölçüler, bağlantılar, eklem kaydırıcıları
 * (kinematik), patlatılmış görünüm, kesit düzlemi, iki nokta arası ölçüm, analiz sonuçları, STEP/STL/GLB indirme. */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { el, ikon, dugme, bildir, menu, indirBlob, sinirla, ayikla } from 'lab/arac';
import { yay, dinle } from 'lab/durum';
import { gpuBlob } from 'lab/api';

const BAGLANTI_AD = { sabit: 'Sabit', donel: 'Döner', kayar: 'Kayar', silindirik: 'Silindirik', kuresel: 'Küresel', disli: 'Dişli' };
const ANALIZ_AD = { kutle: 'Kütle', agirlik_merkezi: 'Ağırlık merkezi', eylemsizlik: 'Eylemsizlik', gerilme: 'Gerilme', cakisma: 'Çakışma', dinamik: 'Dinamik' };
const SECIM = new THREE.Color('#7fe0c0');

function sayiBicim(x, b = 3) {
    if (typeof x !== 'number' || !isFinite(x)) return String(x);
    const a = Math.abs(x);
    if (a !== 0 && (a < 1e-3 || a >= 1e7)) return x.toExponential(b - 1).replace('.', ',').replace('e', ' × 10^');
    return x.toLocaleString('tr-TR', { maximumSignificantDigits: Math.max(b, 4) });
}
function matris(konum) {
    const m = new THREE.Matrix4();
    if (Array.isArray(konum) && konum.length === 4 && konum.every(r => Array.isArray(r) && r.length === 4)) {
        m.set(...konum.flat());
    } else if (Array.isArray(konum) && konum.length === 16) m.set(...konum);
    return m;
}

export function cadGoruntuleyici(ilkOge) {
    let oge = ilkOge;
    let veri = coz(oge);
    const kok = el('div', { sinif: 'lcad' });
    const sahneKap = el('div', { sinif: 'lcad-sahne', tabindex: '0', 'aria-label': '3B model. Sürükle: döndür, sağ tık: kaydır, tekerlek: yakınlaştır.' });
    const arac = el('div', { sinif: 'lcad-arac', role: 'toolbar', 'aria-label': 'Görünüm araçları' });
    const bilgi = el('div', { sinif: 'lcad-bilgi', hidden: true, 'aria-live': 'polite' });
    const ipucu = el('div', { sinif: 'lcad-ipucu', hidden: true });
    const yukleme = el('div', { sinif: 'lt-yuk lcad-yuk', role: 'status' }, el('span', { sinif: 'lak-donen' }), el('span', null, 'Parçalar yükleniyor'));
    const etiketKatman = el('div', { sinif: 'lcad-etiketler', 'aria-hidden': 'true' });
    sahneKap.append(arac, yukleme, bilgi, ipucu, etiketKatman);
    const yan = el('div', { sinif: 'lcad-yan' });
    const yanSekme = el('div', { sinif: 'lcad-yan-sekmeler', role: 'tablist' });
    const yanGovde = el('div', { sinif: 'lcad-yan-govde', role: 'tabpanel' });
    yan.append(yanSekme, yanGovde);
    kok.append(sahneKap, yan);

    /* ---------------------------------------------------------------- three */
    let renderer, sahne, kamera, kontrol, izgara, isik, gozlemci, kesitDuzlem;
    const parcaGrup = new Map();      // kimlik → THREE.Group
    const taban = new Map();          // kimlik → temel dünya matrisi
    const merkezler = new Map();      // kimlik → temel merkez
    const gizli = new Set();
    let secili = null;
    let patlatma = 0;
    let kesit = { acik: false, eksen: 'x', oran: 0.5 };
    let olcum = { acik: false, noktalar: [], isaretler: [], cizgi: null, etiket: null };
    const eklem = {};                 // bağlantı kimliği → değer (derece ya da birim)
    let kutu = new THREE.Box3();
    let olcek = 1;                    // sahne birimi → model birimi
    let kapandi = false;
    let animasyon = null;
    let cizIstendi = false;
    let telKafes = false;
    let yanSekmeAd = 'parcalar';

    function coz(o) {
        try { const j = JSON.parse(o.veri.icerik || '{}'); return Object.assign({ birim: 'mm', parcalar: [], baglantilar: [] }, j); }
        catch { return { birim: 'mm', parcalar: [], baglantilar: [], hata: 'CAD verisi okunamadı.' }; }
    }
    const birim = () => veri.birim || 'mm';

    function cizIste() {
        if (cizIstendi || kapandi) return;
        cizIstendi = true;
        requestAnimationFrame(() => { cizIstendi = false; if (!kapandi && renderer) { renderer.render(sahne, kamera); etiketleriYerlestir(); } });
    }

    async function baslat() {
        if (veri.hata) { yukleme.replaceChildren(...ayikla(ikon('hata'), el('span', null, veri.hata))); return; }
        try {
            renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true });
        } catch {
            yukleme.replaceChildren(...ayikla(ikon('hata'), el('span', null, 'Bu cihazda 3B çizim (WebGL) açılamadı.')));
            yanCiz();
            return;
        }
        renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
        renderer.setClearColor(0x121614, 1);
        renderer.localClippingEnabled = true;
        renderer.outputColorSpace = THREE.SRGBColorSpace;
        renderer.domElement.className = 'lcad-tuval';
        sahneKap.prepend(renderer.domElement);
        sahne = new THREE.Scene();
        kamera = new THREE.PerspectiveCamera(40, 1, 0.01, 1e7);
        kontrol = new OrbitControls(kamera, renderer.domElement);
        kontrol.enableDamping = false;
        kontrol.addEventListener('change', cizIste);
        sahne.add(new THREE.HemisphereLight(0xdfe8e2, 0x1a1f1c, 1.1));
        isik = new THREE.DirectionalLight(0xffffff, 1.6);
        sahne.add(isik);
        const isik2 = new THREE.DirectionalLight(0xbfd2ff, 0.5);
        isik2.position.set(-1, -0.5, -1);
        sahne.add(isik2);
        gozlemci = new ResizeObserver(boyutla);
        gozlemci.observe(sahneKap);
        boyutla();
        olaylar();
        aracCiz();
        yanCiz();
        await yukle();
    }

    function boyutla() {
        if (!renderer) return;
        const r = sahneKap.getBoundingClientRect();
        const w = Math.max(1, r.width), h = Math.max(1, r.height);
        renderer.setSize(w, h, false);
        kamera.aspect = w / h;
        kamera.updateProjectionMatrix();
        cizIste();
    }

    /* ---------------------------------------------------------------- yükleme */
    async function glbAl(yol) {
        const { blob } = await gpuBlob(`/tuval/${encodeURIComponent(oge.kimlik)}/dosya?yol=${encodeURIComponent(yol)}`, { sure: 180000 });
        const tampon = await blob.arrayBuffer();
        return new Promise((coz_, red) => new GLTFLoader().parse(tampon, '', g => coz_(g.scene), red));
    }

    async function yukle() {
        const parcalar = veri.parcalar || [];
        const tekTek = parcalar.filter(p => p.dosyalar && p.dosyalar.glb);
        let sayac = 0;
        const hatalar = [];
        if (tekTek.length) {
            await Promise.all(tekTek.map(async p => {
                try {
                    const g = await glbAl(p.dosyalar.glb);
                    const grup = new THREE.Group();
                    grup.name = 'parca:' + p.kimlik;
                    grup.add(g);
                    parcaEkle(p, grup);
                } catch (e) { hatalar.push(p.ad || p.kimlik); }
                yukleme.lastChild.textContent = `Parçalar yükleniyor ${++sayac}/${tekTek.length}`;
            }));
        } else if (veri.montaj && veri.montaj.glb) {
            try {
                const g = await glbAl(veri.montaj.glb);
                const eslesen = new Set();
                parcalar.forEach(p => {
                    let n = null;
                    g.traverse(x => { if (!n && (x.name === p.kimlik || x.name === p.ad)) n = x; });
                    if (n) {
                        eslesen.add(n);
                        n.updateWorldMatrix(true, false);
                        const grup = new THREE.Group();
                        grup.name = 'parca:' + p.kimlik;
                        const dunya = n.matrixWorld.clone();
                        n.parent.remove(n);
                        n.matrix.identity(); n.position.set(0, 0, 0); n.quaternion.identity(); n.scale.set(1, 1, 1);
                        grup.add(n);
                        parcaEkle(Object.assign({}, p, { _dunya: dunya }), grup);
                    }
                });
                if (!eslesen.size) {
                    const grup = new THREE.Group();
                    grup.add(g);
                    parcaEkle({ kimlik: '_montaj', ad: 'Montaj' }, grup);
                }
            } catch (e) { hatalar.push('montaj'); }
        }
        if (!parcaGrup.size) {
            yukleme.replaceChildren(...ayikla(ikon('hata'), el('span', null, hatalar.length ? 'Model dosyaları alınamadı. Sunucu bu öğenin dosyalarını vermedi.' : 'Bu CAD öğesinde gösterilecek bir model dosyası yok.')));
            yanCiz();
            return;
        }
        yukleme.remove();
        if (hatalar.length) bildir('Yüklenemeyen parçalar: ' + hatalar.join(', '), 'uyari');
        kutuHesapla();
        olcekBul();
        sahneyiKur();
        sigdir();
        konumla();
        yanCiz();
        cizIste();
    }

    function parcaEkle(p, grup) {
        grup.matrixAutoUpdate = false;
        grup.userData.parca = p.kimlik;
        const m = p._dunya || matris(p.konum);
        taban.set(p.kimlik, m.clone());
        grup.matrix.copy(m);
        grup.traverse(n => {
            if (n.isMesh) {
                n.userData.parca = p.kimlik;
                const mats = Array.isArray(n.material) ? n.material : [n.material];
                mats.forEach(mt => {
                    if (p.renk && mt.color && !mt.map) mt.color.set(p.renk);
                    if ('metalness' in mt) { mt.metalness = Math.min(mt.metalness ?? 0.2, 0.55); mt.roughness = Math.max(mt.roughness ?? 0.6, 0.35); }
                    mt.side = THREE.DoubleSide;
                });
                n.userData.asil = n.material;
            }
        });
        parcaGrup.set(p.kimlik, grup);
    }

    function kutuHesapla() {
        kutu = new THREE.Box3();
        parcaGrup.forEach((g, k) => {
            g.matrix.copy(taban.get(k));
            g.updateMatrixWorld(true);
            const b = new THREE.Box3().setFromObject(g);
            if (!b.isEmpty()) { merkezler.set(k, b.getCenter(new THREE.Vector3())); kutu.union(b); }
        });
        if (kutu.isEmpty()) kutu.set(new THREE.Vector3(-1, -1, -1), new THREE.Vector3(1, 1, 1));
    }

    /* GLB metre, veri mm ise ölçüleri doğru yazmak için oranı bul. */
    function olcekBul() {
        const boy = kutu.getSize(new THREE.Vector3());
        const sahneEn = Math.max(boy.x, boy.y, boy.z);
        let veriEn = 0;
        (veri.parcalar || []).forEach(p => { if (p.olcu) veriEn = Math.max(veriEn, +p.olcu.x || 0, +p.olcu.y || 0, +p.olcu.z || 0); });
        olcek = 1;
        if (veriEn && sahneEn) {
            const r = veriEn / sahneEn;
            if (r > 300 && r < 3000) olcek = 1000;
            else if (r > 3 && r < 30) olcek = 10;
        }
    }

    function sahneyiKur() {
        parcaGrup.forEach(g => sahne.add(g));
        const boy = kutu.getSize(new THREE.Vector3());
        const en = Math.max(boy.x, boy.y, boy.z) || 1;
        const m = kutu.getCenter(new THREE.Vector3());
        izgara = new THREE.GridHelper(en * 3, 30, 0x3a4640, 0x232b27);
        izgara.position.set(m.x, kutu.min.y - en * 0.002, m.z);
        izgara.material.transparent = true;
        izgara.material.opacity = 0.7;
        sahne.add(izgara);
        isik.position.set(m.x + en * 1.5, m.y + en * 2.5, m.z + en * 1.8);
        isik.target.position.copy(m);
        sahne.add(isik.target);
        kesitDuzlem = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
    }

    function sigdir() {
        if (!kamera) return;
        const m = kutu.getCenter(new THREE.Vector3());
        const boy = kutu.getSize(new THREE.Vector3());
        const r = Math.max(boy.length() / 2, 1e-6);
        const uz = r / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * 1.05;
        const yon = new THREE.Vector3(1, 0.75, 1.2).normalize();
        kamera.position.copy(m).addScaledVector(yon, uz);
        kamera.near = uz / 1000; kamera.far = uz * 100;
        kamera.updateProjectionMatrix();
        kontrol.target.copy(m);
        kontrol.update();
        cizIste();
    }

    /* ---------------------------------------------------------------- kinematik ve patlatma */
    function baglantiDonusumu(b, deger) {
        const T = new THREE.Matrix4();
        const eksen = new THREE.Vector3(...(b.eksen || [0, 0, 1])).normalize();
        const merkez = new THREE.Vector3(...(b.merkez || [0, 0, 0])).divideScalar(olcek);
        if (b.tur === 'kayar') {
            T.makeTranslation(eksen.x * deger / olcek, eksen.y * deger / olcek, eksen.z * deger / olcek);
        } else if (b.tur !== 'sabit') {
            const aci = THREE.MathUtils.degToRad(deger) * (b.tur === 'disli' && b.oran ? 1 : 1);
            const R = new THREE.Matrix4().makeRotationAxis(eksen, aci);
            T.makeTranslation(merkez.x, merkez.y, merkez.z).multiply(R).multiply(new THREE.Matrix4().makeTranslation(-merkez.x, -merkez.y, -merkez.z));
        }
        return T;
    }

    function konumla() {
        const ebeveyn = new Map();            // çocuk → {ust, donusum}
        (veri.baglantilar || []).forEach(b => {
            if (!parcaGrup.has(b.b)) return;
            ebeveyn.set(b.b, { ust: b.a, b });
        });
        (veri.parcalar || []).forEach(p => {
            if (p.ust && !ebeveyn.has(p.kimlik) && parcaGrup.has(p.ust)) ebeveyn.set(p.kimlik, { ust: p.ust, b: null });
        });
        /* dişli: oranla bağlı eklemi sürer */
        (veri.baglantilar || []).forEach(b => {
            if (b.tur === 'disli' && b.oran && b.surucu && eklem[b.surucu] != null) eklem[b.kimlik] = eklem[b.surucu] * b.oran;
        });
        const dunya = new Map();
        const ziyaret = new Set();
        const hesapla = k => {
            if (dunya.has(k)) return dunya.get(k);
            const W0 = taban.get(k);
            if (!W0) return new THREE.Matrix4();
            const e = ebeveyn.get(k);
            if (!e || ziyaret.has(k) || !taban.has(e.ust)) { dunya.set(k, W0.clone()); return W0; }
            ziyaret.add(k);
            const Wa = hesapla(e.ust);
            const W0a = taban.get(e.ust);
            const T = e.b ? baglantiDonusumu(e.b, eklem[e.b.kimlik] || 0) : new THREE.Matrix4();
            const W = Wa.clone().multiply(W0a.clone().invert()).multiply(T).multiply(W0);
            dunya.set(k, W);
            return W;
        };
        const genelMerkez = kutu.getCenter(new THREE.Vector3());
        const en = kutu.getSize(new THREE.Vector3()).length() || 1;
        let i = 0;
        parcaGrup.forEach((g, k) => {
            const W = hesapla(k).clone();
            if (patlatma > 0) {
                const m = merkezler.get(k) || genelMerkez;
                const yon = m.clone().sub(genelMerkez);
                if (yon.lengthSq() < 1e-12) yon.set(Math.cos(i * 2.4), 0.5, Math.sin(i * 2.4));
                yon.normalize().multiplyScalar(patlatma * en * 0.45);
                W.premultiply(new THREE.Matrix4().makeTranslation(yon.x, yon.y, yon.z));
            }
            g.matrix.copy(W);
            g.matrixWorldNeedsUpdate = true;
            g.visible = !gizli.has(k);
            i++;
        });
        cizIste();
    }

    /* ---------------------------------------------------------------- kesit */
    function kesitUygula() {
        const duzlemler = kesit.acik ? [kesitDuzlem] : [];
        if (kesit.acik) {
            const ek = { x: 0, y: 1, z: 2 }[kesit.eksen];
            const n = new THREE.Vector3(); n.setComponent(ek, -1);
            const deger = kutu.min.getComponent(ek) + (kutu.max.getComponent(ek) - kutu.min.getComponent(ek)) * kesit.oran;
            kesitDuzlem.set(n, deger);
        }
        parcaGrup.forEach(g => g.traverse(n => {
            if (n.isMesh) (Array.isArray(n.material) ? n.material : [n.material]).forEach(m => { m.clippingPlanes = duzlemler; m.needsUpdate = true; });
        }));
        cizIste();
    }

    /* ---------------------------------------------------------------- seçim */
    const isinci = new THREE.Raycaster();
    function isinAt(e) {
        const r = renderer.domElement.getBoundingClientRect();
        const p = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
        isinci.setFromCamera(p, kamera);
        const hedefler = [];
        parcaGrup.forEach((g, k) => { if (!gizli.has(k)) hedefler.push(g); });
        const vurus = isinci.intersectObjects(hedefler, true);
        return vurus.find(v => !kesit.acik || kesitDuzlem.distanceToPoint(v.point) >= 0) || null;
    }

    function sec(k) {
        if (secili && parcaGrup.has(secili)) vurgula(secili, false);
        secili = k && parcaGrup.has(k) ? k : null;
        if (secili) vurgula(secili, true);
        bilgiCiz();
        yanCiz();
        cizIste();
    }
    function vurgula(k, acik, renk = SECIM) {
        parcaGrup.get(k).traverse(n => {
            if (!n.isMesh) return;
            if (acik) {
                const kopya = (Array.isArray(n.userData.asil) ? n.userData.asil : [n.userData.asil]).map(m => {
                    const c = m.clone();
                    if (c.emissive) { c.emissive = renk.clone(); c.emissiveIntensity = 0.35; }
                    c.clippingPlanes = m.clippingPlanes;
                    return c;
                });
                n.material = Array.isArray(n.userData.asil) ? kopya : kopya[0];
            } else n.material = n.userData.asil;
        });
    }

    function parcaBul(k) { return (veri.parcalar || []).find(p => p.kimlik === k) || { kimlik: k, ad: k }; }

    function bilgiCiz() {
        if (!secili) { bilgi.hidden = true; return; }
        const p = parcaBul(secili);
        const satirlar = [];
        if (p.olcu) satirlar.push(['Ölçüler', ['x', 'y', 'z'].map(a => sayiBicim(+p.olcu[a] || 0)).join(' × ') + ' ' + birim()]);
        if (p.malzeme) satirlar.push(['Malzeme', p.malzeme]);
        if (p.kutle_kg != null) satirlar.push(['Kütle', sayiBicim(+p.kutle_kg) + ' kg']);
        if (p.hacim_mm3 != null) satirlar.push(['Hacim', sayiBicim(+p.hacim_mm3) + ' mm³']);
        const baglar = (veri.baglantilar || []).filter(b => b.a === secili || b.b === secili);
        if (baglar.length) satirlar.push(['Bağlantı', baglar.map(b => (BAGLANTI_AD[b.tur] || b.tur) + ' ↔ ' + (parcaBul(b.a === secili ? b.b : b.a).ad)).join(', ')]);
        const dosyalar = p.dosyalar || {};
        bilgi.hidden = false;
        bilgi.replaceChildren(...ayikla(
            el('header', null, el('span', { sinif: 'lcad-renk', stil: { background: p.renk || '#9aa3ad' } }), el('b', null, p.ad || p.kimlik),
                dugme('Seçimi kaldır', 'kapat', () => sec(null), { yalnizIkon: true, sinif: 'ld-kucuk' })),
            el('dl', null, ...satirlar.flatMap(([a, b]) => [el('dt', null, a), el('dd', null, b)])),
            el('div', { sinif: 'lcad-bilgi-d' },
                ...['step', 'stl', 'glb'].filter(t => dosyalar[t]).map(t => dugme(t.toUpperCase(), 'indir', () => dosyaIndir(dosyalar[t], (p.ad || p.kimlik) + '.' + t), { sinif: 'ld-kucuk' })),
                dugme('Yalnız bunu göster', 'goz', () => { parcaGrup.forEach((_, k) => { if (k !== secili) gizli.add(k); else gizli.delete(k); }); konumla(); yanCiz(); }, { sinif: 'ld-kucuk' }))));
    }

    /* ---------------------------------------------------------------- ölçüm */
    function olcumTemizle() {
        olcum.isaretler.forEach(m => sahne.remove(m));
        if (olcum.cizgi) sahne.remove(olcum.cizgi);
        olcum.noktalar = []; olcum.isaretler = []; olcum.cizgi = null; olcum.etiket = null;
        etiketKatman.replaceChildren();
        cizIste();
    }
    function olcumNokta(p) {
        if (olcum.noktalar.length >= 2) olcumTemizle();
        olcum.noktalar.push(p.clone());
        const r = kutu.getSize(new THREE.Vector3()).length() * 0.006;
        const isaret = new THREE.Mesh(new THREE.SphereGeometry(r, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffd479, depthTest: false }));
        isaret.renderOrder = 10;
        isaret.position.copy(p);
        sahne.add(isaret);
        olcum.isaretler.push(isaret);
        if (olcum.noktalar.length === 2) {
            const [a, b] = olcum.noktalar;
            const g = new THREE.BufferGeometry().setFromPoints([a, b]);
            olcum.cizgi = new THREE.Line(g, new THREE.LineBasicMaterial({ color: 0xffd479, depthTest: false }));
            olcum.cizgi.renderOrder = 10;
            sahne.add(olcum.cizgi);
            const d = a.distanceTo(b) * olcek;
            const fark = b.clone().sub(a).multiplyScalar(olcek);
            olcum.etiket = el('div', { sinif: 'lcad-olcu' }, el('b', null, sayiBicim(d, 4) + ' ' + birim()),
                el('small', null, `Δx ${sayiBicim(fark.x)} · Δy ${sayiBicim(fark.y)} · Δz ${sayiBicim(fark.z)}`));
            olcum.etiket._konum = a.clone().add(b).multiplyScalar(0.5);
            etiketKatman.replaceChildren(...ayikla(olcum.etiket));
            ipucu.textContent = 'Uzaklık: ' + sayiBicim(d, 4) + ' ' + birim() + '. Yeni ölçüm için bir noktaya tıkla.';
        } else ipucu.textContent = 'İkinci noktayı seç.';
        cizIste();
    }
    function etiketleriYerlestir() {
        if (!olcum.etiket || !olcum.etiket._konum) return;
        const v = olcum.etiket._konum.clone().project(kamera);
        const r = renderer.domElement.getBoundingClientRect();
        olcum.etiket.style.transform = `translate(${(v.x + 1) / 2 * r.width}px, ${(1 - v.y) / 2 * r.height}px) translate(-50%, -130%)`;
        olcum.etiket.hidden = v.z > 1;
    }

    /* ---------------------------------------------------------------- fare */
    function olaylar() {
        let bas = null;
        renderer.domElement.addEventListener('pointerdown', e => { bas = { x: e.clientX, y: e.clientY }; });
        renderer.domElement.addEventListener('pointerup', e => {
            if (!bas || Math.hypot(e.clientX - bas.x, e.clientY - bas.y) > 5 || e.button !== 0) { bas = null; return; }
            bas = null;
            const v = isinAt(e);
            if (olcum.acik) { if (v) olcumNokta(v.point); return; }
            let n = v && v.object;
            while (n && !n.userData.parca) n = n.parent;
            sec(n ? n.userData.parca : null);
        });
        renderer.domElement.addEventListener('pointermove', e => {
            if (e.buttons) return;
            const v = isinAt(e);
            renderer.domElement.style.cursor = v ? (olcum.acik ? 'crosshair' : 'pointer') : (olcum.acik ? 'crosshair' : 'grab');
        });
        sahneKap.addEventListener('keydown', e => {
            if (e.target !== sahneKap) return;
            if (e.key === 'f' || e.key === 'F') { e.preventDefault(); sigdir(); }
            if (e.key === 'Escape') { if (olcum.acik) olcumAc(false); else sec(null); }
            if (e.key === 'm' || e.key === 'M') olcumAc(!olcum.acik);
        });
    }

    function olcumAc(acik) {
        olcum.acik = acik;
        if (!acik) olcumTemizle();
        ipucu.hidden = !acik;
        ipucu.textContent = 'Ölçüm: modelde iki noktaya tıkla. Esc bırakır.';
        aracCiz();
    }

    /* ---------------------------------------------------------------- araç çubuğu */
    function aracCiz() {
        const tus = (ad, ik, secili_, fn, ipucu_) => {
            const b = dugme(ad, ik, fn, { yalnizIkon: true, ipucu: ipucu_ || ad, sinif: secili_ ? 'ld-secili' : '' });
            b.setAttribute('aria-pressed', String(!!secili_));
            return b;
        };
        const patlat = el('input', { type: 'range', min: 0, max: 100, value: Math.round(patlatma * 100), 'aria-label': 'Patlatılmış görünüm' });
        patlat.addEventListener('input', () => { patlatma = patlat.value / 100; konumla(); });
        const kesitKap = el('span', { sinif: 'lcad-kesit', hidden: !kesit.acik });
        const eksen = el('select', { 'aria-label': 'Kesit ekseni' }, ...['x', 'y', 'z'].map(a => el('option', { value: a, selected: kesit.eksen === a || null }, a.toUpperCase())));
        eksen.addEventListener('change', () => { kesit.eksen = eksen.value; kesitUygula(); });
        const oran = el('input', { type: 'range', min: 0, max: 1000, value: Math.round(kesit.oran * 1000), 'aria-label': 'Kesit konumu' });
        oran.addEventListener('input', () => { kesit.oran = oran.value / 1000; kesitUygula(); });
        kesitKap.append(eksen, oran);
        arac.replaceChildren(...ayikla(
            tus('Sığdır (F)', 'hedef', false, () => sigdir()),
            el('label', { sinif: 'lcad-kaydirici', title: 'Patlatılmış görünüm' }, ikon('patlat'), patlat),
            tus('Kesit', 'kesit', kesit.acik, () => { kesit.acik = !kesit.acik; kesitUygula(); aracCiz(); }),
            kesitKap,
            tus('Ölç (M)', 'olcu', olcum.acik, () => olcumAc(!olcum.acik)),
            tus('Tel kafes', 'kup', telKafes, () => {
                telKafes = !telKafes;
                parcaGrup.forEach(g => g.traverse(n => { if (n.isMesh) (Array.isArray(n.material) ? n.material : [n.material]).forEach(m => { m.wireframe = telKafes; }); }));
                aracCiz(); cizIste();
            }),
            tus('Izgara', 'tablo', izgara ? izgara.visible : true, () => { if (izgara) { izgara.visible = !izgara.visible; aracCiz(); cizIste(); } })));
    }

    /* ---------------------------------------------------------------- yan panel */
    function yanCiz() {
        const sekmeler = [['parcalar', 'Parçalar', (veri.parcalar || []).length], ['baglantilar', 'Bağlantılar', (veri.baglantilar || []).length],
            ['hareket', 'Hareket', hareketliler().length], ['analiz', 'Analiz', (veri.analiz || []).length],
            ['parametre', 'Parametreler', Object.keys(veri.parametreler || {}).length]].filter(([a, , n]) => n || a === 'parcalar');
        if (!sekmeler.some(s => s[0] === yanSekmeAd)) yanSekmeAd = 'parcalar';
        yanSekme.replaceChildren(...ayikla(...sekmeler.map(([a, ad, n]) => {
            const b = el('button', { type: 'button', role: 'tab', 'aria-selected': String(a === yanSekmeAd), sinif: 'lcad-ys' }, ad, n ? el('small', null, String(n)) : null);
            b.addEventListener('click', () => { yanSekmeAd = a; yanCiz(); });
            return b;
        })));
        const f = { parcalar: parcaAgaci, baglantilar: baglantiListesi, hareket: hareketPaneli, analiz: analizPaneli, parametre: parametrePaneli }[yanSekmeAd];
        yanGovde.replaceChildren(...ayikla(f()));
    }

    function parcaAgaci() {
        const parcalar = veri.parcalar || [];
        const cocuk = new Map();
        parcalar.forEach(p => { const u = p.ust && parcalar.some(x => x.kimlik === p.ust) ? p.ust : null; if (!cocuk.has(u)) cocuk.set(u, []); cocuk.get(u).push(p); });
        const toplam = parcalar.reduce((t, p) => t + (+p.kutle_kg || 0), 0);
        const liste = el('ul', { sinif: 'lcad-agac', role: 'tree' });
        const dal = (u, kap, derin) => (cocuk.get(u) || []).forEach(p => {
            const yuklu = parcaGrup.has(p.kimlik);
            const goz = dugme(gizli.has(p.kimlik) ? 'Göster' : 'Gizle', gizli.has(p.kimlik) ? 'gozkapali' : 'goz', e => {
                e.stopPropagation();
                if (gizli.has(p.kimlik)) gizli.delete(p.kimlik); else gizli.add(p.kimlik);
                konumla(); yanCiz();
            }, { yalnizIkon: true, sinif: 'ld-kucuk' });
            const li = el('li', { role: 'treeitem', 'aria-selected': String(secili === p.kimlik), sinif: 'lcad-agac-oge' + (gizli.has(p.kimlik) ? ' lcad-gizli' : '') + (yuklu ? '' : ' lcad-yuksuz'), stil: { paddingLeft: (8 + derin * 14) + 'px' } },
                el('button', { type: 'button', sinif: 'lcad-agac-ad', onclick: () => sec(secili === p.kimlik ? null : p.kimlik), disabled: !yuklu || null },
                    el('span', { sinif: 'lcad-renk', stil: { background: p.renk || '#9aa3ad' } }), el('span', null, p.ad || p.kimlik),
                    p.malzeme ? el('small', null, p.malzeme) : null),
                p.kutle_kg != null ? el('small', { sinif: 'lcad-kutle' }, sayiBicim(+p.kutle_kg) + ' kg') : null, yuklu ? goz : null);
            kap.appendChild(li);
            dal(p.kimlik, kap, derin + 1);
        });
        dal(null, liste, 0);
        return el('div', null, liste,
            el('div', { sinif: 'lcad-ozet' }, el('span', null, parcalar.length + ' parça'), toplam ? el('span', null, 'toplam ' + sayiBicim(toplam) + ' kg') : null, el('span', null, 'birim ' + birim()),
                gizli.size ? dugme('Hepsini göster', 'goz', () => { gizli.clear(); konumla(); yanCiz(); }, { sinif: 'ld-kucuk' }) : null));
    }

    function baglantiListesi() {
        const b = veri.baglantilar || [];
        if (!b.length) return el('p', { sinif: 'lcad-bos' }, 'Bağlantı yok.');
        return el('ul', { sinif: 'lcad-bag' }, ...b.map(x => el('li', null,
            el('span', { sinif: 'lt-rozet' }, BAGLANTI_AD[x.tur] || x.tur),
            el('button', { type: 'button', sinif: 'ls-bag', onclick: () => sec(x.a) }, parcaBul(x.a).ad),
            el('span', null, '↔'),
            el('button', { type: 'button', sinif: 'ls-bag', onclick: () => sec(x.b) }, parcaBul(x.b).ad),
            el('small', null, [x.eksen ? 'eksen (' + x.eksen.join(', ') + ')' : '', x.sinir ? 'sınır ' + x.sinir.join(' … ') + (x.tur === 'kayar' ? ' ' + birim() : '°') : '', x.oran ? 'oran ' + x.oran : ''].filter(Boolean).join(' · ')))));
    }

    function hareketliler() { return (veri.baglantilar || []).filter(b => b.tur && b.tur !== 'sabit' && parcaGrup.has(b.b)); }
    function hareketPaneli() {
        const h = hareketliler();
        const kap = el('div', { sinif: 'lcad-hareket' });
        if (!h.length) { kap.appendChild(el('p', { sinif: 'lcad-bos' }, 'Hareketli eklem yok.')); return kap; }
        h.forEach(b => {
            const sinir = Array.isArray(b.sinir) && b.sinir.length === 2 ? b.sinir : (b.tur === 'kayar' ? [0, 100] : [-180, 180]);
            const deger = eklem[b.kimlik] ?? Math.max(sinir[0], Math.min(sinir[1], 0));
            const yazi = el('output', null, sayiBicim(deger) + (b.tur === 'kayar' ? ' ' + birim() : '°'));
            const r = el('input', { type: 'range', min: sinir[0], max: sinir[1], step: (sinir[1] - sinir[0]) / 360, value: deger, 'aria-label': (b.kimlik) + ' eklemi' });
            r.addEventListener('input', () => { eklem[b.kimlik] = +r.value; yazi.textContent = sayiBicim(+r.value) + (b.tur === 'kayar' ? ' ' + birim() : '°'); konumla(); });
            kap.appendChild(el('label', { sinif: 'lcad-eklem' },
                el('span', null, el('b', null, b.kimlik), ' ', el('small', null, (BAGLANTI_AD[b.tur] || b.tur) + ': ' + parcaBul(b.a).ad + ' ↔ ' + parcaBul(b.b).ad)), r, yazi));
        });
        const kareler = (veri.kinematik && veri.kinematik.kareler) || [];
        const alt = el('div', { sinif: 'lcad-hareket-alt' },
            dugme('Sıfırla', 'yenile', () => { Object.keys(eklem).forEach(k => delete eklem[k]); konumla(); yanCiz(); }, { sinif: 'ld-kucuk' }));
        if (kareler.length > 1) alt.prepend(dugme(animasyon ? 'Durdur' : 'Hareketi oynat', animasyon ? 'duraklat' : 'oynat', () => oynat(kareler), { sinif: 'ld-kucuk ld-ana' }));
        if (veri.kinematik && veri.kinematik.serbestlik != null) alt.appendChild(el('small', null, 'Serbestlik derecesi: ' + veri.kinematik.serbestlik));
        kap.appendChild(alt);
        return kap;
    }

    function oynat(kareler) {
        if (animasyon) { cancelAnimationFrame(animasyon); animasyon = null; yanCiz(); return; }
        const sirali = [...kareler].sort((a, b) => a.t - b.t);
        const t0 = sirali[0].t, t1 = sirali[sirali.length - 1].t || 1;
        const bas = performance.now();
        const adim = () => {
            if (kapandi) return;
            const t = t0 + ((performance.now() - bas) / 1000) % Math.max(0.001, t1 - t0);
            let i = 0;
            while (i < sirali.length - 2 && sirali[i + 1].t < t) i++;
            const a = sirali[i], b = sirali[i + 1] || a;
            const r = b.t === a.t ? 0 : (t - a.t) / (b.t - a.t);
            for (const k of new Set([...Object.keys(a.eklemler || {}), ...Object.keys(b.eklemler || {})])) {
                const x = (a.eklemler || {})[k] ?? 0, y = (b.eklemler || {})[k] ?? x;
                eklem[k] = x + (y - x) * r;
            }
            konumla();
            animasyon = requestAnimationFrame(adim);
        };
        animasyon = requestAnimationFrame(adim);
        yanCiz();
    }

    function analizPaneli() {
        const liste = veri.analiz || [];
        if (!liste.length) return el('p', { sinif: 'lcad-bos' }, 'Analiz sonucu yok. Modelden dayanım, kütle ya da çakışma analizi isteyebilirsin.');
        return el('div', { sinif: 'lcad-analiz' }, ...liste.map(a => {
            const s = a.sonuc || {};
            const satirlar = Object.entries(s).filter(([, d]) => d == null || typeof d !== 'object' || (Array.isArray(d) && d.length <= 4 && d.every(x => typeof x === 'number')));
            const kart = el('article', { sinif: 'lcad-analiz-oge' },
                el('header', null, el('b', null, ANALIZ_AD[a.tur] || a.tur), a.parca ? el('button', { type: 'button', sinif: 'ls-bag', onclick: () => sec(a.parca) }, parcaBul(a.parca).ad) : null),
                a.ozet ? el('p', null, a.ozet) : null,
                satirlar.length ? el('dl', null, ...satirlar.flatMap(([k, d]) => [el('dt', null, k.replace(/_/g, ' ')), el('dd', null, Array.isArray(d) ? '(' + d.map(x => sayiBicim(x)).join(', ') + ')' : typeof d === 'number' ? sayiBicim(d) : String(d))])) : null);
            const nokta = s.konum || s.nokta || s.merkez;
            if (Array.isArray(nokta) && nokta.length === 3) kart.appendChild(dugme('Sahnede göster', 'hedef', () => noktaGoster(nokta), { sinif: 'ld-kucuk' }));
            const ciftler = s.ciftler || s.cakisanlar;
            if (Array.isArray(ciftler) && ciftler.length) kart.appendChild(dugme('Çakışanları vurgula', 'uyari', () => {
                const kumeler = new Set(ciftler.flat());
                parcaGrup.forEach((_, k) => vurgula(k, kumeler.has(k), new THREE.Color('#ff7a6b')));
                cizIste();
            }, { sinif: 'ld-kucuk' }));
            return kart;
        }));
    }
    let noktaIsaret = null;
    function noktaGoster(n) {
        if (noktaIsaret) sahne.remove(noktaIsaret);
        const r = kutu.getSize(new THREE.Vector3()).length() * 0.012;
        noktaIsaret = new THREE.Mesh(new THREE.SphereGeometry(r, 20, 14), new THREE.MeshBasicMaterial({ color: 0xff8fb0, depthTest: false }));
        noktaIsaret.renderOrder = 11;
        noktaIsaret.position.set(n[0] / olcek, n[1] / olcek, n[2] / olcek);
        sahne.add(noktaIsaret);
        cizIste();
    }

    function parametrePaneli() {
        const p = veri.parametreler || {};
        const girdiler = {};
        const kap = el('div', { sinif: 'lcad-param' });
        Object.entries(p).forEach(([k, d]) => {
            const g = el('input', { type: typeof d === 'number' ? 'number' : 'text', value: d, step: 'any', 'aria-label': k });
            girdiler[k] = g;
            kap.appendChild(el('label', null, el('span', null, k.replace(/_/g, ' ')), g));
        });
        kap.appendChild(el('div', { sinif: 'lcad-param-alt' },
            el('small', null, 'Değiştirip “Sohbette iste”ye bas: model kodu bu değerlerle yeniden çalıştırır.'),
            dugme('Sohbette iste', 'sohbet', () => {
                const degisen = Object.entries(girdiler).filter(([k, g]) => String(g.value) !== String(p[k])).map(([k, g]) => `${k} = ${g.value}`);
                if (!degisen.length) return bildir('Bir değer değiştirmedin.', 'bilgi');
                yay('girdiye-yaz', `“${oge.veri.ad || 'CAD modeli'}” parametrelerini değiştir ve modeli yeniden üret: ${degisen.join(', ')}. Değişen ölçüleri ve kütleyi karşılaştır.`);
            }, { sinif: 'ld-kucuk ld-ana' })));
        return kap;
    }

    /* ---------------------------------------------------------------- indirme */
    async function dosyaIndir(yol, ad) {
        try {
            const { blob } = await gpuBlob(`/tuval/${encodeURIComponent(oge.kimlik)}/dosya?yol=${encodeURIComponent(yol)}`, { sure: 300000 });
            indirBlob(blob, ad);
        } catch (e) { bildir(e.message, 'hata'); }
    }
    const indirDinle = dinle('cad-indir', capa => {
        const o = [];
        const m = veri.montaj || {};
        const ad = (oge.veri.ad || 'model').replace(/[^\wçğıöşüÇĞİÖŞÜ .-]+/g, '').trim() || 'model';
        ['step', 'glb', 'stl'].forEach(t => { if (m[t]) o.push({ metin: 'Montaj (' + t.toUpperCase() + ')', ikon: 'indir', fn: () => dosyaIndir(m[t], ad + '.' + t) }); });
        (veri.parcalar || []).forEach(p => ['step', 'stl'].forEach(t => {
            if (p.dosyalar && p.dosyalar[t]) o.push({ metin: sinirla(p.ad || p.kimlik, 28) + ' (' + t.toUpperCase() + ')', ikon: 'indir', fn: () => dosyaIndir(p.dosyalar[t], (p.ad || p.kimlik) + '.' + t) });
        }));
        if (renderer) o.push('-', { metin: 'Görünümü PNG olarak kaydet', ikon: 'kamera', fn: () => { renderer.render(sahne, kamera); renderer.domElement.toBlob(b => b && indirBlob(b, ad + '.png')); } });
        if (meta().kod) o.push({ metin: 'CAD kodunu indir (.py)', ikon: 'kod', fn: () => indirBlob(new Blob([meta().kod], { type: 'text/x-python' }), ad + '.py') });
        if (!o.length) o.push({ metin: 'İndirilecek dosya yok', kapali: true });
        menu(capa, o);
    });
    const meta = () => oge.veri.meta || {};

    /* ---------------------------------------------------------------- dış */
    function guncelle(yeni) {
        if (!yeni || (yeni.veri.surum === oge.veri.surum && yeni.guncelleme === oge.guncelleme)) return;
        oge = yeni;
        const eskiKod = JSON.stringify((veri.parcalar || []).map(p => p.dosyalar));
        veri = coz(oge);
        if (JSON.stringify((veri.parcalar || []).map(p => p.dosyalar)) !== eskiKod && sahne) {
            parcaGrup.forEach(g => sahne.remove(g));
            parcaGrup.clear(); taban.clear(); merkezler.clear(); secili = null;
            if (izgara) sahne.remove(izgara);
            kok.querySelector('.lcad-sahne').appendChild(yukleme);
            yukleme.replaceChildren(...ayikla(el('span', { sinif: 'lak-donen' }), el('span', null, 'Yeni sürüm yükleniyor')));
            yukle();
        } else { konumla(); yanCiz(); bilgiCiz(); }
    }

    function kapat() {
        kapandi = true;
        indirDinle();
        if (animasyon) cancelAnimationFrame(animasyon);
        if (gozlemci) gozlemci.disconnect();
        if (kontrol) kontrol.dispose();
        if (sahne) sahne.traverse(n => {
            if (n.geometry) n.geometry.dispose();
            if (n.material) (Array.isArray(n.material) ? n.material : [n.material]).forEach(m => { for (const k in m) if (m[k] && m[k].isTexture) m[k].dispose(); m.dispose(); });
        });
        if (renderer) { renderer.dispose(); try { renderer.forceContextLoss(); } catch { /* */ } }
        kok.remove();
    }

    return { kimlik: oge.kimlik, kok, baslat, guncelle, kapat };
}

