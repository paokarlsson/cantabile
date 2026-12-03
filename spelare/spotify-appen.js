// Spotify-appen: spelaren styr Spotify-appen via Spotifys Web API i stället
// för att spela i den inbäddade spelaren. Den inbäddade spelaren ser bara om
// man är inloggad på open.spotify.com i webbläsaren – aldrig inloggningen i
// appen – och på mobilen blir det oftast bara smakprov på 30 sekunder. Här
// spelar appen (på mobilen, datorn eller en högtalare) hela låten, och texten
// följer positionen som Spotify rapporterar.
//
// Inloggningen är Authorization Code med PKCE, helt i webbläsaren: ingen
// server och ingen hemlighet. Det behövs en app på developer.spotify.com
// (se README). Skriv in dess Client ID här, eller klistra in det i spelaren
// (då sparas det bara i den webbläsaren). Ett Client ID är inte hemligt.
// Att styra appen kräver Spotify Premium.

export const KLIENT_ID = 'a763684c545e4e6b9e6ee5871139cccc';

const BEHORIGHET = 'user-read-playback-state user-modify-playback-state';
const KONTO = 'karaoke-spotify';             // {klient, access, refresh, utgar}
const VANTAR = 'karaoke-spotify-inloggning'; // under inloggningen: {verifierare, state, klient, lat, sok}
const KLIENT = 'karaoke-spotify-klient';     // inklistrat Client ID

const las = k => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch { return null; } };
const skriv = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch {} };
const b64url = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const slump = n => b64url(crypto.getRandomValues(new Uint8Array(n)));

export class SpotifyFel extends Error {
  constructor(kod, detalj = '') {
    super(detalj ? `${kod}: ${detalj}` : kod);
    this.kod = kod;
  }
}

export function felText(e) {
  return {
    'ingen-klient': 'Spotify-appen är inte uppsatt än.',
    localhost: `Spotify godtar inte localhost. Öppna spelaren på http://127.0.0.1:${location.port || 80}/ i stället.`,
    osaker: 'Spotify-appen kan bara styras från en https-sida (eller från 127.0.0.1).',
    nekad: 'Inloggningen hos Spotify avbröts.',
    inloggning: 'Inloggningen hos Spotify misslyckades.',
    utloggad: 'Du behöver logga in på Spotify igen.',
    'ingen-enhet': 'Hittar ingen Spotify-app att spela i. Öppna Spotify (på mobilen eller datorn) och försök igen.',
    premium: 'Att styra Spotify-appen kräver Spotify Premium.',
    'ej-tillagd': 'Ditt Spotify-konto är inte tillagt i appen på developer.spotify.com (User Management).',
    'for-manga': 'Spotify vill att vi väntar en stund.',
    natet: 'Spotify går inte att nå – kontrollera nätet.',
  }[e?.kod] || 'Spotify svarade inte som väntat.';
}

/* ---------- inloggningen ---------- */

let konto = las(KONTO);

export const klientId = () => KLIENT_ID || las(KLIENT) || '';
export const sparaKlientId = id => skriv(KLIENT, id.trim() || null);
export const inloggad = () => !!konto?.refresh;
export function loggaUt() { konto = null; skriv(KONTO, null); }

// Dit Spotify skickar tillbaka efter inloggningen: sidan själv, utan
// index.html och frågor. Den ska stå exakt så under Redirect URIs.
export const aterkomst = () => location.origin + location.pathname.replace(/index\.html$/, '');

// Skickar vidare till Spotifys inloggning. lat är låten att spela efteråt.
export async function loggaIn({ lat } = {}) {
  const klient = klientId();
  if (!klient) throw new SpotifyFel('ingen-klient');
  if (location.hostname === 'localhost') throw new SpotifyFel('localhost');
  if (!crypto.subtle) throw new SpotifyFel('osaker');
  const verifierare = slump(64), state = slump(16);
  const utmaning = b64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifierare)));
  skriv(VANTAR, { verifierare, state, klient, lat, sok: location.search });
  location.assign('https://accounts.spotify.com/authorize?' + new URLSearchParams({
    client_id: klient,
    response_type: 'code',
    redirect_uri: aterkomst(),
    scope: BEHORIGHET,
    code_challenge_method: 'S256',
    code_challenge: utmaning,
    state,
  }));
}

// Körs när sidan laddas. Kom sidan från Spotifys inloggning (?code=…&state=…)
// hämtas nycklarna och adressen återställs; då ges {lat}. Annars null.
// Kastar SpotifyFel om inloggningen misslyckades.
export async function tillbaka() {
  const p = new URLSearchParams(location.search);
  if (!p.has('state') || !(p.has('code') || p.has('error'))) return null;
  const v = las(VANTAR);
  skriv(VANTAR, null);
  const sok = new URLSearchParams(v?.sok || '');
  sok.delete('start'); // efter inloggningen spelas låten, inte startsidan
  history.replaceState(null, '', aterkomst() + (sok.size ? `?${sok}` : '') + location.hash);
  if (p.has('error')) throw new SpotifyFel(p.get('error') === 'access_denied' ? 'nekad' : 'inloggning', p.get('error'));
  if (!v || v.state !== p.get('state')) throw new SpotifyFel('inloggning', 'state stämmer inte');
  await hamtaNycklar({ grant_type: 'authorization_code', code: p.get('code'), redirect_uri: aterkomst(), code_verifier: v.verifierare }, v.klient);
  return { lat: v.lat || null };
}

async function hamtaNycklar(falt, klient) {
  let r;
  try {
    r = await fetch('https://accounts.spotify.com/api/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ ...falt, client_id: klient }),
    });
  } catch { throw new SpotifyFel('natet'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (falt.grant_type === 'refresh_token' && j.error === 'invalid_grant') {
      // en annan flik kan just ha förnyat (förnyelsenyckeln byts varje gång)
      const nytt = las(KONTO);
      if (nytt?.refresh && nytt.refresh !== falt.refresh_token) { konto = nytt; return; }
      loggaUt();
      throw new SpotifyFel('utloggad');
    }
    throw new SpotifyFel('inloggning', j.error_description || j.error || r.status);
  }
  konto = { klient, access: j.access_token, refresh: j.refresh_token || konto?.refresh, utgar: Date.now() + j.expires_in * 1000 };
  skriv(KONTO, konto);
}

let fornyar = null;
async function nyckel() {
  if (!konto?.refresh) throw new SpotifyFel('utloggad');
  if (Date.now() < konto.utgar - 60e3) return konto.access;
  fornyar ??= hamtaNycklar({ grant_type: 'refresh_token', refresh_token: konto.refresh }, konto.klient)
    .finally(() => { fornyar = null; });
  await fornyar;
  return konto.access;
}

/* ---------- Web API ---------- */

async function api(metod, vag, kropp, igen = true) {
  let r;
  try {
    r = await fetch('https://api.spotify.com/v1' + vag, {
      method: metod,
      headers: { Authorization: `Bearer ${await nyckel()}`, ...(kropp && { 'Content-Type': 'application/json' }) },
      body: kropp && JSON.stringify(kropp),
    });
  } catch (e) {
    if (e instanceof SpotifyFel) throw e;
    throw new SpotifyFel('natet');
  }
  if (r.status === 401 && igen && konto) { konto.utgar = 0; return api(metod, vag, kropp, false); }
  const text = await r.text();
  let j = null;
  try { j = text ? JSON.parse(text) : null; } catch {}
  if (!r.ok) throw new SpotifyFel(felkod(r.status, j?.error), j?.error?.message || r.status);
  return j;
}

function felkod(status, e) {
  const text = `${e?.message || ''} ${e?.reason || ''}`.toLowerCase();
  if (status === 401) return 'utloggad';
  if (status === 429) return 'for-manga';
  if (status === 404 && /device/.test(text)) return 'ingen-enhet';
  if (status === 403 && /premium/.test(text)) return 'premium';
  if (status === 403 && /registered|dashboard/.test(text)) return 'ej-tillagd';
  if (status === 403 && /restriction/.test(text)) return 'begransning'; // t.ex. pausa det som redan är pausat
  return 'api';
}

/* ---------- motorn ---------- */

// Samma gränssnitt som den inbäddade spelaren i app.js: ladda, tid, langd,
// spelar, vaxla, hoppa, stoppa. Positionen hämtas med några sekunders
// mellanrum och räknas fram med klockan däremellan. Spelar appen en annan
// av bibliotekets låtar (nästa låt på albumet, eller något man valt i
// appen) följer spelaren med dit.
//   hittaLat(uri)  -> låten i biblioteket, eller null
//   bytt(lat)      appen har gått över till en annan låt i biblioteket
//   andrat()       spelar/pausad/enhet har ändrats
//   fel(e)         ett kommando gick inte (SpotifyFel)
export function appMotor({ hittaLat, bytt, andrat, fel }) {
  const m = {
    namn: 'appen',
    smakprov: false,
    lat: null, uri: null,       // låten spelaren visar
    pos: 0, stamp: 0, spelarNu: false, dur: 0,
    appUri: undefined,          // det appen har laddat (undefined: inte hämtat än)
    enhet: null,                // namnet på det som spelar
    styr: false,                // vi har satt igång uppspelningen
    igang: false,               // hämtar positioner
    timer: 0, kommando: 0, ko: Promise.resolve(),

    async ladda(lat, { starta, t = 0, folj = false }) {
      this.lat = lat; this.uri = lat.spotify; this.igang = true;
      if (folj) { andrat(); return; }  // appen spelar redan låten; positionen är redan satt
      this.dur = 0;
      this.satt(t, false);
      if (starta) await this.spela(t);
      else this.kolla(0);
    },

    satt(pos, spelar, nar = performance.now()) {
      this.pos = pos; this.stamp = nar; this.spelarNu = spelar;
      andrat();
    },

    // Startar låten i appen: albumet som sammanhang, så att appen själv går
    // vidare till nästa låt. Finns ingen aktiv enhet väljs en.
    async spela(t = 0) {
      const lat = this.lat, ms = Math.round(t * 1000);
      const kroppar = [
        lat.album.spotify && { context_uri: lat.album.spotify, offset: { uri: lat.spotify }, position_ms: ms },
        { uris: [lat.spotify], position_ms: ms },
      ].filter(Boolean);
      this.styr = true;
      this.satt(t, true);
      this.appUri = lat.spotify;
      const forsok = async enhet => {
        const fraga = enhet ? `?device_id=${encodeURIComponent(enhet)}` : '';
        for (const [i, kropp] of kroppar.entries()) {
          try { return await this.skicka('PUT', '/me/player/play' + fraga, kropp); }
          catch (e) { if (e.kod !== 'api' || i === kroppar.length - 1) throw e; } // låten saknas i albumet: bara låten
        }
      };
      try {
        try { await forsok(); }
        catch (e) {
          if (e.kod !== 'ingen-enhet') throw e;
          await forsok((await this.valjEnhet()).id);
        }
      } catch (e) {
        this.satt(t, false);
        this.appUri = undefined;
        throw e;
      }
    },

    async valjEnhet() {
      const { devices = [] } = (await api('GET', '/me/player/devices')) || {};
      const ok = devices.filter(d => d.id && !d.is_restricted);
      const mobil = matchMedia('(pointer: coarse)').matches;
      const enhet = ok.find(d => d.is_active)
        || ok.find(d => d.type === (mobil ? 'Smartphone' : 'Computer'))
        || ok[0];
      if (!enhet) throw new SpotifyFel('ingen-enhet');
      return enhet;
    },

    // Kommandona skickas i tur och ordning; svar på positionsfrågor som
    // ställdes före ett kommando kastas, de kan visa läget före det.
    skicka(metod, vag, kropp) {
      this.kommando = performance.now();
      const p = this.ko.then(() => api(metod, vag, kropp));
      this.ko = p.catch(() => {});
      return p.finally(() => { this.kommando = performance.now(); this.kolla(1000); });
    },

    kolla(om) {
      clearTimeout(this.timer);
      if (this.igang && !document.hidden) this.timer = setTimeout(() => this.hamta(), om);
    },

    async hamta() {
      const fore = performance.now();
      let d;
      try { d = await api('GET', '/me/player'); }
      catch (e) {
        if (e.kod === 'utloggad' || e.kod === 'ej-tillagd' || e.kod === 'premium') { this.igang = false; fel(e); return; }
        this.kolla(e.kod === 'for-manga' ? 20000 : 6000);
        return;
      }
      const efter = performance.now();
      if (fore < this.kommando) { this.kolla(700); return; }
      this.uppdatering(d, (fore + efter) / 2);
      // oftare när det spelas, och strax efter att låten borde ta slut
      let om = this.spelarNu ? 3000 : 6000;
      if (this.spelarNu && this.dur) om = Math.min(om, Math.max(400, (this.dur - this.tid()) * 1000 + 500));
      this.kolla(om);
    },

    uppdatering(d, nar) {
      const item = d?.item;
      this.enhet = d?.device?.name || null;
      this.appUri = item?.uri || null;
      if (item && item.uri !== this.uri) {
        const lat = d.is_playing && hittaLat(item.uri);
        if (!lat) { this.satt(this.tid(), false); return; }  // appen spelar något annat
        this.lat = lat; this.uri = item.uri; this.styr = true;
        this.dur = item.duration_ms / 1000;
        this.satt(d.progress_ms / 1000, true, nar);
        bytt(lat);
        return;
      }
      if (!item) { this.satt(this.tid(), false); return; }
      const pos = d.progress_ms / 1000;
      const uppskattat = this.spelarNu ? this.pos + (nar - this.stamp) / 1000 : this.pos;
      const spelade = this.spelarNu;
      this.dur = item.duration_ms / 1000;
      // stora hopp tas direkt; små avvikelser jämnas ut
      const ny = !d.is_playing || !spelade || Math.abs(pos - uppskattat) > 0.35 ? pos : uppskattat + (pos - uppskattat) * 0.3;
      this.satt(ny, d.is_playing, nar);
    },

    // Vad som står i rutan nere: var det spelas.
    status() {
      if (this.appUri === undefined) return 'Ansluter…';
      if (this.appUri && this.appUri !== this.uri) return this.styr ? 'Appen spelar något annat' : 'Tryck spela';
      if (!this.enhet) return 'Tryck spela';
      return `${this.spelarNu ? 'Spelar' : 'Pausad'} på ${this.enhet}`;
    },

    tid() {
      const t = this.spelarNu ? this.pos + (performance.now() - this.stamp) / 1000 : this.pos;
      return this.dur ? Math.min(t, this.dur) : t;
    },
    langd() { return this.dur || this.lat?.langd || 0; },
    spelar() { return this.spelarNu; },

    vaxla() {
      if (!this.lat) return;
      if (this.spelarNu) {
        this.satt(this.tid(), false);
        this.skicka('PUT', '/me/player/pause').catch(e => e.kod !== 'begransning' && fel(e));
      } else if (this.appUri === this.uri) {
        this.satt(this.pos, true);
        this.skicka('PUT', '/me/player/play').catch(e => {
          if (e.kod === 'begransning') return;
          if (e.kod === 'ingen-enhet') this.spela(this.pos).catch(fel);
          else { this.satt(this.pos, false); fel(e); }
        });
      } else {
        this.spela(this.pos).catch(fel);
      }
    },

    hoppa(s) {
      s = Math.max(0, s);
      this.satt(s, this.spelarNu);
      // spelar appen inte låten gäller positionen när man trycker spela
      if (this.appUri === this.uri) this.skicka('PUT', `/me/player/seek?position_ms=${Math.round(s * 1000)}`).catch(e => e.kod !== 'begransning' && fel(e));
    },

    stoppa() {
      if (this.spelarNu && this.appUri === this.uri) this.skicka('PUT', '/me/player/pause').catch(() => {});
      this.igang = false;
      this.spelarNu = false;
      clearTimeout(this.timer);
    },
  };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) m.kolla(0); });
  return m;
}
