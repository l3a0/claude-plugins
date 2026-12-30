#!/usr/bin/env python3
"""Write the notes of the screenshot route: one Markdown file and an images folder beside it.

Run from the RUN DIRECTORY, after shot_split.py:

    python3 shot_notes.py marks    # finds the printed list markers -> marks-found.json
    python3 shot_notes.py write <out.md> [--edition "2nd ed."] [--publisher Wiley] [--year 2013] [--force]
    python3 shot_notes.py check <out.md>   # checks the finished file again, after an edit by hand

A list's bullet or number stands to the left of the highlight, so no strip shows it. marks reads every highlighted screen
with Apple Vision, once, into pages-ocr/, and matches each paragraph with its line on the page to see what stands before
it. It needs macOS, `swiftc` and Pillow, and shots.json. It prints where the bullets stand and which it took for inner ones,
and the paragraphs whose marker is doubtful, such as an indented one that got none, because Vision misses some. Look at
those on the page and set the wrong ones by hand in marks.json, a list such as

    [{"strip": "0066L", "starts": "Silk is light", "mark": "•"}]

where mark is the marker as printed, "• •" for a bullet inside a list item, or "" for none. Without marks-found.json,
write keeps the markers that the transcriptions hold.

write gives each highlight a heading with its Kindle location and colour, as build_notes.py does, and the text as a block
quote. build_notes.py is the source of that form, so a change to it there is made in write_notes too. Equations are LaTeX,
listings are code blocks, and each figure is copied into images/ under its number in the book.
A rerun needs --force to replace the notes, because anything typed into them is lost. It then checks the finished file and
writes notes-formulas.json, so `node shot_math.js check notes-formulas.json` can compile every formula as it now stands.
"""
import argparse
import difflib
import filecmp
import hashlib
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_notes import check_output  # noqa: E402
from safe_output import write_text  # noqa: E402
from shot_blocks import (CAPTION, MATH, ROW_SPAN, SPAN, digest, highlights, load, norm, outside_git,  # noqa: E402
                         sources, stream, strip_table, write_formulas)

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

BULLETS = '•·●■▪∙◦○'
INNER = '• •'  # the mark of a bullet inside a list item
MARKER = re.compile(rf'\s*(?:((?:\d{{1,2}}|[a-z]|[ivxIl]{{1,4}})[.)])(?!\d)\s*|([{BULLETS}])\s*|([-–])\s+)')
ALONE = re.compile(rf'\s*((?:\d{{1,2}}|[a-z]|[ivx]{{1,4}})[.)]?|[{BULLETS}\-.])\s*$')
TYPED = re.compile(r'(- |\d+\. |[a-z]\. )')  # a marker that a transcription holds
OURS = r'!\[(?:(?!!\[|\]\().)*\]\(images/[\w.-]+\)'  # an image line that write made
# a line that gives a link or an image its address, but no footnote and no sentence that opens with a bracket
TARGET = r'^\W*(?:\w{1,4}[.)]\s+)?\[(?!\^)[^\]]+\]:\s*(?:\S+\s*$|\S+\s+["\'(].*["\')]\s*$)'
FENCE = re.compile(r' {0,3}(`{3,}(?=[^`]*$)|~{3,})')
INWARD = 0.006  # how much further right than the outer bullets an inner one stands at least, as a share of the page's width
SPREAD = 0.003  # how far apart, as a share of the page's width, two lines of one indent are read
SUPER = str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹')


def untyped(text):
    """Return a paragraph without the list marker that its transcription holds."""
    m = TYPED.match(text)
    return text[m.end():] if m else text


def listed(b):
    """Whether a block can carry a list marker."""
    return b['kind'] == 'P' and not b['text'].startswith(CAPTION)


def read_pages():
    """Return ({strip name: its page's lines as (y, x, text)}, {strip name: its column's left edge}), in shares of the page."""
    cfg, table = load('shots.json', 'shot_strips.py probe'), strip_table()
    try:
        from PIL import Image
    except ImportError:
        sys.exit('Pillow is missing: install it, such as in a virtual environment in the run directory')
    os.makedirs('pages-ocr', exist_ok=True)
    paths = {}  # each reading is named for its screenshot's content, so a screen captured again is read again
    for shot in dict.fromkeys(s['screen'] for s in table):
        made = hashlib.sha256(open(shot, 'rb').read()).hexdigest()[:16]
        paths[shot] = f'pages-ocr/{os.path.splitext(os.path.basename(shot))[0]}-{made}.tsv'
    todo = [p for p, out in paths.items() if not os.path.exists(out)]
    if todo:
        from cutter import ensure_bin
        import subprocess
        program = ensure_bin('ocr')

        def read(shot):
            text = subprocess.run([program, shot], stdout=subprocess.PIPE, check=True, encoding='utf-8').stdout
            write_text(paths[shot], text)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(read, todo))
    names, edges = list(cfg['columns']), list(cfg['columns'].values())
    lines, left = {}, {}
    for s in table:
        with Image.open(s['screen']) as im:
            width, height = im.size
        c = names.index(s['name'][-1])
        # a marker hangs in the gap left of its column, so a column reaches back to the middle of that gap
        x0 = (edges[c - 1][1] + edges[c][0]) / 2 / width if c else 0
        x1 = (edges[c][1] + edges[c + 1][0]) / 2 / width if c + 1 < len(edges) else 1
        rows = [line.split('\t', 2) for line in open(paths[s['screen']], encoding='utf-8').read().split('\n')
                if line.count('\t') >= 2]
        lines[s['name']] = sorted((float(y), float(x), t) for y, x, t in rows
                                  if float(y) > cfg['top'] / 2 / height and x0 <= float(x) < x1)
        left[s['name']] = edges[c][0] / width
    return lines, left


def marker(b, lines, below):
    """Return (y, x, marker, whether it stands apart) for the page line that opens a paragraph, or None."""
    want = norm(re.sub(r'<sup>.*?</sup>', '', untyped(b['text'])))[0][:22]
    if len(want) < 3:
        return None
    best = None
    for y, x, text in lines:
        if y < below - 0.004:
            continue
        m = MARKER.match(text)
        have = norm(text[m.end():] if m else text)[0][:22]
        k = min(len(have), len(want))
        if k < min(5, len(want)):
            continue
        ratio = difflib.SequenceMatcher(None, have[:k], want[:k], autojunk=False).ratio()
        if ratio >= 0.72 and (best is None or ratio > best[0] + 0.12):
            best = (ratio, y, x, m)
    if not best:
        return None
    _, y, x, m = best
    if m:
        return y, x, next(g for g in m.groups() if g)
    for y2, x2, text in lines:
        if abs(y2 - y) < 0.01 and x - 0.06 < x2 < x - 0.003 and ALONE.match(text):
            return y, x2, text.strip()
    return y, x, ''


def outermost(places):
    """Return where the outer bullets stand: the leftmost place that three or more share, or else the leftmost of all."""
    shared = [x for x in places if sum(abs(x - y) <= SPREAD for y in places) >= 3]
    return min(shared or places, default=0)


def find_marks():
    blocks = stream()
    lines, left = read_pages()
    found, seen, below, hits = [], [], {}, []
    for b in blocks:
        if b['kind'] != 'P':
            continue
        strip = b['strip']
        hit = marker(b, lines[strip], below.get(strip, 0))
        if hit:
            below[strip] = hit[0] + 0.005
        if listed(b):
            hits.append((b, hit))
    bullets = [hit[1] - left[b['strip']] for b, hit in hits if hit and hit[2] in tuple(BULLETS + '-–.')]
    outer = outermost(bullets)
    inner = [x for x in bullets if x - outer >= INWARD]
    if inner:
        print(f'{len(bullets) - len(inner)} bullets stand near {outer:.1%} of the page from the column, and {len(inner)} at '
              f'{min(inner):.1%} or more, taken as bullets inside a list item. Look at one of those.')
    for b, hit in hits:
        strip = b['strip']
        mark = read = hit[2] if hit else ''
        if mark in tuple(BULLETS + '-–.'):
            mark = INNER if hit[1] - left[strip] - outer >= INWARD else '•'
        elif mark and not mark.endswith('.'):
            mark = mark.rstrip(')') + '.'
        typed = TYPED.match(b['text'])
        if not mark and typed:
            mark = '•' if typed[1] == '- ' else typed[1].strip()
        found.append({'strip': strip, 'starts': b['text'][:60], 'mark': mark})
        # a list item is indented, so an indented paragraph with no marker is one whose marker Vision missed
        seen.append((read, hit and hit[1] - left[strip]))
    write_text('marks-found.json', json.dumps(found, indent=0, ensure_ascii=False) + '\n')
    print(f"wrote marks-found.json: {sum(bool(f['mark']) for f in found)} of {len(found)} paragraphs have a list marker")
    # an ordinary paragraph's first line is indented too, always by about the same amount, so a common indent is no sign
    bare = [x for (_, x), f in zip(seen, found) if x is not None and x > 0.01 and not f['mark']]
    alike = [sum(abs(x - y) <= SPREAD for y in bare) for x in bare]
    usual = [bare[alike.index(max(alike))]] if alike and max(alike) > max(5, 0.05 * len(found)) else []
    if usual:
        print(f'{max(alike)} paragraphs with no marker start {usual[0]:.1%} of the page right of the column, taken as an '
              "ordinary paragraph's first line. Look at one, because they are not listed below.")
    for i, f in enumerate(found):
        why = doubt(found, seen, i, usual)
        if why:
            print(f"CHECK {f['strip']} {f['starts']!r}: {why}")


def doubt(found, seen, i, usual):
    """Return why a paragraph's marker may be wrong, or None."""
    mark, (read, indent) = found[i]['mark'], seen[i]
    if not mark:
        if indent is None:
            return 'not found on its page'
        plain = indent <= 0.01 or any(abs(indent - x) <= SPREAD for x in usual)
        return None if plain else 'indented like a list item, with no marker'
    if not read:
        return f'marked {mark!r} from the transcription, because the page shows none'
    if read in ('.', '-'):
        return f'its marker was read as {read!r}, and may be a number or a letter'
    kind = r'\d+\.' if mark[0].isdigit() else r'[a-z]\.'
    if re.fullmatch(kind, mark) and mark not in ('1.', 'a.', 'i.', 'v.', 'x.'):
        before = f'{int(mark[:-1]) - 1}.' if mark[0].isdigit() else chr(ord(mark[0]) - 1) + '.'
        last = next((f['mark'] for f in reversed(found[max(0, i - 15):i]) if re.fullmatch(kind, f['mark'])), 'nothing')
        if last != before:
            return f'marked {mark!r}, and the marker before it is {last!r}'
    return None


def set_marks(blocks):
    """Give each paragraph its marker, from marks-found.json and then marks.json, and take a typed one off its text."""
    paragraphs = [b for b in blocks if listed(b)]
    if os.path.exists('marks-found.json'):
        found = json.load(open('marks-found.json', encoding='utf-8'))
        if [(f['strip'], f['starts']) for f in found] != [(b['strip'], b['text'][:60]) for b in paragraphs]:
            sys.exit('marks-found.json was made from other transcriptions: run shot_notes.py marks again')
        for b, f in zip(paragraphs, found):
            b['mark'] = f['mark']
    for b in paragraphs:
        typed = TYPED.match(b['text'])
        b.setdefault('mark', '' if not typed else '•' if typed[1] == '- ' else typed[1].strip())
    if os.path.exists('marks.json'):
        for m in json.load(open('marks.json', encoding='utf-8')):
            hits = [b for b in paragraphs if b['strip'] == m['strip']
                    and any(t.startswith(m['starts']) for t in (b['text'], untyped(b['text'])))]
            if len(hits) != 1:
                sys.exit(f"marks.json: {len(hits)} paragraphs on strip {m['strip']} open with {m['starts']!r}. Copy the opening "
                         'words as shot_notes.py marks prints them, and give more of them where several match.')
            hits[0]['mark'] = m['mark']
    for b in paragraphs:
        b['text'] = untyped(b['text'])


def figure_name(blocks, i):
    """Name an image for the figure number in the caption beside it."""
    for j in (i + 1, i + 2, i - 1, i + 3):
        if 0 <= j < len(blocks):
            m = re.match(r'\*\*fig(?:ure|\.)? (\d+)(?:[.–-](\d+))?', blocks[j]['text'], re.I)
            if m:
                return f'figure-{int(m[1]):02d}' + (f'-{int(m[2]):02d}' if m[2] else '')
    return 'image'


def name_images(blocks):
    """Return {image id: file name} for each figure and each table that is an image."""
    used, out = {}, {}
    for i, b in enumerate(blocks):
        if b['id'] and b['kind'] in ('FIG', 'TABLE'):
            name = figure_name(blocks, i)
            used[name] = used.get(name, 0) + 1
            again = '' if used[name] == 1 else f'-{used[name]}'
            out[b['id']] = f"{name}{again}-page-{b['strip'][:-1]}.png"
    return out


def tight(tex):
    """Put a space after each < in maths that a letter follows, because a reader that draws no maths takes it for a tag."""
    return re.sub(r'<(?=[a-zA-Z/!?])', '< ', tex)


def beside_code(change, text, span=SPAN):
    """Apply change to a line with its code held out of reach, because a $ or a web address in code stays as printed."""
    held = []
    out = change(span.sub(lambda m: held.append(m[0]) or f'\x00{len(held) - 1}\x00', text))
    return re.sub('\x00(\\d+)\x00', lambda m: held[int(m[1])], out)


def prose(text):
    """Return a paragraph in the house style."""
    text = re.sub(r'(?<!\\)\$([^$]+)\$(st|nd|rd|th)\b', r'$\1\\text{\2}$', text)  # maths that touches a letter does not render
    text = re.sub(r'<sup>(\d+)</sup>', lambda m: m[1].translate(SUPER), text)
    text = MATH.sub(lambda m: tight(m[0]), text)
    text = re.sub(r'(?<![<(\[`])https?://[^\s)\]]*[^\s)\].,;:]', lambda m: f'<{m[0]}>', text)
    return re.sub(r'^\*\*((?:(?!\*\*).)+)\*\*$', r'#### \1', text)  # a line that is all bold is a heading


def row(text):
    """Return a table's row. A | inside maths would end the cell, so it becomes the LaTeX command for it."""
    def bars(m):
        return '$' + re.sub(r'(\\[vV]ert) +', r'\1 ', m[1].replace(r'\|', r'\Vert ').replace('|', r'\vert ')) + '$'
    text = re.sub(r'\|\s+(?=\|)', '| ', re.sub(r'(?<!\\)\$([^$\n]+)\$', bars, text))
    return MATH.sub(lambda m: tight(m[0]), text)


def quote(blocks, images):
    """Return the lines of one highlight as a block quote."""
    parts, numbered = [], False
    for b in blocks:
        text, mark = b['text'], b.get('mark', '')
        if b['kind'] == 'P':
            indent = ''
            if mark == INNER:
                indent, mark = '  ', '-'
            elif re.fullmatch(r'\d+\.', mark):
                numbered = True
            elif mark == '•' or not mark:
                numbered, mark = False, mark and '-'
            else:
                indent = '   ' if numbered else ''
            parts.append([indent + (f'{mark} ' if mark else '') + beside_code(prose, text)])
        elif b['kind'] == 'EQ':
            parts.append(['$$', tight(' '.join(line.strip() for line in text.split('\n'))), '$$'])
        elif b['kind'] == 'CODE':
            fence = max(['```', *(run + '`' for run in re.findall('`{3,}', text))], key=len)  # no line of the listing closes it
            parts.append([f"{fence}{b.get('lang') or 'text'}", *text.rstrip().split('\n'), fence])
        elif b['kind'] == 'FIG':
            parts.append([f"![{text}](images/{images[b['id']]})"])
        else:
            if b['id']:
                parts.append([f"![Image of the table transcribed below.](images/{images[b['id']]})"])
            parts.append([beside_code(row, line, ROW_SPAN) for line in text.split('\n')])
    lines = []
    for i, part in enumerate(parts):
        lines += ['>'] * bool(i) + [f'> {line}'.rstrip() for line in part]
    return lines


def write_notes(o):
    blocks, data = stream(), load('aligned.json', 'align_extents.py')
    hs, book, split = highlights(), data.get('book', {}), load('ranges.json', 'shot_split.py')
    if split['digest'] != digest(blocks, hs):
        sys.exit('the transcriptions, aligned.json or starts.json changed after ranges.json was made: run shot_split.py again')
    folder = os.path.dirname(os.path.abspath(o.out))
    while not os.path.isdir(folder):  # git needs a folder that exists
        folder = os.path.dirname(folder)
    outside_git(folder)
    check_output(o.out, o.force)
    set_marks(blocks)
    images, folder = name_images(blocks), os.path.join(os.path.dirname(os.path.abspath(o.out)), 'images')
    for ident, name in images.items():
        there = os.path.join(folder, name)
        if os.path.exists(there) and not o.force and not filecmp.cmp(f'crops/{ident}.png', there, shallow=False):
            sys.exit(f'{there} holds another image, perhaps from another book: write to a folder of its own, or pass --force')
    count = {k: sum(b['kind'] == k for b in blocks) for k in ('EQ', 'CODE', 'TABLE', 'FIG')}
    title, author = ' '.join((book.get('title') or 'UNKNOWN TITLE').split()), book.get('author') or 'UNKNOWN AUTHOR'
    cite = ', '.join(x for x in (o.edition, o.publisher, o.year) if x)
    colors = sorted({h['color'] for h in hs if h['color']})
    hidden = sum(bool(h['hidden']) for h in hs)
    cut = sum(bool(h['truncated']) and not h['hidden'] for h in hs)
    blocked = (f" Amazon's export limit cut off {cut} of the highlights on the notebook page and hid {hidden} entirely. Those "
               'carry a `↻` tag.') if cut or hidden else ''
    lines = [
        f'# {title} — Kindle Highlights', '',
        f'**{author}**' + (f' · {cite}' if cite else '') + ' · Kindle'
        + (f" (ASIN {book['asin']})" if book.get('asin') else ''), '',
        f"{len(hs)} highlights · {sum(bool(h.get('note')) for h in hs)} notes · "
        + (f'all highlights {colors[0]}' if len(colors) == 1 else f"colors: {', '.join(colors)}")
        + f". Quoted verbatim and located by Kindle location number. The text, with {count['EQ']} display equations, "
        f"{count['CODE']} code listings, {count['TABLE']} tables and {count['FIG']} figures, was transcribed from page "
        f"screenshots, so the book's own typos are kept.{blocked} Equations are LaTeX, and the figures sit in the `images` "
        'folder beside this file.', '',
        f'> **Full citation:** {author}, *{title}*' + (f', {cite}' if cite else '')
        + ', Kindle. Each highlight below is cited by its Kindle location.', '', '---', '']
    for h, (s, e) in zip(hs, split['ranges']):
        tag = ' · ↻ recovered' if h['truncated'] or h['hidden'] else ''
        lines += [f"### Location {h['loc']} · {h['color']}{tag}", '', *quote(blocks[s:e], images)]
        if h.get('note'):
            lines += ['>', '> **Note:** ' + h['note'].replace('\n', '\n> ')]
        lines.append('')
    if images:
        os.makedirs(folder, exist_ok=True)
        for ident, name in images.items():
            shutil.copyfile(f'crops/{ident}.png', os.path.join(folder, name))
    write_text(o.out, '\n'.join(lines).rstrip() + '\n')
    print(f'wrote {o.out}: {len(hs)} highlights, {len(images)} images')
    return check_notes(o.out, len(hs), folder)


def check_notes(path, wanted, folder):
    """Check the finished file as a reader's program will take it, and write its formulas to notes-formulas.json."""
    text, bad, found, code, math, where = open(path, encoding='utf-8').read(), [], [], '', None, ''
    linked = re.findall(r'\]\(images/([^)]+)\)', text)
    sections = len(re.findall(r'(?m)^### Location ', text))
    if sections != wanted:
        bad.append(f'{sections} highlights in the file, and {wanted} in aligned.json')
    bad += [f'images/{name} is linked and missing' for name in linked if not os.path.exists(os.path.join(folder, name))]
    if os.path.isdir(folder):
        bad += [f'images/{name} is not linked from these notes, so an earlier run or another book left it'
                for name in sorted(set(os.listdir(folder)) - set(linked)) if name.endswith('.png')]
    for n, line in enumerate(text.split('\n'), 1):
        where = line[4:].split(' · ')[0] if line.startswith('### ') else where
        body = re.sub(r'^> ?', '', line)
        if line != line.rstrip():
            bad.append(f'line {n} ends in a space')
        # a reader's program may load what a tag or a link outside code names
        shown = (ROW_SPAN if body.startswith('|') else SPAN).sub('', body)
        fence = math is None and FENCE.match(body)
        if not code and (re.search(r'<(?!https?://[^\s<>]*>|/?sup>)[a-zA-Z/!?]', shown) or (
                '![' in shown and not re.fullmatch(OURS, body)) or re.search(TARGET, shown)):
            bad.append(f'line {n} holds an HTML tag, an outside image or a link definition, or a < that touches a letter, '
                       'which needs a space after it')
        if code:
            if fence and fence[1].startswith(code) and not body[fence.end():].strip():
                code = ''
        elif fence:
            code = fence[1]
        elif body == '$$':
            if math is None:
                math = []
            else:
                found.append({'id': None, 'strip': where, 'display': True, 'tex': '\n'.join(math)})
                math = None
        elif math is not None:
            math.append(body)
        else:
            plain = shown.replace(r'\$', '')
            if plain.count('$') % 2:
                bad.append(f'line {n} has a dollar sign with no partner')
            if '[[' in plain and re.search(r'\[\[(EQ|CODE|FIG|TABLE) ', plain):
                bad.append(f'line {n} still holds an image marker')
            found += [{'id': None, 'strip': where, 'display': False, 'tex': m[1]} for m in MATH.finditer(plain)]
    if code or math is not None:
        bad.append('a code fence or an equation never closes')
    write_formulas('notes-formulas.json', found, path)
    print(f'{sections} sections, {len(linked)} image links, {len(found)} formulas -> notes-formulas.json')
    for line in bad:
        print('CHECK', line)
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=('marks', 'write', 'check'))
    ap.add_argument('out', nargs='?', help='write and check: the Markdown file')
    for flag in ('edition', 'publisher', 'year'):
        ap.add_argument(f'--{flag}', default='')
    ap.add_argument('--force', action='store_true', help='write: replace the notes of an earlier run')
    o = ap.parse_args()
    if o.step == 'marks':
        return find_marks()
    if not o.out:
        ap.error(f'{o.step} needs the Markdown file')
    if o.step == 'check':
        last = load('notes-formulas.json', 'shot_notes.py write')
        if not os.path.exists(o.out):
            sys.exit(f'no {o.out} here')
        if os.path.exists(last['notes'][0]) and not os.path.samefile(last['notes'][0], o.out):  # a renamed file is gone
            sys.exit(f"{last['notes'][0]} was written after {o.out}, which may lack a correction: move any edit made by hand "
                     'into the newer file, and check that one')
        if last['sources'] != sources():
            sys.exit(f'a batch file or a JSON file of this run changed after {o.out} was written, so it lacks that correction: '
                     'write the notes to a second file, move any edit made by hand into it, and check that one')
        return check_notes(o.out, len(highlights()), os.path.join(os.path.dirname(os.path.abspath(o.out)), 'images'))
    return write_notes(o)


if __name__ == '__main__':
    sys.exit(main())
