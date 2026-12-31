#!/usr/bin/env python3
"""Check the scripts that read page captures into passages.json: shot_ocr.py, shot_glyphs.py and shot_passages.py.

Each check draws its own pages with a font that comes with Pillow, and writes the readings that Apple Vision would give, so
no book text enters the repository and neither macOS nor Vision is needed. The words are made up. It needs numpy, scipy and
Pillow. It skips where they are missing, and fails instead when REQUIRE_IMAGING=1 asks for them, as CI does.

    python3 skills/kindle-highlights/tests/test_captures.py

Prints one line per check and exits non-zero when any fails.
"""
import contextlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / 'scripts'
failed = []

try:
    import numpy as np
    import scipy
    from PIL import Image, ImageDraw, ImageFont
    IMAGING = bool(scipy)
except ImportError:
    IMAGING = False

GOLD, PAGE, TEXT, BLUE = (91, 84, 22), (0, 0, 0), (171, 171, 171), (76, 128, 180)
WIDTH, HEIGHT, PITCH = 3024, 1300, 48
LEFT, WIDE = {'L': 243, 'R': 1547}, 1232  # where each column starts, and how wide it is
SPACE = 11


def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else f'  [{str(detail)[:1500]}]'))
    if not ok:
        failed.append(name)


def run(d, script, *args):
    """Run one script in the run directory d and return it, with what it printed on both streams as .out."""
    r = subprocess.run([sys.executable, '-I', str(SCRIPTS / script), *map(str, args)], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8')
    r.out = r.stdout
    return r


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')


def get(path):
    return json.loads(path.read_text(encoding='utf-8'))


def draw_word(text, style=''):
    """Return one word as an array of ink from 0 to 1, whose baseline is row 40. style can be i for italic, l for one that leans less, b for bold, u for
    small capitals behind a full one, a for a mark over the first letter, c for one below it, t for letters that touch, n for a
    narrow face, and h for a stem that goes on below the line."""
    font, bars = ImageFont.load_default(34), {'—': 34, '⸺': 80, '–': 18, '−': 16, '•': 9}  # Pillow's font has none
    if 'u' in style:
        first, rest = draw_word(text[0]), Image.fromarray((draw_word(text[1:]) * 255).astype('uint8'))
        rest = np.asarray(rest.resize((round(rest.width * 0.78), 47))).astype(float) / 255
        low = np.zeros((60, rest.shape[1]))
        low[9:56] = rest
        return np.hstack([first, np.zeros((60, 2)), low])
    im = Image.new('L', (int(font.getlength(text)) + 40 * len(text) + 40, 60), 0)
    draw, x = ImageDraw.Draw(im), 12
    for part in text if 'b' in style else re.findall('[—⸺–−•]|[^—⸺–−•]+', text):  # bold letters would touch one another
        if part in bars:
            draw.rectangle((x + 2, 23 if part == '•' else 28, x + 1 + bars[part], 32 if part == '•' else 30), fill=255)
            x += bars[part] + 4
        else:
            draw.text((x, 40), part, font=font, fill=255, anchor='ls', stroke_width=1 if 'b' in style else 0)
            if x == 12 and ('a' in style or 'c' in style):
                draw.rectangle((x + 6, 6, x + 14, 10) if 'a' in style else (x + 6, 43, x + 11, 48), fill=255)
            if x == 12 and 'h' in style:
                draw.rectangle((x + 3, 36, x + 6, 48), fill=255)
            if 't' in style:
                draw.rectangle((x + 4, 28, x + font.getlength(part) - 4, 35), fill=255)
            x += round(font.getlength(part)) + 2 * ('b' in style)
    if 'i' in style or 'l' in style:
        im = im.transform(im.size, Image.AFFINE, (1, 0.2 if 'i' in style else 0.13, -8, 0, 1, 0), Image.BICUBIC)
    if 'n' in style:
        im = im.resize((im.width * 7 // 10, 60))
    ink = np.asarray(im).astype(float) / 255
    cols = np.where(ink.max(0) > 0.2)[0]
    return ink[:, cols[0]:cols[-1] + 1]


def draw_note(text):
    """Return a note number, small and with room on its left. It is drawn high beside its word."""
    ink = Image.fromarray((draw_word(text)[4:44] * 255).astype('uint8'))
    ink = np.asarray(ink.resize((round(ink.width * 0.6), 24))).astype(float) / 255
    return np.pad(ink, ((0, 0), (4, 0)))


class Book:
    """Pages under construction. Each paragraph is a list of words. A word is a string, or (string, options), where options
    can hold style, note (a number behind it), dim (no highlight), seen (what Vision reads there), color, line (a link's line below
    it), low (how many pixels below the line it stands) and small (its size, as a share)."""

    def __init__(self):
        self.pages, self.lines, self.at = [], [], None

    def turn(self):
        """Go to the next column."""
        n, name = (len(self.pages), 'R') if self.at and self.at[1] == 'L' else (len(self.pages) + 1, 'L')
        if name == 'L':
            self.pages.append(np.zeros((HEIGHT, WIDTH, 3)) + PAGE)
        self.at = [n, name, 230]

    def row(self, words, x, lit, spread=0.0, last=True):
        """Draw one line of words at x and note what Vision reads. words is [(ink, text, options)]."""
        n, name, y = self.at
        page, across, seen, end = self.pages[-1], float(x), [], None
        for ink, text, o in words:
            start = round(across)
            if o.get('small'):  # a raised or a lowered letter stands close behind its word
                part = Image.fromarray((ink[:41] * 255).astype('uint8'))
                part = np.asarray(part.resize((round(ink.shape[1] * o['small']), round(41 * o['small'])))).astype(float) / 255
                foot = 40 + o['low']
                ink = np.zeros((60, part.shape[1]))
                ink[foot + 1 - part.shape[0]:foot + 1] = part
                start -= SPACE - 2
            on = lit and not o.get('dim')
            if on:
                a = end if end is not None else start - 4
                page[y - 34:y + 12, a:start + ink.shape[1] + 4] = GOLD
            color = np.array(o.get('color', TEXT))
            spot = page[y - 40:y + 20, start:start + ink.shape[1]]
            spot[:] = spot * (1 - ink[..., None]) + color * ink[..., None]
            if o.get('dots'):  # the dotted line under a passage that many readers highlighted
                for x in range(start, start + ink.shape[1] - 4, 8):
                    page[y + 3:y + 5, x:x + 4] = (235, 235, 235)
            if o.get('line'):
                page[y + 5:y + 8, start:start + ink.shape[1]] = color
            stop = start + ink.shape[1]
            if o.get('note'):
                raised = draw_note(o['note'])[..., None]
                if on:
                    page[y - 34:y + 12, stop:stop + raised.shape[1] + 4] = GOLD
                spot = page[y - 30:y - 6, stop:stop + raised.shape[1]]
                spot[:] = spot * (1 - raised) + np.array(BLUE) * raised
                stop += raised.shape[1]
            if o.get('small') and seen:
                seen[-1] = [seen[-1][0] + o.get('seen', text), *seen[-1][1:3], start + ink.shape[1], seen[-1][4]]  # Vision reads x2 as one word
            elif o.get('seen', text):
                seen.append([o.get('seen', text), start, y - 26, start + ink.shape[1], y + 8])
            end = stop + 4 if on else None
            across = stop + SPACE + spread
        if words and not words[0][2].get('lost'):
            self.lines.append((f'{n:04d}{name}', seen))
        self.at[2] += PITCH

    def paragraph(self, words, lit=True, indent=40, left=0, right=0, first=None, gap=0):
        """Set words in lines with a straight right edge, across columns. A word breaks at a line's end where it has a bar:
        'wind-|mill' has a hyphen of its own, and 'mil|ler' takes one only there."""
        words = [(w, {}) if isinstance(w, str) else w for w in words]
        self.at[2] += gap
        line, x, room = [], left + indent, 0

        def width(ws):
            return sum(i.shape[1] + (draw_note(o['note']).shape[1] if o.get('note') else 0) for i, _, o in ws) + SPACE * (len(ws) - 1)

        def flush(last):
            if self.at is None or self.at[2] > HEIGHT - 90:
                self.turn()
            free = WIDE - right - x - width(line)
            self.row(line, LEFT[self.at[1]] + x, lit, 0 if last or len(line) < 2 else free / (len(line) - 1))
        for text, o in words:
            whole = text.replace('|', '')
            new = (draw_word(whole, o.get('style', '')), whole, o)
            if line and x + width([*line, new]) > WIDE - right:
                if '|' in text:
                    a, b = text.split('|')
                    a = a.rstrip('-') + '-'
                    if x + width([*line, (draw_word(a), a, o)]) <= WIDE - right:
                        line.append((draw_word(a), a, o))
                        new = (draw_word(b), b, o)
                flush(False)
                line, x = [], left
            line.append(new)
        flush(True)
        return self

    def figure(self, tall=160):
        """Draw a picture that is part of the highlight: dark lines on its colour, across the whole column."""
        (n, name, y), page = self.at, self.pages[-1]
        x = LEFT[name]
        page[y - 34:y - 36 + tall, x:x + WIDE] = GOLD  # Kindle leaves a thin gap under each line
        for k in range(8):
            page[y - 14 + 14 * k:y - 9 + 14 * k, x + 100:x + 300 + 90 * k] = (12, 11, 3)
        self.at[2] += tall
        return self

    def save(self, d):
        (d / 'pages').mkdir(exist_ok=True)
        for n, page in enumerate(self.pages, 1):
            Image.fromarray(np.clip(page, 0, 255).astype('uint8')).save(d / f'pages/p{n:03d}.png')

    def readings(self, d, change=lambda reading, column, text: text, notes=()):
        """Write what the stand-in for Vision answers, in the order in which shot_ocr.py asks."""
        cfg, answers = get(d / 'shots.json'), []
        notes = dict(notes)
        for s in get(d / 'strips.json'):
            x0, x1 = cfg['columns'][s['name'][-1]]
            w, h = x1 - x0 + 80, cfg['bottom'] - cfg['top'] + 80
            share = lambda b: dict(zip(('x0', 'y0', 'x1', 'y1'), (  # noqa: E731
                (b[1] - x0 + 40) / w, (b[2] - cfg['top'] + 40) / h, (b[3] - x0 + 40) / w, (b[4] - cfg['top'] + 40) / h)))
            for reading in ('r2', 'r3', 'fast'):
                out = []
                for name, words in self.lines:
                    if name == s['name'] and words:
                        words = [[change(reading, name, q[0]), *q[1:]] for q in words]
                        whole = [0, words[0][1], words[0][2], words[-1][3], words[-1][4]]
                        out.append({'text': ' '.join(q[0] for q in words), 'conf': 1, **share(whole),
                                    'words': [{'t': q[0], **share(q)} for q in words]})
                answers.append({'lines': out})
            for texts in notes.get(s['name'], []):
                answers += [{'lines': [{'text': t, 'conf': 1, 'x0': 0, 'x1': 1, 'y0': 0, 'y1': 1, 'words': []}]} for t in texts]
        put(d / 'answers.json', answers)
        return answers


def stand_in(d):
    """Put a program in the place of the compiled ocr_words. It answers each job from answers.json, and keeps the jobs."""
    path = d / 'bin/ocr_words'
    put(path, f'''#!{sys.executable}
import json, sys
answers = json.load(open('answers.json'))
for line in sys.stdin:
    with open('jobs.txt', 'a') as f:
        f.write(line)
    print(json.dumps(answers.pop(0)), flush=True)
''')
    path.chmod(0o755)
    later = os.path.getmtime(SCRIPTS / 'ocr_words.swift') + 100
    os.utime(path, (later, later))


FILLER = ('The grey heron waits by the old mill pond while a small boat drifts past the reeds and the miller counts his sacks of '
          'flour before the evening bell rings over the quiet valley where nobody has seen a fox since the long dry summer when '
          'every well but one gave up its water and the village kept a careful list of who had drawn from it and how much').split()


def words(text):
    return text.split()


def test_reading(d):
    """One book with the common cases: styles, quotes, a link, a note number, and passages that begin and end in a line."""
    b = Book()
    b.turn()
    for k in range(4):  # plain text, to learn the letters from, in roman, and then lines of the other faces
        b.paragraph(FILLER[k * 7:] + FILLER[:k * 7], lit=False)
    b.paragraph([(w, {'style': 'i'}) for w in FILLER], lit=False)
    b.paragraph([(w, {'style': 'b'}) for w in FILLER], lit=False)
    b.paragraph(words('In 1024 and 1536 or 1789 the jackdaws quit (or so they say) Zoe\'s barn, Kit\'s loft; Max\'s oven? Yes! 60 Quills '
                      'Went Up For Dan, Bo, Hal, Jo, Lu, Nan, Pip, Rex, Sam, Una, Vi, Gus, Eve and Cy: 7 of 9 in 4 days, 3 at 8.') * 3, lit=False)
    # passage 1 begins and ends inside a line, and goes on across a paragraph
    dim = {'dim': True}
    b.paragraph([*[(w, dim) for w in words('He said that')], *words('the heron’s nest was dry.'), *words('Nobody'),
                 ('believed', {'seen': 'bclieved'}), 'him,', 'and', 'the', ('miller', {'style': 'i'}), 'wrote', 'it', 'down',
                 *words('in a list—the careful one—that he kept beside the oven for the rest of that dry summer.'),
                 *[(w, dim) for w in words('Then it rained.')]])
    b.paragraph(words('Nothing of this is marked, and so it is left out.'), lit=False)
    # passage 2 holds a bold word, signs that Markdown would take for its own, a link and a note number
    b.paragraph([*words('A sack costs $5 or 3 * 2 coins, and'), ('never', {'style': 'b'}), 'more,', 'the',
                 ('miller.org', {'color': (140, 130, 250), 'line': True}), 'page', ('says.', {'note': '7'}),
                 *words('The bell rang “twice”, he said, ‘or so’.')])
    b.paragraph(words('Nothing here either, for the boat drifts past.'), lit=False)
    # passage 3 runs over a column's end
    b.at[2] = HEIGHT - 90 - 2 * PITCH + 1
    b.paragraph(words('Two boats left the pond at dusk and both of them came back before the bell, which nobody in the village had '
                      'expected of the smaller one, as it leaks badly and the miller’s son was at the oars that evening.'))
    b.save(d)
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'pages/*.png', '--every', 1)
    check('probe measures the drawn pages', r.returncode == 0, r.out)
    r = run(d, 'shot_ocr.py')
    check('the reader asks for the strips first', r.returncode != 0 and 'shot_strips.py cut' in r.out, r.out)
    r = run(d, 'shot_strips.py', 'cut')
    check('cut finds nothing wrong with the drawn pages', r.returncode == 0, r.out)
    stand_in(d)
    at = next(name for name, line in b.lines if any('says.' in q[0] for q in line))
    b.readings(d, notes={at: [['77777'] * 3]})
    r = run(d, 'shot_ocr.py')
    check('every highlighted column is read', r.returncode == 0 and f"{len(get(d / 'strips.json'))} columns read" in r.out, r.out)
    jobs = [json.loads(q) for q in (d / 'jobs.txt').read_text().splitlines()]
    check('Vision is asked three ways for a column, and three times more for its note number',
          len(jobs) == 3 * len(get(d / 'strips.json')) + 3 and [(j['revision'], j.get('fast', False)) for j in jobs[:3]]
          == [(2, False), (3, False), (3, True)], jobs)
    r = run(d, 'shot_ocr.py')  # answers.json is empty now, so a second question would stop the stand-in
    check('a column is read once', r.returncode == 0 and '0 columns read, 3 read before' in r.out, r.out)

    r = run(d, 'shot_passages.py')
    found = get(d / 'passages.json')['passages'] if (d / 'passages.json').exists() else []
    paras = [p['paras'] for p in found]
    check('each stretch of colour is one passage', len(found) == 3 and all(len(p) == 1 for p in paras), (paras, r.out))
    first, second, third = [p[0] for p in paras] if len(paras) == 3 else ('', '', '')
    check('a passage begins and ends at the word where the colour does',
          first.startswith('the heron') and first.endswith('dry summer.'), first)
    check('a slip that all three readings share is corrected by the shapes', 'Nobody believed him' in first, first)
    check('a word in italic is marked', 'and the *miller* wrote' in first, first)
    check('a dash is told by its width', 'in a list—the careful one—that' in first, first)
    check('an apostrophe turns the right way', 'heron’s' in first and 'miller’s son' in third, (first, third))
    check('Markdown signs are escaped', '\\$5 or 3 \\* 2 coins' in second, second)
    check('a bold word is marked', ' **never** more' in second, second)
    check('the line under a link does not spoil its word', 'the miller.org page' in second, second)
    check('a note number is raised behind its word', 'says.⁷ The' in second, second)
    check('quotes open and close', '“twice”, he said, ‘or so’.' in second, second)
    check('a passage goes on in the next column', [found[2].get('from'), found[2].get('to')] == ['0002L', '0002R']
          and 'the smaller one, as it leaks' in third and '- ' not in third, found[2:])
    check('unmarked text is left out', not re.search('marked|either|rained|He said', ' '.join([first, second, third])), paras)
    check('a word that only its reading names is listed', r.returncode == 1 and 'CHECK 0002L at' in r.out and "'$5'" in r.out, r.out)
    five = next(q for q in r.out.splitlines() if q.startswith('CHECK 0002L') and "'$5'" in q)
    code = "import sys; sys.path.insert(0, sys.argv[1]); from passages import load_passages; print(len(load_passages()))"
    r = subprocess.run([sys.executable, '-c', code, str(SCRIPTS)], cwd=d, capture_output=True, encoding='utf-8')
    check('passages.py takes the file', r.stdout.strip() == '3', r.stdout + r.stderr)

    put(d / 'fixes.json', [{'at': '0002L', 'from': 'costs \\$5 or 3', 'to': 'costs \\$6 or 3', 'check': five},
                           {'at': '0002R', 'from': 'no such words', 'to': 'x'}])
    r = run(d, 'shot_passages.py')
    text = get(d / 'passages.json')['passages'][1]['paras'][0]
    check('a fix is applied, and its CHECK is settled', '\\$6 or 3' in text and not checked(r.out, "'$5'")
          and five.replace('CHECK', 'settled') in r.out.splitlines(), r.out)
    check('a fix whose text is nowhere is named', r.returncode == 1 and "'no such words' stands 0 times" in r.out, r.out)
    (d / 'fixes.json').unlink()

    column = get(d / 'strips.json')[0]['name']
    path = d / f'ocr/{column}.json'
    path.unlink()
    r = run(d, 'shot_passages.py')
    check('a column that was not read is named', r.returncode != 0 and f'the first {column}' in r.out, r.out)
    put(d / 'answers.json', [{'error': 'e5rtError'}])
    r = run(d, 'shot_ocr.py')
    check('a column on which Vision fails is a CHECK, and is not kept', r.returncode == 1 and f'CHECK Vision failed on {column} r2: '
          'e5rtError' in r.out and not path.exists(), r.out)
    os.utime(d / 'shots.json', (4e9, 4e9))
    r = run(d, 'shot_ocr.py')
    check('strips older than the settings are refused', r.returncode != 0 and 'cut again' in r.out, r.out)


def test_layout(d):
    """Paragraphs, a list, a figure, a hyphen at a line's end and a highlight whose next column has no strip."""
    b = Book()
    b.turn()
    dim = {'dim': True}
    for k in range(4):
        b.paragraph(FILLER[k * 9:] + FILLER[:k * 9], lit=False)
    b.paragraph(words('Bring two things to the mill when the bell rings.'))
    for item in ('a sack that nobody has seen since the long summer, for the miller counts them before the evening and will '
                 'not give up one', 'a list of the wells'):  # Kindle leaves the bullet without colour
        b.paragraph([('•', dim), *words(item)], left=40, indent=-20)
    b.paragraph(words('The boat is drawn here.'))
    b.figure()
    b.paragraph(words('It drifts past the reeds.'))
    b.turn()
    b.paragraph(FILLER, lit=False)
    b.paragraph(words('Wind-|mill for the ' + 'mil|ler his ' * 25 + 'stands.'))
    b.paragraph(words('The ' + 'pond-|side ' * 20 + 'stands.'))
    b.at[2] = HEIGHT - 90 - PITCH + 1
    b.paragraph(words('The miller counts the wells and the sacks and the boats and the reeds and the small grey herons and the '
                      'bells of every village over the valley'), indent=0)
    b.turn()  # a whole screen without a highlight
    b.paragraph(FILLER, lit=False)
    b.turn()
    b.turn()
    b.paragraph(words('and the wells.'), indent=0)
    b.paragraph(FILLER, lit=False)
    b.save(d)
    run(d, 'shot_strips.py', 'probe', '--shots', 'pages/*.png', '--every', 1)
    r = run(d, 'shot_strips.py', 'cut')
    stand_in(d)
    b.readings(d)
    run(d, 'shot_ocr.py')
    r = run(d, 'shot_passages.py')
    found = [p['paras'] for p in get(d / 'passages.json')['passages']] if (d / 'passages.json').exists() else []
    first, second = found[:2] if len(found) == 3 else ([], [])
    check('a highlight that stops at a column end is not joined to a later screen', len(found) == 3
          and 'CHECK 0004L' in r.out and 'no strip between them' in r.out, (found, r.out))
    check('an indent starts a paragraph', first[:1] == ['Bring two things to the mill when the bell rings.'], first)
    check('a bullet without colour goes with its item, and so do the lines below the first', len(first) > 2
          and first[1].startswith('- a sack that') and first[1].endswith('will not give up one') and first[2] == '- a list of the wells', first)
    check('a figure is a paragraph between its neighbours', first[3:] == [
        'The boat is drawn here.', '![Figure](images/0001R1.png)', 'It drifts past the reeds.'], first)
    check('a figure is copied, and asks for a description', (d / 'images/0001R1.png').exists()
          and 'images/0001R1.png needs a description' in r.out, r.out)
    check('a hyphen of a line end goes where the book writes the word without one', len(second) == 3
          and second[0] == 'Wind-mill for the ' + 'miller his ' * 25 + 'stands.', second)
    check('and stays where the book writes the word with one', len(second) == 3
          and second[1] == 'The ' + 'pond-side ' * 20 + 'stands.', second)
    broken = [q[0] for _, line in b.lines for q in line]
    check('the page did break both words', 'mil-' in broken and 'pond-' in broken, [w for w in broken if '-' in w])


def test_parts(d):
    """The steps that a drawn page reaches only in part, each called by itself."""
    sys.path.insert(0, str(SCRIPTS))
    import shot_glyphs as g
    import shot_passages as p
    check('three readings are settled letter by letter', g.agreed(['the mi11er', 'tbe miller', 'the miller']) == 'the miller'
          and g.agreed(['a b', 'ab', 'a b']) == 'a b' and g.agreed(['', 'x']) == 'x', g.agreed(['the mi11er', 'tbe miller', 'the miller']))
    check('a shape without a name takes its place in the reading', g.aligned(['a', None, 'c'], 'abc') == [(0, 1), (1, 2), (2, 3)]
          and g.aligned(['a', None, None, 'd'], 'a½d') == [(0, 1), (1, 2), (2, 2), (2, 3)], g.aligned(['a', None, None, 'd'], 'a½d'))

    note = lambda pieces, brackets, *texts: p.note_text({'texts': texts, 'pieces': pieces, 'brackets': brackets})  # noqa: E731
    got = [note(2, False, '1212121212', '', ''), note(3, True, '[7][7][7][7][7]', '7', '7'), note(1, False, '77777', '11111', 'l1l1l'),
           note(1, False, '77777', '11111', ''), note(1, False, '7777', '7777', '7777'), note(1, False, 'xxxxx', 'xxxxx', 'xxxxx')]
    check('a note number needs most of the copies to agree', got == ['¹²', '[7]', '¹', None, None, None], got)

    def closes(*sizes):
        marks = [{'text': "'" * n, 'box': (x, 0, 4, 9)} for n, x in sizes]
        p.pair(marks, False)
        return ''.join(m['text'] for m in marks)
    check('a double quote and a single one that touch are told apart', [closes((1, 0), (1, 6)), closes((1, 0), (1, 6), (1, 18)),
                                                                        closes((1, 0), (1, 12), (1, 18)), closes((2, 0), (1, 14))]
          == ['”', '”’', '’”', '”’'], closes((1, 0), (1, 6), (1, 18)))

    write = lambda *items: p.markdown([[*i, *([0] * (3 - len(i)))] for i in items])  # noqa: E731
    check('a mark in the book\'s own shape goes with its neighbours', write(['a', 'i'], ['-', None], ['b', 'i'], ['.', None], [' ', None], ['c', ''])
          == '*a-b*. c', write(['a', 'i'], ['-', None], ['b', 'i'], ['.', None], [' ', None], ['c', '']))
    check('a new style starts after the space', write(['a', 'b'], [' ', None], ['b', 'ib'], [' ', None], ['c', 'b'])
          == '**a *b* c**', write(['a', 'b'], [' ', None], ['b', 'ib'], [' ', None], ['c', 'b']))
    check('raised and lowered letters', write(['x', '', 0], ['2', '', 1], ['a', '', -1], ['b', '', -1]) == 'x²<sub>ab</sub>',
          write(['x', '', 0], ['2', '', 1], ['a', '', -1], ['b', '', -1]))
    check('three dots are one sign, and dots set apart stay', write(['a...', ''], [' b', ''], [' . . . c', '']) == 'a… b . . . c')

    p.WORDS = str(d / 'words')
    (d / 'words').write_text('mill\nstone\nmillstone\nout\nside\noutsider\nin\n', encoding='utf-8')
    letters = lambda text: [{'text': c} for c in text]  # noqa: E731
    line = 'the co-op took a one-off fee'
    row = {'letters': letters(line.replace(' ', '')), 'words': []}
    for word in line.split():
        at = sum(len(w) for w in row['words'])
        row['words'].append(list(range(at, at + len(word))))
    book = p.Book([row])
    check('a hyphen is settled by the book, then by the word list', {q: book.joins(*q, False) for q in (
        ('co', 'op'), ('mill', 'stone'), ('out', 'siders'), ('mill', 'side'), ('xy', 'zq'))} == {
        ('co', 'op'): (False, True), ('mill', 'stone'): (True, False), ('out', 'siders'): (True, True),
        ('mill', 'side'): (False, False), ('xy', 'zq'): (True, False)},
        [book.joins(*q, False) for q in (('co', 'op'), ('mill', 'stone'), ('out', 'siders'), ('mill', 'side'), ('xy', 'zq'))])
    (d / 'words').unlink()
    check('a computer without a word list still runs', not p.Book([row]).known)

    found = [{'paras': ['a hut by the mill'], 'columns': ['0001L', '0001R']}]
    here = os.getcwd()
    os.chdir(d)
    checks = [('0001L', 9, "no reading names the mark at 20 across in 'hut'", 0), ('0001L', 9, "no reading names the mark at 20 across in 'hut'", 0),
              ('0001L', 9, 'an equation', 0), ('0001L', 30, 'a symbol', 1), ('0001L', 30, 'a symbol', 4)]
    first, other, twice = "CHECK 0001L at 9 down: no reading names the mark at 20 across in 'hut'", 'CHECK 0001L at 9 down: an equation', \
        'CHECK 0001L at 30 down: a symbol (2 places)'
    left = p.settle(found, checks)
    check('two doubts alike in one row are one line that counts them', left == [other, first, twice], left)
    put(d / 'fixes.json', [{'at': '0001L', 'from': 'a hut', 'to': 'a hat', 'check': first}])
    left = p.settle(found, checks)
    check('a fix settles the line it copies, and no other of its row', found[0]['paras'] == ['a hat by the mill']
          and left == [other, twice], (found, left))
    put(d / 'fixes.json', [{'at': '0001L', 'from': 'mill', 'to': 'mill', 'check': twice}])
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        left = p.settle(found, checks)
    check('a line of two places is not settled by one fix', left == [other, first, twice] and not said.getvalue(), (left, said.getvalue()))
    put(d / 'fixes.json', [{'at': '0001L', 'from': 'mill', 'to': 'mill', 'check': twice}] * 2)
    left = p.settle(found, checks)
    check('and is by two', left == [other, first], left)
    put(d / 'fixes.json', [{'at': '0001L', 'from': 'mill', 'to': 'mill', 'check': [other, 'CHECK 0001L at 30 down: a symbol']}])
    left = p.settle(found, checks)
    check('a fix that copies a line which does not come up is a CHECK', first in left and twice in left and other not in left
          and len(left) == 3 and 'no line of this run reads' in left[-1], left)
    os.chdir(here)


def through(d, b, *args, notes=(), change=None):
    """Take a drawn book through all four scripts. Return (the paragraphs of each passage, what shot_passages.py printed)."""
    b.save(d)
    out = [run(d, 'shot_strips.py', 'probe', '--shots', 'pages/*.png', '--every', 1), run(d, 'shot_strips.py', 'cut')]
    stand_in(d)
    b.readings(d, notes=notes, **({'change': change} if change else {}))
    out.append(run(d, 'shot_ocr.py'))
    r = run(d, 'shot_passages.py', *args)
    if not (d / 'passages.json').exists():
        return [], '\n'.join([*(q.out for q in out), r.out])
    return [p['paras'] for p in get(d / 'passages.json')['passages']], r.out


def checked(out, *words):
    """Return whether one CHECK line holds all of the words."""
    return any(line.startswith('CHECK') and all(w in line for w in words) for line in out.splitlines())


CAPITALS = words('Every Ell Elm Eve Ends. Rex Ran Rio Ruth. Kit Ken Kay Ked. Fox Fir Fay Fred. Vi Val Van Vic. Dan Dew Dot Dell. Mill Moss '
                 'Mist Max. In It Is Ink Inn. Lee Lil Les Lou. Pip Pam Pat Peg. Os Ox Oz Ola. All Ann Ada Ash. 1 2 3 4 5 6 7 8 9 '
                 '16 25 34 43 52 61 78 89 97')


def test_signs(d):
    """Dashes, raised and lowered letters, small capitals, marks over letters, and what stands on or under a line."""
    b, cases = Book(), []

    def case(name, *ws):
        cases.append(name)
        b.paragraph(list(ws))
        b.paragraph(words('Nothing of this is marked.'), lit=False)
    for _ in range(2):  # a page of plain text whose columns are marked across, so that probe measures all of them
        b.turn()
        b.paragraph(FILLER * 2)
        for k in range(2):
            b.paragraph(CAPITALS[k * 5:] + CAPITALS[:k * 5], lit=False)
        b.paragraph([(w, {'style': 'b'}) for w in FILLER + CAPITALS], lit=False)
        b.paragraph([(w, {'style': 'i'}) for w in FILLER], lit=False)
        b.paragraph(words('from 3–5 or 4–6 and 7–9 to −4 or −8 and −2 as in 1–2 or −3 but well-known.'), lit=False)
    b.turn()
    b.at[2] = HEIGHT - 90 - PITCH + 1  # probe measures a column's end from its last marked line
    b.paragraph(words('Then the bell rings.'))
    b.turn()
    low, high = {'small': 0.65, 'low': 6}, {'small': 0.65, 'low': -11}
    b.paragraph([*words('A square is'), 'x', ('2', high), 'and', 'n', ('2', high), 'or', 'a', ('2', high), 'while', 'R', ('F', low), 'and', 'K',
                 ('F', low), 'and', 'V', ('F', low), 'are rates.'], lit=False)
    b.paragraph([(w, {'style': s}) for _ in range(4) for w, s in (('Ecole', 'a'), ('cedar', 'c'), ('Zoe', 'a'), ('nets', 'c'), ('yard', 'a'))], lit=False)
    signs = [q for c, s in (('i', ';'), ('j', ';'), ('r', ',')) for q in ['x', (c, {**low, 'small': 0.5 if c == 'r' else 0.65, 'seen': s})] * 4]
    b.paragraph(words('The mill; the pond; the boat; the bell; the well; the sack, the reed, the nets, the hut, the lamp, the oar.')
                + signs, lit=False)
    b.paragraph([('counting', {'style': 'n'}), 'or'] * 4, lit=False)
    b.paragraph(words('Of 3 wells and 3 mills and 3 boats and 3 bells and 3 sacks.'), lit=False)
    for w, s in ('idle', 'h'), ('gar', 'a'):  # often enough that the vote names the shape, so that its measure alone tells
        b.paragraph([q for _ in range(5) for q in ((w, {'style': s}), 'and', 'the')], lit=False)
    b.paragraph([w for _ in range(4) for w in (('MILL', {'style': 'u'}), 'and', ('RAN', {'style': 'u'}), 'or')], lit=False)
    case('dots', *[(w, {'dots': True}) for w in words('The boat drifts past the quiet valley.')])
    case('dashes', *words('It took 3–5 days at −4 and a well-known fox.'))
    case('levels', *words('The rate'), 'R', ('F', low), *words('grows by'), 'x', ('2', high), *words('at most.'))
    case('capitals', *words('He wrote to'), ('MILL', {'style': 'u'}), *words('about it.'))
    case('long', *words('He asked Mr. B⸺ about the boat.'))
    case('dotted', *words('Call the os.Path once.'))
    case('link', *words('It is listed on page'), ('57', {'color': BLUE}), *words('and there.'))
    case('accent', *words('He left the'), ('Ecole', {'style': 'a'}), *words('at dusk.'))
    case('only', *words('He left with'), ('Zoe', {'style': 'a'}), *words('at dusk.'))
    case('below', *words('He left the'), ('cedar', {'style': 'c'}), *words('at dusk.'))
    case('dot below', *words('He mends the'), ('nets', {'style': 'c'}), *words('at dusk.'))
    case('dot above', *words('He left the'), ('yard', {'style': 'a'}), *words('at dusk.'))
    case('flat', *words('Take the max'), ('F', low), *words('at dusk.'))
    for c, s in ('i', ';'), ('j', ';'), ('r', ','):
        case(f'low {c}', *words(f'Take each {c}'), 'x', (c, {**low, 'small': 0.5 if c == 'r' else 0.65, 'seen': s}), *words('at dusk.'))
    case('semicolon', *words('He saw the mill; the sack, he left.'))
    case('title', *words('He read'), ('3:', {'style': 'n'}), *[(w, {'style': 'i'}) for w in words('The grey heron')])
    case('year', *words('He read'), *[(w, {'style': 'l' if w == '3' else 'i'}) for w in words('The grey 3 herons')])
    case('touch', *words('He left the'), ('pond', {'style': 't'}), *words('at dusk.'))
    case('own', *words('He left the'), ('mill', {'seen': 'mi1l'}), *words('at dusk.'))
    case('bracket', *words('He left the'), ('[mill]', {'seen': 'Imill]'}), *words('at dusk.'))
    case('small v', *words('He wrote to'), ('MOVE', {'style': 'u'}), *words('about it.'))
    case('number', *[(w, {'style': 'b'}) for w in words('6. Know the rule')])
    case('face', *words('He typed'), ('counting', {'style': 'n'}), *words('at dusk.'))
    case('product', *words('The sum of'), 'w', ('i', {**low, 'low': 8}), ('r', {'small': 1, 'low': 0}), *words('is known.'))
    case('beta', *words('It has a high'), ('ß', {'seen': 'ß'}), *words('at dusk.'))
    case('hook', *words('He saw the'), ('idle', {'style': 'h'}), *words('men at dusk.'))
    case('soft g', *words('He left the'), ('gar', {'style': 'a'}), *words('at dusk.'))
    case('root', *words('He left the'), ('vat', {'style': 'ah'}), *words('at dawn.'))
    case('bold I', *words('Then I saw it, and I was glad. If it rains I wait.'))
    b.turn()
    b.paragraph(words('The miller counts his sacks.'))
    b.paragraph([('9', {'lost': True, 'style': 'b'})])
    x, y = LEFT[b.at[1]], b.at[2]
    b.paragraph(FILLER, left=90, indent=0)
    large = Image.new('L', (90, 90), 0)
    ImageDraw.Draw(large).text((5, 85), 'T', font=ImageFont.load_default(105), fill=255, anchor='ls')
    b.pages[-1][y - 34:y + 60, x:x + 90] = GOLD
    b.pages[-1][y - 34:y + 56, x:x + 90][np.asarray(large) > 128] = TEXT
    b.paragraph(words('The boat drifts past.'))
    at = [name for name, line in b.lines if any(q[0] == '57' for q in line)][0]
    found, out = through(d, b, notes={at: [['5757575757'] * 3]})
    start = [p[0] for p in found].index('Then the bell rings.') + 1 if found else 0
    found = found[start:]
    got = dict(zip(cases, [' '.join(p) for p in found]))
    want = {'dots': 'The boat drifts past the quiet valley.', 'dashes': 'It took 3–5 days at −4 and a well-known fox.',
            'levels': 'The rate R<sub>F</sub> grows by x² at most.', 'capitals': 'He wrote to Mill about it.',
            'long': 'He asked Mr. B— about the boat.', 'dotted': 'Call the os.Path once.', 'link': 'It is listed on page 57 and there.',
            'accent': 'He left the Ecole at dusk.', 'only': 'He left with Zoe at dusk.',
            'beta': 'It has a high β at dusk.', 'face': 'He typed counting at dusk.', 'product': 'The sum of w<sub>i</sub>r is known.',
            'below': 'He left the cedar at dusk.', 'title': 'He read 3: *The grey heron*', 'year': 'He read *The grey 3 herons*', 'touch': 'He left the pond at dusk.',
            'own': 'He left the mill at dusk.', 'bracket': 'He left the [mill] at dusk.', 'small v': 'He wrote to Move about it.',
            'number': '6. **Know the rule**',
            'bold I': 'Then I saw it, and I was glad. If it rains I wait.'}
    for name, text in want.items():
        check(f'signs: {name}', got.get(name) == text, (got.get(name), out))
    check('a dash longer than an em dash is a CHECK', checked(out, 'longer than an em dash'), out)
    check('a dot between two words without a space is a CHECK', checked(out, "'os.Path'"), out)
    check('a blue number on the line is a CHECK', checked(out, "the blue number '57'"), out)
    check('a letter with a mark above it is a CHECK', checked(out, "the E in 'Ecole'"), out)
    check('a letter that the book prints only with a mark is a CHECK', checked(out, "the Z in 'Zoe'"), out)
    check('a letter with a mark below it is a CHECK', checked(out, "the c in 'cedar'"), out)
    check('a word in another upright typeface is a CHECK', checked(out, 'set in another typeface'), out)
    check('a letter with a tail that it lacks is a CHECK', checked(out, "the i in 'idle'"), out)
    check('and so is one that is no vowel', checked(out, "the n in 'nets'"), out)
    check('and a y with a mark above it', checked(out, "the y in 'yard'"), out)
    check('one low letter behind a word is a CHECK', checked(out, "'maxF' holds letters that are set high or low"), out)
    check('a low i or j that is read as a semicolon is a CHECK', out.count("'x;' holds letters that are set high or low") == 2, out)
    check('and a low r that is read as a comma', checked(out, "'x,' holds letters that are set high or low"), out)
    check('and no semicolon or comma of the text', 'mill;' not in out and 'sack,' not in out, out)
    check('a letter with a tail and a mark above it is a CHECK', checked(out, "the g in 'gar'"), out)
    check('a sign that reaches above and below the line is a CHECK', checked(out, "the v in 'vat'"), out)
    check('a large first letter that no reading names is a CHECK', checked(out, 'no reading names the large first letter'), out)
    check('a highlighted line that no reading names is a CHECK', checked(out, 'a highlighted line holds no letter'), out)
    r = run(d, 'shot_passages.py', '--keep-capitals')
    text = (d / 'passages.json').read_text(encoding='utf-8')
    check('--keep-capitals keeps small capitals', 'He wrote to MILL about it.' in text and 'He wrote to MOVE about it.' in text, (text, r.out))


def test_low_sign(d):
    """A book without a semicolon of its own, where Vision reads a low i as one."""
    b = Book()
    b.turn()
    b.paragraph(FILLER * 2)
    b.turn()
    b.paragraph([*FILLER * 3, 'Take', *['x', ('i', {'small': 0.65, 'low': 6, 'seen': ';'})] * 4, 'here.'])
    found, out = through(d, b)
    check('a low i that is read as a semicolon is a CHECK where the book has no semicolon', checked(out, "'x;' holds letters that are set high or low"),
          (found, out))


def test_paragraphs(d):
    """What starts a paragraph in books that set them apart in other ways, and a passage that turns a page."""
    b = Book()
    b.turn()
    b.paragraph(FILLER * 2, indent=0)
    b.paragraph(words('A short last line ends this one.'), indent=0)
    b.paragraph(words('Nobody has seen the fox.') + FILLER, indent=0)
    b.paragraph(words('A gap sets this one apart.') + FILLER, indent=0, gap=30)
    for line in ('The heron waits beside the pond', 'The miller counts his flour', 'A small grey boat drifts far beyond', 'The bell rings'):
        b.paragraph(words(line), indent=100)
    b.paragraph(words('Nothing here.'), lit=False, indent=0)
    b.paragraph(FILLER + FILLER, left=60, right=60, indent=0)
    b.paragraph(words('Bring two things.'), indent=0)
    for mark, item in ('1.', 'a sack'), ('2.', 'a list'):
        b.paragraph([(mark, {'dim': True}), *words(item)], indent=0)
    b.paragraph(words('Nothing here.'), lit=False, indent=0)
    b.paragraph(words('Bring two more things.'), indent=0)
    b.paragraph([('a)', {'dim': True}), *words('a boat')], indent=0)
    b.paragraph(words('Nothing here.'), lit=False, indent=0)
    b.turn()
    b.paragraph(FILLER, lit=False)
    b.at[2] = HEIGHT - 90 - PITCH + 1
    b.paragraph(words('The miller counts the wells and the sacks and the boats and the reeds and the small grey herons and the bells of every '
                      'village over the valley, and so did he.'), indent=0)
    b.paragraph(FILLER, lit=False)
    found, out = through(d, b)
    first = [p.split()[0] + ' ' + p.split()[-1] for q in found[:2] for p in q]
    check('a short line, a gap and each line of a verse start a paragraph, and a quotation stays one', first == [
        'The much', 'A one.', 'Nobody much', 'A much', 'The pond', 'The flour', 'A beyond', 'The rings', 'The much', 'Bring things.', '1. sack',
        '2. list'], (found, out))
    check('lines indented alike are a CHECK', checked(out, 'indented alike'), out)
    check('a list lettered without colour is a CHECK', [p[0] for p in found[2:4]] == ['Bring two more things.', 'a boat']
          and checked(out, "'a)' has no colour"), (found, out))
    turned = get(d / 'passages.json')['passages'][-1] if found else {}
    check('a passage goes on from the right column to the next screen', len(found) == 5 and (turned['from'], turned['to']) == ('0002R', '0003L')
          and turned['paras'][0].endswith('and so did he.'), (found, out))


def test_checks(d):
    """Each kind of CHECK line that a drawn page does not bring about, from rows made by hand."""
    sys.path.insert(0, str(SCRIPTS))
    import shot_glyphs as g
    import shot_passages as p
    px, notes = round, []
    doubt = lambda row, why, place=0: notes.append(why)  # noqa: E731

    def row(text, x=100, base=100, **more):
        """A row whose letters are 10 pixels wide and 2 apart."""
        letters, ws, at = [], [], x
        for w in text.split():
            ws.append(list(range(len(letters), len(letters) + len(w))))
            for c in w:
                letters.append({'text': c, 'box': (at, base - 24, 10, 24), 'group': 0, 'sure': True, 'raw': c})
                at += 12
            at += 10
        return {'letters': letters, 'words': ws, 'reads': [text] * 3, 'base': base, 'lit': [[x - 4, at]], 'x0': x, 'x1': at - 12, 'need': 40,
                'column': '0001L', 'side': 'L', 'place': 0, 'top': False, 'middle': False, 'opens': False, 'edge': 1000, **more}

    def said(*words_, of=None):
        ok = len(notes) == 1 and all(w in notes[0] for w in words_) if words_ else not notes
        got = list(notes)
        notes.clear()
        return ok, (got, of)

    def letter(name, words_, text='mill', **change):
        r = row(text)
        r['letters'][1].update(change)
        out = p.write_row(r, list(range(len(r['letters']))), doubt)
        check(name, *said(*words_, of=out))
        return ''.join(i[0] for i in out)
    letter('a plain word is no CHECK', ())
    letter('a fraction that Vision may mix up is a CHECK', ("'½' is a fraction",), text='1½')
    letter('a letter of another alphabet is a CHECK', ('another alphabet',), text='aж')
    r = row('mill')
    r['letters'][1]['text'] = None
    out = p.write_row(r, [0, 1, 2, 3], doubt)
    check('a mark that no reading names is a CHECK, and is left out', *said('no reading names the mark', of=out))
    r = row('mill')
    r['letters'][1]['sure'], r['reads'] = False, ['mill', 'mall', 'mull']
    p.write_row(r, [0, 1, 2, 3], doubt)
    check('a rare letter on which the readings differ is a CHECK', *said("the readings differ in 'mill'"))
    letter('a rare letter with a mark over it is a CHECK', ("the i in 'mill'", 'accent'), accent=True)
    letter('a letter that may be Greek is a CHECK', ('may be a Greek one',), like=True)
    letter('a letter taller than its plain form is a CHECK', ("the i in 'mill'", 'taller'), odd=True)
    letter('a word with fewer letters than shapes is a CHECK', ("'mill' holds a rare shape",), sure=False, fewer=True)
    letter('a letter beside a digit is a CHECK where its shape is rare', ("'5o' holds a rare shape",), text='5o', sure=False)
    letter('a letter of a Latin alphabet that English lacks is a CHECK', ("'ơ' is a character of another alphabet",), text='5ơ')
    for reads, some in (('mill', 'mll', 'mll'), False), (('mll', 'mll', 'mll'), True), (('milxl', 'milxl', 'milxl'), True), (
            ('mall', 'mull', 'moll'), False):
        p.write_row({**row('a mill'), 'reads': ['a ' + q for q in reads]}, list(range(5)), doubt)
        check(f'the readings {reads} of the shapes mill', *said(*["no reading has as many letters as the shapes give at 'mill'"] * some))
    for read, part, some in ('mll', range(1, 6), True), ('mll', [0], False), ('mill', range(6), False):
        r = {**row('a mill7'), 'reads': ['a ' + read] * 3}
        r['letters'][5]['note'] = True  # it was painted out before Vision read the line
        p.write_row(r, list(part), doubt)
        check(f'{read} beside a note number, with letters {part} lit', *said(*["give at 'mill7'"] * some))
    for part, some in (range(13), True), (range(17), True), (range(5), False):
        r = {**row('he cut the staf. Then'), 'reads': ['he cut the staff. Then'] * 3}
        p.write_row(r, list(part), doubt)
        check(f'a letter lost before the end of a highlight, with letters {part} lit', *said(*["give at 'staf.'"] * some))
    letter('a word in another typeface is a CHECK', ('another typeface',), other=True)
    letter('a quote that may turn either way is a CHECK', ('may open or close',), side=True)
    r = row('mill stone')
    p.cut(r, 2, doubt)
    check('a highlight that begins inside a word is a CHECK', *said("inside the word 'mill'"))
    p.cut(r, 4, doubt)
    check('and one that begins at a word is none', *said())
    p.WORDS = str(d / 'no words')
    book = p.Book([row('the cut-out is one and he cut it', base=9)])
    book.known = {'cutout'}
    check('a hyphen kept by one use, whose joined form is a word, is not certain', book.joins('cut', 'out', False) == (False, False),
          book.joins('cut', 'out', False))
    book = p.Book([row('the cutout is one and he cut it out there', base=9)])
    items = p.write_row(row('a cut-'), list(range(5)), doubt)
    p.join(items, p.write_row(row('out there'), list(range(8)), doubt), book, lambda why: doubt(None, why))
    check('a hyphen that the book settles by one word, whose halves are words too, is a CHECK', *said('cut-out is written cutout', of=items))

    def flow(*rows, sides=None, straight=True, indents=1):
        return p.passages(list(rows), book, sides or {'L': (100, 1000), 'R': (100, 1000)}, straight, indents, 48, px, doubt)
    found = flow(row('x = y + 1', x=400, middle=True))
    check('an equation in the middle of a column is a CHECK', *said('an equation', of=found))
    r = row('the rate', x=400, middle=True)
    r['letters'][2]['level'] = 1
    found = flow(r)
    check('a line in the middle with a raised letter is an equation too', *said('an equation', of=found))
    # a quotation, and a paragraph behind it that has the same indent and reaches farther to the right
    a, b, c = row('He wrote it', x=160), row('and slept', x=160, base=148), row('Then he rose', x=160, base=196, opens=True)
    for q, end in (a, 800), (b, 790), (c, 1000):
        q.update(x1=end, edge=800, block=[a, b, c])
    found = flow(a, b, c)
    check('a paragraph as deep as the quotation before it is one of its own', [len(q['paras']) for q in found] == [2], found)
    c['x1'] = 780
    found = flow(a, b, c)
    check('and the last line of the quotation is not', [len(q['paras']) for q in found] == [1], found)
    notes.clear()
    a, b, c = row('He wrote', x=300, opens=True), row('and slept', base=148), row('Then he rose', x=300, base=196, opens=True)
    for q in a, b, c:
        q['x1'] = 1000
    found = flow(a, b, c)
    check('a deep indent before a line at the margin starts a paragraph', len(found) == 1 and len(found[0]['paras']) == 2, found)
    notes.clear()
    motto = [row(text, x=x, base=100 + 48 * k, opens=True) for k, (text, x) in enumerate((('Nobody', 900), ('counts them', 700), ('but the miller', 500)))]
    for q in motto:
        q['x1'] = 1000
    found = flow(*motto)
    check('a motto set to the right is one paragraph, though its lines start farther left one by one', [len(q['paras']) for q in found] == [1], found)
    motto[0]['x1'] = 950
    found = flow(*motto[:2])
    check('and an indented line is no part of a block that does not reach the edge', [len(q['paras']) for q in found] == [2], found)
    motto[1]['opens'] = motto[2]['opens'] = False
    motto[0]['x1'], motto[1]['x1'] = 1000, 950
    found = flow(*motto)
    check('but the last line of a motto is, however short the line before it', [len(q['paras']) for q in found] == [1], found)
    notes.clear()
    a = row('It ends here.')
    a['x1'] = 1000
    found = flow(a, row('Then it went on', base=50, column='0001R', side='R', place=1), indents=0)
    check('a sentence that ends with its column is a CHECK where nothing marks a paragraph', *said('a paragraph may start here', of=found))
    a = row('It went there')
    a['x1'] = 1000
    found = flow(a, row('and so on', base=180))
    check('a wider step between two lines starts a paragraph', len(found[0]['paras']) == 2, found)
    found = flow(a, row('and so on', base=148))
    check('and the usual step does not', len(found[0]['paras']) == 1, found)
    notes.clear()
    a = row('“Has it?”')
    a['x1'] = 1000
    found = flow(a, row('“It has.”', base=148))
    check('two quotations on two lines are a CHECK', len(found) == 1 and len(found[0]['paras']) == 1 and said('one quotation ends')[0], found)
    a, b = row('It went there', far=700), row('and so on', base=148, far=700)
    a['x1'] = 680
    found = flow(a, b)
    check('two lines indented alike are two paragraphs under a CHECK', *said('indented alike', of=found))
    found = flow(row('see <img here'))
    check('a line that prints a tag is a CHECK', *said('an image or a tag', of=found))

    def small(text, keep):  # one capital, and small ones behind it
        a = row(text)
        for k, t in enumerate(a['letters']):
            t.update(style='b', box=(t['box'][0], 76, 10, 24) if k == 0 else (t['box'][0], 82, 10, 18))
        p.small_capitals([{'rows': [a]}], [{'text': 'M', 'box': (20, 24, 24), 'count': 9}], keep)
        return a
    a = small('MOvE', True)  # a small V has the shape of a v
    check('kept small capitals are all capitals', ''.join(t['text'] for t in a['letters']) == 'MOVE', a['letters'])
    a = small('MILL', False)
    check('small capitals are not bold', [(t['text'], t['style']) for t in a['letters']] == [('M', ''), ('i', ''), ('l', ''), ('l', '')],
          a['letters'])

    large = {'large': [(100, 60, 40, 90)], 'readings': {}, 'rows': [row('he heron', x=150, base=90), row('waits', x=150, base=138)]}
    got = p.drop_capitals(large, {'heron', 'waits', 'the', 'sack'}, px)
    check('a large first letter without a reading is a CHECK', len(got) == 1 and 'large first letter' in got[0][1]
          and large['rows'][0]['letters'][0]['text'] == '?', got)
    large = {'large': [(100, 60, 40, 90)], 'rows': [row('he heron', x=150, base=90)], 'readings': {
        r: [{'words': [['T', 101, 61, 139, 149]]}] for r in ('r2', 'r3')}}
    got = p.drop_capitals(large, {'heron', 'waits', 'the', 'sack'}, px)
    check('a large first letter goes before its line', got == [] and [t['text'] for t in large['rows'][0]['letters'][:2]] == ['T', 'h']
          and large['rows'][0]['words'][0] == [0, 1, 2], (got, large['rows'][0]['words']))
    for first, line, want in ('A', 'sack fell', [[0], [1, 2, 3, 4]]), ('I', 'f he', [[0], [1]]), ('T', 'he', [[0, 1, 2]]):
        large = {'large': [(100, 60, 40, 90)], 'rows': [row(line, x=150, base=90)], 'readings': {
            r: [{'words': [[first, 101, 61, 139, 149]]}] for r in ('r2', 'r3')}}
        got = p.drop_capitals(large, {'sack', 'the', 'he'}, px)
        check(f'a large {first} before {line!r} is parted by the words the book has', large['rows'][0]['words'][:len(want)] == want
              and bool(got) == (first == 'I'), (got, large['rows'][0]['words']))
    large = {'large': [(100, 60, 40, 90)], 'rows': [row('he heron', x=150, base=90)], 'readings': {
        r: [{'words': [[c, 101, 61, 139, 149]]}] for r, c in (('r2', 'G'), ('r3', 'C'))}}
    got = p.drop_capitals(large, {'heron'}, px)
    check('a large first letter on which the readings differ is a CHECK', len(got) == 1 and 'differ on the large first letter' in got[0][1], got)
    large = {'large': [(100, 60, 40, 90)], 'rows': [row('he heron', x=150, base=90)], 'readings': {
        'r2': [{'words': [['G', 101, 61, 139, 149]]}], 'r3': [{'words': []}], 'fast': [{'words': []}]}}
    got = p.drop_capitals(large, {'heron'}, px)
    check('and so is one that a single reading names', len(got) == 1 and 'differ on the large first letter' in got[0][1], got)
    for line, want in ('“good” day', [0]), ('2019 study', [0]), ('’ve seen', [0, 1, 2, 3]), (', too', [0, 1]), ('-95 runs', [0, 1, 2, 3]), ('$5 note', [0]), ('½ point', [0]), ('élan of', [0]), ('&P stores', [0, 1, 2]), ('& B', [0]), ('— but', [0]):
        large = {'large': [(100, 60, 40, 90)], 'rows': [row(line, x=150, base=90)], 'readings': {
            r: [{'words': [['I', 101, 61, 139, 149]]}] for r in ('r2', 'r3')}}
        p.drop_capitals(large, {'i', 'day'}, px)
        check(f'a large I before {line!r}', large['rows'][0]['words'][0] == want, large['rows'][0]['words'])
    got = p.drop_capitals({'large': [(500, 60, 40, 90)], 'readings': {}, 'rows': [row('he heron', base=90)]}, set(), px)
    check('a large character beside no line is a CHECK', len(got) == 1 and 'stands beside no line' in got[0][1], got)

    # the vote: each letter has a drawing of its own, and the rows below read one shape as e so many times and as c the rest
    rng = np.random.default_rng(1)
    shapes = {c: (rng.random(1280) * 255).astype(np.float32) for c in 'the'}

    def name_of(right, wrong):
        rows = [{'base': 100, 'shapes': [(20 * k, 80, 10, 20) for k in range(3)], 'reads': [t] * 3, 'seen': [[]] * 3, 'lit': [],
                 'drawings': [shapes[c] for c in 'the']} for t in ['the'] * right + ['thc'] * wrong]
        return [q['text'] for q in g.learn([{'rows': rows}], px)][2], ''.join(t['text'] for t in rows[-1]['letters'])
    got = [name_of(9, 1), name_of(8, 2), name_of(7, 3), name_of(3, 0), name_of(2, 0)]
    check('most readings of a shape name it, four in five and three times at least', got == [
        ('e', 'the'), ('e', 'the'), (None, 'thc'), ('e', 'the'), (None, 'the')], got)

    # an I and a small l of one shape: the readings tell them apart, but only where all three agree
    bar = (rng.random(1280) * 255).astype(np.float32)

    def bars(*reads):
        rows = [{'base': 100, 'shapes': [(20 * k, 80, 10, 20) for k in range(3)], 'reads': [t] * 3, 'seen': [[]] * 3, 'lit': [],
                 'drawings': [bar, shapes['h'], shapes['e']]} for t in ['Ihe'] * 9]
        rows.append({**rows[0], 'reads': list(reads)})
        g.learn([{'rows': rows}], px)
        return ''.join(t['text'] for t in rows[-1]['letters'])
    got = [bars('lhe', 'lhe', 'lhe'), bars('lhe', 'lhe', 'Ihe')]
    check('an l of the shape of an I is an l where all readings say so, and not where they differ', got == ['lhe', 'Ihe'], got)

    def touching(wide):
        rows = [{'base': 100, 'shapes': [(40 * k, 80, 20, 20) for k in range(3)], 'reads': ['the'] * 3, 'seen': [[]] * 3, 'lit': [],
                 'drawings': [shapes[c] for c in 'the']} for _ in range(9)]
        rows += [{'base': 100, 'shapes': [(0, 80, wide, 20), (80, 80, 20, 20)], 'reads': ['the'] * 3, 'seen': [[]] * 3, 'lit': [],
                  'drawings': [bar, shapes['e']]} for _ in range(4)]
        return [q['text'] for q in g.learn([{'rows': rows}], px)][-1]
    got = [touching(38), touching(32), touching(20)]  # the ff and the fi of a real face are 0.87 and 0.83 of the two
    check('a shape is two letters that touch only where it is as wide as two', got == ['th', 'th', None], got)

    r = row('of the mill')
    r.update(gaps=[False] * 8, seen=[[('mill', r['letters'][5]['box'][0], r['letters'][8]['box'][0] + 10)]] * 3)
    for t in r['letters'][5:]:
        t.update(text=None, sure=False)
    g.borrow(r, px)
    check('a word whose shapes have no name is taken from Vision', [t['text'] for t in r['letters']] == [*'ofthe', 'mill', '', '', '']
          and r['letters'][5]['words'] == 3 and r['gaps'][4] and not r['letters'][5]['uneven'], r['letters'][5:])
    r = row('the Gmax,')
    r.update(gaps=[False] * 6 + [True], seen=[[], [('Gmax,', r['letters'][3]['box'][0], r['letters'][7]['box'][0] + 10)], []])
    for t in r['letters'][3:]:
        t.update(text=None, sure=False)
    for t in r['letters'][4:7]:
        t['box'] = (t['box'][0], 90, 10, 14)
    g.borrow(r, px)
    check('a word that one reading alone has is taken, and the mark behind it keeps its own shape', [t['text'] for t in r['letters']] == [
        *'the', 'Gmax', '', '', '', ','] and not r['gaps'][6], r['letters'])
    for t in r['letters'][3:]:
        t['sure'] = True  # leaves the uneven letters as the only doubt
    p.write_row(r, list(range(8)), doubt)
    check('letters set low in a borrowed word are a CHECK', *said("'Gmax,' holds letters that are set high or low"))

    r = row('the Gmax')
    r.update(gaps=[False] * 6, seen=[[('Gmax', r['letters'][3]['box'][0], r['letters'][6]['box'][0] + 10)]] * 3)
    for t in r['letters'][3:]:
        t.update(text=None, sure=False)
    for t in r['letters'][4:]:
        t['box'] = (t['box'][0], 70, 10, 14)
    g.borrow(r, px)
    check('and so are letters set high', r['letters'][3]['uneven'], r['letters'][3])
    r = row('mill mill')
    r['reads'], places = ['mil mil'] * 3, []
    p.write_row(r, list(range(8)), lambda row, why, place=0: places.append(place))
    check('two doubts alike in one row have places of their own', len(set(places)) == 2, places)
    r['reads'], places[:] = ['ml mill'] * 3, []
    p.write_row(r, list(range(8)), lambda row, why, place=0: places.append(place))
    check('and two in one word have the same, so that one fix settles them', set(places) == {0}, places)
    r['reads'], places[:] = ['mill mill'] * 3, []
    for k in 1, 5:
        r['letters'][k].update(sure=False, fewer=True)
    p.write_row(r, list(range(8)), lambda row, why, place=0: places.append(place))
    check('and so have two rare letters in two words', len(set(places)) == 2, places)

    def borrowed(shapes, *reads):
        r = row(shapes)
        for t in r['letters']:
            t.update(text=None if t['text'] == '?' else t['text'], sure=t['text'] != '?')
        r.update(gaps=[False] * (len(shapes) - 1), reads=list(reads), seen=[[(q, 100, 100 + 12 * len(shapes))] for q in reads])
        g.borrow(r, px)
        for t in r['letters']:
            t['raw'] = t['text']
        notes.clear()
        p.write_row(r, list(range(len(shapes))), doubt)
        return [n for n in notes if 'rare shape' in n]
    got = borrowed('hea?t', 'heart', 'heart', 'heart'), borrowed('hea?t', 'bcart', 'bcart', 'heart'), borrowed('c?t,', 'cat.', 'cat.', 'cat,')
    check('a borrowed word that a named shape contradicts is a CHECK', not got[0] and got[1] and got[2], got)
    check('and none where a character has no shape of its own', not borrowed('h?t', *['heart'] * 3))
    notes.clear()

    def word(ink, tall, away, lean, long=4):
        slope = np.array([0.8] * 6 + [0.8 + lean] * 2 + [0.8] * 3)
        mean = np.full(4, 100.0)
        faces = [{'text': 'e', 'mean': mean * ink, 'box': (18, 20 * tall, 20), 'far': away, 'lean': slope},
                 {'text': 'e', 'mean': mean, 'box': (18, 20, 20), 'far': 0, 'lean': np.full(11, 0.8)}]
        return g.look([{'group': 0, 'text': 'e'}] * long, faces, {'e': faces[1]}, '')
    got = [word(1, 1, 0.3, 0.2), word(1, 1, 0.3, 0.05), word(1, 1, 0.3, 0), word(1, 1, 0.15, 0.05), word(1.4, 1, 0.2, 0),
           word(1.4, 1, 0.3, 0.2), word(1.5, 1.2, 0.2, 0), word(1, 1, 0.3, 0, 3)]
    check('a word leans, is bold, or stands in another upright face', got == ['i', 'i', '', '', 'b', 'ib', '', 'i'], got)

    def odd(tall, away):
        faces = [{'text': 'e', 'box': (18, 20 * tall, 20), 'far': away}, {'text': 'e', 'box': (18, 20, 20), 'far': 0}]
        return g.strange([{'group': 0, 'text': 'e'}] * 4, faces, {'e': faces[1]})
    got = [odd(1, 0.3), odd(0.9, 0.3), odd(1, 0.15), odd(0.8, 0.5)]
    check('a second typeface is told from the text and from a footnote', got == [True, True, False, False], got)

    r = row('so, xx and')
    for t, x in zip(r['letters'][3:5], (136, 142)):
        t.update(text="'", group=1, box=(x, 76, 4, 9))
    r['room'] = [b['box'][0] - a['box'][0] - a['box'][2] for a, b in zip(r['letters'], r['letters'][1:])]
    p.quotes_and_dashes([{'rows': [r]}], [{'mean': np.zeros(4)}] * 2, px)
    check('a closing quote that Vision sets apart goes back to its word', [''.join(r['letters'][k]['text'] for k in w) for w in r['words']]
          == ['so,”', 'and'], r['words'])

    # a lone a of another shape than the a inside words may be an α. The shapes are a, one much like it, and one that is not
    shape = np.zeros((40, 32), np.float32)
    shape[12:30, 8:24] = 255
    near = shape.copy()
    near[12:17, 8:13] = 0  # 0.09 away from it, where 0.12 is the limit
    past = shape.copy()
    past[12:19, 8:15] = 0  # and 0.18
    other = shape * (np.add.outer(np.arange(40), np.arange(32)) % 8 < 4)
    groups = [{'text': 'a', 'mean': m.ravel(), 'box': (16, 17, 16)} for m in (shape, near, other, past)]
    groups.append({'text': 'u', 'mean': shape.ravel(), 'box': (16, 24, 23)})
    greek = {'rows': [row(text) for text in ('an at as', 'a a a', 'ß 2ß aß', 'un us up', 'u', 'ßi', 'At As Am', 'A')]}
    greek['rows'][4]['letters'][0]['group'] = greek['rows'][7]['letters'][0]['group'] = 4
    greek['rows'][5]['letters'][1]['level'] = -1
    for t, k in zip(greek['rows'][1]['letters'], (0, 1, 2)):
        t['group'] = k
    g.symbols([greek], groups, px)
    got = [t.get('like') for t in greek['rows'][1]['letters']], ''.join(t['text'] for t in greek['rows'][2]['letters'])
    check('a lone u that is taller than every u inside words may be a μ', greek['rows'][4]['letters'][0]['like'], greek['rows'][4])
    check('a lone A may be a Δ', greek['rows'][7]['letters'][0]['like'], greek['rows'][7])
    check('an ß with a low letter behind it is a β', greek['rows'][5]['letters'][0]['text'] == 'β', greek['rows'][5])
    for c in 'aABCdeEiIkKlLnoOpQrtTuUvVwWxXyYZ6':
        some = {'rows': [row(text) for text in ((c + 'n ') * 3, c, c + 'n', (c + 'n ') * 2)]}
        some['rows'][1]['letters'][0]['group'] = 3
        for q in some['rows'][3]['letters'][::2]:
            q['group'] = 3  # two uses inside words can be misreadings
        g.symbols([some], groups, px)
        check(f'a lone {c} that is a little too far from the {c} inside words may be a Greek letter', some['rows'][1]['letters'][0]['like'], some)
    some = {'rows': [row('96 16 61 26'), row('6')]}
    some['rows'][1]['letters'][0]['group'] = 2
    g.symbols([some], groups, px)
    check('a 6 inside a number is no lone one', not any(t.get('like') for t in some['rows'][0]['letters']), some['rows'][0])
    check('a lone 6 is held against the 6 of the numbers', some['rows'][1]['letters'][0]['like'], some['rows'][1])
    check('a lone a of another shape may be an α, and a lone ß is a β', got == ([False, False, True], 'β2βaß'), got)
    for c in 'QVØÇęž':
        some = {'rows': [row(c)]}
        g.symbols([some], groups, px)
        check(f'a lone {c} that no word has may be a Greek letter', some['rows'][0]['letters'][0]['like'], some)
    check('text of three quarters to four thirds of the size is read', [p.fits(v, 1.0) for v in (0.74, 0.76, 1.34, 1.36)] == [
        False, True, True, False])

    side = np.zeros((40, 32), np.float32)
    side[10:34, 10:12] = side[10:12, 10:16] = side[32:34, 10:16] = 255
    groups = [{'text': 'I', 'box': (8, 32, 26), 'mean': m.ravel()} for m in (side, side[:, ::-1])]
    groups.append({'text': 'l', 'box': (8, 32, 26), 'mean': (side * (np.arange(32) < 12)).ravel()})
    g.signs(groups, px)
    check('a square bracket is told by its feet', [q['text'] for q in groups] == ['[', ']', 'l'], [q['text'] for q in groups])

    import shot_ocr as o
    page = np.zeros((90, 300, 3), np.uint8) + np.array(GOLD, np.uint8)
    page[20:44, 20:26] = TEXT
    page[60:62, [x for x in range(20, 280) if x % 8 < 4]] = 235
    dots, cfg = page[55:66, 10:290].copy(), {'colors': [GOLD], 'scale': 1.0, 'text': 171}
    grey = o.cleaned(page, cfg)[0]
    check('the dotted line under a passage is painted out, and a letter is not', grey[55:66].min() > 200 and grey[30, 22] < 120
          and dots.max() == 235, (grey[55:66].min(), grey[30, 22]))
    link = (140, 130, 250)
    page = np.zeros((90, 300, 3), np.uint8) + np.array(GOLD, np.uint8)
    for x in range(40, 260, 12):
        page[20:48, x:x + 6] = link  # letters over a link's line, and the tail of one that leans through it
    for y in range(44, 62):
        page[y, 142 - y:148 - y] = link
    page[52:55, 36:262] = link
    grey = o.cleaned(page, cfg)[0]
    dark = [np.nonzero(grey[y] < 160)[0] for y in range(49, 62)]
    page = np.zeros((90, 300, 3), np.uint8) + np.array(GOLD, np.uint8)
    for x in range(40, 260, 12):
        page[20:48, x:x + 6] = link
    page[48:53, 100:104] = page[53:62, 160:164] = link  # a tail that ends in the line, and one far from it that begins below
    page[52:55, 36:262] = link
    page[51, 36:262] = (130, 104, 45)  # the line's soft edge
    grey = o.cleaned(page, cfg)[0]
    check("a tail that ends in a link's line stays under its letter", (grey[49:55, 105:159] > 200).all(), np.argwhere(grey[49:55, 105:159] <= 200))
    check("a link's line goes, and a tail that crosses it stays whole", all(0 < len(q) <= 9 and abs(q.mean() - 144.5 + y) < 3
                                                                       for y, q in zip(range(49, 62), dark)), dark)
    blue = np.zeros((30, 40, 3), np.uint8)
    for x, y, w, h in ((2, 2, 3, 26), (12, 8, 6, 14), (30, 2, 3, 26)):
        blue[y:y + h, x:x + w] = BLUE
    check('the brackets of a note number are seen', o.note(blue, {'scale': 1.0})[1:] == (3, True)
          and o.note(blue[:, :25], {'scale': 1.0})[1:] == (2, False), o.note(blue, {'scale': 1.0})[1:])

    os.chdir(d)
    figure = 'CHECK 0001L at 30 down: a figure'
    put(d / 'fixes.json', [{'at': '0001L', 'from': 'mill', 'to': 'hill', 'check': "CHECK 0001L at 9 down: the readings differ in 'mill'"},
                           {'at': '0001L', 'from': 'pond. Then', 'to': 'pond.\n\nThen', 'check': [figure]}])
    found = [{'paras': ['the mill and the mill', 'by the pond. Then it rained'], 'columns': ['0001L']}]
    left = p.settle(found, [('0001L', 9, "the readings differ in 'mill'"), ('0001L', 30, 'a figure')])
    os.chdir(tempfile.gettempdir())
    check('a fix whose text stands twice is a CHECK, changes nothing and settles nothing', found[0]['paras'][0] == 'the mill and the mill'
          and left == ["CHECK 0001L at 0 down: fixes.json: 'mill' stands 2 times in the passages of this column",
                       "CHECK 0001L at 9 down: the readings differ in 'mill'"], left)
    check('a blank line in a fix parts a paragraph', found[0]['paras'][1:] == ['by the pond.', 'Then it rained'], found)


def test_reruns(d):
    """What a later run may take from an earlier one, and the refusals between them."""
    b = Book()
    b.turn()
    b.paragraph(FILLER * 2)
    b.turn()
    b.paragraph([*FILLER * 3, ('water.', {'note': '7'})])
    at = [name for name, line in b.lines if any(q[0] == 'water.' for q in line)][0]
    page = b.pages[0].copy()
    found, out = through(d, b, notes={at: [['77777'] * 3]})
    check('the pages of the rerun tests are read', len(found) == 1 and found[0][-1].endswith('water.⁷'), (found, out))
    b.readings(d, notes={at: [['77777'] * 3]})
    answers = get(d / 'answers.json')
    b.pages[0][240, 300] = (171, 171, 171)
    b.save(d)
    r = run(d, 'shot_passages.py')
    late = '1 captures are not the ones that were cut, the first pages/p00{}.png'
    check('a capture made after the cut is refused, because it can hold another highlight', r.returncode != 0
          and late.format(1) in r.out, r.out)
    os.utime(d / 'pages/p001.png', (1e9, 1e9))
    r = run(d, 'shot_passages.py')
    check('and so is an older capture that was put there after the cut', r.returncode != 0 and late.format(1) in r.out, r.out)
    put(d / 'captures.json', {f'pages/{q.name}': [q.stat().st_size, q.stat().st_mtime_ns] for q in (d / 'pages').iterdir()})
    os.chmod(d / 'pages/p001.png', 0o600)  # as when a person opens it, which changes neither its size nor its time
    shutil.copy(d / 'pages/p001.png', d / 'pages/p009.png')
    r = run(d, 'shot_passages.py')
    check('and one of a page that has no strip', r.returncode != 0 and late.format(9) in r.out, r.out)
    os.rename(d / 'pages/p009.png', d / 'p009.png')
    listed = get(d / 'captures.json')
    put(d / 'captures.json', {**listed, 'pages/p009.png': [1, 1]})
    r = run(d, 'shot_passages.py')
    check('and so is a run from which a capture is gone', r.returncode != 0 and late.format(9) in r.out, r.out)
    (d / 'captures.json').unlink()
    r = run(d, 'shot_passages.py')
    check('and one that no cut listed', r.returncode != 0 and 'captures are not the ones that were cut' in r.out, r.out)
    put(d / 'captures.json', listed)
    r = run(d, 'shot_passages.py')
    check('readings of another capture are refused', r.returncode != 0 and '1 columns were read from another capture' in r.out
          and 'the first 0001L' in r.out, r.out)
    put(d / 'answers.json', answers[:3])
    r = run(d, 'shot_ocr.py')
    check('a column whose capture changed is read again, and no other', r.returncode == 0 and '1 columns read, 1 read before' in r.out, r.out)
    cfg = get(d / 'shots.json')
    put(d / 'shots.json', {**cfg, 'bottom': cfg['bottom'] - 5})
    strips = (d / 'shots.json').stat().st_mtime + 10
    os.utime(d / 'strips.json', (strips, strips))
    r = run(d, 'shot_passages.py')
    check('readings of another box are refused', r.returncode != 0 and '2 columns were read from another capture' in r.out, r.out)
    put(d / 'shots.json', {**cfg, 'scale': 0.6})
    r = run(d, 'shot_ocr.py')
    check('captures that are too small are refused', r.returncode != 0 and 'too small' in r.out, r.out)
    put(d / 'shots.json', {**cfg, 'colors': [[22, 60, 104]]})
    os.utime(d / 'strips.json', (strips + 10, strips + 10))
    r = run(d, 'shot_ocr.py')
    check('a blue highlight is refused', r.returncode != 0 and 'is blue' in r.out, r.out)
    put(d / 'shots.json', cfg)
    os.utime(d / 'strips.json', (strips + 20, strips + 20))
    r = run(d, 'shot_ocr.py', '9999L')
    check('a column that is not there is refused', r.returncode != 0 and "no such column in strips.json: ['9999L']" in r.out, r.out)

    (d / f'ocr/{at}.json').unlink()
    put(d / 'answers.json', [*answers[3:6], {'error': 'e5rtError'}, {'lines': []}, {'lines': []}])
    r = run(d, 'shot_ocr.py')
    check('a note number on which Vision fails is a CHECK, and its column is not kept', r.returncode == 1
          and checked(r.out, 'a note number', 'e5rtError') and not (d / f'ocr/{at}.json').exists(), r.out)
    put(d / 'answers.json', [*answers[3:6], *[{'lines': []}] * 3])
    run(d, 'shot_ocr.py')
    r = run(d, 'shot_passages.py')
    check('a note number that no reading gives is a CHECK', r.returncode == 1 and checked(r.out, 'cannot be read, and is written as [?]'), r.out)
    left = [q for q in os.listdir(d / 'ocr') if q.endswith('.png')]
    check('no image is left over', not left, left)

    b.pages[0] = page
    b.pages[0][680:720, LEFT['L']:LEFT['L'] + 600] = GOLD  # colour without a line
    low = 230 + PITCH * (sum(name == '0001L' for name, _ in b.lines) - 1)  # the last line of the column
    b.pages[0][low + 10:low + 50, LEFT['L']:LEFT['L'] + 400] = GOLD
    b.pages[0][low + 23:low + 27, LEFT['L'] + 300:LEFT['L'] + 304] = TEXT  # a mark as small as a full stop between that line and the next
    b.pages[0][780:900, LEFT['L']:LEFT['L'] + 900] = GOLD
    b.pages[0][800:880, LEFT['L'] + 100:LEFT['L'] + 600] = TEXT  # a frame, which is too wide for a letter
    b.pages[0][804:876, LEFT['L'] + 104:LEFT['L'] + 596] = GOLD
    found, out = through(d, b, notes={at: [['77777'] * 3]})
    check('colour that holds no line is a CHECK', checked(out, 'holds no line that could be read'), out)
    check('a mark that belongs to no line is a CHECK, large or small', out.count('belongs to no line') == 2, out)

    table = get(d / 'strips.json')
    put(d / 'strips.json', [{**table[0], 'screen': 'pages/none.png'}, *table[1:]])
    r = run(d, 'shot_ocr.py')
    check('strips of a screen that is gone are refused', r.returncode != 0 and 'does not fit shots.json at 0001L' in r.out, r.out)
    put(d / 'strips.json', table)
    subprocess.run(['git', 'init', '-q', 'repo'], cwd=d, check=True)
    shutil.rmtree(d / 'ocr')
    (d / 'ocr').symlink_to(d / 'repo')
    r = run(d, 'shot_ocr.py')
    check('a link into a git repository is refused', r.returncode != 0 and 'inside a git repository' in r.out, r.out)


def test_size(d):
    """Text at another size than the scale says."""
    b = Book()
    b.turn()
    b.paragraph(FILLER * 4)
    b.turn()
    b.paragraph(FILLER * 4)
    b.save(d)
    for path in (d / 'pages').iterdir():
        im = Image.open(path)
        im.resize((im.width * 8 // 5, im.height * 8 // 5), Image.LANCZOS).save(path)
    run(d, 'shot_strips.py', 'probe', '--shots', 'pages/*.png', '--every', 1)
    cfg = get(d / 'shots.json')
    cfg['scale'] = 1.0
    put(d / 'shots.json', cfg)
    r = run(d, 'shot_strips.py', 'cut')
    stand_in(d)
    b.lines = [(n, [[q[0], *[v * 8 / 5 for v in q[1:]]] for q in line]) for n, line in b.lines]
    b.readings(d)
    r = run(d, 'shot_ocr.py')
    r = run(d, 'shot_passages.py')
    check('text at another size than the scale is refused', r.returncode != 0 and 'at another size than the scale' in r.out
          and not (d / 'passages.json').exists(), r.out)


def test_refusals(d):
    """The runs that stop before they write."""
    for script in ('shot_ocr.py', 'shot_passages.py'):
        r = run(d, script)
        check(f'{script} asks for the settings first', r.returncode != 0 and 'shot_strips.py probe' in r.out, r.out)
    subprocess.run(['git', 'init', '-q', '.'], cwd=d, check=True)
    for script in ('shot_ocr.py', 'shot_passages.py'):
        r = run(d, script)
        check(f'{script} refuses to run inside a git repository', r.returncode != 0 and 'inside a git repository' in r.out, r.out)


with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    if not IMAGING:
        if os.environ.get('REQUIRE_IMAGING') == '1':
            check('numpy, scipy and Pillow are installed, as REQUIRE_IMAGING=1 asks', False)
        else:
            print('skip every check: no numpy, scipy or Pillow')
    else:
        for name, fn in (
                ('reading', test_reading), ('layout', test_layout), ('signs', test_signs), ('low', test_low_sign), ('paragraphs', test_paragraphs),
                ('parts', test_parts), ('checks', test_checks), ('reruns', test_reruns), ('size', test_size), ('refusals', test_refusals)):
            (t / name).mkdir()
            fn(t / name)
            if os.environ.get('KEEP'):
                shutil.copytree(t / name, pathlib.Path(os.environ['KEEP']) / name, dirs_exist_ok=True)
print(f'{len(failed)} failed' if failed else 'all passed' if IMAGING else 'skipped')
sys.exit(1 if failed else 0)
