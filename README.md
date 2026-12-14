# karaoke-rigg

Gör karaoke av låtar och deras texter: Whisper ger tider per ord, och
spelaren visar texten i takt med låtens eget ljud (mp3 i R2, via appens
server i `apps-backend`).

## Flödet

En låt går igenom sex steg. Varje steg har ett eget avsnitt nedan.

| steg | du gör | kommando | det blir |
|---|---|---|---|
| 1. Text | skriver `text.txt` | `python3 bibliotek.py ny …` | låtens mapp |
| 2. Tider | – | `./kor-alla.sh ID` | `tider.json`, `karaoke/`, `granskning/` |
| 3. Bild | skriver `scen.json` | `uv run bildsnurra.py` | `bild.jpg` och `bild.prompt.txt` |
| 4. Spotify | klistrar in albumlänken | `python3 spotify.py …` | länkar, längder och `omslag.jpg` |
| 5. Ljud | – | `python3 bibliotek.py ladda-upp` | mp3 i R2, namnet i `lat.json` |
| 6. Spela | – | `python3 spelare.py` | karaoke på http://127.0.0.1:8765 |

## Var ligger vad

Allt om en sak ligger i dess mapp: allt om en låt i låtens mapp, allt om
ett album i albumets. ✎ betyder att du skriver filen, ⚙ att ett skript gör det.

```
karaoke-rigg/
  README.md                      det här
  kor-alla.sh                    steg 2 för en eller alla låtar
  bibliotek.py karaoke.py …      skripten, se varje steg
  spelare/                       webbspelaren (steg 6)
  drive/                         ljudet i original – inte med i git
  ut/mp3/                      ⚙ ladda-upp: mp3-filerna (inte med i git; de ligger i R2)
  bibliotek/
    lontano/                     ARTISTEN
      artist.json              ✎ namn, språk, albumens ordning
      bildprompter.md          ✎ handskrivna prompter till Nano Banana
      rollista/                ⚙ ark för personerna som återkommer i flera album
        marco.jpg                  …med sin prompt i marco.prompt.txt
      andata/                    ETT ALBUM
        album.json             ✎ titel, del, mapp i drive/, låtarnas ordning
        scener.json            ✎ bildernas look, albumets egna personer och rekvisita, gruppbilden
        omslag.jpg             ⚙ spotify.py
        omslag-original.png      omslaget i full storlek (där det finns)
        grupp.jpg              ⚙ gruppbilden, prompten i grupp.prompt.txt
        rollista/              ⚙ ark för albumets egna personer och rekvisita (bilen)
        festa-dario/             EN LÅT
          text.txt             ✎ låttexten – det är här texten rättas
          lat.json             ✎ titel, ljudfil i drive/, stilrad (spotify.py fyller i länk och längd,
                                 ladda-upp namnet på mp3:n i R2)
          scen.json            ✎ vad låtens bild ska visa
          bild.jpg             ⚙ låtens bild, den spelaren visar
          bild.prompt.txt      ⚙ exakt vad som skickades till Nano Banana för bilden
          tider.json           ⚙ tider per ord – det spelaren läser
          karaoke/             ⚙ samma tider som festa-dario.lrc .ord.lrc .srt .ass .js
          granskning/          ⚙ rapport.txt, granska.md, forslag.txt: att läsa när något ser fel ut
          arbete/              ⚙ Whispers råresultat, så att en omkörning går fort
```

Mappnamnen är id:n, utan å, ä och ö. Låt-id:n är unika i hela biblioteket,
så skripten tar bara låtens id.

```sh
python3 bibliotek.py           # hela trädet, med vad som finns för varje låt
```

## 1. Text

Lägg till en låt:

```sh
python3 bibliotek.py ny andata ny-lat --titel "Ny låt" --ljud "drive/Lontano - Andata/Ny låt.wav" --text ny.txt
./kor-alla.sh ny-lat
```

Texten är en vanlig `.txt` med en rad per sjungen rad. Tomma rader och
märken som `[Vers]` och `[Refräng]` hoppas över. Skriv ut refrängen varje
gång den sjungs, inte "Refräng x2".

`text.txt` är den enda platsen där texten finns som original. Allt annat
(`tider.json`, `karaoke/`) görs från den. Rätta alltså alltid i `text.txt`
och kör sedan steg 2 igen.

## 2. Tider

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

## 3. Bild

En bild per låt görs i Nano Banana (Gemini API) med `bildsnurra.py`. Vad
bilden ska visa står på tre nivåer, och prompten byggs ihop av dem:

| nivå | fil | vad |
|---|---|---|
| artist | `nano.py` | Lontanos sätt att se, mediet (35 mm film), personerna som återkommer |
| album | `<album>/scener.json` | albumets ljus och färger (från omslaget), egna personer och rekvisita, gruppbilden |
| låt | `<album>/<låt>/scen.json` | scenen: vilka som är med, vilken rekvisita, platsen |

Personer och rekvisita som ska se likadana ut i flera bilder får varsitt ark
(fyra vyer) i en `rollista/`, och arket bifogas i varje bild där de syns.
Arken görs automatiskt när de saknas. De återkommande personerna (Marco,
Dario, Giulia …) har sina ark hos artisten, albumets egna (bilen i Andata)
i albumet.

Varje bild får sin prompt bredvid sig, `bild.prompt.txt`, med exakt det som
skickades och vilka bilder som bifogades. När en bild görs om skrivs
prompten över; git har de gamla.

```sh
export GEMINI_API_KEY=…                          # från aistudio.google.com
uv run bildsnurra.py --torr                      # visa promptarna, anropa inget
uv run bildsnurra.py                             # alla album: det som saknas
uv run bildsnurra.py alba-e-luca                 # ett album
uv run bildsnurra.py --latar casa resta --om --varianter 3   # gör om, välj bland tre
uv run bildsnurra.py andata --grupp              # gruppbilden
uv run bildsnurra.py andata --ark bil --varianter 3          # gör om ett ark
```

Med `--varianter` blir filerna `bild-v1.jpg` …; döp om den bästa till
`bild.jpg` (och dess prompt till `bild.prompt.txt`) och radera resten.
`"fasta_klader": false` i `scener.json` (Alba e Luca) låter kläderna följa
scenen; personerna känns då igen på ansikte och hår.

`bildprompter.md` hos artisten är prompter att köra för hand i Nano Banana,
i en grafisk stil (horisont, skiva, linjer) i stället för foto.

## 4. Spotify

Koppla ett album till Spotify en gång:

```sh
python3 spotify.py https://open.spotify.com/album/…
```

Det parar ihop spåren med albumets låtar på titel och längd, skriver
spotifylänkarna i `album.json` och `lat.json`, ordnar låtarna som på
Spotify och sparar omslaget som `omslag.jpg`. Det går också att klistra in
hela `<iframe>`-koden. Alla fyra albumen är kopplade.

Spelaren använder inte Spotify för ljudet. Länkarna blir vanliga länkar,
«Lyssna på Spotify ↗», bredvid låten och albumet.

## 5. Ljud

Spelaren spelar låtarnas egna mp3-filer. De ligger i R2 (hinken
`the-driver-voice-cache`, under `cantabile/music/`), och appens server i
`apps-backend` lämnar ut dem på
`https://the-driver-voice.passanger-voice.workers.dev/music/cantabile/<namn>`,
en låt i taget när den spelas, med stöd för spolning.

```sh
npx wrangler login                              # en gång, samma Cloudflare-konto som apps-backend
python3 bibliotek.py ladda-upp                  # alla låtar som har en ljudfil men ingen mp3
python3 bibliotek.py ladda-upp casa resta       # bara de här (gör om dem)
python3 bibliotek.py ladda-upp --torr           # visa vad som skulle göras
python3 bibliotek.py ladda-upp --bara-lokalt    # gör bara filerna i ut/mp3/, för spelaren lokalt
```

För varje låt gör `ffmpeg` om ljudfilen i `drive/` till mp3 med fast
bithastighet (192 kbit/s; med varierande bithastighet hamnar webbläsaren fel
när man spolar, och då hamnar texten ur takt). Filen får namnet
`<id>-<hash>.mp3`, där hashen är början av filens SHA-256, och läggs i
`ut/mp3/`. Sedan laddas den upp med `wrangler`, och namnet skrivs som `mp3`
i låtens `lat.json`. Committa och pusha `lat.json`, så kommer låten med på
sajten. En låt som görs om får ett nytt namn, så att ingen webbläsare
spelar den gamla ur sin cache. Är filen oförändrad laddas den inte upp igen.

## 6. Spelaren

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

Varje låt har en egen adress, som går att dela:

```
/cantabile/lontano/festa-dario                 låten
/cantabile/lontano/festa-dario?vy=puls         i en viss visning: platta, puls, bild eller ren
/cantabile/lontano/festa-dario?t=1:23          från 1:23 (eller ?t=83)
```

Adressen följer med när du byter låt eller visning (Bild står inte med, den
är standard), och tillbaka-knappen går till förra låten. `?vy=` i en länk
gäller bara det besöket; mottagarens egen sparade visning ändras inte. Gamla
länkar med `?lat=festa-dario` fungerar fortfarande, och `?start` visar
startsidan. Sidan laddas aldrig om (`history.pushState`). Någon fil finns inte
på låtens adress, så på GitHub Pages svarar `404.html`, som bygget gör av
spelaren med en `<base>` till sajtens rot; lokalt gör `spelare.py` samma sak.
En delad länk får därför ingen egen förhandsbild.

Låtlistan visar låtbilderna som en bildremsa, och välkomstskärmen tonar
mellan dem. Där bilderna visas stora står en diskret "AI-genererad bild"
nere till höger. Spelaren går vidare till nästa låt i albumet av sig själv.

Ljudet är låtarnas egna mp3-filer (se _5. Ljud_); låtar utan
`mp3` i `lat.json` visas inte. Låten hämtas först när den väljs, och när en
låt har spelat 80 % hämtas nästa i förväg. Tidslinjen nere går att dra i för
att spola, och knappen snurrar medan låten laddar. På mobilen syns låten på
låsskärmen och går att styra därifrån och med hörlurarnas knappar, och den
fortsätter spela med skärmen släckt.

Lokalt (`spelare.py`) spelas filerna i `ut/mp3/` om de finns där – också
de som bara är gjorda med `--bara-lokalt` och inte uppladdade än – och
annars hämtas de från servern. Servern lämnar bara ut `bibliotek/`,
`ut/mp3/` och spelarens egna filer, aldrig ljudet i `drive/`.

Välkomstskärmen säger att musiken och bilderna är AI-genererade, och att
inställningarna (visning, synk och var man var) bara sparas i webbläsaren.
Appens server ser IP-adressen när ljudet hämtas men sparar den inte.

Ligger texten inte i takt flyttar «Synka texten» längst ner i låtlistan den: ±0,1 och
±0,5 s, plus om texten kommer efter sången och minus om den kommer före.
Det fungerar likadant med `[` och `]` på tangentbordet. Med eget ljud
behövs den sällan; LAME lägger in ungefär 25 ms tystnad i början av mp3:n,
vilket inte märks.

På mobilen hålls skärmen tänd medan låten spelar, och ett tryck visar
knapparna igen när de har tonats bort.

Tangenter: mellanslag spela/pausa, ←/→ 5 s, N/P nästa/föregående,
L låtlistan, V Platta/Puls/Bild/Bara bild, F helskärm, `[` och `]` flyttar texten 0,1 s
senare/tidigare om den inte ligger i takt. Klicka på en rad för att hoppa dit.

### GitHub Pages

Spelaren publiceras som statisk sajt vid varje push till `main`
(`.github/workflows/pages.yml`). Slå på det en gång: **Settings → Pages →
Source: GitHub Actions**. Sajten hamnar på `https://<användare>.github.io/<repo>/`.

```sh
python3 spelare.py --bygg _site   # samma bygge lokalt
```

Bygget tar med spelaren, en färdig `bibliotek.json` och bara filerna den
pekar på: tider, omslag och låtbilder. Inga texter, prompter, inget arbete
och inget ljud. Sidan är offentlig, och ljudet hämtas från appens server.
Bara låtar med `mp3` i `lat.json` kommer med, så ladda upp ljudet innan
bygget pushas.

## Git

Allt är med i git utom ljudet. `.gitignore` stoppar ljudfiler på ändelsen
(`.wav`, `.mp3`, `.flac` …) var de än ligger, plus det som byggs av sig
självt (`__pycache__/`, `_site/`, `ut/`). Originalljudet ligger i `drive/`
och mp3-filerna i R2; `lat.json` pekar på båda.
