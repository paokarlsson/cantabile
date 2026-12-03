#!/usr/bin/env python3
"""Kopplar ett album i biblioteket till sitt album på Spotify.

    python3 spotify.py https://open.spotify.com/album/7kONvCcvvOzVFlgfCXZJQ9

Hämtar albumets spårlista och omslag från Spotifys inbäddningssida (ingen
inloggning behövs) och parar ihop spåren med bibliotekets låtar på titel
och längd. Sedan skrivs:
  album.json   spotifylänken, och låtarnas ordning som på Spotify
  lat.json     spotifylänken och längden för varje låt
  omslag.jpg   omslaget i albumets mapp
Det går också att klistra in hela <iframe>-koden från Spotify. Kör gärna om:
det skriver bara över samma uppgifter.
"""
import json
import re
import sys
import unicodedata
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bibliotek  # noqa: E402


def norm(s: str) -> str:
    s = re.sub(r"\([^)]*\)|\[[^]]*\]", "", s)  # "(Remix)" m.m.
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s)


def hamta(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=20).read()


def hamta_album(album_id: str) -> dict:
    html = hamta(f"https://open.spotify.com/embed/album/{album_id}").decode("utf-8")
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        sys.exit("Hittade ingen spårlista på Spotifys sida (har sidan ändrats?).")
    return json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    m = re.search(r"album[/:]([A-Za-z0-9]{22})", sys.argv[1])
    if not m:
        sys.exit("Ge en albumlänk, t.ex. https://open.spotify.com/album/…")
    sp = hamta_album(m[1])
    spar = sp.get("trackList", [])
    print(f"{sp.get('name')} – {sp.get('subtitle')}: {len(spar)} spår")

    # para ihop på titel; finns titeln flera gånger vinner närmast längd
    latar = bibliotek.alla_latar()
    par = []
    for s in spar:
        kand = [l for l in latar if norm(l.titel) == norm(s["title"])]
        kand.sort(key=lambda l: abs((l.langd or 0) - s["duration"] / 1000))
        par.append((s, kand[0] if kand else None))
    traffar = [l for _, l in par if l]
    if not traffar:
        sys.exit("Inget spår matchade någon låt i biblioteket.")
    album = Counter(l.album.id for l in traffar).most_common(1)[0][0]
    alb = next(l.album for l in traffar if l.album.id == album)
    print(f"-> {alb.mapp.relative_to(bibliotek.RIGG)}")

    ordning, saknas = [], []
    for s, lat in par:
        if not lat or lat.album.id != alb.id:
            saknas.append(s["title"])
            continue
        langd = s["duration"] / 1000
        diff = f"{langd - lat.langd:+.2f} s" if lat.langd else "ny"
        varning = "  <- längden skiljer, kolla synken" if lat.langd and abs(langd - lat.langd) > 1 else ""
        print(f"  {len(ordning) + 1:2}. {s['title']:<32} -> {lat.id:<28} ({diff}){varning}")
        lat.data["spotify"] = f"https://open.spotify.com/track/{s['uri'].rsplit(':', 1)[-1]}"
        lat.data["langd"] = langd
        lat.spara()
        ordning.append(lat.id)

    # albumets ordning som på Spotify; låtar som inte finns där sist
    resten = [l for l in alb.data["latar"] if l not in ordning]
    alb.data["spotify"] = f"https://open.spotify.com/album/{sp['id']}"
    alb.data["latar"] = ordning + resten
    alb.spara()

    bilder = (sp.get("visualIdentity") or {}).get("image") or []
    if bilder:
        storst = max(bilder, key=lambda b: b.get("maxWidth") or 0)
        alb.omslag.write_bytes(hamta(storst["url"]))
        print(f"  omslag -> {alb.omslag.relative_to(bibliotek.RIGG)}")

    print(f"{len(ordning)} kopplade.")
    if saknas:
        print("Hittade ingen låt i albumet för:", ", ".join(saknas))
    if resten:
        print("Finns inte på Spotify-albumet (ligger sist):", ", ".join(resten))


if __name__ == "__main__":
    main()
