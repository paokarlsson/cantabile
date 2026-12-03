#!/usr/bin/env python3
"""Claude granskar luckorna som luckor.py hittade och föreslår text.

    python3 ~/karaoke-rigg/granska.py ID [ID ...]

Läser arbete/luckor.json och text.txt i låtens mapp. Claude körs utan
verktyg (claude -p --tools ""), så den kan bara läsa det som skickas och svara.

Ut i låtens granskning/:
  forslag.txt   texten med föreslagna rader inlagda. Före varje inlagd
                bit står en märkrad, t.ex. "[? osäker 3:41 – ...]".
                karaoke.py hoppar över [ ]-rader, så märkena syns inte.
  granska.md    varje lucka: tid, vad Whisper hörde, förslaget, hur säkert
                och varför. Lyssna på tiderna och rätta förslaget.
  granska.json  samma sak som data.
Originaltexten text.txt rörs inte.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bibliotek  # noqa: E402
NIVA = {'säker': '+', 'trolig': '~', 'osäker': '?', 'inte sång': '-'}

SCHEMA = {
    'type': 'object',
    'required': ['luckor', 'svaga_rader'],
    'properties': {
        'luckor': {'type': 'array', 'items': {
            'type': 'object',
            'required': ['tid', 'bedomning', 'efter_rad', 'forslag', 'motivering'],
            'properties': {
                'tid': {'type': 'string'},
                'bedomning': {'enum': list(NIVA)},
                'efter_rad': {'type': 'integer', 'description': 'radnummer i texten som förslaget ska in efter, -1 = först'},
                'forslag': {'type': 'array', 'items': {'type': 'string'}},
                'motivering': {'type': 'string'},
            }}},
        'svaga_rader': {'type': 'array', 'items': {
            'type': 'object',
            'required': ['rad', 'bedomning', 'motivering'],
            'properties': {
                'rad': {'type': 'integer'},
                'bedomning': {'enum': ['sjungs nog', 'sjungs nog inte', 'oklart']},
                'motivering': {'type': 'string'},
            }}},
    },
}

PROMPT = """Du granskar en italiensk låttext mot vad taligenkänningen Whisper hörde i inspelningen.
Texten ska bli karaoke. Whisper hörde sång på några ställen där texten inte har något ("luckor").
Du kan inte höra låten; du har bara Whispers ord, tiderna och texten.

För varje lucka:
- Avgör vad som troligen sjungs där. Är det en upprepning av rader som redan finns i texten
  (refräng, outro, slutrefräng), skriv raderna exakt som i texten. Annars skriv det Whisper hörde,
  rättat till begriplig italienska, en sjungen rad per rad, utan att hitta på något Whisper inte hörde.
- "med_ledtrad" hördes med låttexten som ledtråd (Whisper kan då "höra" textrader som inte sjungs),
  "utan_ledtrad" hördes utan. Är de överens är det en stark signal.
- Whisper hittar ibland på text i tystnad eller musik, t.ex. "Sottotitoli a cura di …",
  "Grazie per la visione" eller samma ord om och om igen. Sådant är "inte sång".
- bedomning: "säker" = tydligt en rad som redan finns i texten, eller båda lyssningarna överens om
  begriplig text; "trolig" = rimlig men bara delvis bekräftad; "osäker" = gissning; "inte sång".
- efter_rad: numret på textraden som förslaget ska stå efter (-1 = före första raden). Använd tiderna.
- motivering: en eller två meningar på svenska.

För varje svag rad (rader i texten som Whisper knappt hörde): avgör om den troligen sjungs.
"sjungs nog" om den t.ex. ligger i en refräng som hörs runt omkring, "sjungs nog inte" om
Whisper hörde något annat där, annars "oklart". Motivera kort på svenska.

Svara bara med JSON enligt schemat.

LÅT: {titel} ({langd:.0f} s)

TEXTEN (nr, tid start–slut, hörda ord, rad):
{rader}

LUCKOR:
{luckor}

SVAGA RADER (nr):
{svaga}
"""


def mmss(t):
    return f'{int(t // 60)}:{t % 60:04.1f}'


def ask_claude(prompt):
    r = subprocess.run(['claude', '-p', '--tools', '', '--output-format', 'json',
                        '--json-schema', json.dumps(SCHEMA), '--no-session-persistence'],
                       input=prompt, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(f'claude -p misslyckades: {r.stderr.strip()[:500]}')
    out = json.loads(r.stdout)
    if out.get('structured_output'):
        return out['structured_output']
    text = out.get('result', '')
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        raise RuntimeError(f'Inget JSON i svaret: {text[:300]}')
    return json.loads(m.group(0))


def with_suggestions(text_path, answer):
    """Lägger in förslagen i texten. efter_rad räknar bara sjungna rader (som karaoke.py)."""
    raw = text_path.read_text(encoding='utf-8-sig').splitlines()
    sung = [i for i, l in enumerate(raw) if re.sub(r'\[[^\]]*\]', '', l).strip()]
    inserts = {}
    for g in answer['luckor']:
        if g['bedomning'] == 'inte sång' or not g['forslag']:
            continue
        n = g['efter_rad']
        at = -1 if n < 0 else sung[min(n, len(sung) - 1)]
        mark = f"[{NIVA[g['bedomning']]} {g['bedomning']} {g['tid']} – föreslaget, inte i originaltexten]"
        inserts.setdefault(at, []).append(['', mark] + g['forslag'])
    out = []
    for block in inserts.get(-1, []):
        out += block[1:] + ['']
    for i, l in enumerate(raw):
        out.append(l)
        for block in inserts.get(i, []):
            out += block
    return '\n'.join(out).rstrip() + '\n'


def report(data, answer, lines, forslag):
    md = [f"# {data['titel']} – granska", '',
          f"Ljud: `{data['ljud']}`  ",
          f"Förslag: `{forslag.relative_to(HERE).as_posix()}`", '',
          'Märken: **+ säker**, **~ trolig**, **? osäker**, **– inte sång** (läggs inte in).', '']
    gaps = {g['tid']: g for g in data['luckor']}
    if answer['luckor']:
        md += ['## Luckor: sång som saknas i texten', '']
    for g in sorted(answer['luckor'], key=lambda g: g['tid']):
        src = gaps.get(g['tid'], {})
        md += [f"### {g['tid']} – {NIVA[g['bedomning']]} {g['bedomning']}", '']
        if src:
            md += [f"- Whisper med ledtråd: *{src['med_ledtrad']}* ({src['med_ledtrad_sakerhet']})",
                   f"- Whisper utan ledtråd: *{src['utan_ledtrad'] or '–'}* ({src['utan_ledtrad_sakerhet']})"]
        after = lines[g['efter_rad']]['text'] if 0 <= g['efter_rad'] < len(lines) else '(först)'
        md += [f"- In efter: *{after}*", f"- Varför: {g['motivering']}", '']
        if g['forslag'] and g['bedomning'] != 'inte sång':
            md += ['```'] + g['forslag'] + ['```', '']
    if answer['svaga_rader']:
        md += ['## Rader i texten som Whisper knappt hörde', '']
        for s in answer['svaga_rader']:
            l = lines[s['rad']] if 0 <= s['rad'] < len(lines) else {'text': '?', 't': 0, 'hort': '?'}
            md += [f"- **{mmss(l['t'])}** *{l['text']}* ({l['hort']} ord hörda) – "
                   f"**{s['bedomning']}**: {s['motivering']}"]
        md.append('')
    if not answer['luckor'] and not answer['svaga_rader']:
        md += ['Inget att granska.', '']
    return '\n'.join(md)


def song(sid):
    lat = bibliotek.valj([sid])[0]
    out = lat.granskning
    out.mkdir(exist_ok=True)
    forslag = out / 'forslag.txt'
    lj = lat.arbete / 'luckor.json'
    if not lj.exists():
        print(f'{sid}: kör luckor.py först (saknar {lj})')
        return False
    data = json.loads(lj.read_text(encoding='utf-8'))
    lines = data['rader']
    if not data['luckor'] and not data['svaga_rader']:
        (out / 'granska.md').write_text(f"# {data['titel']} – granska\n\nInget att granska: "
                                        'Whisper hörde ingen sång utanför texten och alla rader hördes.\n',
                                        encoding='utf-8')
        forslag.unlink(missing_ok=True)
        print(f'{sid}: inget att granska')
        return True
    rader = '\n'.join(f"{i:3} {mmss(l['t'])}–{mmss(l['e'])} {l['hort']:>5}  {l['text']}"
                      for i, l in enumerate(lines))
    luckor = json.dumps([{k: g[k] for k in ('tid', 'start', 'slut', 'med_ledtrad', 'med_ledtrad_sakerhet',
                                            'utan_ledtrad', 'utan_ledtrad_sakerhet', 'rad_fore', 'rad_efter',
                                            'textord_gissade_har')} for g in data['luckor']],
                        ensure_ascii=False, indent=1)
    svaga = ', '.join(str(i) for i, l in enumerate(lines) if l in data['svaga_rader']) or 'inga'
    print(f"{sid}: Claude granskar {len(data['luckor'])} luckor, {len(data['svaga_rader'])} svaga rader …")
    answer = ask_claude(PROMPT.format(titel=data['titel'], langd=data['langd'], rader=rader,
                                      luckor=luckor, svaga=svaga))
    (out / 'granska.json').write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'granska.md').write_text(report(data, answer, lines, forslag), encoding='utf-8')
    added = [g for g in answer['luckor'] if g['bedomning'] != 'inte sång' and g['forslag']]
    if added:
        forslag.write_text(with_suggestions(lat.text, answer), encoding='utf-8')
    else:
        forslag.unlink(missing_ok=True)
    counts = {n: sum(g['bedomning'] == n for g in answer['luckor']) for n in NIVA}
    print(f"{sid}: " + ', '.join(f'{v} {n}' for n, v in counts.items() if v) + f" -> {out / 'granska.md'}")
    return True


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ok = True
    for sid in sys.argv[1:]:
        try:
            ok &= song(sid)
        except Exception as e:      # en låt som strular ska inte stoppa resten
            print(f'{sid}: FEL {e}')
            ok = False
    sys.exit(0 if ok else 1)
