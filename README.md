# karaoke-rigg

Gör karaoke av låtar och deras texter: Whisper ger tider per ord, och
spelaren visar texten i takt med låten på Spotify.

## Biblioteket

Allt om låtarna ligger i `bibliotek/`, ordnat artist → album → låt:

```
bibliotek/
  lontano/                       artisten
    artist.json                  namn, språk, albumens ordning
    artist.jpg                   bild på artisten
    bakgrund.svg/png             artistens videobakgrund (bild.py)
    bilder/foto/                 Nano Banana-bilder (bildsnurra.py)
      <album>/<låt>.jpg          en bild per låt – spelaren visar dem
      rollista/<namn>.jpg        ark för personer och rekvisita
      grupp-<album>.jpg          gruppbilderna
    bilder/prompter.txt          exakt vad som skickades för varje bild
    songs.md                     originaldokumentet med texter och stilrader
    andata/                      ett album
      album.json                 titel, del, spotifylänk, mapp i drive/, låtarnas ordning
      scener.json                bildernas scener, ljus och rekvisita (bildsnurra.py)
      omslag.jpg                 omslaget (spotify.py hämtar det)
      bakgrund.svg/png           albumets videobakgrund
      festa-dario/               en låt
        lat.json                 titel, spotifylänk, längd, ljudfil i drive/, stilrad
        text.txt                 låttexten
        tider.json               tider per ord – det spelaren läser
        karaoke/                 festa-dario.lrc .ord.lrc .srt .ass .js
        granskning/              rapport.txt, granska.md, granska.json, forslag.txt
        arbete/                  Whispers resultat och luckor.json (går att återskapa)
```

Mappnamnen är id:n, utan å, ä och ö. Låt-id:n är unika i hela biblioteket,
så skripten tar bara låtens id. Låtarnas ordning står i `album.json`.
Ljudfilerna ligger kvar i `drive/`, och `lat.json` pekar dit; `drive/`
är aldrig med i git.

```sh
python3 bibliotek.py           # hela trädet, med vad som finns för varje låt
```

Lägg till en låt:

```sh
python3 bibliotek.py ny andata ny-lat --titel "Ny låt" --ljud "drive/Lontano - Andata/Ny låt.wav" --text ny.txt
./kor-alla.sh ny-lat
```

Texten är en vanlig `.txt` med en rad per sjungen rad. Tomma rader och
märken som `[Vers]` och `[Refräng]` hoppas över. Skriv ut refrängen varje
gång den sjungs, inte "Refräng x2".

## Göra tiderna

```sh
./kor-alla.sh                  # alla låtar
./kor-alla.sh casa ritorno     # bara de här
```

För varje låt:

1. `karaoke.py` – Whisper lyssnar med den rätta texten som ledtråd. Orden
   paras ihop med texten (luddigt, så "gatlikten" hittar "gatlyktan"), och
   ord som Whisper missade får tider utslagna mellan de närmaste säkra
   orden. Skriver `tider.json`, `karaoke/` och `granskning/rapport.txt`.
2. `luckor.py` – sång som Whisper hörde men som saknas i texten; lyssnar om
   på de bitarna utan ledtråd.
3. `granska.py` – Claude bedömer luckorna och de svaga raderna och föreslår
   text i `granskning/granska.md` och `granskning/forslag.txt`.

Den rätta texten är alltid den som syns. Whisper står bara för tiderna.
Loggen hamnar i `loggar/`.

`uv` installerar faster-whisper första gången. Whisper-modellen hämtas
också första gången: large-v3 är cirka 3 GB och läggs i
`~/.cache/huggingface`.

### När något ser fel ut

`granskning/rapport.txt` visar rader där de flesta ord fick gissade tider,
och sång som Whisper hörde men som saknas i texten (oftast en refräng som
inte är utskriven). `granska.md` har Claudes bedömning av dem.

Rätta `text.txt` och kör `./kor-alla.sh ID` igen. Whispers resultat är
sparat i `arbete/`, så en omkörning tar bara några sekunder.

### karaoke.py direkt

```sh
uv run karaoke.py festa-dario                       # en låt i biblioteket
uv run karaoke.py låt.mp3 text.txt --titel "Namn"   # en lös fil, filerna i ./<id>/
```

| flagga | standard | |
|---|---|---|
| `--titel` | biblioteket / ljudfilens namn | namnet som visas |
| `--id` | biblioteket / av titeln | filnamn utan å, ä, ö |
| `--modell` | `large-v3` | `small` går ungefär fem gånger fortare men slarvar mer |
| `--sprak` | biblioteket / `sv` | |
| `--ut` | låtens mapp / `./<id>` | |
| `--ny-whisper` | | lyssna om fast resultatet finns sparat |
| `--lagg-in [APP]` | `~/sing` | lägg in låten i sing-appen |

Med `--lagg-in` hamnar låten också i sing-appen (`~/sing`, eller den mapp
du skriver efter flaggan). Ljudet läggs i `audio/<id>.mp3` (wav och annat
görs om till mp3), modulen i `js/data/<id>.js` och en rad i
`js/data/karaoke.js`. Om låten redan finns där skrivs raden över.

## Bilder

En bild per låt görs i Nano Banana (Gemini API) med `bildsnurra.py`. Varje
album beskrivs i sin `scener.json`: albumets ljus och färger (hämtade från
omslaget), personer och rekvisita som ska se likadana ut i flera bilder,
en gruppbild och en scen per låt. Personerna och rekvisitan får varsitt
ark (fyra vyer) som bifogas i varje bild där de syns; arken görs
automatiskt när de saknas. Det som är gemensamt för alla album – Lontanos
sätt att se, mediet och de återkommande personerna – står i `nano.py`.

```sh
export GEMINI_API_KEY=…                          # från aistudio.google.com
uv run bildsnurra.py --torr                      # visa promptarna, anropa inget
uv run bildsnurra.py                             # alla album: det som saknas
uv run bildsnurra.py alba-e-luca                 # ett album
uv run bildsnurra.py --latar casa resta --om --varianter 3   # gör om, välj bland tre
uv run bildsnurra.py andata --grupp              # gruppbilden
uv run bildsnurra.py andata --ark bil --varianter 3          # gör om ett ark
uv run bild.py                                   # videobakgrunderna (bakgrund.svg/png)
```

Med `--varianter` blir filerna `<namn>-v1.jpg` …; döp om den bästa till
`<namn>.jpg`. `"fasta_klader": false` i `scener.json` (Alba e Luca) låter
kläderna följa scenen; personerna känns då igen på ansikte och hår.
Ersatta bilder kan läggas i `bilder/arkiv/`, som inte är med i git.

## Spotify

Koppla ett album till Spotify en gång:

```sh
python3 spotify.py https://open.spotify.com/album/…
```

Det parar ihop spåren med albumets låtar på titel och längd, skriver
spotifylänkarna i `album.json` och `lat.json`, ordnar låtarna som på
Spotify och sparar omslaget som `omslag.jpg`. Det går också att klistra in
hela `<iframe>`-koden. Alla fyra albumen är kopplade.

## Spelaren

```sh
python3 spelare.py             # öppna http://127.0.0.1:8765
```

Karaoke i webbläsaren. Texten följer sången ord för ord, i fyra visningar
som du växlar mellan (V). Bild är standard:

* **Platta**: hela texten rullar på en färgyta från låtens bild (eller omslaget).
* **Puls**: en rad i taget, stort och centrerat, och ljuset pulserar på varje ord.
* **Bild**: låtens bild fyller skärmen och zoomar sakta; texten ligger i
  nedre tredjedelen och tonas bort under instrumentala partier.
* **Bara bild**: bara låtens bild, ingen text – för att lyssna, eller sjunga utantill.

Låtlistan visar låtbilderna som en bildremsa, och välkomstskärmen tonar
mellan dem. Där bilderna visas stora står en diskret "AI-genererad bild"
nere till höger. Spelaren går vidare till nästa låt i albumet av sig själv.

Ljudet kommer bara från Spotify; låtar utan spotifylänk visas inte. Det
finns två källor:

* **Webbspelaren** (den inbäddade spelaren): spelar hela låtar bara för den
  som är inloggad på open.spotify.com i samma webbläsare; annars blir det ett
  smakprov på 30 sekunder, och då står det på skärmen. Den ser aldrig
  inloggningen i Spotify-appen, och på mobilen blir det oftast smakprov även
  inloggad (Safari spärrar inloggningen i inbäddningar).
* **Spotify-appen**: spelaren styr Spotify-appen – på mobilen, datorn eller en
  högtalare – via Spotifys Web API, och texten följer positionen appen
  rapporterar. Det är så det fungerar på mobilen. Kräver Premium.

Servern lämnar bara ut `bibliotek/` och spelarens egna filer, aldrig ljudet i
`drive/`.

### Spotify-appen

Knappen med mobilen nere (eller "Spela i Spotify-appen" när det blir
smakprov) byter till appen. Första gången loggar du in hos Spotify; sedan
minns webbläsaren det. Trycker du spela startar låten i appen, med albumet
som sammanhang, så appen går själv vidare till nästa låt och spelaren följer
med. Väljer du en annan av låtarna i appen byter spelaren också. Finns ingen
aktiv Spotify väljs mobilen (på mobilen) eller datorn; hittas ingen alls,
öppna Spotify-appen en gång och tryck spela igen. Ligger texten fel kan den
flyttas med synkknappen (se nedan) – synken sparas för sig för appen och
webbspelaren, eftersom appens position kommer via Spotifys servrar.

Det behövs en egen app hos Spotify, en gång:

1. Gå till [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
   och skapa en app. Välj **Web API**.
2. Under **Redirect URIs**, lägg till spelarens adresser exakt, med `/` på slutet:
   `https://<användare>.github.io/<repo>/` och, för att köra lokalt,
   `http://127.0.0.1:8765/`. Spotify godtar inte `localhost`.
3. Under **User Management**, lägg till Spotify-kontot som ska använda den
   (i utvecklingsläget högst fem konton; appens ägare måste ha Premium).
4. Skriv in appens **Client ID** i `KLIENT_ID` överst i
   `spelare/spotify-appen.js` och pusha. Client ID är inte hemligt. Det går
   också att klistra in det i spelaren när den frågar; då sparas det bara i
   den webbläsaren.

Inloggningen är Authorization Code med PKCE och sker helt i webbläsaren –
ingen server, ingen hemlighet. Spelaren ber bara om att få läsa och styra
uppspelningen (`user-read-playback-state`, `user-modify-playback-state`).

Ligger texten inte i takt flyttar synkknappen uppe (klockan) den: ±0,1 och
±0,5 s, plus om texten kommer efter sången och minus om den kommer före.
Det fungerar likadant med `[` och `]` på tangentbordet.

På mobilen hålls skärmen tänd medan låten spelar, och ett tryck visar
knapparna igen när de har tonats bort.

Tangenter: mellanslag spela/pausa, ←/→ 5 s, N/P nästa/föregående,
L låtlistan, V Platta/Puls/Bild/Bara bild, F helskärm, `[` och `]` flyttar texten 0,1 s
senare/tidigare om den inte ligger i takt. Klicka på en rad för att hoppa dit.

## GitHub Pages

Spelaren publiceras som statisk sajt vid varje push till `main`
(`.github/workflows/pages.yml`). Slå på det en gång: **Settings → Pages →
Source: GitHub Actions**. Sajten hamnar på `https://<användare>.github.io/<repo>/`.

```sh
python3 spelare.py --bygg _site   # samma bygge lokalt
```

Bygget tar med spelaren, en färdig `bibliotek.json` och bara filerna den
pekar på: tider, omslag och låtbilder. Inga texter, inget arbete och inget
ljud. Sidan är offentlig; ljudet kommer fortfarande från Spotify. För
Spotify-appen ska sajtens adress stå under Redirect URIs (se ovan).

## Inte i git

Se `.gitignore`: `drive/` (ljudet), `arbete/` och `loggar/` (går att
återskapa), `bilder/arkiv/` och `.sakerhetskopia/`. Säkerhetskopian är
riggen som den såg ut före omflytten till `bibliotek/`.
