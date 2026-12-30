#!/usr/bin/env python3
"""Read the two inputs of the export matching scripts, and turn a notebook export into the skill's own scrape file.

passage_find.py, passage_split.py, passage_pair.py and passage_notes.py import this file. All of them run from the RUN
DIRECTORY, outside every git repository. Run on its own, this file checks an export the user supplied and rewrites it in
the form extract_highlights.js gives, so that align_extents.py can read it:

    python3 passages.py export.json   # -> pages/<asin>_highlights.json

export.json is the user's copy of the notebook page. SKILL.md, under "Export route", gives its fields. A list of rows on its
own is read too, and so is a scrape by extract_highlights.js.

passages.json is what the session writes from the page captures:

    {"passages": [{"paras": ["First paragraph.", "Second *paragraph*."]}, ...]}

A PASSAGE is one unbroken stretch of highlight colour, in book order. It may hold several highlights that touch. Each
paragraph is Markdown as the finished notes should show it, so a literal * or $ in the book has a backslash before it. A list
item starts with its marker, `- ` or `1. `, which the colour and the export usually leave out. A figure is an image link such
as `![A boat](images/boat.png)`, and a display equation is a paragraph of its own such as `$$x + 1$$`. None of the three counts
as highlighted text, because neither the export nor a stored length holds their text. Any other key of a passage, such as the screen it is
on, is left alone.
"""
import difflib
import hashlib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import outside_git  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

PLACE = re.compile(r'(?:(page|location)\s+)?([\d,]+|[ivxlcdm]+)', re.I)
MARKUP = re.compile(r'\\([^\w\s])|\*|</?su[bp]>')
UNREAD = re.compile(r'!\[[^]]*\]\([^)]*\)|(?<!\\)\$\$.+?(?<!\\)\$\$', re.S)  # images and display equations
LIST = re.compile(r'\s*(?:[-•]|\d{1,3}[.)])\s+')
COMMAND = re.compile(UNREAD.pattern + r'|\\[A-Za-z]+|</?su[bp]>', re.S)
RAISED = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉', '01234567890123456789')


def read_json(path, made_by):
    if not os.path.exists(path):
        sys.exit(f'no {path} in {os.getcwd()}: {made_by}')
    with open(path, encoding='utf-8') as f:
        try:
            return json.load(f)
        except ValueError as e:
            sys.exit(f'{path} is not JSON: {e}')


def digest(path='passages.json'):
    """Return a digest of the passages, by which later steps see that a correction has not been split yet."""
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_sections():
    held = read_json('sections.json', 'run passage_split.py first')
    if not os.path.exists('passages.json') or held.get('passages') != digest():
        sys.exit('passages.json changed after sections.json was made: run passage_split.py and passage_pair.py again')
    return held


def load_passages(path='passages.json'):
    data = read_json(path, 'write it from the page captures. The docstring of passages.py gives its form.')
    got = data.get('passages') if isinstance(data, dict) else None
    if not isinstance(got, list) or not got:
        sys.exit(f'{path} holds no list under "passages"')
    for n, p in enumerate(got, 1):
        paras = p.get('paras') if isinstance(p, dict) else None
        if not isinstance(paras, list) or not paras or not all(isinstance(t, str) and t.strip() for t in paras):
            sys.exit(f'{path}: passage {n} needs "paras", a list of paragraphs with text in each')
        if any(re.search(r'\n\s*\n', t) for t in paras):
            sys.exit(f'{path}: a paragraph of passage {n} holds a blank line. Make it two paragraphs.')
    return got


def load_export(path):
    """Return ({asin, title, author}, rows). Each row holds unit, loc, color, text, note, truncated and hidden."""
    data = read_json(path, 'ask the user for the notebook export')
    raw = data.get('highlights') if isinstance(data, dict) else data
    if not isinstance(raw, list) or not raw:
        sys.exit(f'{path} holds no list of highlights')
    top = data if isinstance(data, dict) else {}
    book = {k: (top.get('book') or top).get(k) for k in ('asin', 'title', 'author')}
    if book['asin']:
        book['asin'] = str(book['asin'])
    if book['asin'] and not re.fullmatch(r'[A-Z0-9]{10}', book['asin']):
        sys.exit(f"{path} gives {book['asin']!r} as the ASIN, which is ten capital letters and digits")
    rows = []
    for n, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            sys.exit(f'{path}: row {n} is not an object')
        for flag in ('truncated', 'hidden'):  # read as false, a missing flag would pass a cut highlight off as whole
            if not isinstance(r.get(flag), bool):
                sys.exit(f'{path}: row {n} needs "{flag}" as true or false')
        if not isinstance(r.get('color'), str) or not r['color'].strip():
            sys.exit(f'{path}: row {n} needs "color"')
        if 'note' not in r or not isinstance(r['note'], (str, type(None))):  # a note is on no page, so nothing else shows it
            sys.exit(f'{path}: row {n} needs "note", as text or null')
        place = PLACE.fullmatch(str(r.get('location', r.get('loc'))).strip())
        if not place:
            sys.exit(f"{path}: row {n} has location {r.get('location', r.get('loc'))!r}, which is not a number such as "
                     '"1,211" or a page such as "page 15"')
        text = r.get('text')
        if r['hidden'] and text:
            sys.exit(f'{path}: row {n} is marked hidden and has text')
        if not r['hidden'] and not (isinstance(text, str) and text.strip()):
            sys.exit(f'{path}: row {n} has no text and is not marked hidden')
        if not r['hidden'] and not r['truncated'] and text.rstrip().endswith('…'):
            print(f'CHECK row {n} ends with … and is not marked truncated. If the page cuts it there, mark it.')
        rows.append({'unit': 'Page' if (place[1] or '').lower() == 'page' else 'Location', 'loc': place[2].replace(',', ''),
                     'color': r['color'].strip().lower(), 'text': text or None, 'note': re.sub(r'\r\n?', '\n', r['note'] or '').strip(),
                     'truncated': r['truncated'], 'hidden': r['hidden']})
    last = 0
    for n, r in enumerate(rows, 1):
        if r['loc'].isdigit():
            if int(r['loc']) < last:
                sys.exit(f"{path}: row {n} is at {r['loc']}, before the row above it at {last}. Put the rows in book order.")
            last = int(r['loc'])
    said, unsaid = top.get('header_count') or {}, []
    for what, got in ('highlights', len(rows)), ('notes', sum(bool(r['note']) for r in rows)):
        if said.get(what) is None:
            unsaid.append(what)
        elif said[what] != got:
            print(f'CHECK the page header says {said[what]} {what} and the export has {got}. Ask the user to compare both with the '
                  'page.')
    if unsaid:
        print(f'CHECK the export has no count of {" or ".join(unsaid)} from the page header, so nothing shows whether one is missing')
    return book, rows


def plain(text):
    """Return a paragraph's text without its Markdown, with raised and lowered digits as the notebook prints them."""
    return MARKUP.sub(lambda m: m[1] or '', UNREAD.sub('', text)).translate(RAISED)


def words(text):
    """Return a paragraph's highlighted text: plain, and without a list marker."""
    return plain(LIST.sub('', text, count=1) if LIST.match(text) else text)


def squeeze(text):
    return re.sub(r'\s+', ' ', text).strip()


def uncut(text):
    """Return a truncated row's text without the … that marks where the export stops."""
    return re.sub(r'\s*(…|\.\.\.)$', '', squeeze(text))


def letters(text):
    """Return (the letters and digits of a text in lower case, the place of each one). A LaTeX command or a tag is left out."""
    skip = {i for m in COMMAND.finditer(text) for i in range(*m.span())}
    out, at = [], []
    for i, c in enumerate(text):
        if i in skip:
            continue
        for x in unicodedata.normalize('NFKD', c).lower():
            if x.isalnum():
                out.append(x)
                at.append(i)
    return ''.join(out), at


def differences(paras, row):
    """Return [(before, page, export, after)] for each place where a highlight's text differs from its export row.

    Every character counts, punctuation included. The notebook joins paragraphs with a space or with nothing, so a
    paragraph break equals both. A truncated row is compared as far as the export goes. A list marker may be in the export
    or not, so the reading with fewer differences counts.
    """
    return min((compare([read(p) for p in paras], row) for read in (words, plain)), key=len)


def compare(texts, row):
    page = '\n'.join(t for t in map(squeeze, texts) if t)
    given = uncut(row['text']) if row['truncated'] else squeeze(row['text'])
    given = unicodedata.normalize('NFC', given.translate(RAISED))
    page = unicodedata.normalize('NFC', page)
    if row['truncated']:
        page = page[:len(given) + 20]
        if page.startswith(given) or page.replace('\n', ' ').startswith(given):
            return []
    elif given in (page, page.replace('\n', ' '), page.replace('\n', '')):
        return []
    ops = [o for o in difflib.SequenceMatcher(None, page, given, autojunk=False).get_opcodes() if o[0] != 'equal']
    if row['truncated'] and ops and ops[-1][0] == 'delete' and ops[-1][2] == len(page):
        ops.pop()  # what the page holds past the point where the export stops
    out = []
    for _, a, b, c, d in ops:
        if '\n' in page[a:b] and page[a:b].replace('\n', '').strip() == given[c:d].strip():
            continue
        out.append((page[max(0, a - 25):a], page[a:b], given[c:d], page[b:b + 15]))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    outside_git('.')
    book, rows = load_export(sys.argv[1])
    if not book['asin']:
        sys.exit(f"{sys.argv[1]} names no ASIN, which the output's name and align_extents.py need")
    if any(r['unit'] == 'Page' or not r['loc'].isdigit() for r in rows):
        sys.exit('this book shows page numbers, and align_extents.py and build_notes.py need locations. Use passage_split.py '
                 'on the export itself.')
    out = os.path.join('pages', book['asin'] + '_highlights.json')
    if os.path.exists(out):
        sys.exit(f'{out} is already there: move it first')
    os.makedirs('pages', exist_ok=True)
    held = [{**{k: v for k, v in r.items() if k != 'unit'}, 'loc': int(r['loc']), 'note': ' '.join(r['note'].split())} for r in rows]
    write_text(out, json.dumps({'book': book, 'count': len(held), 'highlights': held}, ensure_ascii=False, indent=1) + '\n')
    print(f"wrote {out}: {len(rows)} highlights, {sum(r['truncated'] and not r['hidden'] for r in rows)} truncated, "
          f"{sum(r['hidden'] for r in rows)} hidden")


if __name__ == '__main__':
    main()
