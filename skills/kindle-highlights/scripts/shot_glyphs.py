"""Read a book's columns letter by letter, from the shapes of its letters. shot_passages.py uses it.

Kindle draws a letter the same way each time it appears, so the ink itself is a second reader beside Vision. This module
cuts each column into rows and each row into shapes, and groups the equal shapes of the whole book. Vision's readings then
name each group by majority: when 2,000 equal shapes were read as e and one as c, all 2,001 are an e. That corrects a slip
in one word from every other place the letter stands, and it tells apart what Vision mixes up, such as a hyphen and a dash,
an opening and a closing quote, or an upright and an italic letter, because their shapes differ.

    columns(cfg)       reads each ocr/<column>.json with its capture, and returns the columns with their rows and shapes
    learn(columns)     names every shape, and fills in each row's `letters`
"""
import difflib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shot_ocr import cleaned, state, strips  # noqa: E402
from shot_strips import highlighted, load, nd, np, screens, spans  # noqa: E402

WIDE, UP, DOWN = 64, 56, 24  # the window a shape is compared in: its width, and the rows above and below the baseline
PITCH = 48.5                 # the distance between two lines of body text. Like the window, in pixels of a 3024-pixel screen
SLOPE = 0.03                 # how much more an italic word leans than an upright one at least, as slants() measures it
SAME = 0.06                  # how much two drawings of one letter differ at most, as a share of their ink
PLAIN = {'“': "''", '”': "''", '"': "''", '‘': "'", '’': "'", '`': "'", '´': "'", '—': '-', '–': '-', '−': '-', '…': '...'}


def plain(text):
    """Return a reading with every quote and dash in one form, because only the ink tells which one it is."""
    return ''.join(PLAIN.get(c, c) for c in text)


def pieces(grey, px):
    """Return the connected pieces of ink, each as [x, y, width, height, ink], and the boxes of those too large for a letter."""
    dark = 255 - grey.astype(int)
    label, _ = nd.label(dark > 110, structure=np.ones((3, 3)))
    out, large = [], []
    for k, s in enumerate(nd.find_objects(label), 1):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        if h > px(200) or w > px(400):
            large.append([s[1].start, s[0].start, w, h])
        if h > px(200) or w > px(400) or h * w < 6:
            continue
        own = np.where(label[s] == k, dark[s], 0)
        if own.sum() >= 800:
            out.append([s[1].start, s[0].start, w, h, own.astype(np.uint8)])
    return out, large


def baselines(found, px):
    """Return the row of pixels that each line of text stands on. Most letters end there, so it is a peak of their ends."""
    ends = np.zeros(max((y + h for _, y, _, h, _ in found), default=0) + 3)
    for _, y, _, h, _ in found:
        if px(12) <= h <= px(60):
            ends[y + h] += 1
    ends, out = np.convolve(ends, [1, 1, 1], 'same'), []
    while ends.max(initial=0) >= 1:
        at = int(ends.argmax())
        out.append(at)
        ends[max(0, at - px(26)):at + px(26) + 1] = 0
    return sorted(out)


def one_letter(a, b, px):
    """Return whether two pieces of ink are parts of one letter or sign."""
    across, least = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[2], b[2])
    down = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    upper, lower = sorted((a, b), key=lambda p: p[1])
    if down <= 1:  # one above the other, as in ;, = or an i. The dot of an italic one stands to the right
        return -down <= px(14) and across >= (0.3 if max(upper[2:4]) <= px(6) else 0.5) * least
    small, large = sorted((a, b), key=lambda p: p[2] * p[3])
    if max(small[2:4]) <= px(8):  # the dot of an i that touches the letter before it, as in di
        return across == small[2] and small[1] >= large[1] - px(5)
    if small[3] <= px(12):  # a quote mark can stand under the arm of an f or a T
        return False
    return across >= 0.35 * least and down >= 0.35 * small[3] and max(a[2], b[2]) <= px(24)  # the rings of %


def stacked(found, px):
    """Join the pieces that make up one letter, as in i, ;, = or %, and return the letters from left to right."""
    out = []
    for x, y, w, h, m in sorted(found, key=lambda p: p[0]):
        for o in out[-4:]:
            if one_letter(o, (x, y, w, h), px):
                x0, y0, x1, y1 = min(o[0], x), min(o[1], y), max(o[0] + o[2], x + w), max(o[1] + o[3], y + h)
                both = np.zeros((y1 - y0, x1 - x0), np.uint8)
                for a, b, c, d, q in (o, (x, y, w, h, m)):
                    view = both[b - y0:b - y0 + d, a - x0:a - x0 + c]
                    np.maximum(view, q, out=view)
                o[:] = [x0, y0, x1 - x0, y1 - y0, both]
                break
        else:
            out.append([x, y, w, h, m])
    return sorted(out, key=lambda p: p[0] + p[2] / 2)


def drawing(piece, base, px):
    """Return a shape as numbers to compare: its ink at half size, centred across and placed by its baseline. A letter can
    start between two pixels, so it is centred to a fraction of one. A shape larger than the window gives None."""
    x, y, w, h, m = piece
    wide, up, down = 2 * px(WIDE / 2), 2 * px(UP / 2), 2 * px(DOWN / 2)
    if base - y > up or y + h - base > down:
        return None
    m = m.astype(np.float32)
    off = wide / 2 - (m.sum(0) * np.arange(w)).sum() / m.sum()
    at = int(np.floor(off))
    if at < 0 or at + w + 1 > wide + 1:
        return None
    out = np.zeros((up + down, wide + 1), np.float32)
    row = slice(up - (base - y), up - (base - y) + h)
    out[row, at:at + w] += m * (1 - (off - at))
    out[row, at + 1:at + 1 + w] += m * (off - at)
    return out[:, :wide].reshape((up + down) // 2, 2, wide // 2, 2).mean((1, 3)).ravel()


def column(job):
    """Return one column: its rows from top to bottom, each with its shapes, its colour and Vision's readings."""
    name, path, boxes, cfg = job
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    read = json.load(open(f'ocr/{name}.json', encoding='utf-8'))
    im = load(path)
    hit = highlighted(im, cfg)
    x0, y0, x1, y1 = box = [cfg['columns'][name[-1]][0], cfg['top'], cfg['columns'][name[-1]][1], cfg['bottom']]
    if read.get('state') != state(im[y0:y1, x0:x1], box, cfg):
        return {'name': name, 'stale': True}
    grey, marks = cleaned(im[y0:y1, x0:x1], cfg)
    found, huge = ([[p[0] + x0, p[1] + y0, *p[2:]] for p in ps if not any(
        b[0] <= p[0] + x0 + p[2] / 2 < b[2] and b[1] <= p[1] + y0 + p[3] / 2 < b[3] for _, b in boxes)] for ps in pieces(grey, px))
    bases, rows = baselines(found, px), []
    large = [p for p in found if p[3] > px(60)]  # a drop capital, which stands beside two rows or more
    by = defaultdict(list)
    for p in found:
        near_to = min(bases, key=lambda b: abs(p[1] + p[3] / 2 - (b - px(12))), default=None)
        if near_to is not None and p[3] <= px(60) and near_to - px(44) < p[1] + p[3] / 2 < near_to + px(16):
            by[near_to].append(p)
    for base in bases:
        shapes = stacked(by[base], px)
        if not shapes:
            continue
        reads, seen = [], []
        for lines in read['readings'].values():
            mine = sorted((q for q in lines if abs((q['box'][1] + q['box'][3]) / 2 - (base - px(12))) < px(22)), key=lambda q: q['box'][0])
            reads.append(plain(' '.join(q['text'] for q in mine)))
            seen.append([(plain(w[0]), w[1], w[3]) for q in mine for w in q['words']  # a word that Vision placed nowhere has its line's box
                         if w[3] - w[1] <= px(34) * len(w[0]) + px(20)])
        band = hit[base - px(28):base + px(6), x0:x1].mean(0) > 0.1
        rows.append({'base': base, 'shapes': [tuple(int(v) for v in p[:4]) for p in shapes], 'reads': reads, 'seen': seen,
                     'drawings': [drawing(p, base, px) for p in shapes], 'lit': runs(band, x0, px)})
    for n in read['notes']:
        base = min(bases, key=lambda b: abs((n['box'][1] + n['box'][3]) / 2 - (b - px(16))), default=None)
        for row in rows:
            if row['base'] == base:
                row.setdefault('notes', []).append(n)
    lit = hit[y0:y1, x0:x1].sum(1) > px(12)
    used = {id(p) for ps in by.values() for p in ps} | {id(p) for p in large}
    lost = [tuple(int(v) for v in p[:4]) for p in found + huge if id(p) not in used and min(p[2:4]) > px(2)
            # a mark on the highlight that is in no row. A small one hides the colour under it, so the pixels round it count too
            and hit[max(0, p[1] - px(4)):p[1] + p[3] + px(4), max(0, p[0] - px(4)):p[0] + p[2] + px(4)].mean() > 0.3]
    return {'lost': lost, 'name': name, 'rows': rows, 'images': boxes, 'large': [tuple(int(v) for v in p[:4]) for p in large],
            'readings': read['readings'], 'height': [(a + y0, b + y0) for a, b in spans(lit, 0, 2)]}


def runs(band, x0, px):
    """Return the [start, end] of each stretch of highlight across a row. A letter hides the colour behind it, so stretches
    closer than a letter's width are one."""
    return [[int(a + x0), int(b + x0)] for a, b in spans(band, 0, px(14)) if b - a > px(5)]


def columns(cfg):
    """Return the columns of strips.json with what shot_ocr.py read, in reading order. Each has its `place` among all of the
    book's columns, which the screens that shots.json skips are not."""
    jobs = [(s['name'], s['screen'], s['crops'], cfg) for s in strips(cfg)]
    missing = [name for name, *_ in jobs if not os.path.exists(f'ocr/{name}.json')]
    if missing:
        sys.exit(f'{len(missing)} columns were not read, the first {missing[0]}: run shot_ocr.py')
    with ProcessPoolExecutor() as pool:
        out = list(pool.map(column, jobs, chunksize=4))
    stale = [c['name'] for c in out if c.get('stale')]
    if stale:
        sys.exit(f'{len(stale)} columns were read from another capture or with other settings, the first {stale[0]}: run '
                 'shot_strips.py cut and shot_ocr.py again')
    order = {f'{n:04d}': k for k, (n, _) in enumerate(screens(cfg))}
    for c in out:
        c['place'] = order[c['name'][:-1]] * len(cfg['columns']) + list(cfg['columns']).index(c['name'][-1])
    return out


def group(X, batch=1500):
    """Return (group of each drawing, the mean drawing of each group). Each drawing joins the nearest group within SAME, or
    starts one. Most drawings of a book are exact copies of an earlier one, so each is compared once."""
    first, copy_of, times = {}, np.zeros(len(X), int), []
    for i, x in enumerate(X):
        k = copy_of[i] = first.setdefault(x.tobytes(), len(first))
        if k == len(times):
            times.append([i, 0])
        times[k][1] += 1
    X, times = X[[i for i, _ in times]], np.array([n for _, n in times], np.float32)
    size = np.linalg.norm(X, axis=1)
    total, count = np.zeros((0, X.shape[1]), np.float32), np.zeros(0)

    def apart(a, a_size, b):
        b2 = (b ** 2).sum(1)
        return (a_size[:, None] ** 2 + b2[None] - 2 * a @ b.T) / (a_size[:, None] * np.sqrt(b2)[None])
    for i in range(0, len(X), batch):
        x, s, n = X[i:i + batch], size[i:i + batch], times[i:i + batch]
        left = np.arange(len(x))
        if len(count):
            d = apart(x, s, total / count[:, None])
            best = d.argmin(1)
            ok = d[left, best] < SAME
            np.add.at(total, best[ok], x[ok] * n[ok, None])
            np.add.at(count, best[ok], n[ok])
            left = left[~ok]
        while len(left):
            ok = apart(x[left], s[left], x[left[:1]])[:, 0] < SAME
            ok[0] = True
            total, count = np.vstack([total, n[left[ok]] @ x[left[ok]]]), np.append(count, n[left[ok]].sum())
            left = left[~ok]
    mean = total / count[:, None]
    near_to = np.concatenate([apart(X[i:i + 20000], size[i:i + 20000], mean).argmin(1) for i in range(0, len(X), 20000)])
    return near_to[copy_of], mean


def agreed(reads):
    """Return the text that most readings of a row share, letter by letter, starting from the one most like the others."""
    reads = [r for r in reads if r]
    if len(set(reads)) < 2:
        return reads[0] if reads else ''
    base = max(reads, key=lambda r: sum(difflib.SequenceMatcher(None, r, q, False).ratio() for q in reads))
    votes = [Counter() for _ in range(2 * len(base) + 1)]  # a letter of base at each odd place, the gap before it at the even one
    for r in reads:
        put = [''] * len(votes)
        for op, a, b, c, d in difflib.SequenceMatcher(None, base, r, False).get_opcodes():
            if op == 'insert':
                put[2 * a] = r[c:d]
            elif b - a == d - c:
                put[2 * a + 1:2 * b:2] = r[c:d]
            elif op == 'replace':
                put[2 * a + 1] = r[c:d]
        for vote, p in zip(votes, put):
            vote[p] += 1
    return ''.join(max(v, key=lambda t: (v[t], t == (base[i // 2] if i % 2 else ''))) for i, v in enumerate(votes))


def aligned(names, text):
    """Pair each shape of a row with letters of the agreed reading, both without spaces. names holds each shape's text, or
    None. Return [(start, end) in text, or None where the two disagree]."""
    line, owner = '', []
    for i, name in enumerate(names):
        name = name or '\0'
        line += name
        owner += [i] * len(name)
    spans = [None] * len(names)
    for op, a, b, c, d in difflib.SequenceMatcher(None, line, text, False).get_opcodes():
        if op == 'equal':
            for k in range(b - a):
                i = owner[a + k]
                spans[i] = (spans[i][0] if spans[i] else c + k, c + k + 1)
        elif op == 'replace' and b - a == d - c:
            for k in range(b - a):
                if names[owner[a + k]] is None:
                    spans[owner[a + k]] = (c + k, c + k + 1)
        elif op == 'replace' and all(names[owner[k]] is None for k in range(a, b)):
            spans[owner[a]] = (c, d)  # one shape for several letters, such as f and i drawn together, or several for one, as in ½
            for k in range(a + 1, b):
                spans[owner[k]] = (d, d)
    return spans


def learn(cols, px):
    """Name every shape. Each row gets `letters`, one entry per shape, as {'box', 'text', 'group', 'sure'}, and `gaps`, which
    says after which shapes Vision read a space. Return the groups, as {'text', 'count', 'mean', 'box'}."""
    X, where = [], []
    rows = [r for c in cols for r in c['rows']]
    for i, row in enumerate(rows):
        for k, d in enumerate(row['drawings']):
            if d is not None:
                X.append(d)
                where.append((i, k))
        row['text'] = agreed(row['reads'])
    if not X:
        sys.exit('no letter found in any column: check the columns, top and bottom in shots.json')
    of, mean = group(np.array(X, np.float32))
    groups = [{'text': None, 'count': 0, 'mean': m, 'boxes': []} for m in mean]
    member = [[None] * len(r['shapes']) for r in rows]
    for (i, k), g in zip(where, of):
        member[i][k] = int(g)
        groups[g]['count'] += 1
        x, y, w, h = rows[i]['shapes'][k]
        groups[g]['boxes'].append((w, h, rows[i]['base'] - y))
    for g in groups:  # width, height, and how far the top is above the baseline
        g['box'] = tuple(float(v) for v in np.median(np.array(g['boxes'] or [(0, 0, 0)]), 0))
        del g['boxes']
    for turn in range(4):
        votes = defaultdict(Counter)
        for row, mine in zip(rows, member):
            text = row['text'].replace(' ', '')
            if turn == 0:  # nothing has a name yet, so only a row with as many shapes as letters can vote
                if len(text) == len(mine):
                    for g, c in zip(mine, text):
                        if g is not None:
                            votes[g][c] += 1
                continue
            spans = aligned([groups[g]['text'] if g is not None else None for g in mine], text)
            for k in range(len(spans) - 1):  # letters that no shape has are part of a shape beside them, as in ff read as f
                a, b = spans[k], spans[k + 1]
                if a and b and a[0] < a[1] < b[0] < b[1] <= a[1] + 4:
                    spans[k], spans[k + 1] = (a[0], b[0]), (a[1], b[1])
            for g, span in zip(mine, spans):
                if span and span[0] < span[1] and g is not None:
                    votes[g][text[slice(*span)]] += 1
        for k, g in enumerate(groups):
            best = votes[k].most_common(1)
            total = sum(votes[k].values())
            g['text'] = best[0][0] if best and best[0][1] >= 3 and best[0][1] >= 0.8 * total else None
        wide = {}  # one shape can be two letters that touch, but not where one of them alone fills it
        for g in groups:
            if g['text'] and len(g['text']) == 1 and g['count'] > wide.get(g['text'], (0, 0))[0]:
                wide[g['text']] = g['count'], g['box'][0]
        for g in groups:
            alone = sum(wide.get(c, (0, 0))[1] for c in g['text'] or '')
            if g['text'] and len(g['text']) > 1 and g['text'].isalpha() and g['box'][0] < 0.6 * alone:
                g['text'] = None
    signs(groups, px)
    shaped = defaultdict(list)
    for g in groups:
        shaped[g['text']].append((float(g['mean'].sum()), g['box'][1]))

    def own_shape(c, g):  # whether the letter c has a shape of its own in the face of g. A bold I elsewhere is no such shape
        ink, tall = float(g['mean'].sum()), g['box'][1]
        return any(0.75 < a / ink < 1.33 and 0.8 < b / tall < 1.25 for a, b in shaped[c])
    for row, mine in zip(rows, member):
        text, names = row['text'], [groups[g]['text'] if g is not None else None for g in mine]
        raised = [px(6) < b[3] <= px(12) and b[2] <= px(8) and row['base'] - b[1] >= px(16) and row['base'] - b[1] - b[3] >= px(8)
                  for b in row['shapes']]  # Vision drops quote marks, so one whose shape is rare is known by its place
        mark = [n in ("'", "''") or n is None and up for n, up in zip(names, raised)]
        rest = [k for k, m in enumerate(mark) if not m]
        solid = [i for i, c in enumerate(text) if c not in " '"]  # where each letter that is left stands in the text
        bare = ''.join(text[i] for i in solid)
        spans = [None] * len(names)
        for k, span in zip(rest, aligned([names[k] for k in rest], bare)):
            spans[k] = span
        # in a face without serifs an I has no shape of its own, so there the readings tell it from an i, an l or a 1
        for k, span in zip(rest, aligned([names[k] and re.sub('[il1]', 'I', names[k]) for k in rest], re.sub('[il1]', 'I', bare))):
            c = bare[slice(*span)] if span else ''
            if len(c) == 1 and names[k] and names[k] != c and {names[k], c} <= set('Iil1') and not own_shape(c, groups[mine[k]]):
                near_to = bare[max(0, span[0] - 4):span[1] + 4]
                if all(near_to in re.sub("[ ']", '', q) for q in row['reads']):
                    names[k], spans[k] = c, span
        row['letters'] = []
        for k, (box, g, name, span) in enumerate(zip(row['shapes'], mine, names, spans)):
            t = {'box': box, 'group': g, 'text': name, 'sure': name is not None}
            up = row['base'] - box[1]
            if name is None and box[3] <= px(5) and box[2] >= max(px(7), 1.6 * box[3]) and px(6) < up < px(15):
                name = 'dash'
                t.update(text='-', sure=True)
            if name is None and mark[k]:
                t.update(text="'", sure=True)
            elif name is None and span and span[0] < span[1] <= span[0] + 3 and box[2] <= px(38):  # the reading's own letter
                t['text'] = bare[slice(*span)]
            row['letters'].append(t)
        row['gaps'] = [None if not (a and b and a[1] and b[0] < b[1]) else solid[b[0]] - solid[a[1] - 1] > 1
                       and ' ' in text[solid[a[1] - 1]:solid[b[0]]] for a, b in zip(spans, spans[1:])]
        borrow(row, px)
        row['unlike'] = ''.join(names[k] or '' for k in rest) != bare
        del row['drawings']
    return groups


def signs(groups, px):
    """Correct the name of a bracket. Vision reads [ as I, l, | or (, all over a book. Its upright is straight, and both of
    its feet point the same way. A leaning one is measured along its own slope."""
    for g in groups:
        w, h, up = g['box']
        if (g['text'] is None or g['text'] in '[](){}Il1|/J') and h >= px(28) and up - h <= -px(3) and w <= px(16):
            m = g['mean'].reshape(-1, px(WIDE / 2))
            m = m[m.max(1) > 60]
            x = (m * np.arange(m.shape[1])).sum(1) / m.sum(1)
            n = len(x)
            if n < 10:
                continue
            middle, upper, lower = (np.median(x[int(a * n):int(b * n)]) for a, b in ((0.4, 0.6), (0.2, 0.3), (0.7, 0.8)))
            lean = (upper - lower) / 2  # how far the upright moves in a quarter of its height
            top, foot = x[:2].max() - middle - 1.9 * lean, x[-2:].max() - middle + 1.9 * lean
            if min(x[:2]) - middle - 1.9 * lean < -0.4 and min(x[-2:]) - middle + 1.9 * lean < -0.4:
                side = ']'
            elif top > 0.4 and foot > 0.4:
                side = '['
            else:
                continue
            if abs((upper + lower) / 2 - middle) < 0.25:  # the back of a round bracket is curved
                g['text'] = side


def borrow(row, px):
    """Take a word from Vision where some of its shapes have no name and fit no letter of the reading, as when two letters of
    a rare face touch. The word goes to its first shape, and between two quotes or dashes to the first shape there. `words` says
    how many readings agree on it, and `fewer` that it has fewer letters than shapes, as when Vision reads ½ as a 2."""
    letters, done = row['letters'], -1
    middle = [t['box'][0] + t['box'][2] / 2 for t in letters]
    for k, t in enumerate(letters):
        if t['text'] is not None or k <= done:
            continue
        votes = Counter()
        for words in row['seen']:
            mine = [w for w in words if w[1] - px(3) <= middle[k] <= w[2] + px(3)]
            if mine:
                votes[mine[0]] += 1
        if not votes:
            continue
        names = Counter(w[0] for w in votes.elements())
        best = names.most_common(1)[0][0]  # the readings place a word a little differently, so it takes the shapes of each
        votes = [w for w in votes if w[0] == best]
        a, b = min(w[1] for w in votes) - px(3), max(w[2] for w in votes) + px(3)
        inside = [i for i, m in enumerate(middle) if a < m < b]
        texts = (' '.join(w[0] for w in words if a < (w[1] + w[2]) / 2 < b) for words in row['seen'])
        text, count = Counter(t for t in texts if t).most_common(1)[0]  # a reading can leave the word out
        parts, now = [], []
        for i in inside:
            if letters[i]['text'] in ("'", "''", '-'):
                parts, now = parts + [now], []
            else:
                now.append(i)
        parts = [p for p in parts + [now] if p]
        pieces = [p for p in re.split("['-]", text) if p]
        if len(pieces) != len(parts):
            pieces, count = [''.join(pieces)] + [''] * (len(parts) - 1), 0
        for part, piece in zip(parts, pieces):
            first, names = letters[part[0]], [letters[i]['text'] for i in part]
            # where each character has its shape, the shapes that have a name bear the reading out or not
            first['clash'] = len(piece) == len(part) and any(
                n and len(n) == 1 and re.sub('[Il1]', 'I', n) != re.sub('[Il1]', 'I', c) for n, c in zip(names, plain(piece)))
            for i in part:
                letters[i].update(text='', sure=False)
            while len(part) > 1 and len(piece) > 1 and piece[-1] in '.,:;!?':  # the mark behind a word stands apart from it
                letters[part[-1]].update(text=piece[-1], sure=True)
                row['gaps'][part.pop() - 1] = False
                piece = piece[:-1]
            uneven = [i for i in part if px(10) <= letters[i]['box'][3] <= px(19) and letters[i]['box'][2] > px(8) and not
                      -px(3) <= row['base'] - letters[i]['box'][1] - letters[i]['box'][3] < px(6)]
            first['uneven'] = bool(uneven)
            first.update(text=piece, words=count, fewer=len(piece.replace(' ', '')) < len(part))
        done = max(inside, default=k)
        for i in (inside[0] - 1, done) if inside else ():
            if 0 <= i < len(row['gaps']):
                row['gaps'][i] = True  # it is a word in the reading, so a space stands on both sides


def slants(mean, px):
    """Return how sharp the columns of a drawing are after leaning it back by each of 11 slopes from 0 to 0.3. An upright
    letter is sharpest at 0, and an italic one at about 0.2."""
    wide = px(WIDE / 2)
    m = mean.reshape(-1, wide)
    y, x = np.nonzero(m > 10)
    out = []
    for lean in np.arange(11) * 0.03:
        # floor, because rounding towards 0 would join two columns at the middle and sharpen an upright letter
        at = np.floor(x + lean * (y - px(UP / 2)) + wide).astype(int)
        out.append((np.bincount(at, m[y, x], 3 * wide) ** 2).sum())
    return np.array(out) / max(out)


def far(a, b, px):
    """Return how much two mean drawings differ where they lie best on each other, one moved by up to 2 pixels of the page. A
    line of text can stand between two rows of pixels, and that alone draws a letter in several ways. A share of the ink as in
    SAME: below 0.1 for one face, 0.1 to 0.23 for bold or another size, and above that for italic."""
    wide, size, best = px(WIDE / 2), np.linalg.norm(a) * np.linalg.norm(b), 9
    a, b = a.reshape(-1, wide), b.reshape(-1, wide)
    for down in np.arange(-4, 5) / 4:
        step, part = int(np.floor(down)), down % 1
        moved = (1 - part) * np.roll(a, step, 0) + part * np.roll(a, step + 1, 0)
        for across in np.arange(-2, 3) / 4:
            step, part = int(np.floor(across)), across % 1
            best = min(best, float((((1 - part) * np.roll(moved, step, 1) + part * np.roll(moved, step + 1, 1) - b) ** 2).sum()) / size)
    return best


def looks(cols, groups, px):
    """Give each letter its `style`: '' for the book's own letters, or i italic, b bold or both. A letter set high or low, as
    in x², gets a `level` of 1 or -1, and one that seems to have an accent gets `accent`. `odd` marks a rare shape that is
    taller than the letter it was read as, and `other` a word in another upright typeface.

    Most of a book is set in one face, so the commonest shape of each letter belongs to it, and so does each shape that differs
    from that one only by where it stands between two pixels. A word made of other shapes is measured against the book's own."""
    words = []
    for c in cols:
        for row in c['rows']:
            line = []
            for word in row['words']:
                part = []
                for k in word:  # a word is judged between its hyphens and quotes, so that each part has its own style
                    t = row['letters'][k]
                    if t['group'] is not None and (any(c.isalnum() for c in t['text'] or '') or part and t['text'] == ''):
                        part.append(t)  # '' is the rest of a word whose first letter holds the whole text
                    elif part:
                        line.append(part)
                        part = []
                if part:
                    line.append(part)
            words.append(line)
    for g in groups:
        g['lean'] = slants(g['mean'], px)
    votes = [g['count'] for g in groups]
    for _ in range(2):  # the commonest D can be the bold one of each question's Do, so the second turn counts in plain words
        base = {}
        for g, n in zip(groups, votes):
            if g['text'] and n > base.get(g['text'], (0, 0))[0]:
                base[g['text']] = (n, g)
        base = {text: g for text, (_, g) in base.items()}
        for g in groups:
            like = base.get(g['text'])
            g['far'] = 0 if g is like else far(g['mean'], like['mean'], px) if like else None
        own = {k for k, g in enumerate(groups) if g['text'] in base and g['far'] < 0.1}
        votes = [min(1, g['count']) / 2 for g in groups]
        for line in words:
            for w in line:
                n = sum(t['group'] in own for t in w)
                for t in w:
                    votes[t['group']] += len(w) > 1 and n - (t['group'] in own) > 0.5 * (len(w) - 1)
    for line in words:
        odd = [sum(t['group'] in own for t in w) < 0.5 * len(w) for w in line]
        i = 0
        while i < len(line):
            j = i + 1
            if odd[i]:
                while j < len(line) and odd[j]:
                    j += 1
                style = look([t for w in line[i:j] for t in w], groups, base, '')
                for w in line[i:j]:
                    mine = look(w, groups, base, style) if len(w) > 3 else style
                    if all(t['text'] in base and t['text'].isdigit() for t in w) and np.mean(
                            [m[6:8].mean() - m[0] - n[6:8].mean() + n[0] for m, n in (
                                (groups[t['group']]['lean'], base[t['text']]['lean']) for t in w)]) <= SLOPE:
                        mine = mine.replace('i', '')  # an upright number can stand before an italic title
                    for t in w:
                        t['style'] = mine
                        t['other'] = not mine and len(w) > 3 and strange(w, groups, base)
            i = j
    level = {}  # how tall a letter is in the book's face, from the letters that are as tall as it is
    for alike in 'ABDEFHIKLMNPRTUVWXYZ', 'CGOS', 'aceomnrsuvwxz':
        tall = [base[c]['box'][1] for c in alike if c in base]
        level.update({c: np.median(tall) for c in alike if len(tall) > 2})
    signs_ = {}  # the book's own comma and semicolon. The dot of a semicolon stands as high as a small x
    for g in groups:
        if g['text'] in (',', ';') and g['count'] > signs_.get(g['text'], {'count': 0})['count'] and (
                g['text'] == ',' or 'x' not in base or abs(g['box'][2] - base['x']['box'][2]) <= px(3)):
            signs_[g['text']] = g
    beside = defaultdict(Counter)  # a bold ? has a shape of its own, and stands behind bold letters
    for c in cols:
        for row in c['rows']:
            for word in row['words']:
                for a, b in zip(word, word[1:]):
                    a, b = row['letters'][a], row['letters'][b]
                    if b['group'] is not None and not (b['text'] or '').isalnum():
                        b['behind'] = a.get('style') if (a['text'] or '').isalnum() else a.get('behind')
                        beside[b['group']][b['behind']] += 1
    for c in cols:
        for row in c['rows']:
            size = [t['box'][3] / base[t['text']]['box'][1] for t in row['letters'] if t['text'] in base]
            for t in row['letters']:
                if t.pop('behind', None):
                    style, n = beside[t['group']].most_common(1)[0]
                    if n > 0.8 * sum(beside[t['group']].values()) and n > 2 and style:
                        t['style'] = style
                like = base.get(t['text']) if t['group'] is not None else None
                usual = abs(np.median(size) - 1) < 0.1 if size else False
                if like and t['text'].isalnum() and groups[t['group']]['text'] in (None, t['text']):
                    box = groups[t['group']]['box']
                    foot, own_foot = box[2] - box[1], like['box'][2] - like['box'][1]
                    if t['text'] not in 'JQfj' and box[1] < 0.8 * like['box'][1] and abs(foot - own_foot) >= px(4):
                        t['level'] = 1 if foot > own_foot else -1
                    # a book can print a letter only with its accent, so that no plain form shows it
                    elif usual and box[1] - level.get(t['text'], box[1]) >= px(5) and abs(foot - own_foot) < px(3):
                        t['accent'] = True
                    # Vision often drops an accent, and the letter is then taller than its plain form. So is one in a larger heading
                    elif t['text'] in 'aceghimnorsuvwxyz' and abs(foot - own_foot) < px(3) \
                            and px(4) <= box[1] - like['box'][1] <= px(28 if usual else 14):
                        t['accent'] = True
                    elif usual and t['text'] in 'acdehiklnorstuzACDEHIKLNORSTUZ' and px(4) <= own_foot - foot <= px(14) \
                            and abs(box[1] - like['box'][1] - own_foot + foot) < px(3):  # ç, ą or ş, or a J read as I
                        t['accent'] = True
                    elif t['text'] == 'i' and not t['sure'] and box[0] >= like['box'][0] + px(2):  # ï read as i
                        t['accent'] = True
            for t in row['letters']:  # a √ is read as a v, and stands taller than one in a line of the usual size
                t['odd'] = not t['sure'] and t['text'] in base and t['text'].isalpha() and len(t['text']) == 1 \
                    and abs(np.median(size) - 1) < 0.1 and t['box'][3] > 1.2 * base[t['text']]['box'][1]
            for t in row['letters']:  # Vision reads a low i or j as a ; and a low t, r or l as a comma
                if t['group'] is not None and t['text'] in (',', ';') and size and abs(np.median(size) - 1) < 0.1 and (
                        t['text'] not in signs_ or far(groups[t['group']]['mean'], signs_[t['text']]['mean'], px) > 0.3):
                    t['uneven'] = True
            for word in row['words']:  # one letter is set high or low behind a sign, a digit or a single letter, not in a word
                part = [row['letters'][k] for k in word]
                for k, t in enumerate(part):
                    if t.get('level') and t['text'].isalpha() and not (k and part[k - 1].get('level') or k + 1 < len(part)
                                                                       and part[k + 1].get('level')):
                        if k > 1 and part[k - 1]['text'].isalpha() and part[k - 2]['text'].isalpha() or k == 0:
                            del t['level']
                            t['uneven'] = True


def symbols(cols, groups, px):
    """Mark each letter that stands by itself and may be a Greek one, with `like`. Vision reads an α as an a and a σ as an o,
    each time alike, so no reading differs. But the book's own letter also stands inside words, and has another shape there."""
    inside = defaultdict(Counter)
    alone = []
    for c in cols:
        for row in c['rows']:
            for word in row['words']:
                part = [row['letters'][k] for k in word]
                if any('ß' in (t['text'] or '') for t in part) and not re.search('[^\\W\\dß]', ''.join(
                        t['text'] or '' for t in part if not t.get('level'))):
                    for t in part:  # no word is an ß alone, so it is the letter beta
                        t['text'] = (t['text'] or '').replace('ß', 'β')
                for k, t in enumerate(part):
                    if t['group'] is None or len(t['text'] or '') != 1 or t.get('level'):
                        continue
                    beside = [q for q in part[max(0, k - 1):k] + part[k + 1:k + 2]
                              if (q['text'] or '').isalpha() or t['text'].isdigit() and (q['text'] or '').isdigit()]  # as in 16
                    accented = t['text'].isalpha() and 0x80 <= ord(t['text']) < 0x180  # a Φ is read as an Ø
                    if not beside and (t['text'] in 'aABCdeEiIkKlLnoOpQrtTuUvVwWxXyYZ6' or accented):
                        alone.append(t)
                    elif beside or t['text'].isdigit():
                        inside[t['text']][t['group']] += 1
    known = {}
    for t in alone:
        k, text = t['group'], t['text']
        if (k, text) not in known:
            tall = groups[k]['box'][1]
            own = [j for j, n in inside[text].items() if n > 2 and abs(groups[j]['box'][1] / tall - 1) < 0.13]
            # where the book has the letter at another height alone, as a u beside a μ, or has none, the lone one is not known
            known[k, text] = k in own or bool(own) and min(
                far(groups[k]['mean'], groups[j]['mean'], px) for j in own) < 0.12
        t['like'] = not known[k, text]


def strange(letters, groups, base):
    """Return whether a word is set in another upright typeface, such as one for code. A footnote or small capitals differ as
    much, but they are lower."""
    pairs = [(groups[t['group']], base[t['text']]) for t in letters if t['text'] in base and t['text'] == groups[t['group']]['text']]
    return bool(len(pairs) >= 0.5 * len(letters) and np.median([a['far'] for a, _ in pairs]) > 0.24
                and abs(np.median([a['box'][1] / b['box'][1] for a, b in pairs]) - 1) < 0.13)


def look(letters, groups, base, around):
    """Return the style of a word that few of the book's own letters stand in. around is the style of the words beside it."""
    pairs = [(groups[t['group']], base[t['text']]) for t in letters if t['text'] and t['text'] == groups[t['group']]['text']]
    if len(pairs) < 0.5 * len(letters):  # letters too rare to have a name are told by their slope alone, but not one by itself
        if sum(len(t['text'] or '') for t in letters) < 2:
            return around
        lean = [groups[t['group']]['lean'] for t in letters]
        return ('i' if np.mean([m[6:8].mean() - m[0] for m in lean]) > 0.04 else '') + ('b' if 'b' in around else '')
    tall = np.median([a['box'][1] / b['box'][1] for a, b in pairs])
    ink = np.median([a['mean'].sum() / b['mean'].sum() for a, b in pairs])
    # a v or a w is sharpest when it leans, so each letter's slope is told by the difference from its upright form
    lean = np.mean([(a['lean'][6:8].mean() - a['lean'][0]) - (b['lean'][6:8].mean() - b['lean'][0]) for a, b in pairs])
    if ink > 1.2 * tall ** 2:
        return 'ib' if lean > 0.15 else 'b'  # bold strokes are wide, so they lose less by leaning
    # at the size of the book's text, letters this far from the upright ones are italic, even v and w, which lean in both. An
    # upright face of another kind, as code is set in, is as far from them and does not lean at all. A word
    # of three letters or fewer shows too little slope to tell, and is far more often italic than in such a face
    other = (lean > SLOPE or len(letters) < 4) and abs(tall - 1) < 0.04 and np.median([a['far'] for a, _ in pairs]) > 0.24
    return 'i' if other or lean > 0.1 else ''
