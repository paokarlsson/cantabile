#!/usr/bin/env python3
"""Karaokespelaren: karaoke i webbläsaren för låtarna i biblioteket.

    python3 spelare.py            # http://127.0.0.1:8765
    python3 spelare.py --port 9000
    python3 spelare.py --bygg _site --bas /cantabile/   # statisk sajt, t.ex. för GitHub Pages

Ljudet är låtarnas egna mp3-filer: `bibliotek.py ladda-upp` gör dem och
lägger dem i R2, där appens server (apps-backend) lämnar ut dem. Spelaren
visar bara låtar som har en mp3 och tider. Lokalt spelas filerna i ut/mp3/
när de finns (/ljud/<namn>), annars hämtas de från servern.

Servern lämnar bara ut bibliotek/ (tider, omslag, bilder), ut/mp3/ och
spelarens egna filer, aldrig ljudet i drive/. Lokalt byggs inget; kör om
kor-alla.sh och ladda om sidan så syns de nya tiderna.

Alla sökvägar är relativa (bibliotek.json, bibliotek/…), så samma sida
fungerar både här och under en undermapp som användare.github.io/cantabile/.

Varje låt har en egen adress, /<artist>/<låt>?vy=puls&t=1:23, som spelaren
själv håller i (history.pushState). Någon fil finns inte där, så servern
svarar med spelaren och en <base href> till sajtens rot, så att de relativa
sökvägarna pekar rätt. Här gör servern det; på GitHub Pages gör 404.html det
(--bas talar om var sajten ligger).
--bygg skriver ut spelaren, en färdig bibliotek.json och bara de filer den
pekar på (tider, omslag, låtbilder) – inga texter, inget arbete, inget ljud;
ljudet hämtas från servern.
"""

import argparse
import json
import mimetypes
import re
import shutil
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import bibliotek

RIGG = bibliotek.RIGG
WEBB = RIGG / "spelare"
BIBLIOTEK = bibliotek.BIBLIOTEK
MP3_MAPP = bibliotek.MP3_MAPP
MP3_NAMN = re.compile(r"[a-z0-9-]+-[0-9a-f]{8}\.mp3")


def fil_url(p: Path) -> str | None:
    """Relativ adress till en fil i biblioteket (bibliotek/…), eller None."""
    return quote(p.relative_to(RIGG).as_posix()) if p.exists() else None


def spotify_lank(lank: str | None, typ: str) -> str | None:
    """En vanlig länk till låten eller albumet på Spotify (bara en länk; ljudet är vårt eget)."""
    sid = bibliotek.spotify_id(lank)
    return f"https://open.spotify.com/{typ}/{sid}" if sid else None


def lokal_mp3(l) -> str | None:
    """Låtens mp3 i ut/mp3/: den i lat.json om den finns där, annars den senast
    gjorda (ladda-upp --bara-lokalt), så att en låt går att prova före uppladdningen."""
    if l.mp3 and (MP3_MAPP / l.mp3).is_file():
        return l.mp3
    filer = sorted(MP3_MAPP.glob(f"{l.id}-????????.mp3"), key=lambda p: p.stat().st_mtime)
    return filer[-1].name if filer else None


def med_bas(html: str, bas: str) -> str:
    """index.html med <base href=bas>, för adresser som inte är filer (låtarnas)."""
    return html.replace("<head>", f'<head>\n<base href="{bas}">', 1)


def katalog(lokal: bool = False) -> dict:
    """Det spelaren behöver: artister -> album -> låtar som har en mp3 och tider.
    Med lokal=True (servern här) räknas också mp3-filer i ut/mp3/, och de som
    finns där märks "lokal", så att spelaren tar dem i stället för serverns."""
    artister = []
    for ar in bibliotek.artister():
        album = []
        for al in ar.album:
            latar = []
            for l in al.latar:
                hos_oss = lokal_mp3(l) if lokal else None
                mp3 = l.mp3 or hos_oss
                if not mp3 or not l.tider.exists():
                    continue
                latar.append({
                    "id": l.id,
                    "nr": l.nr,
                    "titel": l.titel,
                    "mp3": mp3,
                    **({"lokal": True} if hos_oss == mp3 else {}),
                    "spotify": spotify_lank(l.spotify, "track"),
                    "langd": l.langd,
                    "tider": fil_url(l.tider),
                    "bild": fil_url(b) if (b := l.bild) else None,
                })
            if latar:
                album.append({
                    "id": al.id,
                    "titel": al.titel,
                    "del": al.data.get("del"),
                    "spotify": spotify_lank(al.spotify, "album"),
                    "omslag": fil_url(al.omslag),
                    "latar": latar,
                })
        if album:
            artister.append({"id": ar.id, "namn": ar.namn, "bild": fil_url(ar.bild), "album": album})
    return {"artister": artister}


class Hanterare(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if "--tyst" not in sys.argv:
            super().log_message(fmt, *args)

    def do_GET(self):
        self._svara(huvud=False)

    def do_HEAD(self):
        self._svara(huvud=True)

    def _svara(self, huvud: bool):
        vag = unquote(urlsplit(self.path).path)
        if vag == "/bibliotek.json":
            kropp = json.dumps(katalog(lokal=True), ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(kropp)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not huvud:
                self.wfile.write(kropp)
            return
        if vag.startswith("/ljud/"):
            # mp3-filerna från ladda-upp, så att spelaren går att prova utan nät
            namn = vag[len("/ljud/"):]
            if not MP3_NAMN.fullmatch(namn) or not (MP3_MAPP / namn).is_file():
                return self.send_error(404)
            return self._skicka_fil(MP3_MAPP / namn, huvud)
        if vag.startswith("/bibliotek/"):
            p = (RIGG / vag.lstrip("/")).resolve()
            if not p.is_relative_to(BIBLIOTEK):
                return self.send_error(403)
        else:
            p = (WEBB / (vag.lstrip("/") or "index.html")).resolve()
            if not p.is_relative_to(WEBB):
                return self.send_error(403)
        if p.is_dir():
            p = p / "index.html"
        if not p.is_file():
            if "." in vag.rsplit("/", 1)[-1]:
                return self.send_error(404)
            # en låts adress, /<artist>/<låt>: spelaren, som läser låten ur adressen
            kropp = med_bas((WEBB / "index.html").read_text(encoding="utf-8"), "/").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(kropp)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not huvud:
                self.wfile.write(kropp)
            return
        self._skicka_fil(p, huvud)

    def _skicka_fil(self, p: Path, huvud: bool):
        """Skickar filen, med stöd för Range så att ljudet går att spola i."""
        storlek = p.stat().st_size
        typ = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if typ.startswith("text/") or typ in ("application/javascript", "application/json"):
            typ += "; charset=utf-8"
        start, slut, status = 0, storlek - 1, 200
        if m := re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "")):
            if m[1]:
                start = int(m[1])
                slut = int(m[2]) if m[2] else storlek - 1
            elif m[2]:
                start = max(0, storlek - int(m[2]))
            slut = min(slut, storlek - 1)
            if start > slut:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{storlek}")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(slut - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{slut}/{storlek}")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if huvud:
            return
        try:
            with p.open("rb") as f:
                f.seek(start)
                kvar = slut - start + 1
                while kvar > 0:
                    bit = f.read(min(1 << 16, kvar))
                    if not bit:
                        break
                    self.wfile.write(bit)
                    kvar -= len(bit)
        except (BrokenPipeError, ConnectionResetError):
            pass  # webbläsaren avbröt (vanligt när man spolar)


def bygg(ut: Path, bas: str = "/"):
    """Skriver spelaren som statisk sajt i ut/. bas är sajtens sökväg på
    servern (/cantabile/ på GitHub Pages), för 404.html."""
    if ut.exists():
        if any(ut.iterdir()) and not (ut / "bibliotek.json").exists():
            sys.exit(f"{ut} finns och ser inte ut som en byggd sajt; välj en annan mapp")
        shutil.rmtree(ut)
    ut.mkdir(parents=True)
    for f in WEBB.iterdir():
        if f.is_file():
            shutil.copy2(f, ut / f.name)
    # GitHub Pages svarar med 404.html där det inte finns någon fil, alltså på
    # låtarnas adresser; den är spelaren, med <base> så att allt hittas.
    html = (WEBB / "index.html").read_text(encoding="utf-8")
    (ut / "404.html").write_text(med_bas(html, bas), encoding="utf-8")
    kat = katalog()
    (ut / "bibliotek.json").write_text(json.dumps(kat, ensure_ascii=False), encoding="utf-8")
    (ut / ".nojekyll").touch()  # GitHub Pages: servera filerna som de är

    def adresser(x):
        if isinstance(x, dict):
            for v in x.values():
                yield from adresser(v)
        elif isinstance(x, list):
            for v in x:
                yield from adresser(v)
        elif isinstance(x, str) and x.startswith("bibliotek/"):
            yield x

    antal, storlek = 0, 0
    for adress in sorted(set(adresser(kat))):
        kalla = RIGG / unquote(adress)
        mal = ut / unquote(adress)
        mal.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kalla, mal)
        antal += 1
        storlek += kalla.stat().st_size
    latar = sum(len(al["latar"]) for ar in kat["artister"] for al in ar["album"])
    print(f"Byggt i {ut}: {latar} låtar, {antal} filer ({storlek / 1e6:.0f} MB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bygg", type=Path, metavar="MAPP", help="skriv en statisk sajt hit i stället för att starta servern")
    ap.add_argument("--bas", default="/", metavar="SÖKVÄG",
                    help="med --bygg: var sajten ligger på servern, t.ex. /cantabile/ (standard /)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 för att nå spelaren från andra enheter")
    ap.add_argument("--tyst", action="store_true", help="logga inte varje förfrågan")
    a = ap.parse_args()
    if a.bygg:
        bas = "/" + a.bas.strip("/") + "/" if a.bas.strip("/") else "/"
        return bygg(a.bygg.resolve(), bas)
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/plain", ".md")  # visa granska.md i webbläsaren
    srv = ThreadingHTTPServer((a.host, a.port), Hanterare)
    srv.daemon_threads = True
    print(f"Karaokespelaren: http://127.0.0.1:{a.port}/  (Ctrl+C avslutar)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
