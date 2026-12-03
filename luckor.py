#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["faster-whisper>=1.1"]
# ///
"""Luckor: sång som Whisper hörde men som inte finns i låttexten.

    uv run ~/karaoke-rigg/luckor.py ID [ID ...]      (låt-id:n i biblioteket)
    uv run ~/karaoke-rigg/luckor.py --alla

Kör karaoke.py på låten först, så att Whispers resultat finns sparat i
låtens arbete/.

För varje lucka lyssnar Whisper en gång till på just den biten, nu utan
låttexten som ledtråd. Med ledtråden hör Whisper gärna textrader som inte
sjungs där, så om båda lyssningarna säger samma sak är det en bra signal.

Ut: arbete/luckor.json i låtens mapp, med luckorna, vad Whisper hörde med och utan
ledtråd, och raderna före och efter. Rader i texten som Whisper knappt hörde
kommer också med: de kanske inte sjungs alls.
"""

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import karaoke as k  # noqa: E402
import bibliotek  # noqa: E402

MARG = 1.5   # sekunder extra runt en lucka när Whisper lyssnar om


def gaps(flat, W):
    """Följder av Whisper-ord som inte paras med något textord."""
    pairs = k.align([k.norm(w) for w in flat], [k.norm(w[2]) for w in W])
    used = {j for _, j in pairs}
    out, run = [], []
    for j, w in enumerate(W):
        if j not in used:
            run.append(w)
            continue
        out.append(run)
        run = []
    out.append(run)
    # Minst tre ord, en sekund och någorlunda säkert hörda: annat är brus.
    return [r for r in out if len(r) >= 3 and r[-1][1] - r[0][0] >= 1.0
            and statistics.mean(w[3] for w in r) >= 0.4]


def load_model():
    from faster_whisper import WhisperModel
    import os
    return WhisperModel('large-v3', device='cpu', compute_type='int8',
                        cpu_threads=max(1, (os.cpu_count() or 8) // 2))


def listen(model, audio, start, end, lang):
    import numpy as np
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{start:.2f}', '-t', f'{end - start:.2f}',
                          '-i', str(audio), '-f', 'f32le', '-ac', '1', '-ar', '16000', '-'],
                         capture_output=True, check=True).stdout
    segs, _ = model.transcribe(np.frombuffer(pcm, np.float32), language=lang, word_timestamps=True,
                               beam_size=5, condition_on_previous_text=False, vad_filter=False)
    return [[round(start + w.start, 2), round(start + w.end, 2), w.word.strip(), round(w.probability, 2)]
            for s in segs for w in (s.words or []) if k.norm(w.word)]


def song(lat, model_box, lang):
    sid, audio, text = lat.id, lat.ljud, lat.text
    out = lat.arbete
    cache = out / 'whisper-large-v3.json'
    if not cache.exists():
        print(f'{sid}: kör karaoke.py först (saknar {cache})')
        return
    lyr = k.read_lyrics(text)
    flat = [w for line in lyr for w in line]
    W = [w for w in json.loads(cache.read_text(encoding='utf-8'))['words']
         if w[1] - w[0] > 0.01 or w[3] >= 0.5]
    times, sure, _ = k.time_words(flat, W)
    duration = k.duration_of(audio)

    lines, i = [], 0
    for words in lyr:
        n = len(words)
        lines.append({'t': k.r2(times[i][0]), 'e': k.r2(times[i + n - 1][1]),
                      'text': ' '.join(words), 'hort': f'{sum(sure[i:i + n])}/{n}'})
        i += n

    found = []
    for r in gaps(flat, W):
        s, e = r[0][0], r[-1][1]
        if model_box[0] is None:
            print('Laddar Whisper large-v3 …')
            model_box[0] = load_model()
        free = listen(model_box[0], audio, max(0.0, s - MARG), min(duration, e + MARG), lang)
        before = [l for l in lines if l['e'] <= s + 0.5]
        after = [l for l in lines if l['t'] >= e - 0.5]
        found.append({
            'start': k.r2(s), 'slut': k.r2(e), 'tid': k.ts_lrc(s),
            'med_ledtrad': ' '.join(w[2] for w in r),
            'med_ledtrad_sakerhet': round(statistics.mean(w[3] for w in r), 2),
            'utan_ledtrad': ' '.join(w[2] for w in free),
            'utan_ledtrad_sakerhet': round(statistics.mean(w[3] for w in free), 2) if free else 0,
            'rad_fore': before[-1]['text'] if before else None,
            'rad_efter': after[0]['text'] if after else None,
            'textord_gissade_har': [l['text'] for l in lines
                                    if l['t'] < e and l['e'] > s and l['hort'].split('/')[0] == '0'],
        })
        print(f"  [{k.ts_lrc(s)}] med: {found[-1]['med_ledtrad'][:60]}")
        print(f"  {' ' * 10} utan: {found[-1]['utan_ledtrad'][:60]}")

    weak = [l for l in lines if int(l['hort'].split('/')[0]) < int(l['hort'].split('/')[1]) / 2]
    (out / 'luckor.json').write_text(json.dumps({
        'titel': lat.titel, 'id': sid, 'langd': k.r2(duration),
        'ljud': lat.data['ljud'], 'text': lat.text.relative_to(HERE).as_posix(),
        'luckor': found, 'svaga_rader': weak, 'rader': lines,
    }, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{sid}: {len(found)} luckor, {len(weak)} svaga rader -> {out / "luckor.json"}')


def main():
    p = argparse.ArgumentParser(description='Hitta sång som saknas i låttexten.')
    p.add_argument('id', nargs='*', help='låt-id i biblioteket')
    p.add_argument('--alla', action='store_true', help='alla låtar i biblioteket')
    p.add_argument('--sprak', help='språk (standard: bibliotekets)')
    a = p.parse_args()
    if not a.alla and not a.id:
        sys.exit('Ange låt-id eller --alla')
    model_box = [None]   # laddas bara om någon låt har luckor
    for lat in bibliotek.valj([] if a.alla else a.id):
        print(f"== {lat.titel}")
        song(lat, model_box, a.sprak or lat.sprak)


if __name__ == '__main__':
    main()
