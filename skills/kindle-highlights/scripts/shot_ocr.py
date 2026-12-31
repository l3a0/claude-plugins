#!/usr/bin/env python3
"""Read the highlighted columns of Kindle page captures with Apple Vision, several times over, for shot_passages.py.

Run from the RUN DIRECTORY, after shot_strips.py probe and cut:

    python3 shot_ocr.py [0066L 0067R ...]      # writes ocr/<column>.json for every column that holds a highlight

It needs macOS, `swiftc` from the Xcode Command Line Tools, numpy, scipy and Pillow. The columns are those of the strips in
strips.json, so a repeated screen is left out, and a column has its strip's name, such as 0066L. Each file holds the
column's box on the screen and three readings of it:

  r2      Vision's accurate reader, revision 2
  r3      the accurate reader, revision 3
  fast    the fast reader, a different model, which misplaces spaces and never drops a line

shot_passages.py learns the shape of each letter from what the three agree on over the whole book, so no reading has to be
right everywhere. Three things that stand over a page's text are painted out first, because each spoils the words beside it:
the dotted line under a passage that many readers highlighted, the line under a link, and the small blue number that links to
a note. Each note number inside a highlight is read by itself, five times in a row on one line, into `notes`. Blue tells such a
number from the text, so the script stops where the highlight itself is blue.

A column is read once. It is read again when its capture, its box in shots.json or this script's readings change. A run that
is interrupted goes on where it stopped. The script stops where the captures are not the ones that were cut, which
captures.json lists, because a new one can hold a highlight that the cut did not see. It prints a CHECK line and exits 1
when Vision fails on a column four times.
"""
import argparse
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import outside_git  # noqa: E402
from shot_strips import Image, close, highlighted, load, nd, np, stamps  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

PAD = 40          # white around each image, because Vision drops letters that touch an edge
VERSION = 3       # raise it when a reading changes, so that every column is read again
TILES = 5         # how often a note number is repeated for its reading, because Vision skips a lone digit
NOW = f'ocr/now-{os.getpid()}.png'  # two runs in one folder must not swap their images
READINGS = {      # revision 2 comes first, because a process that starts with it does not fail on the others
    'r2': {'revision': 2}, 'r3': {'revision': 3}, 'fast': {'revision': 3, 'fast': True}}


def ink(im, text):
    """Return a part of a screen as dark text on white. The blue channel is as low in the highlight as on the page."""
    return 255 - np.clip((im[..., 2].astype(float) - 30) * 255 / max(1, text - 30), 0, 255).astype('uint8')


def cleaned(part, cfg):
    """Return a column's ink without what Kindle draws over the page, and the box of each note number, as (x0, y0, x1, y1).
    A note number is blue, where the text and the highlight never are, and smaller than a word that links somewhere."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    grey = ink(part, cfg['text'])
    blue = part[..., 2] - part[..., 0] > 20
    label, _ = nd.label((part[..., 2] > 200) & ~blue)  # the dots of the line are brighter than the text, and 2 pixels high
    for s in nd.find_objects(label):
        if s[0].stop - s[0].start <= px(3) and s[1].stop - s[1].start <= px(9):
            grey[max(0, s[0].start - 1):s[0].stop + 1, max(0, s[1].start - 1):s[1].stop + 1] = 255
    across = nd.maximum_filter1d(grey, px(70), axis=1) < 160  # a line this long is no letter: it is drawn under a link
    across = nd.maximum_filter1d(across, px(70), axis=1)
    label, _ = nd.label(across)
    for s in nd.find_objects(label):
        # letters stand on the line under a link. A long dash, or a blank to fill in, has nothing over it
        over = (grey[max(0, s[0].start - px(24)):max(0, s[0].start - 1), s[1]] < 160).any(0)
        if s[0].stop - s[0].start <= px(5) and over.mean() > 0.4:
            rows = [y for y in range(max(1, s[0].start - 1), s[0].stop + 1) if (grey[y:y + 1, s[1]] < 250).mean() > 0.5]
            unlined(grey, rows[0], rows[-1], max(0, s[1].start - px(8)), s[1].stop + px(8), px)
    marks = []
    label, _ = nd.label(close(close(blue, px(13), 1), px(9), 0))
    for s in nd.find_objects(label):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        if px(8) <= h <= px(29) and px(3) <= w <= px(66):
            marks.append((s[1].start, s[0].start, s[1].stop, s[0].stop))
            grey[max(0, s[0].start - 3):s[0].stop + 3, max(0, s[1].start - 1):s[1].stop + 1] = 255
    return grey, marks


def unlined(grey, top, foot, x0, x1, px):
    """Paint out the line in rows top to foot, and draw the tails of g, j, p, q and y through it. A tail that leans enters the
    line at one place and leaves it at another, so each row of it lies between the two."""
    x1 = min(x1, grey.shape[1])
    above, below = (nd.find_objects(nd.label(grey[k, x0:x1] < 200)[0]) if 0 <= k < len(grey) else [] for k in (top - 1, foot + 1))
    grey[top:foot + 1, x0:x1] = 255
    for (a,) in above:  # a letter without a tail ends higher
        apart = {max(a.start - b.stop, b.start - a.stop): b for (b,) in below}
        b = apart[min(apart)] if apart and min(apart) <= px(6) else a  # a tail can end inside the line
        rows = foot + 2 - top
        for k in range(1, rows):
            left, right = (round(p + (q - p) * k / rows) for p, q in ((a.start, b.start), (a.stop, b.stop)))
            grey[top - 1 + k, x0 + left:x0 + right] = grey[top - 1, x0 + a.start:x0 + a.stop].min()


def note(part, cfg):
    """Return (image, pieces, brackets) for one note number: the row of its copies that Vision reads, how many separate
    characters it has, and whether the first and the last are brackets, which are taller than what they hold."""
    blue = part[..., 2] - part[..., 0] > 20
    under = np.where(blue.mean(1) > 0.9)[0]  # the line below a link
    under = under[under > part.shape[0] / 2]
    if under.size:
        part, blue = part[:under[0]], blue[:under[0]]
    pieces = [s for s in nd.find_objects(nd.label(blue)[0]) if s[0].stop - s[0].start >= 4 * cfg['scale']]
    pieces.sort(key=lambda s: s[1].start)
    tall = [s[0].stop - s[0].start for s in pieces]
    brackets = len(tall) > 2 and min(tall[0], tall[-1]) > max(tall[1:-1])
    grey = ink(part, float(part[..., 2].max()))
    grey = np.asarray(Image.fromarray(grey).resize((grey.shape[1] * 2, grey.shape[0] * 2), Image.LANCZOS))
    return np.hstack([np.pad(grey, ((0, 0), (0, 24)), constant_values=255)] * TILES), len(pieces), brackets


def state(part, box, cfg):
    """Return what a column's reading depends on, as one number: its pixels, its box, and the settings of both."""
    settings = [VERSION, box, READINGS, {k: cfg[k] for k in ('colors', 'text', 'scale')}]
    return hashlib.sha256(part.tobytes() + json.dumps(settings).encode()).hexdigest()


def framed(grey):
    return Image.fromarray(np.pad(grey, PAD, constant_values=255))


def place(lines, box, height, width):
    """Turn Vision's shares of a framed image into pixels of the screen. Without a word box, the line's box stands in."""
    x0, y0 = box[0] - PAD, box[1] - PAD
    w, h = width + 2 * PAD, height + 2 * PAD
    at = lambda q: [round(x0 + q['x0'] * w, 1), round(y0 + q['y0'] * h, 1), round(x0 + q['x1'] * w, 1), round(y0 + q['y1'] * h, 1)]  # noqa: E731
    return [{'text': q['text'], 'box': at(q), 'words': [[k['t'], *(at(k) if k['x0'] >= 0 else at(q))] for k in q['words']]}
            for q in lines]


def strips(cfg):
    """Return the strips that shot_strips.py cut, in reading order. A run on an older cut would read other columns."""
    if not os.path.exists('strips.json'):
        sys.exit('no strips.json here: run shot_strips.py cut first, and settle what it prints')
    if os.path.getmtime('shots.json') > os.path.getmtime('strips.json'):
        sys.exit('shots.json changed after strips.json was written: run shot_strips.py cut again')
    table = json.load(open('strips.json', encoding='utf-8'))
    for s in table:
        if not re.fullmatch('[0-9]{4,}[A-Z]', s['name']) or any(not re.fullmatch(s['name'] + '[0-9]+', i) for i, _ in s['crops']):
            sys.exit(f"strips.json was not written by shot_strips.py: {s['name']!r} is no strip")
        if s['name'][-1] not in cfg['columns'] or not os.path.exists(s['screen']):
            sys.exit(f"strips.json does not fit shots.json at {s['name']}: run shot_strips.py cut again")
    # a page captured again, or one that was missing, can hold a highlight that the cut did not see
    was, now = json.load(open('captures.json', encoding='utf-8')) if os.path.exists('captures.json') else {}, stamps(cfg)
    other = sorted(path for path in {*was, *now} if was.get(path) != now.get(path))
    if other:
        sys.exit(f'{len(other)} captures are not the ones that were cut, the first {other[0]}: run shot_strips.py cut again')
    return table


def reader():
    """Compile ocr_words.swift into the run directory's bin/ and return the program's path."""
    source, out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ocr_words.swift'), os.path.join('bin', 'ocr_words')
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(source):
        os.makedirs('bin', exist_ok=True)
        try:
            subprocess.run(['swiftc', '-O', source, '-o', out], check=True)
        except FileNotFoundError:
            sys.exit('swiftc not found: install the Xcode Command Line Tools with `xcode-select --install`')
    return os.path.abspath(out)


def ask(program, image, job):
    """Send one image to the reader and return its answer. One process reads them all, which ocr_words.swift explains."""
    image.save(NOW)
    program.stdin.write(json.dumps({'image': os.path.abspath(NOW), **job}) + '\n')
    program.stdin.flush()
    answer = program.stdout.readline()
    if not answer:
        sys.exit('the OCR program stopped: run this again, and it goes on with the columns that are left')
    return json.loads(answer)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('columns', nargs='*', help='read these columns only, such as 0066L')
    o = ap.parse_args()
    outside_git('.')
    if not os.path.exists('shots.json'):
        sys.exit('no shots.json here: run shot_strips.py probe and cut first, from the run directory')
    cfg = json.load(open('shots.json', encoding='utf-8'))
    if cfg['scale'] < 0.7:
        sys.exit(f"scale in shots.json is {cfg['scale']}, so the captures are too small to tell a hyphen or a point. Take them at "
                 'the full resolution of a Retina screen')
    if any(c[2] - c[0] > 20 for c in cfg['colors']):
        sys.exit('a highlight in shots.json is blue, like the numbers and links of the page, so this script cannot tell them '
                 'apart. Ask the user to give those highlights another colour in the app, and capture the pages again')
    table = strips(cfg)
    odd = set(o.columns) - {s['name'] for s in table}
    if odd:
        sys.exit(f'no such column in strips.json: {sorted(odd)}')
    os.makedirs('ocr', exist_ok=True)
    outside_git('ocr')  # it can be a link to another folder
    program, read, kept, failed = None, 0, 0, []
    for path, group in itertools.groupby((s for s in table if not o.columns or s['name'] in o.columns), lambda s: s['screen']):
        im = load(path)
        hit = highlighted(im, cfg)
        for column in [s['name'] for s in group]:
            x0, x1 = cfg['columns'][column[-1]]
            box = [x0, cfg['top'], x1, cfg['bottom']]
            part = im[box[1]:box[3], x0:x1]
            now = state(part, box, cfg)
            out = f'ocr/{column}.json'
            if os.path.exists(out) and json.load(open(out, encoding='utf-8')).get('state') == now:
                kept += 1
                continue
            if program is None:
                program = subprocess.Popen([reader(), '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding='utf-8')
            found = {'state': now, 'box': box, 'readings': {}, 'notes': []}
            grey, marks = cleaned(part, cfg)
            height, width = grey.shape
            errors = []
            for reading, job in READINGS.items():
                answer = ask(program, framed(grey), job)
                if 'error' in answer:
                    errors.append(f"{column} {reading}: {answer['error']}")
                    break
                found['readings'][reading] = place(answer['lines'], box, height, width)
            else:
                lit = close(hit[box[1]:box[3], x0:x1], max(1, round(31 * cfg['scale'])), 1)
                for a, b, c, d in marks:
                    if lit[b:d, a:c].any():
                        row, pieces, brackets = note(part[b:d, a:c], cfg)
                        answers = [ask(program, framed(row), job) for job in READINGS.values()]
                        errors += [f"{column}, a note number at {box[1] + b} down: {q['error']}" for q in answers if 'error' in q]
                        texts = [' '.join(q['text'] for q in answer.get('lines', [])) for answer in answers]
                        found['notes'].append({'box': [x0 + a, box[1] + b, x0 + c, box[1] + d], 'texts': texts,
                                               'pieces': pieces, 'brackets': brackets})
            failed += errors
            if not errors:
                write_text(out, json.dumps(found, ensure_ascii=False) + '\n')
                read += 1
                if read % 50 == 0:
                    print(f'{read} columns read, now at {column}', flush=True)
    if program:
        program.stdin.close()
        program.wait()
        if os.path.exists(NOW):
            os.remove(NOW)
    for line in failed:
        print('CHECK Vision failed on', line)
    print(f'{read} columns read, {kept} read before, in ocr/')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
