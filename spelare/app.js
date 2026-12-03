// Lontano – karaoke. Texten följer Spotify: antingen den inbäddade spelaren
// (webbspelaren) eller Spotify-appen, som styrs via Web API (spotify-appen.js).
// Ljudet kommer bara från Spotify.

import { appMotor, loggaIn, tillbaka, inloggad, klientId, sparaKlientId, aterkomst, felText } from './spotify-appen.js';

const $ = s => document.querySelector(s);
const rulle = $('#rulle');
const klamp = (x, a, b) => Math.min(b, Math.max(a, x));
const tid = s => (isFinite(s) && s >= 0 ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : '0:00');
const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = s => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

let lagrat = {};
try { lagrat = JSON.parse(localStorage.getItem('karaoke') || '{}'); } catch {}
const S = {
  album: [],                       // alla album, med .artist
  latar: [],                       // alla låtar i ordning, med .album
  lat: null,
  R: [],                           // raderna: {t, e, w: [[start, slut, ord], …]}
  variant: ['platta', 'puls', 'bild', 'ren'].includes(lagrat.variant) ? lagrat.variant : 'bild', // Bild är standard
  // s per källa; plus = texten tidigare. Appens position kommer via Spotifys
  // servrar och kan behöva en annan synk än webbspelaren.
  synk: typeof lagrat.synk === 'number' ? { spotify: lagrat.synk } : { ...lagrat.synk },
  kalla: lagrat.kalla === 'appen' ? 'appen' : 'spotify', // webbspelaren eller Spotify-appen
  motor: null,
};
function spara() {
  try {
    localStorage.setItem('karaoke', JSON.stringify({
      variant: S.variant, synk: S.synk, kalla: S.kalla,
      senaste: S.lat ? { id: S.lat.id, t: aktiv().tid() } : null,
    }));
  } catch {}
}

/* =====================================================================
   Spotify
   ===================================================================== */

// Spotify: inbäddad spelare styrd via deras iframe-API. Positionen kommer
// några gånger i sekunden; däremellan räknar vi fram den med klockan.
const spotify = {
  namn: 'spotify',
  ctrl: null, redo: null, uri: null, vantandeHopp: 0,
  pos: 0, stamp: 0, spelarNu: false, dur: 0, smakprov: false, harSpelat: false, slutTagen: false,
  init(uri) {
    if (this.redo) return this.redo;
    this.redo = new Promise((klar, fel) => {
      const timer = setTimeout(() => { this.redo = null; fel(new Error('Spotify svarar inte')); }, 15000);
      const skapa = api => api.createController($('#spotify-plats'), { uri, width: '100%', height: 80 }, ctrl => {
        this.ctrl = ctrl;
        this.uri = uri;
        ctrl.addListener('ready', () => { clearTimeout(timer); klar(); });
        ctrl.addListener('playback_update', e => this.uppdatering(e.data));
      });
      if (window.spotifyApi) skapa(window.spotifyApi);
      else addEventListener('spotify-klar', () => skapa(window.spotifyApi), { once: true });
    });
    return this.redo;
  },
  uppdatering(d) {
    const pos = d.position / 1000, nu = performance.now();
    const spelade = this.spelarNu;
    this.dur = d.duration / 1000;
    this.spelarNu = !d.isPaused && !d.isBuffering;
    const uppskattat = this.tid();
    // stora hopp (spolning, start) tas direkt; små avvikelser jämnas ut
    if (!this.spelarNu || !spelade || Math.abs(pos - uppskattat) > 0.35) this.pos = pos;
    else this.pos = uppskattat + (pos - uppskattat) * 0.3;
    this.stamp = nu;
    this.smakprov = this.dur > 0 && this.dur < 31 && (S.lat?.langd || 0) > 40;
    if (this.spelarNu) this.harSpelat = true;
    // låten är slut: Spotify pausar vid slutet (eller hoppar till 0)
    if (d.isPaused && this.harSpelat && !this.slutTagen && this.dur > 1
        && (pos >= this.dur - 0.8 || (pos < 0.5 && uppskattat >= this.dur - 1.5))) {
      this.slutTagen = true;
      nasta({ auto: true });
    }
    uiSpela();
  },
  async ladda(lat, { starta, t = 0 }) {
    $('#spotify-ruta').hidden = false;
    await this.init(lat.spotify);
    if (this.uri !== lat.spotify) {
      this.uri = lat.spotify;
      this.ctrl.loadUri(lat.spotify);
    }
    Object.assign(this, { pos: t, stamp: performance.now(), harSpelat: false, slutTagen: false, smakprov: false, vantandeHopp: 0 });
    if (starta) {
      this.ctrl.play();
      if (t) setTimeout(() => this.ctrl.seek(t), 700);
    } else if (t) {
      this.vantandeHopp = t; // görs när man trycker spela
    }
  },
  tid() { return this.spelarNu ? this.pos + (performance.now() - this.stamp) / 1000 : this.pos; },
  langd() { return this.dur || S.lat?.langd || 0; },
  spelar() { return this.spelarNu; },
  vaxla() {
    if (!this.ctrl) return;
    if (!this.harSpelat && !this.spelarNu) {
      this.ctrl.play();
      if (this.vantandeHopp) { const t = this.vantandeHopp; this.vantandeHopp = 0; setTimeout(() => this.ctrl.seek(t), 700); }
    } else this.ctrl.togglePlay();
  },
  hoppa(s) {
    if (!this.ctrl) return;
    s = Math.max(0, s);
    this.ctrl.seek(s);
    this.pos = s; this.stamp = performance.now();
    this.slutTagen = false;
  },
  stoppa() { if (this.ctrl && this.spelarNu) this.ctrl.pause(); },
};

// Spotify-appen: på mobilen ser den inbäddade spelaren inte inloggningen i
// appen och spelar bara smakprov, så där styr vi appen i stället.
const appen = appMotor({
  hittaLat: uri => S.latar.find(l => l.spotify === uri) || null,
  bytt: lat => { if (lat !== S.lat) valjLat(lat.id, { folj: true }); },
  andrat: () => uiSpela(),
  fel: e => visaFel(e),
});

const aktiv = () => (S.kalla === 'appen' ? appen : spotify);
const synkNu = () => S.synk[aktiv().namn] || 0;
const lattTid = () => aktiv().tid() + synkNu();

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
  const k = aktiv();
  k.hoppa(S.R[i].t - 0.15 - synkNu());
  if (!k.spelar()) k.vaxla();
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

async function valjLat(id, { starta = true, t = 0, folj = false } = {}) {
  const lat = S.latar.find(l => l.id === id);
  if (!lat) return;
  S.lat = lat;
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
    await aktiv().ladda(lat, { starta, t, folj });
  } catch (e) {
    if (aktiv() === appen) visaFel(e);
    else visaToast('Spotify går inte att nå – kontrollera nätet och ladda om sidan');
  }
  uiSpela();
  spara();
}

function nasta({ auto = false } = {}) {
  if (!S.lat) return;
  const lista = S.lat.album.latar;
  const i = lista.indexOf(S.lat);
  if (i + 1 < lista.length) valjLat(lista[i + 1].id);
  else if (!auto) valjLat(lista[0].id, { starta: false });
}
function foregaende() {
  if (!S.lat) return;
  const k = aktiv();
  if (k.tid() > 3) { k.hoppa(0); return; }
  const lista = S.lat.album.latar;
  const i = lista.indexOf(S.lat);
  valjLat(lista[Math.max(0, i - 1)].id);
}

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
        <div><div class="namn">${h(a.titel)}</div><div class="under">${a.latar.length} låtar</div></div></div>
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
  const spelar = !!(S.lat && aktiv().spelar());
  $('#spela').classList.toggle('spelar', spelar);
  if (S.kalla === 'appen') $('#app-status').textContent = appen.status();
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

/* ---------- källan: webbspelaren eller Spotify-appen ---------- */
function visaKalla() {
  const app = S.kalla === 'appen';
  visaSynk();
  $('#spotify-ruta').hidden = app;
  $('#app-ruta').hidden = !app;
  $('#spela').hidden = !app;
  $('#till-appen').hidden = app;
  $('#start-kalla').innerHTML = app
    ? 'Ljudet kommer från Spotify-appen (kräver Premium). <button class="lank" data-kalla="spotify">Spela i webbläsaren i stället</button>.'
    : 'Ljudet kommer från Spotify. Logga in på <a href="https://open.spotify.com" target="_blank" rel="noopener">open.spotify.com</a> i samma webbläsare för hela låtar, annars blir det 30 sekunders smakprov. På mobilen: <button class="lank" data-kalla="appen">spela i Spotify-appen</button>.';
}

async function bytKalla(ny) {
  $('#meddelande').hidden = true;
  if (ny === 'appen' && !inloggad()) {
    if (!klientId()) return visaKlientRuta();
    try { await loggaIn({ lat: S.lat?.id }); } catch (e) { visaFel(e); }
    return; // sidan går vidare till Spotifys inloggning och kommer tillbaka
  }
  if (ny === S.kalla) return;
  const fore = aktiv();
  // smakprovets tider hör inte till låten, så då börjar den om
  const t = fore.smakprov ? 0 : fore.tid(), spelade = fore.spelar() || fore.smakprov;
  fore.stoppa();
  S.kalla = ny;
  visaKalla();
  spara();
  if (S.lat) await valjLat(S.lat.id, { starta: ny === 'appen' || spelade, t });
  else uiSpela();
}

// Meddelanderutan uppe: fel från Spotify och hur appen sätts upp.
function visaMeddelande(html) {
  const m = $('#meddelande');
  m.innerHTML = `<button class="stang" data-gor="stang" title="Stäng" aria-label="Stäng">
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>${html}`;
  m.hidden = false;
  lugnTill(false);
}

const oppnaSpotify = () => `https://open.spotify.com/track/${(S.lat?.spotify || '').split(':').pop()}`;

function visaFel(e) {
  if (e?.kod === 'begransning') return;
  const text = h(felText(e));
  const tillWebben = '<button class="knapp liten" data-kalla="spotify">Spela i webbläsaren</button>';
  if (e?.kod === 'ingen-enhet') {
    visaMeddelande(`<p>${text}</p><div class="knappar">
      ${S.lat ? `<a class="knapp liten gron" href="${oppnaSpotify()}" target="_blank" rel="noopener">Öppna Spotify</a>` : ''}
      <button class="knapp liten" data-gor="spela">Försök igen</button></div>`);
  } else if (e?.kod === 'utloggad') {
    visaMeddelande(`<p>${text}</p><div class="knappar"><button class="knapp liten gron" data-kalla="appen">Logga in</button>${tillWebben}</div>`);
  } else if (e?.kod === 'ingen-klient') {
    visaKlientRuta();
  } else if (['premium', 'ej-tillagd', 'inloggning', 'nekad', 'localhost', 'osaker'].includes(e?.kod)) {
    visaMeddelande(`<p>${text}</p><div class="knappar">${tillWebben}</div>`);
  } else {
    visaToast(felText(e));
  }
}

// Första gången, om inget Client ID står i spotify-appen.js: hur appen skapas.
function visaKlientRuta() {
  visaMeddelande(`<p><b>Spela i Spotify-appen</b> – en gång behövs en egen app hos Spotify.
    Skapa den på <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noopener">developer.spotify.com/dashboard</a>
    (välj Web API) med den här adressen under Redirect URIs:</p>
    <code>${h(aterkomst())}</code>
    <p>Lägg till ditt Spotify-konto under User Management och klistra in appens Client ID:</p>
    <form class="klient-form" id="klient-form">
      <input id="klient-id" placeholder="Client ID" autocomplete="off" autocapitalize="off" spellcheck="false" required pattern="\s*[0-9a-zA-Z]{32}\s*" title="32 tecken från appens sida">
      <button class="knapp liten gron">Logga in</button>
    </form>`);
}
let toastTimer = 0;
function visaToast(text) {
  const t = $('#toast');
  t.textContent = text; t.classList.add('synlig');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('synlig'), 1800);
}

// Synken: [ och ] på tangentbordet, eller knapparna i synkrutan (mobilen).
// Plus visar texten tidigare. Den sparas för sig för varje källa.
const synkText = v => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1).replace('.', ',')} s`;
function visaSynk() {
  $('#synk-varde').textContent = synkText(synkNu());
  $('#synk-kalla').textContent = S.kalla === 'appen' ? 'för Spotify-appen' : 'för webbspelaren';
}
function justeraSynk(d) {
  const v = S.synk[aktiv().namn] = Math.round((synkNu() + d) * 10) / 10;
  if ($('#synk-ruta').hidden) visaToast(`Synk: ${synkText(v)}${v > 0 ? ' – texten tidigare' : v < 0 ? ' – texten senare' : ''}`);
  visaSynk();
  spara();
}
function visaSynkRuta(pa) {
  $('#synk-ruta').hidden = !pa;
  $('#knapp-synk').classList.toggle('vald', pa);
  if (pa) visaSynk();
}
$('#knapp-synk').addEventListener('click', () => visaSynkRuta($('#synk-ruta').hidden));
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
    if (S.lat && aktiv().spelar() && !document.body.classList.contains('visa-latar')) document.body.classList.add('lugn');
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
  if (b) { S.variant = b.dataset.v; byggRulle(); spara(); }
});
$('#nasta').addEventListener('click', () => nasta());
$('#spela').addEventListener('click', () => aktiv().vaxla());
$('#till-appen').addEventListener('click', () => bytKalla('appen'));
document.addEventListener('click', e => {
  const b = e.target.closest('[data-kalla], [data-gor]');
  if (!b) return;
  if (b.dataset.kalla) { e.preventDefault(); bytKalla(b.dataset.kalla); }
  else if (b.dataset.gor === 'stang') $('#meddelande').hidden = true;
  else if (b.dataset.gor === 'spela') { $('#meddelande').hidden = true; if (S.lat && !aktiv().spelar()) aktiv().vaxla(); }
});
$('#meddelande').addEventListener('submit', e => {
  e.preventDefault();
  sparaKlientId($('#klient-id').value);
  bytKalla('appen');
});
$('#foregaende').addEventListener('click', foregaende);
// iPhone har ingen helskärm för vanliga sidor; där göms knappen.
const kanHelskarm = !!document.documentElement.requestFullscreen;
const helskarm = () => kanHelskarm && (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {});
$('#knapp-helskarm').hidden = !kanHelskarm;
$('#knapp-helskarm').addEventListener('click', helskarm);
addEventListener('resize', () => byggRulle());
addEventListener('beforeunload', spara);
setInterval(() => { if (S.lat && aktiv().spelar()) spara(); }, 5000);

addEventListener('keydown', e => {
  if (e.target.matches('input')) { if (e.key === 'Escape') visaLatar(false); return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key, ak = S.lat && aktiv();
  if (k === ' ') { e.preventDefault(); ak ? ak.vaxla() : visaLatar(true); }
  else if (k === 'ArrowRight' && ak) ak.hoppa(ak.tid() + 5);
  else if (k === 'ArrowLeft' && ak) ak.hoppa(ak.tid() - 5);
  else if (k === 'n' || k === 'N') nasta();
  else if (k === 'p' || k === 'P') foregaende();
  else if (k === 'v' || k === 'V') { const v = Object.keys(VARIANTER); S.variant = v[(v.indexOf(S.variant) + 1) % v.length]; byggRulle(); spara(); }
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
    const k = aktiv(), smakprov = k.smakprov;
    $('#smakprov').hidden = !smakprov;
    S.motor?.satt(smakprov ? 0 : lattTid());
    const d = k.langd();
    $('#linje-fyll').style.width = `${(d ? klamp(k.tid() / d, 0, 1) : 0) * 100}%`;
  }
  requestAnimationFrame(slinga);
}

/* ---------- välkomstbildspelet ---------- */
// Låtarnas bilder i albumens ordning tonar över i varandra bakom rubriken,
// så länge välkomstskärmen syns. Nästa bild laddas klart innan den tonas in.
function bildspel() {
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
// Ett klick är en användargest, så Spotify får börja spela direkt.
$('#start-sjung').addEventListener('click', () => { if (S.latar[0]) valjLat(S.latar[0].id); });
$('#start-latar').addEventListener('click', () => visaLatar(true));
$('#start-album').addEventListener('click', e => {
  const b = e.target.closest('.album-kort');
  if (b) valjLat(b.dataset.id);
});

/* ---------- start ---------- */
// artister -> album -> låtar (servern skickar bara låtar som finns på Spotify)
const { artister } = await (await fetch('bibliotek.json')).json();
S.album = artister.flatMap(ar => ar.album.map(al => ({ ...al, artist: ar.namn })));
for (const a of S.album) for (const l of a.latar) { l.album = a; S.latar.push(l); }
$('#start-artist').textContent = artister.map(ar => ar.namn).join(' · ') || 'Karaoke';
// Tillbaka från Spotifys inloggning: nu styr spelaren appen.
let inloggning = null;
try {
  inloggning = await tillbaka();
  if (inloggning) { S.kalla = 'appen'; spara(); }
} catch (e) {
  visaFel(e);
}
visaKalla();
renderaLatar();
uiSpela();
byggRulle();
const param = new URLSearchParams(location.search);
const fran = param.get('lat') || lagrat.senaste?.id;
const finns = id => id && S.latar.some(l => l.id === id);
requestAnimationFrame(slinga);
// Startsidan visas första gången (ingen låt sparad) och med ?start; annars
// fortsätter spelaren där man var. Efter inloggningen spelar appen låten
// man var på väg att sjunga.
if (finns(inloggning?.lat)) {
  await valjLat(inloggning.lat, { t: inloggning.lat === lagrat.senaste?.id ? lagrat.senaste.t || 0 : 0 });
} else if (!param.has('start') && finns(fran)) {
  await valjLat(fran, { starta: false, t: fran === lagrat.senaste?.id ? lagrat.senaste.t || 0 : 0 });
} else {
  visaStartsida();
}
