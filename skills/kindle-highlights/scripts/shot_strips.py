#!/usr/bin/env python3
"""Cut the highlighted parts of Kindle page screenshots into clean strips, and crop the images inside them.

Run from the RUN DIRECTORY, which holds the screenshots of the Mac Kindle app, one file per screen, each name ending in
its number, such as screenshots/page-0066.jpg:

    python3 shot_strips.py probe [--shots 'screenshots/*.jpg'] [--force]   # measures the pages and writes shots.json
    python3 shot_strips.py cut [--force]                                   # writes strips/, crops/ and strips.json

It needs numpy, scipy and Pillow, and Kindle's dark page theme. In that theme the text is lighter than the highlight,
while the ink of an equation, a code listing or a figure is darker than it, because each is an image with a clear
background. That difference is how the script tells an image from the text around it. The light theme draws both in
black, so probe stops on a light page.

probe writes shots.json for a person to check:

  shots       the pattern that finds the screenshots
  skip        screen numbers to leave out
  colors      each highlight colour, as red, green and blue
  columns     each text column's name, one capital letter, with its left and right edge in pixels
  top, bottom the rows between the page header and the footer
  text        the brightness of the text, 0 to 255
  scale       the size of a screen beside the 3024-pixel one that every distance here was measured on

cut writes one strip per screen and column, named for them, such as strips/0066L.png. A strip holds only the highlighted
parts, in black on white. Each image inside it gets an id, such as 0066L2, a red label and a red box, and its own file,
crops/0066L2.png. A screen whose strips repeat the screen before it is left out and named, because it means a page turn
that did nothing.
"""
import argparse
import glob
import hashlib
import json
import os
import re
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

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

BASE_WIDTH = 3024  # the screen width, in pixels, that the distances below were measured on
LABEL = 150        # the margin at a strip's left that holds the ids


def load(path):
    return np.asarray(Image.open(path).convert('RGB')).astype(np.int16)


def screens(cfg):
    """Return [(number, path)] for the screenshots, in order. The number is the last run of digits in the name."""
    out = {}
    for path in sorted(glob.glob(cfg['shots'])):
        m = re.search(r'(\d+)\D*$', os.path.splitext(os.path.basename(path))[0])
        if not m:
            sys.exit(f'{path} has no number in its name, so its place in the book is unknown')
        n = int(m.group(1))
        if n in out:
            sys.exit(f'{path} and {out[n]} both have the number {n}')
        out[n] = path
    if not out:
        sys.exit(f"no screenshot matches {cfg['shots']}")
    return [(n, out[n]) for n in sorted(out) if n not in set(cfg.get('skip', []))]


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
        strong = im[(high(im) - low(im) > 40)]
        steps, times = np.unique(strong // 8 @ np.array([1024, 32, 1]), return_counts=True)
        seen.update({(int(c) >> 10, int(c) >> 5 & 31, int(c) & 31): int(t) for c, t in zip(steps, times)})
        ink = lum[lum > 120]
        if ink.size:
            brightness.append(np.percentile(ink, 75))
    if light:
        sys.exit(f'screen {light[0]} has a light page. Set the Kindle app to its dark page theme and capture again, because '
                 'the images inside a highlight can be told from its text only there.')
    if not seen:
        sys.exit('no highlight colour found: are the highlights visible in the screenshots?')
    total, colors = sum(seen.values()), []
    while seen and len(colors) < 6:
        peak = max(seen, key=seen.get)
        # everything within two steps of the peak is the same colour, so the mean is weighted by how often each occurs
        same = {c: k for c, k in seen.items() if max(abs(a - b) for a, b in zip(c, peak)) <= 2}
        share = sum(same.values()) / total
        if share < 0.05:
            break
        colors.append(([round(sum(c[i] * k for c, k in same.items()) / sum(same.values()) * 8 + 4) for i in range(3)], share))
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
    """Return the white blocks that sit between two highlighted parts of one column. A figure with a white background can
    be inside a highlight and take none of its colour, and then no strip shows it."""
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    out = []
    for name, (x0, x1) in cfg['columns'].items():
        white = close(close(low(im[cfg['top']:cfg['bottom'], x0:x1]) > 225, 5, 0), 5, 1)
        label, _ = nd.label(white)
        rows = np.where(hit[cfg['top']:cfg['bottom'], x0:x1].sum(1) > px(40))[0]
        for k, s in enumerate(nd.find_objects(label), 1):
            y0, y1 = s[0].start, s[0].stop
            if y1 - y0 < px(30) or s[1].stop - s[1].start < px(40) or (label[s] == k).mean() < 0.4:
                continue
            above, below = rows[rows < y0], rows[rows >= y1]
            if above.size and below.size and y0 - above.max() < px(150) and below.min() - y1 < px(150):
                out.append((name, y0 + cfg['top'], y1 + cfg['top']))
    return out


def cut(job):
    """Return (number, strips, white blocks) for one screen. Nothing is written here, so a repeat leaves no file."""
    n, path, cfg = job
    im = load(path)
    hit = highlighted(im, cfg)
    if not hit.any():
        return n, [], []
    lum, out = im.mean(2), []
    region, level, boxes = regions(lum, hit, cfg)
    if region.any():
        grey = on_white(lum, region, level, cfg['text'])
        for name, (x0, x1) in cfg['columns'].items():
            rows = spans(region[:, x0:x1].any(1).astype(int), 0, 1)
            rows = [r for r in rows if r[1] - r[0] >= round(12 * cfg['scale'])]
            if not rows:
                continue
            mine = sorted((b for b in boxes if x0 <= (b[0] + b[2]) / 2 < x1), key=lambda b: (b[1], b[0]))
            ids = [(f'{n:04d}{name}{k}', [int(v) for v in b]) for k, b in enumerate(mine, 1)]
            out.append((f'{n:04d}{name}', *draw(grey, rows, ids, x0, x1), ids,
                        [grey[b[1]:b[3], b[0]:b[2]] for _, b in ids]))
    return n, out, uncolored(im, hit, cfg)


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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=('probe', 'cut'))
    ap.add_argument('--shots', default='screenshots/*.jpg', help='probe: the pattern that finds the screenshots')
    ap.add_argument('--every', type=int, help='probe: sample one screen in this many (default: about 40 screens in all)')
    ap.add_argument('--force', action='store_true', help='probe: replace shots.json. cut: cut again under transcriptions')
    o = ap.parse_args()
    if o.step == 'probe':
        if os.path.exists('shots.json') and not o.force:
            sys.exit('shots.json exists, and may hold values set by hand: pass --force to measure again and replace it')
        cfg, colors, files, sampled = probe(o.shots, o.every)
        write_text('shots.json', json.dumps(cfg, indent=1) + '\n')
        print(f'{files} screenshots, {sampled} sampled')
        for color, share in colors:
            print(f'  colour {color}: {share:.0%} of the coloured pixels')
        print(json.dumps(cfg))
        print('wrote shots.json with the first colour only. Add any other that is a highlight, then check the columns.')
        return
    if not os.path.exists('shots.json'):
        sys.exit('no shots.json here: run probe first, from the run directory')
    cfg = json.load(open('shots.json', encoding='utf-8'))
    if glob.glob('batches/*.md') and not o.force:
        sys.exit('batches/ holds transcriptions, which name the images by id. Cutting again can move the ids. Pass --force '
                 'when shots.json has not changed, or move the transcriptions away.')
    if not cfg['columns'] or any(not re.fullmatch('[A-Z]', name) for name in cfg['columns']):
        sys.exit('each column in shots.json needs one capital letter as its name')
    if os.path.exists('strips.json'):  # remove what the last cut wrote, so no stale strip is left to transcribe
        for s in json.load(open('strips.json', encoding='utf-8')):
            for path in [f"strips/{s['name']}.png"] + [f'crops/{i}.png' for i, _ in s['crops']]:
                if os.path.exists(path):
                    os.remove(path)
    os.makedirs('strips', exist_ok=True)
    os.makedirs('crops', exist_ok=True)
    files, table, before, repeats, white, seen = screens(cfg), [], None, [], [], {}
    with ProcessPoolExecutor() as pool:
        for n, strips, blocks in pool.map(cut, [(n, path, cfg) for n, path in files]):
            digest = [s[2] for s in strips]
            if strips and digest == before:
                repeats.append(n)
                continue
            before = digest
            white += [f'{n:04d}{name} rows {a}-{b}' for name, a, b in blocks]
            for name, strip, clean, ids, crops in strips:
                if clean in seen:
                    print(f'strip {name} repeats {seen[clean]}, which is not the screen before it: look at both')
                seen[clean] = name
                strip.save(f'strips/{name}.png')
                for (i, _), crop in zip(ids, crops):
                    Image.fromarray(crop).save(f'crops/{i}.png')
                table.append({'name': name, 'screen': files_path(files, n), 'size': strip.size, 'crops': ids})
    if not table:
        sys.exit('no highlight found on any screen: check the colours in shots.json')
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
        print(f'white block inside a highlight, which no strip shows: {w}')


def files_path(files, n):
    return next(path for m, path in files if m == n)


if __name__ == '__main__':
    main()
