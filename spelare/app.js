// Lontano – karaoke. Texten följer låtens eget ljud: en mp3 i R2 som appens
// server (apps-backend) lämnar ut, en låt i taget när den spelas. Lokalt
// (spelare.py) spelas filerna i ut/mp3/ när de finns.

// Appens server. Låtarna ligger under /music/cantabile/<id>-<hash>.mp3.
const MUSIK_URL = 'https://the-driver-voice.passanger-voice.workers.dev';

const $ = s => document.querySelector(s);
const rulle = $('#rulle');
const klamp = (x, a, b) => Math.min(b, Math.max(a, x));
const tid = s => (isFinite(s) && s >= 0 ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : '0:00');
const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = s => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

// Adresserna: <bas>/<artist>/<låt>?vy=puls&t=1:23. Basen är index.html:s mapp,
// eller <base> i 404.html när GitHub Pages svarar på en låts adress (där finns
// ingen fil, så Pages skickar 404.html, som är spelaren igen).
const BAS = new URL('.', document.baseURI).pathname;
// pushState byter adressen; utan <base> skulle de relativa sökvägarna
// (bibliotek/…, ljud/…) då räknas från låtens adress i stället för från basen.
if (!document.querySelector('base')) document.head.prepend(Object.assign(document.createElement('base'), { href: BAS }));
const VYER = ['platta', 'puls', 'bild', 'ren'];
const STANDARDVY = 'bild';

let lagrat = {};
try { lagrat = JSON.parse(localStorage.getItem('karaoke') || '{}'); } catch {}
// Det som Spotify-inloggningen sparade (med nycklar) behövs inte längre.
try { ['karaoke-spotify', 'karaoke-spotify-inloggning', 'karaoke-spotify-klient'].forEach(k => localStorage.removeItem(k)); } catch {}
const S = {
  album: [],                       // alla album, med .artist
  latar: [],                       // alla låtar i ordning, med .album
  lat: null,
  R: [],                           // raderna: {t, e, w: [[start, slut, ord], …]}
  variant: VYER.includes(lagrat.variant) ? lagrat.variant : STANDARDVY,
  variantFranLank: false,          // ?vy= gäller besöket men sparas inte
  // s; plus = texten tidigare. Synken från Spotify-tiden (synk, kalla) gällde
  // Spotifys fördröjning och tas inte med.
  synk: typeof lagrat.ljudsynk === 'number' ? lagrat.ljudsynk : 0,
  motor: null,
};
function spara() {
  try {
    localStorage.setItem('karaoke', JSON.stringify({
      variant: S.variantFranLank ? lagrat.variant : S.variant, ljudsynk: S.synk,
      senaste: S.lat ? { id: S.lat.id, t: ljud.tid() } : null,
    }));
  } catch {}
}

/* =====================================================================
   Ljudet
   ===================================================================== */

const adress = (lat, lokalt = lat.lokal) => lokalt
  ? `ljud/${encodeURIComponent(lat.mp3)}`
  : `${MUSIK_URL}/music/cantabile/${encodeURIComponent(lat.mp3)}`;

// Ett <audio> spelar låten; currentTime är tiden texten följer. Ett andra
// <audio> hämtar nästa låt i förväg när den här har spelat 80 %, så att
// bytet går fort (filerna sparas länge i webbläsarens cache).
const ljud = {
  el: new Audio(), forladd: new Audio(),
  lat: null, laddar: false, vantandeHopp: 0,
  init() {
    const el = this.el;
    el.preload = 'metadata';
    this.forladd.preload = 'auto';
    this.forladd.muted = true;
    el.addEventListener('ended', () => nasta({ auto: true }));
    // Knappen visar att låten laddar: när den ska spela men inte hunnit få ljud.
    const laddar = pa => () => { this.laddar = pa(); uiSpela(); };
    el.addEventListener('loadstart', laddar(() => this.ville));
    el.addEventListener('waiting', laddar(() => !el.paused));
    el.addEventListener('play', laddar(() => el.readyState < 3));
    for (const typ of ['playing', 'canplay', 'pause']) el.addEventListener(typ, laddar(() => false));
    el.addEventListener('loadedmetadata', () => {
      if (this.vantandeHopp) { el.currentTime = Math.min(this.vantandeHopp, el.duration || Infinity); this.vantandeHopp = 0; }
      if (el.paused) this.laddar = false;
      uiSpela();
    });
    el.addEventListener('timeupdate', () => { this.forladdNasta(); mediaPosition(); });
    el.addEventListener('error', () => {
      const lat = this.lat;
      // Lokalt först; saknas filen där tas den från servern.
      if (lat?.lokal && el.src.includes('ljud/')) {
        lat.lokal = false;
        const t = this.tid(), spela = !el.paused || this.ville;
        this.ladda(lat, { starta: spela, t }).catch(() => {});
        return;
      }
      this.laddar = false;
      uiSpela();
      visaToast('Låten går inte att hämta – kontrollera nätet');
    });
  },
  ville: false,                    // spela så fort det går (efter ett fel lokalt)
  ladda(lat, { starta, t = 0 }) {
    this.lat = lat;
    const src = new URL(adress(lat), document.baseURI).href;
    if (this.el.src !== src) {
      this.el.src = src;
      this.vantandeHopp = t;
    } else if (this.el.readyState >= 1) this.el.currentTime = t;
    else this.vantandeHopp = t;
    this.ville = starta;
    if (!starta) { this.el.pause(); return Promise.resolve(); }
    return this.spela();
  },
  spela() {
    return this.el.play().catch(e => {
      // Utan ett tryck först får sidan inte spela (autoplay); då väntar knappen.
      if (e.name !== 'NotAllowedError' && e.name !== 'AbortError') throw e;
    }).finally(() => uiSpela());
  },
  forladdNasta() {
    const el = this.el, d = el.duration;
    if (!d || el.currentTime / d < 0.8 || !this.lat) return;
    const lista = this.lat.album.latar, n = lista[lista.indexOf(this.lat) + 1];
    if (!n) return;
    const src = new URL(adress(n), document.baseURI).href;
    if (this.forladd.src !== src) this.forladd.src = src;
  },
  tid() { return this.vantandeHopp || this.el.currentTime || 0; },
  langd() { return isFinite(this.el.duration) && this.el.duration > 0 ? this.el.duration : S.lat?.langd || 0; },
  spelar() { return !this.el.paused && !this.el.ended; },
  vaxla() { if (this.el.paused) { this.ville = true; this.spela(); } else { this.ville = false; this.el.pause(); } },
  hoppa(s) {
    s = klamp(s, 0, Math.max(0, this.langd() - 0.25));
    if (this.el.readyState >= 1) this.el.currentTime = s;
    else this.vantandeHopp = s;
    mediaPosition();
  },
  stoppa() { this.el.pause(); },
};
ljud.init();

const synkNu = () => S.synk;
const lattTid = () => ljud.tid() + synkNu();

// Låsskärmen och mediaknapparna (mobilen, hörlurar, tangentbordet).
const media = 'mediaSession' in navigator ? navigator.mediaSession : null;
function mediaInfo(lat) {
  if (!media || typeof MediaMetadata === 'undefined') return;
  const bild = lat.album.omslag || lat.bild;
  media.metadata = new MediaMetadata({
    title: lat.titel, artist: lat.album.artist, album: lat.album.titel,
    artwork: bild ? [{ src: new URL(bild, document.baseURI).href, sizes: '640x640', type: 'image/jpeg' }] : [],
  });
}
let senastPosition = 0;
function mediaPosition() {
  if (!media?.setPositionState || !S.lat) return;
  const nu = performance.now();
  if (nu - senastPosition < 1000) return;
  senastPosition = nu;
  const d = ljud.langd();
  try { media.setPositionState({ duration: d, position: klamp(ljud.tid(), 0, d), playbackRate: 1 }); } catch {}
}
if (media) {
  const handlingar = {
    play: () => ljud.spela(),
    pause: () => ljud.stoppa(),
    seekto: d => ljud.hoppa(d.seekTime),
    seekbackward: d => ljud.hoppa(ljud.tid() - (d.seekOffset || 10)),
    seekforward: d => ljud.hoppa(ljud.tid() + (d.seekOffset || 10)),
    previoustrack: () => foregaende(),
    nexttrack: () => nasta(),
  };
  for (const [namn, f] of Object.entries(handlingar)) { try { media.setActionHandler(namn, f); } catch {} }
}

/* =====================================================================
   Rullarna
   ===================================================================== */

function sokRad(t) { let lo = 0, hi = S.R.length - 1, s = -1; while (lo <= hi) { const m = (lo + hi) >> 1; if (S.R[m].t <= t) { s = m; lo = m + 1; } else hi = m - 1; } return s; }
function oavslutad(t) { let lo = 0, hi = S.R.length - 1, s = S.R.length; while (lo <= hi) { const m = (lo + hi) >> 1; if (S.R[m].e + 0.25 > t) { s = m; hi = m - 1; } else lo = m + 1; } return s; }
const ordP = (w, t) => klamp((t - w[0]) / Math.max(0.05, w[1] - w[0]), 0, 1);
function radEl(r, i, tagg = 'div') {
  const el = document.createElement(tagg);
  el.className = 'rad'; el.dataset.i = i;
  el.ord = r.w.map((w, k) => {
    if (k) el.append(' ');
    const s = document.createElement('span');
    s.className = 'ord'; s.textContent = w[2]; s._p = -1;
    el.append(s); return s;
  });
  return el;
}
function pausEl() { const p = document.createElement('div'); p.className = 'paus'; p.innerHTML = '<i></i><i></i><i></i>'; return p; }
function hoppaTillRad(i) {
  ljud.hoppa(S.R[i].t - 0.15 - synkNu());
  if (!ljud.spelar()) ljud.vaxla();
}

// Platta: hela texten rullar, raden som sjungs en tredjedel ner.
function platta() {
  let lista, rader, pauser, idx = -2, aktivP = null;
  return {
    bygg(rot) {
      lista = document.createElement('div'); lista.className = 'lista';
      rader = []; pauser = [];
      S.R.forEach((r, i) => {
        const fore = i ? S.R[i - 1].e : 0;
        if (r.t - fore > 5) { const p = { el: pausEl(), fran: fore, till: r.t }; pauser.push(p); lista.append(p.el); }
        const el = radEl(r, i); rader.push(el); lista.append(el);
      });
      const slut = document.createElement('div'); slut.className = 'slut'; lista.append(slut);
      lista.addEventListener('click', e => { const el = e.target.closest('.rad'); if (el) hoppaTillRad(+el.dataset.i); });
      rot.append(lista); idx = -2; aktivP = null;
    },
    satt(t) {
      const i = sokRad(t);
      const p = pauser.find(x => t >= x.fran + 0.4 && t < x.till) || null;
      if (p !== aktivP) { aktivP?.el.classList.remove('aktiv'); p?.el.classList.add('aktiv'); aktivP = p; idx = -2; }
      if (p) { const f = (t - p.fran) / (p.till - p.fran); [...p.el.children].forEach((d, k) => d.classList.toggle('pa', f >= (k + 1) / 3.2)); }
      const a = p ? -1 : i;
      if (i !== idx) {
        idx = i;
        rader.forEach((el, k) => { el.classList.toggle('aktiv', k === a); el.classList.toggle('sjungen', k <= i && k !== a); });
        requestAnimationFrame(() => {
          const mal = p?.el || rader[Math.max(i, 0)];
          if (mal) lista.style.transform = `translateY(${innerHeight * 0.36 - mal.offsetTop}px)`;
        });
      }
      if (a >= 0) {
        rader[a].ord.forEach((s, k) => {
          const v = Math.round(ordP(S.R[a].w[k], t) * 100) / 100;
          if (v !== s._p) { s._p = v; s.style.setProperty('--p', v); }
        });
      }
    },
  };
}

// Puls: en rad i taget, stort och centrerat; ljuset pulserar på varje ord.
function puls() {
  let forra, nu, nasta, ned, cur = -2;
  const fyll = (plats, i, animera) => {
    plats.textContent = ''; plats.ord = [];
    if (i < 0 || i >= S.R.length) return;
    const el = radEl(S.R[i], i, 'span'); plats.ord = el.ord; plats.append(...el.childNodes);
    if (animera) { plats.classList.remove('in'); void plats.offsetWidth; plats.classList.add('in'); }
  };
  return {
    bygg(rot) {
      const g = document.createElement('div'); g.className = 'glod'; rot.append(g);
      const scen = document.createElement('div'); scen.className = 'scen';
      forra = document.createElement('div'); forra.className = 'forra';
      nu = document.createElement('div'); nu.className = 'nu';
      ned = pausEl();
      nasta = document.createElement('div'); nasta.className = 'nasta';
      scen.append(forra, nu, ned, nasta);
      nu.addEventListener('click', () => { if (cur < S.R.length) hoppaTillRad(cur); });
      rot.append(scen); cur = -2;
    },
    satt(t) {
      const R = S.R, c = oavslutad(t);
      if (c !== cur) {
        const fram = c === cur + 1; cur = c;
        fyll(forra, c - 1, fram); fyll(nu, c, fram); fyll(nasta, c + 1, fram);
        if (c === 0) forra.innerHTML = `<span class="titelkort">${h(S.lat.titel)}</span>`;
      }
      if (c >= R.length) { rulle.style.setProperty('--puls', 0); ned.style.visibility = 'hidden'; return; }
      const kvar = R[c].t - t, glapp = R[c].t - (c ? R[c - 1].e : 0);
      nu.classList.toggle('vilar', kvar > 2.5);
      nu.ord.forEach((s, k) => { const w = R[c].w[k]; s.classList.toggle('klar', t >= w[1]); s.classList.toggle('nu-ord', t >= w[0] && t < w[1] + 0.08); });
      let p = 0; for (const w of R[c].w) if (w[0] <= t) p = Math.max(p, Math.exp(-(t - w[0]) * 3.5));
      rulle.style.setProperty('--puls', p.toFixed(3));
      const vila = glapp > 5 && kvar > 0;
      ned.style.visibility = vila ? 'visible' : 'hidden';
      if (vila) { const f = 1 - kvar / glapp; [...ned.children].forEach((d, k) => d.classList.toggle('pa', f >= (k + 1) / 3.2)); }
    },
  };
}

// Bild: låtens bild fyller skärmen och zoomar sakta. Raden som sjungs och
// nästa rad ligger i nedre tredjedelen; under långa instrumentala partier
// tonas texten bort och bara bilden syns (i introt: låtens titel).
function bakgrundEl() {
  const b = document.createElement('div'); b.className = 'bakgrund';
  if (S.lat.bild) b.style.backgroundImage = `url("${S.lat.bild}")`; else b.classList.add('tom');
  return b;
}

function bild() {
  let text, nu, nasta, cur = -2;
  const fyll = (plats, i) => {
    plats.textContent = ''; plats.ord = [];
    if (i < 0 || i >= S.R.length) return;
    const el = radEl(S.R[i], i, 'span'); plats.ord = el.ord; plats.append(...el.childNodes);
  };
  return {
    bygg(rot) {
      const b = bakgrundEl();
      const ton = document.createElement('div'); ton.className = 'ton';
      text = document.createElement('div'); text.className = 'text';
      const kort = document.createElement('div'); kort.className = 'titelkort';
      kort.innerHTML = `<b>${h(S.lat.titel)}</b><span>${h(S.lat.album.artist)} · ${h(S.lat.album.titel)}</span>`;
      nu = document.createElement('div'); nu.className = 'nu';
      nasta = document.createElement('div'); nasta.className = 'nasta';
      text.append(kort, nu, nasta);
      nu.addEventListener('click', () => { if (cur < S.R.length) hoppaTillRad(cur); });
      rot.append(b, ton, text); cur = -2;
      if (S.lat.bild) rot.append(aiStampel());
    },
    satt(t) {
      const R = S.R, c = oavslutad(t);
      if (c !== cur) {
        const fram = c === cur + 1; cur = c;
        fyll(nu, c); fyll(nasta, c + 1);
        if (fram) { nu.classList.remove('in'); void nu.offsetWidth; nu.classList.add('in'); }
      }
      if (c >= R.length) { text.classList.add('vilar'); text.classList.remove('intro'); return; }
      const kvar = R[c].t - t, glapp = R[c].t - (c ? R[c - 1].e : 0);
      const vilar = glapp > 5 && kvar > 2.5;
      text.classList.toggle('intro', vilar && c === 0);
      text.classList.toggle('vilar', vilar && c > 0);
      nu.ord.forEach((s, k) => {
        const v = Math.round(ordP(R[c].w[k], t) * 100) / 100;
        if (v !== s._p) { s._p = v; s.style.setProperty('--p', v); }
      });
    },
  };
}

// Bara bild: låtens bild utan någon text – för att bara lyssna, eller sjunga utantill.
function ren() {
  return {
    bygg(rot) {
      rot.append(bakgrundEl());
      if (S.lat.bild) rot.append(aiStampel());
    },
    satt() {},
  };
}

const VARIANTER = { platta, puls, bild, ren };

// En diskret märkning nere till höger där bilderna visas stora.
function aiStampel() {
  const d = document.createElement('div');
  d.className = 'ai-stampel'; d.textContent = 'AI-genererad bild';
  return d;
}

function byggRulle() {
  rulle.className = `rulle v-${S.variant === 'ren' ? 'bild v-ren' : S.variant}`; // ren delar bildens bakgrund
  rulle.innerHTML = '';
  S.motor = null;
  document.querySelectorAll('#variant button').forEach(b => b.classList.toggle('vald', b.dataset.v === S.variant));
  if (!S.R.length) return;
  S.motor = VARIANTER[S.variant]();
  S.motor.bygg(rulle);
  S.motor.satt(lattTid());
}

/* =====================================================================
   Låtar
   ===================================================================== */

function medelfarg(url) {
  return new Promise(klar => {
    const b = new Image();
    b.onload = () => {
      const c = document.createElement('canvas'); c.width = c.height = 20;
      const x = c.getContext('2d'); x.drawImage(b, 0, 0, 20, 20);
      const d = x.getImageData(0, 0, 20, 20).data; let r = 0, g = 0, bl = 0, n = 0;
      for (let i = 0; i < d.length; i += 4) { const w = 1 + (Math.max(d[i], d[i+1], d[i+2]) - Math.min(d[i], d[i+1], d[i+2])) / 24; r += d[i]*w; g += d[i+1]*w; bl += d[i+2]*w; n += w; }
      r /= n * 255; g /= n * 255; bl /= n * 255;
      const mx = Math.max(r, g, bl), mn = Math.min(r, g, bl), l = (mx + mn) / 2, dd = mx - mn;
      const s = dd ? (l > .5 ? dd / (2 - mx - mn) : dd / (mx + mn)) : 0;
      const hue = !dd ? 0 : mx === r ? ((g - bl) / dd + (g < bl ? 6 : 0)) * 60 : mx === g ? ((bl - r) / dd + 2) * 60 : ((r - g) / dd + 4) * 60;
      klar([hue, s * 100]);
    };
    b.onerror = () => klar([30, 20]);
    b.src = url;
  });
}

const dataCache = new Map();
const hamtaData = lat => {
  if (!dataCache.has(lat.id)) dataCache.set(lat.id, fetch(lat.tider).then(r => r.json()));
  return dataCache.get(lat.id);
};

// adress: 'push' (ett nytt steg i historiken), 'replace' eller false (redan rätt)
async function valjLat(id, { starta = true, t = 0, adress = 'push' } = {}) {
  const lat = S.latar.find(l => l.id === id);
  if (!lat) return;
  const ny = S.lat !== lat;
  S.lat = lat;
  if (adress) skrivAdress(lat, adress);
  // Ljudet sätts igång direkt, medan trycket fortfarande räknas: iPhone
  // låter bara en sida spela om play() anropas i själva användargesten.
  const spelning = ljud.ladda(lat, { starta, t });
  if (ny) { S.R = []; byggRulle(); }
  mediaInfo(lat);
  visaSpotify(lat);
  $('#valkommen').hidden = true;
  document.body.classList.remove('startsida');
  $('#titel').textContent = lat.titel;
  $('#under').textContent = `${lat.album.artist} · ${lat.album.titel}`;
  $('#omslag').src = lat.album.omslag || '';
  $('#omslag').hidden = !lat.album.omslag;
  document.title = `${lat.titel} – ${lat.album.artist} karaoke`;
  markeraLat();
  // färgen tas från låtens egen bild när den finns, annars från omslaget
  const [data, [hue, s]] = await Promise.all([hamtaData(lat), medelfarg(lat.bild || lat.album.omslag)]);
  if (S.lat !== lat) return;
  S.R = data.lines;
  const st = document.documentElement.style;
  st.setProperty('--platta', `hsl(${hue} ${klamp(s, 30, 60)}% 33%)`);
  st.setProperty('--farg', `hsl(${hue} ${klamp(s, 45, 80)}% 42%)`);
  st.setProperty('--ljus', `hsl(${hue} 90% 82%)`);
  byggRulle();
  try {
    await spelning;
  } catch {
    visaToast('Låten går inte att spela – kontrollera nätet');
  }
  uiSpela();
  spara();
}

// En vanlig länk till låten på Spotify, för den som vill lyssna där.
function visaSpotify(lat) {
  const a = $('#spotify-lank');
  a.hidden = !lat.spotify;
  if (lat.spotify) a.href = lat.spotify;
}

function nasta({ auto = false } = {}) {
  if (!S.lat) return;
  const lista = S.lat.album.latar;
  const i = lista.indexOf(S.lat);
  if (i + 1 < lista.length) valjLat(lista[i + 1].id, { adress: auto ? 'replace' : 'push' });
  else if (!auto) valjLat(lista[0].id, { starta: false });
}
function foregaende() {
  if (!S.lat) return;
  if (ljud.tid() > 3) { ljud.hoppa(0); return; }
  const lista = S.lat.album.latar;
  const i = lista.indexOf(S.lat);
  valjLat(lista[Math.max(0, i - 1)].id);
}

/* =====================================================================
   Adressen
   ===================================================================== */

// Låtens id ur sökvägen (det sista ledet; id:n är unika i hela biblioteket),
// eller ur ?lat= som gamla länkar har.
function latIAdressen() {
  const vag = location.pathname.startsWith(BAS) ? location.pathname.slice(BAS.length) : '';
  const delar = vag.split('/').filter(Boolean);
  return delar.length ? decodeURIComponent(delar.at(-1)) : new URLSearchParams(location.search).get('lat');
}
// ?t=83, ?t=1:23 eller ?t=1:23.5 -> sekunder
function sekunder(s) {
  const m = (s || '').match(/^(?:(\d+):)?(\d+(?:\.\d+)?)$/);
  return m ? (+m[1] || 0) * 60 + +m[2] : 0;
}
// Vyn står bara med när den inte är standard; tiden skrivs aldrig (den ändras hela tiden).
function adressFor(lat) {
  const vy = S.variant !== STANDARDVY ? `?vy=${S.variant}` : '';
  return lat ? `${BAS}${encodeURIComponent(lat.album.artistId)}/${encodeURIComponent(lat.id)}${vy}` : `${BAS}${vy}`;
}
function skrivAdress(lat, satt = 'push') {
  const a = adressFor(lat);
  if (a === location.pathname + location.search) return;
  history[satt === 'push' ? 'pushState' : 'replaceState'](null, '', a);
}
function bytVariant(v) {
  S.variant = v;
  S.variantFranLank = false;
  byggRulle();
  spara();
  skrivAdress(document.body.classList.contains('startsida') ? null : S.lat, 'replace');
}
// Tillbaka- och framåtknapparna: låten i adressen, eller startsidan.
addEventListener('popstate', () => {
  const id = latIAdressen();
  if (S.latar.some(l => l.id === id)) valjLat(id, { starta: ljud.spelar(), adress: 'replace' }); // replace: vyn som gäller nu
  else { ljud.stoppa(); visaStartsida(); }
});

/* =====================================================================
   Gränssnitt
   ===================================================================== */

function renderaLatar() {
  const q = norm($('#sok').value.trim());
  $('#latar-lista').innerHTML = S.album.map(a => {
    const latar = a.latar.filter(l => !q || norm(l.titel).includes(q));
    if (!latar.length) return '';
    return `<section class="album">
      <div class="album-huvud"><img src="${h(a.omslag)}" alt="">
        <div><div class="namn">${h(a.titel)}</div><div class="under">${a.latar.length} låtar${a.spotify
          ? ` · <a href="${h(a.spotify)}" target="_blank" rel="noopener">Lyssna på Spotify ↗</a>` : ''}</div></div></div>
      ${latar.map(l => `<button class="lat${l.bild ? ' med-bild' : ''}" data-id="${l.id}">
        ${l.bild ? `<img class="tumme" src="${h(l.bild)}" alt="" loading="lazy">` : `<span class="nr">${l.nr}</span>`}<span class="namn">${h(l.titel)}</span>
        <span class="langd">${tid(l.langd)}</span></button>`).join('')}
    </section>`;
  }).join('') || '<p style="opacity:.6;padding:16px">Ingen låt matchar.</p>';
  markeraLat();
}
function markeraLat() {
  document.querySelectorAll('.lat').forEach(b => b.classList.toggle('aktiv', b.dataset.id === S.lat?.id));
}
function visaLatar(pa) {
  document.body.classList.toggle('visa-latar', pa);
  if (pa) {
    lugnTill(false);
    setTimeout(() => $('#sok').focus({ preventScroll: true }), 50);
    document.querySelector('.lat.aktiv')?.scrollIntoView({ block: 'center' });
  } else $('#sok').blur();
}

function uiSpela() {
  const spelar = !!(S.lat && ljud.spelar());
  $('#spela').classList.toggle('spelar', spelar);
  $('#spela').classList.toggle('laddar', !!(S.lat && ljud.laddar));
  if (media) media.playbackState = S.lat ? (spelar ? 'playing' : 'paused') : 'none';
  hallVaken(spelar);
  if (!spelar) lugnTill(false);
}

// Skärmen får inte slockna mitt i en låt (mobilen släcker annars efter en stund).
let vakt = null, vaktBegard = false;
function hallVaken(pa) {
  if (!navigator.wakeLock) return;
  if (pa && !vakt && !vaktBegard && !document.hidden) {
    vaktBegard = true;
    navigator.wakeLock.request('screen')
      .then(v => { vakt = v; v.addEventListener('release', () => { if (vakt === v) vakt = null; }); })
      .catch(() => {})
      .finally(() => { vaktBegard = false; });
  } else if (!pa && vakt) {
    vakt.release().catch(() => {});
    vakt = null;
  }
}
document.addEventListener('visibilitychange', () => uiSpela());

let toastTimer = 0;
function visaToast(text) {
  const t = $('#toast');
  t.textContent = text; t.classList.add('synlig');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('synlig'), 1800);
}

// Synken: [ och ] på tangentbordet, eller knapparna i synkrutan (mobilen).
// Plus visar texten tidigare.
const synkText = v => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1).replace('.', ',')} s`;
function visaSynk() {
  $('#synk-varde').textContent = $('#synk-lista').textContent = synkText(synkNu());
}
visaSynk();
function justeraSynk(d) {
  const v = S.synk = Math.round((synkNu() + d) * 10) / 10;
  if ($('#synk-ruta').hidden) visaToast(`Synk: ${synkText(v)}${v > 0 ? ' – texten tidigare' : v < 0 ? ' – texten senare' : ''}`);
  visaSynk();
  spara();
}
function visaSynkRuta(pa) {
  $('#synk-ruta').hidden = !pa;
  if (pa) visaSynk();
}
// Knappen ligger i låtlistan; listan stängs så att texten syns medan man synkar.
$('#knapp-synk').addEventListener('click', () => { visaLatar(false); visaSynkRuta(true); });
$('#synk-stang').addEventListener('click', () => visaSynkRuta(false));
$('#synk-ruta').addEventListener('click', e => {
  const b = e.target.closest('[data-synk]');
  if (b) justeraSynk(+b.dataset.synk || -synkNu()); // 0 = nollställ
});

// Gränssnittet tonas bort när man sjunger och inte rör musen.
let lugnTimer = 0;
function lugnTill(lugn) {
  clearTimeout(lugnTimer);
  document.body.classList.toggle('lugn', lugn);
  if (!lugn) lugnTimer = setTimeout(() => {
    if (S.lat && ljud.spelar() && !document.body.classList.contains('visa-latar')) document.body.classList.add('lugn');
  }, 3000);
}
addEventListener('pointermove', () => lugnTill(false));
addEventListener('pointerdown', () => lugnTill(false)); // pekskärm: ett tryck visar knapparna

/* ---------- händelser ---------- */
$('#knapp-latar').addEventListener('click', () => visaLatar(true));
$('#omslag').addEventListener('click', () => visaLatar(true));
$('#stang-latar').addEventListener('click', () => visaLatar(false));
$('#sok').addEventListener('input', renderaLatar);
$('#sok').addEventListener('keydown', e => {
  if (e.key === 'Enter') { const f = document.querySelector('.lat'); if (f) { valjLat(f.dataset.id); visaLatar(false); } }
});
$('#latar-lista').addEventListener('click', e => {
  const b = e.target.closest('.lat');
  if (b) { valjLat(b.dataset.id); visaLatar(false); }
});
$('#variant').addEventListener('click', e => {
  const b = e.target.closest('button');
  if (b) bytVariant(b.dataset.v);
});
$('#nasta').addEventListener('click', () => nasta());
$('#spela').addEventListener('click', () => ljud.vaxla());
// Spolningen: medan man drar följer texten med, och ljudet hoppar dit.
let drar = false;
$('#spola').addEventListener('input', e => { drar = true; ljud.hoppa(+e.target.value / 1000 * ljud.langd()); });
$('#spola').addEventListener('change', () => { drar = false; });
$('#foregaende').addEventListener('click', foregaende);
// iPhone har ingen helskärm för vanliga sidor; där göms knappen.
const kanHelskarm = !!document.documentElement.requestFullscreen;
const helskarm = () => kanHelskarm && (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {});
$('#knapp-helskarm').hidden = !kanHelskarm;
$('#knapp-helskarm').addEventListener('click', helskarm);
addEventListener('resize', () => byggRulle());
addEventListener('beforeunload', spara);
setInterval(() => { if (S.lat && ljud.spelar()) spara(); }, 5000);

addEventListener('keydown', e => {
  if (e.target.matches('input')) { if (e.key === 'Escape') visaLatar(false); return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key, ak = S.lat && ljud;
  if (k === ' ') { e.preventDefault(); ak ? ak.vaxla() : visaLatar(true); }
  else if (k === 'ArrowRight' && ak) ak.hoppa(ak.tid() + 5);
  else if (k === 'ArrowLeft' && ak) ak.hoppa(ak.tid() - 5);
  else if (k === 'n' || k === 'N') nasta();
  else if (k === 'p' || k === 'P') foregaende();
  else if (k === 'v' || k === 'V') bytVariant(VYER[(VYER.indexOf(S.variant) + 1) % VYER.length]);
  else if (k === 'l' || k === 'L') visaLatar(!document.body.classList.contains('visa-latar'));
  else if (k === 'Escape') { visaLatar(false); visaSynkRuta(false); }
  else if (k === 'f' || k === 'F') helskarm();
  else if (k === ']') justeraSynk(0.1);
  else if (k === '[') justeraSynk(-0.1);
  else return;
  lugnTill(false);
});

/* ---------- varje bildruta ---------- */
function slinga() {
  if (S.lat) {
    S.motor?.satt(lattTid());
    const d = ljud.langd(), t = ljud.tid(), andel = d ? klamp(t / d, 0, 1) : 0;
    $('#linje-fyll').style.width = `${andel * 100}%`;
    if (!drar) $('#spola').value = Math.round(andel * 1000);
    $('#tid-nu').textContent = tid(t);
    $('#tid-langd').textContent = tid(d);
  }
  requestAnimationFrame(slinga);
}

/* ---------- välkomstbildspelet ---------- */
// Låtarnas bilder i albumens ordning tonar över i varandra bakom rubriken,
// så länge välkomstskärmen syns. Nästa bild laddas klart innan den tonas in.
let bildspelIgang = false;
function bildspel() {
  if (bildspelIgang) return;
  bildspelIgang = true;
  const bilder = S.latar.map(l => l.bild).filter(Boolean);
  if (!bilder.length) return;
  const rot = $('#bildspel');
  const lager = [0, 1].map(() => rot.appendChild(document.createElement('div')));
  $('#valkommen').append(aiStampel());
  let i = 0, a = 0;
  const visa = () => {
    if ($('#valkommen').hidden) return;
    const url = bilder[i++ % bilder.length], b = new Image();
    b.onload = () => {
      const ny = lager[a ^= 1], gammal = lager[a ^ 1];
      ny.style.backgroundImage = `url("${url}")`;
      ny.classList.remove('syns'); void ny.offsetWidth; ny.classList.add('syns');
      gammal.classList.remove('syns');
    };
    b.src = url;
  };
  visa();
  setInterval(visa, 8000);
}

/* ---------- startsidan ---------- */
function visaStartsida() {
  $('#start-album').innerHTML = S.album.map(a => `<button class="album-kort" data-id="${h(a.latar[0].id)}">
      <img src="${h(a.omslag)}" alt="">
      <div style="min-width:0"><b>${h(a.titel)}</b><span>${a.latar.length} låtar</span></div>
    </button>`).join('');
  document.body.classList.add('startsida');
  $('#valkommen').hidden = false;
  bildspel();
}
// Ett klick är en användargest, så låten får börja spela direkt.
$('#start-sjung').addEventListener('click', () => { if (S.latar[0]) valjLat(S.latar[0].id); });
$('#start-latar').addEventListener('click', () => visaLatar(true));
$('#start-album').addEventListener('click', e => {
  const b = e.target.closest('.album-kort');
  if (b) valjLat(b.dataset.id);
});

/* ---------- start ---------- */
// artister -> album -> låtar (servern skickar bara låtar som har en mp3 och tider)
const { artister } = await (await fetch('bibliotek.json')).json();
S.album = artister.flatMap(ar => ar.album.map(al => ({ ...al, artist: ar.namn, artistId: ar.id })));
for (const a of S.album) for (const l of a.latar) { l.album = a; S.latar.push(l); }
$('#start-artist').textContent = artister.map(ar => ar.namn).join(' · ') || 'Karaoke';
renderaLatar();
uiSpela();
byggRulle();
const param = new URLSearchParams(location.search);
if (VYER.includes(param.get('vy')) && param.get('vy') !== S.variant) {
  S.variant = param.get('vy');
  S.variantFranLank = true;
  byggRulle();
}
const finns = id => id && S.latar.some(l => l.id === id);
const iAdressen = latIAdressen();
// En låt i adressen spelas. Utan: startsidan första gången (ingen låt sparad)
// och med ?start; annars fortsätter spelaren där man var. Pausad tills man
// trycker spela, eftersom webbläsaren inte låter sidan spela utan ett tryck.
const fran = finns(iAdressen) ? iAdressen : !param.has('start') && finns(lagrat.senaste?.id) ? lagrat.senaste.id : null;
requestAnimationFrame(slinga);
if (fran) {
  const t = param.has('t') ? sekunder(param.get('t')) : fran === lagrat.senaste?.id ? lagrat.senaste.t || 0 : 0;
  await valjLat(fran, { starta: false, t, adress: 'replace' });
} else {
  skrivAdress(null, 'replace'); // en okänd låt eller ?start: adressen blir startsidans
  visaStartsida();
}
