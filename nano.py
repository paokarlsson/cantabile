#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.40"]
# ///
"""Det gemensamma för Lontanos bilder i Nano Banana (Gemini API).

Själva bilderna görs med bildsnurra.py; här finns det den bygger på:

  LONTANO   artistens sätt att se: allt sett från lite för långt håll, små
            människor, mycket luft, vanliga italienska platser
  STILAR    mediet: foto (35 mm film), gouache eller riso
  ROLLER    personerna som återkommer: utseende, fasta kläder (kort) och
            kännetecken utan kläder (drag); albumens egna personer ligger i
            deras scener.json
  ARK       hur ett karaktärsark ser ut (fyra vyer av samma person)
  API       klient, modellval, generera, spara

    uv run ~/karaoke-rigg/nano.py --modeller    # bildmodellerna nyckeln kommer åt
"""
import sys
import time
from pathlib import Path

RIGG = Path(__file__).resolve().parent
UT = RIGG / 'bibliotek' / 'lontano' / 'bilder'   # artistens bildbank

# Nyast först. Den första som nyckeln kommer åt används.
FORETRADDA = [
    'gemini-3.1-flash-image',
    'gemini-3-pro-image-preview',
    'gemini-3-pro-image',
    'gemini-2.5-flash-image',
]

# ---------------------------------------------------------------- artisten

LONTANO = (
    "The way of seeing: everything is seen from a little too far away. People are small in the frame, "
    "often from behind or in profile, with a lot of space around them – sky, road, sea, empty pavement. "
    "Ordinary, unglamorous Italian places, nothing staged or touristy. Somewhere in the image there is one "
    "small warm light. Wistful, quiet, tender, a little funny. Cinematic 16:9 framing: the main subject and "
    "the horizon sit in the upper two thirds, and the bottom of the image is a simple, uncluttered surface "
    "(road, water, floor, tabletop, pavement) where song lyrics will later be placed. "
    "No readable text anywhere: signs, labels and screens are blank or blurred. No logos."
)

# ---------------------------------------------------------------- mediet

STILAR = {
    'foto': (
        "Medium: a photograph shot on 35mm colour negative film in the late 1980s. Soft natural or practical "
        "light, slightly faded pastel colours, fine grain, gentle vignetting, a touch of halation around lights. "
        "It looks like a found holiday snapshot that happens to be beautifully composed."
    ),
    'gouache': (
        "Medium: a gouache painting on paper. Visible brush strokes, matte opaque colour, simplified shapes "
        "but rich, careful light. Tender and observant, like a European picture book for adults."
    ),
    'riso': (
        "Medium: a risograph print in three or four overlapping spot inks, visible grain and halftone texture, "
        "slight misregistration, bold simplified shapes, like a poster for a small indie concert."
    ),
}

# ---------------------------------------------------------------- karaktärerna
# Utseendet är påhittat; personligheten är hämtad ur texterna. Kläderna är
# fasta, eftersom Lontano visar människor små och ofta bakifrån: där känns de
# igen på hår, kläder och hållning lika mycket som på ansiktet.

ROLLER = {
    'marco': dict(
        namn='Marco', ref=None, kort='tall, short neat dark hair, navy quarter-zip, beige chinos',
        drag='tall and solid, short neat dark hair, light stubble',
        text="Marco, 24, Italian. The one who organised the trip and always knows what to do – until he "
             "doesn't. Tall and solid, short neat dark hair, light stubble, serious steady eyes, a small frown "
             "of responsibility. Wears a navy quarter-zip sweatshirt over a white T-shirt, beige chinos, worn "
             "white sneakers, a cheap digital watch. Stands with his arms crossed or carrying bags."),
    'dario': dict(
        namn='Dario', ref=None, kort='slim, curly dark hair, faded red windbreaker, black shorts',
        drag='slim, curly dark-brown hair, wide crooked grin',
        text="Dario, 23, Italian. The loud optimist who says it will be beautiful, dances first at every party, "
             "hugs everyone twice – and at 3am admits he is afraid of the future. Slim, curly dark-brown hair, "
             "a wide crooked grin, expressive eyebrows, a thin gold chain. Wears a faded red windbreaker over a "
             "patterned short-sleeved shirt, black shorts, scuffed trainers. Always mid-gesture."),
    'giulia': dict(
        namn='Giulia', ref=None, kort='long dark wavy hair in a claw clip, light denim jacket, long floral skirt',
        drag='long dark wavy hair, big gold hoop earrings',
        text="Giulia, 23, Italian. Lively, talks to everyone, always has her phone in her hand, hides her own "
             "crisis behind a quick laugh; Luca's friend who is 'like a sister'. Long dark wavy hair held up in a "
             "tortoiseshell claw clip, big gold hoop earrings, dark eyes with smudged eyeliner. Wears an "
             "oversized light denim jacket over a black tank top, a long floral skirt, white sneakers, phone "
             "in hand."),
    'sofia': dict(
        namn='Sofia', ref=None, kort='short light-brown bob, round glasses, navy-and-white striped top, jeans',
        drag='short light-brown bob with a fringe, round thin metal glasses, freckles',
        text="Sofia, 22, from the north of Italy. The quiet one who watches everything and says the important "
             "thing before anyone else. Short light-brown bob with a fringe, round thin metal glasses, freckles, "
             "a calm attentive face. Wears a navy-and-white striped Breton top, a green canvas jacket tied round "
             "her waist, straight jeans, canvas shoes, a small notebook sticking out of a pocket."),
    'luca': dict(
        namn='Luca', ref=None, kort='dark hair pushed back, stubble, faded olive overshirt, dark jeans',
        drag='dark-brown hair pushed back, a few days of stubble',
        text="Luca, 24, Italian, on the road trip. Withdrawn and far away; a relationship is ending quietly on "
             "the phone and he explains nothing. Medium build, dark-brown hair a little too long and pushed "
             "back, a few days of stubble, tired dark eyes looking past the camera toward the horizon. Wears a "
             "faded olive overshirt open over a grey T-shirt, dark jeans, old brown boots."),
    'luca-nervi': dict(
        namn='Luca (Nervi)', ref='luca', kort='short dark hair, trimmed beard, rolled-up white linen shirt',
        drag='short dark-brown hair, short trimmed beard, warm smile',
        text="This is the exact same man as in the attached character sheet – Luca – only four years older, "
             "about 28. His identity must not change: keep the same face shape (narrow, long oval), the same "
             "high forehead and hairline, the same long straight nose, the same thick dark eyebrows, the same "
             "deep-set dark-brown eyes with slightly heavy lids, the same lips, ears, skin tone and build. "
             "Someone who knew him four years ago would recognise him at once. "
             "Only these things are different: his dark-brown hair is a little shorter but still pushed back; "
             "the stubble has grown into a short, close-trimmed beard that follows the same jawline; he looks "
             "less tired and has a small, warm, closed-mouth smile; faint kitchen burn marks on his forearms. "
             "He now cooks in a small restaurant in Nervi. Wears a rolled-up white linen shirt and a dark-blue "
             "cook's apron, a kitchen towel over one shoulder."),
    'alba': dict(
        namn='Alba', ref=None, kort='straight fair blonde hair, cream cable-knit sweater, camel coat',
        drag='straight fair blonde shoulder-length hair, pale freckled skin',
        text="Alba, 27, Swedish, living in Liguria. Reserved, blushes easily, reads with a glass of wine, drinks "
             "tea instead of coffee after six; when hurt she goes quiet and disappears. Straight fair blonde hair "
             "to the shoulders, tucked behind her ears, pale skin with light freckles, grey-blue eyes, a soft "
             "guarded smile. Wears a cream cable-knit sweater, a camel wool coat, dark trousers, a canvas tote "
             "bag with a paperback in it."),
}

ARK = (
    "Character reference sheet. The same single person shown four times side by side on a plain warm "
    "light-grey background: a head-and-shoulders portrait facing the camera, a three-quarter view, a profile, "
    "and a full-body view standing. Face, hair, body and clothes are identical in all four views. Even soft "
    "light, the face clearly visible and in sharp focus. No text, no labels, no captions."
)

# ---------------------------------------------------------------- API

def klient():
    from google import genai
    try:
        return genai.Client()  # läser GEMINI_API_KEY (eller GOOGLE_API_KEY)
    except Exception as e:
        sys.exit(f'Kunde inte skapa Gemini-klienten: {e}\n'
                 'Sätt nyckeln först: export GEMINI_API_KEY=... (hämtas på aistudio.google.com)')


def bildmodeller(c):
    return sorted(n for n in (m.name.removeprefix('models/') for m in c.models.list()) if 'image' in n)


def valj_modell(c, onskad):
    finns = bildmodeller(c)
    if onskad:
        if onskad not in finns:
            print(f'Obs: {onskad} finns inte bland {finns}, försöker ändå.', file=sys.stderr)
        return onskad
    for m in FORETRADDA:
        if m in finns:
            return m
    if finns:
        return finns[-1]
    sys.exit('Nyckeln kommer inte åt någon bildmodell. Kör --modeller för att se listan.')


def generera(c, modell, text, referenser=()):
    from google.genai import types
    delar = [types.Part.from_bytes(data=r.read_bytes(), mime_type=mime(r)) for r in referenser]
    delar.append(text)
    config = types.GenerateContentConfig(
        response_modalities=['TEXT', 'IMAGE'],
        image_config=types.ImageConfig(aspect_ratio='16:9'),
    )
    for forsok in range(4):
        try:
            svar = c.models.generate_content(model=modell, contents=delar, config=config)
            break
        except Exception as e:
            # 429/503: vänta och försök igen; annat: ge upp direkt
            if forsok < 3 and any(k in str(e) for k in ('429', '503', 'RESOURCE_EXHAUSTED', 'UNAVAILABLE')):
                paus = 15 * (forsok + 1)
                print(f'  upptaget, väntar {paus} s …', file=sys.stderr)
                time.sleep(paus)
                continue
            raise
    ord_ = []
    for kand in svar.candidates or []:
        for del_ in (kand.content.parts if kand.content else []) or []:
            if del_.inline_data and del_.inline_data.data:
                return del_.inline_data.data, del_.inline_data.mime_type, ' '.join(ord_)
            if del_.text:
                ord_.append(del_.text)
    orsak = svar.candidates[0].finish_reason if svar.candidates else svar.prompt_feedback
    raise RuntimeError(f'ingen bild i svaret ({orsak}). {" ".join(ord_)}'.strip())


def mime(p):
    return 'image/jpeg' if p.suffix.lower() in ('.jpg', '.jpeg') else 'image/png'


def spara(data, mimetyp, stam):
    stam.parent.mkdir(parents=True, exist_ok=True)
    for gammal in stam.parent.glob(stam.name + '.*'):
        gammal.unlink()
    fil = stam.with_suffix('.jpg' if 'jpeg' in (mimetyp or '') else '.png')
    fil.write_bytes(data)
    return fil


def befintlig(stam):
    for ext in ('.jpg', '.png'):
        if stam.with_suffix(ext).exists():
            return stam.with_suffix(ext)
    return None

def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--modeller', action='store_true', help='lista bildmodellerna nyckeln kommer åt')
    a = ap.parse_args()
    if not a.modeller:
        ap.print_help()
        return
    c = klient()
    print('\n'.join(bildmodeller(c)))
    print(f'\nbildsnurra.py använder: {valj_modell(c, None)}')


if __name__ == '__main__':
    main()
