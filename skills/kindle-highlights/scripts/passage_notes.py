#!/usr/bin/env python3
"""Write the notes from the paired highlights, and check the finished file against the export.

Run from the RUN DIRECTORY, after passage_pair.py:

    python3 passage_notes.py write export.json <out.md> [--edition "2nd ed."] [--publisher P] [--year 2013] [--force]
    python3 passage_notes.py check export.json <out.md>

write gives each highlight the heading the skill's other routes use, `### Location 153 · yellow`, or `### Page 15 · yellow`
in a book whose notebook shows page numbers. A highlight the export cut or hid also gets `· ↻ recovered`.

check reads the file back, and write runs it at the end. It fails where any of these does not hold:

  1. There is one section per export row, in the same order, with the row's location, colour and tag.
  2. Each section's text is the text in sections.json, character for character. An edit made by hand to the notes shows
     here. Make it in passages.json instead, and run the four scripts again.
  3. A truncated row's text goes on past its export, and a hidden row has text.
  4. Each row's note is there.
  5. Every image the file names exists, and the file ends with one newline.

It then says how many sections still differ from the export. passage_pair.py lists those differences.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_notes import check_output  # noqa: E402
from passage_pair import longer  # noqa: E402
from passages import differences, load_export, outside_git, read_json, squeeze, write_text  # noqa: E402

NOTE = '**Note:** '


def paired():
    sections = read_json('sections.json', 'run passage_split.py and passage_pair.py first')['sections']
    if any('truncated' not in s for s in sections):
        sys.exit('sections.json is not paired with the export yet: run passage_pair.py')
    return sections


def heading(r):
    return f"### {r['unit']} {r['loc']} · {r['color']}" + (' · ↻ recovered' if r['truncated'] or r['hidden'] else '')


def write_notes(o, book, sections):
    title, author = squeeze(book['title'] or 'UNKNOWN TITLE'), book['author'] or 'UNKNOWN AUTHOR'
    cite = ', '.join(x for x in (o.edition, o.publisher, o.year) if x)
    colors = sorted({s['color'] for s in sections})
    hidden = sum(s['hidden'] for s in sections)
    cut = sum(s['truncated'] and not s['hidden'] for s in sections)
    units = sorted({s['unit'].lower() for s in sections})
    lines = [
        f'# {title} — Kindle Highlights', '',
        f'**{author}**' + (f' · {cite}' if cite else '') + ' · Kindle' + (f" (ASIN {book['asin']})" if book['asin'] else ''), '',
        f"{len(sections)} highlights · {sum(bool(s['note']) for s in sections)} notes · "
        + (f'all highlights {colors[0]}' if len(colors) == 1 else f"colors: {', '.join(colors)}")
        + f". Quoted verbatim and located by Kindle {' or '.join(units)} number. The text was read from page captures and "
        "compared with an export of the Kindle notebook, so the book's own typos are kept."
        + (f" Amazon's export limit cut off {cut} of the highlights on the notebook page and hid {hidden} entirely. Those carry "
           'a `↻` tag and were completed from the captures.' if cut or hidden else ''), '',
        f'> **Full citation:** {author}, *{title}*' + (f', {cite}' if cite else '')
        + f", Kindle. Each highlight below is cited by its Kindle {' or '.join(units)}.", '', '---', '']
    for s in sections:
        body = s['paras'] + ([NOTE + squeeze(s['note'])] if s['note'] else [])
        lines += [heading(s), '', '\n>\n'.join('> ' + t.replace('\n', '\n> ') for t in body), '']
    write_text(o.out, '\n'.join(lines).rstrip() + '\n')
    print(f'wrote {o.out}: {len(sections)} highlights')


def read_notes(path):
    """Return (the file's text, [(heading, paragraphs, note)])."""
    with open(path, encoding='utf-8') as f:
        text = f.read()
    out = []
    for part in re.split(r'^(?=### )', text, flags=re.M)[1:]:
        head, _, body = part.partition('\n')
        quoted, stray = [], []
        for line in body.split('\n'):
            if line.startswith('>'):
                quoted.append(re.sub(r'^> ?', '', line))
            elif line.strip():
                stray.append(line)
        paras = [t.strip('\n') for t in re.split(r'\n(?:[ \t]*\n)+', '\n'.join(quoted)) if t.strip()]
        note = paras.pop()[len(NOTE):] if paras and paras[-1].startswith(NOTE) else ''
        out.append((head.rstrip(), paras, note, stray))
    return text, out


def check_notes(path, sections, rows):
    text, found = read_notes(path)
    faults = []
    if len(found) != len(rows) or len(sections) != len(rows):
        faults.append(f'{len(found)} sections in the notes, {len(sections)} in sections.json and {len(rows)} rows in the export')
    differ = 0
    for n, ((head, paras, note, stray), s, r) in enumerate(zip(found, sections, rows), 1):
        where = f"section {n}, {r['unit'].lower()} {r['loc']}"
        if head != heading(r):
            faults.append(f'{where}: the heading is {head!r}, not {heading(r)!r}')
        if paras != s['paras']:
            a, b = '\n\n'.join(paras), '\n\n'.join(s['paras'])
            i = len(os.path.commonprefix([a, b]))
            faults.append(f'{where}: the notes have {a[max(0, i - 20):i + 20]!r} where sections.json has '
                          f'{b[max(0, i - 20):i + 20]!r}')
        if stray:
            faults.append(f'{where}: a line stands outside the quotation: {stray[0][:60]!r}')
        if r['hidden'] and not paras:
            faults.append(f'{where}: a hidden highlight has no text')
        if r['truncated'] and not r['hidden'] and not longer(paras, r):
            faults.append(f'{where}: a truncated highlight ends where its export does')
        if squeeze(note) != squeeze(r['note']):
            faults.append(f'{where}: the note is {note[:40]!r}, not {r["note"][:40]!r}')
        differ += not r['hidden'] and bool(differences(paras, r))
    for image in re.findall(r'!\[[^]]*\]\(([^)]+)\)', text):
        if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(path)), image)):
            faults.append(f'no image at {image}')
    if not text.endswith('\n') or text.endswith('\n\n'):
        faults.append('the file does not end with one newline')
    for f in faults:
        print('FAIL', f)
    if faults:
        sys.exit(f'{len(faults)} faults in {path}')
    print(f'ok: {len(found)} sections match the export and sections.json. {differ} still differ from the export, as '
          'check-pairs.txt lists.')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('step', choices=('write', 'check'))
    ap.add_argument('export')
    ap.add_argument('out')
    for flag in ('--edition', '--publisher', '--year'):
        ap.add_argument(flag, default='')
    ap.add_argument('--force', action='store_true')
    o = ap.parse_args()
    outside_git('.')
    book, rows = load_export(o.export)
    sections = paired()
    if o.step == 'write':
        folder = os.path.dirname(os.path.abspath(o.out))
        if not os.path.isdir(folder):
            sys.exit(f'no folder {folder}')
        outside_git(folder)
        check_output(o.out, o.force)
        write_notes(o, book, sections)
    check_notes(o.out, sections, rows)


if __name__ == '__main__':
    main()
