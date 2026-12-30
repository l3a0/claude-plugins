#!/usr/bin/env python3
"""Check the scripts that read page captures into passages.json: shot_ocr.py, shot_glyphs.py and shot_passages.py.

Each check draws its own pages with a font that comes with Pillow, and writes the readings that Apple Vision would give, so
no book text enters the repository and neither macOS nor Vision is needed. The words are made up. It needs numpy, scipy and
Pillow. It skips where they are missing, and fails instead when REQUIRE_IMAGING=1 asks for them, as CI does.

    python3 skills/kindle-highlights/tests/test_captures.py

Prints one line per check and exits non-zero when any fails.
"""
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
    """Return one word as an array of ink from 0 to 1, whose baseline is row 40. style can be i for italic, b for bold."""
    font, bars = ImageFont.load_default(34), {'—': 34, '–': 18, '•': 9}  # Pillow's font has neither dashes nor bullets
    im = Image.new('L', (int(font.getlength(text)) + 40 * len(text) + 40, 60), 0)
    draw, x = ImageDraw.Draw(im), 12
    for part in re.findall('[—–•]|[^—–•]+', text):
        if part in bars:
            draw.rectangle((x + 2, 23 if part == '•' else 28, x + 1 + bars[part], 32 if part == '•' else 30), fill=255)
            x += bars[part] + 4
        else:
            draw.text((x, 40), part, font=font, fill=255, anchor='ls', stroke_width=1 if 'b' in style else 0)
            x += round(font.getlength(part))
    if 'i' in style:
        im = im.transform(im.size, Image.AFFINE, (1, 0.2, -8, 0, 1, 0), Image.BICUBIC)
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
    can hold style, note (a number behind it), dim (no highlight) and seen (what Vision reads there)."""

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
            on = lit and not o.get('dim')
            if on:
                a = end if end is not None else start - 4
                page[y - 34:y + 12, a:start + ink.shape[1] + 4] = GOLD
            color = np.array(o.get('color', TEXT))
            spot = page[y - 40:y + 20, start:start + ink.shape[1]]
            spot[:] = spot * (1 - ink[..., None]) + color * ink[..., None]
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
            if o.get('seen', text):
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
    """One book that holds a case of everything the script settles, and of what it must report."""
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
    code = "import sys; sys.path.insert(0, sys.argv[1]); from passages import load_passages; print(len(load_passages()))"
    r = subprocess.run([sys.executable, '-c', code, str(SCRIPTS)], cwd=d, capture_output=True, encoding='utf-8')
    check('passages.py takes the file', r.stdout.strip() == '3', r.stdout + r.stderr)

    put(d / 'fixes.json', [{'at': '0002L', 'from': 'costs \\$5 or 3', 'to': 'costs \\$6 or 3'},
                           {'at': '0002R', 'from': 'no such words', 'to': 'x'}])
    r = run(d, 'shot_passages.py')
    text = get(d / 'passages.json')['passages'][1]['paras'][0]
    check('a fix is applied, and its CHECK is gone', '\\$6 or 3' in text and "'$5'" not in r.out, r.out)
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
          == '**a** ***b*** **c**', write(['a', 'b'], [' ', None], ['b', 'ib'], [' ', None], ['c', 'b']))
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

    fixes = [{'at': '0001L', 'from': 'a hut', 'to': 'a hat'}, {'at': '0001R', 'from': 'mill', 'to': 'mill'}]
    put(d / 'fixes.json', fixes)
    found = [{'paras': ['a hut by the mill'], 'columns': ['0001L', '0001R']}]
    here = os.getcwd()
    os.chdir(d)
    left = p.settle(found, [('0001L', 9, "the readings differ in 'hut'"), ('0001R', 9, "the readings differ in 'hut'"),
                            ('0001R', 9, "the hyphen at a line's end: mi-ll is written mill")])
    os.chdir(here)
    check('a fix settles the checks of its own column whose words it holds', found[0]['paras'] == ['a hat by the mill']
          and left == [('0001R', 9, "the readings differ in 'hut'")], (found, left))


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
        for name, fn in (('reading', test_reading), ('layout', test_layout), ('parts', test_parts), ('refusals', test_refusals)):
            (t / name).mkdir()
            fn(t / name)
            if os.environ.get('KEEP'):
                shutil.copytree(t / name, pathlib.Path(os.environ['KEEP']) / name, dirs_exist_ok=True)
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(1 if failed else 0)
