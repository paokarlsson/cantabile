#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["faster-whisper>=1.1"]
# ///
"""Karaokeriggen: ljudfil + låttext -> karaokefiler med tider per ord.

    uv run ~/karaoke-rigg/karaoke.py ID                     en låt i biblioteket
    uv run ~/karaoke-rigg/karaoke.py LÅT.mp3 TEXT.txt --titel "Låtens namn"   en lös fil

Whisper lyssnar på låten och ger tider för de ord den hör. Sedan paras
Whisper-orden ihop med den rätta texten (en luddig ordjämförelse, så att
"gatlikten" ändå hittar "gatlyktan"). Ord som Whisper missade får tider
utslagna mellan de närmaste säkra orden. Det är texten som syns, och
Whisper ger bara tiderna.

Ut, i låtens mapp i biblioteket (bibliotek/<artist>/<album>/<id>/), eller
./<id>/ för en lös fil:
  tider.json               tider per ord som data (det spelaren läser)
  karaoke/<id>.lrc         radvis LRC, som de flesta spelare läser
  karaoke/<id>.ord.lrc     ordvis LRC (enhanced LRC, <mm:ss.xx> före varje ord)
  karaoke/<id>.srt         undertexter, en rad per textrad
  karaoke/<id>.ass         karaokeundertexter med färgsvep (\\kf), för VLC/mpv
  karaoke/<id>.js          datamodulen till sing-appen (js/data/)
  granskning/rapport.txt   vilka rader som bör kollas
  arbete/whisper-*.json    Whispers egna resultat, så att körningen kan göras
                           om snabbt när texten rättats

Med --lagg-in läggs låten också in i sing-appen (standard ~/sing): ljudet i audio/, modulen i
js/data/ och en rad i låtlistan js/data/karaoke.js.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path.home() / 'sing'      # sing-appen som --lagg-in lägger in låten i
MATCH = 0.6     # så lika måste två ord vara för att räknas som samma ord
GAP = -0.4      # straff i ihopparningen för ett ord som bara finns på ena sidan


# ---------------------------------------------------------------- text

def slug(s):
    s = s.lower().translate(str.maketrans('åäöæøü', 'aaoaou'))
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'lat'


def norm(w):
    return ''.join(c for c in w.lower() if c.isalnum())


def read_lyrics(path):
    """Rader med ord. Tomma rader och [Vers]/[Refräng]-märken hoppas över."""
    lines = []
    for raw in Path(path).read_text(encoding='utf-8-sig').splitlines():
        s = re.sub(r'\[[^\]]*\]', '', raw).strip()
        words = []
        for tok in s.split():
            if norm(tok):
                words.append(tok)
            elif words:            # lösa tecken som "–" hänger på ordet före
                words[-1] += ' ' + tok
        if words:
            lines.append(words)
    if not lines:
        sys.exit(f'Hittade ingen text i {path}')
    return lines


# ------------------------------------------------------------- whisper

def sha1(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def transcribe(audio, model_name, lang, prompt):
    from faster_whisper import WhisperModel
    try:
        import ctranslate2
        cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        cuda = False
    device, ctype = ('cuda', 'float16') if cuda else ('cpu', 'int8')
    print(f'Laddar Whisper {model_name} ({device}) – första gången hämtas modellen, det tar en stund.')
    model = WhisperModel(model_name, device=device, compute_type=ctype,
                         cpu_threads=max(1, (os.cpu_count() or 8) // 2))  # en tråd per kärna går fortast
    # ffmpeg avkodar (16 kHz mono), så slipper vi bero på PyAV:s version.
    import numpy as np
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(audio), '-f', 'f32le', '-ac', '1',
                          '-ar', '16000', '-'], capture_output=True, check=True).stdout
    segments, info = model.transcribe(
        np.frombuffer(pcm, np.float32), language=lang, word_timestamps=True, initial_prompt=prompt,
        beam_size=5, condition_on_previous_text=False, vad_filter=False)
    words, t0 = [], time.time()
    for seg in segments:
        print(f'\r  lyssnar … {seg.end:6.1f} / {info.duration:.1f} s', end='', flush=True)
        for w in seg.words or []:
            if norm(w.word):
                words.append([round(w.start, 3), round(w.end, 3), w.word.strip(), round(w.probability, 3)])
    print(f'\r  klart: {len(words)} ord på {time.time() - t0:.0f} s' + ' ' * 20)
    return words


def whisper_words(audio, out, model_name, lang, prompt, fresh):
    cache = out / 'arbete' / f'whisper-{slug(model_name)}.json'
    cache.parent.mkdir(parents=True, exist_ok=True)
    digest = sha1(audio)
    if cache.exists() and not fresh:
        data = json.loads(cache.read_text(encoding='utf-8'))
        if data.get('sha1') == digest and data.get('language') == lang:
            print(f'Återanvänder Whispers resultat i {cache} (--ny-whisper kör om).')
            return data['words']
    words = transcribe(audio, model_name, lang, prompt)
    cache.write_text(json.dumps({'sha1': digest, 'model': model_name, 'language': lang,
                                 'words': words}, ensure_ascii=False, indent=0), encoding='utf-8')
    return words


# ----------------------------------------------------------- ihopparning

def similarity(a, b):
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    m = SequenceMatcher(None, a, b, autojunk=False)
    if m.real_quick_ratio() < MATCH or m.quick_ratio() < MATCH:
        return 0.0
    return m.ratio()


def align(L, W):
    """Needleman–Wunsch över ord. Ger par (textord, whisperord) som är lika nog."""
    n, m = len(L), len(W)
    prev = [j * GAP for j in range(m + 1)]
    back = [bytearray(m + 1) for _ in range(n + 1)]   # 0 diagonal, 1 upp, 2 vänster
    for j in range(1, m + 1):
        back[0][j] = 2
    for i in range(1, n + 1):
        cur = [i * GAP] + [0.0] * m
        back[i][0] = 1
        li, row = L[i - 1], back[i]
        for j in range(1, m + 1):
            d = prev[j - 1] + (2 * similarity(li, W[j - 1]) - 1)
            u = prev[j] + GAP
            v = cur[j - 1] + GAP
            if d >= u and d >= v:
                cur[j] = d
            elif u >= v:
                cur[j], row[j] = u, 1
            else:
                cur[j], row[j] = v, 2
        prev = cur
    pairs, i, j = [], n, m
    while i > 0 or j > 0:
        step = back[i][j]
        if step == 0:
            if similarity(L[i - 1], W[j - 1]) >= MATCH:
                pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif step == 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def spread(texts, intervals):
    """Lägger ut ord efter längd över en följd tidsintervall (hoppar över luckorna)."""
    weights = [max(1, len(norm(t))) for t in texts]
    total, D = sum(weights), sum(e - s for s, e in intervals)

    def at(f, start):
        x = f * D
        for s, e in intervals:
            if x < e - s or (not start and x <= e - s):
                return s + x
            x -= e - s
        return intervals[-1][1]

    out, acc = [], 0
    for w in weights:
        a = at(acc / total, True)
        acc += w
        out.append([a, at(acc / total, False)])
    return out


def time_words(flat, W):
    """Tider för varje textord. Ger (tider, säker[], text Whisper hörde utöver texten)."""
    n = len(flat)
    pairs = align([norm(w) for w in flat], [norm(w[2]) for w in W])
    if not pairs:
        sys.exit('Whisper och texten har inga ord gemensamt – fel låt, fel språk eller tom sång?')
    anchor = dict(pairs)
    durs = [W[j][1] - W[j][0] for _, j in pairs if W[j][1] > W[j][0]]
    med = min(1.0, max(0.2, statistics.median(durs))) if durs else 0.4

    times, sure = [None] * n, [False] * n
    i = 0
    while i < n:
        if i in anchor:
            s, e = W[anchor[i]][:2]
            times[i], sure[i] = [s, e], True
            i += 1
            continue
        k = i
        while k < n and k not in anchor:
            k += 1
        count = k - i
        pj = anchor[i - 1] if i > 0 else -1
        nj = anchor[k] if k < n else len(W)
        between = W[pj + 1:nj]
        lo = W[pj][1] if pj >= 0 else (between[0][0] if between else None)
        hi = W[nj][0] if nj < len(W) else (between[-1][1] if between else None)
        if lo is None and hi is None:
            lo, hi = 0.0, count * med
        elif lo is None:
            lo = max(0.0, hi - count * med)
        elif hi is None:
            hi = lo + count * med
        hi = max(hi, lo + 0.05 * count)
        iv = [(w[0], w[1]) for w in between if w[1] - w[0] > 0.01]
        # Hörde Whisper något här (fast inte samma ord) så ligger orden där;
        # annars, eller om det är för lite, spridda över hela luckan.
        if sum(e - s for s, e in iv) < 0.5 * count * med:
            iv = [(lo, hi)]
        for idx, t in zip(range(i, k), spread(flat[i:k], iv)):
            times[idx] = t
        i = k

    # Whisper-ord som inte blev något textord: text som kanske saknas i texten.
    def real(run):   # minst fyra ord, en sekund och någorlunda säkert hörda
        return (len(run) >= 4 and run[-1][1] - run[0][0] >= 1.0
                and statistics.mean(w[3] for w in run) >= 0.4)

    # Även före första och efter sista textordet: en saknad intro eller slutrefräng.
    used = set(anchor.values())
    extra, run = [], []
    for j, w in enumerate(W):
        if j not in used:
            run.append(w)
        else:
            if real(run):
                extra.append(run)
            run = []
    if real(run):
        extra.append(run)
    # Ett extra-ord räknas bara om inga textord lades ut i dess lucka.
    extra = [r for r in extra if not any(t and r[0][0] - 0.05 <= t[0] <= r[-1][1] + 0.05
                                         for t, ok in zip(times, sure) if not ok)]

    # Ordning och minsta längd.
    prev = None
    for t in times:
        if prev:
            t[0] = max(t[0], prev[0] + 0.02)
            if prev[1] > t[0]:
                prev[1] = t[0]
        t[1] = max(t[1], t[0] + 0.05)
        prev = t
    return times, sure, extra


# ---------------------------------------------------------------- ut

def r2(x):
    return round(x + 1e-9, 2)


def ts_lrc(t):
    cs = round(t * 100)
    m, cs = divmod(cs, 6000)
    return f'{m:02d}:{cs // 100:02d}.{cs % 100:02d}'


def ts_srt(t):
    ms = round(t * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def ts_ass(t):
    cs = round(t * 100)
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    return f'{h}:{m:02d}:{cs // 100:02d}.{cs % 100:02d}'


def write_lrc(path, title, lines, duration):
    out = [f'[ti:{title}]', f'[length:{ts_lrc(duration)[:5]}]', '[re:karaoke-rigg]', '']
    for k, l in enumerate(lines):
        out.append(f"[{ts_lrc(l['t'])}]" + ' '.join(w[2] for w in l['w']))
        nxt = lines[k + 1]['t'] if k + 1 < len(lines) else None
        if nxt is None or nxt - l['e'] > 3:          # töm skärmen under mellanspel
            out.append(f"[{ts_lrc(l['e'] + 0.5)}]")
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')


def write_word_lrc(path, title, lines, duration):
    out = [f'[ti:{title}]', f'[length:{ts_lrc(duration)[:5]}]', '[re:karaoke-rigg]', '']
    for l in lines:
        parts = [f'<{ts_lrc(w[0])}>{w[2]}' for w in l['w']]
        out.append(f"[{ts_lrc(l['t'])}]" + ' '.join(parts) + f" <{ts_lrc(l['e'])}>")
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')


def write_srt(path, lines):
    out = []
    for k, l in enumerate(lines, 1):
        out += [str(k), f"{ts_srt(l['t'])} --> {ts_srt(l['e'])}", ' '.join(w[2] for w in l['w']), '']
    path.write_text('\n'.join(out), encoding='utf-8')


def write_ass(path, title, lines):
    head = f"""[Script Info]
Title: {title}
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,Arial,56,&H0000C8FF,&H00FFFFFF,&H00202020,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,60,60,80,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    out, lead = [], 1.0
    for l in lines:
        start = max(0.0, l['t'] - lead)
        cs = lambda a, b: max(0, round((b - a) * 100))
        parts, cur = [f'{{\\k{cs(start, l["t"])}}}'], l['t']
        for k, (s, e, w) in enumerate(l['w']):
            nxt = l['w'][k + 1][0] if k + 1 < len(l['w']) else e
            parts.append(f'{{\\kf{cs(cur, nxt)}}}{w} ')
            cur = nxt
        out.append(f"Dialogue: 0,{ts_ass(start)},{ts_ass(l['e'] + 0.3)},Karaoke,,0,0,0,,{''.join(parts).rstrip()}")
    path.write_text(head + '\n'.join(out) + '\n', encoding='utf-8')


def write_module(path, title, audio_rel, lines, model):
    body = ',\n'.join('    ' + json.dumps(l, ensure_ascii=False, separators=(',', ':')) for l in lines)
    path.write_text(f"""/* {title}: låttext med tider per ord.
   Texten är den rätta; tiderna kommer från Whisper ({model}), körd
   med texten som ledtråd och ihopparad med texten av karaoke-rigg.
   Format som i js/data/braskelibruskelibrang.js:
   t = start, e = slut (s), w = [start, slut, ord]. */

export const song = {{
  title: {json.dumps(title, ensure_ascii=False)},
  audio: {json.dumps(audio_rel)},
  lines: [
{body},
  ],
}};
""", encoding='utf-8')


def duration_of(audio):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'csv=p=0', str(audio)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def js_str(s):
    return "'" + s.replace('\\', '\\\\').replace("'", "\\'") + "'"


def install(app, audio, out, sid, title, duration):
    if not (app / 'js' / 'data' / 'karaoke.js').is_file():
        sys.exit(f'{app} ser inte ut som sing-appen (saknar js/data/karaoke.js)')
    dest = app / 'audio' / f'{sid}.mp3'
    if audio.suffix.lower() == '.mp3':
        if audio.resolve() != dest.resolve():
            shutil.copyfile(audio, dest)
    else:
        print(f'Gör om {audio.name} till mp3 …')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(audio), '-vn',
                        '-codec:a', 'libmp3lame', '-q:a', '3', str(dest)], check=True)
    shutil.copyfile(out / 'karaoke' / f'{sid}.js', app / 'js' / 'data' / f'{sid}.js')

    listfile = app / 'js' / 'data' / 'karaoke.js'
    src = listfile.read_text(encoding='utf-8')
    length = f'{int(duration // 60)}:{int(duration % 60):02d}'
    entry = (f"  {{\n    id: {js_str(sid)},\n    title: {js_str(title)},\n"
             f"    length: {js_str(length)},\n    load: () => import('./{sid}.js'),\n  }},\n")
    pat = re.compile(r"  \{\n    id: '" + re.escape(sid) + r"',.*?\n  \},\n", re.S)
    if pat.search(src):
        src = pat.sub(lambda _: entry, src, count=1)
        what = 'uppdaterad'
    else:
        end = src.rindex('];')
        src = src[:end] + entry + src[end:]
        what = 'tillagd'
    listfile.write_text(src, encoding='utf-8')
    print(f'Appen: {what} i js/data/karaoke.js, ljud i audio/{sid}.mp3, data i js/data/{sid}.js')


# --------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description='Ljudfil + låttext -> karaokefiler (LRC, SRT, ASS, appens data).')
    p.add_argument('ljud', help='låtens id i biblioteket, eller en ljudfil (mp3, wav, m4a, flac …)')
    p.add_argument('text', type=Path, nargs='?', help='låttexten som .txt (bara med en ljudfil)')
    p.add_argument('--titel', help='namnet som visas (standard: ljudfilens namn)')
    p.add_argument('--id', help='filnamn/id utan å, ä, ö (standard: av titeln)')
    p.add_argument('--ut', type=Path, help='mapp för filerna (standard: låtens mapp i biblioteket, '
                                          'eller ./<id> för en lös ljudfil)')
    p.add_argument('--modell', default='large-v3', help='Whisper-modell (standard large-v3; small går fortare)')
    p.add_argument('--sprak', help='språk (standard: biblioteket, annars sv)')
    p.add_argument('--ny-whisper', action='store_true', help='kör Whisper igen fast det finns sparat resultat')
    p.add_argument('--lagg-in', nargs='?', const=APP, type=Path, metavar='APP',
                   help=f'lägg in låten i sing-appen: audio/, js/data/ och låtlistan (standard {APP})')
    a = p.parse_args()

    if a.text is None:      # en låt i biblioteket
        import bibliotek
        lat = bibliotek.hitta(a.ljud)
        if not lat:
            sys.exit(f'Ingen låt med id {a.ljud!r} i biblioteket (python3 bibliotek.py visar alla). '
                     'För en lös fil: karaoke.py LJUD TEXT.')
        a.ljud, a.text = lat.ljud, lat.text
        a.titel, a.id = a.titel or lat.titel, a.id or lat.id
        a.ut, a.sprak = a.ut or lat.mapp, a.sprak or lat.sprak
    a.ljud = Path(a.ljud)
    for f in (a.ljud, a.text):
        if not f.is_file():
            sys.exit(f'Hittar inte {f}')
    a.sprak = a.sprak or 'sv'
    title = a.titel or a.ljud.stem
    sid = a.id or slug(title)
    out = a.ut or Path.cwd() / sid
    for d in (out, out / 'karaoke', out / 'granskning'):
        d.mkdir(parents=True, exist_ok=True)

    lyr = read_lyrics(a.text)
    flat = [w for line in lyr for w in line]
    prompt = ' '.join(' '.join(l) for l in lyr)[:600]
    W = whisper_words(a.ljud, out, a.modell, a.sprak, prompt, a.ny_whisper)
    # Ord utan längd och med låg säkerhet är Whisper som hittar på (ofta ur ledtråden).
    W = [w for w in W if w[1] - w[0] > 0.01 or w[3] >= 0.5]
    if not W:
        sys.exit('Whisper hörde inga ord alls.')

    times, sure, extra = time_words(flat, W)
    lines, report, k = [], [], 0
    for words in lyr:
        ts = times[k:k + len(words)]
        ok = sum(sure[k:k + len(words)])
        w = [[r2(s), r2(e), t] for (s, e), t in zip(ts, words)]
        lines.append({'t': w[0][0], 'e': w[-1][1], 'w': w})
        if ok < len(words) / 2:
            report.append(f"  [{ts_lrc(w[0][0])}] {' '.join(words)}   ({ok}/{len(words)} ord hörda)")
        k += len(words)

    duration = duration_of(a.ljud)
    kar = out / 'karaoke'
    write_lrc(kar / f'{sid}.lrc', title, lines, duration)
    write_word_lrc(kar / f'{sid}.ord.lrc', title, lines, duration)
    write_srt(kar / f'{sid}.srt', lines)
    write_ass(kar / f'{sid}.ass', title, lines)
    write_module(kar / f'{sid}.js', title, f'audio/{sid}.mp3', lines, a.modell)
    (out / 'tider.json').write_text(json.dumps({'title': title, 'lines': lines}, ensure_ascii=False, indent=1),
                                    encoding='utf-8')

    heard = sum(sure)
    rep = [f'{title}: {heard}/{len(flat)} ord hörda av Whisper ({100 * heard // len(flat)} %).']
    if report:
        rep += ['', 'Rader där de flesta ord fick gissade tider – lyssna på dem:'] + report
    if extra:
        rep += ['', 'Whisper hörde sång som inte finns i texten (saknas en refräng?):']
        rep += [f"  [{ts_lrc(r[0][0])}] {' '.join(w[2] for w in r)}" for r in extra]
    if not report and not extra:
        rep += ['Inga rader ser misstänkta ut.']
    (out / 'granskning' / 'rapport.txt').write_text('\n'.join(rep) + '\n', encoding='utf-8')
    print('\n'.join(rep))
    print(f'\nFiler i {out}')

    if a.lagg_in:
        install(a.lagg_in.expanduser(), a.ljud, out, sid, title, duration)


if __name__ == '__main__':
    main()
