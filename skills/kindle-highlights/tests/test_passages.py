#!/usr/bin/env python3
"""Check the scripts that match page captures with a notebook export: passages.py, passage_find.py, passage_split.py,
passage_pair.py and passage_notes.py.

Every text and every database is made up here, so no book text enters the repository.

    python3 skills/kindle-highlights/tests/test_passages.py

Prints one line per check and exits non-zero when any fails.
"""
import json
import os
import pathlib
import random
import re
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


def run(d, script, *args, **env):
    """Run one script in the run directory d and return it, with what it printed on both streams as .out."""
    r = subprocess.run([sys.executable, '-I', str(SCRIPTS / script), *map(str, args)], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8', env={**os.environ, **env})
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
    put(d / 'export.json', export([row(1, ONE, note='Why there?\n\n### Location 9')], asin='B000TEST77'))
    run(d, 'passages.py', 'export.json')
    check('the scrape gives a note on one line, as extract_highlights.js does',
          get(d / 'pages' / 'B000TEST77_highlights.json')['highlights'][0]['note'] == 'Why there? ### Location 9')
    put(d / 'export.json', export([row(1, ONE)]))
    check('an earlier scrape is not overwritten', run(d, 'passages.py', 'export.json').returncode == 1)
    put(d / 'export.json', export([row('page 15', ONE)]))
    r = run(d, 'passages.py', 'export.json')
    check('an export with page numbers does not become a scrape', r.returncode == 1 and 'page numbers' in r.out, r.out)
    put(d / 'export.json', export([row(1, ONE)], asin='../../x'))
    r = run(d, 'passages.py', 'export.json')
    check('an ASIN that is not one never names a file', r.returncode == 1 and 'as the ASIN' in r.out, r.out)

    put(d / 'export.json', export([row(1, ONE)], asin=1118746910))
    r = run(d, 'passages.py', 'export.json')
    check('an ASIN given as a number is read', r.returncode == 0 and (d / 'pages' / '1118746910_highlights.json').exists(), r.out)
    lacks = row(1, ONE)
    del lacks['truncated']
    for name, rows, want in [
            ('a row with no truncated flag', [lacks], '"truncated" as true or false'),
            ('a hidden row with text', [row(1, ONE, hidden=True)], 'marked hidden and has text'),
            ('a row with no text that is not hidden', [row(1, '')], 'not marked hidden'),
            ('a location that is no number', [row('near the end', ONE)], 'not a number'),
            ('a row with no note field', [{k: v for k, v in row(1, ONE).items() if k != 'note'}], 'needs "note"'),
            ('a row with no colour', [row(1, ONE, color=None)], 'needs "color"'),
            ('rows out of book order', [row('1,211', ONE), row('153', TWO)], 'book order')]:
        r, got = split(d, [[ONE], [TWO]], rows)
        check(f'the export is refused for {name}', r.returncode == 1 and want in r.out and got is None, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}]})
    put(d / 'export.json', export([row(1, ONE)], header_count={'highlights': 2, 'notes': 3}))
    r = run(d, 'passage_split.py', 'export', 'export.json')
    put(d / 'bare.json', [row(1, ONE)])
    more = run(d, 'passages.py', 'bare.json')
    check('an export with no count of notes is reported', more.out.count('CHECK') == 1 and 'no count of highlights or notes' in more.out, more.out)
    check('a header count of highlights or notes that differs from the rows is reported', r.returncode == 0
          and 'header says 2 highlights' in r.out and 'header says 3 notes and the export has 0' in r.out, r.out)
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
    r, got = split(d, [[ONE[:40] + TWO]], [row(1, ONE)])
    check('a row whose second half is other text is not found', r.returncode == 1 and got is None and 'is not in the' in r.out,
          r.out)
    r, got = split(d, [[ONE + ' ' + TWO]], [row(1, ONE + ' ' + TWO[:35]), row(2, TWO)])
    check('rows that overlap stop the split', r.returncode == 1 and got is None and 'may overlap' in r.out, r.out)
    for extra, told in ('abc', False), ('abcd', True):
        r, got = split(d, [[f'{ONE} {extra}']], [row(1, ONE)])
        check(f'{len(extra)} letters past a whole row are ' + ('reported' if told else 'no matter'),
              got is not None and ('more highlighted letters' in r.out) == told, r.out)
    r, got = split(d, [[ONE], [TWO], [THREE]], [row(1, ONE), row(3, THREE)])
    check('a passage the export lacks stops the split', r.returncode == 1 and got is None and 'passage 2' in r.out, r.out)
    r, got = split(d, [[TWO], [ONE]], [row(1, ONE)])
    check('text before the first row stops the split', r.returncode == 1 and got is None and 'before row 1' in r.out, r.out)
    r, got = split(d, [[ONE], [TWO], [THREE]], [row(1, ONE[:30] + '…', True), row(3, THREE)])
    check('so does one after a truncated row', r.returncode == 1 and got is None and 'passage 2' in r.out, r.out)


def test_cuts(d):
    """The cut never falls inside a tag or a formula, and goes no earlier than the row's own words."""
    for name, start in [('a raised number', '<sup>1</sup> Rivers rise'), ('a fraction', '$\\frac{1}{2}$ of all herons'),
                        ('a formula with no letters', '$\\beta$ is the share'),
                        ('a formula with a star', '$f^*$ is the share'),
                        ('a formula with an ellipsis', '$\\beta + ... + \\beta$ is the share')]:
        text = start + ' that a dry year leaves behind in the marsh.'
        given = text.replace('<sup>1</sup>', '1').replace('$\\frac{1}{2}$', '12').replace('$\\beta$ ', '').replace('$f^*$', 'f*').replace('$\\beta + ... + \\beta$ ', '')
        r, got = split(d, [[f'{ONE} {text}']], [row(1, ONE), row(2, given)])
        check(f'a highlight that starts with {name} is not cut inside it', got == [[ONE], [text]] and 'left alone' not in r.out, r.out)
    for name, first, second in [('a footnote mark', ONE + '<sup>†</sup>', TWO),
                                ('two prices', 'It cost $5 at home.', 'The US$ price rose.'),
                                ('a price with a price after it', 'He sold it at “$5.”', '“$6 is the price.”'),
                                ('a dollar sign before a price', 'He drew a $-sign.', '“$5 is the price.”'),
                                ('a dollar sign in words', 'The $-sign and', 'the US$ rose.'),
                                ('a price in quotation marks', '“It cost $5.”', 'US$ prices rose.'),
                                ('a price with a footnote', 'It cost $5.<sup>3</sup>', 'US$ prices rose.'),
                                ('a price at the end of a sentence', 'It cost $5.', 'US$ prices rose.'),
                                ('a price range', 'It cost $5 and', 'US$ prices rose.')]:
        r, got = split(d, [[f'{first} {second}']], [row(1, re.sub('</?sup>', '', first)), row(2, second)])
        check(f'{name} stays where the export puts it', got == [[first], [second]], r.out)
    r, got = split(d, [[ONE, f'<sup>†</sup> {TWO}']], [row(1, ONE), row(2, TWO)])
    check('a raised mark that opens a paragraph stays in it', got == [[ONE], [f'<sup>†</sup> {TWO}']], r.out)
    beta = f'{ONE[:-1]} by $\\beta$'
    r, got = split(d, [[f'{beta} {TWO}']], [row(1, ONE[:-1] + ' by'), row(2, TWO)])
    check('a formula in the middle of a sentence stays with it', got == [[beta], [TWO]] and 'formula or an equation between them' in r.out, r.out)
    load = 'The load is $x$.'
    for rows, doubt in ([row(1, 'The load is x.'), row(2, ONE)], False), ([row(1, 'The load…', True), row(2, ONE)], True):
        r, got = split(d, [[f'{load} {ONE}']], rows)
        check(f'a formula with letters at a seam is {"" if doubt else "not "}reported after a {"cut" if doubt else "whole"} row',
              got == [[load], [ONE]] and ('between them' in r.out) == doubt, r.out)
    item = '- $\\beta$ is the share.'
    r, got = split(d, [[ONE, item]], [row(1, ONE), row(2, 'is the share.')])
    check('a list item that opens with a formula is not cut', got == [[ONE], [item]], r.out)
    r, got = split(d, [[ONE, '$$x + 1$$.', TWO]], [row(1, ONE), row(2, TWO)])
    check('an equation with a full stop between two highlights is reported', 'an equation between them' in r.out, r.out)
    colon = f'{ONE[:-1]}:'
    r, got = split(d, [[f'{colon} $\\beta$ is the share.']], [row(1, colon), row(2, 'is the share.')])
    check('one after a colon starts the next highlight', got == [[colon], ['$\\beta$ is the share.']], r.out)
    r, got = split(d, [[f'{ONE[:-1]} *very dark. {TWO[:-1]}* now']], [row(1, ONE[:-1] + ' very dark.'), row(2, TWO[:-1] + ' now')])
    check('a cut inside emphasis is reported', got is not None and r.out.count('a * is left alone') == 2, r.out)
    for what in '![A boat](images/boat.png)', '$$x + 1$$':
        r, got = split(d, [[f'{ONE} {what} {TWO}']], [row(1, ONE), row(2, TWO)])
        check(f'{what[:3]} inside a paragraph stays with the highlight before it, and is reported',
              got == [[f'{ONE} {what}'], [TWO]] and 'See which one holds it' in r.out, r.out)
    r, got = split(d, [[f'A pint cost $5. {TWO[:-1]} for $7.']], [row(1, 'A pint cost $5.'), row(2, TWO[:-1] + ' for $7.')])
    check('two prices are not the ends of a formula', got == [['A pint cost $5.'], [TWO[:-1] + ' for $7.']], r.out)
    r, got = split(d, [[f'{ONE[:-1]} while {THREE} {TWO}', THREE + ' ' + FOUR]],
                   [row(1, ONE[:30] + '…', True), row(2, THREE[:20] + '…', True), row(3, FOUR)])
    check('a truncated row whose words stand twice is reported', 'CHECK row 2' in r.out, r.out)
    short = THREE[:50] + '.'
    r, got = split(d, [[f'{ONE} However, {short} {FOUR}']], [row(1, ONE[:30] + '…', True), row(2, short + '6'), row(3, FOUR)])
    check('a note number at the end of a short row does not move its start', got == [[ONE + ' However,'], [short], [FOUR]], r.out)
    put(d / 'passages.json', {'passages': [{'paras': [f'{ONE} Then herons leave.']}]})
    at = len(ONE) + 6
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at], [at + 1, at + 13]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a stored position moved to a sentence start is reported, with both places', 'CHECK the highlight at position' in r.out
          and "'Then herons leave.'" in r.out and "'herons leave.'" in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [f'{ONE} The sum $a + b$ is small.']}]})
    at = len(ONE) + 1 + len('The sum a +')
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at], [at + 1, len(ONE) + len(' The sum a + b is small.')]]})
    r = run(d, 'passage_split.py', 'stored')
    got = [' '.join(s['paras']) for s in get(d / 'sections.json')['sections']]
    check('a stored position inside a formula does not cut it', len(got) == 2 and any('$a + b$' in t for t in got), r.out)
    put(d / 'passages.json', {'passages': [{'paras': [f'{ONE[:-1]} and he is up early.']}]})
    at, size = len(ONE[:-1] + ' and '), len(f'{ONE[:-1]} and he is up early.')
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at + 2], [at + 3, size]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a stored position between two words is reported', 'its stored position' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}, {'paras': ['$$x + 1$$']}, {'paras': [TWO]}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, len(ONE)], [900, 899 + len(TWO)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('an equation alone in a passage stays with the highlight before it, by stored positions too',
          [s['paras'] for s in get(d / 'sections.json')['sections']] == [[ONE, '$$x + 1$$'], [TWO]], r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}, {'paras': ['![A boat](images/boat.png)']}, {'paras': [TWO]}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, len(ONE)], [500, 500], [900, 899 + len(TWO)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a figure with a stored position of its own is a highlight of its own',
          [s['paras'] for s in get(d / 'sections.json')['sections']] == [[ONE], ['![A boat](images/boat.png)'], [TWO]]
          and 'CHECK passage 2 has no letters' in r.out, r.out)
    for mark in '-', '1.':
        put(d / 'passages.json', {'passages': [{'paras': [ONE, f'{mark} {TWO}']}]})
        put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, len(ONE)], [len(ONE) + 1, len(ONE + TWO)]]})
        r = run(d, 'passage_split.py', 'stored')
        check(f'a list item with {mark} that starts a highlight is no doubt', r.returncode == 0 and 'CHECK' not in r.out, r.out)
    text = 'He waits in a heron house.'
    for page, name in (text, ''), ('q' + text, 'one with a stray letter'), (text.replace('house', 'hous'), 'one that lacks a letter'):
        put(d / 'passages.json', {'passages': [{'paras': [page]}]})
        put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 12], [13, len(text)]]})
        r = run(d, 'passage_split.py', 'stored')
        check(f'{name or "a passage as long as its stored text"} is {"" if name else "not "}reported',
              ('from its stored length, so' in r.out) == bool(name), r.out)
    load = 'The load is $x$.'
    put(d / 'passages.json', {'passages': [{'paras': [f'{load} {ONE}']}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 15], [16, 15 + len(ONE)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a formula at a seam is reported by stored positions', 'a formula or an equation between them' in r.out, r.out)
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 16], [17, len(text)]]})
    put(d / 'passages.json', {'passages': [{'paras': [text]}]})
    r = run(d, 'passage_split.py', 'stored')
    check('a start two characters off is reported', "'heron house.', 2 characters before" in r.out, r.out)
    lines = ['The boats came home.', 'He rows.', 'No', 'Nobody is near.']
    put(d / 'passages.json', {'passages': [{'paras': lines}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 30], [31, 48]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a paragraph as short as the breaks before it is reported', 'as likely' in r.out, r.out)
    line = 'The boat was late… and so the heron waits by the mill.'
    put(d / 'passages.json', {'passages': [{'paras': [line]}]})
    at = line.index('so the') + 1
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at - 1], [at, len(line)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('an ellipsis inside a sentence moves no cut',
          [s['paras'][0][:6] for s in get(d / 'sections.json')['sections']] == ['The bo', 'so the'] and 'CHECK' not in r.out, r.out)
    for end in '?', '?<sup>2</sup>', '?\\*', '…':
        lines = [' '.join(['The boats came home.'] * 9), 'He rows.', 'He rests.', f'Was he at home{end} No.', 'Nobody is near.']
        put(d / 'passages.json', {'passages': [{'paras': lines}]})
        shown = 'Was he at home' + {'?<sup>2</sup>': '?2', '?\\*': '?*'}.get(end, end) + ' '
        at = sum(len(x) + 1 for x in lines[:3]) + len(shown) + 1
        put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at - 1], [at, at + len('No. Nobody is near.') - 1]]})
        r = run(d, 'passage_split.py', 'stored')
        check(f'a last sentence as short as the breaks before it is reported after {end}', 'as likely' in r.out, r.out)
    lines = ['He rows.', 'He rests.', 'So it is', TWO]
    put(d / 'passages.json', {'passages': [{'paras': lines}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 25], [26, 25 + len(TWO)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a start of a paragraph after a short word is no doubt', get(d / 'sections.json')['sections'][1]['paras'] == [TWO]
          and 'CHECK' not in r.out, r.out)
    lines = ['He rows.', 'He rests.', 'They agreed on a rule they broke.']
    put(d / 'passages.json', {'passages': [{'paras': lines}]})
    for breaks in 0, 2:  # whether the database counts the breaks or not
        at, size = len(''.join(lines[:2])) + len('They agreed on ') + breaks, len(''.join(lines)) + breaks
        put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at], [at + 1, size]]})
        r = run(d, 'passage_split.py', 'stored')
        starts = get(d / 'sections.json')['sections'][1]['paras'][0].startswith('a rule')
        check(f'a short word at the seam is placed or reported, with {breaks} breaks counted', starts or 'as likely' in r.out, r.out)
    lines = ['He rows.', 'He rests.', 'He eats.', 'He naps.', 'Nobody is near.']
    put(d / 'passages.json', {'passages': [{'paras': lines}]})
    at, size = sum(map(len, lines[:4])), sum(map(len, lines))
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at + 3], [at + 4, size]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a start three characters off is reported after several paragraphs too', "'Nobody is near.', 3 characters before" in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': ['Ab cd.']}]})
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, 1], [2, 3], [4, 5], [6, 6]]})
    r = run(d, 'passage_split.py', 'stored')
    check('more stored highlights than words are refused', r.returncode == 1 and 'no start of a word for each' in r.out, r.out)


def test_equations(d):
    eq = '$$\\frac{a}{b} = c_{max}$$'
    r, got = split(d, [[ONE], [eq, TWO], [eq], [THREE]], [row(1, ONE), row(2, TWO), row(3, THREE)])
    check('a display equation stays with its highlight, and one alone with the highlight before it',
          got == [[ONE], [eq, TWO, eq], [THREE]] and 'CHECK passage 3' in r.out, r.out)
    r = run(d, 'passage_pair.py', 'export.json')
    check('a display equation is no difference', '3 of 3' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE, eq, TWO]}]})
    at = len(ONE)
    put(d / 'extents.json', {'asin': ASIN, 'rows': [[1, at], [at + 1, at + len(TWO)]]})
    r = run(d, 'passage_split.py', 'stored')
    check('an equation between two highlights that touch is reported', 'an equation between them' in r.out, r.out)
    check('nor does it count against a stored length', r.returncode == 0
          and [s['paras'] for s in get(d / 'sections.json')['sections']] == [[ONE, eq], [TWO]], r.out)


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
    check('a hidden row that touches a whole row is refused, not guessed', r.returncode == 1 and got is None
          and 'stored positions' in r.out, r.out)
    r, got = split(d, [[ONE + ' ' + TWO], [FOUR], [THREE]], [row(1, ONE[:30] + '…', True), gone, row(3, THREE)])
    check('a hidden row after a truncated one is reported, because the two may touch', got == [[ONE + ' ' + TWO], [FOUR], [THREE]]
          and 'CHECK row 1' in r.out and 'whether the two touch' in r.out, r.out)
    r, got = split(d, [[ONE], [TWO], [FOUR], [THREE]], [row(1, ONE), gone, row(3, THREE)])
    check('one hidden row and two free passages are refused', r.returncode == 1 and got is None
          and '2 passage(s)' in r.out, r.out)
    r, got = split(d, [[ONE], ['![A boat](images/boat.png)'], [THREE]], [row(1, ONE), gone, row(3, THREE)])
    check('a figure on its own is no hidden highlight', r.returncode == 1 and got is None, r.out)

    eq, two = '$$x + 1$$', row(2, None, hidden=True)
    for name, passages, rows, want in [
            ('first', [[eq], [ONE], [THREE]], [gone, row(3, THREE)], [[eq, ONE], [THREE]]),
            ('after a hidden row', [[ONE], [TWO], [eq], [THREE]], [row(1, ONE), gone, row(3, THREE)], [[ONE], [TWO, eq], [THREE]]),
            ('last', [[ONE], [TWO], [eq]], [row(1, ONE), gone], [[ONE], [TWO, eq]]),
            ('between two hidden rows', [[ONE], [eq], [TWO], [THREE]], [gone, two, row(3, THREE)], [[ONE, eq], [TWO], [THREE]]),
            ('before hidden rows alone', [[eq], [ONE], [TWO]], [gone, two], [[eq, ONE], [TWO]])]:
        r, got = split(d, passages, rows)
        check(f'an equation that comes {name} is kept and reported', got == want and 'CHECK passage' in r.out, r.out)
    r, got = split(d, [[eq], [ONE], [eq], [TWO], [FOUR]], [row(1, ONE), row(2, TWO)])
    check('a message gives the number a passage has in passages.json', got is None and 'passage 5 has no row' in r.out, r.out)
    r, got = split(d, [[ONE], [TWO, eq, THREE]], [row(1, ONE), gone, row(3, THREE)])
    check('an equation between a hidden highlight and the next is reported', got == [[ONE], [TWO, eq], [THREE]]
          and 'an equation between them' in r.out, r.out)
    r, got = split(d, [[ONE], [f'{TWO} {THREE}']], [gone, row(3, THREE)])
    check('a hidden row never drops the text beside it', r.returncode == 1 and got is None and '2 passage(s)' in r.out, r.out)
    r, got = split(d, [[f'{TWO} {THREE}']], [gone, row(3, THREE)])
    check('a hidden row may be the first part of a passage', got == [[TWO], [THREE]], r.out)


def test_nothing_lost(d):
    """Random books with hidden rows, figures and seams. A split keeps every character, or it refuses."""
    put(d / 'passages.json', {'passages': [{'paras': [ONE, TWO]}]})
    put(d / 'export.json', export([row(1, f'{ONE} {TWO}')]))
    faulty = ("import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); import passage_split as p; "
              "whole = p.by_export; p.by_export = lambda *a: [{**s, 'paras': s['paras'][:1]} for s in whole(*a)]; p.main()")
    r = subprocess.run([sys.executable, '-c', faulty, str(SCRIPTS), 'export', 'export.json'], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8')
    check('a split that would lose text writes nothing', r.returncode == 1 and 'lose or repeat' in r.stdout
          and not (d / 'sections.json').exists(), r.stdout)
    faulty = faulty.replace("[{**s, 'paras': s['paras'][:1]} for s in whole(*a)]", "whole(*a) + [{**whole(*a)[0], 'paras': []}]")
    r = subprocess.run([sys.executable, '-c', faulty, str(SCRIPTS), 'export', 'export.json'], cwd=d, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8')
    check('nor does one that would leave a highlight empty', r.returncode == 1 and 'leave a highlight empty' in r.stdout
          and not (d / 'sections.json').exists(), r.stdout)
    rng, done, bad = random.Random(4), 0, []
    for _ in range(40):
        rows, passages = [], []
        for k in range(rng.randint(2, 6)):
            text = invented(rng, 80)
            rows.append(row(k + 1, None, hidden=True) if rng.random() < 0.35 else row(k + 1, text))
            if passages and rng.random() < 0.35:
                passages[-1][-1] += ' ' + text
            else:
                passages.append([text])
            if rng.random() < 0.3:
                passages.append([rng.choice(['$$x + 1$$', '![A boat](images/boat.png)'])])
        r, got = split(d, passages, rows)
        done += got is not None
        if 'Traceback' in r.out or 'fault in the script' in r.out or (got is not None and re.sub(r'\s', '', ''.join(
                t for s in got for t in s)) != re.sub(r'\s', '', ''.join(t for p in passages for t in p))):
            bad.append(r.out)
    check('no split of 40 random books by the export loses or repeats a character', not bad and done > 10, f'{done} split\n' + ''.join(bad[:2]))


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


def test_database_copy(d):
    """The app keeps its latest highlights in a log beside the database, so both are copied and neither is touched."""
    database(d / 'live.db', {ASIN: spread([len(ONE)])})
    db = sqlite3.connect(d / 'live.db')
    db.execute('pragma journal_mode=wal')
    db.execute('insert into server_view values (?, ?, ?)', ('late', json.dumps(
        {'type': 'HIGHLIGHT', 'start_position': {'shortPosition': 9000}, 'end_position': {'shortPosition': 8999 + len(TWO)}}),
        ASIN))
    db.commit()
    for name in 'app.db', 'app.db-wal':
        (d / name).write_bytes((d / name.replace('app', 'live')).read_bytes())
    db.close()
    before = {p.name: p.read_bytes() for p in d.glob('app.db*')}
    r = run(d, 'passage_find.py', '--db', 'app.db', '--asin', ASIN)
    check('the search reads the latest highlights from the log', r.returncode == 0 and len(get(d / 'extents.json')['rows']) == 2,
          r.out)
    check('the search never opens the original', len(before) == 2
          and {p.name: p.read_bytes() for p in d.glob('app.db*')} == before,
          list(d.glob('app.db*')))
    put(d / 'scrape.json', {'highlights': [{'loc': n, 'text': t, 'truncated': False, 'hidden': False}
                                           for n, t in enumerate((ONE, TWO), 1)]})
    r = run(d, 'align_extents.py', ASIN, '--highlights', 'scrape.json', '--db', 'app.db')
    check('align_extents.py copies the log too', r.returncode == 0 and (d / 'aligned.json').exists(), r.out)
    check('align_extents.py leaves the original alone too, and no copy', not (d / 'db').exists()
          and {p.name: p.read_bytes() for p in d.glob('app.db*')} == before, list(d.iterdir()))
    put(d / 'scrape.json', {'highlights': [{'loc': 1, 'text': ONE, 'truncated': False, 'hidden': False}]})
    database(d / 'plain.db', {ASIN: spread([len(ONE)])})

    (d / 'tmp').mkdir()
    tmp, aligned = d / 'tmp', ['align_extents.py', ASIN, '--highlights', 'scrape.json']
    stopped = ("import os, runpy, shutil, signal, sqlite3, sys\n"
               "sys.argv, real, remove = sys.argv[1:], sqlite3.connect, shutil.rmtree\n"
               "name, how = getattr(signal, sys.argv.pop(1)), sys.argv.pop(1)\n"
               # each signal starts from a known state, because a suite run in the background inherits an ignored SIGINT
               "signal.signal(name, signal.SIG_IGN if how == 'ignored' else\n"
               "              signal.default_int_handler if name == signal.SIGINT else signal.SIG_DFL)\n"
               "def connect(path):\n"
               "    print('copied', os.path.exists(path), flush=True)\n"
               "    if how != 'late': os.kill(os.getpid(), name)\n"
               "    return real(path)\n"
               "def twice(*a, **k):\n"
               "    os.kill(os.getpid(), name)\n"
               "    return remove(*a, **k)\n"
               "sqlite3.connect = connect\n"
               "if how in ('twice', 'late'): shutil.rmtree = twice\n"
               "runpy.run_path(sys.argv[0], run_name='__main__')")
    after = ("import signal, sys; sys.path.insert(0, sys.argv[1]); import align_extents as a\n"
             "held = [signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)]\n"
             "with a.open_copy('plain.db'): inside = signal.getsignal(signal.SIGTERM)\n"
             "print(held == [signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)], inside != held[1])")
    r = subprocess.run([sys.executable, '-c', after, str(SCRIPTS)], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding='utf-8')
    check('a script can be stopped as usual once its copy is gone', r.stdout.strip() == 'True True', r.stdout)
    second = ("import signal, sys; sys.path.insert(0, sys.argv[1]); import align_extents as a\n"
              "with a.open_copy('plain.db'):\n"
              "    try: signal.getsignal(signal.SIGTERM)()\n"
              "    except SystemExit: print(signal.getsignal(signal.SIGHUP) == signal.SIG_IGN)")
    r = subprocess.run([sys.executable, '-c', second, str(SCRIPTS)], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding='utf-8')
    check('a second signal before the removal starts is ignored', r.stdout.strip() == 'True', r.stdout)
    for script, wrote in (['passage_find.py', '--asin', ASIN], 'wrote extents.json'), (aligned, 'aligned.json'):
        for name, how in [(n, h) for n in ('SIGTERM', 'SIGHUP', 'SIGINT', 'SIGQUIT') for h in ('once', 'twice', 'late', 'ignored')]:
            r = subprocess.run([sys.executable, '-c', stopped, str(SCRIPTS / script[0]), name, how, *script[1:], '--db', 'plain.db'],
                               cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8',
                               env={**os.environ, 'TMPDIR': str(tmp)})
            check(f'{script[0]} leaves no copy with {name} {how}', 'copied True' in r.stdout and not list(tmp.iterdir()), r.stdout)
            runs = how in ('ignored', 'late')  # nohup ignores one, and a late one finds the work done
            check(f'and it {"runs on" if runs else "stops"}', (wrote in r.stdout) == runs, r.stdout)
        r = run(d, *script, '--db', 'amzn1.account.X/none.db', TMPDIR=str(tmp))
        check(f'{script[0]} refuses a database it cannot read without its path', r.returncode == 1 and 'cannot copy' in r.out
              and 'amzn1' not in r.out, r.out)
        (d / 'half.db').write_bytes((d / 'plain.db').read_bytes())
        (d / 'half.db-wal').mkdir(exist_ok=True)
        r = run(d, *script, '--db', 'half.db', TMPDIR=str(tmp))
        check(f'{script[0]} leaves nothing of a copy that fails part way', r.returncode == 1 and 'cannot copy' in r.out
              and not list(tmp.iterdir()), r.out)
        subprocess.run(['git', 'init', '-q', str(d / 'repo')], check=True)
        r = run(d, *script, '--db', 'plain.db', TMPDIR=str(d / 'repo'))
        check(f'{script[0]} makes no copy where the temporary folder is in a repository', r.returncode == 1
              and 'inside a git repository' in r.out and [p.name for p in (d / 'repo').iterdir()] == ['.git'], r.out)

def test_close(d):
    sys.path.insert(0, str(SCRIPTS))
    from passage_find import close
    for length, edge in (50, 3), (150, 3), (1000, 20):
        got = [close(length, length + n) for n in (-edge - 1, -edge, edge, edge + 1)]
        check(f'a length of {length} matches within {edge} characters and no more', got == [False, True, True, False], got)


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
    check('the search names no other book', 'OTHER' not in r.out, r.out)
    for tmp, args in ('one', ('--asin', ASIN)), ('two', ('--asin', 'B000TEST99')):
        (d / tmp).mkdir()
        run(d, 'passage_find.py', '--db', 'app.db', *args, TMPDIR=str(d / tmp))
        check(f'a search that {"finds" if tmp == "one" else "refuses"} a book leaves no copy of the database',
              not (d / 'db').exists() and not list((d / tmp).iterdir()), list((d / tmp).iterdir()))
    put(d / 'passages.json', {'passages': [{'paras': [t]} for x in texts for t in (x, '![A boat](images/boat.png)')]})
    r, got = find({**others, ASIN: spread(lengths)})
    check('passages with no letters do not count against the match', got is not None and '40 passages against' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [t]} for t in texts]})
    r, got = find(others)
    check('the search refuses where the book is missing', r.returncode == 1 and got is None and 'REFUSED' in r.out, r.out)
    best = max(int(line.split(':')[1].split()[0]) for line in r.out.splitlines() if 'match, best' in line)
    check('although a wrong book matches many lengths by chance', best >= 10, r.out)
    r, got = find({**others, ASIN: spread(lengths[::-1])})
    check('the same lengths in another order are refused', r.returncode == 1 and got is None, r.out)
    r, got = find({**others, ASIN: spread(lengths[:15] + [rng.randint(80, 900) for _ in range(25)])})
    check('a book that shares fewer than half the lengths is refused', r.returncode == 1 and got is None, r.out)
    r, got = find({**others, ASIN: spread([round(n * 1.04) + 2 for n in lengths])})
    check('lengths that are all 4% off are refused', r.returncode == 1 and got is None, r.out)
    for right, want in (20, 0), (19, 1):
        r, got = find({ASIN: spread(lengths[:right] + [5000] * 20)})
        check(f'{right} of 40 lengths ' + ('are enough' if not want else 'are too few'), r.returncode == want, r.out)
    r, got = find({**others, ASIN: spread(lengths), 'B000TEST08': spread(lengths)})
    check('two datasets that both beat chance are refused', r.returncode == 1 and got is None and 'more than one' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [t]} for t in texts[:3]]})
    r, got = find({**others, ASIN: spread(lengths)})
    check('three passages are too few to show a book, and the script says so', r.returncode == 1 and got is None
          and 'too few passages' in r.out and '--asin' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [t]} for t in texts[:7]]})
    r, got = find({ASIN: spread(lengths[:7])})
    check('seven matching passages are too few as well', r.returncode == 1 and got is None and 'too few passages' in r.out, r.out)
    find({**others, ASIN: spread(lengths)})
    r = run(d, 'passage_find.py', '--db', 'app.db', '--asin', ASIN)
    check('a known ASIN gives the positions with no search', r.returncode == 0
          and [tuple(x) for x in get(d / 'extents.json')['rows']] == spread(lengths), r.out)
    r = run(d, 'passage_find.py', '--db', 'app.db', '--asin', 'B000TEST99')
    check('an ASIN that the database lacks is refused', r.returncode == 1 and '0 datasets' in r.out, r.out)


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
    check('stored positions split highlights that touch, with no warning', got == [[t] for t in texts] and 'CHECK' not in r.out, r.out)
    moved = [rows[3][0], rows[3][1] + 8], [rows[4][0] + 8, rows[4][1]]
    put(d / 'extents.json', {'asin': ASIN, 'rows': [*rows[:3], *moved, *rows[5:]]})
    r = run(d, 'passage_split.py', 'stored')
    check('a highlight far from its stored length is reported', 'characters from its stored length' in r.out, r.out)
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
    for what in '$$x + 1$$', '![A boat](images/boat.png)':
        r, lines = pair(d, [[ONE[:-1], what, 'where ' + TWO]], [row(1, f'{ONE[:-1]} where {TWO}')])
        check(f'a sentence that runs through {what[:3]} is not', 'BREAK' not in lines, r.out + lines)
    r, lines = pair(d, [[ONE.replace('mill', 'rnill')]], [row(1, ONE)])
    check('a misread letter is listed as LETTERS', lines.startswith('LETTERS location 1'), r.out + lines)
    r, lines = pair(d, [['The rate is *r* × 10<sup>6</sup> at a cost of \\$5.']],
                    [row(1, 'The rate is r × 106 at a cost of $5.')])
    check('Markdown and raised digits are not differences', r.returncode == 0 and not lines, r.out + lines)
    r, lines = pair(d, [[ONE + ' ' + TWO]], [row(1, ONE[:40] + '…', True)])
    check('a truncated row is compared as far as it goes', r.returncode == 0 and not lines and '1 truncated' in r.out,
          r.out + lines)
    r, lines = pair(d, [[ONE.replace('waits', 'wa1ts') + ' ' + TWO]], [row(1, ONE[:40] + '…', True)])
    check('a misread letter inside a truncated row is listed', 'LETTERS' in lines, r.out + lines)
    cut = ONE[:40] + 'Q…'
    r, lines = pair(d, [[ONE + ' ' + TWO]], [row(1, cut, True)])
    check('so is one in its last letter', 'LETTERS' in lines, r.out + lines)
    r, lines = pair(d, [[ONE, TWO]], [row(1, f'{ONE} Lost. {TWO}')])
    check('a word missing at a paragraph break is listed', 'LETTERS' in lines and 'Lost' in lines, r.out + lines)
    r, lines = pair(d, [[ONE]], [row(1, ONE + '…', True)])
    check('a truncated row that the pages do not lengthen is reported', 'CHECK location 1' in r.out, r.out)
    put(d / 'passages.json', {'passages': [{'paras': [ONE + ' ' + FOUR]}]})
    r = run(d, 'passage_pair.py', 'export.json')
    check('a correction that is not split yet stops the pairing', r.returncode == 1 and 'changed after' in r.out, r.out)
    split(d, [[ONE], [THREE]], [row(1, ONE), row(2, THREE)])
    run(d, 'passage_pair.py', 'export.json')
    run(d, 'passage_notes.py', 'write', 'export.json', 'stale.md')
    put(d / 'passages.json', {'passages': [{'paras': [ONE]}, {'paras': [FOUR]}]})
    for how in 'write', 'check':
        r = run(d, 'passage_notes.py', how, 'export.json', 'stale.md')
        check(f'so does it stop the notes, with {how}', r.returncode == 1 and 'changed after' in r.out, r.out)
    split(d, [[ONE], [THREE]], [row(1, ONE), row(2, THREE)])
    put(d / 'export.json', export([row(1, ONE), row(2, FOUR)]))
    r = run(d, 'passage_pair.py', 'export.json')
    check('a highlight that opens unlike its row stops the pairing', r.returncode == 1 and 'highlight 2' in r.out, r.out)
    put(d / 'export.json', export([row(1, ONE), row(9, THREE)]))
    r = run(d, 'passage_pair.py', 'export.json')
    check('a location that changed after the split stops the pairing', r.returncode == 1 and 'highlight 2' in r.out, r.out)
    put(d / 'export.json', export([row(1, ONE)]))
    r = run(d, 'passage_pair.py', 'export.json')
    check('a different number of highlights stops the pairing', r.returncode == 1, r.out)


def test_notes(d):
    rows = [row('page 15', ONE[:30] + '…', True),
            row('page 15', TWO, note='Why there?\r\n\r\n- first: buy\r- second: sell', color='Blue'),
            row('page 1,016', None, hidden=True, note='  ')]
    pair(d, [[ONE + ' ' + TWO], [THREE, FOUR]], rows)
    out = d / 'notes.md'
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'notes.md', '--year', '1901')
    text = out.read_text(encoding='utf-8') if out.exists() else ''
    want = (f'### Page 15 · yellow · ↻ recovered\n\n> {ONE}\n\n### Page 15 · blue\n\n> {TWO}\n>\n'
            '> **Note:** Why there?\n>\n> - first: buy\n> - second: sell\n\n'
            f'### Page 1016 · yellow · ↻ recovered\n\n> {THREE}\n>\n> {FOUR}\n')
    check('the notes carry pages, colours, tags and notes', r.returncode == 0 and text.endswith(want), r.out + text)
    check('the notes say what the export cut and hid', 'cut off 1 ' in text and 'hid 1 entirely' in text and '1901' in text
          and 'page number' in text, text)
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'notes.md')
    check('notes already there are not overwritten', r.returncode == 1 and out.read_text(encoding='utf-8') == text, r.out)
    for name, bad, say in [
            ('a changed character', text.replace('the mill pond', 'the mill bond'), 'sections.json and'),
            ('a changed mark', text.replace('once, and', 'once. and'), 'sections.json and'),
            ('a paragraph joined to the next', text.replace(f'{THREE}\n>\n> ', f'{THREE} '), 'sections.json and'),
            ('a missing tag', text.replace(' · ↻ recovered', '', 1), 'the heading is'),
            ('a wrong colour', text.replace('· blue', '· pink'), 'the heading is'),
            ('a missing section', text.split('### Page 1016')[0].rstrip() + '\n', '2 sections in the notes'),
            ('a missing line of a note', text.replace('> - first: buy\n', ''), 'the export give'),
            ('a changed note', text.replace('Why there?', 'Why here?'), 'the export give'),
            ('no newline at the end', text.rstrip('\n'), 'one newline'),
            ('a line outside the quotation', text.replace(f'> {TWO}', f'Mine.\n\n> {TWO}'), 'the export give'),
            ('an image that is not there', text.rstrip() + '\n>\n> ![a boat](images/boat.png)\n', 'no image at'),
            ('a second newline at the end', text + '\n', 'one newline')]:
        put(out, bad)
        r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
        check(f'the check fails on {name}', r.returncode == 1 and say in r.out and bad != text, r.out)
    put(out, text)
    more = [{**r, 'note': 'Why here?'} if r['note'] and r['note'].strip() else r for r in rows]
    put(d / 'export.json', export(more))
    r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
    check('the check fails on a note that changed in the export', r.returncode == 1 and 'the export give' in r.out, r.out)
    put(d / 'export.json', export(rows))
    held = get(d / 'sections.json')
    put(d / 'sections.json', {**held, 'sections': held['sections'][:-1]})
    r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
    check('the check fails on a sections.json that lacks the last one', r.returncode == 1
          and '2 in sections.json' in r.out, r.out)
    put(d / 'sections.json', held)
    r = run(d, 'passage_notes.py', 'check', 'export.json', 'notes.md')
    check('the check passes on the notes as written', r.returncode == 0 and '3 sections match' in r.out, r.out)
    remark = '**Note:** ' + TWO
    pair(d, [[ONE, remark]], [row(1, ONE + ' Note: ' + TWO)])
    r = run(d, 'passage_notes.py', 'write', 'export.json', 'remark.md')
    check('a highlight that ends with a paragraph headed Note is not taken for the user\'s', r.returncode == 0, r.out)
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
    put(d / 'scrape.json', {'highlights': [{'loc': 1, 'text': ONE, 'truncated': False, 'hidden': False}]})
    database(d / 'app.db', {ASIN: spread([len(ONE)])})
    subprocess.run(['git', 'init', '-q', str(d)], check=True)
    for script, *args in [('passages.py', 'export.json'), ('passage_find.py',), ('passage_split.py', 'export', 'export.json'),
                          ('align_extents.py', ASIN, '--highlights', 'scrape.json', '--db', 'app.db'),
                          ('passage_split.py', 'stored'), ('passage_pair.py', 'export.json'),
                          ('passage_notes.py', 'write', 'export.json', 'notes.md')]:
        r = run(d, script, *args)
        check(f"{script} {' '.join(args[:1])} refuses to run inside a repository",
              r.returncode == 1 and 'inside a git repository' in r.out, r.out)


for test in (test_export_form, test_split_by_export, test_cuts, test_equations, test_lists_and_figures,
             test_hidden_rows, test_nothing_lost, test_database_copy, test_close, test_find,
             test_split_by_stored, test_pair, test_notes, test_outside_git):
    with tempfile.TemporaryDirectory() as folder:
        test(pathlib.Path(folder))
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(bool(failed))
