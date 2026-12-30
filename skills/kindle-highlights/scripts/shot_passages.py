#!/usr/bin/env python3
"""Turn Kindle page captures into passages.json, the text of every highlighted passage, which passages.py describes.

Run from the RUN DIRECTORY, after shot_strips.py probe and cut, and shot_ocr.py:

    python3 shot_passages.py        # writes passages.json, and images/ when a highlight holds a figure

shot_glyphs.py reads the letters. This script does the rest, from measured positions:

  spaces      from the ink between two letters, and from Vision where that is between a narrow space and a wide gap
  highlight   from the colour behind each letter, so a passage begins and ends at the letter where its colour does
  quotes      “ and ‘ are the shapes that open words, and ” and ’ the ones that end them
  dashes      by their width: a hyphen, an en dash or an em dash
  paragraphs  a wider step between two lines, an indent, or a line that ends where the next word would still have fitted
  line ends   a hyphen there goes when the book or the system's word list has the joined word, and stays when the book
              writes the word with one
  styles      *italic* and **bold**, from the shapes, and raised and lowered digits as ² and ₂
  lists       a bullet or a number that starts a list item, which Kindle leaves without colour, goes with the item
  notes       a note number stays as the book prints it, such as ¹ or [1]
  figures     each image inside a highlight goes to images/ and is a paragraph of its own

A passage goes on in the next line only when the colour reaches this line's last letter and starts at the next one's first,
across columns and screens too. Each passage in passages.json also names the columns it starts and ends in.

Words in small capitals, as at a chapter's start, become small letters. --keep-capitals writes them as capitals.

What the captures cannot settle is printed as a CHECK line with the column and the line to look at, and the exit status is
then 1. To settle one, write fixes.json, and run this again:

    [{"at": "0066L", "from": "the text as passages.json has it", "to": "the text as the page shows it"}]

A fix applies to the passage that covers that column, and one whose text is not there exactly once is itself a CHECK. A
fix of the same text to the same text says that a CHECK was looked at and is right.

It cannot tell what an equation means. A line set in the middle of the column is written as plain text and listed as a
CHECK, so that a person can write it in LaTeX. A figure's description is a person's to write too.
"""
import argparse
import json
import os
import re
import shutil
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import outside_git  # noqa: E402
from shot_glyphs import PITCH, columns, learn, looks  # noqa: E402
from shot_ocr import TILES  # noqa: E402
from shot_strips import np  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

WORDS = '/usr/share/dict/words'  # on every Mac
RAISED, LOWERED = str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹'), str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')
ENDS = '-‐–—/'  # a line can break after each of these with no space


def note_text(note):
    """Return a note number as the book prints it, or None. Vision read it TILES times on one line."""
    if note['pieces'] <= 2 * note['brackets']:
        return None
    inside = note['pieces'] - 2 * note['brackets']
    votes = Counter()
    for text in note['texts']:
        text = re.sub(r'\s', '', text).translate(str.maketrans('ЗOIl', '3011'))
        if len(text) == TILES * note['pieces']:
            for i in range(0, len(text), note['pieces']):
                part = text[i:i + note['pieces']]
                votes[part[1:-1] if note['brackets'] else part] += 1
    best = votes.most_common(1)
    if not best or best[0][1] < TILES or 2 * best[0][1] <= sum(votes.values()):
        return None
    text = best[0][0]
    if not re.fullmatch(r'[\d*†‡]+', text) or len(text) != inside:
        return None
    return f'[{text}]' if note['brackets'] else text.translate(RAISED)


def bearings(rows, px):
    """Return (after, before): how far each shape usually stands from its neighbours inside a word. An italic f leans over the
    next letter, and a 1 keeps its distance, so one gap can be a space after an f and none after a 1."""
    after, before, every = {}, {}, []
    for row in rows:
        for k, gap in enumerate(row['room']):
            if row['gaps'][k] is False and gap < px(12):
                every.append(gap)
                after.setdefault(row['letters'][k]['group'], []).append(gap)
                before.setdefault(row['letters'][k + 1]['group'], []).append(gap)
    usual = float(np.median(every)) if every else px(2)
    middle = lambda table: {g: float(np.median(v)) - usual for g, v in table.items() if g is not None and len(v) > 3}  # noqa: E731
    return middle(after), middle(before), usual


def spaced(row, after, before, usual, px):
    """Set row['words'], the letters of each word. Vision decides only where the gap could be either."""
    letters = row['letters']
    gap = [g - usual - after.get(a['group'], 0) - before.get(b['group'], 0)
           for g, a, b in zip(row['room'], letters, letters[1:])]
    wide = [k for k, g in enumerate(gap) if g >= px(7)]
    # a heading can be set with wide gaps between its letters, and there only Vision knows the words
    loose = len(wide) > 0.6 * len(gap) and sum(row['gaps'][k] is False for k in wide) > max(3, 0.5 * len(wide))
    row['words'] = [[0]]
    for k, g in enumerate(gap):
        seen = row['gaps'][k]
        rare = any(t['group'] not in table for t, table in ((letters[k], after), (letters[k + 1], before)))
        if letters[k]['text'] == letters[k + 1]['text'] == '.':  # . . . or ...
            seen, rare = row['room'][k] >= px(6), True
        if letters[k]['text'] in ('.', ',') and k and (letters[k - 1]['text'] or '').islower():
            j = k + 1
            while j < len(letters) and letters[j]['text'] in ("'", "''"):
                j += 1
            a, b = ((letters[i]['text'] or '') if i < len(letters) else '' for i in (j, j + 1))
            if j > k + 1 and a.isalpha() and row['room'][j - 1] < row['room'][k] or j == k + 1 and a.isupper() and b.islower():
                seen, rare = True, True  # an opening quote, or a capital as in "it did. Many", after a narrow space
        a, b = letters[k]['text'] or '', letters[k + 1]['text'] or ''
        sign = a in ('+', '-') and b.isdigit() and (
            k == 0 or letters[k - 1]['text'] in ('/', '(') or gap[k - 1] >= max(px(5), g + px(3)))
        if sign and g < px(8):  # +1 has a narrow gap where 5 + 1 has a space
            seen, rare = False, True
        elif rare and not loose and not (a.isalpha() and b.isalpha()) and (
                g >= px(7) or row['room'][k] >= px(10) and '1' not in (a, b)):
            seen = True
        elif not loose and g >= px(5) and a.isalpha() and b.isdigit():  # Vision writes or3.5 where a line is set tight
            seen = True
        apart = seen if (loose or rare or px(2) < g < px(7)) and seen is not None else g >= px(5)
        if sign and not apart and a == '-' and letters[k]['box'][2] >= px(12):
            letters[k]['sign'] = True
        if apart and not letters[k + 1].get('note'):
            row['words'].append([])
        row['words'][-1].append(k + 1)


def quotes_and_dashes(cols, groups, px):
    """Give each quote and dash its true form. An opening quote has a shape of its own in most fonts, and that also settles ’tis.
    Where one shape serves both sides, the spaces around each quote tell, and one that they leave open is a CHECK line."""
    first, seen = Counter(), Counter()
    for c in cols:
        for row in c['rows']:
            letters = row['letters']
            for k, t in enumerate(letters):
                if t['text'] in ("'", "''") and t['group'] is not None:
                    a = b = k  # the run of marks that this one is in opens a word when it stands closer to what follows
                    while a and letters[a - 1]['text'] in ("'", "''"):
                        a -= 1
                    while b + 1 < len(letters) and letters[b + 1]['text'] in ("'", "''"):
                        b += 1
                    before = row['room'][a - 1] if a else 99
                    behind = row['room'][b] if b + 1 < len(letters) else 99
                    seen[t['group']] += 1
                    t['place'] = before - behind
                    first[t['group']] += before > behind + px(3)
    side = {}
    for g, n in seen.items():
        if n >= 5 and not 0.2 < first[g] / n < 0.8:
            side[g] = first[g] / n > 0.5
    known = dict(side)
    if len(set(known.values())) < 2 and 0 < sum(first.values()) < sum(seen.values()):
        side = dict.fromkeys(seen, 'place')
    for g in seen:
        if g not in side and first[g] in (0, seen[g]) and known:
            side[g] = first[g] > 0
        elif g not in side:
            a = groups[g]['mean']
            side[g] = min((float(((a - groups[k]['mean']) ** 2).sum()), s) for k, s in known.items())[1] if known else 'place'
    for c in cols:
        for row in c['rows']:
            letters, k = row['letters'], 0
            for t in letters:
                if t.pop('sign', False):
                    t['text'] = '−'
                elif t['text'] == '-':
                    t['text'] = '—' if t['box'][2] >= px(23) else '–' if t['box'][2] >= px(13) else '-'
                elif t['text'] == '--':
                    t['text'] = '—'
            while k < len(letters):
                j = k
                while j < len(letters) and letters[j]['text'] in ("'", "''") and (j == k or (
                        side.get(letters[j]['group']) == side.get(letters[k]['group'])
                        and letters[j]['box'][0] - letters[j - 1]['box'][0] - letters[j - 1]['box'][2] < px(12))):
                    j += 1
                if j > k:
                    opens = side.get(letters[k]['group'])
                    if opens == 'place':
                        place = [t['place'] for t in letters[k:j]]
                        opens = min(place) > px(3)
                        a, b = ((letters[i]['text'] or '') if 0 <= i < len(letters) else '' for i in (k - 1, j))
                        letters[k]['side'] = min(abs(p) for p in place) <= px(3) and b.isalnum() and not a.isalnum()
                    pair(letters[k:j], opens)
                k = max(j, k + 1)
            words = row['words'][:1]
            for word in row['words'][1:]:  # nested quotes stand apart, as in ’ ”, and are still one word
                a, b = letters[words[-1][-1]], letters[word[0]]
                if b['box'][0] - a['box'][0] - a['box'][2] < px(14) and (
                        a['text'] in ('‘', '“') or b['text'] in ('’', '”') and (len(word) == 1 or a['text'] in ('’', '”'))):
                    words[-1] = words[-1] + word
                else:
                    words.append(word)
            row['words'] = words


def pair(marks, opens):
    """Write a run of quote marks that all face one way. In ’” or “‘ the two marks of the double one stand closer."""
    one, two = ('‘', '“') if opens else ('’', '”')
    size = [len(m['text']) for m in marks]
    if size == [1, 1]:
        marks[0]['text'], marks[1]['text'] = two, ''
    elif size == [1, 1, 1]:
        x = [m['box'][0] for m in marks]
        early = x[1] - x[0] < x[2] - x[1]
        for m, text in zip(marks, (two, '', one) if early else (one, two, '')):
            m['text'] = text
    else:
        for m, n in zip(marks, size):
            m['text'] = one if n == 1 else two


def layout(cols, px):
    """Return {letter: (left, right)} for the columns, whether lines are set to a straight right edge, and the line pitch."""
    left, right, step, full, rows = {}, {}, Counter(), 0, 0
    for name in {c['name'][-1] for c in cols}:
        mine = [r for c in cols if c['name'][-1] == name for r in c['rows'] if len(r['letters']) > 9]
        if not mine:
            continue
        starts, ends = Counter(r['x0'] // 4 for r in mine), Counter(r['x1'] // 4 for r in mine)
        near = lambda votes, k: votes[k - 1] + votes[k] + votes[k + 1]  # noqa: E731
        often = max(near(starts, k) for k in starts)  # in a short run most lines can be a paragraph's first, which is indented
        left[name] = 4 * min((k for k in starts if near(starts, k) >= max(2, often / 4)), default=min(starts)) + 2
        right[name] = 4 * max(ends, key=lambda k: near(ends, k)) + 2
        full += sum(abs(r['x1'] - right[name]) <= px(8) for r in mine)
        rows += len(mine)
    for c in cols:
        for a, b in zip(c['rows'], c['rows'][1:]):
            step[b['base'] - a['base']] += 1
    steps = [s for s, n in step.items() for _ in range(n) if px(0.7 * PITCH) < s < px(1.15 * PITCH)]
    return ({k: (left[k], right[k]) for k in left}, full > 0.4 * rows, float(np.median(steps)) if steps else px(PITCH))


def drop_capitals(c, px):
    """Put each capital that stands beside several lines in front of the first of them. Return CHECK lines."""
    doubt = []
    for x, y, w, h in c['large']:
        beside = [r for r in c['rows'] if y + px(12) < r['base'] < y + h + px(10) and x + w - px(4) < r['x0'] < x + w + px(40)]
        votes = Counter(word[0] for lines in c['readings'].values() for q in lines for word in q['words']
                        if re.fullmatch('[A-Z]', word[0]) and x - 9 < (word[1] + word[3]) / 2 < x + w + 9
                        and y - 9 < (word[2] + word[4]) / 2 < y + h + 9)
        if not beside:
            if any(r['lit'] for r in c['rows'] if y - px(30) < r['base'] < y + h + px(30)):
                doubt.append((y + h, 'a large character stands beside no line, and is left out'))
            continue
        row = beside[0]
        text = votes.most_common(1)[0][0] if votes else '?'
        if text == '?' and row['lit']:
            doubt.append((row['base'], 'no reading names the large first letter, written as ?'))
        row['letters'].insert(0, {'box': (x, y, w, h), 'group': None, 'sure': True, 'text': text, 'drop': True})
        row['words'] = [[0]] + [[k + 1 for k in word] for word in row['words']]
        for r in beside:
            r['x0'] = x
    return doubt


def starts_paragraph(prev, row, begin, sides, straight, pitch, px):
    """Return whether row opens a paragraph after prev. begin is the first row of the paragraph that prev is in."""
    if prev is None or prev.get('image') or row.get('image'):
        return True
    left, right = sides[row['side']]
    old_left = sides[prev['side']][0]
    if row['column'] == prev['column'] and row['base'] - prev['base'] > 1.15 * pitch:
        return True
    if row['middle'] or prev['middle']:
        return not (row['middle'] and prev['middle'] and row['column'] == prev['column'])
    indent, before = row['x0'] - left, prev['x0'] - old_left
    short = straight and prev['edge'] - prev['x1'] > row['need'] + px(18)
    if begin.get('hang') is not None and abs(indent - begin['hang']) <= px(8):
        return short  # the second line of a list item starts below the first one's text
    if indent > px(150) and abs(row['x1'] - right) <= px(8):
        return False  # the last line of a motto that is set to the right
    if row.get('hang') is not None or indent - before >= px(18) or row['opens']:
        return True
    if before - indent >= px(18):  # back at the margin: after a paragraph's first line, or after a block of indented lines
        return prev is not begin
    return short


def prepare(cols, sides, pitch, px):
    """Set where each row starts and ends, and what its first word needs. Return the rows in reading order."""
    order = []
    for c in cols:
        for name, box in c['images']:
            c['rows'].append({'image': name, 'base': box[3], 'lit': [[box[0], box[2]]], 'letters': [], 'x0': box[0], 'x1': box[2]})
        c['rows'].sort(key=lambda r: r['base'])
        for k, row in enumerate(c['rows']):
            row['top'] = k == 0
            row['column'], row['side'], row['place'] = c['name'], c['name'][-1], c['place']
            if row.get('image'):
                order.append(row)
                continue
            if not any((t['text'] or '').strip("-–—.'") for t in row['letters']):
                continue  # an ornament between two sections
            left, right = sides[row['side']]
            a, b = row['x0'] - left, right - row['x1']
            row['middle'] = min(a, b) > px(60) and abs(a - b) < px(20)
            block = [r for r in c['rows'] if r['letters'] and abs(r['x0'] - row['x0']) <= px(6)
                     and 0 < abs(r['base'] - row['base']) < 1.15 * pitch]
            if block:  # a quotation is narrower than the column on both sides, and its lines start below one another
                row['middle'] = False
            behind = [r for r in c['rows'] if r['letters'] and 0 < r['base'] - row['base'] < 1.15 * pitch]
            row['opens'] = a >= px(18) and any(row['x0'] - r['x0'] >= px(18) for r in behind)  # the next line is back at the margin
            word = row['words'][0]
            head = ''.join(row['letters'][k]['text'] or '' for k in word)
            mark = re.match(r'[•■▪●]|\d{1,2}[.)](?!\d)', head)
            dark = mark and not any(s < row['letters'][k]['box'][0] + 3 < e for s, e in row['lit'] for k in word[:len(mark[0])])
            if dark and len(word) > len(mark[0]) and all(len(row['letters'][k]['text'] or '') == 1 for k in word[:len(mark[0])]):
                row['words'][:1] = [word[:len(mark[0])], word[len(mark[0]):]]  # the space after the number of an item is narrow
                word = row['words'][0]
            for k in word:
                last = row['letters'][k]
                if last['text'] and last['text'] in ENDS and k != word[-1]:
                    break
            row['need'] = last['box'][0] + last['box'][2] - row['x0']
            if dark and len(row['words']) > 1 and len(word) == len(mark[0]):
                row['hang'] = row['letters'][row['words'][1][0]]['box'][0] - left
            order.append(row)
    for a, b in zip([None] + order, order):  # the right edge of a block of indented lines is its longest line's
        same = a and a['column'] == b['column'] and abs(a['x0'] - b['x0']) <= px(6) and b['base'] - a['base'] < 1.15 * pitch
        b['block'] = a['block'] if same else []
        b['block'].append(b)
    for row in order:
        far = max(r['x1'] for r in row['block'])
        indented = row['x0'] - sides[row['side']][0] >= px(18) and len(row['block']) > 1
        row['edge'] = far if indented else sides[row['side']][1]
    return order


def lit_parts(row):
    """Return the lit stretches of a row's letters, as lists of positions, and whether each cuts a word."""
    parts = [[k for k, t in enumerate(row['letters']) if a <= t['box'][0] + t['box'][2] / 2 < b] for a, b in row['lit']]
    return [p for p in parts if p]


class Book:
    """The words of the book, to settle the hyphens at line ends."""

    def __init__(self, rows):
        self.words = Counter()
        for row in rows:
            for n, word in enumerate(row.get('words', [])):
                text = ''.join(row['letters'][k]['text'] or '' for k in word).lower().replace('’', "'")
                if n and not (n == len(row['words']) - 1 and text.endswith('-')):  # half a word stands at a line's start or end
                    for part in re.findall(r"[^\W\d_]+(?:[-'][^\W\d_]+)*", text):
                        self.words[part] += 1
                        if '-' in part:
                            self.words.update(part.split('-'))
        self.known = {w.strip().lower() for w in open(WORDS, encoding='utf-8')} if os.path.exists(WORDS) else set()

    def has(self, word):
        if self.words[word] or word in self.known:
            return True
        return any(word.endswith(end) and (word[:-len(end)] + more) in self.known for end, more in (
            ('s', ''), ('es', ''), ('ies', 'y'), ('ed', ''), ('ed', 'e'), ('d', ''), ('ing', ''), ('ing', 'e'), ("'s", ''), ('ly', ''), ('men', 'man')))

    def joins(self, a, b, chain):
        """Return (whether a hyphen between a and b goes, whether that is certain). chain says that more hyphens stand
        beside them, as in fight-or-flight or risk-ad-justed."""
        a, b = a.lower().replace('’', "'"), b.lower().replace('’', "'")
        with_it, without = self.words[f'{a}-{b}'], self.words[a + b]
        if with_it or without:
            return without >= with_it, not (with_it and without)
        if chain:
            apart = self.words[a] and self.words[b]
            return not apart and self.has(a + b), not (apart and self.has(a + b) and len(a) > 1)
        both = len(a) > 2 and len(b) > 2 and self.has(a) and self.has(b)
        if self.has(a + b):
            return True, not both  # one-time is a word, and so is onetime
        return not both, False


def write_row(row, part, doubt):
    """Return the lit letters of a row as [text, style, level] items, with a space between two words."""
    first = {word[0] for word in row['words']}
    out = []
    for k in part:
        t = row['letters'][k]
        if k in first and k != part[0]:
            out.append([' ', None, 0])
        text = t['text']
        if text is None:
            doubt(row, f"no reading names the mark at {t['box'][0]} across, {t['box'][1]} down, so it is left out")
            continue
        if any(c.isnumeric() and not c.isdigit() for c in text) and t['sure']:
            doubt(row, f'{text!r} is a fraction, and Vision mixes up the small ones')
        if not all(c in '\'"‘’“”–—…•■▪●×÷√≤≥−' or ord(c) < 0x250 or 0x370 <= ord(c) < 0x400 or c.isnumeric() for c in text):
            doubt(row, f'{text!r} is a character of another alphabet, so Vision misread it')
        if not t['sure']:
            word = next(w for w in row['words'] if k in w)
            whole = ''.join(row['letters'][i].get('raw') or '' for i in word)
            if not text:
                continue
            if t.get('fewer') or any(c.isnumeric() for c in text) or '-' in text:
                doubt(row, f'{whole!r} holds a rare shape, which may be a fraction, a dash or a symbol that Vision misread')
            elif t.get('words', 0) < 2 and sum(whole in r.replace(' ', '') for r in row['reads']) < 2:
                doubt(row, f'the readings differ in {whole!r}, and a letter of it is too rare in the book to tell its shape')
        if t.get('accent') or t.get('odd'):
            word = next(w for w in row['words'] if k in w)
            word = ''.join(row['letters'][i]['text'] or '' for i in word)
            doubt(row, f'the {text} in {word!r} stands taller than that letter does, so it has an accent or is a symbol such as √')
        if t.get('side'):
            word = next(w for w in row['words'] if k in w)
            doubt(row, 'the quote mark in {!r} may open or close'.format(''.join(row['letters'][i]['text'] or '' for i in word)))
        style = t.get('style') or ('' if text.isalnum() else None)  # a mark in the book's own shape goes with its neighbours
        out.append([text, style, t.get('level', 0)] + ['note'] * t.get('note', False))
    return out


def markdown(items):
    """Return a paragraph's Markdown. A space or a mark takes a style only when the letters on both sides have it."""
    styles, last = [i[1] for i in items], None
    after, ahead = [None] * len(items), None
    for k in range(len(items) - 1, -1, -1):
        ahead = styles[k] if styles[k] is not None else ahead
        after[k] = ahead
    out, now = '', ''
    for k, (text, style, level, *_) in enumerate(items):
        if style is None:
            style = ''.join(s for s in last or '' if s in (after[k] or ''))
        else:
            last = style
        text = re.sub(r'([*$\\])', r'\\\1', text)
        if level:
            text = text.translate(RAISED if level > 0 else LOWERED) if text.isdigit() else \
                f'<sup>{text}</sup>' if level > 0 else f'<sub>{text}</sub>'
        want = '**' * ('b' in style) + '*' * ('i' in style)
        if want != now and now:
            bare = out.rstrip(' ')
            out, now = bare + now + out[len(bare):], ''
        if want != now and text != ' ':  # after the space, because ** followed by a space opens nothing
            out, now = out + want, want
        out += text
    out = out.rstrip(' ')
    return re.sub(r'(?<!\.)\.\.\.(?!\.)', '…', re.sub(r'</sup><sup>|</sub><sub>', '', out + now))


def passages(rows, book, sides, straight, indents, pitch, px, doubt):
    """Return the passages, each as {'paras', 'from', 'to', 'columns'}."""
    out, now, goes_on, prev, begin = [], None, False, None, None
    for row in rows:
        new = starts_paragraph(prev, row, begin, sides, straight, pitch, px)
        if new:
            begin = row
        elif goes_on and row['column'] != prev['column'] and not indents and row['letters'][0]['box'][0] == row['x0'] \
                and re.search('[.?!][”’)\\]]*$', ''.join(t['text'] or '' for t in prev['letters'])) \
                and row['lit'] and not (row['letters'][0]['text'] or '').islower() and row['x0'] - sides[row['side']][0] < px(18):
            words = ' '.join(''.join(row['letters'][k]['text'] or '' for k in w) for w in row['words'][:3])
            doubt(row, f'a sentence ends with the column before, so a paragraph may start here, at {words!r}')
        parts = [[]] if row.get('image') else lit_parts(row)
        if row.get('hang') is not None and parts and parts[0][0] == len(row['words'][0]):
            parts[0] = row['words'][0] + parts[0]  # Kindle leaves the bullet or the number of a list item without colour
        joined = goes_on and prev and row['place'] - prev['place'] <= 1
        if goes_on and not joined and parts and (row.get('image') or parts[0][0] == 0) and row['top']:
            doubt(row, f"a highlight runs to the end of {prev['column']} and one starts here, with no strip between them. If a screen "
                       'between them is a repeat, add its number to skip in shots.json and cut again, and the two become one passage')
        goes_on = False
        for n, part in enumerate(parts):
            whole = row.get('image') or part[0] == 0
            if not (joined and n == 0 and whole):
                now = {'items': [[]], 'from': row['column'], 'columns': []}
                out.append(now)
                if not whole:
                    cut(row, part[0], doubt)
            elif new:
                now['items'].append([])
            now['to'] = row['column']
            if row['column'] not in now['columns']:
                now['columns'].append(row['column'])
            if row.get('image'):
                now['items'][-1] = [[f"![Figure](images/{row['image']}.png)", '', 0]]
                doubt(row, f"images/{row['image']}.png needs a description in place of Figure")
                goes_on = True
                continue
            text = write_row(row, part, doubt)
            if row['middle'] and len(part) == len(row['letters']):
                if any(c in '=+×÷√/<>≤≥' for i in text for c in i[0]) or any(i[2] for i in text):
                    doubt(row, 'an equation in the middle of the column: write it in LaTeX')
            if now['items'][-1]:
                join(now['items'][-1], text, book, lambda why, row=row: doubt(row, why))
            else:
                now['items'][-1] = listed(text)
            goes_on = part[-1] == len(row['letters']) - 1
            if not goes_on:
                cut(row, part[-1] + 1, doubt)
        prev = row
    for p in out:
        p['paras'] = [markdown(items) for items in p.pop('items')]
        p['paras'] = [t for t in p['paras'] if t]
    return [p for p in out if p['paras']]


def cut(row, k, doubt):
    """Report a passage that begins or ends inside a word, where the colour is most likely misread."""
    a, b = row['letters'][k - 1], row['letters'][k]
    if any(k in w and k != w[0] for w in row['words']) and (a['text'] or '').isalnum() and (b['text'] or '').isalnum() \
            and not a.get('note') and not b.get('note'):
        word = next(w for w in row['words'] if k in w)
        doubt(row, 'the highlight begins or ends inside the word {!r}'.format(''.join(row['letters'][i]['text'] or '' for i in word)))


def listed(items):
    """Write a bullet as Markdown's."""
    if len(items) > 1 and items[0][0] in '•■▪●' and items[1][0] == ' ':
        return [['- ', '', 0]] + items[2:]
    return items


def join(items, more, book, doubt):
    """Add the next line to a paragraph, and settle a hyphen between the two."""
    if not more:
        return
    if len(items[-1][0]) > 1 and items[-1][0].endswith('-'):  # a word that Vision read in one piece
        items[-1:] = [[items[-1][0][:-1], *items[-1][1:]], ['-', None, 0]]
    if items[-1][0] == '-':
        before = re.search(r"[^\W\d_][^\W\d_’']*$", ''.join(i[0] for i in items[:-1]))
        behind = re.match(r"[^\W\d_]+", ''.join(i[0] for i in more))
        if before and behind:
            chain = ''.join(i[0] for i in items[:-1])[:before.start()].endswith('-') or \
                ''.join(i[0] for i in more)[behind.end():].startswith('-')
            goes, certain = book.joins(before[0], behind[0], chain)
            if not certain:
                doubt(f"the hyphen at a line's end: {before[0]}-{behind[0]} is written "
                      f"{before[0] + behind[0] if goes else before[0] + '-' + behind[0]}")
            if goes:
                items.pop()
    elif not (items[-1][0] and items[-1][0][-1] in ENDS or more[0][3:]
              or more[0][0] in '–—' and items[-1][0][-1:] not in ('.', '?', '!', '’', '”')):  # a motto's author stands apart
        items.append([' ', None, 0])
    items += more


def small_capitals(cols, groups, keep):
    """Write a word in small capitals with small letters where the page shows that they stand for them: behind a capital of
    full height, or in the line that opens a chapter with a large one. Elsewhere they are an abbreviation's own."""
    tall = Counter()
    for g in groups:
        if g['text'] in list('ABDEFHKLMNPRT'):
            tall[g['box'][1]] += g['count']
    full = tall.most_common(1)[0][0] if tall else 0
    for c in cols:
        for row in c['rows']:
            opens = any(t.get('drop') for t in row['letters'])
            for t in row['letters']:
                t['raw'] = t['text']
            low = []  # the parts of a word that are written with small letters
            for word in row['words']:
                for part in letters_of(word, row['letters']):
                    # a small capital can have the shape of a small letter, such as W, so its height tells and not its name
                    high = [row['base'] - t['box'][1] for t in part]  # a J or a Q can go below the line
                    capital = [t['text'].isupper() or t['text'] in 'cosuvwxz' for t in part]
                    if not all(capital) or not any(t['text'].isupper() for t in part[1:] or part):
                        continue
                    if len(part) > 1 and max(high[1:]) < 0.9 * high[0] or (opens or low) and max(high) < 0.9 * full:
                        low += part[high[0] >= 0.9 * full:]
                        if keep:  # a small S, V or W has the shape of a small letter
                            for t in part:
                                t['text'] = t['text'].upper()
            for t in [] if keep else low:
                t['text'] = t['text'].lower()


def letters_of(word, letters):
    out = [[]]
    for k in word:
        if (letters[k]['text'] or '').isalpha():
            out[-1].append(letters[k])
        elif out[-1]:
            out.append([])
    return [p for p in out if p]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--keep-capitals', action='store_true', help='write a word in small capitals with capitals')
    o = ap.parse_args()
    outside_git('.')
    if not os.path.exists('shots.json'):
        sys.exit('no shots.json here: run shot_strips.py probe and cut first, from the run directory')
    cfg = json.load(open('shots.json', encoding='utf-8'))
    px = lambda n: max(1, round(n * cfg['scale']))  # noqa: E731
    checks = []

    def doubt(row, why):
        checks.append((row['column'], row['base'], why))
    cols = columns(cfg)
    groups = learn(cols, px)
    for c in cols:
        for row in c['rows']:
            for n in row.pop('notes', []):
                text = note_text(n)
                x0, y0, x1, y1 = n['box']
                at = sum(t['box'][0] + t['box'][2] / 2 < x0 for t in row['letters'])
                if text is None:
                    checks.append((c['name'], row['base'], f'a note number at {x0} across cannot be read, and is written as [?]'))
                row['letters'].insert(at, {'box': (x0, y0, x1 - x0, y1 - y0), 'group': None, 'sure': True, 'note': True,
                                           'text': text or '[?]'})
                gaps = row['gaps']
                gaps[max(0, at - 1):at] = [None, None] if at else [None]
                del gaps[len(row['letters']) - 1:]
            row['room'] = [b['box'][0] - a['box'][0] - a['box'][2] for a, b in zip(row['letters'], row['letters'][1:])]
            row['x0'], last = row['letters'][0]['box'][0], row['letters'][-1]['box']
            row['x1'] = last[0] + last[2]
    usual = bearings([r for c in cols for r in c['rows']], px)
    for c in cols:
        for row in c['rows']:
            spaced(row, *usual, px)
    looks(cols, groups, px)
    quotes_and_dashes(cols, groups, px)
    sides, straight, pitch = layout(cols, px)
    for c in cols:
        checks += [(c['name'], y, why) for y, why in drop_capitals(c, px)]
    small_capitals(cols, groups, o.keep_capitals)
    rows = prepare(cols, sides, pitch, px)
    for c in cols:  # colour with no letter on it means a line that was not read
        for a, b in blocks(c['height']):
            seen = [(r['base'] - px(42), r['base'] + px(18)) for r in c['rows'] if not r.get('image')]
            seen += [(box[1] - px(12), box[3] + px(12)) for _, box in c['images']]
            bare = [y for y in range(a, b) if not any(s <= y <= e for s, e in seen)]
            if len(bare) >= px(20):
                checks.append((c['name'], bare[0], f'the highlight at {bare[0]} to {bare[-1]} down holds no line that could be read'))
    indents = sum(r.get('opens', False) for r in rows) > 0.02 * len(rows)
    found = passages(rows, Book(rows), sides, straight, indents, pitch, px, doubt)
    if not found:
        sys.exit('no highlighted text found: check the colours in shots.json')
    checks = settle(found, checks)
    for row in rows:
        if row.get('image') and any(f"(images/{row['image']}.png)" in t for p in found for t in p['paras']):
            os.makedirs('images', exist_ok=True)
            shutil.copyfile(f"crops/{row['image']}.png", f"images/{row['image']}.png")
    for p in found:
        del p['columns']
    write_text('passages.json', json.dumps({'passages': found}, ensure_ascii=False, indent=1) + '\n')
    checks = sorted(set(checks))
    for name, y, why in checks:
        print(f'CHECK {name} at {y} down: {why}')
    lit = [r for r in rows if r['lit'] and r['letters']]
    print(f"{len(found)} passages, {sum(len(p['paras']) for p in found)} paragraphs and {len(lit)} lines from {len(cols)} columns. "
          f"The shapes corrected Vision in {sum(r['unlike'] for r in lit)} lines. {len(checks)} to check. Wrote passages.json")
    return 1 if checks else 0


def blocks(ys):
    out = []
    for y in ys:
        if out and y - out[-1][1] <= 2:
            out[-1][1] = y + 1
        else:
            out.append([y, y + 1])
    return out


def settle(found, checks):
    """Apply fixes.json. Return the checks that are left: one that a fix's own text covers was looked at."""
    if not os.path.exists('fixes.json'):
        return checks
    done = []
    for fix in json.load(open('fixes.json', encoding='utf-8')):
        at, old, new = fix['at'], fix['from'], fix['to']
        places = [(p, k) for p in found if at in p['columns'] for k, t in enumerate(p['paras']) for _ in range(t.count(old))]
        if len(places) != 1:
            checks.append((at, 0, f'fixes.json: {old!r} stands {len(places)} times in the passages of this column'))
            continue
        p, k = places[0]
        p['paras'][k] = p['paras'][k].replace(old, new)
        done.append((at, old))
    return [c for c in checks if not any(c[0] == at and shown(c[2], old) for at, old in done)]


def shown(why, old):
    """Return whether a fix's text holds the words that a check quotes."""
    quoted = re.search(r"'(.+)'|written (\S+)$", why)
    return bool(quoted) and (quoted[1] or quoted[2]) in old


if __name__ == '__main__':
    sys.exit(main())
