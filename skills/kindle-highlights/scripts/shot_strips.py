#!/usr/bin/env python3
"""Cut the highlighted parts of Kindle page screenshots into clean strips, and crop the images inside them.

Run from the RUN DIRECTORY, which holds the screenshots of the Mac Kindle app, one file per screen, each name ending in
its number, such as screenshots/page-0066.jpg:

    python3 shot_strips.py probe [--shots 'screenshots/*.jpg'] [--force]   # measures the pages and writes shots.json
    python3 shot_strips.py cut                                             # writes strips/, crops/, strips.json and captures.json

It needs numpy, scipy and Pillow, and Kindle's dark page theme. In that theme the text is lighter than the highlight,
while the ink of an equation, a code listing or a figure is darker than it, because each is an image whose white
background takes the highlight's colour. That difference is how the script tells an image from the text around it. The
light theme draws both in black, so probe stops on a light page.

probe writes shots.json for a person to check:

  shots       the pattern that finds the screenshots
  skip        screen numbers to leave out
  colors      each highlight colour, as red, green and blue
  columns     each text column's name, one capital letter, with its left and right edge in pixels
  top, bottom the rows that the highlights on the sampled screens lie between
  text        the brightness of the text, 0 to 255
  scale       the size of a screen beside the 3024-pixel one that every distance here was measured on

cut writes one strip per screen and column, named for them, such as strips/0066L.png. A strip holds only the highlighted
parts, in black on white. Each image inside it gets an id, such as 0066L2, a red label and a red box, and its own file,
crops/0066L2.png. A small crop also gets a copy at twice its size, crops/large/0066L2.png, for reading. A screen whose
strips repeat the screen before it is left out and named, because it means a page turn that did nothing. captures.json holds
the size and time of every screen, those without a highlight too, so that shot_ocr.py can tell a screen that came later.

probe looks at about 40 screens, so cut checks every screen again. It stops where two screens differ in size. It prints a
CHECK line and exits 1 for a light page, for a strong colour that no strip covers, such as a highlight in a second colour or
below the measured rows, and for an image that reaches outside its column. Cutting again is safe under transcriptions: it
stops, and changes nothing, when a strip that is already transcribed would change. strips/ and crops/ belong to it, so it
removes each strip or image there that it did not make, and names up to nine.

Both steps refuse to run inside a git repository, because everything they write shows a copyrighted book.
"""
import argparse
import filecmp
import glob
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from scipy import ndimage as nd
except ImportError as e:
    sys.exit(f'{e.name} is missing: install numpy, scipy and Pillow, such as in a virtual environment in the run directory')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import outside_git, transcriptions  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

BASE_WIDTH = 3024  # the screen width, in pixels, that the distances below were measured on
LABEL = 150        # the margin at a strip's left that holds the ids
STRONG = 30        # how far apart a highlight's channels are at least, where grey text and paper have none


def load(path):
    return np.asarray(Image.open(path).convert('RGB')).astype(np.int16)


def screens(cfg):
    """Return [(number, path)] for the screenshots, in order. The number is the last run of digits in the name."""
    out, form = {}, None
    for path in sorted(glob.glob(cfg['shots'])):
        m = re.fullmatch(r'(.*?)(\d+)(\D*)', os.path.splitext(os.path.basename(path))[0])
        if not m:
            sys.exit(f'{path} has no number in its name, so its place in the book is unknown')
        form = form or (m[1], m[3])
        if (m[1], m[3]) != form:  # a copy, such as page-0003 (1).png, would sort as screen 1
            sys.exit(f'{path} is not named like the screens before it, which are {form[0]}<number>{form[1]}. Rename it, move it '
                     'away, or give --shots a pattern that leaves it out.')
        n = int(m[2])
        if n in out:
            sys.exit(f'{path} and {out[n]} both have the number {n}')
        out[n] = path
    if not out:
        sys.exit(f"no screenshot matches {cfg['shots']}")
    return [(n, out[n]) for n in sorted(out) if n not in set(cfg.get('skip', []))]


def stamps(cfg):
    """Return {path: [size, time of the last change]} for the screenshots. Opening or renaming one changes neither number."""
    return {path: [os.stat(path).st_size, os.stat(path).st_mtime_ns] for _, path in screens(cfg)}


def low(im):
    return np.minimum(np.minimum(im[..., 0], im[..., 1]), im[..., 2])  # several times faster than im.min(2)


def high(im):
    return np.maximum(np.maximum(im[..., 0], im[..., 1]), im[..., 2])


def near(im, color):
    """Return where a pixel is close to a highlight colour, and as strongly coloured, so grey never counts."""
    chroma = max(color) - min(color)
    hit = high(im) - low(im) > 0.65 * chroma
    # the weakest channel of a dark highlight varies most from screen to screen
    for c, value in enumerate(color):
        hit &= abs(im[..., c] - value) < (30 if value == min(color) else 16)
    return hit


def probe(shots, every=None):
    files = screens({'shots': shots})
    every = every or max(1, len(files) // 40)
    seen, light, brightness, size = Counter(), [], [], None
    sample = files[::every]
    for n, path in sample:
        im = load(path)
        if size and im.shape != size:
            sys.exit(f'{path} is {im.shape[1]}x{im.shape[0]} pixels and an earlier screen is {size[1]}x{size[0]}. '
                     'Capture every screen at one window size.')
        size = im.shape
        im = im[::3, ::3]  # a ninth of the pixels is plenty to tell colours by
        lum = im.mean(2)
        if np.median(lum) > 128:
            light.append(n)
            continue
        strong = im[(high(im) - low(im) > STRONG)]
        steps, times = np.unique(strong // 8 @ np.array([1024, 32, 1]), return_counts=True)
        seen.update({(int(c) >> 10, int(c) >> 5 & 31, int(c) & 31): int(t) for c, t in zip(steps, times)})
        ink = lum[lum > 120]
        if ink.size:
            brightness.append(np.percentile(ink, 75))
    if light:
        sys.exit(f'screen {light[0]} has a light page. Set the Kindle app to its dark page theme and capture again, because '
                 'the images inside a highlight can be told from its text only there.')
    if not seen:
        sys.exit('no highlight colour found: are the highlights visible in the screenshots? A very muted one is not told '
                 'from grey, so write shots.json by hand for it.')
    total, colors = sum(seen.values()), []
    while seen and len(colors) < 8:
        peak = max(seen, key=seen.get)
        # everything within two steps of the peak is the same colour, so the mean is weighted by how often each occurs
        same = {c: k for c, k in seen.items() if max(abs(a - b) for a, b in zip(c, peak)) <= 2}
        share = sum(same.values()) / total
        if share < 0.002:
            break
        mean = [round(sum(c[i] * k for c, k in same.items()) / sum(same.values()) * 8 + 4) for i in range(3)]
        colors.append((mean, share))
        for c in same:
            del seen[c]
    main_color = colors[0][0]
    with ProcessPoolExecutor() as pool:
        counts = list(pool.map(profile, [path for _, path in sample], [main_color] * len(sample)))
    xs, ys = sum(c[0] for c in counts), sum(c[1] for c in counts)
    width, scale = size[1], size[1] / BASE_WIDTH
    cols = spans(xs, 20, 0.01 * width)
    whole = sum(int(xs[a:b].sum()) for a, b in cols)
    cols = [(a, b) for a, b in cols if xs[a:b].sum() > 0.02 * whole]
    rows = spans(ys, 20, size[0])
    if not cols or not rows:
        sys.exit('the highlight covers too little of the sampled screens to measure the columns. Write shots.json by hand.')
    names = 'LR' if len(cols) == 2 else 'ABCDEFGH'
    pad = round(8 * scale)
    cfg = {'shots': shots, 'skip': [], 'colors': [main_color],
           'columns': {names[i]: [max(0, a - pad), min(width, b + pad)] for i, (a, b) in enumerate(cols[:8])},
           'top': max(0, rows[0][0] - pad), 'bottom': min(size[0], rows[-1][1] + pad),
           'text': round(float(np.median(brightness))) if brightness else 170, 'scale': round(scale, 3)}
    return cfg, colors, len(files), len(sample)


def profile(path, color):
    """Return how many pixels of a highlight colour each column and each row of a screen holds."""
    hit = near(load(path), color)
    return hit.sum(0), hit.sum(1)


def spans(counts, least, gap):
    """Return the (start, end) runs where counts is above least, joining runs that are closer than gap."""
    on, out = np.where(counts > least)[0], []
    for i in on:
        if out and i - out[-1][1] <= gap:
            out[-1][1] = int(i) + 1
        else:
            out.append([int(i), int(i) + 1])
    return [tuple(s) for s in out]


def join(boxes):
    """Merge boxes that touch, so an equation cut in two by a tall bracket is one image again."""
    boxes, again = [list(b) for b in boxes], True
    while again:
        again = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] < b[2] + 3 and b[0] < a[2] + 3 and a[1] < b[3] + 3 and b[1] < a[3] + 3:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del boxes[j]
                    again = True
                    break
            if again:
                break
    return boxes


def close(mask, length, axis):
    """Fill the gaps shorter than length along one axis. The same result as scipy's binary_closing, about ten times faster."""
    grown = nd.maximum_filter1d(mask.astype(np.uint8), length, axis, mode='constant')
    return nd.minimum_filter1d(grown, length, axis, mode='constant', origin=-1 if length % 2 == 0 else 0)


def highlighted(im, cfg):
    """Return where a screen shows any of the highlight colours, between the header and the footer."""
    hit = np.zeros(im.shape[:2], bool)
    rows = slice(cfg['top'], cfg['bottom'])
    for color in cfg['colors']:
        hit[rows] |= near(im[rows], color)
    return hit


def regions(lum, hit, cfg):
    """Return (region, level, boxes): the highlighted pixels, the highlight's own brightness at each, and each image's box."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    # a closing bridges the letters inside a line, so the highlight behind a line is one piece
    side = px(40)
    H = close(np.pad(hit, ((0, 0), (side, side))), px(31), 1)[:, side:-side]
    H = nd.maximum_filter(nd.minimum_filter(H, 3, mode='constant'), 3, mode='constant').astype(bool)
    label, _ = nd.label(H)
    region, level, boxes = np.zeros(lum.shape, bool), np.ones(lum.shape), []
    for k, s in enumerate(nd.find_objects(label), 1):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        m = label[s] == k
        if h < px(18) or w < px(8) or m.sum() < 150 * cfg['scale'] ** 2:
            continue
        # closing upwards too fills tall symbols, such as a large bracket that cuts the highlight in two
        p = close(np.pad(m, px(30)), px(47), 0).astype(bool)
        filled = nd.binary_fill_holes(p)[px(30):-px(30), px(30):-px(30)]
        own = lum[s][m & hit[s]]
        base = float(np.median(own)) if own.size else 1.0
        region[s] |= filled
        level[s][filled] = base
        dark = (filled & (lum[s] < 0.75 * base)).sum()
        light = (filled & (lum[s] > base + 0.4 * (cfg['text'] - base))).sum()
        if dark >= 40 * cfg['scale'] ** 2 and light < 0.15 * dark:
            boxes.append([s[1].start, s[0].start, s[1].stop, s[0].stop, base])
    for b in join([b[:4] for b in boxes]):
        base = next(q[4] for q in boxes if b[0] <= q[0] < b[2] and b[1] <= q[1] < b[3])
        part = (slice(b[1], b[3]), slice(b[0], b[2]))
        region[part], level[part] = True, base
    return region, level, join([b[:4] for b in boxes])


def on_white(lum, region, level, text):
    """Draw both kinds of ink in black on white: the light text and the dark ink of an image."""
    d = lum - level
    grey = np.where(d < 0, 255 * lum / level, 255 - np.clip(d - 4, 0, None) * 255 / np.maximum(1, 0.8 * (text - level)))
    grey = np.clip(grey, 0, 255)
    grey[~region] = 255
    return grey.astype('uint8')


def uncolored(im, hit, cfg):
    """Return the light blocks that sit between two highlighted parts of one column, or between one and the column's end.
    A figure that keeps its own background can be inside a highlight and take none of its colour, and then no strip shows it."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    out = []
    for name, (x0, x1) in cfg['columns'].items():
        bright = (low(im[cfg['top']:cfg['bottom'], x0:x1]) > 100) & ~hit[cfg['top']:cfg['bottom'], x0:x1]
        solid = nd.minimum_filter(bright, (px(8), px(40)), mode='constant')
        label, _ = nd.label(close(close(bright, 5, 0), 5, 1))
        rows = np.where(hit[cfg['top']:cfg['bottom'], x0:x1].sum(1) > px(40))[0]
        for k, s in enumerate(nd.find_objects(label), 1):
            y0, y1 = s[0].start, s[0].stop
            if y1 - y0 < px(30) or s[1].stop - s[1].start < px(40) or not solid[s].any():
                continue  # small, or text, whose letters leave no patch this wide without a gap
            above, below = rows[rows < y0], rows[rows >= y1]
            above, below = above.size and y0 - above.max() < px(150), below.size and below.min() - y1 < px(150)
            text = bright.sum(1) > px(10)  # at a column's end the highlight can go on in the next column
            if (above or not text[:max(0, y0 - px(4))].any()) and (below or not text[y1 + px(4):].any()) and (above or below):
                out.append((name, y0 + cfg['top'], y1 + cfg['top']))
    return out


def uncovered(im, region, cfg):
    """Return the (first row, last row, colour) of each strongly coloured block that no strip of this screen shows. A highlight
    has wide solid patches above and below its letters, and coloured letters, such as a link's, have none."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    shown = np.zeros(region.shape, bool)
    for x0, x1 in cfg['columns'].values():
        shown[:, x0:x1] = region[:, x0:x1]
    shown = nd.maximum_filter(shown, px(25), mode='constant')  # the soft edge of a highlight is no finding
    stray = (high(im) - low(im) > STRONG) & ~shown
    if stray.sum() < 600 * cfg['scale'] ** 2:
        return []
    solid = nd.minimum_filter(stray, (px(6), px(60)), mode='constant')
    label, _ = nd.label(close(close(stray, px(31), 1), px(9), 0))
    out = []
    for k, s in enumerate(nd.find_objects(label), 1):
        if s[0].stop - s[0].start >= px(18) and s[1].stop - s[1].start >= px(30) and solid[s].any():
            own = im[s][stray[s] & (label[s] == k)]
            out.append((s[0].start, s[0].stop, [int(v) for v in np.median(own, 0)]))
    return out


def cut(job):
    """Return (number, strips, light blocks, faults) for one screen. Nothing is written here, so a repeat leaves no file."""
    n, path, cfg = job
    im = load(path)
    if np.median(im[::9, ::9].mean(2)) > 128:
        return n, [], [], ['has a light page, so nothing was cut from it']
    hit = highlighted(im, cfg)
    lum, out, faults = im.mean(2), [], []
    region, level, boxes = regions(lum, hit, cfg)
    stray = uncovered(im, region, cfg)
    if stray:
        faults.append('has colour that no strip shows, at ' + ', '.join(f'rows {a}-{b} {color}' for a, b, color in stray))
    past = clipped(im, cfg)
    if past:
        faults.append('has the highlight colour past the measured edges, at rows {}-{} and pixels {}-{} across, so a strip may '
                      'cut text off.'.format(*past))
    if region.any():
        slack = 20 * cfg['scale']
        for b in boxes:
            if not any(x0 - slack <= b[0] and b[2] <= x1 + slack for x0, x1 in cfg['columns'].values()):
                faults.append(f'has, at rows {b[1]}-{b[3]}, an image that reaches outside its column, so its strip cuts it '
                              'and it may have no crop')
        grey = on_white(lum, region, level, cfg['text'])
        for name, (x0, x1) in cfg['columns'].items():
            rows = spans(region[:, x0:x1].any(1).astype(int), 0, 1)
            rows = [r for r in rows if r[1] - r[0] >= round(12 * cfg['scale'])]
            if not rows:
                continue
            mine = sorted((b for b in boxes if x0 <= (b[0] + b[2]) / 2 < x1), key=lambda b: (b[1], b[0]))
            ids = [(f'{n:04d}{name}{k}', [int(v) for v in b]) for k, b in enumerate(mine, 1)]
            text = region[:, x0:x1] & (lum[:, x0:x1] > level[:, x0:x1] + 0.4 * (cfg['text'] - level[:, x0:x1]))
            for _, b in ids:
                text[b[1]:b[3], max(0, b[0] - x0):max(0, b[2] - x0)] = False
            out.append((f'{n:04d}{name}', *draw(grey, rows, ids, x0, x1), ids,
                        [grey[b[1]:b[3], b[0]:b[2]] for _, b in ids], int(text.sum())))
    return n, out, uncolored(im, hit, cfg), faults


def draw(grey, rows, ids, x0, x1):
    """Stack a column's highlighted rows with small gaps, and mark each image in red in the margin."""
    y, at = 10, []
    for a, b in rows:
        at.append((a, b, y))
        y += b - a + 14
    strip = Image.new('RGB', (x1 - x0 + LABEL, y + 10), 'white')
    pen, font = ImageDraw.Draw(strip), ImageFont.load_default(26)
    for a, b, top in at:
        strip.paste(Image.fromarray(grey[a:b, x0:x1]).convert('RGB'), (LABEL, top))
    clean = hashlib.md5(strip.tobytes(), usedforsecurity=False).hexdigest()  # taken before the ids, which hold the screen number
    for name, b in ids:
        for a, end, top in at:
            if a <= b[1] < end:
                yy = top + b[1] - a
                pen.text((6, yy + 4), name, fill='red', font=font)
                pen.rectangle((LABEL + b[0] - x0 - 2, yy - 2, LABEL + b[2] - x0 + 2, yy + b[3] - b[1] + 2), outline='red')
                break
    return strip, clean


def clipped(im, cfg):
    """Return (first row, last row, first column, last column) of the highlight colour past the measured rows and columns, or
    None. probe measures a sample of the screens, so a highlight on another can reach further, and its strip loses the rest."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    past = np.zeros(im.shape[:2], bool)
    for color in cfg['colors']:
        past |= near(im, color)
    for x0, x1 in cfg['columns'].values():
        past[cfg['top']:cfg['bottom'], x0:x1] = False
    ys, xs = np.where(nd.minimum_filter(past, px(5), mode='constant'))
    return (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())) if ys.size else None


def swap(table):
    """Put the strips and crops just cut in the place of the last cut's, unless a transcribed strip would change. Each file
    replaces the one before it in one step, so a cut that is interrupted here can be run again. strips/ and crops/ belong to
    cut, so a file there that is named like a strip or an image, and that this cut did not make, goes."""
    done = set(transcriptions()) if glob.glob('batches/*.md') else set()
    now = {s['name']: [i for i, _ in s['crops']] for s in table}

    def kept(name):
        had = {os.path.basename(p)[:-4] for p in glob.glob(f'crops/{name}*.png')}
        return name in now and had == set(now[name]) and all(
            os.path.exists(p) and filecmp.cmp(p, f'cut-new/{p}', shallow=False)
            for p in [f'strips/{name}.png'] + [f'crops/{i}.png' for i in had])
    moved = sorted(name for name in done if not kept(name))
    if moved:
        shutil.rmtree('cut-new')
        sys.exit(f'nothing was changed, because these strips are transcribed and their images would change or are gone: {moved}. '
                 'Undo the edit to shots.json, or bring the images back. To cut them anew, first take their text out of '
                 'batches/*.md, and transcribe them again.')
    fresh = {os.path.relpath(os.path.join(folder, name), 'cut-new') for folder, _, names in os.walk('cut-new') for name in names}
    for path in sorted(fresh):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.replace(os.path.join('cut-new', path), path)
    gone = []
    for folder in ('strips', 'crops', 'crops/large'):  # so no stale strip is left to transcribe
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if re.fullmatch(r'\d{4,}[A-Z]\d*\.png', name) and f'{folder}/{name}' not in fresh:
                os.remove(f'{folder}/{name}')
                gone.append(f'{folder}/{name}')
    if gone:
        print(f"removed {len(gone)} files that this cut did not make: {', '.join(gone[:9])}{', …' * (len(gone) > 9)}")
    shutil.rmtree('cut-new')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=('probe', 'cut'))
    ap.add_argument('--shots', default='screenshots/*.jpg', help='probe: the pattern that finds the screenshots')
    ap.add_argument('--every', type=int, help='probe: sample one screen in this many (default: about 40 screens in all)')
    ap.add_argument('--force', action='store_true', help='probe: replace shots.json')
    o = ap.parse_args()
    outside_git('.')
    if o.step == 'probe':
        if os.path.exists('shots.json') and not o.force:
            sys.exit('shots.json exists, and may hold values set by hand: pass --force to measure again and replace it')
        cfg, colors, files, sampled = probe(o.shots, o.every)
        write_text('shots.json', json.dumps(cfg, indent=1) + '\n')
        print(f'{files} screenshots, {sampled} sampled')
        for color, share in colors:
            print(f'  colour {color}: {share:.1%} of the coloured pixels')
        print(json.dumps(cfg))
        print('wrote shots.json with the first colour only. Add any other that is a highlight, then check the columns.')
        return 0
    if not os.path.exists('shots.json'):
        sys.exit('no shots.json here: run probe first, from the run directory')
    cfg = json.load(open('shots.json', encoding='utf-8'))
    if not cfg['columns'] or any(not re.fullmatch('[A-Z]', name) for name in cfg['columns']):
        sys.exit('each column in shots.json needs one capital letter as its name')
    old = json.load(open('strips.json', encoding='utf-8')) if os.path.exists('strips.json') else []
    odd = [i for s in old for i in [s['name'], *(i for i, _ in s['crops'])] if not re.fullmatch(r'\d{4,}[A-Z]\d*', i)]
    if odd:
        sys.exit(f'strips.json was not written by this script: {odd[0]!r} is no strip or image id')
    files, table, before, repeats, white, faults, seen = screens(cfg), [], None, [], [], [], {}
    sizes, made = {}, stamps(cfg)  # taken before the cut, so that a screen captured during it counts as a later one
    for n, path in files:
        with Image.open(path) as im:
            sizes.setdefault(im.size, []).append(n)
    if len(sizes) > 1:
        sys.exit('the screens differ in size, and one shots.json fits one size: ' + ', '.join(
            f'{w}x{h} on {len(ns)} screens, the first {ns[0]}' for (w, h), ns in sizes.items()))
    shutil.rmtree('cut-new', ignore_errors=True)  # what an interrupted cut left
    os.makedirs('cut-new/strips')
    os.makedirs('cut-new/crops/large')
    with ProcessPoolExecutor() as pool:
        for n, strips, blocks, wrong in pool.map(cut, [(n, path, cfg) for n, path in files]):
            faults += [f'screen {n} {w}' for w in wrong]
            digest = [s[2] for s in strips]
            if strips and digest == before:
                repeats.append(n)
                continue
            before = digest
            white += [f'{n:04d}{name} rows {a}-{b}' for name, a, b in blocks]
            for name, strip, clean, ids, crops, ink in strips:
                if clean in seen:
                    print(f'strip {name} repeats {seen[clean]}, which is not the screen before it: look at both')
                seen[clean] = name
                strip.save(f'cut-new/strips/{name}.png')
                for (i, _), crop in zip(ids, crops):
                    small = Image.fromarray(crop)
                    small.save(f'cut-new/crops/{i}.png')
                    if max(small.size) <= 800:
                        small.resize((small.width * 2, small.height * 2), Image.LANCZOS).save(f'cut-new/crops/large/{i}.png')
                table.append({'name': name, 'screen': files_path(files, n), 'size': strip.size, 'crops': ids, 'ink': ink})
    for line in faults:
        print('CHECK', line)
    if any('colour that' in line for line in faults):
        print('Look at each of those screens. A picture in colour is nothing to fix. For a highlight, correct colors, columns, '
              'top or bottom in shots.json and cut again.')
    if not table:
        shutil.rmtree('cut-new')
        sys.exit('no highlight found on any screen: check the colours in shots.json')
    swap(table)
    write_text('captures.json', json.dumps(made, indent=0) + '\n')
    write_text('strips.json', json.dumps(table, indent=0) + '\n')
    numbers = [n for n, _ in files]
    gaps = sorted(set(range(numbers[0], numbers[-1] + 1)) - set(numbers) - set(cfg.get('skip', [])))
    area = sum(s['size'][0] * s['size'][1] for s in table)
    print(f"{len(files)} screens, {len(table)} strips, {sum(len(s['crops']) for s in table)} images, "
          f'about {area / 750 / 1000:.0f}k tokens to read')
    if gaps:
        print(f'MISSING screen numbers: {gaps}')
    if repeats:
        print(f'left out as repeats of the screen before: {repeats}. Check that the text runs on from the screen before '
              'each run of them to the screen after it.')
    for w in white:
        print(f'light block beside highlighted text, which no strip shows: {w}')
    return 1 if faults else 0


def files_path(files, n):
    return next(path for m, path in files if m == n)


if __name__ == '__main__':
    sys.exit(main())
