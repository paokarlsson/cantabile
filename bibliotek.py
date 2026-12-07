#!/usr/bin/env python3
"""Biblioteket: artist -> album -> låt, en mapp per nivå.

Allt om en sak ligger i dess mapp. Tecknet visar vem som skriver filen:
  ✎  du, för hand
  ⚙  ett skript (namnet står efter)

    bibliotek/
      <artist>/
        artist.json        ✎ namn, språk, albumens ordning
        artist.jpg         ✎ bild på artisten (valfri)
        bildprompter.md    ✎ handskrivna Nano Banana-prompter
        rollista/          ⚙ bildsnurra.py: ark för personerna som återkommer i flera album
        <album>/
          album.json       ✎ titel, del, mapp i drive/, låtarnas ordning (⚙ spotify.py: länk, ordning)
          scener.json      ✎ bildernas look, albumets egna personer och rekvisita, gruppbild
          omslag.jpg       ⚙ spotify.py
          omslag-original.png  omslaget i full storlek, där det finns
          grupp.jpg        ⚙ bildsnurra.py, med sin prompt i grupp.prompt.txt
          rollista/        ⚙ bildsnurra.py: ark för albumets egna personer och rekvisita
          <låt>/
            text.txt       ✎ låttexten, en sjungen rad per rad – rätta här
            lat.json       ✎ titel, ljudfil i drive/, stilrad (⚙ spotify.py: länk, längd)
            scen.json      ✎ vad låtens bild ska visa
            bild.jpg       ⚙ bildsnurra.py: det spelaren visar; prompten i bild.prompt.txt
            tider.json     ⚙ karaoke.py: tider per ord – det spelaren läser
            karaoke/       ⚙ karaoke.py: <id>.lrc .ord.lrc .srt .ass .js
            granskning/    ⚙ karaoke.py, granska.py: rapport.txt, granska.md, forslag.txt
            arbete/        ⚙ karaoke.py, luckor.py: Whispers råresultat (sparas så omkörning går fort)

Mappnamnen är id:n (utan å, ä, ö). Låt-id:n är unika i hela biblioteket,
så skripten tar bara låtens id. Ljudet ligger kvar i drive/; lat.json pekar dit.

    python3 bibliotek.py                    trädet med status per låt
    python3 bibliotek.py --ids [ID …]       id:n (alla, eller kontrollera de givna)
    python3 bibliotek.py ny ALBUM ID --titel "…" --ljud drive/…wav --text fil.txt
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
import unicodedata
from pathlib import Path

RIGG = Path(__file__).resolve().parent
BIBLIOTEK = RIGG / 'bibliotek'
BILDSTILAR = ('foto', 'gouache', 'riso')   # i den ordning en låts bild letas; foto heter bara bild.jpg


def las(p: Path) -> dict:
    return json.loads(p.read_text(encoding='utf-8'))


def skriv(p: Path, data: dict) -> None:
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def slug(s: str) -> str:
    s = unicodedata.normalize('NFKD', s.lower().replace('’', "'"))
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


def spotify_id(lank: str | None) -> str | None:
    """'https://open.spotify.com/track/ID' eller 'spotify:track:ID' -> ID"""
    if not lank:
        return None
    m = re.search(r'(?:track|album)[/:]([A-Za-z0-9]{22})', lank)
    return m[1] if m else None


class Artist:
    def __init__(self, mapp: Path):
        self.mapp = mapp
        self.data = las(mapp / 'artist.json')

    id = property(lambda s: s.mapp.name)
    namn = property(lambda s: s.data['namn'])
    bild = property(lambda s: s.mapp / 'artist.jpg')

    @property
    def album(self) -> list[Album]:
        return [Album(self, self.mapp / a) for a in self.data.get('album', [])]

    def spara(self):
        skriv(self.mapp / 'artist.json', self.data)

    def __repr__(self):
        return f'<Artist {self.id}>'


class Album:
    def __init__(self, artist: Artist, mapp: Path):
        self.artist, self.mapp = artist, mapp
        self.data = las(mapp / 'album.json')

    id = property(lambda s: s.mapp.name)
    titel = property(lambda s: s.data['titel'])
    spotify = property(lambda s: s.data.get('spotify'))
    omslag = property(lambda s: s.mapp / 'omslag.jpg')

    @property
    def latar(self) -> list[Lat]:
        return [Lat(self, self.mapp / l, nr) for nr, l in enumerate(self.data.get('latar', []), 1)]

    def spara(self):
        skriv(self.mapp / 'album.json', self.data)

    def __repr__(self):
        return f'<Album {self.id}>'


class Lat:
    def __init__(self, album: Album, mapp: Path, nr: int):
        self.album, self.mapp, self.nr = album, mapp, nr
        self.data = las(mapp / 'lat.json')

    id = property(lambda s: s.mapp.name)
    titel = property(lambda s: s.data['titel'])
    spotify = property(lambda s: s.data.get('spotify'))
    langd = property(lambda s: s.data.get('langd'))
    stil = property(lambda s: s.data.get('stil', ''))
    ljud = property(lambda s: RIGG / s.data['ljud'])
    text = property(lambda s: s.mapp / 'text.txt')
    tider = property(lambda s: s.mapp / 'tider.json')
    karaoke = property(lambda s: s.mapp / 'karaoke')
    granskning = property(lambda s: s.mapp / 'granskning')
    arbete = property(lambda s: s.mapp / 'arbete')

    @property
    def bild(self) -> Path | None:
        """Låtens bild (bildsnurra.py): bild.jpg i låtens mapp, annars en i någon av de andra stilarna."""
        for stam in ('bild',) + tuple(f'bild-{s}' for s in BILDSTILAR[1:]):
            for ext in ('.jpg', '.png'):
                if (p := self.mapp / (stam + ext)).is_file():
                    return p
        return None

    @property
    def sprak(self) -> str:
        return (self.data.get('sprak') or self.album.data.get('sprak')
                or self.album.artist.data.get('sprak') or 'sv')

    def spara(self):
        skriv(self.mapp / 'lat.json', self.data)

    def __repr__(self):
        return f'<Lat {self.id}>'


def artister() -> list[Artist]:
    if not BIBLIOTEK.is_dir():
        return []
    return [Artist(p) for p in sorted(BIBLIOTEK.iterdir()) if (p / 'artist.json').is_file()]


def alla_latar() -> list[Lat]:
    return [l for ar in artister() for al in ar.album for l in al.latar]


def hitta(lid: str) -> Lat | None:
    return next((l for l in alla_latar() if l.id == lid), None)


def valj(ids) -> list[Lat]:
    """Låtarna med de här id:na (alla om inga anges); avbryter vid okända id."""
    latar = alla_latar()
    if not ids:
        return latar
    finns = {l.id: l for l in latar}
    okanda = [i for i in ids if i not in finns]
    if okanda:
        sys.exit(f'Okända låt-id: {", ".join(okanda)}  (python3 bibliotek.py visar alla)')
    return [finns[i] for i in ids]


def wav_langd(p: Path) -> float | None:
    """Längd för en wav-fil: i sekunder ur RIFF-huvudet (klarar även float- och extensible-wav)."""
    try:
        with p.open("rb") as f:
            if f.read(4) != b"RIFF":
                return None
            f.read(4)
            if f.read(4) != b"WAVE":
                return None
            byterate = None
            while True:
                head = f.read(8)
                if len(head) < 8:
                    return None
                namn, storlek = head[:4], struct.unpack("<I", head[4:])[0]
                if namn == b"fmt ":
                    fmt = f.read(storlek)
                    byterate = struct.unpack("<I", fmt[8:12])[0]
                    if storlek % 2:
                        f.read(1)
                elif namn == b"data":
                    if not byterate:
                        return None
                    # data-storleken kan vara 0/fel i strömmade filer; ta filens storlek då
                    if storlek in (0, 0xFFFFFFFF):
                        storlek = p.stat().st_size - f.tell()
                    return round(storlek / byterate, 2)
                else:
                    f.seek(storlek + (storlek % 2), 1)
    except OSError:
        return None


# ------------------------------------------------------------------ kommandon

def visa():
    for ar in artister():
        print(f'{ar.namn}  ({ar.mapp.relative_to(RIGG)})')
        for al in ar.album:
            sp = 'spotify' if al.spotify else 'ej på spotify'
            print(f'  {al.titel}  [{al.id}, {sp}, {len(al.data.get("latar", []))} låtar]')
            for l in al.latar:
                status = [s for s, ok in (('tider', l.tider.exists()), ('spotify', bool(l.spotify)),
                                          ('bild', l.bild is not None),
                                          ('förslag', (l.granskning / 'forslag.txt').exists())) if ok]
                saknas = '' if l.ljud.exists() else '  LJUDFILEN SAKNAS'
                print(f'    {l.nr:2}. {l.titel:<36} {l.id:<34} {", ".join(status)}{saknas}')


def ny(album_id, lid, titel, ljud, text):
    al = next((a for ar in artister() for a in ar.album if a.id == album_id), None)
    if not al:
        sys.exit(f'Okänt album: {album_id}')
    lid = lid or slug(titel)
    if hitta(lid):
        sys.exit(f'Det finns redan en låt med id {lid}')
    ljud = Path(ljud).resolve()
    if not ljud.is_relative_to(RIGG) or not ljud.is_file():
        sys.exit(f'Ljudfilen måste finnas i riggens mapp (t.ex. drive/): {ljud}')
    mapp = al.mapp / lid
    mapp.mkdir()
    skriv(mapp / 'lat.json', {'titel': titel, 'langd': wav_langd(ljud),
                              'ljud': ljud.relative_to(RIGG).as_posix()})
    shutil.copyfile(text, mapp / 'text.txt')
    al.data.setdefault('latar', []).append(lid)
    al.spara()
    print(f'{mapp.relative_to(RIGG)} skapad. Kör ./kor-alla.sh {lid}')


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'ny':
        p = argparse.ArgumentParser(prog='bibliotek.py ny', description='Lägg till en låt i ett album.')
        p.add_argument('album'); p.add_argument('id', nargs='?')
        p.add_argument('--titel', required=True); p.add_argument('--ljud', required=True)
        p.add_argument('--text', required=True)
        a = p.parse_args(sys.argv[2:])
        return ny(a.album, a.id, a.titel, a.ljud, a.text)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--ids', nargs='*', metavar='ID', help='skriv låt-id:n, ett per rad')
    a = p.parse_args()
    if a.ids is not None:
        print('\n'.join(l.id for l in valj(a.ids)))
    else:
        visa()


if __name__ == '__main__':
    main()
