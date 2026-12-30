#!/usr/bin/env python3
"""Pair the split highlights with the rows of the notebook export, and list every character that differs.

Run from the RUN DIRECTORY, after passage_split.py:

    python3 passage_pair.py export.json   # completes sections.json, and writes check-pairs.txt

The two lists must be equally long and in the same order, and each highlight must open as its row does. The script then
gives each highlight in sections.json its location, colour, note and flags from the export.

check-pairs.txt holds one line per difference, punctuation included. A line that starts MARKS differs in punctuation or
spacing alone, and one that starts LETTERS in a letter or digit. Square brackets hold what each side has there. BREAK marks a
new paragraph that opens in lower case after no closing mark. The export shows no paragraphs, and there a page may simply have
ended, so look whether the book indents. Neither side
is right by default: OCR misreads a page, and the export drops or adds a character of its own. So settle each line against
the page capture, correct passages.json where the page was misread, and run passage_split.py and this script again. A line
where the page is right stays in the file.

A truncated row is compared as far as its export goes. The rest of it has no second source, and neither has a hidden row, so
read those against the captures. The script names a truncated row that the pages do not make longer.
"""
import collections
import difflib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from passages import differences, letters, load_export, load_sections, outside_git, uncut, words, write_text  # noqa: E402


def longer(paras, row):
    """Whether a truncated row's highlight holds more letters than its export."""
    return len(letters(' '.join(map(words, paras)))[0]) > len(letters(words(uncut(row['text'])))[0])


def odd_breaks(paras):
    """Return the paragraph breaks that look like the middle of a sentence. One with an equation or a figure
    in between needs no change."""
    texts = [words(p).strip() for p in paras]
    return [(a[-25:], b[:25]) for a, b in zip(texts, texts[1:]) if b[:1].islower() and re.search(r'[\w,—–-]$', a)]


def opens_alike(paras, row):
    page, given = letters(' '.join(map(words, paras)))[0][:40], letters(words(uncut(row['text'])))[0][:40]
    return difflib.SequenceMatcher(None, page[:len(given)], given, False).ratio() >= 0.6


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    outside_git('.')
    held = load_sections()
    rows = load_export(sys.argv[1])[1]
    sections = held['sections']
    if len(sections) != len(rows):
        sys.exit(f'{len(sections)} highlights in sections.json and {len(rows)} rows in the export')
    for n, (s, r) in enumerate(zip(sections, rows), 1):
        if s.get('loc', r['loc']) != r['loc'] or (r['text'] and not opens_alike(s['paras'], r)):
            sys.exit(f"highlight {n} opens {s['paras'][0][:50]!r}, and row {n}, {r['unit'].lower()} {r['loc']}, opens "
                     f"{(r['text'] or '')[:50]!r}. Run passage_split.py again, or put the rows in book order.")
    lines, kinds, same, short = [], collections.Counter(), 0, 0
    for s, r in zip(sections, rows):
        s.update({k: r[k] for k in ('unit', 'loc', 'color', 'note', 'truncated', 'hidden')})
        for before, after in odd_breaks(s['paras']):
            kinds['BREAK', '', ''] += 1
            lines.append(f"BREAK {r['unit'].lower()} {r['loc']}: page {before + ' [new paragraph] ' + after!r}")
        if r['hidden']:
            continue
        found = differences(s['paras'], r)
        same += not found
        for before, page, given, after in found:
            kind = 'MARKS' if letters(page)[0] == letters(given)[0] else 'LETTERS'
            kinds[kind, page, given] += 1
            lines.append(f"{kind} {r['unit'].lower()} {r['loc']}: page {before + '[' + page + ']' + after!r} export [{given!r}]")
        if r['truncated'] and not longer(s['paras'], r):
            short += 1
            print(f"CHECK {r['unit'].lower()} {r['loc']} is truncated, and the pages give it no more text than the export")
    write_text('check-pairs.txt', ''.join(line + '\n' for line in lines))
    write_text('sections.json', json.dumps(held, ensure_ascii=False, indent=1) + '\n')
    cut, hidden = sum(r['truncated'] and not r['hidden'] for r in rows), sum(r['hidden'] for r in rows)
    print(f'{same} of {len(rows) - hidden} highlights equal their export row character for character, '
          f'{cut} of the rows being truncated and compared as far as they go')
    print(f'wrote check-pairs.txt: {len(lines)} places to settle against the page captures')
    for (kind, page, given), n in kinds.most_common(5):
        print(f'  {n} x {kind}' + (f' page {page!r}, export {given!r}' if kind != 'BREAK' else ''))
    if cut + hidden:
        print(f'read against the captures: the ends of {cut - short} truncated rows and all of {hidden} hidden ones, which '
              'have no second source')


if __name__ == '__main__':
    main()
