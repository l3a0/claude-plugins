#!/usr/bin/env python3
"""Split passages into the book's highlights where several touch -> sections.json.

Two highlights that touch look like one on the page, because the seam has the same colour as the rest. Only the notebook
export or the stored positions can say where one ends. Run one of these from the RUN DIRECTORY, with passages.json there:

    python3 passage_split.py export export.json   # by the words of each export row
    python3 passage_split.py stored               # by extents.json, from passage_find.py

export finds where each row's text starts in the passages, in order. A highlight then runs to the start of the next row or
to the end of its passage. That also settles where a TRUNCATED row ends, whose own text stops early: where the next row's
text starts, if the two touch, and otherwise where the colour ends. A row's text may stand in several places, or differ from
the page by a misread letter, so the script weighs every place for every row together. A highlight usually starts where a
passage, a paragraph or a sentence does, and leaves no highlighted text over.

stored cuts each passage at the stored lengths, moved to the nearest start of a paragraph, a sentence or a word. It reports a
passage that is longer or shorter than its stored text, but a stray letter can hide where the passage has several paragraphs,
because the database may count one character for each break. For the same reason a highlight that starts within a word or two of
the end of a paragraph can be cut at the next paragraph with no report, so read the end of each paragraph beside a cut against
the page.

Every highlighted character goes to one highlight, and the script compares the two before it writes. It exits 1 and writes
nothing where one is lost, where a row is not found, or where a passage has no row. A passage with no letters, such as a figure,
goes with the highlight before it, or stays a highlight of its own where the database has as many stretches as there are
passages. Text that runs on past a whole row gets a CHECK line instead, because a misread page and a missing row look alike
there. Read each CHECK line against the page capture. sections.json holds one entry per highlight, and passage_pair.py compares
it with the export.
"""
import bisect
import difflib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from passage_find import close, joined  # noqa: E402
from passages import (LIST, digest, letters, load_export, load_passages, outside_git, read_json, uncut, words,  # noqa: E402
                      write_text, UNREAD)

# A tag, a formula, a figure or an equation is never cut inside. A dollar sign before a digit is a price. Neither is text between
# two of them a formula with two words in a row, or with a space just inside either one. So `$2x$` and `$\text{two words}$` are
# not seen as formulas. Any other dollar sign in the book needs the backslash that passages.py asks for. Without it, `$-sign. US$`
# is read as one, and passage_pair.py lists the text that moved.
FORMULA = r'(?<![\\$])\$(?![\s$\d])(?:(?!(?<![\\A-Za-z])[A-Za-z]{2,}\s+[A-Za-z]{2,})[^$])*?(?<![\\\s])\$(?![$\d])'
SPAN = re.compile(r'<(su[bp])>.*?</\1>|' + FORMULA + '|' + UNREAD.pattern, re.S)
OPENING = '“‘"\'([{*$\\¿¡'  # what may stand before the first letter of a highlight, and belongs to it
WINDOW = 24  # letters in a row that must match exactly to suggest a place for text with a misread letter


class Text:
    """The passages as one run of letters, with the place of each letter."""

    def __init__(self, passages):
        self.paras = [[p, t] for p, x in enumerate(passages) for t in x['paras']]  # [passage, paragraph]
        self.run, self.at = '', []
        for q, (_, t) in enumerate(self.paras):
            mark = LIST.match(t)  # a list marker stands outside the highlight
            for c, i in zip(*letters(t)):
                if not mark or i >= mark.end():
                    self.run += c
                    self.at.append((q, i))
        self.first = {}  # passage -> its first letter
        for k, (q, _) in enumerate(self.at):
            self.first.setdefault(self.paras[q][0], k)
        self.starts = sorted(self.first.values())

    def passage(self, k):
        return self.paras[self.at[k][0]][0]

    def awkward(self, k):
        """Return how unusual it is for a highlight to start at letter k."""
        if k in self.first.values():
            return 0
        q, i = self.at[k]
        if k == 0 or self.at[k - 1][0] != q:
            return 1
        before = self.paras[q][1][self.at[k - 1][1] + 1:i]
        if not before:
            return 9  # inside a word
        return 2 if re.search(r'[.?!:;…]', before) else 4

    def between(self, a, b):
        """Return how many passages start after letter a and before letter b."""
        return bisect.bisect_left(self.starts, b) - bisect.bisect_right(self.starts, a)


def places(text, want):
    """Return [(start, end, slack)] for every place that may hold a row's letters. An inexact place is given only where no
    exact one is. Its end may lie up to slack letters too far on, as where the export adds a note number the colour leaves
    out."""
    out, k = [], text.run.find(want)
    while k >= 0:
        out.append((k, k + len(want), 0))
        k = text.run.find(want, k + 1)
    size = max(8, min(WINDOW, len(want) // 3))  # a short text gets a shorter window, so that one misread letter leaves one
    if out or len(want) < size:
        return out
    offsets, near = range(0, min(len(want) - size, 240) + 1, size // 4), set()
    for off in offsets:
        k = text.run.find(want[off:off + size])
        while k >= 0:
            near.add(max(0, k - off))
            k = text.run.find(want[off:off + size], k + 1)
    for guess in sorted(near):
        tries = [k for k in range(max(0, guess - 12), min(len(text.run), guess + 13)) if text.awkward(k) < 9]
        if not tries:
            continue
        head = min(60, len(want))
        start = max(tries, key=lambda k: (difflib.SequenceMatcher(None, want[:head], text.run[k:k + head], False).ratio(),
                                          -text.awkward(k)))
        end = min(start + len(want), len(text.run))
        for off in offsets:
            tail = want[len(want) - off - size:len(want) - off]
            k = text.run.find(tail, start, start + len(want) + 200)
            if k >= 0:
                end = min(k + size + off, len(text.run))
                break
        if difflib.SequenceMatcher(None, want, text.run[start:end], False).ratio() >= 0.85 and (start, end, 6) not in out:
            out.append((start, end, 6))
    return out


def step(text, a, slack, open_end, b, hidden):
    """Return the price of a row that starts at letter b after a row whose own text runs to letter a, or slack less."""
    if b < a - slack:
        return None
    left = max(0, b - a)
    if hidden:
        return text.awkward(b)
    if open_end:  # a truncated row runs on, but a passage that starts in what follows ought to have a row of its own
        return text.awkward(b) + 3 * text.between(a, b)
    return text.awkward(b) + (0 if not left else 1 if left <= 3 else 6)  # up to three letters is a note number


def locate(text, rows):
    """Return {row: (start, end)} for the rows with text, by the cheapest way to place them all in order."""
    shown = [i for i, r in enumerate(rows) if not r['hidden']]
    options = {}
    for i in shown:
        want = letters(words(uncut(rows[i]['text']) if rows[i]['truncated'] else rows[i]['text']))[0]
        options[i] = places(text, want) if want else []
    lost = [i for i in shown if not options[i]]
    if lost:
        sys.exit('\n'.join(f"row {i + 1}, {rows[i]['unit'].lower()} {rows[i]['loc']}, is not in the passages: "
                           f"{rows[i]['text'][:60]!r}" for i in lost) +
                 '\nCompare each one with its page. A passage may be missing from passages.json, or its text misread.')
    best, back, prev = {None: 0}, {}, None
    for i in shown:
        now = {}
        for c, (start, *_) in enumerate(options[i]):
            for p, cost in best.items():
                _, a, slack = options[prev][p] if prev is not None else (0, 0, 0)
                s = step(text, a, slack, prev is not None and rows[prev]['truncated'], start, prev != (i - 1 if i else None))
                if s is not None and (c not in now or cost + s < now[c]):
                    now[c] = cost + s
                    back[i, c] = p
        if not now:
            sys.exit(f"row {i + 1}, {rows[i]['unit'].lower()} {rows[i]['loc']}, is in the passages only before the end of the "
                     f"row above it: {rows[i]['text'][:60]!r}\nThe rows may be out of order, or two highlights may overlap.")
        best, prev = now, i
    c = min(best, key=best.get)
    picked = {}
    for i in reversed(shown):
        picked[i] = c
        c = back[i, c]
    where = {i: options[i][picked[i]] for i in shown}
    for n, i in enumerate(shown):  # name a row that would fit elsewhere between its neighbours nearly as well
        _, a, slack = where[shown[n - 1]] if n else (0, 0, 0)
        after = shown[n + 1] if n + 1 < len(shown) else None

        def cost(o):
            one = step(text, a, slack, bool(n) and rows[shown[n - 1]]['truncated'], o[0], i != (shown[n - 1] + 1 if n else 0))
            two = 0 if after is None else step(text, o[1], o[2], rows[i]['truncated'], where[after][0], after != i + 1)
            return None if one is None or two is None else one + two
        # nothing after a truncated row shows which of two exact places is right, so there any second place counts
        others = [o for o in options[i] if o != where[i] and cost(o) is not None
                  and (rows[i]['truncated'] or cost(o) <= cost(where[i]) + 1)]
        if others:
            print(f"CHECK row {i + 1}, {rows[i]['unit'].lower()} {rows[i]['loc']}: its text also stands in "
                  f"{len(others)} other place(s) where it would fit: {rows[i]['text'][:60]!r}")
    return {i: (where[i][0], min(where[i][1], *(where[j][0] for j in shown[n + 1:n + 2]), len(text.run)))
            for n, i in enumerate(shown)}


def slices(text, a, b):
    """Return the paragraphs from place a to place b, each a (paragraph, character), without the empty ones."""
    out = []
    for q in range(a[0], min(b[0], len(text.paras) - 1) + 1):
        t = text.paras[q][1]
        t = t[a[1] if q == a[0] else 0:b[1] if q == b[0] else len(t)].strip()
        if t:
            out.append((text.paras[q][0], t))
    return out


def begin(text, k):
    """Return the place where a highlight starts whose first letter is k: at its opening punctuation, tag or formula."""
    q, i = text.at[k]
    if k in text.first.values():
        return next(n for n, (p, _) in enumerate(text.paras) if p == text.paras[q][0]), 0
    t = text.paras[q][1]
    spans = [m.span() for m in SPAN.finditer(t)]
    while i:
        inside = [s for s, e in spans if s < i < e]
        # a formula with no letter to match, such as $\beta$, belongs to the text after it where a sentence starts with it,
        # and so does a raised mark where a paragraph does. After a sentence, that mark is the last one's footnote.
        before = [s for s, e in spans if t[e:i].strip() == '' and e <= i and not UNREAD.match(t, s) and not letters(t[s:e])[0]
                  and (not t[:s].strip() or LIST.fullmatch(t[:s]) or t[s] == '$' and re.search(r'[.?!:][”’")\]]*\s*$', t[:s]))]
        if inside or before:
            i = (inside or before)[0]
        elif t[i - 1] in OPENING:
            i -= 1
        else:
            break
    return q, 0 if not text.paras[q][1][:i].strip() or LIST.fullmatch(text.paras[q][1][:i]) else i


def by_export(passages, rows):
    text = Text(passages)
    where, faults, sections = locate(text, rows), [], []
    end = (len(text.paras), 0)
    of = {p: (next(n for n, (x, _) in enumerate(text.paras) if x == p),
              next((n for n, (x, _) in enumerate(text.paras) if x > p), len(text.paras))) for p in range(len(passages))}
    starts = {i: begin(text, where[i][0]) for i in where}
    known = sorted(where)
    spans = {}
    for n, i in enumerate(known):
        a, stop = starts[i], starts[known[n + 1]] if n + 1 < len(known) else end
        hidden = [h for h in range(i + 1, known[n + 1] if n + 1 < len(known) else len(rows))]
        # the passages that start after this row's known text and before the next row
        last = text.passage(where[i][1] - 1)
        loose = [p for p in range(last + 1, len(passages)) if (of[p][0], 0) < stop]
        stay = min(stop, (of[loose[0]][0], 0)) if loose else stop
        if hidden:
            place_hidden(rows, spans, faults, hidden, loose, of, stop)
            if rows[i]['truncated']:
                print(f"CHECK row {i + 1}, {rows[i]['unit'].lower()} {rows[i]['loc']}, is cut in the export, and a hidden row "
                      f"follows it at {rows[i + 1]['loc']}. Nothing here shows whether the two touch. If they do, only the stored "
                      'positions can split them.')
        elif loose:
            faults += [f'passage {passages[p]["at"]} has no row in the export: {passages[p]["paras"][0][:60]!r}. If the row before it runs on '
                       'there, make the two passages one.' for p in loose]
        touching = n + 1 < len(known) and last == text.passage(where[known[n + 1]][0]) and not hidden
        spans[i] = a, stay, 'next' if touching else 'passage'
        left = sum(1 for k in range(where[i][1], len(text.at)) if text.at[k] < stay) if not rows[i]['truncated'] else 0
        if left > 3:
            print(f"CHECK row {i + 1}, {rows[i]['unit'].lower()} {rows[i]['loc']}, is whole in the export, and the page holds "
                  f'{left} more highlighted letters before the next row')
    if known:
        lead = [p for p in range(len(passages)) if (of[p][0], 0) < starts[known[0]]]
        if known[0]:
            place_hidden(rows, spans, faults, list(range(known[0])), lead, of, starts[known[0]])
        elif lead:
            faults.append(f'the text before row 1 has no row in the export: {passages[0]["paras"][0][:60]!r}')
    else:
        place_hidden(rows, spans, faults, list(range(len(rows))), list(range(len(passages))), of, end)
    if faults:
        sys.exit('\n'.join(faults))
    for i, r in enumerate(rows):
        a, b, how = spans[i]
        got = slices(text, a, b)
        sections.append({'loc': r['loc'], 'unit': r['unit'], 'paras': [t for _, t in got],
                         'passages': sorted({passages[p]['at'] for p, _ in got}), 'end': how})
    return sections


def place_hidden(rows, spans, faults, hidden, loose, of, stop):
    """Give each hidden row the rest of one passage that no other row has. Its text is on no other surface, so nothing else
    could split a passage between two."""
    if len(hidden) != len(loose):
        names = ', '.join(rows[h]['loc'] for h in hidden)
        faults.append(f'{len(hidden)} hidden row(s), at {names}, and {len(loose)} passage(s) there with text that no row has. Only the stored '
                      'positions can split those: run passage_find.py, with --asin where '
                      'the ASIN is known, and then passage_split.py stored.')
        return
    for h, p in zip(hidden, loose):
        ends = of[p][1], 0
        spans[h] = (of[p][0], 0), min(ends, stop), 'next' if stop < ends else 'passage'


def by_stored(passages, stored):
    groups, n = joined(stored), 0
    lengths = [sum(len(words(t)) for t in p['paras']) for p in passages]
    for k, (length, (s, e)) in enumerate(zip(lengths, groups), 1):
        if not close(length, e - s + 1):
            sys.exit(f'passage {passages[k - 1]["at"]} is {length} characters and the stored one is {e - s + 1}: {passages[k - 1]["paras"][0][:60]!r}'
                     '\nA passage before it may be missing, or cut in two. A figure or a line of symbols among them can throw the count off '
                     'too.')
    if len(groups) != len(passages):
        sys.exit(f'{len(passages)} passages and {len(groups)} stored stretches: one side lacks the last ones')
    sections, stored = [], sorted(stored)
    for k, (p, (s, e)) in enumerate(zip(passages, groups), 1):
        rows = []
        while n < len(stored) and stored[n][0] <= e:
            rows.append(stored[n])
            n += 1
        over = lengths[k - 1] - (e - s + 1)
        if len(rows) > 1 and not 1 - len(p['paras']) <= over <= 0:  # the database may count one for each paragraph break
            print(f'CHECK passage {p["at"]} is {over:+d} characters from its stored length, so where it is cut may be a word '
                  f'off, unless a formula in it explains that: {p["paras"][0][:60]!r}')
        cuts = [(0, 0)]
        for a, _ in rows[1:]:
            cut, word, off, near = nearest(p['paras'], a - s, cuts[-1])
            if cut is None:
                sys.exit(f'passage {p["at"]} holds {len(rows)} stored highlights, and it has no start of a word for each one')
            cuts.append(cut)
            doubt = (len(near) if cut[1] else sum(near)) > 1  # only another paragraph or sentence is as likely as a paragraph
            if not -1 <= off <= 0 or cut != word or doubt:
                print(f'CHECK the highlight at position {a} starts at {opening(p["paras"], cut)!r}, {abs(off)} characters '
                      f'{"after" if off > 0 else "before"} its stored position' + (
                          f', because a sentence starts there. The nearest word is {opening(p["paras"], word)!r}' if cut != word
                          else ', and a short word beside it is as likely' if doubt else ''))
        text = Text([p])
        for (a, b), here, stop in zip(rows, cuts, [*cuts[1:], (len(p['paras']), 0)]):
            paras = [t for _, t in slices(text, here, stop)]
            off = sum(len(words(t)) for t in paras) - (b - a + 1)
            if abs(off) > max(6, 0.02 * (b - a + 1)):
                print(f'CHECK the highlight at position {a} is {off:+d} characters from its stored length: {paras[0][:60]!r}')
            sections.append({'start': a, 'stop': b, 'paras': paras, 'passages': [p['at']],
                             'end': 'next' if stop != (len(p['paras']), 0) else 'passage'})
    return sections


def opening(paras, place):
    return paras[place[0]][place[1]:][:30]


def nearest(paras, want, after):
    """Return (the likeliest start, the nearest start of a word, how far the first lies past the wanted place, whether a
    paragraph or a sentence starts there for each word where the place may be) for a highlight want characters into a passage.

    A start of a paragraph or a sentence is likelier than another word a few characters nearer. The first three are None at the
    end. The stored place may count one character for the space before the highlight, or for each paragraph break before it."""
    best, word, seen, near = (None, None, None), (None, None), 0, []
    for q, t in enumerate(paras):
        if not letters(t)[0]:
            continue  # a figure or an equation is no part of the stored lengths
        spans = [m.span() for m in SPAN.finditer(t)]
        for m in re.finditer(r'(?:^|(?<=\s)|(?<=[—–]))\S', t):
            i = m.start()
            if (q, i) <= after or any(s < i < e for s, e in spans):
                continue
            rare = 0 if not i else 4 if re.search(r'[.?!:][”’")\]*]*\s$', t[:i]) else 12
            # an ellipsis or a raised mark may end a sentence or not, so it raises a doubt but moves no cut
            starts = not i or re.search(r'[.?!:…](?:[”’")\]*\\]|<sup>[^<]*</sup>)*\s$', t[:i]) and not LIST.fullmatch(t[:i])
            off = seen + len(words(t[:i])) - want
            if -max(1, q) <= off <= 0:
                near.append(bool(starts))
            if best[0] is None or abs(off) + rare < best[0]:
                best = abs(off) + rare, (q, i), off
            if word[0] is None or abs(off) < word[0]:
                word = abs(off), (q, i)
        seen += len(words(t))
    return best[1], word[1], best[2], near


def attach(passages):
    """Return the passages, each with its number in passages.json as "at", and with each one that has no letters made part of
    the one before it, or of the first with letters."""
    out, early = [], []
    for n, p in enumerate(passages, 1):
        if any(letters(words(t))[0] for t in p['paras']):
            out.append({'paras': early + p['paras'], 'at': n})
            early = []
            continue
        print(f'CHECK passage {n} has no text that the export could show, so it goes with the highlight '
              + ('before it' if out else 'after it'))
        if out:
            out[-1]['paras'] = out[-1]['paras'] + p['paras']
        else:
            early += p['paras']
    if not out:
        sys.exit('no passage holds any text')
    return out


def joint(paras):
    return re.sub(r'\s+', '', ''.join(paras))


def main():
    if sys.argv[1:2] == ['export'] and len(sys.argv) == 3:
        outside_git('.')
        rows = load_export(sys.argv[2])[1]
        passages = attach(load_passages())
        sections, whole = by_export(passages, rows), [not r['truncated'] and not r['hidden'] for r in rows]
    elif sys.argv[1:] == ['stored']:
        outside_git('.')
        got = read_json('extents.json', 'run passage_find.py first')
        rows, passages = [tuple(r) for r in got['rows']], load_passages()
        if len(joined(rows)) == len(passages):  # every figure on its own has a stored position too
            passages = [{'paras': p['paras'], 'at': n} for n, p in enumerate(passages, 1)]
            for p in passages:
                if not any(letters(words(t))[0] for t in p['paras']):
                    print(f'CHECK passage {p["at"]} has no letters, and is taken as a highlight of its own. Check that none is '
                          f'missing beside it: {p["paras"][0][:60]!r}')
        else:
            passages = attach(passages)
        sections, whole = by_stored(passages, rows), [False] * len(rows)
    else:
        sys.exit(__doc__)
    if joint(t for s in sections for t in s['paras']) != joint(t for p in passages for t in p['paras']) or not all(
            s['paras'] for s in sections):
        sys.exit('the split would lose or repeat highlighted text, or leave a highlight empty, so it writes nothing. This is a '
                 'fault in the script.')
    for n, s in enumerate(sections, 1):
        last = re.search(f'(?:{UNREAD.pattern}|{FORMULA})[^\\w\\s]*\\s*$', s['paras'][-1], re.S)
        # passage_pair.py compares the letters of a formula with a whole row, so only the others leave one in doubt
        if s['end'] == 'next' and last and not (whole[n - 1] and letters(words(last[0]))[0]):
            print(f'CHECK highlight {n} touches the next one with a figure, a formula or an equation between them. See which one '
                  'holds it.')
        for t in s['paras']:
            for mark, pattern in ('*', r'(?<!\\)\*'), ('<sup>', r'</?sup>'), ('<sub>', r'</?sub>'):
                if len(re.findall(pattern, SPAN.sub('', t))) % 2:
                    print(f'CHECK highlight {n} was cut inside a pair, so a {mark} is left alone: {t[:60]!r}')
    write_text('sections.json', json.dumps({'passages': digest(), 'sections': sections}, ensure_ascii=False, indent=1) + '\n')
    print(f"wrote sections.json: {len(sections)} highlights from {len({p for s in sections for p in s['passages']})} passages, "
          f"{sum(s['end'] == 'next' for s in sections)} of them ended by the start of the next one")


if __name__ == '__main__':
    main()
