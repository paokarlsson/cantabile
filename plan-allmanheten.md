# Plan: eget ljud i stället för Spotify

Spelaren slutar använda Spotify för ljudet och spelar låtarnas egna mp3-filer. Filerna ligger i
R2 och lämnas ut av workern i `apps-backend`, en låt i taget när den spelas. Då försvinner:

- **Spotifys tak på fem användare.** Utökad åtkomst ges bara till företag med minst 250 000
  användare i månaden.
- **Kravet på Premium** för att styra Spotify-appen.
- **Smakproven på 30 sekunder** för den som inte är inloggad på open.spotify.com.
- **Spotifys förbud mot att synka deras ljud med text eller bild.** Det gällde också
  inbäddningen, inte bara Web API. Karaoke på eget ljud omfattas inte.

Workerns del står i `PLAN-public.md` i apps-backend (avsnitt 1). Den ska vara på plats
innan steg 3 här.

---

## 1. Rättigheter (görs först, ingen kod)

**Kvar för dig.** Välkomstskärmen säger nu «Musiken och bilderna är AI-genererade» (`spelare/index.html`, `#start-kalla`); stryk «Musiken och» om det inte stämmer.

- **Distributören.** Låtarna ligger på Spotify via en distributör. Kontrollera att avtalet är
  icke-exklusivt, alltså att du får lägga ut inspelningarna själv på en egen sida. Det brukar
  gå, men läs villkoren.
- **Verktyget musiken gjordes med.** `stil` i `lat.json` ser ut som en prompt till ett
  AI-musikverktyg. Kontrollera att din plan där ger dig rätt att sprida låtarna. Hos flera
  tjänster gäller det bara låtar som gjordes medan man hade en betald plan.
- **Märkning.** Är musiken AI-genererad, skriv det i spelaren på samma sätt som
  «AI-genererad bild» står vid bilderna, till exempel «Musik och bild: AI-genererade» på
  välkomstskärmen.

## 2. Göra och ladda upp mp3-filerna

**Gjort:** `python3 bibliotek.py ladda-upp [ID …]` med `--torr` och `--bara-lokalt` (`bibliotek.py`). Filerna läggs i `ut/mp3/` och i R2 under `the-driver-voice-cache/cantabile/music/`. Själva uppladdningen är kvar för dig, när workern har `/music`.

Ett nytt kommando i riggen, till exempel `python3 bibliotek.py ladda-upp [ID …]`. Utan id
tar det alla låtar som har en ljudfil men saknar `mp3` i `lat.json`.

För varje låt:

1. **Gör om wav till mp3 med fast bithastighet:**
   `ffmpeg -i in.wav -vn -codec:a libmp3lame -b:a 192k -ar 44100 ut.mp3`.
   - Använd **CBR, inte VBR** (`-q:a`, som `--lagg-in` använder i dag). Med VBR kan
     webbläsaren hamna fel vid spolning, och då hamnar texten ur takt efter ett hopp.
   - LAME lägger till ungefär 25 ms tystnad i början. Det märks knappt, och synkknappen
     finns kvar för finjustering.
2. **Räkna SHA-256 av filen** och ge den namnet `<id>-<de första 8 hex-tecknen>.mp3`. En
   låt som görs om får ett nytt namn, så att webbläsarnas cache aldrig visar en gammal
   version.
3. **Ladda upp med Wrangler** (`npx wrangler login` en gång):
   `npx wrangler r2 object put the-driver-voice-cache/cantabile/music/<namn>.mp3 --file ut.mp3 --content-type audio/mpeg --remote`
4. **Skriv namnet i låtens `lat.json`** som `"mp3": "<namn>.mp3"` och committa. Filen
   själv kommer aldrig in i git (`drive/` och `ut/` står redan i `.gitignore`).

- `python3 bibliotek.py` visar `mp3` i statuslistan för varje låt, på samma sätt som
  `tider` och `spotify` i dag.
- `--lagg-in` i `karaoke.py` kan stå kvar som det är, eftersom det gäller sing-appen.

## 3. Spelaren

**Gjort**, med ett undantag: nästa låt hämtas i förväg till webbläsarens cache av ett andra `<audio>` som aldrig spelar. De två byter inte plats, eftersom iPhone bara låter ett element spela som har fått ett tryck. Ljudet startas direkt i trycket, före hämtningen av texten, av samma skäl.

### Ljudet

- **Ny motor `ljud` i `spelare/app.js`** i stället för `spotify` och `appen`, med samma
  gränssnitt: `ladda`, `tid`, `langd`, `spelar`, `vaxla`, `hoppa`, `stoppa`.
  - Den bygger på ett `<audio preload="metadata">` och `tid()` är `audio.currentTime`.
  - Ingen uppskattning med klockan behövs längre.
  - `ended` går till `nasta({ auto: true })`.
  - `waiting` och `playing` visar att låten laddar, och `error` ger ett meddelande om nätet.
- **Adressen:** `MUSIK_URL + '/music/cantabile/' + lat.mp3`, där
  `MUSIK_URL = 'https://the-driver-voice.passanger-voice.workers.dev'` står överst i
  `app.js`. Låten hämtas först när den väljs, och workern svarar med intervall, så spolning
  fungerar.
- **Nästa låt i förväg (valfritt):** när en låt har spelat 80 % sätts `preload="auto"` på
  ett andra `<audio>` för nästa låt, så att bytet blir sömlöst.
- **Media Session API:** titel, artist, album och omslag på låsskärmen, plus
  `play`, `pause`, `seekto`, `previoustrack` och `nexttrack`. Det ersätter det
  Spotify-appen gav på mobilen.
- **Wake lock** som i dag. Ett `<audio>` fortsätter spela med skärmen släckt, även på iPhone.
- **Synken:** ett enda värde i stället för ett per källa. Gamla `synk` och `kalla` i
  `localStorage` tas bort när spelaren läser in dem.

### Det som tas bort

- `spelare/spotify-appen.js`, med Client ID, inloggning och `?code=`-hanteringen vid
  start.
- I `index.html`: `<script src="https://open.spotify.com/embed/iframe-api/v1">`,
  `#spotify-ruta`, `#spotify-plats`, `#till-appen` och knapparna `data-kalla`.
- Källväxlingen (`bytKalla`), smakprovsmeddelandena och rutan om att skapa en Spotify-app.

### Det som får stå kvar

- **En vanlig länk «Lyssna på Spotify ↗»** till låten och albumet (`lat.spotify`,
  `album.spotify`), till exempel i låtlistan. En länk är inget problem.

## 4. Bygget och den lokala servern

**Gjort.** Lokalt märker `katalog(lokal=True)` låtar vars mp3 finns i `ut/mp3/` som `lokal`, och spelaren tar dem från `/ljud/<namn>`. Saknas filen där provar spelaren servern.

- **`katalog()` i `spelare.py`** tar med låtar som har `mp3` och tider i stället för
  `spotify` och tider. Varje låt får `"mp3": "<namn>.mp3"`, och `spotify` blir en vanlig
  länk (`https://open.spotify.com/track/…`) i stället för en URI.
- **Lokalt** spelas samma filer från workern, så inget ljud behöver ligga i `spelare/`.
  Workern kräver ingen `Origin` för ljud, så `127.0.0.1:8765` fungerar som den är.
- **Utan nät** kan `spelare.py` lämna ut `/ljud/<namn>.mp3` från en lokal mapp, till
  exempel `ut/mp3/` där `ladda-upp` lägger filerna, om den finns. Spelaren provar den
  adressen först när sidan körs från `127.0.0.1`.
- `.github/workflows/pages.yml` behöver ingen ändring.

## 5. README och städning

**Gjort** i README och koden. Kvar för dig: ta bort appen på developer.spotify.com när den nya spelaren är ute.

- **Skriv om avsnitten _Spelaren_ och _Spotify-appen_:** ljudet kommer från egna filer, och
  det finns inga smakprov, inget Premium och ingen inloggning.
- **Avsnittet _Spotify_** (`spotify.py`) står kvar. Det kopplar fortfarande låtarna till
  Spotify för länkarna och hämtar omslagen.
- **Nytt avsnitt _Ladda upp ljudet_** med kommandot ovan.
- **Spotify-appen på developer.spotify.com tas bort**, eller får ligga kvar oanvänd, när den
  nya spelaren är ute.
- **En rad om integritet** i spelarens meddelanderuta eller README: spelaren sparar bara
  inställningar i webbläsaren, och ljudet hämtas från appens server, som ser IP-adressen
  men inte sparar den.

## 6. Prova

**Provat här** i Chromium (dator och mobilstorlek) mot `spelare.py` med två provtoner: spela, spola med reglaget och piltangenterna, texten följer, nästa låt kommer av sig själv, förladdning vid 80 %, låsskärmens uppgifter (Media Session) och reserven från lokal fil till servern. **Kvar för dig:** en riktig iPhone, och hela biblioteket mot workern när ljudet är uppladdat.

- **I Chrome på datorn och i Safari på en riktig iPhone.** Emuleringen räcker inte för hur
  iOS hanterar ljud.
  - Spela, spola långt fram och tillbaka och kontrollera att texten ligger rätt efteråt.
  - Kontrollera att nästa låt kommer av sig själv.
  - Lås skärmen och styr från låsskärmen.
- **Med långsamt nät** (DevTools → Slow 4G): det ska synas att låten laddar, och texten
  ska inte springa före.
- **Hela biblioteket:** `python3 spelare.py --bygg _site` och kontrollera att varje låt i
  `bibliotek.json` har en `mp3` som svarar 200 hos workern.

## Ordning

1. Rättigheterna (steg 1).
2. Workern får `/music` (apps-backend, avsnitt 1) och driftsätts.
3. `ladda-upp` och uppladdning av alla låtar (steg 2).
4. Spelaren och bygget (steg 3–4), provat enligt steg 6.
5. README och städning (steg 5).
