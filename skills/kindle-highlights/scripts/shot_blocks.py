#!/usr/bin/env python3
"""Read the transcriptions of the strips that shot_strips.py cut, and turn them into one list of blocks.

Run from the RUN DIRECTORY:

    python3 shot_blocks.py batches [--agents 9]   # splits the strips into batches/batch0.txt and on, one per agent
    python3 shot_blocks.py report                 # checks the transcriptions and writes formulas.json

An agent reads the strips that batches/batch0.txt names and writes batches/batch0-1.md and on, in the form that
templates/strip-brief.md sets. report then says which strips and image ids have no transcription, which ids no strip
holds, which strips have far less text than their ink calls for, and which lines break the form. It exits 1 when it
finds any. Run it again after every correction, because shot_math.js reads formulas.json. shot_check.py, shot_split.py and
shot_notes.py read the transcriptions through this file too, so a correction goes in a batch file and they all see it.

A block is a paragraph, an equation, a code listing, a figure or a table. Each is a dict with these keys:

  kind    P, EQ, CODE, FIG or TABLE
  id      the image's id, or None for a block that is set as text
  text    the Markdown or LaTeX, or a figure's description
  strip   the strip it starts on
  lang    the language on a code fence
  more    ids of the images that continue a listing on later strips
  inside  ids of the equation images that sit in a sentence or in a table's cell
"""
import argparse
import glob
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

KINDS = ('P', 'EQ', 'CODE', 'FIG', 'TABLE')
CAPTION = ('####', '**SNIP', '**FIG', '**TAB', '**EXH')  # openings of a heading, a listing's title or a caption
INSIDE = re.compile(r'\[\[EQ (\w+)\]\] ?')
MATH = re.compile(r'(?<!\\)\$([^$]+)(?<!\\)\$')
SPAN = re.compile(r'(?<![\\`])(`+)(?!`).*?(?<!`)\1(?!`)')  # code inside a line, which closes only at as many backticks
ROW_SPAN = re.compile(SPAN.pattern.replace('.*?', r'(?:\\\||[^|])*?'))  # in a table's row, code ends with its cell
GREEK = dict(zip('alpha beta gamma delta epsilon varepsilon zeta eta theta lambda mu nu xi pi rho sigma tau phi varphi chi '
                 'psi omega Delta Sigma Omega Theta Lambda Phi Pi'.split(), 'αβγδεεζηθλμνξπρστφφχψωΔΣΩΘΛΦΠ'))
SAME = {'ϵ': 'ε', 'ϕ': 'φ', 'µ': 'μ', 'ﬁ': 'fi', 'ﬂ': 'fl'}


def load(name, step):
    if not os.path.exists(name):
        sys.exit(f'no {name} here: run {step} first, from the run directory')
    return json.load(open(name, encoding='utf-8'))


def outside_git(folder):
    """Stop where folder is inside a git repository, because the book's pages and text could be committed there."""
    try:
        r = subprocess.run(['git', '-C', folder, 'rev-parse', '--show-toplevel'], capture_output=True,
                           encoding='utf-8', env={**os.environ, 'LC_ALL': 'C'})
    except FileNotFoundError:  # no git, so no repository to leak into
        return
    if r.returncode == 0:
        sys.exit(f"{os.path.abspath(folder)} is inside a git repository, so the book's text could be committed. Use a folder "
                 'outside it.')
    if 'not a git repository' not in r.stderr:
        sys.exit(f'git cannot say whether {os.path.abspath(folder)} is inside a repository: {r.stderr.strip()}')


def strip_table():
    return load('strips.json', 'shot_strips.py cut')


def highlights():
    return load('aligned.json', 'align_extents.py')['highlights']


def transcriptions():
    """Return {strip name: its transcription} over every batches/*.md."""
    out = {}
    for path in sorted(glob.glob('batches/*.md')):
        parts = re.split(r'(?m)^<<(\d{4,}[A-Z])>>[ \t]*\n?', open(path, encoding='utf-8').read())
        if parts[0].strip():
            sys.exit(f'{path} holds text before its first <<strip>> line: {parts[0].strip()[:60]!r}')
        for name, body in zip(parts[1::2], parts[2::2]):
            if name in out:
                sys.exit(f'strip {name} is transcribed twice, the second time in {path}')
            out[name] = body
    if not out:
        sys.exit('no transcription in batches/*.md')
    return out


def parse(body, where):
    """Return (whether the strip continues the one before it, its blocks). A form it cannot read stops the script."""
    def need(i, what):
        if i >= len(lines):
            sys.exit(f'strip {where}: {what}')
        return i
    body = body.strip('\n')
    joined = body.startswith('<cont>')
    lines, out, i = (body[6:] if joined else body).split('\n'), [], 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        mark = re.match(r'\[\[(EQ|CODE|FIG|TABLE) (\w+)\]\]\s*$', lines[i].strip())
        kind, ident = mark.groups() if mark else (None, None)
        if mark:
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            need(i, f'[[{kind} {ident}]] has nothing after it')
        s = lines[i].strip()
        block = {'id': ident, 'strip': where}
        fence = re.match(r'(`{3,})\s*(\w*)', s)
        if fence:
            j = i + 1
            while lines[need(j, 'a code fence never closes')].strip() != fence[1]:
                j += 1
            block.update(kind='CODE', text='\n'.join(lines[i + 1:j]), lang=fence[2])
        elif s.startswith('$$') and len(s) > 4 and s.endswith('$$'):
            j = i
            block.update(kind='EQ', text=s[2:-2].strip())
        elif s.startswith('$$'):
            j = i + 1
            while not lines[need(j, 'an equation never closes')].strip().endswith('$$'):
                j += 1
            block.update(kind='EQ', text='\n'.join([s[2:], *lines[i + 1:j], lines[j].strip()[:-2]]).strip('\n'))
        elif s.startswith('|'):
            j = i
            while j + 1 < len(lines) and lines[j + 1].strip().startswith('|'):
                j += 1
            block.update(kind='TABLE', text='\n'.join(line.strip() for line in lines[i:j + 1]))
        else:
            j = i
            if kind == 'FIG' and not s.startswith('alt:'):  # or the next sentence of the book would become the description
                sys.exit(f'strip {where}: [[FIG {ident}]] needs a line that starts alt: after it, and has {s[:60]!r}')
            block.update(kind='FIG' if kind == 'FIG' else 'P', text=s[4:].strip() if kind == 'FIG' else s)
        if ident and not block['text'].strip():
            sys.exit(f'strip {where}: [[{kind} {ident}]] is followed by an empty block')
        if not kind and block['kind'] in ('P', 'TABLE'):
            bare = re.search(r'\[\[EQ (\w+)\]\](?!\s*\$\s*[^$\s])', block['text'])
            if bare:
                sys.exit(f'strip {where}: [[EQ {bare[1]}]] in a sentence or a cell needs its maths right after it')
            block['inside'] = INSIDE.findall(block['text'])
            block['text'] = INSIDE.sub('', block['text'])
        if kind and kind != block['kind']:
            sys.exit(f"strip {where}: [[{kind} {ident}]] is followed by a block of kind {block['kind']}: {s[:60]!r}")
        out.append(block)
        i = j + 1
    return joined, out


def glue(before, after, vocabulary):
    """Join a paragraph's two halves. The hyphen of a word split between them goes only where the book has the whole word
    elsewhere, because "time-" and "bars" may be a compound. report prints each such word for a person to check."""
    head, tail = re.search(r'([^\W\d_]+)-$', before), re.match(r'[^\W\d_]+', after)
    if not head or not tail:
        return before + ('' if re.search(r'\w-$', before) else ' ') + after, None
    whole = (head[1] + tail[0]).lower() in vocabulary
    word = head[1] + ('' if whole else '-') + tail[0]
    return before[:head.start()] + word + after[tail.end():], word


def stream(partial=False, split_words=None):
    """Return every block in reading order, with each paragraph, listing and table that runs over a strip joined up. The
    words that a strip's end had split are added to the list split_words, where the caller gives one."""
    text, out = transcriptions(), []
    vocabulary = set(re.findall(r'[^\W\d_]+', ' '.join(text.values()).lower()))
    names = [s['name'] for s in strip_table()]
    missing, extra = [n for n in names if n not in text], sorted(set(text) - set(names))
    if extra or (missing and not partial):
        sys.exit(f'strips with no transcription: {missing}\ntranscriptions of strips that strips.json lacks: {extra}')
    for name in names:
        if name not in text:
            continue
        joined, blocks = parse(text[name], name)
        for k, b in enumerate(blocks):
            last = out[-1] if out else None
            if k == 0 and joined and last and last['kind'] == b['kind']:
                if b['kind'] == 'P' and not b['text'].startswith(('####', '- ')):
                    last['inside'] += b['inside']
                    last['text'], word = glue(last['text'], b['text'], vocabulary)
                    if word and split_words is not None:
                        split_words.append(f'{word!r} on strip {name}')
                    continue
                if b['kind'] == 'CODE':
                    last['text'] += '\n' + b['text']
                    last.setdefault('more', []).append(b['id'])
                    continue
            if k == 0 and last and last['kind'] == b['kind'] == 'TABLE' and not last['id'] and not b['id']:
                # a table that runs over a strip gets a delimiter row on each, and may repeat its heading: only the first belongs
                rows = [r for r in b['text'].split('\n') if not re.fullmatch(r'[|\s:-]+', r)]
                rows = rows[rows[0] == last['text'].split('\n')[0]:]
                last['text'] += '\n' + '\n'.join(rows)
                last['inside'] += b['inside']
                continue
            out.append(b)
    wrong = [] if partial else gaps(text, out)
    if wrong:
        sys.exit('\n'.join(['correct the batch files, and run shot_blocks.py report until these are gone:', *wrong]))
    return out


def gaps(text, blocks):
    """Return what the transcriptions lack or repeat: strips with nothing under their header, and image ids."""
    table, bad = strip_table(), []
    empty = [s['name'] for s in table if s['name'] in text and not text[s['name']].replace('<cont>', '').strip()
             and (s.get('ink', 1) or s['crops'])]  # a highlight that covers only a blank gives a strip with neither
    if empty:
        bad.append(f'strips with a header line and nothing under it: {empty}')
    ids = [i for b in blocks for i in [b['id'], *b.get('more', []), *b.get('inside', [])] if i]
    made = {i for s in table if s['name'] in text for i, _ in s['crops']}
    bad += [f'{i} is transcribed {ids.count(i)} times' for i in sorted(set(ids)) if ids.count(i) > 1]
    if made - set(ids):
        bad.append(f'image ids with no transcription: {sorted(made - set(ids))}')
    if set(ids) - made:
        bad.append(f'ids that no strip holds: {sorted(set(ids) - made)}')
    return bad


def digest(blocks, hs):
    """Name all that a split is made from, so one made from older transcriptions, extents or starts is not used."""
    hand = open('starts.json', encoding='utf-8').read() if os.path.exists('starts.json') else ''
    known_by = [[h['start'], h['extent'], h['text']] for h in hs]
    return hashlib.sha256(json.dumps([blocks, known_by, hand], sort_keys=True).encode()).hexdigest()[:16]


def sources():
    """Name all that the text of the notes is written from."""
    paths = sorted(glob.glob('batches/*.md')) + ['aligned.json', 'marks-found.json', 'marks.json', 'ranges.json', 'starts.json']
    return hashlib.sha256(b'\0'.join(open(p, 'rb').read() if os.path.exists(p) else b'' for p in paths)).hexdigest()


def write_formulas(name, found, notes=None):
    """Write formulas with the hash of the files they come from, the batch files and the finished notes, if any. shot_math.js
    compares both, so it never checks older ones."""
    source = hashlib.sha256(b''.join(open(p, 'rb').read() for p in sorted(glob.glob('batches/*.md')))).hexdigest()
    made = notes and [os.path.relpath(notes), hashlib.sha256(open(notes, 'rb').read()).hexdigest()]
    write_text(name, json.dumps({'batches': source, 'sources': notes and sources(), 'notes': made, 'formulas': found},
                                indent=0, ensure_ascii=False) + '\n')


def norm(s):
    """Return (the letters and digits of s in lower case, the place of each in s). LaTeX commands go, apart from Greek
    letters and named functions, so text the notebook exported can be found in the transcription."""
    out, at, i = [], [], 0
    while i < len(s):
        step, word = 1, ''
        if s[i] == '\\':
            m = re.match(r'\\([A-Za-z]+)', s[i:])
            step = len(m[0]) if m else 2
            name = m[1] if m else ''
            word = GREEK.get(name) or (name if name in ('max', 'min', 'log', 'exp', 'sup', 'arg') else '')
        elif s[i] == '<' and (m := re.match(r'</?sup>', s[i:])):
            step = len(m[0])
        elif s[i].isalnum():
            word = SAME.get(s[i], s[i])
        for c in word.lower():
            out.append(c)
            at.append(i)
        i += step
    return ''.join(out), at


def index(blocks):
    """Return (the letters and digits of every block set as text, the (block, place) each one came from). An image has no
    text in the notebook export, so a block with an id is left out."""
    text, at = [], []
    for k, b in enumerate(blocks):
        if not b['id']:
            t, places = norm(b['text'])
            text.append(t)
            at += [(k, i) for i in places]
    return ''.join(text), at


def known(h):
    """Return the text the notebook exported for a highlight, without the mark that shows where it was cut."""
    return (h['text'] or '').rstrip('…')


def locate(blocks, marks, at):
    """Return {highlight index: its place in marks, or None} for each highlight whose opening the notebook exported.
    marks and at are what index(blocks) returns.

    A highlight nearly always starts where a block starts, so the openings that only one block has are placed first. Any
    that would break the book's order is dropped. Each opening still missing is looked for between its neighbours."""
    first, hs = {}, highlights()
    for i, (k, _) in enumerate(at):
        first.setdefault(k, i)
    letters = {k: t for k, h in enumerate(hs) for t in [norm(known(h))[0]] if t}
    opens = {}
    for i in first.values():
        for skip in range(4):  # a printed list marker, which the notebook leaves out, is up to three letters
            opens.setdefault(marks[i + skip:i + skip + 40], set()).add(i + skip)
    alone = []
    for k, t in letters.items():
        hits = opens.get(t[:40], ()) if len(t) >= 40 else [i for i in first.values() if marks.startswith(t, i)]
        if len(hits) == 1 and len(t) >= 12:
            alone.append((k, *hits))
    out = {**dict.fromkeys(letters), **dict(rising(alone))}
    for k, t in letters.items():
        if out[k] is None:
            low = max((out[j] + max(3, int(0.6 * len(letters[j]))) for j in letters if j < k and out[j] is not None), default=0)
            high = min((out[j] for j in letters if j > k and out[j] is not None), default=len(marks))
            out[k] = nearest(marks, t, low, high)
    return out


def rising(pairs):
    """Return the longest run of (highlight, place) pairs whose places rise, so one wrong match cannot shut out the rest."""
    best = []  # for each pair, the longest rising run that ends on it
    for k, p in pairs:
        before = max((run for run in best if run[-1][1] < p), key=len, default=[])
        best.append([*before, (k, p)])
    return max(best, key=len, default=[])


def nearest(marks, t, low, high):
    """Return where t starts in marks[low:high], or None. The 16-letter pieces of its opening vote for the start they
    imply, and then the opening letters fix the exact place. The first few may differ, such as a numeral read as another."""
    votes = {}  # {the start implied, to within 40 letters: each exact start implied, earliest letters first}
    for o in range(max(1, min(len(t) - 15, 300))):
        for m in re.finditer(t[o:o + 16], marks[low:high]):
            votes.setdefault((m.start() - o) // 40, []).append(low + m.start() - o)
    if not votes:
        return None
    rough = max(votes.values(), key=len)[0]
    for skip in range(4):
        for size in (30, 24, 18, 14, 11, 9):
            hits = [m.start() for m in re.finditer(t[skip:skip + size], marks[low:min(high, rough + 900)])]
            if hits and len(t) >= skip + size:
                return low + min(hits, key=lambda q: abs(low + q - rough)) - skip
    return rough if len(max(votes.values(), key=len)) >= 20 else None


def formulas(blocks):
    """Return [{id, strip, display, tex}] for every formula, and the text of each block whose dollar signs do not pair."""
    out, odd = [], []
    for b in blocks:
        if b['kind'] == 'EQ':
            out.append({'id': b['id'], 'strip': b['strip'], 'display': True, 'tex': b['text']})
        elif b['kind'] != 'CODE':
            t = (ROW_SPAN if b['kind'] == 'TABLE' else SPAN).sub('', b['text']).replace(r'\$', '')
            if t.count('$') % 2:
                odd.append(f"{b['strip']}: {b['text'][:90]!r}")
            out += [{'id': None, 'strip': b['strip'], 'display': False, 'tex': m[1]} for m in MATH.finditer(t)]
    return out, odd


def size(text):
    """Return how many signs a text draws, taking each LaTeX command as one."""
    return len(re.sub(r'\s', '', re.sub(r'\\[A-Za-z]+', 'x', text)))


def thin(table, text):
    """Return the strips whose transcription is short for the ink on them. A letter takes much the same ink everywhere: on
    the first book, no strip had under 0.88 of the usual number of letters for its ink."""
    rates = {}
    for s in table:
        if s['name'] in text and s.get('ink'):
            own = '\n'.join(b['text'] for b in parse(text[s['name']], s['name'])[1] if not b['id'])
            bold = ''.join(a or b for a, b in re.findall(r'(?m)^#### (.*)$|\*\*(.+?)\*\*', own))
            letters = size(own) + round(0.6 * size(bold))  # a bold letter takes about 1.6 times the ink
            rates[s['name']] = letters / s['ink'], letters
    if len(rates) < 5:
        return None
    usual = statistics.median(r for r, _ in rates.values())
    return [f'{name} has {n} letters, and its ink calls for about {n * usual / r if r else 0:.0f}' if n else f'{name} has no text'
            for name, (r, n) in rates.items() if r < 0.9 * usual and (not n or n * usual / r - n > 25)]


def batches(agents):
    if glob.glob('batches/*.md'):
        sys.exit('batches/ already holds transcriptions: move them away before splitting the strips again')
    table = strip_table()
    os.makedirs('batches', exist_ok=True)
    for old in glob.glob('batches/batch*.txt'):
        os.remove(old)
    area = [s['size'][0] * s['size'][1] for s in table]
    groups, done, total = {}, 0, sum(area)
    for s, a in zip(table, area):  # strips stay in order, so a paragraph that runs over two is mostly read by one agent
        groups.setdefault(min(agents - 1, int((done + a / 2) * agents / total)), []).append(s)
        done += a
    for k, group in enumerate(groups.values()):
        write_text(f'batches/batch{k}.txt', '\n'.join(s['name'] for s in group) + '\n')
        print(f"batches/batch{k}.txt: {len(group)} strips, {group[0]['name']} to {group[-1]['name']}, "
              f"{sum(len(s['crops']) for s in group)} images, about "
              f"{sum(s['size'][0] * s['size'][1] for s in group) / 750 / 1000:.0f}k tokens of images")


def report():
    text, table, bad = transcriptions(), strip_table(), []
    missing = [s['name'] for s in table if s['name'] not in text]
    if missing:
        bad.append(f'{len(missing)} strips have no transcription: {missing}')
    short = thin(table, {n: t for n, t in text.items() if t.replace('<cont>', '').strip()})
    if short is None:
        print('fewer than five strips, so none was checked for text that is short for its ink')
    bad += [f'strip {t}: compare it with its image' for t in short or []]
    split_words = []
    blocks = stream(partial=True, split_words=split_words)
    bad += gaps(text, blocks)
    found, odd = formulas(blocks)
    bad += [f'a dollar sign with no partner in {t}' for t in odd]
    bad += [f"{b['strip']}: a backtick in a table pairs with one past a |: write \\| for a bar inside code, and \\` for a "
            f'backtick that is no code: {line[:90]!r}' for b in blocks if b['kind'] == 'TABLE' for line in b['text'].split('\n')
            if SPAN.sub('', line) != ROW_SPAN.sub('', line)]
    unread = [b['strip'] for b in blocks if '[?]' in b['text']]
    if unread:
        bad.append(f'text marked unreadable, [?], on strips {unread}')
    write_formulas('formulas.json', found)
    print(', '.join(f"{sum(b['kind'] == k for b in blocks)} {k}" for k in KINDS), 'blocks')
    print(f"wrote formulas.json: {len(found)} formulas, {sum(f['display'] for f in found)} of them display equations")
    if split_words:
        print(f"words joined over a strip's end, so check each hyphen: {', '.join(split_words)}")
    for line in bad:
        print('CHECK', line)
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=('batches', 'report'))
    ap.add_argument('--agents', type=int, default=9, help='batches: how many agents will share the strips')
    o = ap.parse_args()
    if o.step == 'batches':
        if o.agents < 1:
            sys.exit('--agents needs 1 or more')
        return batches(o.agents)
    return report()


if __name__ == '__main__':
    sys.exit(main())
