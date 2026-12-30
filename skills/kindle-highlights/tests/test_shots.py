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
# About the length of each highlight's text, counted by hand as Amazon would, with an image as one. A few are off by up to
# ten, as a real extent is. The hidden one, the third, is exact.
EXTENTS = [165, 205, 108, 160, 130, 76]


def book(d):
    """Write the made-up run directory, as shot_strips.py, the agents and align_extents.py would have left it."""
    put(d / 'strips.json', [{'name': n, 'screen': f'screenshots/p-{n[:4]}.png', 'size': [1400, 900], 'ink': 0,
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
    tex = [f['tex'] for f in get(d / 'formulas.json')['formulas']]
    check('formulas.json holds the display and the inline maths', r'F = \tfrac{1}{2} \rho v^2 A' in tex and r'\ell_4' in tex
          and 'v' in tex and '40 a reel' not in ' '.join(tex), tex)
    for name, old, new, want in (
            ('an id left out', '[[FIG 0002L2]]\nalt: A line chart', 'A line chart', "no transcription: ['0002L2']"),
            ('an id used twice', '[[FIG 0002L2]]', '[[FIG 0002L1]]', '0002L1 is transcribed 2 times'),
            ('an id that no strip holds', '[[FIG 0002L2]]', '[[FIG 0009L2]]', "no strip holds: ['0009L2']"),
            ('a dollar sign with no partner', 'as http', 'for $5, as http', 'no partner'),
            ('a figure with no alt line', 'alt: A line chart', 'A line chart', 'needs a line that starts alt:'),
            ('a strip with nothing under its header', BATCH1[BATCH1.index('Tails'):], '', "nothing under it: ['0002R']"),
            ('text before the first strip', '<<0002L>>', 'Here is the text.\n<<0002L>>', 'before its first <<strip>> line'),
            ('an equation in a cell with no maths', '[[EQ 0002R1]] $\\ell_4$', '[[EQ 0002R1]]', 'needs its maths right after it'),
            ('an equation in a sentence with no maths', '[[EQ 0002R1]] $\\ell_4$ |\n', '4 |\n\nIts [[EQ 0002R1]] is long.\n',
             'needs its maths right after it'),
            ('a bar in code in a table', '| $|A| = 4$ |', '| `$a || $b` |', 'pairs with one past a |'),
            ('an empty listing', '        return area * wind ** 2\n', '', 'followed by an empty block'),
            ('text marked unreadable', 'flew best', 'flew [?]', 'unreadable'),
            ('a strip left out', '<<0002R>>', '', "no transcription: ['0002R']"),
            ('a marker over the wrong kind of block', '[[FIG 0002L2]]', '[[EQ 0002L2]]', 'followed by a block of kind'),
            ('a strip transcribed twice', '<<0002R>>', '<<0001R>>', 'transcribed twice')):
        edit(d / 'batches/batch1.md', old, new)
        r = run(d, 'shot_blocks.py', 'report')
        check(f'the report names {name}', r.returncode != 0 and want in r.out, r.out)
        put(d / 'batches/batch1.md', BATCH1)
    edit(d / 'batches/batch1.md', '| $|A| = 4$ |', r'| `$a \|\| $b` or \`a\' |')
    r = run(d, 'shot_blocks.py', 'report')
    check('a bar written for a table passes the report', r.returncode == 0 and 'CHECK' not in r.out, r.out)
    put(d / 'batches/batch1.md', BATCH1)
    table = get(d / 'strips.json')  # a highlight that covers only the blank under a column's text gives a strip of nothing
    put(d / 'strips.json', [*table, {**table[0], 'name': '0003L', 'crops': []}])
    put(d / 'batches/batch1.md', BATCH1 + '<<0003L>>\n')
    r = run(d, 'shot_blocks.py', 'report')
    check('an empty strip with no ink passes the report', r.returncode == 0 and 'CHECK' not in r.out, r.out)
    put(d / 'strips.json', table)
    put(d / 'batches/batch1.md', BATCH1)
    put(d / 'batches/batch0.md', BATCH0)
    r = run(d, 'shot_blocks.py', 'report')
    check('the report names a fence that never closes', r.returncode != 0 and 'never closes' in r.out, r.out)
    shutil.rmtree(d / 'batches')
    r = run(d, 'shot_blocks.py', 'batches', '--agents', 2)
    shares = [(d / f'batches/batch{k}.txt').read_text().split() for k in range(2)]
    check('batches gives every strip to one agent, in order', shares == [['0001L', '0001R'], ['0002L', '0002R']], shares)


    many = [f'{n:04d}L' for n in range(1, 9)]
    line = 'A steady wind lifts the kite, and a loose string lets it fall. '
    put(d / 'strips.json', [{'name': n, 'screen': 'p.png', 'size': [1400, 900], 'crops': [], 'ink': 5300} for n in many])
    put(d / 'batches/batch0.md', ''.join(f'<<{n}>>\n{line * (2 if n == "0005L" else 4)}\n\n' for n in many))
    r = run(d, 'shot_blocks.py', 'report')
    check('a transcription cut short is told by its ink', r.returncode != 0 and 'strip 0005L has 100 letters, and its ink calls for '
          'about 200' in r.out and r.out.count('CHECK') == 1, r.out)
    put(d / 'batches/batch0.md', ''.join(f'<<{n}>>\n{line * 4}\n\n' for n in many[:4])
        + ''.join(f'<<{n}>>\n**{line.strip()}** {line}{line[:20]}\n\n' for n in many[4:]))
    r = run(d, 'shot_blocks.py', 'report')
    check('bold letters count for the ink they take', 'letters' not in r.out, r.out)


def test_joins(d):
    book(d)
    edit(d / 'batches/batch1.md', '| $|A| = 4$ | [[EQ 0002R1]] $\\ell_4$ |\n', '| $|A| = 4$ | [[EQ 0002R1]] $\\ell_4$ |\n<<0003L>>\n'
         '| Area | Tail |\n| --- | --- |\n| nine | long |\n\nA kite in a low-\n<<0003R>>\n<cont>\nwind field sinks.\n\n')
    put(d / 'strips.json', get(d / 'strips.json') + [{'name': n, 'screen': 'p.png', 'size': [1, 1], 'crops': []}
                                                     for n in ('0003L', '0003R')])
    r = run(d, 'shot_blocks.py', 'report')
    check('a hyphen stays where the book has no such whole word', "'low-wind' on strip 0003R" in r.out, r.out)
    hs = get(d / 'aligned.json')
    hs['highlights'][4].update(text=TEXTS[4] + ' nine long', extent=140)
    hs['highlights'].insert(5, {**hs['highlights'][5], 'loc': 55, 'start': 5000, 'extent': 33, 'text': 'A kite in a low-wind field sinks.'})
    put(d / 'aligned.json', hs)
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'notes.md')
    text = (d / 'notes.md').read_text(encoding='utf-8') if (d / 'notes.md').exists() else ''
    check('a table over two strips keeps every row and one heading', '$\\ell_4$ |\n> | nine | long |' in text and text.count('| Area') == 1,
          r.out + text[-700:])
    check('a compound over two strips keeps its hyphen in the notes', '> A kite in a low-wind field sinks.\n' in text, text[-700:])
    for name in ('shot_split.py', 'shot_check.py words'):
        (d / 'batches/batch1.md').rename(d / 'batches/away')
        r = run(d, *name.split())
        check(f'{name} refuses while a strip has no transcription', r.returncode != 0 and 'strips with no transcription' in r.out, r.out)
        (d / 'batches/away').rename(d / 'batches/batch1.md')


def test_brief(d):
    sys.path.insert(0, str(SCRIPTS))
    import shot_blocks
    import shot_check
    brief = (SCRIPTS.parent / 'templates/strip-brief.md').read_text(encoding='utf-8')
    kinds = set(re.findall(r'\[\[([A-Z]+) \d{4}[A-Z]\d+\]\]', brief))
    check('the scripts read every kind of marker that the brief sets', kinds == set(shot_blocks.KINDS) - {'P'}, kinds)
    cut = re.findall(r'`(# \[[^`]*)`', brief)
    check('the scripts read the mark for a line that the e-book cuts', len(cut) == 1 and shot_check.CUT.fullmatch(cut[0]), cut)
    agent = (SCRIPTS.parents[2] / 'agents/strip-reader.md').read_text(encoding='utf-8')
    check('the transcribing agent has no shell', re.search(r'(?m)^tools: (.*)$', agent)[1] == 'Read, Write', agent[:900])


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
    hs = get(d / 'aligned.json')
    hs['highlights'][5]['text'] = 'These words are nowhere in the strips that were transcribed'
    put(d / 'aligned.json', hs)
    r = run(d, 'shot_check.py', 'words')
    check('a highlight that could not be compared is named', 'not found in the transcription: locations [60]' in r.out, r.out)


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
    (d / 'crops/0001R1.png').write_bytes(b'another crop')
    r = run(d, 'shot_check.py', 'code')
    check('a reading of an older crop is not used', r.returncode != 0 or '0001R1' not in (d / 'check-code.txt').read_text(), r.out)
    (d / 'crops/0001R1.png').write_bytes(b'crop 0001R1')
    r = run(d, 'shot_check.py', 'code')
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

    start = {h['loc']: str(h['start']) for h in get(d / 'aligned.json')['highlights']}
    put(d / 'starts.json', {start[60]: 'Tails steady', start[50]: 'A second reader'})
    r = run(d, 'shot_split.py')
    check('starts set by hand move the highlights', r.returncode == 0 and get(d / 'ranges.json')['ranges'] ==
          [[0, 3], [3, 8], [8, 9], [9, 11], [11, 12], [12, 15]], r.out)
    check('a highlight far from its extent is named', 'CHECK location 60 is +' in r.out, r.out)
    put(d / 'starts.json', {'1000': '1.1 Kites', str(get(d / 'aligned.json')['highlights'][2]['start']): '0002L2'})
    r = run(d, 'shot_split.py')
    check('starts.json that puts two highlights at one block is refused', r.returncode != 0 and 'out of order' in r.out, r.out)
    put(d / 'starts.json', {'7': 'Silk'})
    r = run(d, 'shot_split.py')
    check('starts.json with an unknown start is refused', r.returncode != 0 and 'no highlight' in r.out, r.out)
    put(d / 'starts.json', {str(get(d / 'aligned.json')['highlights'][2]['start']): 'A second reader'})
    r = run(d, 'shot_split.py')
    check('a start set by hand is obeyed even where it breaks the order, which stops the split', r.returncode != 0
          and 'at the same block or out of order' in r.out, r.out)
    (d / 'starts.json').unlink()

    edit(d / 'batches/batch1.md', 'square feet.\n\n| Area', 'square feet. The 3$^{rd}$ kite flew best, on the $n$th try.\n\n| Area')
    edit(d / 'batches/batch1.md', '\nThe 3$^{rd}$ kite flew best, on the $n$th try, as', '\nIt flew, as')
    r = run(d, 'shot_split.py')
    check('an opening found inside a paragraph is named', 'inside a paragraph on strip 0002R' in r.out, r.out)

    # a heading before the hidden highlight: length alone would put the break after it, because the text fits better there
    book(d)
    edit(d / 'batches/batch1.md', 'Nobody exported', '#### 1.2 Reels and Brakes\n\nNobody exported')
    hs = get(d / 'aligned.json')
    hs['highlights'][2]['extent'] += 10
    put(d / 'aligned.json', hs)
    r = run(d, 'shot_split.py')
    check('a hidden highlight takes the heading before it, not the one before', get(d / 'ranges.json')['ranges'][1:3] ==
          [[3, 8], [8, 10]], r.out)


def test_rising(d):
    sys.path.insert(0, str(SCRIPTS))
    from shot_blocks import rising
    check('a match out of order gives way to the longest run in order', rising([(0, 5), (1, 900), (2, 40), (3, 60)]) ==
          [(0, 5), (2, 40), (3, 60)], rising([(0, 5), (1, 900), (2, 40), (3, 60)]))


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
    check('notes-formulas.json holds the finished formulas', {f['tex'] for f in get(d / 'notes-formulas.json')['formulas']} >=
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
    run(d, 'shot_split.py')
    whole = (d / 'batches/batch1.md').read_text(encoding='utf-8')
    edit(d / 'batches/batch1.md', '[[FIG 0002L2]]\nalt: A line chart of pull against wind speed.\n', '')
    for step in (['shot_split.py'], ['shot_notes.py', 'write', 'out/notes.md', '--force']):
        r = run(d, *step)
        check(f'{step[0]} refuses a transcription that lost an image', r.returncode != 0 and "['0002L2']" in r.out, r.out)
    put(d / 'batches/batch1.md', whole)
    for name, change in (('starts.json', lambda: put(d / 'starts.json', {})),
                         ('an extent in aligned.json', lambda: edit(d / 'aligned.json', '"extent": 108', '"extent": 109'))):
        change()
        r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
        check(f'a split made before a change to {name} is refused', r.returncode != 0 and 'run shot_split.py again' in r.out, r.out)
        run(d, 'shot_split.py')

    put(d / 'two/images/figure-01-01-page-0002.png', 'a figure of another book')
    r = run(d, 'shot_notes.py', 'write', 'two/notes.md')
    check('an image of another book is not replaced', r.returncode != 0 and 'holds another image' in r.out
          and (d / 'two/images/figure-01-01-page-0002.png').read_text() == 'a figure of another book', r.out)
    edit(d / 'batches/batch1.md', 'chart of pull against wind speed.\n', 'chart of pull against wind speed.\n\n[[FIG 0002L3]]\nalt: The three '
         'kites.\n')
    edit(d / 'strips.json', '["0002L2", [10, 10, 60, 40]]', '["0002L2", [10, 10, 60, 40]], ["0002L3", [10, 50, 60, 90]]')
    (d / 'crops/0002L3.png').write_bytes(b'crop 0002L3')
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'three/notes.md')
    made = {p.name: p.read_bytes() for p in (d / 'three/images').glob('*')} if (d / 'three/images').exists() else r.out
    check('two images of one figure on one page both survive', made == {
        'figure-01-01-page-0002.png': b'crop 0002L2', 'figure-01-01-2-page-0002.png': b'crop 0002L3'}, made)
    was = 'found the same curve'
    for now in ('found <script src="x"></script> the same curve', 'found the same ![x](http://a.example/p.gif) curve',
                'found <img src="https://a.example/p.gif"> curve', 'found <img alt="1 < 2" src="//a.example/p.gif"> curve',
                'found the same ![x][r] curve', 'same.\n\n[r]: http://a.example/p.gif\n\nA curve', 'found \\`<img src=x>\\` curve',
                'found ` the <img src=x> same `` curve', 'same.\n\n1. [r]: http://a.example/p.gif\n\nA curve',
                'same.\n\n[r]: p.gif "a \\" b"\n\nA curve',
                'same.\n\n[r]: <http://a.example/p q.gif>\n\nA curve',
                'same.\n\n| a | b | c |\n| --- | --- | --- |\n| ` | <img src=x> | ` |\n\nA curve'):
        edit(d / 'batches/batch1.md', was, now)
        run(d, 'shot_split.py')
        r = run(d, 'shot_notes.py', 'write', 'four/notes.md', '--force')
        check(f'{now!r}, an HTML tag or an outside image in the text, is named', r.returncode == 1
              and 'holds an HTML tag' in r.out, r.out)
        was = now
    edit(d / 'batches/batch1.md', was, 'found $a<b$, <sup>2</sup> and `<b>` in the same curve\n\nRun `curl http://a.example/k` and `if ($i<f($r))`.\n\n[1]\\: Smith\n\n[Note]:\n\n[0,1]: This is a pair.\n\n[^1]: Ibid.\n\n'
         '| Name<sup>3</sup> | `List<int>` |\n| --- | --- |\n| $a<b$ | ``a ` <b>`` |\n| `$HOME` | what `cd $OLDPWD` leaves |\n| `Low\' $P(x|y)$ | `High\' |\n\n````text\n```\n<b>x</b>\n  ```\n````\n\nThe end')
    edit(d / 'batches/batch1.md', 'alt: The three kites.', 'alt: The three kites [a] and Z[z] in a row.')
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'four/notes.md', '--force')
    text = (d / 'four/notes.md').read_text(encoding='utf-8')
    check('a less-than sign in maths, a footnote and a tag in code are not named', r.returncode == 0 and '$a< b$' in text, r.out)
    check('text and code in a table keep their less-than signs', '| Name<sup>3</sup> | `List<int>` |' in text
          and '| $a< b$ | ``a ` <b>`` |\n> | `$HOME` | what `cd $OLDPWD` leaves |' in text, text)
    check('two backticks in two cells are no code', "| `Low' $P(x\\vert y)$ | `High' |" in text, text)
    check('code in a sentence is kept as it is', 'Run `curl http://a.example/k` and `if ($i<f($r))`.' in text, text)
    r = run(d, 'shot_blocks.py', 'report')
    check('a dollar sign in code is no maths', 'i<f(' not in str(get(d / 'formulas.json')) and 'no partner' not in r.out, r.out)
    check('no line of a listing closes it', '> ````text\n> ```\n> <b>x</b>\n>   ```\n> ````\n' in text, text)
    made = (d / 'notes-formulas.json').read_text(encoding='utf-8')
    edit(d / 'four/notes.md', 'in the same curve', 'in the very same curve')
    r = run(d, 'shot_notes.py', 'check', 'four/notes.md')
    now = get(d / 'notes-formulas.json')
    check('check reads the notes again after an edit by hand', r.returncode == 0 and now['notes'][0] == 'four/notes.md'
          and now['notes'] != json.loads(made)['notes'], r.out)
    edit(d / 'batches/batch0.md', 'v^2', 'v^3')
    made = (d / 'notes-formulas.json').read_text(encoding='utf-8')
    r = run(d, 'shot_notes.py', 'check', 'four/notes.md')
    check('check refuses notes that lack a later correction', r.returncode != 0 and 'lacks that correction' in r.out
          and (d / 'notes-formulas.json').read_text(encoding='utf-8') == made, r.out)
    run(d, 'shot_split.py')
    run(d, 'shot_notes.py', 'write', 'four/second.md')
    r = run(d, 'shot_notes.py', 'check', 'four/notes.md')
    check('check refuses notes that were not written last', r.returncode != 0 and 'second.md was written after' in r.out, r.out)
    r = run(d, 'shot_notes.py', 'check', 'four/note.md')
    check('check says that a mistyped file is not there', 'no four/note.md here' in r.out and 'Traceback' not in r.out, r.out)
    (d / 'four/second.md').replace(d / 'four/third.md')
    r = run(d, 'shot_notes.py', 'check', 'four/third.md')
    check('check takes the notes that were written last, under a new name', r.returncode == 0, r.out)
    whole = (d / 'aligned.json').read_text(encoding='utf-8')
    edit(d / 'aligned.json', 'check the reel', 'check the reel twice')
    r = run(d, 'shot_notes.py', 'check', 'four/third.md')
    check('check refuses notes that lack a later change to aligned.json', r.returncode != 0 and 'lacks that correction' in r.out, r.out)
    put(d / 'aligned.json', whole)
    put(d / 'marks.json', [{'strip': '0001R', 'starts': 'Silk', 'mark': '1.'}])
    r = run(d, 'shot_notes.py', 'check', 'four/third.md')
    check('check refuses notes that lack a later mark', r.returncode != 0 and 'lacks that correction' in r.out, r.out)
    (d / 'marks.json').unlink()
    if shutil.which('git'):
        (d / 'repo').mkdir()
        subprocess.run(['git', 'init', '-q'], cwd=d / 'repo', check=True)
        r = run(d, 'shot_notes.py', 'write', 'repo/new/notes.md')
        check('notes are not written into a git repository', r.returncode != 0 and 'inside a git repository' in r.out
              and not (d / 'repo/new').exists(), r.out)


KATEX = """exports.renderToString = (tex, o) => {
  if (tex.includes('\\\\bad')) throw new Error('unknown command \\\\bad');
  return '<span class="katex-display">' + tex.length + '</span>';
};
"""


def test_math(d):
    r = run(d, 'shot_math.js', 'check')
    check('missing KaTeX is named with its fix', r.returncode == 1 and 'npm install --ignore-scripts katex@' in r.out, r.out)
    put(d / 'node_modules/katex/index.js', KATEX)
    put(d / 'node_modules/katex/dist/katex.min.css', '')
    one = [{'id': '0001L1', 'strip': '0001L', 'display': True, 'tex': 'x^2'}]
    (d / 'batches').mkdir()
    put(d / 'batches/batch0-1.md', '<<0001L>>\n')
    put(d / 'batches/batch0-2.md', '<<0002L>>\nπ\n')
    source = hashlib.sha256('<<0001L>>\n<<0002L>>\nπ\n'.encode()).hexdigest()

    def listed(name, formulas):
        put(d / name, {'batches': source, 'formulas': formulas})
    listed('formulas.json', one)
    r = run(d, 'shot_math.js', 'check')
    check('formulas that compile pass', r.returncode == 0 and '1 formulas' in r.out and ' 0 do not compile' in r.out, r.out)
    listed('notes-formulas.json', one + [{'id': None, 'strip': '0002L', 'display': False, 'tex': '\\bad{x}'}])
    r = run(d, 'shot_math.js', 'check', 'notes-formulas.json')
    check('a formula that does not compile fails, with its strip', r.returncode == 1 and 'ERROR in the text on strip 0002L' in r.out, r.out)
    header = b'\x89PNG\r\n\x1a\n' + bytes(4) + b'IHDR' + (800).to_bytes(4, 'big') + (300).to_bytes(4, 'big')
    (d / 'crops').mkdir()
    (d / 'crops/0001L1.png').write_bytes(header)
    listed('formulas.json', one * 30 + [{'id': None, 'strip': '0002L', 'display': True, 'tex': 'y'}])
    # a browser that draws nothing keeps the check from depending on one
    r = subprocess.run(['node', str(SCRIPTS / 'shot_math.js'), 'sheets'], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding='utf-8', env={**os.environ, 'CHROME': shutil.which('true')})
    pages = [p.read_text(encoding='utf-8') for p in sorted((d / 'sheets').glob('*.html'))]
    check('the sheets hold every display equation beside its crop', len(pages) > 1 and sum(p.count('<section>') for p in pages) == 30
          and pages[0].count('src="../crops/0001L1.png"') == pages[0].count('<section>'), r.stdout)
    check('a browser that draws no picture is reported', 'no picture of sheet0.html' in r.stdout, r.stdout)
    check('a display equation with no crop is named', '1 display equations have no crop' in r.stdout and '0002L' in r.stdout, r.stdout)
    put(d / 'batches/._batch0-1.md', 'a file that macOS adds')
    put(d / 'notes.md', 'the notes')
    put(d / 'notes-formulas.json', {'batches': source, 'formulas': one, 'notes': [
        str(d / 'notes.md'), hashlib.sha256(b'the notes').hexdigest()]})
    r = run(d, 'shot_math.js', 'check', 'notes-formulas.json')
    check('a hidden file in batches/ is no change', r.returncode == 0, r.out)
    put(d / 'notes.md', 'the notes, edited')
    r = run(d, 'shot_math.js', 'check', 'notes-formulas.json')
    check('formulas are refused once the notes were edited by hand', r.returncode == 1 and 'run shot_notes.py check' in r.out, r.out)
    put(d / 'batches/batch0-2.md', '<<0002L>>\nρ\n')
    for step in ('check', 'sheets'):
        r = run(d, 'shot_math.js', step)
        check(f'{step} refuses formulas made before a correction', r.returncode == 1 and 'changed after formulas.json' in r.out, r.out)


GOLD, PAGE, TEXT = (91, 84, 22), (18, 18, 18), (171, 171, 171)
WIDTH, HEIGHT = 3024, 1200


def screen(path, columns, page=PAGE):
    """Draw one screen of a dark-theme reader. columns is {left edge: [(y, 'text', 'image' or 'small', words)]}."""
    im = Image.new('RGB', (WIDTH, HEIGHT), page)
    pen, font = ImageDraw.Draw(im), ImageFont.load_default(40)
    for x, rows in columns.items():
        for y, kind, words in rows:
            tall = 60 if kind == 'text' else 160  # the highlight leaves a thin gap under each line
            pen.rectangle((x, y, x + (500 if kind == 'small' else 1200), y + tall - 6), fill=GOLD if kind != 'plain' else page)
            pen.text((x + 12, y + 6 if tall == 60 else y + 50), words, font=font, fill=TEXT if kind not in ('image', 'small') else (12, 11, 3))
    im.save(path)


def test_strips(d):
    (d / 'screenshots').mkdir()
    line = 'The quick brown kite hangs over the lazy river'
    full = [(y, 'text', line) for y in range(200, 1000, 60)]
    screen(d / 'screenshots/p-0001.png', {250: full, 1560: full})
    screen(d / 'screenshots/p-0002.png', {250: [(300, 'text', line), (360, 'image', 'F = m a + b x c'), (520, 'text', 'and on')],
                                          1560: [(400, 'plain', 'nothing here is highlighted')]})
    shutil.copy(d / 'screenshots/p-0002.png', d / 'screenshots/p-0003.png')
    screen(d / 'screenshots/p-0005.png', {1560: [(700, 'text', 'the last words'), (760, 'small', 'y = 2 x')]})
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
    check('only the dark ink is taken for an image', [i for s in table for i, _ in s['crops']] == ['0002L1', '0005R1'], table)
    box = table[2]['crops'][0][1] if len(table) > 2 and table[2]['crops'] else [0] * 4
    check('the image box covers the whole equation', box[1] <= 412 and box[3] >= 440 and 500 <= box[3] + box[1] <= 950, box)
    check('a repeated screen is left out and named', 'repeats of the screen before: [3]' in r.out, r.out)
    check('a missing screen number is named', 'MISSING screen numbers: [4]' in r.out, r.out)
    crop = numpy.asarray(Image.open(d / 'crops/0002L1.png')) if (d / 'crops/0002L1.png').exists() else numpy.zeros((2, 2))
    check('a crop is black on white', crop.max() == 255 and crop.min() < 60 and numpy.median(crop) > 240, crop.shape)
    check('the crop is the box in strips.json', crop.shape == (box[3] - box[1], box[2] - box[0]), (crop.shape, box))
    sizes = {p.name: Image.open(p).size for p in [*(d / 'crops').glob('*.png'), *(d / 'crops/large').glob('*.png')]
             if p.name == '0005R1.png' or p.parent.name == 'large'}
    small = Image.open(d / 'crops/0005R1.png').size if sizes else (0, 0)
    check('a small crop is also saved at twice its size', sizes == {'0005R1.png': (2 * small[0], 2 * small[1])}, sizes)
    sheet = numpy.asarray(Image.open(d / 'strips/0002L.png').convert('L')) if table else numpy.zeros((9, 9))
    check('a strip shows its last line', (sheet[-45:] < 100).sum() > 100 and len(sheet) > 150, sheet.shape)
    check('each strip records the ink of its text', len(table) == 4 and table[0]['ink'] > 5 * table[2]['ink'] > 500,
          [s['ink'] for s in table])

    before = (d / 'strips.json').read_text(), (d / 'strips/0001L.png').read_bytes()
    put(d / 'batches/batch0.md', '<<0001L>>\n')
    r = run(d, 'shot_strips.py', 'cut')
    check('a second cut leaves a transcribed strip as it was', r.returncode == 0 and before ==
          ((d / 'strips.json').read_text(), (d / 'strips/0001L.png').read_bytes()), r.out)
    put(d / 'shots.json', {**cfg, 'top': 500})
    r = run(d, 'shot_strips.py', 'cut')
    check('a cut that would change a transcribed strip changes nothing', r.returncode != 0 and "['0001L']" in r.out and before ==
          ((d / 'strips.json').read_text(), (d / 'strips/0001L.png').read_bytes()) and not (d / 'cut-new').exists(), r.out)
    put(d / 'shots.json', cfg)

    was = (d / 'strips.json').read_text()
    (d / 'strips.json').unlink()
    put(d / 'shots.json', {**cfg, 'top': 500})
    r = run(d, 'shot_strips.py', 'cut')
    check('a transcribed strip is kept with strips.json gone too', r.returncode != 0 and "['0001L']" in r.out
          and (d / 'strips/0001L.png').read_bytes() == before[1], r.out)
    put(d / 'shots.json', cfg)
    put(d / 'strips.json', was)
    put(d / 'strips/0009L.png', 'a strip that strips.json does not name')
    # stop a cut while it moves the new files into place, then run it again
    stop = ('import os, runpy, sys\nmove, n = os.replace, []\ndef slow(a, b):\n    n.append(1)\n    if len(n) == 3: sys.exit("cut off")\n'
            '    move(a, b)\nos.replace = slow\nsys.path.insert(0, sys.argv[1])\nsys.argv = ["x", "cut"]\n'
            'import shot_strips\nshot_strips.main()\n')
    r = subprocess.run([sys.executable, '-c', stop, str(SCRIPTS)], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    again = run(d, 'shot_strips.py', 'cut')
    check('an interrupted cut can be run again', 'cut off' in r.stdout and again.returncode == 0
          and (d / 'strips.json').read_text() == was, r.stdout + again.out)
    check('a stale strip that strips.json does not name is removed', not (d / 'strips/0009L.png').exists()
          and 'removed 1 files' in again.out, again.out)

    old = get(d / 'strips.json')
    put(d / 'strips.json', [{**old[0], 'name': '../../kept'}])
    r = run(d, 'shot_strips.py', 'cut')
    check('a strips.json with a path for a name is refused', r.returncode != 0 and 'no strip or image id' in r.out, r.out)
    put(d / 'strips.json', old)
    shutil.copy(d / 'screenshots/p-0002.png', d / 'screenshots/p-0003 (1).png')
    r = run(d, 'shot_strips.py', 'cut')
    check('a copy with another form of name is refused', r.returncode != 0 and 'is not named like the screens' in r.out, r.out)
    (d / 'screenshots/p-0003 (1).png').unlink()
    if shutil.which('git'):
        (d / 'repo').mkdir()
        subprocess.run(['git', 'init', '-q'], cwd=d / 'repo', check=True)
        for step in ('probe', 'cut'):
            r = run(d / 'repo', 'shot_strips.py', step)
            check(f'{step} refuses to run inside a git repository', r.returncode != 0 and 'inside a git repository' in r.out, r.out)

    (d / 'light').mkdir()
    screen(d / 'light/p-1.png', {250: full}, page=(250, 250, 250))
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'light/*.png', '--force')
    check('a light page is refused, with the fix', r.returncode != 0 and 'dark page theme' in r.out, r.out)


def test_join(d):
    sys.path.insert(0, str(SCRIPTS))
    from shot_strips import join
    check('two halves of an equation that a bracket cut are one image, and a separate one stays apart', join(
        [[0, 0, 50, 40], [80, 0, 90, 40], [51, 0, 60, 45]]) == [[0, 0, 60, 45], [80, 0, 90, 40]], join([[0, 0, 5, 5]]))


def test_faults(d):
    """Screens that hold something the strips cannot show. Each has to be named, because nothing later would miss it."""
    (d / 'screenshots').mkdir()
    line = 'The quick brown kite hangs over the lazy river'
    full = [(y, 'text', line) for y in range(200, 1000, 60)]
    for n in (1, 2):
        screen(d / f'screenshots/p-{n}.png', {250: full[:-3], 1560: full[n:]})
        im = Image.open(d / f'screenshots/p-{n}.png')  # a link, whose letters are coloured and whose line is not
        ImageDraw.Draw(im).text((262, 906), line, font=ImageFont.load_default(40), fill=(120, 118, 190))
        im.save(d / f'screenshots/p-{n}.png')
    r = run(d, 'shot_strips.py', 'probe', '--shots', 'screenshots/*.png')
    r = run(d, 'shot_strips.py', 'cut')
    check('a clean set of screens has nothing to report', r.returncode == 0 and 'CHECK' not in r.out and 'light block' not in r.out, r.out)

    def with_block(n, box, color):
        screen(d / f'screenshots/p-{n}.png', {250: full[:n], 1560: full})
        im = Image.open(d / f'screenshots/p-{n}.png')
        im.paste(color, box)
        im.save(d / f'screenshots/p-{n}.png')
    with_block(3, (250, 700, 1200, 744), (110, 50, 90))
    with_block(4, (300, 5, 1200, 49), GOLD)
    screen(d / 'screenshots/p-5.png', {250: full}, page=(250, 250, 250))
    screen(d / 'screenshots/p-6.png', {250: [*full[:4], *[(y, 'text', line) for y in range(600, 1000, 60)]], 1560: full[3:]})
    im = Image.open(d / 'screenshots/p-6.png')
    im.paste((255, 255, 255), (300, 450, 900, 570))
    im.save(d / 'screenshots/p-6.png')
    screen(d / 'screenshots/p-7.png', {250: full[:2], 1560: full[:2], 900: [(500, 'image', 'F = m a + b x c')]})
    r = run(d, 'shot_strips.py', 'cut')
    check('an image over both columns is named', 'CHECK screen 7 has, at rows 500-65' in r.out, r.out)
    check('a highlight in another colour is named', 'CHECK screen 3 has colour that no strip shows, at rows 700-744' in r.out, r.out)
    check('a highlight above the measured rows is named', 'CHECK screen 4 has colour that no strip shows, at rows 5-49' in r.out, r.out)
    check('a light page among dark ones is named', 'CHECK screen 5 has a light page' in r.out, r.out)
    check('a figure that kept its own background is named', 'no strip shows: 0006L rows 4' in r.out, r.out)
    check('a cut that found something to check says so to its caller', r.returncode == 1, r.returncode)
    cfg = get(d / 'shots.json')
    put(d / 'shots.json', {**cfg, 'colors': [*cfg['colors'], [110, 50, 90]]})
    r = run(d, 'shot_strips.py', 'cut')
    check('a second highlight colour in shots.json is cut too', 'CHECK screen 3' not in r.out
          and get(d / 'strips.json')[4]['size'][1] > 260, r.out)
    for change, said in (({'bottom': 936}, 'at rows 93'), ({'columns': {**cfg['columns'], 'L': [240, 1410]}}, 'pixels 14')):
        put(d / 'shots.json', {**cfg, **change})
        r = run(d, 'shot_strips.py', 'cut')
        named = [line for line in r.out.split('\n') if line.startswith('CHECK screen 1 has the highlight colour past')]
        check(f'a highlight that reaches past {list(change)[0]} is named', named and said in named[0], r.out)
    put(d / 'shots.json', cfg)
    screen(d / 'screenshots/p-8.png', {250: full[:5], 1560: full})
    im = Image.open(d / 'screenshots/p-8.png')
    im.paste((255, 255, 255), (300, 520, 900, 900))
    im.save(d / 'screenshots/p-8.png')
    r = run(d, 'shot_strips.py', 'cut')
    check('a light block at the end of a column is named', 'no strip shows: 0008L rows 5' in r.out, r.out)
    Image.new('RGB', (800, 600)).save(d / 'screenshots/p-9.png')
    before = (d / 'strips.json').read_text()
    r = run(d, 'shot_strips.py', 'cut')
    check('screens of two sizes are refused before anything changes', r.returncode != 0 and 'differ in size' in r.out
          and (d / 'strips.json').read_text() == before, r.out)


def test_marks(d):
    book(d)
    put(d / 'shots.json', {'columns': {'L': [250, 1450], 'R': [1560, 2760]}, 'top': 100, 'bottom': 1100})
    (d / 'screenshots').mkdir()
    for n in ('0001', '0002'):
        Image.new('RGB', (WIDTH, HEIGHT)).save(d / f'screenshots/p-{n}.png')
    page = hashlib.sha256((d / 'screenshots/p-0001.png').read_bytes()).hexdigest()[:16]
    right = 1560 / WIDTH
    # a marker left of its column, one on its own, and one that the reading lacks although the line is indented
    rows = [(0.10, 0.09, '1.1 Kites and Their Strings'), (0.2, 0.0833, 'A kite of area A pulls on its string'),
            (0.30, right, 'ond, so the reel needs a brake.'), (0.40, right - 0.004, '• Silk is light but costs $40 a reel.'),
            (0.50, right + 0.024, 'Hemp is heavy and cheap.'), (0.50, right + 0.0195, 'b.')]
    put(d / f'pages-ocr/p-0001-{page}.tsv', ''.join(f'{y}\t{x}\t{t}\n' for y, x, t in rows))
    rows = [(0.10, 0.0833 + 0.03, 'Nobody exported this paragraph, so only its length')]
    put(d / f'pages-ocr/p-0002-{page}.tsv', ''.join(f'{y}\t{x}\t{t}\n' for y, x, t in rows))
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
    put(d / 'marks.json', [{'strip': '0001R', 'starts': 'Hemp is heavy', 'mark': 'c.'}])
    run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
    text = (d / 'out/notes.md').read_text(encoding='utf-8')
    check('a marker set by hand wins over the one found', '> - Silk is' in text and '> c. Hemp is' in text, text)

    # two depths of bullet, whose distance is read from the book's own bullets
    sys.path.insert(0, str(SCRIPTS))
    from shot_notes import INNER, outermost
    (d / 'marks.json').unlink()
    edit(d / f'pages-ocr/p-0001-{page}.tsv', 'b.', '•')
    run(d, 'shot_notes.py', 'marks')
    marks = {f['starts'][:12]: f['mark'] for f in get(d / 'marks-found.json')}
    check('a bullet further right than the others is an inner one', (marks['- Silk is li'], marks['- Hemp is he']) == ('•', INNER), marks)
    edit(d / 'batches/batch0.md', 'Hemp is heavy', 'Hemp is strong')
    run(d, 'shot_split.py')
    r = run(d, 'shot_notes.py', 'write', 'out/notes.md', '--force')
    check('markers found before a correction are refused', r.returncode != 0 and 'marks-found.json' in r.out, r.out)
    check('the outer bullets are the leftmost place that three share', outermost([0.001, 0.010, 0.011, 0.010, 0.022, 0.022, 0.023])
          == 0.010 and outermost([0.02]) == 0.02, outermost([0.001, 0.010, 0.011, 0.010, 0.022, 0.022, 0.023]))


with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    groups = [('blocks', test_blocks), ('words', test_words), ('code', test_code), ('split', test_split), ('notes', test_notes),
              ('joins', test_joins), ('brief', test_brief), ('rising', test_rising)]
    for name, ready, required, more in (
            ('the formula checks: no node', shutil.which('node'), 'REQUIRE_NODE', [('math', test_math)]),
            ('the image checks: no numpy, scipy or Pillow', IMAGING, 'REQUIRE_IMAGING',
             [('strips', test_strips), ('join', test_join), ('faults', test_faults), ('marks', test_marks)])):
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
