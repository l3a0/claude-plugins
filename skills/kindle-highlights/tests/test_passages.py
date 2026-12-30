#!/usr/bin/env python3
"""Check the scripts that match page captures with a notebook export: passages.py, passage_find.py, passage_split.py,
passage_pair.py and passage_notes.py.

Every text and every database is made up here, so no book text enters the repository.

    python3 skills/kindle-highlights/tests/test_passages.py

Prints one line per check and exits non-zero when any fails.
"""
import json
import pathlib
import random
import sqlite3
import subprocess
import sys
import tempfile

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / 'scripts'
ASIN = 'B000TEST07'
failed = []


def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else f'  [{str(detail)[:900]}]'))
    if not ok:
        failed.append(name)


def run(d, script, *args):
    """Run one script in the run directory d and return it, with what it printed on both streams as .out."""
    r = subprocess.run([sys.executable, '-I', str(SCRIPTS / script), *map(str, args)], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8')
    r.out = r.stdout
    return r


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')


def get(path):
    return json.loads(path.read_text(encoding='utf-8'))


def row(location, text, truncated=False, hidden=False, note=None, color='Yellow'):
    return {'location': str(location), 'color': color, 'text': text, 'note': note, 'truncated': truncated, 'hidden': hidden}


def export(rows, **more):
    return {'asin': ASIN, 'title': 'A Made-Up Book', 'author': 'Nobody Real',
            'header_count': {'highlights': len(rows), 'notes': 0}, 'highlights': rows, **more}


def split(d, passages, rows):
    """Split passages, each a list of paragraphs, by export rows. Return (the run, the sections' paragraphs or None)."""
    (d / 'sections.json').unlink(missing_ok=True)
    put(d / 'passages.json', {'passages': [{'paras': p} for p in passages]})
    put(d / 'export.json', export(rows))
    r = run(d, 'passage_split.py', 'export', 'export.json')
    return r, [s['paras'] for s in get(d / 'sections.json')['sections']] if (d / 'sections.json').exists() else None


ONE = 'The heron waits by the mill pond until the miller has gone home for supper.'
TWO = 'A lantern hung there once, and nobody has replaced it since the flood.'
THREE = 'Seven boats left the harbour that spring, each with a different flag.'
FOUR = 'Their captains had agreed on nothing except the hour of departure.'


def test_export_form(d):
    put(d / 'export.json', export([row('153', ONE), row('1,211', TWO, note='Why there?'), row('1,300', None, hidden=True)]))
    r = run(d, 'passages.py', 'export.json')
    out = d / 'pages' / f'{ASIN}_highlights.json'
    got = get(out) if out.exists() else {}
    check('an export becomes a scrape with whole-number locations and lower-case colours',
          r.returncode == 0 and [(h['loc'], h['color'], h['note']) for h in got['highlights']]
          == [(153, 'yellow', ''), (1211, 'yellow', 'Why there?'), (1300, 'yellow', '')]
          and got['book'] == {'asin': ASIN, 'title': 'A Made-Up Book', 'author': 'Nobody Real'}, r.out)
    check('an earlier scrape is not overwritten', run(d, 'passages.py', 'export.json').returncode == 1)
    put(d / 'export.json', export([row('page 15', ONE)]))
    r = run(d, 'passages.py', 'export.json')
    check('an export with page numbers does not become a scrape', r.returncode == 1 and 'page numbers' in r.out, r.out)
    put(d / 'export.json', export([row(1, ONE)], asin='../../x'))
    r = run(d, 'passages.py', 'export.json')
    check('an ASIN that is not one never names a file', r.returncode == 1 and 'names no ASIN' in r.out, r.out)

    lacks = row(1, ONE)
    del lacks['truncated']
    for name, rows, want in [
            ('a row with no truncated flag', [lacks], '"truncated" as true or false'),
            ('a hidden row with text', [row(1, ONE, hidden=True)], 'marked hidden and has text'),
            ('a row with no text that is not hidden', [row(1, '')], 'not marked hidden'),
            ('a location that is no number', [row('near the end', ONE)], 'not a number'),
            ('rows out of book order', [row('1,211', ONE), row('153', TWO)], 'book order')]:
        r, got = split(d, [[ONE], [TWO]], rows)
        check(f'the export is refused for {name}', r.returncode == 1 and want in r.out and got is None, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}]})
    put(d / 'export.json', export([row(1, ONE)], header_count={'highlights': 2}))
    r = run(d, 'passage_split.py', 'export', 'export.json')
    check('a header count that differs from the rows is reported', r.returncode == 0 and 'header says 2' in r.out, r.out)
    put(d / 'export.json', [row(1, ONE)])
    r = run(d, 'passage_split.py', 'export', 'export.json')
    check('a list of rows on its own is read', r.returncode == 0, r.out)
    r, _ = split(d, [[ONE + ' …']], [row(1, ONE + ' …')])
    check('a whole row that ends with … is reported', 'not marked truncated' in r.out, r.out)


def test_split_by_export(d):
    r, got = split(d, [[f'{ONE} {TWO}'], [THREE]], [row(1, ONE), row(2, TWO), row(3, THREE)])
    check('two highlights that touch are cut where the second starts', got == [[ONE], [TWO], [THREE]], r.out)
    ends = [s['end'] for s in get(d / 'sections.json')['sections']]
    check('each highlight records what ended it', ends == ['next', 'passage', 'passage'], ends)
    r, got = split(d, [[f'{ONE} {TWO} {THREE}', FOUR]], [row(1, ONE[:30] + '…', True), row(2, THREE[:40] + ' …', True)])
    check('a truncated highlight runs to where the next row\'s text starts, and the last to the end of the colour',
          got == [[f'{ONE} {TWO}'], [THREE, FOUR]], r.out)
    r, got = split(d, [[ONE + ' “' + TWO + '”']], [row(1, ONE[:30] + '…', True), row(2, '“' + TWO + '”')])
    check('an opening quotation mark goes to the highlight it opens', got == [[ONE], ['“' + TWO + '”']], r.out)
    r, got = split(d, [[ONE, TWO + ' ' + THREE]], [row(1, ONE + ' ' + TWO), row(2, THREE)])
    check('paragraphs are kept, and a highlight may start inside one', got == [[ONE, TWO], [THREE]], r.out)
    r, got = split(d, [[ONE.replace('mill', 'rnill') + ' ' + TWO]], [row(1, ONE), row(2, TWO)])
    check('a misread letter does not hide where a row starts', got == [[ONE.replace('mill', 'rnill')], [TWO]], r.out)
    r, got = split(d, [[ONE + ' ' + TWO]], [row(1, ONE + '12'), row(2, TWO)])
    check('a note number that only the export has takes nothing from the next row', got == [[ONE], [TWO]], r.out)
    r, got = split(d, [['*Boats* left.', FOUR], [THREE], ['Boats left.']],
                   [row(1, 'Boats left. ' + FOUR), row(2, THREE), row(3, 'Boats left.')])
    check('text that stands twice goes to the row in its place', got == [['*Boats* left.', FOUR], [THREE], ['Boats left.']],
          r.out)
    r, got = split(d, [[f'{ONE} Not so. {TWO} Not so. {THREE}']],
                   [row(1, ONE[:30] + '…', True), row(2, 'Not so.'), row(3, THREE)])
    check('a whole row that stands twice goes where no text is left over',
          got == [[f'{ONE} Not so. {TWO}'], ['Not so.'], [THREE]] and 'CHECK' not in r.out, r.out)
    r, got = split(d, [[f'{ONE} Not so. {TWO} Not so. {FOUR} {THREE}']],
                   [row(1, ONE[:30] + '…', True), row(2, 'Not so. …', True), row(3, THREE)])
    check('a row whose text fits two places is reported', got is not None and 'CHECK row 2' in r.out, r.out)
    r, got = split(d, [[ONE + ' ' + TWO]], [row(1, ONE)])
    check('a whole row that the page runs past is reported', got is not None and 'more highlighted letters' in r.out, r.out)

    r, got = split(d, [[ONE], [TWO]], [row(1, ONE), row(2, TWO), row(3, THREE)])
    check('a row the pages lack stops the split', r.returncode == 1 and got is None and 'row 3' in r.out, r.out)
    r, got = split(d, [[ONE], [TWO], [THREE]], [row(1, ONE), row(3, THREE)])
    check('a passage the export lacks stops the split', r.returncode == 1 and got is None and 'passage 2' in r.out, r.out)
    r, got = split(d, [[TWO], [ONE]], [row(1, ONE)])
    check('text before the first row stops the split', r.returncode == 1 and got is None and 'before row 1' in r.out, r.out)
    r, got = split(d, [[ONE], [TWO]], [row(1, ONE[:30] + '…', True)])
    check('a passage after a truncated row goes to it, and is reported', got == [[ONE, TWO]] and 'CHECK row 1' in r.out, r.out)


def test_lists_and_figures(d):
    items = ['1. ' + TWO, '2. ' + THREE]
    rows = [row(1, ONE), row(2, TWO + ' ' + THREE[:20] + '…', True), row(3, FOUR)]
    r, got = split(d, [[ONE, *items, '![A boat](images/boat.png)'], ['- ' + FOUR]], rows)
    check('list markers and figures stay with their highlights', got == [[ONE], [*items, '![A boat](images/boat.png)'],
                                                                         ['- ' + FOUR]], r.out)
    r = run(d, 'passage_pair.py', 'export.json')
    lines = (d / 'check-pairs.txt').read_text(encoding='utf-8')
    check('a list marker or a figure that the export lacks is no difference', r.returncode == 0 and not lines, r.out + lines)
    r, lines = pair(d, [items], [row(1, ' '.join(items))])
    check('nor is a list marker that the export has', r.returncode == 0 and not lines, r.out + lines)


def test_hidden_rows(d):
    gone = row(2, None, hidden=True)
    r, got = split(d, [[ONE], [TWO], [THREE]], [row(1, ONE), gone, row(3, THREE)])
    check('a hidden row takes the passage that no other row has', got == [[ONE], [TWO], [THREE]], r.out)
    r, got = split(d, [[TWO], [THREE]], [gone, row(3, THREE)])
    check('a hidden row may come first', got == [[TWO], [THREE]], r.out)
    r, got = split(d, [[ONE], [TWO]], [row(1, ONE), gone])
    check('a hidden row may come last', got == [[ONE], [TWO]], r.out)
    r, got = split(d, [[ONE], [TWO]], [row(1, None, hidden=True), gone])
    check('a book whose rows are all hidden is split by passage', got == [[ONE], [TWO]], r.out)
    r, got = split(d, [[ONE + ' ' + TWO], [THREE]], [row(1, ONE), gone, row(3, THREE)])
    check('a hidden row that touches another is refused, not guessed', r.returncode == 1 and got is None
          and 'stored positions' in r.out, r.out)


def database(path, books):
    """Write a stand-in for the Kindle app's database. books maps a dataset to its (start, end) positions."""
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.execute('create table server_view (annotation_id, serialized_payload, dataset_id)')
    for name, rows in books.items():
        for n, (s, e) in enumerate(rows):
            db.execute('insert into server_view values (?, ?, ?)', (f'{name}{n}', json.dumps(
                {'type': 'HIGHLIGHT', 'start_position': {'shortPosition': s}, 'end_position': {'shortPosition': e}}), name))
        db.execute('insert into server_view values (?, ?, ?)', (name + 'note', json.dumps({'type': 'NOTE'}), name))
    db.commit()
    db.close()


def invented(rng, letters):
    """Return a made-up sentence of the given length."""
    text = 'S'
    while len(text) < letters - 1:
        text += rng.choice('abcdefghijklmnopqrstuvwxyz' + ' ' * 5) if text[-1] != ' ' else rng.choice('abcdefghij')
    return text[:-1] + 'x.' if text[-1] == ' ' else text + '.'


def spread(lengths, gap=500):
    out, at = [], 1000
    for n in lengths:
        out.append((at, at + n - 1))
        at += n + gap
    return out


def test_find(d):
    rng = random.Random(1)
    texts = [invented(rng, rng.randint(80, 900)) for _ in range(40)]
    lengths = [len(t) for t in texts]
    put(d / 'passages.json', {'passages': [{'paras': [t]} for t in texts]})
    others = {f'B000OTHER{k}': spread([rng.randint(80, 900) for _ in range(300)]) for k in range(4)}

    def find(books):
        (d / 'extents.json').unlink(missing_ok=True)
        database(d / 'app.db', books)
        r = run(d, 'passage_find.py', '--db', 'app.db')
        return r, get(d / 'extents.json') if (d / 'extents.json').exists() else None

    r, got = find({**others, ASIN: spread(lengths)})
    check('the search finds the book among larger ones', r.returncode == 0 and got and got['asin'] == ASIN
          and [tuple(x) for x in got['rows']] == spread(lengths), r.out)
    check('the search copies the database and never opens the original', (d / 'db' / 'ksdk_annotation_v1.db').exists()
          and 'Delete it' in r.out, r.out)
    r, got = find(others)
    check('the search refuses where the book is missing', r.returncode == 1 and got is None and 'REFUSED' in r.out, r.out)
    best = max(int(line.split(':')[1].split()[0]) for line in r.out.splitlines() if 'match, best' in line)
    check('although a wrong book matches many lengths by chance', best >= 10, r.out)
    r, got = find({**others, ASIN: spread(lengths[::-1])})
    check('the same lengths in another order are refused', r.returncode == 1 and got is None, r.out)
    r, got = find({**others, ASIN: spread(lengths[:15] + [rng.randint(80, 900) for _ in range(25)])})
    check('a book that shares fewer than half the lengths is refused', r.returncode == 1 and got is None, r.out)
    r, got = find({**others, ASIN: spread(lengths), 'B000TEST08': spread(lengths)})
    check('two datasets that both beat chance are refused', r.returncode == 1 and got is None and 'more than one' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [t]} for t in texts[:3]]})
    r, got = find({**others, ASIN: spread(lengths)})
    check('three passages are too few to show a book', r.returncode == 1 and got is None, r.out)


def test_split_by_stored(d):
    rng = random.Random(2)
    texts = [invented(rng, rng.randint(120, 500)) for _ in range(24)]
    # Highlights 3 and 4 touch inside one paragraph. Highlights 7 and 8 touch across a paragraph break.
    passages, rows, at, n = [], [], 1000, 0
    while n < len(texts):
        if n == 3:
            passages.append([texts[3] + ' ' + texts[4]])
        elif n == 7:
            passages.append([texts[7], texts[8]])
        else:
            passages.append([texts[n]])
        for _ in range(2 if n in (3, 7) else 1):
            rows.append([at, at + len(texts[n]) - 1])
            at, n = at + len(texts[n]) + 1, n + 1
        at += 700
    put(d / 'passages.json', {'passages': [{'paras': p} for p in passages]})
    database(d / 'app.db', {ASIN: rows})
    r = run(d, 'passage_find.py', '--db', 'app.db')
    check('the search joins highlights that touch before it compares', r.returncode == 0 and '22 of 22' in r.out, r.out)
    r = run(d, 'passage_split.py', 'stored')
    got = [s['paras'] for s in get(d / 'sections.json')['sections']] if r.returncode == 0 else None
    check('stored positions split highlights that touch', got == [[t] for t in texts], r.out)
    rows[4][0] += 2
    put(d / 'extents.json', {'asin': ASIN, 'rows': rows})
    r = run(d, 'passage_split.py', 'stored')
    check('a stored position a few characters off is moved to the start of the sentence', r.returncode == 0
          and get(d / 'sections.json')['sections'][4]['paras'] == [texts[4]], r.out)
    (d / 'sections.json').unlink()
    put(d / 'passages.json', {'passages': [{'paras': p} for p in passages[:5] + passages[6:]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a missing passage stops the split by stored positions', r.returncode == 1 and not (d / 'sections.json').exists()
          and 'passage 6' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': p} for p in passages[:-1]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a missing last passage stops it too', r.returncode == 1 and 'lacks the last' in r.out, r.out)


def pair(d, passages, rows):
    r, _ = split(d, passages, rows)
    if r.returncode:
        return r, ''
    r = run(d, 'passage_pair.py', 'export.json')
    return r, (d / 'check-pairs.txt').read_text(encoding='utf-8') if r.returncode == 0 else ''


def test_pair(d):
    said = '“Nobody told the ferryman,” she wrote, “and he never asked.”'
    r, lines = pair(d, [[said], [ONE, TWO]], [row(1, said), row(2, ONE + TWO)])
    check('equal text gives no line, and a paragraph break equals nothing at all', r.returncode == 0 and not lines
          and '2 of 2' in r.out, r.out + lines)
    r, lines = pair(d, [[ONE, TWO]], [row(2, ONE + ' ' + TWO)])
    check('a paragraph break equals a space', r.returncode == 0 and not lines, r.out + lines)
    for name, page in [('a quotation mark in another place', said.replace(',” she', '”, she')),
                       ('a missing closing mark', said[:-1]),
                       ('a control character', said.replace('she', 's\x01he')),
                       ('a straight quotation mark', said.replace('“and', '"and')),
                       ('a missing space', said.replace('she wrote', 'shewrote'))]:
        r, lines = pair(d, [[page]], [row(1, said)])
        check(f'{name} is listed as MARKS', lines.startswith('MARKS location 1') and 'LETTERS' not in lines, r.out + lines)
    r, lines = pair(d, [[ONE[:19], ONE[19:]]], [row(1, ONE)])
    check('a new paragraph in the middle of a sentence is listed', lines.startswith('BREAK location 1'), r.out + lines)
    r, lines = pair(d, [[ONE.replace('mill', 'rnill')]], [row(1, ONE)])
    check('a misread letter is listed as LETTERS', lines.startswith('LETTERS location 1'), r.out + lines)
    r, lines = pair(d, [['The rate is *r* × 10<sup>6</sup> at a cost of \\$5.']], [row(1, 'The rate is r × 106 at a cost of $5.')])
    check('Markdown and raised digits are not differences', r.returncode == 0 and not lines, r.out + lines)
    r, lines = pair(d, [[ONE + ' ' + TWO]], [row(1, ONE[:40] + '…', True)])
    check('a truncated row is compared as far as it goes', r.returncode == 0 and not lines and '1 truncated' in r.out,
          r.out + lines)
    r, lines = pair(d, [[ONE.replace('waits', 'wa1ts') + ' ' + TWO]], [row(1, ONE[:40] + '…', True)])
    check('a misread letter inside a truncated row is listed', 'LETTERS' in lines, r.out + lines)
    r, lines = pair(d, [[ONE]], [row(1, ONE + '…', True)])
    check('a truncated row that the pages do not lengthen is reported', 'CHECK location 1' in r.out, r.out)
    split(d, [[ONE], [THREE]], [row(1, ONE), row(2, THREE)])
    put(d / 'export.json', export([row(1, ONE), row(2, FOUR)]))
    r = run(d, 'passage_pair.py', 'export.json')
    check('a highlight that opens unlike its row stops the pairing', r.returncode == 1 and 'highlight 2' in r.out, r.out)
    put(d / 'export.json', export([row(1, ONE)]))
    r = run(d, 'passage_pair.py', 'export.json')
    check('a different number of highlights stops the pairing', r.returncode == 1, r.out)


def test_notes(d):
    rows = [row('page 15', ONE[:30] + '…', True), row('page 15', TWO, note='Why there?', color='Blue'),
            row('page 1,016', None, hidden=True)]
    pair(d, [[ONE + ' ' + TWO], [THREE, FOUR]], rows)
    out = d / 'notes.md'
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'notes.md', '--year', '1901')
    text = out.read_text(encoding='utf-8') if out.exists() else ''
    want = (f'### Page 15 · yellow · ↻ recovered\n\n> {ONE}\n\n### Page 15 · blue\n\n> {TWO}\n>\n> **Note:** Why there?\n\n'
            f'### Page 1016 · yellow · ↻ recovered\n\n> {THREE}\n>\n> {FOUR}\n')
    check('the notes carry pages, colours, tags and notes', r.returncode == 0 and text.endswith(want), r.out + text)
    check('the notes say what the export cut and hid', 'cut off 1 ' in text and 'hid 1 entirely' in text and '1901' in text
          and 'page number' in text, text)
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'notes.md')
    check('notes already there are not overwritten', r.returncode == 1 and out.read_text(encoding='utf-8') == text, r.out)
    for name, bad, say in [
            ('a changed character', text.replace('the mill pond', 'the mill bond'), 'sections.json has'),
            ('a changed mark', text.replace('once, and', 'once. and'), 'sections.json has'),
            ('a paragraph joined to the next', text.replace(f'{THREE}\n>\n> ', f'{THREE} '), 'sections.json has'),
            ('a missing tag', text.replace(' · ↻ recovered', '', 1), 'the heading is'),
            ('a wrong colour', text.replace('· blue', '· pink'), 'the heading is'),
            ('a missing section', text.split('### Page 1016')[0].rstrip() + '\n', '2 sections in the notes'),
            ('a missing note', text.replace('>\n> **Note:** Why there?\n', ''), 'the note is'),
            ('a line outside the quotation', text.replace('> **Note:**', '**Note:**'), 'outside the quotation'),
            ('an image that is not there', text.rstrip() + '\n>\n> ![a boat](images/boat.png)\n', 'no image at'),
            ('a second newline at the end', text + '\n', 'one newline')]:
        put(out, bad)
        r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
        check(f'the check fails on {name}', r.returncode == 1 and say in r.out and bad != text, r.out)
    put(out, text)
    r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
    check('the check passes on the notes as written', r.returncode == 0 and '3 sections match' in r.out, r.out)
    split(d, [[ONE]], [row(1, ONE)])
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'more.md')
    check('unpaired highlights are not written', r.returncode == 1 and not (d / 'more.md').exists()
          and 'passage_pair.py' in r.out, r.out)
    r, _ = pair(d, [[ONE]], [row(1, ONE + '…', True)])
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'more.md')
    check('a truncated highlight that was not completed fails the check', r.returncode == 1 and 'ends where its export' in r.out,
          r.out)


def test_outside_git(d):
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}]})
    put(d / 'export.json', export([row(1, ONE)]))
    subprocess.run(['git', 'init', '-q', str(d)], check=True)
    for script, *args in [('passages.py', 'export.json'), ('passage_find.py',), ('passage_split.py', 'export', 'export.json'),
                          ('passage_split.py', 'stored'), ('passage_pair.py', 'export.json'),
                          ('passage_notes.py', 'write', 'export.json', 'notes.md')]:
        r = run(d, script, *args)
        check(f"{script} {' '.join(args[:1])} refuses to run inside a repository",
              r.returncode == 1 and 'inside a git repository' in r.out, r.out)


for test in (test_export_form, test_split_by_export, test_lists_and_figures, test_hidden_rows, test_find, test_split_by_stored, test_pair, test_notes,
             test_outside_git):
    with tempfile.TemporaryDirectory() as folder:
        test(pathlib.Path(folder))
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(bool(failed))
