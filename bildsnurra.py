#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.40"]
# ///
"""Bildsnurran: en bild per låt för Lontanos album, med fasta ansikten och rekvisita.

    export GEMINI_API_KEY=...
    uv run ~/karaoke-rigg/bildsnurra.py --torr                 # visa allt som skulle göras
    uv run ~/karaoke-rigg/bildsnurra.py                        # alla album: det som saknas
    uv run ~/karaoke-rigg/bildsnurra.py alba-e-luca            # ett album
    uv run ~/karaoke-rigg/bildsnurra.py --latar marco casa --om --varianter 3
    uv run ~/karaoke-rigg/bildsnurra.py andata --grupp         # gruppbilden
    uv run ~/karaoke-rigg/bildsnurra.py andata --ark bil --varianter 3   # gör om ett ark

Varje album beskrivs i bibliotek/lontano/<album>/scener.json:

    look       albumets ljus och färger (hämtat från omslaget), läggs i varje scen
    roller     nya personer för just det albumet (som ROLLER i nano.py, plus "kort")
    rekvisita  saker eller platser som ska se likadana ut i flera bilder, t.ex. bilen:
               {namn, text, ark, forlaga}; forlaga = "omslag" eller en låt vars bild
               arket görs efter
    grupp      en gruppbild där alla ansikten syns, eller null
    scener     en per låt: {roller, rekvisita, plats, scen}; plats = en tidigare låt
               vars bild bifogas som platsreferens

Ark (personer och rekvisita) ligger i bilder/<stil>/rollista/<namn>.jpg och görs
automatiskt när de saknas. Personerna från nano.py (Marco, Alba …) används i
alla album. --ark NAMN gör om ett ark; med --varianter blir det NAMN-v1.jpg …,
döp om den bästa till NAMN.jpg.

Ut: bilder/<stil>/<album>/<låt>.jpg (dit spelaren tittar) och bilder/<stil>/
grupp-<album>.jpg. Varje prompt loggas i bilder/prompter.txt. Bilder som redan
finns hoppas över utan --om.
"""
import argparse
import json
import sys
import time
from pathlib import Path

RIGG = Path(__file__).resolve().parent
sys.path.insert(0, str(RIGG))
import nano  # noqa: E402

ARTIST = RIGG / 'bibliotek' / 'lontano'


def las(p):
    return json.loads(p.read_text(encoding='utf-8'))


class Album:
    def __init__(self, aid):
        self.id, self.mapp = aid, ARTIST / aid
        self.latar = las(self.mapp / 'album.json')['latar']
        self.data = las(self.mapp / 'scener.json')
        self.roller = {**nano.ROLLER, **self.data.get('roller', {})}
        self.rekvisita = self.data.get('rekvisita', {})
        self.scener = self.data['scener']
        self.look = self.data.get('look', '')
        # false: personerna känns igen på ansikte och hår, kläderna följer scenen
        self.fasta_klader = self.data.get('fasta_klader', True)


def album_med_scener():
    ordning = las(ARTIST / 'artist.json')['album']
    return [a for a in ordning if (ARTIST / a / 'scener.json').is_file()]

# ---------------------------------------------------------------- prompter


def stor(s):
    return s[:1].upper() + s[1:]


def refrad(al, roller, rekv, plats):
    """Talar om vad varje bifogad bild är, och vad som får och inte får hända."""
    delar = [f'image {i} is {al.roller[r]["namn"]}' for i, r in enumerate(roller, 1)]
    delar += [f'image {len(delar) + 1 + i} is {al.rekvisita[k]["namn"]}' for i, k in enumerate(rekv)]
    if plats:
        delar.append(f'image {len(delar) + 1} shows this same place earlier in the story')
    if not delar:
        return ''
    rad = 'The attached images are reference sheets: ' + ', '.join(delar) + '. '
    if roller and al.fasta_klader:
        rad += ("Keep each person's face, hair, build and clothes exactly as in their sheet, unless the scene "
                "says otherwise. ")
    elif roller:
        rad += ("Keep each person's face, hair and build exactly as in their sheet. Their clothes are NOT fixed: "
                "dress them for this scene, its season and time of day, unless the scene says what they wear. ")
    if len(roller) > 1:
        # namn + kännetecken: utan dem dubblerar modellen gärna någon och tappar någon annan.
        # Med fasta kläder är kläderna det tydligaste kännetecknet; annars ansikte och hår.
        nyckel = 'kort' if al.fasta_klader else 'drag'
        taggar = [f'{al.roller[r]["namn"]} ({al.roller[r][nyckel]})' if al.roller[r].get(nyckel)
                  else al.roller[r]['namn'] for r in roller]
        rad += f'Each of these {len(roller)} people appears exactly once: ' + '; '.join(taggar) + '. '
        if al.fasta_klader:
            rad += "Nobody wears anyone else's clothes. "
    for k in rekv:
        rad += f'{stor(al.rekvisita[k]["namn"])} appears only once, and always exactly as in its sheet. '
    if plats:
        rad += 'Keep the location recognisably the same. '
    return rad + '\n\n'


def scenprompt(al, stil, s, rekv):
    saker = ''.join(f'{al.rekvisita[k]["text"]}\n\n' for k in rekv)
    return (f'{refrad(al, s.get("roller", []), rekv, s.get("plats"))}{s["scen"]}\n\n{saker}'
            f'{nano.LONTANO}\n\n{al.look}\n\n{nano.STILAR[stil]}')


def gruppprompt(al, stil):
    g = al.data['grupp']
    rekv = g.get('rekvisita', [])
    saker = ''.join(f'{al.rekvisita[k]["text"]}\n\n' for k in rekv)
    enbart = ''.join(f' Exactly one {al.rekvisita[k]["namn"].removeprefix("the ")} in the picture.' for k in rekv)
    return (f'{refrad(al, g["roller"], rekv, None)}{g["scen"]}\n\n'
            f'This is a casting group shot: everyone must be clearly recognisable from their sheet.{enbart} '
            f'No text, no logos.\n\n{saker}{al.look}\n\n{nano.STILAR[stil]}')


def rollprompt(al, stil, r):
    return f'{al.roller[r]["text"]}\n\n{nano.ARK}\n\n{nano.STILAR[stil]}'


def rekvprompt(al, stil, k):
    p = al.rekvisita[k]
    forlaga = ''
    if p.get('forlaga'):
        kalla = 'the album cover' if p['forlaga'] == 'omslag' else 'a scene from this album'
        forlaga = (f'The attached image is {kalla}. Make a reference sheet of exactly {p["namn"]} in it – same '
                   f'shape, colours and details – and show its other sides consistently. Ignore the people and '
                   f'any lettering.\n\n')
    return f'{forlaga}{p["ark"]}\n\n{p["text"]}\n\n{nano.STILAR[stil]}'

# ---------------------------------------------------------------- jobben
# Ett jobb: (stam, prompt, referenser). En referens är en stam (Path utan
# ändelse) som letas upp först när jobbet körs, så att ett ark som görs
# tidigare i samma körning hinner bli klart. Valfria referenser (rekvisita,
# plats) hoppas över med en varning om de saknas; personernas ark krävs.


class Jobb:
    def __init__(self, stam, text, krav=(), valfria=(), om_saknas=None):
        self.stam, self.text, self.krav, self.valfria = stam, text, list(krav), list(valfria)
        self.om_saknas = om_saknas   # funktion: vilka valfria som saknas -> ny prompt


def bygg_jobb(a, stil):
    rollista = nano.UT / stil / 'rollista'

    def namn(stam_namn, v):
        return stam_namn + (f'-v{v}' if a.varianter > 1 else '')

    valda = [nano.UT / stil / al.id for al in a.album]
    jobb, gjorda_ark = [], set()

    def ark_for_roll(al, r, stam):
        ref = al.roller[r].get('ref')
        return Jobb(stam, rollprompt(al, stil, r), krav=[rollista / ref] if ref else [])

    def ark_for_rekv(al, k, stam):
        f = al.rekvisita[k].get('forlaga')
        kalla = al.mapp / 'omslag' if f == 'omslag' else (nano.UT / stil / al.id / f if f else None)
        return Jobb(stam, rekvprompt(al, stil, k), krav=[kalla] if kalla else [])

    # --ark: bara de namngivna arken
    if a.ark is not None:
        for al in a.album:
            for n in a.ark or list(al.roller.keys() & set(al.data.get('roller', {}))) + list(al.rekvisita):
                if n in gjorda_ark or not (n in al.roller or n in al.rekvisita):
                    continue
                gjorda_ark.add(n)
                for v in range(1, a.varianter + 1):
                    stam = rollista / namn(n, v)
                    jobb.append(ark_for_roll(al, n, stam) if n in al.roller else ark_for_rekv(al, n, stam))
        return jobb

    for al, ut in zip(a.album, valda):
        # ark som saknas: personer först (luca-nervi efter luca), rekvisita efter sin förlaga
        behov = set()
        latar = [l for l in al.latar if l in al.scener and (not a.latar or l in a.latar)]
        for l in latar:
            behov |= set(al.scener[l].get('roller', [])) | set(al.scener[l].get('rekvisita', []))
        if a.grupp and al.data.get('grupp'):
            behov |= set(al.data['grupp']['roller']) | set(al.data['grupp'].get('rekvisita', []))
        personer = sorted((r for r in behov if r in al.roller), key=lambda r: al.roller[r].get('ref') is not None)
        for r in personer:
            if r not in gjorda_ark and not nano.befintlig(rollista / r):
                gjorda_ark.add(r)
                jobb.append(ark_for_roll(al, r, rollista / r))
        efter_lat = {}   # rekvisita vars förlaga är en låt görs direkt efter den låten
        for k in (k for k in behov if k in al.rekvisita):
            if k in gjorda_ark or nano.befintlig(rollista / k):
                continue
            gjorda_ark.add(k)
            f = al.rekvisita[k].get('forlaga')
            if f and f != 'omslag':
                efter_lat.setdefault(f, []).append(k)
            else:
                jobb.append(ark_for_rekv(al, k, rollista / k))

        if a.grupp:
            if not al.data.get('grupp'):
                print(f'Obs: {al.id} har ingen gruppbild i scener.json', file=sys.stderr)
                continue
            g = al.data['grupp']
            for v in range(1, a.varianter + 1):
                jobb.append(Jobb(nano.UT / stil / namn(f'grupp-{al.id}', v), gruppprompt(al, stil),
                                 krav=[rollista / r for r in g['roller']],
                                 valfria=[rollista / k for k in g.get('rekvisita', [])]))
            continue

        for l in latar:
            s = al.scener[l]
            rekv = s.get('rekvisita', [])
            roller = s.get('roller', [])
            for v in range(1, a.varianter + 1):
                stam = ut / namn(l, v)
                if nano.befintlig(stam) and not a.om:
                    continue
                valfria = [rollista / k for k in rekv] + ([ut / s['plats']] if s.get('plats') else [])

                def om_saknas(saknas, s=s, rekv=rekv, al=al):
                    namnen = {p.name for p in saknas}
                    s2 = {**s, 'plats': None if s.get('plats') in namnen else s.get('plats')}
                    return scenprompt(al, stil, s2, [k for k in rekv if k not in namnen])
                jobb.append(Jobb(stam, scenprompt(al, stil, s, rekv), krav=[rollista / r for r in roller],
                                 valfria=valfria, om_saknas=om_saknas))
            for k in efter_lat.pop(l, []):
                jobb.append(ark_for_rekv(al, k, rollista / k))
        for kvar in efter_lat.values():
            for k in kvar:
                print(f'Obs: förlagan för arket {k} finns inte bland de valda låtarna', file=sys.stderr)
    return jobb

# ---------------------------------------------------------------- körning


def kor(c, modell, logg, j):
    krav = [nano.befintlig(r) for r in j.krav]
    if not all(krav):
        borta = ', '.join(r.name for r, f in zip(j.krav, krav) if not f)
        raise RuntimeError(f'saknar {borta}')
    valfria = [(r, nano.befintlig(r)) for r in j.valfria]
    saknas = [r for r, f in valfria if not f]
    text = j.text
    if saknas:
        print(f'  {j.stam.relative_to(nano.UT)}: utan {", ".join(r.name for r in saknas)} (finns inte än)',
              file=sys.stderr)
        text = j.om_saknas(saknas) if j.om_saknas else text
    refs = krav + [f for _, f in valfria if f]
    t0 = time.time()
    data, mt, svarstext = nano.generera(c, modell, text, refs)
    fil = nano.spara(data, mt, j.stam)
    logg.write(f'== {fil.relative_to(nano.UT)}  ({modell}, ref: {[r.name for r in refs] or "-"})\n{text}\n'
               + (f'-- modellen svarade: {svarstext}\n' if svarstext else '') + '\n')
    logg.flush()
    print(f'  {fil.relative_to(RIGG)}  ({time.time() - t0:.0f} s)')


def main():
    alla = album_med_scener()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('album', nargs='*', metavar='ALBUM', help=f'{", ".join(alla)} (alla om inget anges)')
    ap.add_argument('--latar', nargs='+', metavar='LÅT', help='bara de här låtarna')
    ap.add_argument('--grupp', action='store_true', help='gruppbilden i stället för låtarna')
    ap.add_argument('--ark', nargs='*', metavar='NAMN', help='gör om ark (personer/rekvisita) och inget annat')
    ap.add_argument('--stil', default='foto', choices=list(nano.STILAR))
    ap.add_argument('--varianter', type=int, default=1)
    ap.add_argument('--om', action='store_true', help='skriv över bilder som redan finns')
    ap.add_argument('--modell')
    ap.add_argument('--torr', action='store_true', help='visa promptarna, anropa inget')
    a = ap.parse_args()

    okanda = [x for x in a.album if x not in alla]
    if okanda:
        sys.exit(f'Inget scener.json för {", ".join(okanda)}. Album med scener: {", ".join(alla)}')
    a.album = [Album(x) for x in (a.album or alla)]
    if a.latar:
        finns = {l for al in a.album for l in al.scener}
        if okanda := [l for l in a.latar if l not in finns]:
            sys.exit(f'Ingen scen för {", ".join(okanda)}')
        a.album = [al for al in a.album if set(a.latar) & set(al.scener)]
    for al in a.album:
        if saknar := [l for l in al.latar if l not in al.scener]:
            print(f'Obs: {al.id} saknar scen för {", ".join(saknar)}', file=sys.stderr)
        if krock := set(al.data.get('roller', {})) & set(nano.ROLLER):
            print(f'Obs: {al.id} definierar om {", ".join(krock)} från nano.py', file=sys.stderr)

    jobb = bygg_jobb(a, a.stil)
    if a.torr:
        for j in jobb:
            refs = [r.name for r in j.krav] + [f'({r.name})' for r in j.valfria]
            print(f'[{j.stam.relative_to(nano.UT)}]' + (f'  referenser: {", ".join(refs)}' if refs else '')
                  + f'\n{j.text}\n')
        print(f'{len(jobb)} bilder.')
        return
    if not jobb:
        print('Allt finns redan. Använd --om för att göra om.')
        return

    c = nano.klient()
    modell = nano.valj_modell(c, a.modell)
    print(f'Modell: {modell}, {len(jobb)} bilder')
    logg = open(nano.UT / 'prompter.txt', 'a', encoding='utf-8')
    fel = 0
    for j in jobb:
        try:
            kor(c, modell, logg, j)
        except Exception as e:
            print(f'  {j.stam.relative_to(nano.UT)}: {e}', file=sys.stderr)
            fel += 1
    print(f'\nKlart' + (f' ({fel} misslyckades)' if fel else '') + '.')
    sys.exit(1 if fel else 0)


if __name__ == '__main__':
    main()
