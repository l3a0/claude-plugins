#!/usr/bin/env python3
"""Split the transcribed text into the book's highlights -> ranges.json.

Run from the RUN DIRECTORY, after shot_blocks.py report. It needs aligned.json from align_extents.py, which gives each
highlight's length in characters, called its extent.

    python3 shot_split.py

The strips hold every highlight in order, but nothing in them says where one ends and the next begins. A highlight whose
opening the notebook exported is found by those words. The rest are placed by length: between two found starts, the
script picks the paragraph breaks that bring every highlight closest to its extent. That covers a highlight the export
hid, and one whose opening words are not found.

It prints how far each highlight's transcribed length is from its extent, and names the ones that are far off. Two things
can be set by hand:

  * A highlight that starts inside a paragraph, because the transcription joined two. Put a blank line at the start in
    the batch file.
  * A start that length places wrongly. Write starts.json as {"<start>": "<opening words, or an image id>"}, where <start>
    is the highlight's start position in aligned.json.

ranges.json holds the blocks of each highlight, and a digest of what they were made from. shot_notes.py refuses it when a
batch file, aligned.json or starts.json has changed since, so run this script again after each correction.
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import digest, highlights, index, locate, stream  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape


def length(b):
    """Return about how many characters Amazon counts for a block. It counts an image as one."""
    if b['id']:
        return 1
    text = b['text']
    if b['kind'] == 'CODE':
        return len(text)
    if b['kind'] == 'EQ':
        text = f'${text}$'
    text = re.sub(r'^(- |\d+\. |#### )', '', text)
    text = re.sub(r'</?sup>|[*`]|\\(?=\$)', '', text)
    if b['kind'] == 'TABLE':
        text = re.sub(r'\s*\|\s*', ' ', re.sub(r'\|[ :-]+(?=\|)', '', text))

    def drawn(m):
        tex = re.sub(r'\\(mathrm|text|left|right|mathbf|operatorname)\b', '', m[1])
        return re.sub(r'[{}_^]', '', re.sub(r'\\[A-Za-z]+\s?|\\.', 'x', tex))
    return len(re.sub(r'(?<!\\)\$([^$]+)\$', drawn, text)) + 1


def caption(b):
    return b['kind'] == 'P' and re.match(r'\*\*fig', b['text'], re.I)


def with_figure(blocks, i):
    """Move a start that falls on a figure's caption up to the figure, because the image sits above its caption."""
    while i > 0 and caption(blocks[i]) and blocks[i - 1]['kind'] in ('FIG', 'TABLE') and blocks[i - 1]['id']:
        i -= 1
    return i


def by_hand(blocks, hs):
    """Return {highlight index: block} from starts.json."""
    if not os.path.exists('starts.json'):
        return {}
    given, out = json.load(open('starts.json', encoding='utf-8')), {}
    place = {str(h['start']): k for k, h in enumerate(hs)}
    for start, opening in given.items():
        if start not in place:
            sys.exit(f'starts.json: no highlight in aligned.json starts at {start}')
        hits = [i for i, b in enumerate(blocks) if b['id'] == opening or
                re.sub(r'^(#### |\*\*|- |\w+\. )', '', b['text']).startswith(opening) or b['text'].startswith(opening)]
        if len(hits) != 1:
            sys.exit(f'starts.json: {len(hits)} blocks open with {opening!r}. Give more of the opening words, or an image id.')
        out[place[start]] = hits[0]
    return out


def found(blocks, hs):
    """Return ({highlight index: block} for each start found by its words, notes on those that were not)."""
    marks, at = index(blocks)
    first, out, notes = {}, {}, []
    for i, (k, _) in enumerate(at):
        first.setdefault(k, i)
    for k, p in locate(blocks, marks, at).items():
        if p is None:
            notes.append(f"location {hs[k]['loc']}: opening words not found, so placed by length: {hs[k]['text'][:60]!r}")
            continue
        block, i = at[p]
        if block + 1 in first and 0 < first[block + 1] - p <= 3:  # a changed letter near the opening moves p a little
            block, i, p = block + 1, 0, first[block + 1]
        if p - first[block] > 3:  # a printed list marker, which the notebook leaves out, is up to three letters
            text = blocks[block]['text']
            notes.append(f"location {hs[k]['loc']}: its opening words were found inside a paragraph on strip "
                         f"{blocks[block]['strip']}, at {text[max(0, i - 30):i]!r} ^ {text[i:i + 40]!r}, so it is placed by "
                         'length. If the highlight does start there, put a blank line there in the batch file.')
            continue
        out[k] = block
    return out, notes


def place(blocks, sizes, extents, lo, hi):
    """Return the starts that split blocks lo to hi among extents, closest to each one's length."""
    total = [0]
    for w in sizes[lo:hi]:
        total.append(total[-1] + w)
    n, worst = hi - lo, float('inf')
    best, back = [0.0] + [worst] * n, []

    def price(e):
        """The price of a break before block e, where a reader would rarely start or stop a highlight."""
        if e == n:
            return 0
        b, before = blocks[lo + e], blocks[lo + e - 1]
        return (1 if b['id'] and b['kind'] in ('EQ', 'CODE') else 0) + (2 if before['text'].startswith('####') else 0) + (
            2 if caption(b) and before['kind'] == 'FIG' else 0)
    prices = [0] + [price(e) for e in range(1, n + 1)]
    for want in extents:
        now, came = [worst] * (n + 1), [None] * (n + 1)
        for s in range(n):
            if best[s] == worst:
                continue
            for e in range(s + 1, n + 1):
                r = total[e] - total[s] - want
                # a transcription runs long more often than short, because LaTeX is only roughly counted
                c = best[s] + min(abs(r) / (1 if r < 0 else 1.5) / (3 + 0.02 * want), 60) + prices[e]
                if c < now[e]:
                    now[e], came[e] = c, s
                if r > 0.8 * want + 400:
                    break
        best = now
        back.append(came)
    if best[n] == worst:
        return None
    out, e = [], n
    for came in reversed(back):
        e = came[e]
        out.append(lo + e)
    return out[::-1]


def main():
    blocks, hs = stream(), highlights()
    if any(not h.get('extent') for h in hs):
        sys.exit('aligned.json has a highlight with no extent: run align_extents.py until it reports none')
    sizes = [length(b) for b in blocks]
    starts, notes = found(blocks, hs)
    hand = by_hand(blocks, hs)
    notes = [n for n in notes if not any(n.startswith(f"location {hs[k]['loc']}:") for k in hand)]
    starts = {k: with_figure(blocks, i) for k, i in {**starts, **hand}.items()}
    if starts.get(0, 0) != 0:
        sys.exit(f"the first highlight, location {hs[0]['loc']}, was found at block {starts[0]} on strip "
                 f"{blocks[starts[0]]['strip']}. The text before it belongs to no highlight in aligned.json.")
    starts[0] = 0
    known = sorted(starts)
    for a, b in zip(known, known[1:]):
        if starts[b] <= starts[a]:
            sys.exit(f"locations {hs[a]['loc']} and {hs[b]['loc']} were found on strips {blocks[starts[a]]['strip']} and "
                     f"{blocks[starts[b]]['strip']}, at the same block or out of order. Put a blank line between them in "
                     'the batch file, or set the right start in starts.json.')
    placed = []
    for a, b in zip(known, [*known[1:], len(hs)]):
        if b - a == 1:
            continue
        hi = starts[b] if b < len(hs) else len(blocks)
        got = place(blocks, sizes, [h['extent'] for h in hs[a:b]], starts[a], hi)
        if got is None:
            sys.exit(f"locations {hs[a]['loc']} to {hs[b - 1]['loc']} are {b - a} highlights over {hi - starts[a]} blocks, "
                     f"from strip {blocks[starts[a]]['strip']}, and no split fits. A paragraph there may hold two highlights, "
                     'or a start near it may be wrong.')
        for k, i in zip(range(a, b), got):
            if k not in starts:
                starts[k] = i
                placed.append(k)
    ranges = [[starts[k], starts[k + 1] if k + 1 < len(hs) else len(blocks)] for k in range(len(hs))]
    write_text('ranges.json', json.dumps({'digest': digest(blocks, hs), 'ranges': ranges}) + '\n')
    off = [sum(sizes[s:e]) - h['extent'] for (s, e), h in zip(ranges, hs)]
    for line in notes:
        print('CHECK', line)
    for k, h in enumerate(hs):
        s, e = ranges[k]
        if abs(off[k]) > max(60, 0.12 * h['extent']):
            print(f"CHECK location {h['loc']} is {off[k]:+d} characters from its extent of {h['extent']}: strips "
                  f"{blocks[s]['strip']} to {blocks[e - 1]['strip']}, {blocks[s]['text'][:40]!r} to {blocks[e - 1]['text'][-30:]!r}")
    print(f'wrote ranges.json: {len(hs)} highlights over {len(blocks)} blocks, {len(placed)} of them placed by length')
    print(f'median distance from the extent: {statistics.median(abs(r) for r in off):g} characters')


if __name__ == '__main__':
    main()
