#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["cairosvg>=2.7"]
# ///
"""Bildmaterial till Lontano: videobakgrunder (1920×1080) för artisten och albumen.

    uv run ~/karaoke-rigg/bild.py

Låtarna har inga egna bakgrunder; spelaren använder albumets omslag.

Nivåerna:
  Artist  – Lontano betyder "långt bort". Allt är en horisont: en skiva
            (sol, måne, lampa) ovanför, och linjer som krymper bort mot en
            flyktpunkt. Under textraden blir marken mörk och lugn, så att
            karaoketexten alltid går att läsa.
  Album   – egen palett och ett eget motiv på horisonten:
              Andata               vägen: kantlinjer och mittstreck
              Alba & Luca          havet och två skivor, en per röst
              Pop per ogni momento ljus i perspektiv och strålkastare

Ut, bakgrund.svg och .png i bibliotekets mappar:
  <artist>/                  bara artistens grammatik
  <artist>/<album>/          albumets motiv
"""
import math
import random
import sys
from pathlib import Path

import cairosvg

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bibliotek  # noqa: E402

RIGG = Path(__file__).resolve().parent
W, H = 1920, 1080
TEXTZON = 0.74  # under denna höjd (andel av H) ligger karaoketexten (ASS: nederkant, MarginV 80/720)

# ---------------------------------------------------------------- färg

def hx(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    a, b = hx(a), hx(b)
    return '#%02x%02x%02x' % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


VARM, KALL = '#ffb060', '#6fa8d8'

# Paletter per albumfamilj och tid på dygnet.
# top/hor = himlen uppe/vid horisonten, sky = skivan, far/near = marken
# långt bort/nära, ln = linjer, ac = accent (andra skivan, lampor).
PALETT = {
    'vag': {
        'morgon': dict(top='#71859c', hor='#efc8a2', sky='#f8dcaa', far='#77746d', near='#1d1e22', ln='#f1e7d6', ac='#f0b45a'),
        'dag':    dict(top='#8ea5b4', hor='#ecdcbc', sky='#f6c76b', far='#8a8579', near='#232220', ln='#f2eadb', ac='#f2b04e'),
        'kvall':  dict(top='#454a68', hor='#e2956a', sky='#f3b15a', far='#5d4c47', near='#18161a', ln='#f2d7b2', ac='#f3a24e'),
        'natt':   dict(top='#0c111c', hor='#283044', sky='#dcdccc', far='#22252c', near='#09090c', ln='#f0b54a', ac='#f0b54a'),
    },
    'hav': {
        'morgon': dict(top='#6a7ba3', hor='#f4c4aa', sky='#f2a06e', far='#8d8fb2', near='#161c34', ln='#fde6d6', ac='#fbe6d2'),
        'dag':    dict(top='#7ea3c2', hor='#f3e0c9', sky='#f5b37a', far='#7d9bb5', near='#14253a', ln='#f8efe4', ac='#fdf0dc'),
        'kvall':  dict(top='#3c3761', hor='#e59a88', sky='#ef8e64', far='#6c5d84', near='#120f24', ln='#f6d0c0', ac='#f8dccb'),
        'natt':   dict(top='#0b0f22', hor='#262c50', sky='#e6c79c', far='#232948', near='#070915', ln='#c8d2f0', ac='#dde3f2'),
    },
    'ljus': {
        'morgon': dict(top='#5f6c9a', hor='#f0b8a8', sky='#f7c99a', far='#4a3f63', near='#120f1e', ln='#ffe1c4', ac='#ffd28a'),
        'dag':    dict(top='#6f8fb8', hor='#f2d6c0', sky='#ffd896', far='#4d5270', near='#13131f', ln='#fff0d8', ac='#ffd28a'),
        'kvall':  dict(top='#2c2050', hor='#e0687a', sky='#ffb070', far='#3a2340', near='#0e0914', ln='#ffd9a8', ac='#ffc46a'),
        'natt':   dict(top='#070a1c', hor='#1b2c55', sky='#9fe3e0', far='#141a38', near='#05060e', ln='#c9f2ff', ac='#7fd6ff'),
    },
}

ALBUM = {  # album-id i biblioteket -> motiv
    'andata':                  dict(familj='vag',  tid='dag',   slug='andata'),
    'alba-e-luca':             dict(familj='hav',  tid='morgon', slug='alba-e-luca'),
    'pop-per-ogni-momento-1':  dict(familj='ljus', tid='kvall', slug='pop-per-ogni-momento-1'),
    'pop-per-ogni-momento-2':  dict(familj='ljus', tid='natt',  slug='pop-per-ogni-momento-2'),
}

NEUTRAL = dict(varme=0.0, fart=0.0, gles=0.0, dis=0.0, spanning=0.0, nara=0.0, man=True, kvinna=True)

# ---------------------------------------------------------------- ritverktyg

class Bild:
    def __init__(self, pal):
        self.pal = pal
        self.defs, self.lager = [], []
        self.n = 0

    def id(self):
        self.n += 1
        return f'g{self.n}'

    def lin_grad(self, stopp, x1=0, y1=0, x2=0, y2=1):
        i = self.id()
        s = ''.join(f'<stop offset="{o:.3f}" stop-color="{c}" stop-opacity="{a:.3f}"/>' for o, c, a in stopp)
        self.defs.append(f'<linearGradient id="{i}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{s}</linearGradient>')
        return f'url(#{i})'

    def rad_grad(self, stopp):
        i = self.id()
        s = ''.join(f'<stop offset="{o:.3f}" stop-color="{c}" stop-opacity="{a:.3f}"/>' for o, c, a in stopp)
        self.defs.append(f'<radialGradient id="{i}">{s}</radialGradient>')
        return f'url(#{i})'

    def add(self, s):
        self.lager.append(s)

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
                f'<defs>{"".join(self.defs)}</defs>{"".join(self.lager)}</svg>')


def ljushet(c):
    r, g, b = hx(c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ton(c, nyans, t):
    """Byt nyans mot `nyans` med andelen t, men behåll ljusheten."""
    m = mix(c, nyans, t)
    k = ljushet(c) / max(1, ljushet(m))
    return '#%02x%02x%02x' % tuple(min(255, round(v * k)) for v in hx(m))


def toning(pal, p):
    """Värme drar nyansen mot bärnsten eller blått; dis drar mot horisonten."""
    ut = {}
    for k, c in pal.items():
        if p['varme'] > 0:
            c = ton(c, VARM, 0.22 * p['varme'])
        elif p['varme'] < 0:
            c = ton(c, KALL, 0.3 * -p['varme'])
        if k not in ('near',):
            c = mix(c, pal['hor'], 0.22 * p['dis'])
        ut[k] = c
    return ut


def textfade(y):
    """Synlighet för ett motiv på höjden y: fullt ovan textzonen, borta under."""
    a, b = H * (TEXTZON - 0.10), H * (TEXTZON + 0.04)
    if y <= a:
        return 1.0
    if y >= b:
        return 0.0
    return 1 - (y - a) / (b - a)


# ---------------------------------------------------------------- artistens grammatik

def grund(b, p, hy, skiva=True, skiva_x=None, skiva_r=None):
    """Himmel, horisont, mark, skiva och skymningen under texten."""
    pal = b.pal
    b.add(f'<rect width="{W}" height="{hy:.1f}" fill="{b.lin_grad([(0, pal["top"], 1), (1, pal["hor"], 1)])}"/>')
    b.add(f'<rect y="{hy:.1f}" width="{W}" height="{H - hy:.1f}" '
          f'fill="{b.lin_grad([(0, pal["far"], 1), (1, pal["near"], 1)])}"/>')
    # dis: svaga band i himlen, som ett blekt foto
    if p['dis'] > 0.05:
        for i in range(14):
            y = hy * i / 14
            b.add(f'<rect y="{y:.1f}" width="{W}" height="{hy / 28:.1f}" fill="{pal["hor"]}" '
                  f'opacity="{0.05 * p["dis"]:.3f}"/>')
    if skiva:
        rng = p['rng']
        r = skiva_r or H * (0.085 if p['tid'] != 'natt' else 0.055)
        sx = skiva_x if skiva_x is not None else W * rng.uniform(0.22, 0.78)
        hojd = {'morgon': 0.25, 'dag': 0.62, 'kvall': 0.18, 'natt': 0.55}[p['tid']]
        sy = hy - r * 0.2 - (hy - r * 1.6) * hojd
        halo(b, sx, sy, r, pal['sky'])
    b.add(f'<line x1="0" y1="{hy:.1f}" x2="{W}" y2="{hy:.1f}" stroke="{pal["ln"]}" stroke-width="1.5" opacity="0.55"/>')


def halo(b, x, y, r, c, styrka=1.0):
    g = b.rad_grad([(0, c, 0.42 * styrka), (0.35, c, 0.16 * styrka), (1, c, 0)])
    b.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * 4.2:.1f}" fill="{g}"/>')
    b.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{c}" opacity="{0.95 * styrka:.3f}"/>')


def skymning(b):
    """Mörkret som karaoketexten står på."""
    g = b.lin_grad([(0, b.pal['near'], 0), (0.55, b.pal['near'], 0.7), (1, b.pal['near'], 0.92)])
    y0 = H * (TEXTZON - 0.12)
    b.add(f'<rect y="{y0:.1f}" width="{W}" height="{H - y0:.1f}" fill="{g}"/>')


def djup(hy, z):
    """Perspektiv: höjden för markpunkten på djupet z (z=1 är bildens nederkant)."""
    return hy + (H - hy) / z


def markrader(b, p, hy, n, op=0.35):
    """Horisontella linjer på marken, tätare mot horisonten (artistens grammatik)."""
    for i in range(1, n + 1):
        z = 1 + i * i * 0.35
        y = djup(hy, z)
        a = op * textfade(y) * (0.4 + 0.6 * min(1, 3 / z))
        if a > 0.01:
            b.add(f'<line x1="0" y1="{y:.1f}" x2="{W}" y2="{y:.1f}" stroke="{b.pal["ln"]}" '
                  f'stroke-width="{max(0.6, 2.2 / math.sqrt(z)):.2f}" opacity="{a:.3f}"/>')


# ---------------------------------------------------------------- albumens motiv

def vag(b, p, hy):
    """Andata: vägen mot horisonten, mittstreck i perspektiv."""
    rng, pal = p['rng'], b.pal
    vx = W * (0.5 + rng.uniform(-0.2, 0.2))
    bredd = W * 1.5
    forskj = rng.uniform(-0.35, 0.35) * W
    # vägbanan
    bx0, bx1 = vx + forskj - bredd / 2, vx + forskj + bredd / 2
    asfalt = b.lin_grad([(0, mix(pal['far'], pal['near'], 0.25), 1), (1, pal['near'], 1)])
    b.add(f'<polygon points="{vx:.1f},{hy:.1f} {bx1:.1f},{H} {bx0:.1f},{H}" fill="{asfalt}"/>')
    # kantlinjer: tonar bort under texten
    for bx in (bx0, bx1):
        for s in range(12):
            t0, t1 = s / 12, (s + 1) / 12
            y0, y1 = hy + (H - hy) * t0, hy + (H - hy) * t1
            a = 0.7 * textfade((y0 + y1) / 2)
            if a > 0.01:
                b.add(f'<line x1="{vx + (bx - vx) * t0:.1f}" y1="{y0:.1f}" x2="{vx + (bx - vx) * t1:.1f}" '
                      f'y2="{y1:.1f}" stroke="{pal["ln"]}" stroke-width="{1 + 3 * t1:.2f}" opacity="{a:.3f}"/>')
    # mittstreck: snabbare låt, tätare streck; spänning, hackiga streck
    period = 1.6 - 0.9 * (p['fart'] + 1) / 2
    z = 1.0
    i = 0
    mx = vx + forskj  # mittlinjens fot
    while True:
        za, zb = z, z + period * 0.45 * z
        z += period * z
        i += 1
        ya, yb = djup(hy, zb), djup(hy, za)
        if ya - hy < 1.2 or i > 80:
            break
        if p['spanning'] > 0 and rng.random() < 0.45 * p['spanning']:
            continue
        a = textfade(yb)
        if a <= 0.01:
            continue
        ta, tb = (ya - hy) / (H - hy), (yb - hy) / (H - hy)
        xa, xb = vx + (mx - vx) * ta, vx + (mx - vx) * tb
        bw = 3 + 26 * tb
        pts = f'{xa - bw * ta / tb / 2:.1f},{ya:.1f} {xa + bw * ta / tb / 2:.1f},{ya:.1f} {xb + bw / 2:.1f},{yb:.1f} {xb - bw / 2:.1f},{yb:.1f}'
        b.add(f'<polygon points="{pts}" fill="{pal["ac"] if p["tid"] == "natt" else pal["ln"]}" opacity="{0.85 * a:.3f}"/>')
    # natt: lyktor längs horisonten
    if p['tid'] == 'natt':
        for _ in range(int(14 * (1 - 0.6 * p['gles']))):
            x = rng.uniform(0, W)
            halo(b, x, hy - rng.uniform(2, 14), rng.uniform(1.5, 3.2), pal['ac'], 0.8)


def hav(b, p, hy):
    """Alba & Luca: havet, och två skivor som speglar sig – en per röst."""
    rng, pal = p['rng'], b.pal
    # vågor: korta streck i perspektiv
    rader = int(26 * (1 - 0.5 * p['gles']))
    for i in range(1, rader + 1):
        z = 1 + (i ** 1.7) * 0.18
        y = djup(hy, z)
        a = 0.38 * textfade(y)
        if a <= 0.01:
            continue
        lang = 140 / z + 6
        x = rng.uniform(-lang, 0)
        while x < W:
            l = lang * rng.uniform(0.4, 1.4)
            if rng.random() > 0.35 + 0.3 * p['gles']:
                b.add(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x + l:.1f}" y2="{y:.1f}" stroke="{pal["ln"]}" '
                      f'stroke-width="{max(0.7, 2.4 / math.sqrt(z)):.2f}" opacity="{a * rng.uniform(0.4, 1):.3f}"/>')
            x += l * rng.uniform(1.6, 3.2)
    # två skivor: avståndet följer hur nära rösterna sjunger
    mitt = W * (0.5 + rng.uniform(-0.12, 0.12))
    r = H * 0.075
    avst = r * (2.6 - 1.9 * (p['nara'] + 1) / 2)
    hojd = {'morgon': 0.28, 'dag': 0.6, 'kvall': 0.2, 'natt': 0.5}[p['tid']]
    sy = hy - r * 0.2 - (hy - r * 1.6) * hojd
    skivor = []
    if p['man']:
        skivor.append((mitt - avst / 2 if p['kvinna'] else mitt, pal['sky']))
    if p['kvinna']:
        skivor.append((mitt + avst / 2 if p['man'] else mitt, pal['ac']))
    for sx, c in skivor:
        halo(b, sx, sy, r, c, 0.85)
    # spegling: en kolumn glitter under varje skiva
    for sx, c in skivor:
        for i in range(1, 60):
            z = 1 + i * i * 0.012
            y = djup(hy, z)
            if y > H:
                continue
            a = 0.75 * textfade(y) * (1 - 0.4 * p['gles'])
            if a <= 0.01:
                continue
            bredd = r * (1.4 + 2.2 / z) * rng.uniform(0.3, 1.0)
            dx = rng.uniform(-0.2, 0.2) * r
            b.add(f'<line x1="{sx + dx - bredd / 2:.1f}" y1="{y:.1f}" x2="{sx + dx + bredd / 2:.1f}" y2="{y:.1f}" '
                  f'stroke="{c}" stroke-width="{max(1, 3 / math.sqrt(z)):.2f}" opacity="{a * rng.uniform(0.4, 1):.3f}"/>')


def ljus(b, p, hy):
    """Pop per ogni momento: strålkastare över horisonten, ljuspunkter i perspektiv."""
    rng, pal = p['rng'], b.pal
    vx = W * (0.5 + rng.uniform(-0.15, 0.15))
    # strålkastare: fler och starkare ju större låten är
    n = max(2, int(3 + 6 * (p['fart'] + 1) / 2 - 3 * p['gles']))
    for k in range(n):
        bas = vx + (k - (n - 1) / 2) * W * 0.07 + rng.uniform(-30, 30)
        vinkel = math.radians(rng.uniform(-38, 38))
        l = hy * rng.uniform(1.1, 1.6)
        sp = math.radians(rng.uniform(2.5, 5.5))
        x1, y1 = bas + l * math.sin(vinkel - sp), hy - l * math.cos(vinkel - sp)
        x2, y2 = bas + l * math.sin(vinkel + sp), hy - l * math.cos(vinkel + sp)
        g = b.lin_grad([(0, pal['ac'], 0.32 * (1 - 0.3 * p['dis'])), (1, pal['ac'], 0)],
                       x1=0, y1=1, x2=0, y2=0)
        b.add(f'<polygon points="{bas:.1f},{hy:.1f} {x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" fill="{g}"/>')
    # ljuskällan: en halv skiva som sjunker i horisonten
    halo(b, vx, hy, H * 0.07, pal['sky'], 0.9)
    b.add(f'<rect y="{hy:.1f}" width="{W}" height="{H - hy:.1f}" '
          f'fill="{b.lin_grad([(0, pal["far"], 1), (1, pal["near"], 1)])}"/>')
    # ljuspunkter: rader på marken, kolumner mot flyktpunkten
    rader = int(16 * (1 - 0.55 * p['gles']))
    kol = int(40 * (1 - 0.5 * p['gles']))
    for i in range(1, rader + 1):
        z = 1 + (i ** 1.6) * 0.22
        y = djup(hy, z)
        a = textfade(y)
        if a <= 0.01:
            continue
        for j in range(-kol, kol + 1):
            if rng.random() > 0.55 + 0.35 * (p['fart'] + 1) / 2 - 0.3 * p['gles']:
                continue
            x = vx + (j + rng.uniform(-0.4, 0.4)) * 64 / z
            if not -10 < x < W + 10:
                continue
            rr = max(1.1, 7 / z) * rng.uniform(0.6, 1.3)
            c = pal['ln'] if rng.random() > 0.25 else pal['ac']
            b.add(f'<circle cx="{x:.1f}" cy="{y + rng.uniform(-2, 2) / z:.1f}" r="{rr:.2f}" fill="{c}" '
                  f'opacity="{a * rng.uniform(0.35, 1):.3f}"/>')
    b.add(f'<line x1="0" y1="{hy:.1f}" x2="{W}" y2="{hy:.1f}" stroke="{pal["ln"]}" stroke-width="1.5" opacity="0.5"/>')


MOTIV = {'vag': vag, 'hav': hav, 'ljus': ljus}

# ---------------------------------------------------------------- bilderna

def rita(familj, p, motiv=True):
    b = Bild(toning(PALETT[familj][p['tid']], p))
    hy = H * (0.47 + p['rng'].uniform(-0.03, 0.03))
    grund(b, p, hy, skiva=(familj == 'vag' or not motiv))
    if motiv:
        MOTIV[familj](b, p, hy)
    else:
        markrader(b, p, hy, 16, op=0.6)
    skymning(b)
    return b.svg()


def spara(svg, stam):
    stam.parent.mkdir(parents=True, exist_ok=True)
    stam.with_suffix('.svg').write_text(svg, encoding='utf-8')
    cairosvg.svg2png(bytestring=svg.encode(), write_to=str(stam.with_suffix('.png')))


def main():
    for ar in bibliotek.artister():
        spara(rita('vag', dict(NEUTRAL, tid='kvall', rng=random.Random(1)), motiv=False), ar.mapp / 'bakgrund')
        print(ar.id)
        for alb in ar.album:
            al = ALBUM.get(alb.id)
            if not al:
                print(f'{alb.id}: inget motiv i ALBUM, hoppar över', file=sys.stderr)
                continue
            p = dict(NEUTRAL, tid=al['tid'], rng=random.Random(al['slug']))
            spara(rita(al['familj'], p), alb.mapp / 'bakgrund')
            print(f'  {alb.id}')


if __name__ == '__main__':
    main()
