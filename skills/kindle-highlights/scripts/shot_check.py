#!/usr/bin/env python3
"""Compare the transcriptions of the strips with two sources the transcribing agents did not see.

Run from the RUN DIRECTORY, after shot_blocks.py report:

    python3 shot_check.py words   # against the text the notebook exported -> check-words.txt, check-letters.txt
    python3 shot_check.py code    # against Apple Vision's reading of each listing -> check-code.txt

words needs aligned.json from align_extents.py. It compares word by word outside the maths, and then letter by letter
with the maths included, where each LaTeX command becomes the letter it draws. Both are lists for a person or an agent to
read, because the notebook flattens maths, drops the text of images and gives a table's cells in another order. Capitals are
ignored, because the notebook gives a heading in small letters where the page has capitals.

code needs macOS, `swiftc` and Pillow. It reads each crop of a listing again at twice its size and lists every difference.
Most are Vision's own mistakes, such as a bracket read as a letter. A line that starts CASE is a letter and its look-alike,
such as i for j, or a capital for a small letter, which a comparison that forgives look-alikes would hide. A reading by
Vision has no indentation, so the script also parses each Python listing and names those that do not parse. For Python 2
that needs the fissix package. Vision's readings are kept in code-ocr.json, and a crop is read again when it changes.
"""
import argparse
import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import warnings
from concurrent.futures import ThreadPoolExecutor

try:
    from PIL import Image
except ImportError:  # only a listing that Vision has not read yet needs it
    Image = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from safe_output import write_text  # noqa: E402
from shot_blocks import highlights, index, known, locate, norm, stream, transcriptions, parse  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors='backslashreplace')  # a character the terminal lacks prints as an escape

CUT = re.compile(r'# \[cut off.*')  # how a transcription marks a line that the e-book itself cuts short
QUOTES = {'—': '-', '–': '-', '−': '-', '’': "'", '‘': "'", '′': "'", '´': "'", '`': "'", '“': '"', '”': '"'}
ALIKE = {**QUOTES, 'l': '1', 'i': '1', '|': '1', 'j': '1', 'o': '0', '×': 'x', ',': '.', ';': ':', '"': "'", '#': '', '_': ''}
TWINS = set('ijO0oSsCcWwXxZzVvPpKkUu')  # letters Vision tells apart by size or a dot alone


def compare(a, b):
    """Yield (what a holds, what b holds, the place in a, the place in b) for each difference."""
    for op, p, q, r, s in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != 'equal':
            yield a[p:q], b[r:s], p, r


def words(text):
    text = re.sub(r'\$(\w)\$(?=(?:st|nd|rd|th)\b)', r'\1', text)  # the nth of the notebook
    text = re.sub(r'<sup>.*?</sup>|</?sup>|\\\$', ' ', text)
    text = re.sub(r'\$[^$]*\$|[`*|#]|---', ' ', text)
    return re.findall(r'[^\W\d_]{2,}|\d+', text.lower())  # a heading in capitals is in small letters in the notebook


def passage(blocks, at, start, letters):
    """Return the transcription from a place in its letters on, for about as many letters."""
    end = min(start + letters, len(at) - 1)
    (b0, i0), (b1, i1) = at[start], at[end]
    parts = [b['text'] for b in blocks[b0:b1 + 1] if not b['id']]
    if b0 == b1:
        return parts[0][i0:i1 + 1]
    return '\n'.join([parts[0][i0:], *parts[1:-1], parts[-1][:i1 + 1]])


def check_words():
    blocks, hs = stream(), highlights()
    marks, at = index(blocks)
    where = locate(blocks, marks, at)
    by_word, by_letter, same, total = [], [], 0, 0
    for k, h in enumerate(hs):
        if where.get(k) is None:
            continue
        name = f"location {h['loc']}, strip {blocks[at[where[k]][0]]['strip']}"
        letters = norm(known(h))[0]
        room = int(len(letters) * 1.6) + 300  # the transcription also holds the maths that the notebook left out
        mine, theirs = words(known(h)), words(passage(blocks, at, where[k], room))
        total, missed = total + len(mine), 0
        for x, y, i, j in compare(mine, theirs):
            missed += len(x)
            end = j + len(y) == len(theirs) and i + len(x) == len(mine)
            seen = x if end else x + y  # at the end, y is the text after the highlight
            if any(len(w) > 2 and w.isalpha() for w in seen) or (not end and any(w.isdigit() for w in y)):
                by_word.append(f"{name}: notebook {' '.join(x[:14])!r}, transcription {' '.join(y[:14])!r}, "
                               f"after {' '.join(theirs[max(0, j - 4):j])!r}")
        same += len(mine) - missed
        after = marks[where[k]:where[k] + room]
        for x, y, i, j in compare(letters, after):
            if not x and (j == 0 or j + len(y) == len(after) or len(y) > 25):
                continue  # an image's text, which the notebook never has
            by_letter.append(f'{name}: notebook {x[:40]!r}, transcription {y[:40]!r}, after {letters[max(0, i - 12):i]!r}')
    lost = [h['loc'] for k, h in enumerate(hs) if where.get(k, 0) is None]
    write_text('check-words.txt', ''.join(line + '\n' for line in by_word))
    write_text('check-letters.txt', ''.join(line + '\n' for line in by_letter))
    print(f'{same:,} of the {total:,} notebook words that could be compared are in the transcription, in order')
    print(f'{len(by_word)} differences in words -> check-words.txt')
    print(f'{len(by_letter)} differences in letters, maths included -> check-letters.txt')
    if lost:
        print(f'not compared, because the opening was not found in the transcription: locations {lost}')
    if not total:
        sys.exit('nothing was compared: are aligned.json and the transcriptions of the same book?')


def fold(text):
    """Return a listing without the marks Vision often drops or misreads: spaces, case, and letters that look alike."""
    text = re.sub(r'#?[-—–_]{3,}', '', CUT.sub('', text))
    text = re.sub(r'#-*(?=\n|$)|\s+', '', text).lower().replace('ﬁ', 'fi')
    return ''.join(ALIKE.get(c, c) for c in text)


def plain(text):
    return ''.join(QUOTES.get(c, c) for c in re.sub(r'\s+', '', CUT.sub('', text)))


def read_listing(job):
    """Return Vision's reading of one crop. A wide white margin and twice the size keep it from dropping short lines."""
    program, ident = job
    im = Image.open(f'crops/{ident}.png').convert('L')
    big = Image.new('L', (im.width + 120, im.height + 120), 255)
    big.paste(im, (60, 60))
    path = f'bin/{ident}.png'
    big.resize((big.width * 2, big.height * 2), Image.LANCZOS).save(path)
    try:
        return subprocess.run([program, path], stdout=subprocess.PIPE, check=True, encoding='utf-8').stdout
    finally:
        os.remove(path)


def readings(ids):
    """Return {id: Vision's text for it}, reading only the crops that code-ocr.json does not hold."""
    kept = json.load(open('code-ocr.json', encoding='utf-8')) if os.path.exists('code-ocr.json') else {}
    made = {i: hashlib.sha256(open(f'crops/{i}.png', 'rb').read()).hexdigest()[:16] for i in ids}
    todo = [i for i in ids if kept.get(i, {}).get('crop') != made[i]]
    if todo:
        if Image is None:
            sys.exit('Pillow is missing: install it, such as in a virtual environment in the run directory')
        from cutter import ensure_bin  # it compiles on import, so only a run that reads something pays for that
        program = ensure_bin('ocr')
        with ThreadPoolExecutor(4) as pool:
            for i, text in zip(todo, pool.map(read_listing, [(program, i) for i in todo])):
                kept[i] = {'crop': made[i], 'text': text}
        write_text('code-ocr.json', json.dumps(kept, indent=0, ensure_ascii=False) + '\n')
    rows = {i: [line.split('\t', 2)[2] for line in kept[i]['text'].split('\n') if line.count('\t') >= 2] for i in ids}
    return {i: '\n'.join(r for r in rows[i] if r.strip() not in ('#-', '#', '-')) for i in ids}


def parses(text):
    """Return None when a listing parses as Python 3 or Python 2, or the error."""
    text = CUT.sub('', text) + '\n'
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        try:
            ast.parse(text)
            return None
        except SyntaxError as e:
            error = f'line {e.lineno}: {e.msg}'
        try:
            from fissix import pygram, pytree
            from fissix.pgen2 import driver
        except ImportError:
            return error + ' (as Python 3, and fissix is not installed to try Python 2)'
        try:
            driver.Driver(pygram.python_grammar, convert=pytree.convert).parse_string(text)
            return None
        except Exception as e:  # fissix raises several kinds, and each means the listing did not parse
            return f'as Python 2: {e}'


def check_code():
    listings = {b['id']: b['text'] for name, body in transcriptions().items() for b in parse(body, name)[1]
                if b['kind'] == 'CODE' and b['id']}
    read, out = readings(list(listings)), []
    for i, text in listings.items():
        for x, y, _, j in compare(fold(read[i]), fold(text)):
            if re.search('[a-z0-9]', x + y) or not set(x + y) <= set("'.:-"):
                out.append(f'{i}: Vision {x[:60]!r}, transcription {y[:60]!r}, after {fold(text)[max(0, j - 18):j]!r}')
        own = plain(text)
        for x, y, _, j in compare(plain(read[i]), own):
            if len(x) == len(y) == 1 and x in TWINS and y in TWINS:
                out.append(f'CASE {i}: Vision {x!r}, transcription {y!r}, in {own[max(0, j - 14):j + 8]!r}')
    write_text('check-code.txt', ''.join(line + '\n' for line in out))
    twins = sum(line.startswith('CASE') for line in out)
    print(f'{len(listings)} listings compared: {len(out) - twins} differences and {twins} look-alikes -> check-code.txt')
    bad = 0
    for b in stream():
        if b['kind'] == 'CODE' and b.get('lang') in ('python', 'py'):
            error = parses(b['text'])
            if error:
                bad += 1
                print(f"CHECK the listing at {', '.join([b['id'] or b['strip'], *b.get('more', [])])} does not parse. {error}")
    print(f'{bad} Python listings do not parse')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=('words', 'code'))
    return check_words() if ap.parse_args().step == 'words' else check_code()


if __name__ == '__main__':
    sys.exit(main())
