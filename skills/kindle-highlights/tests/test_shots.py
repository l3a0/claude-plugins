#!/usr/bin/env python3
"""Check the scripts of the screenshot route: shot_strips.py, shot_blocks.py, shot_check.py, shot_split.py, shot_math.js
and shot_notes.py.

Every input is made up here, screenshots included, so no book text enters the repository. The checks that draw or read an
image need numpy, scipy and Pillow, and the formula checks need node. Each group skips where its tool is missing, and
fails instead when REQUIRE_IMAGING=1 or REQUIRE_NODE=1 asks for it, as CI does. KaTeX is replaced by a stand-in, and
Apple Vision by readings written here, so neither is needed.

    python3 skills/kindle-highlights/tests/test_shots.py

Prints one line per check and exits non-zero when any fails.
"""
import hashlib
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
    import numpy
    import scipy
    from PIL import Image, ImageDraw, ImageFont
    IMAGING = bool(numpy and scipy)
except ImportError:
    IMAGING = False


def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else f'  [{str(detail)[:900]}]'))
    if not ok:
        failed.append(name)


def run(d, script, *args):
    """Run one script in the run directory d and return it, with what it printed on both streams as .out."""
    program = ['node'] if script.endswith('.js') else [sys.executable, '-I']
    r = subprocess.run([*program, str(SCRIPTS / script), *map(str, args)], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8')
    r.out = r.stdout
    return r


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')


def get(path):
    return json.loads(path.read_text(encoding='utf-8'))


# A made-up book of six highlights over four strips. The third highlight is hidden by the export limit, and the fourth
# begins with the figure above its caption.
STRIPS = [('0001L', ['0001L1']), ('0001R', ['0001R1']), ('0002L', ['0002L1', '0002L2']), ('0002R', ['0002R1'])]
BATCH0 = r"""<<0001L>>
#### 1.1 Kites and Their Strings

A kite of area $A$ pulls on its string with a force that grows with the wind, and the string must hold the largest gust it meets.

[[EQ 0001L1]]
$$
F = \tfrac{1}{2} \rho v^2 A
$$

Write $v$ for the wind speed. A gust can treble the pull within a sec-
<<0001R>>
<cont>
ond, so the reel needs a brake.

- Silk is light but costs \$40 a reel.

- Hemp is heavy and cheap.

**SNIPPET 1.1 THE PULL OF A KITE**

[[CODE 0001R1]]
```python
def pull(area, wind):
    if wind > 0:
"""
BATCH1 = r"""<<0002L>>
<cont>
[[CODE 0002L1]]
```python
        return area * wind ** 2
```

Nobody exported this paragraph, so only its length says that it is a highlight of its own, and here it ends.

[[FIG 0002L2]]
alt: A line chart of pull against wind speed.

**FIGURE 1.1** The pull of three kites as the wind rises from calm to storm.

A second reader measured the same three kites on another day and found the same curve.
<<0002R>>
Tails steady a kite. The table gives the length that suits each area, with $|A|$ in square feet.

| Area | Tail |
| --- | --- |
| $|A| = 4$ | [[EQ 0002R1]] $\ell_4$ |

The 3$^{rd}$ kite flew best, on the $n$th try, as http://example.com/kites reports.
"""
BATCH0_CLOSED = BATCH0 + '```\n'
TEXTS = [
    '1.1 Kites and Their Strings A kite of area A pulls on its string with a force that grows with the wind, and the '
    'string must hold the largest gust it meets.',
    'Write v for the wind speed. A gust can treble the pull within a second, so the reel needs a brake. Silk is light but '
    'costs $40 a reel. Hemp is heavy and cheap. Snippet 1.1 The Pull of a Kite',
    None,
    'FIGURE 1.1 The pull of three kites as the wind rises from calm to storm.…',
    'Tails steady a kite. The table gives the length that suits each area, with |A| in square feet. Area Tail |A| = 4',
    'The 3rd kite flew best, on the nth try, as http://example.com/kites reports.',
]
EXTENTS = [165, 205, 108, 160, 130, 76]


def book(d):
    """Write the made-up run directory, as shot_strips.py, the agents and align_extents.py would have left it."""
    put(d / 'strips.json', [{'name': n, 'screen': f'screenshots/p-{n[:4]}.png', 'size': [1400, 900],
                             'crops': [[i, [10, 10, 60, 40]] for i in ids]} for n, ids in STRIPS])
    put(d / 'batches/batch0.md', BATCH0_CLOSED)
    put(d / 'batches/batch1.md', BATCH1)
    at, hs = 1000, []
    for k, (text, extent) in enumerate(zip(TEXTS, EXTENTS)):
        hs.append({'loc': 10 * k + 10, 'color': 'yellow', 'text': text, 'note': 'check the reel' if k == 1 else '',
                   'truncated': text is None or text.endswith('…'), 'hidden': text is None, 'start': at,
                   'end': at + extent - 1, 'extent': extent})
        at += extent + 50
    put(d / 'aligned.json', {'book': {'title': 'Kites', 'author': 'A. Flyer', 'asin': 'B000000000'}, 'highlights': hs})
    for _, ids in STRIPS:
        for i in ids:
            (d / 'crops').mkdir(exist_ok=True)
            (d / f'crops/{i}.png').write_bytes(b'crop ' + i.encode())


def edit(path, old, new):
    text = path.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    path.write_text(text.replace(old, new), encoding='utf-8')


def test_blocks(d):
    book(d)
    r = run(d, 'shot_blocks.py', 'batches')
    check('batches refuses while transcriptions exist', r.returncode != 0 and 'already holds' in r.out, r.out)
    r = run(d, 'shot_blocks.py', 'report')
    check('a full transcription passes the report', r.returncode == 0 and 'CHECK' not in r.out, r.out)
    check('the report counts each kind of block', '11 P, 1 EQ, 1 CODE, 1 FIG, 1 TABLE' in r.out, r.out)
    tex = [f['tex'] for f in get(d / 'formulas.json')]
    check('formulas.json holds the display and the inline maths', r'F = \tfrac{1}{2} \rho v^2 A' in tex and r'\ell_4' in tex
          and 'v' in tex and '40 a reel' not in ' '.join(tex), tex)
    for name, old, new, want in (
            ('an id left out', '[[FIG 0002L2]]\nalt: A line chart', 'A line chart', "no transcription: ['0002L2']"),
            ('an id used twice', '[[FIG 0002L2]]', '[[FIG 0002L1]]', '0002L1 is transcribed 2 times'),
            ('an id that no strip holds', '[[FIG 0002L2]]', '[[FIG 0009L2]]', "no strip holds: ['0009L2']"),
            ('a dollar sign with no partner', 'as http', 'for $5, as http', 'no partner'),
            ('text marked unreadable', 'flew best', 'flew [?]', 'unreadable'),
            ('a strip left out', '<<0002R>>', '', "no transcription: ['0002R']"),
            ('a marker over the wrong kind of block', '[[FIG 0002L2]]', '[[EQ 0002L2]]', 'followed by a block of kind'),
            ('a strip transcribed twice', '<<0002R>>', '<<0001R>>', 'transcribed twice')):
        edit(d / 'batches/batch1.md', old, new)
        r = run(d, 'shot_blocks.py', 'report')
        check(f'the report names {name}', r.returncode != 0 and want in r.out, r.out)
        put(d / 'batches/batch1.md', BATCH1)
    put(d / 'batches/batch0.md', BATCH0)
    r = run(d, 'shot_blocks.py', 'report')
    check('the report names a fence that never closes', r.returncode != 0 and 'never closes' in r.out, r.out)
    shutil.rmtree(d / 'batches')
    r = run(d, 'shot_blocks.py', 'batches', '--agents', 2)
    shares = [(d / f'batches/batch{k}.txt').read_text().split() for k in range(2)]
    check('batches gives every strip to one agent, in order', shares == [['0001L', '0001R'], ['0002L', '0002R']], shares)


def test_words(d):
    book(d)
    r = run(d, 'shot_check.py', 'words')
    words = (d / 'check-words.txt').read_text(encoding='utf-8')
    check('a true transcription has no word differences', r.returncode == 0 and words == '', r.out + words)
    edit(d / 'batches/batch0.md', 'the largest gust', 'the longest gust')
    edit(d / 'batches/batch1.md', 'FIGURE 1.1** The pull', 'FIGURE 1.1** The pull and lift')
    r = run(d, 'shot_check.py', 'words')
    words = (d / 'check-words.txt').read_text(encoding='utf-8').splitlines()
    check('a changed word is listed with its place', any("location 10, strip 0001L: notebook 'largest', transcription "
                                                         "'longest'" in w for w in words), words)
    check('an added word is listed', any('location 40' in w and "'and lift'" in w for w in words) and len(words) == 2, words)
    edit(d / 'batches/batch0.md', 'Write $v$ for', 'Write $w$ for')
    run(d, 'shot_check.py', 'words')
    letters = (d / 'check-letters.txt').read_text(encoding='utf-8')
    check('a changed variable is listed by its letter', "notebook 'v', transcription 'w'" in letters, letters)


def test_code(d):
    book(d)
    listing = {'0001R1': 'def pull(area, wind):\nif wind > O:', '0002L1': 'return area * wind ** 2'}

    def readings():
        put(d / 'code-ocr.json', {i: {'crop': hashlib.sha256((d / f'crops/{i}.png').read_bytes()).hexdigest()[:16],
                                      'text': ''.join(f'0.1\t0.1\t{x}\n' for x in t.split('\n'))} for i, t in listing.items()})
    readings()
    r = run(d, 'shot_check.py', 'code')
    code = (d / 'check-code.txt').read_text(encoding='utf-8').splitlines()
    check('a look-alike is listed as CASE and nothing else differs', len(code) == 1 and code[0].startswith(
        "CASE 0001R1: Vision 'O', transcription '0'"), code)
    check('a listing over two strips parses as one', '0 Python listings do not parse' in r.out, r.out)
    edit(d / 'batches/batch1.md', 'wind ** 2', 'wind ** 3')
    edit(d / 'batches/batch0.md', '    if wind > 0:', '   if wind > 0:')
    edit(d / 'batches/batch1.md', '        return', '  return')
    r = run(d, 'shot_check.py', 'code')
    code = (d / 'check-code.txt').read_text(encoding='utf-8')
    check('a changed digit is listed', "0002L1: Vision '2', transcription '3'" in code, code)
    check('wrong indentation, which Vision cannot show, is caught by parsing', 'CHECK the listing at 0001R1, 0002L1 does not '
          'parse' in r.out, r.out)


def test_split(d):
    book(d)
    r = run(d, 'shot_split.py')
    ranges = get(d / 'ranges.json')['ranges'] if r.returncode == 0 else r.out
    # blocks: 0 heading, 1 A kite, 2 EQ, 3 Write, 4 Silk, 5 Hemp, 6 snippet, 7 code, 8 hidden, 9 figure, 10 caption,
    # 11 second reader, 12 Tails, 13 table, 14 the last
    check('each highlight gets its blocks, the hidden one by length and the figure with its caption',
          ranges == [[0, 3], [3, 8], [8, 9], [9, 12], [12, 14], [14, 15]], ranges)
    check('the split says how many it placed by length', '1 of them placed by length' in r.out and 'CHECK' not in r.out, r.out)

    put(d / 'starts.json', {'1000': '1.1 Kites', str(get(d / 'aligned.json')['highlights'][2]['start']): '0002L2'})
    r = run(d, 'shot_split.py')
    check('starts.json that puts two highlights at one block is refused', r.returncode != 0 and 'out of order' in r.out, r.out)
    put(d / 'starts.json', {'7': 'Silk'})
    r = run(d, 'shot_split.py')
    check('starts.json with an unknown start is refused', r.returncode != 0 and 'no highlight' in r.out, r.out)
    put(d / 'starts.json', {str(get(d / 'aligned.json')['highlights'][2]['start']): 'A second reader'})
    r = run(d, 'shot_split.py')
    check('a start set by hand is obeyed even where it breaks the order, which stops the split', r.returncode != 0, r.out)
    (d / 'starts.json').unlink()

    edit(d / 'batches/batch1.md', 'square feet.\n\n| Area', 'square feet. The 3$^{rd}$ kite flew best, on the $n$th try.\n\n| Area')
    edit(d / 'batches/batch1.md', '\nThe 3$^{rd}$ kite flew best, on the $n$th try, as', '\nIt flew, as')
    r = run(d, 'shot_split.py')
    check('an opening found inside a paragraph is named', 'inside a paragraph on strip 0002R' in r.out, r.out)


def test_notes(d):
    book(d)
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--year', 1999)
    text = (d / 'out/notes.md').read_text(encoding='utf-8') if r.returncode == 0 else ''
    check('the notes are written and pass their own checks', r.returncode == 0 and 'CHECK' not in r.out, r.out)
    check('the notes open with the house heading and citation', text.startswith('# Kites — Kindle Highlights\n\n**A. Flyer** · '
          '1999 · Kindle (ASIN B000000000)\n') and '*Kites*, 1999, Kindle.' in text, text[:300])
    heads = re.findall(r'(?m)^### .*', text)
    check('each highlight has its location, and a blocked one its tag', heads == [
        '### Location 10 · yellow', '### Location 20 · yellow', '### Location 30 · yellow · ↻ recovered',
        '### Location 40 · yellow · ↻ recovered', '### Location 50 · yellow', '### Location 60 · yellow'], heads)
    for name, want in (
            ('an equation is a display block in the quote', '>\n> $$\n> F = \\tfrac{1}{2} \\rho v^2 A\n> $$\n'),
            ('a word split over two strips is joined', '> Write $v$ for the wind speed. A gust can treble the pull within a second, so'),
            ('a bullet from the transcription is kept', '>\n> - Silk is light but costs \\$40 a reel.\n>\n> - Hemp'),
            ('a snippet title is a heading', '> #### SNIPPET 1.1 THE PULL OF A KITE\n'),
            ('a listing over two strips is one code block', '> ```python\n> def pull(area, wind):\n>     if wind > 0:\n'
                                                            '>         return area * wind ** 2\n> ```\n'),
            ('a figure links its image under its number', '> ![A line chart of pull against wind speed.](images/figure-01-01-page-0002.png)\n'),
            ('a bar inside maths does not end a table cell', '> | $\\vert A\\vert = 4$ | $\\ell_4$ |\n'),
            ('maths that touches a letter takes it in', 'on the $n\\text{th}$ try, as <http://example.com/kites> reports.'),
            ('the reader\'s own note follows the text', '> **Note:** check the reel\n')):
        check(name, want in text, text)
    check('the figure is copied', (d / 'out/images/figure-01-01-page-0002.png').read_bytes() == b'crop 0002L2')
    check('the file ends in one newline', text.endswith('reports.\n') and not text.endswith('\n\n'), repr(text[-30:]))
    check('notes-formulas.json holds the finished formulas', {f['tex'] for f in get(d / 'notes-formulas.json')} >=
          {r'\vert A\vert = 4', r'n\text{th}', r'F = \tfrac{1}{2} \rho v^2 A'}, get(d / 'notes-formulas.json'))

    r = run(d, 'shot_notes.py', 'write', 'out/notes.md')
    check('a rerun without --force keeps the notes', r.returncode != 0 and '--force' in r.out
          and (d / 'out/notes.md').read_text(encoding='utf-8') == text, r.out)
    put(d / 'marks.json', [{'strip': '0001R', 'starts': 'Silk', 'mark': '1.'}, {'strip': '0001R', 'starts': '- Hemp', 'mark': '• •'}])
    put(d / 'out/images/old.png', 'x')
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
    text = (d / 'out/notes.md').read_text(encoding='utf-8')
    check('marks.json sets a number and an inner bullet', '> 1. Silk is' in text and '>   - Hemp is' in text, text)
    check('an image the notes do not link is named', r.returncode == 1 and 'images/old.png is not linked' in r.out, r.out)
    put(d / 'marks.json', [{'strip': '0001R', 'starts': 'Flax', 'mark': '•'}])
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
    check('a mark for no paragraph is refused', r.returncode != 0 and '0 paragraphs' in r.out, r.out)
    (d / 'marks.json').unlink()
    edit(d / 'batches/batch0.md', 'Hemp is heavy', 'Hemp was heavy')
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
    check('a split made before a correction is refused', r.returncode != 0 and 'run shot_split.py again' in r.out, r.out)


KATEX = """exports.renderToString = (tex, o) => {
  if (tex.includes('\\\\bad')) throw new Error('unknown command \\\\bad');
  return '<span class="katex-display">' + tex.length + '</span>';
};
"""


def test_math(d):
    r = run(d, 'shot_math.js', 'check')
    check('missing KaTeX is named with its fix', r.returncode == 1 and 'npm install katex' in r.out, r.out)
    put(d / 'node_modules/katex/index.js', KATEX)
    put(d / 'node_modules/katex/dist/katex.min.css', '')
    one = [{'id': '0001L1', 'strip': '0001L', 'display': True, 'tex': 'x^2'}]
    put(d / 'formulas.json', one)
    r = run(d, 'shot_math.js', 'check')
    check('formulas that compile pass', r.returncode == 0 and '1 formulas' in r.out and ' 0 do not compile' in r.out, r.out)
    put(d / 'formulas.json', one + [{'id': None, 'strip': '0002L', 'display': False, 'tex': '\\bad{x}'}])
    r = run(d, 'shot_math.js', 'check')
    check('a formula that does not compile fails, with its strip', r.returncode == 1 and 'ERROR in the text on strip 0002L' in r.out, r.out)
    header = b'\x89PNG\r\n\x1a\n' + bytes(4) + b'IHDR' + (800).to_bytes(4, 'big') + (300).to_bytes(4, 'big')
    (d / 'crops').mkdir()
    (d / 'crops/0001L1.png').write_bytes(header)
    put(d / 'formulas.json', one * 30)
    # a browser that draws nothing keeps the check from depending on one
    r = subprocess.run(['node', str(SCRIPTS / 'shot_math.js'), 'sheets'], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding='utf-8', env={**os.environ, 'CHROME': shutil.which('true')})
    pages = [p.read_text(encoding='utf-8') for p in sorted((d / 'sheets').glob('*.html'))]
    check('the sheets hold every display equation beside its crop', len(pages) > 1 and sum(p.count('<section>') for p in pages) == 30
          and pages[0].count('src="../crops/0001L1.png"') == pages[0].count('<section>'), r.stdout)
    check('a browser that draws no picture is reported', 'no picture of sheet0.html' in r.stdout, r.stdout)


GOLD, PAGE, TEXT = (91, 84, 22), (18, 18, 18), (171, 171, 171)
WIDTH, HEIGHT = 3024, 1200


def screen(path, columns, page=PAGE):
    """Draw one screen of a dark-theme reader. columns is {left edge: [(y, 'text' or 'image', words)]}."""
    im = Image.new('RGB', (WIDTH, HEIGHT), page)
    pen, font = ImageDraw.Draw(im), ImageFont.load_default(40)
    for x, rows in columns.items():
        for y, kind, words in rows:
            tall = 60 if kind == 'text' else 160  # the highlight leaves a thin gap under each line
            pen.rectangle((x, y, x + 1200, y + tall - 6), fill=GOLD if kind != 'plain' else page)
            pen.text((x + 12, y + 6 if tall == 60 else y + 50), words, font=font, fill=TEXT if kind != 'image' else (12, 11, 3))
    im.save(path)


def test_strips(d):
    (d / 'screenshots').mkdir()
    line = 'The quick brown kite hangs over the lazy river'
    full = [(y, 'text', line) for y in range(200, 1000, 60)]
    screen(d / 'screenshots/p-0001.png', {250: full, 1560: full})
    screen(d / 'screenshots/p-0002.png', {250: [(300, 'text', line), (360, 'image', 'F = m a + b x c'), (520, 'text', 'and on')],
                                          1560: [(400, 'plain', 'nothing here is highlighted')]})
    shutil.copy(d / 'screenshots/p-0002.png', d / 'screenshots/p-0003.png')
    screen(d / 'screenshots/p-0005.png', {1560: [(700, 'text', 'the last words')]})
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'screenshots/*.png')
    cfg = get(d / 'shots.json') if r.returncode == 0 else {}
    check('probe finds the highlight colour', cfg and all(abs(a - b) <= 6 for a, b in zip(cfg['colors'][0], GOLD)), r.out)
    cols = cfg.get('columns', {})
    check('probe finds both columns', list(cols) == ['L', 'R'] and abs(cols['L'][0] - 250) < 15 and abs(cols['L'][1] - 1451) < 15
          and abs(cols['R'][0] - 1560) < 15, cfg)
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'screenshots/*.png')
    check('probe keeps a shots.json that exists', r.returncode != 0 and '--force' in r.out, r.out)

    r = run(d, 'shot_strips.py', 'cut')
    table = get(d / 'strips.json') if r.returncode == 0 else []
    check('cut makes one strip per highlighted column', [s['name'] for s in table] == ['0001L', '0001R', '0002L', '0005R'], r.out)
    check('only the dark ink is taken for an image', [i for s in table for i, _ in s['crops']] == ['0002L1'], table)
    box = table[2]['crops'][0][1] if len(table) > 2 and table[2]['crops'] else [0] * 4
    check('the image box covers the whole equation', box[1] <= 412 and box[3] >= 440 and 500 <= box[3] + box[1] <= 950, box)
    check('a repeated screen is left out and named', 'repeats of the screen before: [3]' in r.out, r.out)
    check('a missing screen number is named', 'MISSING screen numbers: [4]' in r.out, r.out)
    crop = numpy.asarray(Image.open(d / 'crops/0002L1.png')) if (d / 'crops/0002L1.png').exists() else numpy.zeros((2, 2))
    check('a crop is black on white', crop.max() == 255 and crop.min() < 60 and numpy.median(crop) > 240, crop.shape)
    put(d / 'batches/batch0.md', '<<0001L>>\n')
    r = run(d, 'shot_strips.py', 'cut')
    check('cut refuses once a transcription exists', r.returncode != 0 and '--force' in r.out, r.out)

    (d / 'light').mkdir()
    screen(d / 'light/p-1.png', {250: full}, page=(250, 250, 250))
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'light/*.png', '--force')
    check('a light page is refused, with the fix', r.returncode != 0 and 'dark page theme' in r.out, r.out)


def test_marks(d):
    book(d)
    put(d / 'shots.json', {'columns': {'L': [250, 1450], 'R': [1560, 2760]}, 'top': 100, 'bottom': 1100})
    (d / 'screenshots').mkdir()
    for n in ('0001', '0002'):
        Image.new('RGB', (WIDTH, HEIGHT)).save(d / f'screenshots/p-{n}.png')
    right = 1560 / WIDTH
    # a marker left of its column, one on its own, and one that the reading lacks although the line is indented
    rows = [(0.10, 0.09, '1.1 Kites and Their Strings'), (0.2, 0.0833, 'A kite of area A pulls on its string'),
            (0.30, right, 'ond, so the reel needs a brake.'), (0.40, right - 0.004, '• Silk is light but costs $40 a reel.'),
            (0.50, right + 0.024, 'Hemp is heavy and cheap.'), (0.50, right + 0.0195, 'b.')]
    put(d / 'pages-ocr/p-0001.tsv', ''.join(f'{y}\t{x}\t{t}\n' for y, x, t in rows))
    rows = [(0.10, 0.0833 + 0.03, 'Nobody exported this paragraph, so only its length')]
    put(d / 'pages-ocr/p-0002.tsv', ''.join(f'{y}\t{x}\t{t}\n' for y, x, t in rows))
    r = run(d, 'shot_notes.py', 'marks')
    marks = {f['starts'][:12]: f['mark'] for f in get(d / 'marks-found.json')} if r.returncode == 0 else r.out
    check('a bullet and a letter are read from the page', isinstance(marks, dict) and marks.get('- Silk is li') == '•'
          and marks.get('- Hemp is he') == 'b.', marks)
    check('an indented paragraph with no marker is listed', "0002L 'Nobody exported" in r.out and 'indented like' in r.out, r.out)
    check('a letter with nothing before it is listed', "marked 'b.', and the marker before it is 'nothing'" in r.out, r.out)
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md')
    text = (d / 'out/notes.md').read_text(encoding='utf-8') if (d / 'out/notes.md').exists() else r.out
    check('the notes take the markers found on the page', '> - Silk is' in text and '> b. Hemp is' in text, text)


with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    groups = [('blocks', test_blocks), ('words', test_words), ('code', test_code), ('split', test_split), ('notes', test_notes)]
    for name, ready, required, more in (
            ('the formula checks: no node', shutil.which('node'), 'REQUIRE_NODE', [('math', test_math)]),
            ('the image checks: no numpy, scipy or Pillow', IMAGING, 'REQUIRE_IMAGING',
             [('strips', test_strips), ('marks', test_marks)])):
        if ready:
            groups += more
        elif os.environ.get(required) == '1':
            check(f'the tools that {required}=1 asks for are installed', False, name)
        else:
            print('skip ' + name)
    for name, fn in groups:
        (t / name).mkdir()
        fn(t / name)
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(1 if failed else 0)
