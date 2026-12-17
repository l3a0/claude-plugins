#!/usr/bin/env python3
"""Check receiver.py, hlmap.py, locmap.py, build_notes.py, finalize.py, safe_output.py, the skill's JavaScript, and what
align_extents.py, assemble.py, cutter.py, stitch.py and crop.swift do when a write fails, and that cutter.py reads a
newer capture.

The JavaScript is notebook_pages.js, extract_highlights.js, cjs.sh's in-page guard, and the reader's capture and sweep.

Every input is made up here, so no book text enters the repository. The JavaScript checks run the scripts
against a small DOM mock under JavaScriptCore's shell, `jsc`. They use macOS's built-in `jsc` unless the `JSC`
environment variable gives the absolute path of another, such as WebKitGTK's `/usr/bin/jsc` on Linux, which CI
uses. They skip where macOS's `jsc` is missing. A `jsc` that `JSC` names, or that `REQUIRE_JSC=1` asks for,
fails instead when it is missing.

    python3 skills/kindle-highlights/tests/test_scripts.py

Prints one line per check and exits non-zero when any fails.
"""
import json
import os
import pathlib
import re
import select
import shutil
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import zlib

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / 'scripts'
JSC = os.environ.get('JSC') or '/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc'
failed = []


def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok else f'  [{detail}]'))
    if not ok:
        failed.append(name)


def run(*args, cwd=None):
    return subprocess.run([sys.executable, '-I', *map(str, args)], cwd=cwd, capture_output=True, text=True)


# Runs a script with every os.stat of its output path failing as a faulty disk would.
DISK_ERROR = """import errno, os, runpy, sys
real, out = os.stat, sys.argv[1]
def stat(path, *args, **kwargs):
    if path == out:
        raise OSError(errno.EIO, 'injected disk error', path)
    return real(path, *args, **kwargs)
os.stat = stat
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


# Runs a script with a limit in bytes on every file it writes, so a longer write fails part way. Python ignores the
# signal the limit sends, so the write raises OSError instead. The script's folder goes on the path, as it does when
# Python runs a script itself.
SMALL_FILES = """import os, resource, runpy, sys
resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[1]),) * 2)
sys.argv = sys.argv[2:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


# Runs a script with ASCII as the encoding of what it prints, and of every open() and every program's output that is read
# as text and names none. It stands in for every locale that is not UTF-8, because ASCII stops on any character such a
# locale would garble. The defaults are changed here, because a locale of that kind need not be installed.
ASCII_LOCALE = """import builtins, os, runpy, subprocess, sys
real = open
def ascii_open(file, mode='r', buffering=-1, encoding=None, *args, **kwargs):
    return real(file, mode, buffering, encoding or (None if 'b' in mode else 'ascii'), *args, **kwargs)
builtins.open = ascii_open
class Popen(subprocess.Popen):
    def __init__(self, *args, text=None, encoding=None, **kwargs):
        super().__init__(*args, encoding=encoding or ('ascii' if text else None), **kwargs)
subprocess.Popen = Popen
sys.stdout.reconfigure(encoding='ascii', errors='strict')
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


# Runs a script, and records its child's options, the encoding the child is told to print in and the one its output is
# read in.
CHILD_ENCODING = """import os, runpy, subprocess, sys
record = sys.argv[1]
class Popen(subprocess.Popen):
    def __init__(self, args, encoding=None, env=None, **kwargs):
        open(record, 'w').write(f"{args[1:2]} {(env or {}).get('PYTHONIOENCODING')} {encoding}")
        super().__init__(args, encoding=encoding, env=env, **kwargs)
subprocess.Popen = Popen
sys.argv = sys.argv[2:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def check_failed_write(script, d, args, out, limit=300):
    """Run script over an earlier output with a write that fails part way, and check that the earlier output stays."""
    folder = (d / out).parent
    earlier, names = '# Earlier — Kindle Highlights\n' * 40, set(os.listdir(folder))
    (d / out).write_text(earlier)
    r = run('-c', SMALL_FILES, limit, SCRIPTS / script, *args, cwd=d)
    check(f'{script} exits non-zero on a write to {out} that failed part way', r.returncode != 0 and 'File too large' in
          r.stdout + r.stderr, f'exit {r.returncode}: {r.stderr or r.stdout}')
    check(f'{script} keeps the earlier {out} when a write fails', (d / out).read_text() == earlier,
          f'{(d / out).stat().st_size} bytes left')
    check(f'{script} leaves no temporary file when a write to {out} fails',
          set(os.listdir(folder)) <= names | {(d / out).name}, set(os.listdir(folder)) - names)


def check_cut_short(script, d, args, out):
    """Run script once to learn the size of its output, then check a write that stops 10 bytes short of it.

    Only the last bytes of such a write fail, and they leave Python's buffer when the file closes. So a script that
    never closes the file reports the error too late to change its exit code.
    """
    r = run('-c', SMALL_FILES, 1 << 30, SCRIPTS / script, *args, cwd=d)
    size = (d / out).stat().st_size if (d / out).exists() else 0
    check(f'{script} writes {out}', r.returncode == 0 and size > 10, r.stderr or r.stdout)
    check_failed_write(script, d, args, out, limit=max(size - 10, 0))


def check_inputs_kept(script, d, inputs):
    """Run script with --force and each input as the output, under a second name, and check that the input survives.

    A hard link and a symlink are second names on every filesystem. A change of case is one only where the filesystem
    ignores case, as macOS does by default and CI's Linux runner does not, so that check skips there. Each second name
    is removed before the next is tried, so each is tested alone.
    """
    for name in inputs:
        before, link = (d / name).read_bytes(), d / 'second_name'
        other_case = str(pathlib.Path(name).with_name(pathlib.Path(name).name.swapcase()))
        for kind, out in (('hard link', link.name), ('symlink', link.name), ('change of case', other_case)):
            if kind == 'hard link':
                os.link(d / name, link)
            elif kind == 'symlink':
                link.symlink_to(d / name)
            elif not (d / out).exists():
                print(f'skip {script} on a {kind} of {name}: this filesystem respects case')
                continue
            r = run(SCRIPTS / script, *inputs, out, '--force', cwd=d)
            check(f'{script} refuses to write over a {kind} of {name}', r.returncode != 0
                  and 'over an input' in r.stderr and (d / name).read_bytes() == before, r.stderr or r.stdout)
            (d / name).write_bytes(before)
            link.unlink(missing_ok=True)
        os.link(d / name, link)
        r = run('-c', DISK_ERROR, link.name, SCRIPTS / script, *inputs, link.name, '--force', cwd=d)
        check(f'{script} stops on a disk error while comparing the output with {name}', r.returncode != 0
              and 'injected disk error' in r.stderr and (d / name).read_bytes() == before, r.stderr or r.stdout)
        (d / name).write_bytes(before)
        link.unlink()
    r = run(SCRIPTS / script, 'missing.txt', inputs[1], './missing.txt', cwd=d)
    check(f'{script} refuses an output named as an input that does not exist yet',
          r.returncode != 0 and 'over an input' in r.stderr, r.stderr)
    (d / 'old_output').write_text('an earlier run')
    r = run(SCRIPTS / script, 'missing.txt', inputs[1], 'old_output', cwd=d)
    check(f'{script} compares an existing output with a missing input without a traceback',
          r.returncode != 0 and 'old_output exists' in r.stderr, r.stderr)


PAGES = """===== pdf 1 | front =====
Contents
Sandwich Integration Strategy Overview
===== pdf 2 | p. 10 =====
The first chapter opens with a long sentence about building software carefully and slowly.
===== pdf 3 | p. 11 =====
Sandwich Integration Strategy Overview
Some body text here.
===== pdf 4 | p. 12 =====
Sandwich Integration Strategy Overview appears again as a running head.
===== pdf 5 | p. 13 =====
The last chapter closes with another long sentence about shipping software on time.
[margin] An epigraph that sits only in the margin column of this page, said by somebody.
===== pdf 6 | p. 14 =====
Body text on the final page.
"""
HIGHLIGHTS = {'highlights': [
    {'loc': 100, 'text': 'The first chapter opens with a long sentence about building software', 'note': ''},
    {'loc': 110, 'text': 'Sandwich Integration Strategy Overview', 'note': ''},
    {'loc': 120, 'text': 'The last chapter closes with another long sentence about shipping software', 'note': ''},
    {'loc': 125, 'text': 'An epigraph that sits only in the margin column of this page', 'note': '', 'truncated': True},
    {'loc': 130, 'text': None, 'hidden': True, 'note': ''},
    {'loc': 140, 'text': 'on time', 'note': ''},
]}


def test_hlmap(d):
    (d / 'book_pages.txt').write_text(PAGES)
    (d / 'hl.json').write_text(json.dumps(HIGHLIGHTS))
    r = run(SCRIPTS / 'hlmap.py', 'book_pages.txt', 'hl.json', cwd=d)
    check('hlmap runs', r.returncode == 0, r.stderr)
    out = {x['loc']: x for x in json.loads((d / 'highlights_pages.json').read_text())}
    check('hlmap maps a unique highlight to its page', out[100]['page'] == 'p. 10', out[100])
    check('hlmap keeps a repeated heading off the table of contents',
          out[110]['page'] == 'p. 11' and out[110].get('also') == ['p. 12'], out[110])
    check('hlmap finds a highlight in margin text only', out[125]['page'] == 'p. 13' and out[125].get('margin'), out[125])
    check('hlmap carries the truncated flag', out[125]['truncated'] is True, out[125])
    check('hlmap leaves a hidden highlight unmatched', out[130]['page'] == '?' and out[130]['hidden'], out[130])
    check('hlmap never tries a window under 18 characters', out[140]['page'] == '?', out[140])
    check('hlmap prints its counts', 'mapped 4 of 6' in r.stdout, r.stdout)
    r = run(SCRIPTS / 'hlmap.py', 'book_pages.txt', 'hl.json', cwd=d)
    check('hlmap refuses to replace an existing output', r.returncode != 0 and 'exists' in r.stderr, r.stderr)
    r = run(SCRIPTS / 'hlmap.py', 'book_pages.txt', 'hl.json', 'hl.json', '--force', cwd=d)
    check('hlmap refuses to write over an input even with --force',
          r.returncode != 0 and json.loads((d / 'hl.json').read_text()) == HIGHLIGHTS, r.stderr)
    r = run(SCRIPTS / 'hlmap.py', 'book_pages.txt', 'hl.json', '--force', cwd=d)
    check('hlmap replaces an existing output with --force', r.returncode == 0, r.stderr)
    check_inputs_kept('hlmap.py', d, ['book_pages.txt', 'hl.json'])
    check_failed_write('hlmap.py', d, ['book_pages.txt', 'hl.json', '--force'], 'highlights_pages.json')


BOOK = """front matter before the first screen
===== b0 | Page 1 of 6 =====
alpha alpha opening screen with the first highlighted passage of the book here
===== b1 | Page 2 of 6 =====
second screen says a recurring phrase that the author repeats later in the book verbatim
===== b2 | Page 3 of 6 =====
third screen carries the second highlighted passage about something quite different
===== b3 | Page 4 of 6 =====
fourth screen carries the third highlighted passage about yet another different subject
===== b4 | Page 5 of 6 =====
fifth screen repeats a recurring phrase that the author repeats later in the book verbatim and more
===== b5 | Page 6 of 6 =====
sixth screen is the last one with the closing highlighted passage of the whole book
"""
LOC_HL = {'highlights': [
    {'loc': 10, 'text': 'opening screen with the first highlighted passage of the book'},
    {'loc': 30, 'text': 'the second highlighted passage about something quite different'},
    {'loc': 40, 'text': 'the third highlighted passage about yet another different subject'},
    {'loc': 50, 'text': 'a recurring phrase that the author repeats later in the book verbatim'},
    {'loc': 60, 'text': 'the closing highlighted passage of the whole book'},
]}


def test_locmap(d):
    (d / 'book.txt').write_text(BOOK)
    (d / 'pages').mkdir()
    (d / 'pages' / 'B000TEST01_highlights.json').write_text(json.dumps(LOC_HL))
    r = run(SCRIPTS / 'locmap.py', cwd=d)
    check('locmap finds the highlights under pages/ with no arguments', r.returncode == 0, r.stderr)
    out = (d / 'book_loc.txt').read_text()
    heads = re.findall(r'(?m)^===== (b\d) \| .*\| Location (~?\d+) =====$', out)
    check('locmap keeps the pins that rise and drops the earlier repeat',
          heads == [('b0', '10'), ('b1', '~20'), ('b2', '30'), ('b3', '40'), ('b4', '~50'), ('b5', '60')], heads)
    check('locmap reports the dropped pin', '1 pins dropped' in r.stdout and 'location 50' in r.stdout, r.stdout)
    check('locmap keeps text before the first header', out.startswith('front matter before the first screen\n'), out[:60])
    r = run(SCRIPTS / 'locmap.py', cwd=d)
    check('locmap refuses to replace an existing output', r.returncode != 0 and 'exists' in r.stderr, r.stderr)
    r = run(SCRIPTS / 'locmap.py', 'book.txt', 'pages/B000TEST01_highlights.json', 'book.txt', '--force', cwd=d)
    check('locmap refuses to write over an input', r.returncode != 0 and (d / 'book.txt').read_text() == BOOK, r.stderr)
    check_inputs_kept('locmap.py', d, ['book.txt', 'pages/B000TEST01_highlights.json'])
    check_failed_write('locmap.py', d, ['--force'], 'book_loc.txt')
    (d / 'odd.txt').write_text(BOOK.replace('===== b3 | Page 4', '===== b3 extra | Page 4'))
    r = run(SCRIPTS / 'locmap.py', 'odd.txt', 'pages/B000TEST01_highlights.json', 'odd_loc.txt', cwd=d)
    check('locmap stops on a header it cannot parse', r.returncode != 0 and 'header-like' in r.stderr, r.stderr)


# Ten characters of the second highlight were cut, and the third is hidden. Their full texts are invented too.
SCRAPE = {'book': {'title': 'A Made-up Book', 'author': 'Nobody', 'asin': 'B000TEST02'}, 'highlights': [
    {'loc': 10, 'color': 'yellow', 'text': 'A whole highlight.', 'note': '', 'truncated': False, 'hidden': False},
    {'loc': 20, 'color': 'yellow', 'text': 'The opening of one…', 'note': '', 'truncated': True, 'hidden': False},
    {'loc': 30, 'color': 'blue', 'text': None, 'note': '', 'truncated': True, 'hidden': True},
]}
RECOVERED = {'20': 'that was cut.', '30': 'A hidden highlight — recovered.'}


def refused(d, script, out, name, *args):
    """Run script with out as its output, and check that it refuses, with and without --force, and that the file called
    name keeps its bytes."""
    before = (d / name).read_bytes()
    for force in ([], ['--force']):
        r = run(SCRIPTS / script, *args, *force, cwd=d)
        check(f'{script} refuses {out} as its output{" even with --force" * len(force)}, which would replace {name}',
              r.returncode != 0 and 'refusing to write' in r.stderr and (d / name).read_bytes() == before,
              r.stderr or r.stdout)
        (d / name).write_bytes(before)


def test_build_notes(d):
    (d / 'hl.json').write_text(json.dumps(SCRAPE))
    (d / 'completions.json').write_text(json.dumps(RECOVERED))
    for force in ([], ['--force']):
        r = run(SCRIPTS / 'build_notes.py', 'hl.json', 'out/notes.md', 'completions.json', *force, cwd=d)
        check('build_notes writes the notes, and again over its own output with --force', r.returncode == 0
              and 'recovered=2 pending=0' in r.stdout, r.stderr)
    notes = (d / 'out' / 'notes.md').read_text(encoding='utf-8')
    check('build_notes joins a recovered ending and fills a hidden highlight',
          '> The opening of one that was cut.\n' in notes and '> A hidden highlight — recovered.\n' in notes, notes)
    for typed in (notes, notes + 'typed by hand\n'):
        (d / 'out' / 'notes.md').write_text(typed, encoding='utf-8')
        r = run(SCRIPTS / 'build_notes.py', 'hl.json', 'out/notes.md', 'completions.json', cwd=d)
        check('build_notes keeps earlier notes without --force', r.returncode != 0 and 'pass --force' in r.stderr
              and (d / 'out' / 'notes.md').read_text(encoding='utf-8') == typed, r.stderr or r.stdout)
    (d / 'out' / 'notes.md').write_text(notes, encoding='utf-8')
    os.link(d / 'hl.json', d / 'second_name')
    for out, name in (('hl.json', 'hl.json'), ('second_name', 'hl.json'), ('completions.json', 'completions.json')):
        refused(d, 'build_notes.py', out, name, 'hl.json', out, 'completions.json')
    # With <out.md> left out, the completions file sits in its place and is no longer named as an input.
    refused(d, 'build_notes.py', 'completions.json with no <out.md>', 'completions.json', 'hl.json', 'completions.json')
    r = run(SCRIPTS / 'build_notes.py', 'hl.json', 'out/notes.md', 'missing.json', '--force', cwd=d)
    check('build_notes stops on a completions file that is missing, and keeps the earlier notes', r.returncode != 0
          and 'missing.json' in r.stderr and (d / 'out' / 'notes.md').read_text(encoding='utf-8') == notes, r.stdout)
    (d / 'empty.md').touch()
    r = run(SCRIPTS / 'build_notes.py', 'hl.json', 'empty.md', cwd=d)
    check('build_notes writes over an empty file', r.returncode == 0, r.stderr)
    (d / 'odd.json').write_text(json.dumps(dict(SCRAPE, book={'title': 'A title\nover two lines'})))
    for _ in range(2):
        r = run(SCRIPTS / 'build_notes.py', 'odd.json', 'odd.md', '--force', cwd=d)
    check('build_notes knows its own notes under a title with a line break', r.returncode == 0, r.stderr)
    (d / 'vault.md').write_text('# My vault\n\ntyped by hand\n\n# A title — Kindle Highlights\n', encoding='utf-8')
    refused(d, 'build_notes.py', 'a file that holds the heading further down', 'vault.md', 'hl.json', 'vault.md')
    (d / 'vault.md').write_text('# A title — Kindle Highlights, my own thoughts\n', encoding='utf-8')
    refused(d, 'build_notes.py', 'a file with more words in the heading', 'vault.md', 'hl.json', 'vault.md')
    if (d / 'HL.JSON').exists():
        refused(d, 'build_notes.py', 'HL.JSON', 'hl.json', 'hl.json', 'HL.JSON')
    else:
        print('skip build_notes.py on a change of case: this filesystem respects case')
    check_failed_write('build_notes.py', d, ['hl.json', 'notes.md', 'completions.json', '--force'], 'notes.md')


def test_finalize(d):
    (d / 'pages').mkdir()
    scrape = d / 'pages' / 'B000TEST02_highlights.json'
    scrape.write_text(json.dumps(SCRAPE))
    (d / 'completions.json').write_text(json.dumps(RECOVERED))
    (d / 'loc_fixes.json').write_text(json.dumps({'20': [['was cut', 'was cut off']]}))
    (d / 'approx.json').write_text('[30]')
    (d / 'aligned.json').write_text(json.dumps({'book': SCRAPE['book'], 'highlights': [
        dict(h, start=0, end=len(full) - 1) for h, full in zip(SCRAPE['highlights'][1:], (
            'The opening of one that was cut off.', RECOVERED['30']))]}))
    for out, force in (('new/notes.md', []), ('notes.md', []), ('notes.md', ['--force'])):
        r = run(SCRIPTS / 'finalize.py', out, '--strict', *force, cwd=d)
        check(f'finalize writes {" ".join([out, *force])}', r.returncode == 0
              and 'sections 3 unique 3' in r.stdout and '  QA ' not in r.stdout, r.stderr or r.stdout)
    notes = (d / 'notes.md').read_text(encoding='utf-8')
    check('finalize applies a location fix and tags an approximate span', 'that was cut off.' in notes
          and '### Location 30 · blue · ↻ recovered · ≈ approximate' in notes, notes)
    (d / 'notes.md').write_text(notes + 'typed by hand\n', encoding='utf-8')
    (d / 'completions_final.json').write_text('{}')
    r = run(SCRIPTS / 'finalize.py', 'notes.md', cwd=d)
    check('finalize keeps earlier notes without --force, and writes nothing', r.returncode != 0
          and 'pass --force' in r.stderr and (d / 'completions_final.json').read_text() == '{}'
          and (d / 'notes.md').read_text(encoding='utf-8') == notes + 'typed by hand\n', r.stderr or r.stdout)
    (d / 'overrides.json').write_text('{"20": "typed by hand"}')
    for name in ('completions.json', 'loc_fixes.json', 'approx.json', 'aligned.json', 'completions_final.json',
                 'pages/B000TEST02_highlights.json', 'overrides.json'):
        refused(d, 'finalize.py', name, name, name)
    if (d / 'COMPLETIONS.json').exists():
        refused(d, 'finalize.py', 'COMPLETIONS.json', 'completions.json', 'COMPLETIONS.json')
    else:
        print('skip finalize.py on a change of case: this filesystem respects case')
    (d / 'hl2.json').write_bytes(scrape.read_bytes())
    refused(d, 'finalize.py', 'the file --highlights names', 'hl2.json', 'hl2.json', '--highlights', 'hl2.json')
    (d / 'completions_final.json').unlink()
    (d / 'completions_final.json').symlink_to('overrides.json')
    refused(d, 'finalize.py', 'a completions_final.json that links to overrides.json', 'overrides.json', 'fresh.md')
    (d / 'completions_final.json').unlink()
    os.link(d / 'completions.json', d / 'completions_final.json')
    refused(d, 'finalize.py', 'a completions_final.json linked to completions.json', 'completions.json', 'fresh.md')
    (d / 'completions_final.json').unlink()
    (d / 'completions_final.json').write_bytes(scrape.read_bytes())
    refused(d, 'finalize.py', 'a completions_final.json that --highlights names', 'completions_final.json', 'fresh.md',
            '--highlights', 'completions_final.json')
    (d / 'completions_final.json').unlink()
    for out in ('completions_final.json', 'COMPLETIONS_FINAL.json'):
        r = run(SCRIPTS / 'finalize.py', out, cwd=d)
        check(f'finalize refuses {out} as its output when no run has written it yet', r.returncode != 0
              and 'refusing to write' in r.stderr and not (d / out).exists(), r.stderr or r.stdout)
    run(SCRIPTS / 'finalize.py', 'notes.md', '--force', cwd=d)
    check_failed_write('finalize.py', d, ['notes.md', '--force'], 'notes.md')
    check_failed_write('finalize.py', d, ['notes.md', '--force'], 'completions_final.json', limit=50)
    (d / 'notes.md').write_text(notes, encoding='utf-8')
    kept = lambda: (d / 'notes.md').read_text(encoding='utf-8') == notes
    for name, text, args in (('approx.json', '[30, 10]', []), ('loc_fixes.json', '{"20": [["no such", "x"]]}', ['--strict'])):
        good, final = (d / name).read_text(), (d / 'completions_final.json').read_bytes()
        (d / name).write_text(text)
        r = run(SCRIPTS / 'finalize.py', 'notes.md', '--force', *args, cwd=d)
        check(f'finalize keeps the earlier notes when it stops on {name}', r.returncode != 0 and kept()
              and name in r.stderr, r.stderr or r.stdout)
        check('finalize writes nothing when --strict stops it', not args or (d / 'completions_final.json').read_bytes() == final)
        (d / name).write_text(good)
    # The approximate tags make finalize's own write longer than build_notes' write, so this limit fails only the second.
    run(SCRIPTS / 'finalize.py', 'notes.md', '--force', cwd=d)
    run(SCRIPTS / 'build_notes.py', scrape, 'untagged.md', 'completions_final.json', cwd=d)
    size = (d / 'untagged.md').stat().st_size
    r = run('-c', SMALL_FILES, size, SCRIPTS / 'finalize.py', 'notes.md', '--force', cwd=d)
    check('finalize exits non-zero when only its own write fails, and keeps the earlier notes',
          r.returncode != 0 and 'File too large' in r.stderr and 'build_notes.py failed' not in r.stderr
          and kept(), r.stderr or r.stdout)
    r = run('-c', CHILD_ENCODING, d / 'child_encoding', SCRIPTS / 'finalize.py', 'notes.md', '--force', cwd=d)
    told = (d / 'child_encoding').read_text()
    check('finalize has build_notes print the encoding it reads, with no option that changes its arguments',
          r.returncode == 0 and told == f"{[str(SCRIPTS / 'build_notes.py')]} utf-8 utf-8", r.stderr or told)
    scrape.unlink()
    r = run(SCRIPTS / 'finalize.py', 'notes.md', '--force', cwd=d)
    check('finalize stops when build_notes fails rather than check the earlier notes', r.returncode != 0
          and 'build_notes.py failed' in r.stderr and '--- QA' not in r.stdout
          and (d / 'notes.md').read_text(encoding='utf-8') == notes, r.stdout)


def test_write_text(d):
    sys.path.insert(0, str(SCRIPTS))
    from safe_output import write_text
    out, link = d / 'out.txt', d / 'link.txt'
    write_text(out, 'new —')
    plain = d / 'plain.txt'
    plain.write_text('x')
    check('write_text gives a new file the mode open() gives', out.stat().st_mode == plain.stat().st_mode)
    out.chmod(0o640)
    link.symlink_to(out)
    write_text(link, 'through the link')
    check('write_text writes through a symlink and keeps the mode', link.is_symlink()
          and out.read_text() == 'through the link' and stat.S_IMODE(out.stat().st_mode) == 0o640)
    out.chmod(0o440)
    if os.access(out, os.W_OK):
        print('skip write_text on a read-only output: this user may write to any file')
    else:
        try:
            write_text(out, 'replaced')
            kept = False
        except PermissionError:
            kept = out.read_text() == 'through the link'
        check('write_text refuses an output the user made read-only', kept)
    os.symlink('nope/../n.md', d / 'lost.md')
    for script, args, name in (('build_notes.py', ['h.json', 'nope/../n.md'], 'n.md'),
                               ('hlmap.py', ['b.txt', 'h.json', 'nope/../n.json'], 'n.json'),
                               ('locmap.py', ['l.txt', 'l.json', 'nope/../n.txt'], 'n.txt'),
                               ('build_notes.py', ['h.json', 'lost.md'], 'n.md')):
        for path, text in (('h.json', json.dumps(SCRAPE)), ('b.txt', PAGES), ('l.txt', BOOK), ('l.json', json.dumps(LOC_HL)),
                           (name, 'earlier')):
            (d / path).write_text(text)
        r = run(SCRIPTS / script, *args, cwd=d)
        check(f'{script} writes nothing through a folder that does not exist, to {args[-1]}', r.returncode != 0
              and (d / name).read_text() == 'earlier', r.stderr or r.stdout)
    taken = d / f'fresh.txt.{os.getpid()}.tmp'
    taken.write_text('someone else')
    try:
        write_text(d / 'fresh.txt', 'text')
        kept = False
    except FileExistsError:
        kept = taken.read_text() == 'someone else'
    check('write_text never replaces or deletes a file that holds its temporary name', kept)
    r = run('-c', f'import sys; sys.path.insert(0, {str(SCRIPTS)!r})\n'
            "from safe_output import write_text; write_text('/dev/stdout', 'to the pipe')", cwd=d)
    check('write_text writes straight to a pipe', r.stdout == 'to the pipe', r.stderr)


def test_align_extents(d):
    highlights = [{'loc': n, 'text': f'{n} ' + 'invented words ' * 40, 'truncated': False, 'hidden': False}
                  for n in range(100, 140)]
    (d / 'hl.json').write_text(json.dumps({'book': {'title': 'A title'}, 'highlights': highlights}))
    db = sqlite3.connect(d / 'app.db')
    db.execute('create table server_view (annotation_id, serialized_payload, dataset_id)')
    for h in highlights:
        start = h['loc'] * 1000
        db.execute('insert into server_view values (?, ?, ?)', (str(h['loc']), json.dumps(
            {'type': 'HIGHLIGHT', 'start_position': {'shortPosition': start},
             'end_position': {'shortPosition': start + len(h['text']) - 1}}), 'B000TEST03'))
    db.commit()
    db.close()
    # The script copies the database before it writes, so the output must be the larger file for the limit to reach it.
    check_cut_short('align_extents.py', d, ['B000TEST03', '--highlights', 'hl.json', '--db', 'app.db'], 'aligned.json')


WORDS = 'invent\u00e9\u2019s word'  # what the stand-in OCR program reads, with two characters outside ASCII


def fake_vision(d):
    """Put stand-ins for the two compiled Swift programs in the run directory, so no check needs swiftc or Vision.

    Each prints one made-up line, and exits 0 even when that write fails, as Swift's print does.
    """
    (d / 'bin').mkdir()
    (d / 'pages').mkdir()
    ocr = {'text': WORDS, 'x0': 0.1, 'x1': 0.4, 'y0': 0.1, 'y1': 0.12, 'words': [
        {'t': t, 'x0': x, 'x1': x + 0.1, 'y0': 0.1, 'y1': 0.12} for t, x in zip(WORDS.split(), (0.1, 0.25))]}
    crop = {'x0': 0, 'y0': 0, 'w': 100, 'h': 100, 'W': 100, 'H': 100}
    for name, out in (('ocr_words', ocr), ('crop', crop)):
        (d / 'bin' / name).write_text(f"#!/bin/sh\ntrap '' XFSZ\necho '{json.dumps(out, ensure_ascii=False)}'\nexit 0\n",
                                      encoding='utf-8')
        (d / 'bin' / name).chmod(0o755)
    (d / 'pages' / 's000.png').write_bytes(b'')
    (d / 'pages' / 's000.json').write_text(json.dumps({'label': 'Page 1', 'rects': [
        {'tok': '10/23', 'x': 0.08, 'y': 0.09, 'w': 0.34, 'h': 0.04, 'hcss': 20}]}))


def test_cutter(d):
    fake_vision(d)
    check_cut_short('cutter.py', d, ['s000'], 'pages/s000.cut.json')
    one = f'import sys\nsys.path.insert(0, {str(SCRIPTS)!r})\nimport cutter\n'
    for call, out in (("cutter.recut('s000', '10/23')", 'recut_s000_10-23.json'),
                      ("cutter.ocr('s000')", 's000.ocr.jsonl')):
        # A later run reads both files instead of repeating the OCR, so a failed write must leave none behind.
        (d / 'pages' / out).unlink(missing_ok=True)
        (d / 'one.py').write_text(one + call)
        names = set(os.listdir(d / 'pages'))
        r = run('-c', SMALL_FILES, 20, d / 'one.py', cwd=d)
        check(f'cutter exits non-zero on a write to {out} that failed part way', r.returncode != 0
              and 'File too large' in r.stderr, f'exit {r.returncode}: {r.stderr}')
        check(f'cutter leaves no part of {out} when a write fails', set(os.listdir(d / 'pages')) == names,
              set(os.listdir(d / 'pages')) - names)
        r = run(d / 'one.py', cwd=d)
        check(f'cutter writes {out} on the next run', r.returncode == 0 and WORDS in
              (d / 'pages' / out).read_text(encoding='utf-8'), r.stderr)
    (d / 'pages' / 's000.ocr.jsonl').unlink()
    (d / 'bin' / 'ocr_words').write_text('#!/bin/sh\necho "{}"\nexit 3\n')
    r = run(d / 'one.py', cwd=d)
    check('cutter exits non-zero when the OCR program fails, and leaves none of its rows', r.returncode != 0
          and 'CalledProcessError' in r.stderr and not (d / 'pages' / 's000.ocr.jsonl').exists(), r.stderr)


def test_cutter_recapture(d):
    """A capture newer than its cached OCR is read again, and one that is not newer is not."""
    fake_vision(d)
    pages = d / 'pages'
    (d / 'one.py').write_text(f'import sys\nsys.path.insert(0, {str(SCRIPTS)!r})\nimport cutter\n'
                              "print(cutter.ocr('s000')[0]['text'], '|', cutter.recut('s000', '10/23')['lines'])\n")

    def read(word, png, meta, cache=2000):
        """Make the stand-in OCR read word, age the files to the given times, and return what the cutter reports."""
        program = d / 'bin' / 'ocr_words'
        program.write_text(re.sub(r'(invent|second|third|fourth)', word, program.read_text(encoding='utf-8')), encoding='utf-8')
        for f in [*pages.glob('*.ocr.jsonl'), *pages.glob('recut_*.json')]:
            os.utime(f, (cache, cache))
        for name, when in (('s000.png', png), ('s000.json', meta)):
            if (pages / name).exists():
                os.utime(pages / name, (when, when))
        r = run(d / 'one.py', cwd=d)
        return r.stdout if r.returncode == 0 else r.stderr

    first = read('invent', 1000, 1000)
    check('cutter reads a new capture', first.count('invent') == 2, first)
    for when in (1000, 2000):  # the cache is dated 2000, so a capture as old as its cache is not newer
        out = read('second', when, when)
        check(f'cutter reuses the cached OCR of a capture dated {when}', out.count('invent') == 2, out)
    out = read('second', 3000, 1000)
    check('cutter.ocr and recut read a recaptured screen again', out.count('second') == 2 and 'invent' not in out, out)
    out = read('third', 1000, 3000)
    check('recut reads the band again when only the rects are newer', out.count('second') == 1 and out.count('third') == 1, out)
    (pages / 's000.png').unlink()
    out = read('fourth', 1000, 1000)
    check('cutter still reads the cache when the capture is gone', out.count('second') == 1 and out.count('third') == 1, out)


# Runs receiver.py on a free port, whichever server class it uses, so the test never meets a real receiver on 8931. It
# prints the host the script asked for and the port it got, once the server listens. A second argument limits every file
# it writes to that many bytes, so a longer write fails.
RECEIVER = """import resource, runpy, socketserver, sys
server = socketserver.TCPServer
real_bind, real_activate = server.server_bind, server.server_activate
def bind(self):
    self.server_address = (self.server_address[0], 0)
    real_bind(self)
def activate(self):
    real_activate(self)
    print(*self.server_address, flush=True)
server.server_bind, server.server_activate = bind, activate
if len(sys.argv) > 2:
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[2]),) * 2)
runpy.run_path(sys.argv[1], run_name='__main__')
"""
READER = 'https://read.amazon.com'


def test_receiver(d):
    pages = d / 'pages'

    def start(*limit):
        p = subprocess.Popen([sys.executable, '-I', '-c', RECEIVER, str(SCRIPTS / 'receiver.py'), *map(str, limit)],
                             cwd=d, stdout=subprocess.PIPE, stderr=open(d / 'stderr', 'w'), text=True)
        if not select.select([p.stdout], [], [], 20)[0]:
            p.kill()
            sys.exit('receiver.py did not start within 20 seconds')
        host, port = p.stdout.readline().split()
        return p, host, int(port)

    printed_before = [0]  # how many lines the receiver had printed when the last request was sent

    def post(path, body, origin=READER, length=None, method='POST'):
        """Send one request, saying the body is length bytes long. Return the status, the reply's text and its headers.

        A status of 0 is a connection dropped with no answer.
        """
        printed_before[0] = len((d / 'stderr').read_text().splitlines())
        head = f'{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n' + (f'Origin: {origin}\r\n' if origin else '')
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=20) as s:
                s.sendall(f'{head}Content-Length: {len(body) if length is None else length}\r\n\r\n'.encode() + body)
                s.shutdown(socket.SHUT_WR)
                reply = b''.join(iter(lambda: s.recv(65536), b'')).decode()
        except OSError as e:
            return 0, str(e), ''
        headers, _, text = reply.partition('\r\n\r\n')
        return int(headers.split()[1]) if headers else 0, text, headers

    def held():
        return {f.name: f.read_bytes() for f in pages.iterdir()}

    def readable(r, name):
        """Whether the page may read the answer r, and the receiver printed it since the request was sent."""
        new = (d / 'stderr').read_text().splitlines()[printed_before[0]:]
        return f'Access-Control-Allow-Origin: {READER}' in r[2] and any(x.startswith(f'answered {r[0]}: {name} ') for x in new)

    p, host, port = start()
    try:
        check('receiver binds 127.0.0.1', host == '127.0.0.1', host)
        r = post('/page?name=b100.png', b'first')
        check('receiver saves a capture', r[:2] == (200, 'saved b100.png 5') and held() == {'b100.png': b'first'}, (r, held()))
        # A real capture is far larger than one read from the socket, and an answer sent before the whole body is read
        # reaches the page as a dropped connection.
        for name, body in (('b100.png', b'second, longer'), ('b100', b'x' * 5_000_000)):
            r = post('/page?name=' + name, body)
            check(f'receiver answers 409 to a second POST of {len(body)} bytes to {name} and keeps the first capture',
                  r[0] == 409 and 'b100.png already exists' in r[1] and held() == {'b100.png': b'first'}, (r, held()))
            check(f'the page can read the 409 to {name}, and the receiver prints it', readable(r, 'b100.png'), r)
        r = post('/json?name=b100', b'{}')
        check('receiver saves the JSON beside a PNG of the same name', r[0] == 200 and held().get('b100.json') == b'{}', r)
        r = post('/json?name=b100', b'{"a": 1}')
        check('receiver answers 409 to a second JSON', r[0] == 409 and held()['b100.json'] == b'{}', r)
        before = held()
        for what, body, length in (('a cut-short', b'part', 100), ('an empty', b'', 0)):
            r = post('/page?name=b101', body, length=length)
            check(f'receiver answers 400 to {what} body and saves nothing', r[0] == 400 and held() == before
                  and readable(r, 'b101.png'), (r, held()))
        (pages / 'b101.png.part').write_bytes(b'left by a receiver killed part way')
        r = post('/page?name=b101', b'whole')
        check('the same name can be posted again after a capture that failed',
              r[0] == 200 and held() == {**before, 'b101.png': b'whole'}, (r, held()))
        before = held()
        for origin in ('https://evil.example', READER + '.evil.example', None):
            r = post('/page?name=b102', b'x', origin=origin)
            check(f'receiver refuses Origin {origin}', r[0] == 403 and held() == before, r)
        check('receiver answers the preflight from the reader', post('/page', b'', method='OPTIONS')[0] == 204)
        r = post('/page?name=../../b103', b'x')
        check('receiver keeps a name with a path in it inside pages/', r[0] == 200 and (pages / 'b103.png').exists()
              and not list(d.glob('b103*')) and not list(d.parent.glob('b103*')), r)
        (pages / 'b104.png').symlink_to(d / 'outside.png')
        r = post('/page?name=b104', b'x')
        check('receiver refuses a name that links outside pages/', r[0] == 400 and not (d / 'outside.png').exists(), r)
        (pages / 'b104.png').unlink()
        (d / 'outside.png').write_bytes(b'not a capture')
        (pages / 'b104.png.part').symlink_to(d / 'outside.png')
        r = post('/page?name=b104', b'x')
        check('receiver writes through no link left under the .part name', r[0] == 200 and not (pages / 'b104.png').is_symlink()
              and (d / 'outside.png').read_bytes() == b'not a capture' and held()['b104.png'] == b'x', r)
        (pages / 'b105.png.part').mkdir()
        r = post('/page?name=b105', b'x')
        check('receiver answers 500 when it cannot clear the .part name', r[0] == 500 and readable(r, 'b105.png'), r)
        (pages / 'b105.png.part').rmdir()
        for _ in range(2):
            r = post('/page?name=%1b[31m%0d%07', b'x')
        printed = r[1] + (d / 'stderr').read_text()
        check('a name with control characters reaches neither the reply nor the terminal as sent', r[0] == 409
              and not re.search(r'[\x00-\x09\x0b-\x1f]', printed), repr(printed))
    finally:
        p.kill()
        p.wait()
    before = held()
    p, host, port = start(1000)
    try:
        r = post('/page?name=b105', b'x' * 2000)
        check('receiver answers 500 to a write that fails and leaves no file', r[0] == 500 and 'b105.png not saved' in r[1]
              and held() == before and readable(r, 'b105.png'), (r, sorted(held())))
        r = post('/page?name=b105', b'x' * 10)
        check('the same name can be posted again after a write that failed', r[0] == 200 and held()['b105.png'] == b'x' * 10, r)
    finally:
        p.kill()
        p.wait()


def test_assemble(d):
    fake_vision(d)
    (d / 'aligned.json').write_text(json.dumps({'highlights': [
        {'loc': 5, 'start': 10, 'end': 23, 'extent': 14, 'text': '', 'truncated': False, 'hidden': True},
        {'loc': 6, 'start': 30, 'end': 43, 'extent': 14, 'text': '', 'truncated': False, 'hidden': True}]}))
    # A long override makes completions.json larger than the capture files the script writes before it.
    (d / 'overrides.json').write_text(json.dumps({'6': 'typed by hand ' * 100}))
    check_cut_short('assemble.py', d, ['--write'], 'completions.json')


def test_inspect_highlight(d):
    fake_vision(d)
    (d / 'aligned.json').write_text(json.dumps({'highlights': [
        {'loc': 5, 'start': 10, 'end': 23, 'extent': 14, 'text': '', 'truncated': False, 'hidden': True}]}))
    inspect = lambda: run('-c', SMALL_FILES, 1 << 30, SCRIPTS / 'inspect_highlight.py', '5', cwd=d)
    r = inspect()
    check('inspect_highlight prints where a crop sits and the assembled text', r.returncode == 0
          and 'crop: {"x0": 0' in r.stdout and 'ASSEMBLED' in r.stdout, r.stderr or r.stdout)
    for script, why in (('echo "no space left" >&2; exit 3', 'no space left'), ('exit 3', 'exit code 3')):
        (d / 'bin' / 'crop').write_text(f'#!/bin/sh\n{script}\n')
        r = inspect()
        check(f'inspect_highlight stops when crop runs `{script}`, and names the image', r.returncode != 0
              and 'crop_5_s000_c0.png' in r.stderr and why in r.stderr and 'ASSEMBLED' not in r.stdout,
              r.stderr or r.stdout)


def test_crop(d):
    """crop.swift needs macOS and swiftc, so CI's Linux runner skips this."""
    if sys.platform != 'darwin' or not shutil.which('swiftc'):
        print('skip crop.swift checks: they need macOS and swiftc')
        return
    subprocess.run(['swiftc', '-O', str(SCRIPTS / 'crop.swift'), '-o', str(d / 'crop')], check=True)
    size, rows = 200, b''.join(b'\0' + bytes(x * y * 7 % 251 for x in range(200)) for y in range(200))
    chunk = lambda kind, data: (struct.pack('>I', len(data)) + kind + data
                                + struct.pack('>I', zlib.crc32(kind + data)))
    (d / 'in.png').write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 0, 0, 0, 0))
                               + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    (d / 'out').mkdir()
    out = d / 'out' / 'crop.png'
    crop = [str(d / 'crop'), str(d / 'in.png'), '0', '0', '1', '1', str(out)]
    r = subprocess.run(crop, capture_output=True, text=True)
    before = out.read_bytes() if out.exists() else b''
    check('crop writes a whole PNG', r.returncode == 0 and before.endswith(b'IEND\xaeB`\x82'), r.stderr)
    r = subprocess.run([sys.executable, '-I', '-c', 'import os, resource, signal, sys\n'
                        'signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n'
                        'resource.setrlimit(resource.RLIMIT_FSIZE, (512, 512))\nos.execv(sys.argv[1], sys.argv[1:])',
                        *crop], capture_output=True, text=True)
    check('crop exits non-zero when its write fails part way', r.returncode != 0, r.stdout)
    check('crop keeps the earlier image when its write fails, and leaves no temporary file',
          out.read_bytes() == before and os.listdir(d / 'out') == ['crop.png'],
          f'{out.stat().st_size} of {len(before)} bytes, {os.listdir(d / "out")}')


def test_stitch(d):
    fake_vision(d)
    check_cut_short('stitch.py', d, [], 'text/s000.txt')
    check_cut_short('stitch.py', d, [], 'book.txt')


def test_ascii_locale(d):
    """Every output is UTF-8, so a script that took what it reads in the locale's encoding would garble it or stop."""
    fake_vision(d)
    utf8 = lambda name, value: (d / name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    in_ascii = lambda script, *args: run('-c', ASCII_LOCALE, d / script if script == 'one.py' else SCRIPTS / script,
                                         *args, cwd=d)
    printed = ascii(WORDS)[1:-1]  # how a script prints the words where the terminal holds only ASCII
    book = {'title': f'A title of {WORDS}', 'asin': 'B000TEST04'}
    row = {'color': 'yellow', 'note': None, 'truncated': False}
    highlights = [dict(row, loc=5, text='', hidden=True), dict(row, loc=6, text=WORDS, hidden=False),
                  dict(row, loc=7, text='', hidden=True)]
    utf8('pages/B000TEST04_highlights.json', {'book': book, 'highlights': highlights})
    utf8('overrides.json', {'7': f'typed {WORDS}'})
    utf8('fixes.json', [['no such text', WORDS]])
    utf8('loc_fixes.json', {'7': [['typed', f'fixed {WORDS}'], [f'no such {WORDS}', 'x']]})
    utf8('pages/s000.json', dict(json.loads((d / 'pages' / 's000.json').read_text()), label=f'Page {WORDS}'))
    db = sqlite3.connect(d / 'app.db')
    db.execute('create table server_view (annotation_id, serialized_payload, dataset_id)')
    for n, (start, end) in enumerate(((10, 23), (30, 43), (50, 63))):
        db.execute('insert into server_view values (?, ?, ?)', (str(n), json.dumps({
            'type': 'HIGHLIGHT', 'start_position': {'shortPosition': start}, 'end_position': {'shortPosition': end}}),
            'B000TEST04'))
    db.commit()
    db.close()

    def holds_words(name, r, *outs):
        for out in outs:
            text = (d / out).read_text(encoding='utf-8') if (d / out).exists() else ''
            check(f'{name} writes the same {out} under an ASCII locale', r.returncode == 0 and WORDS in text,
                  r.stderr or text)

    def one(code):
        (d / 'one.py').write_text(f'import sys\nsys.path.insert(0, {str(SCRIPTS)!r})\n{code}')
        return in_ascii('one.py')

    (d / 'words').write_text('word\n')
    os.environ['KINDLE_DICT'] = str(d / 'words')  # the word list assemble and qa_words read
    holds_words('align_extents.py', in_ascii('align_extents.py', 'B000TEST04', '--db', 'app.db'), 'aligned.json')
    program = d / 'bin' / 'crop'
    works = program.read_text(encoding='utf-8')
    program.write_text(f'#!/bin/sh\necho "{WORDS}" >&2\nexit 3\n', encoding='utf-8')
    r = in_ascii('inspect_highlight.py', '5')
    check("inspect_highlight reads why crop failed as UTF-8", r.returncode != 0
          and 'crop failed on' in r.stderr and WORDS in r.stderr, r.stderr or r.stdout)
    r = one("import cutter\ncutter.recut('s000', '10/23')\n")
    check('cutter.recut names the crop program that failed, whatever it printed', r.returncode != 0
          and 'CalledProcessError' in r.stderr, r.stderr)
    program.write_text(works, encoding='utf-8')
    again = one("import cutter\nfor _ in range(2):\n    print(ascii(cutter.recut('s000', '10/23')['lines']))\n")
    holds_words('cutter.recut', again, 'pages/recut_s000_10-23.json')
    check('cutter.recut reads its saved rows as UTF-8', again.stdout == f'{ascii([WORDS])}\n' * 2, again.stdout)
    holds_words('cutter.py', in_ascii('cutter.py', 's000'), 'pages/s000.cut.json')
    holds_words('stitch.py', in_ascii('stitch.py'), 'text/s000.txt', 'book.txt')
    check('stitch.py writes the page label as UTF-8', f'Page {WORDS}' in (d / 'book.txt').read_text(encoding='utf-8'))
    holds_words('assemble.py', in_ascii('assemble.py', '--write'), 'completions.json')
    r = in_ascii('finalize.py', 'notes.md')
    holds_words('finalize.py', r, 'completions_final.json')
    check('finalize prints the text of a fix that matched nothing', f'no such {printed}' in r.stdout, r.stdout)
    r = in_ascii('inspect_highlight.py', '-v', '5')
    check('inspect_highlight prints the page label and the OCR lines', r.returncode == 0
          and f'label=Page {printed}' in r.stdout and f'| {printed}' in r.stdout, r.stderr or r.stdout)
    found = [dict(row, loc=n, text=f'{WORDS} {name} words of an invented passage', hidden=False)
             for n, name in ((1, 'first'), (2, 'second'), (3, 'third'))]
    lost = dict(row, loc=9, text=f'{WORDS} sits on no page that the book holds', hidden=False)
    utf8('map_highlights.json', {'highlights': [*found, lost]})
    # The third passage sits before the second, so locmap drops one pin and names its screen.
    (d / 'map_book.txt').write_text(''.join(f'===== s00{n} | Page {WORDS} =====\n{found[k]["text"]}\n'
                                            for n, k in enumerate((0, 2, 1))), encoding='utf-8')
    r = in_ascii('locmap.py', 'map_book.txt', 'map_highlights.json', 'map_loc.txt')
    check('locmap prints the header of a dropped pin', r.returncode == 0 and 'dropped pin' in r.stdout
          and f'Page {printed}' in r.stdout, r.stderr or r.stdout)
    r = in_ascii('hlmap.py', 'map_book.txt', 'map_highlights.json', 'map_pages.json')
    check('hlmap prints the text of a highlight it could not match', r.returncode == 0
          and f'unmatched loc 9: {printed}' in r.stdout, r.stderr or r.stdout)
    # finalize runs build_notes as a process of its own, which takes no changed default from here.
    r = in_ascii('build_notes.py', 'pages/B000TEST04_highlights.json', f'{WORDS}.md', 'completions_final.json')
    holds_words('build_notes.py', r, f'{WORDS}.md')
    for script, *args in (['cutter.py', 's000'], ['qa_words.py'],
                          ['hlmap.py', 'map_book.txt', 'map_highlights.json', 'closed_pages.json'],
                          ['locmap.py', 'map_book.txt', 'map_highlights.json', 'closed_loc.txt'],
                          ['build_notes.py', 'pages/B000TEST04_highlights.json', 'notes3.md']):
        r = subprocess.run(['/bin/sh', '-c', 'exec "$@" >&-', 'sh', sys.executable, '-I', str(SCRIPTS / script), *args],
                           cwd=d, capture_output=True, text=True)
        check(f'{script} runs with its standard output closed', r.returncode == 0, r.stderr)
    r = in_ascii('qa_words.py')
    check('qa_words reads the recovered text as UTF-8', r.returncode == 0 and printed in r.stdout,
          r.stderr or r.stdout)
    for name, args, values in (('assemble', [], ('A', 'OVERRIDES', 'FIXES')), ('qa_words', [], ('A',)),
                               ('finalize', ['notes.md', '--force'], ('A', 'LOCFIX'))):
        each = ', '.join(f'{name}.{v}' for v in values)
        r = one(f'sys.argv = {["x", *args]!r}\nimport {name}\nprint("read:", ascii([{each}]))\n')
        read = r.stdout.partition('read:')[2]
        check(f'{name} reads {", ".join(values)} as UTF-8', r.returncode == 0
              and read.count(printed) >= len(values), r.stderr or r.stdout)
    aligned = json.loads((d / 'aligned.json').read_text(encoding='utf-8'))
    aligned['highlights'][0].update(text=WORDS, hidden=False)  # validate compares the cut with the exported text
    utf8('aligned.json', aligned)
    r = in_ascii('validate.py', 's000')
    check('validate reads the exported text as UTF-8', r.returncode == 0 and '1/1' in r.stdout, r.stderr or r.stdout)
    del os.environ['KINDLE_DICT']


MOCK = r"""
var SCRIPT = arguments[0], SCEN = arguments[1], EXTRACT = arguments[2];
var window = globalThis;
function Row(loc, text, hidden) {
  return { loc, text, hidden, textContent: hidden ? 'hidden or truncated due to export limits' : text,
    querySelector(sel) {
      if (sel === '#kp-annotation-location') return { value: String(loc) };
      if (sel === 'span#highlight') return hidden ? null : { textContent: text };
      if (sel === '#annotationHighlightHeader') return { textContent: 'Yellow highlight | Location: ' + loc };
      if (sel === '#note') return { textContent: '' };
      return null;
    } };
}
var ann = { rows: [], querySelectorAll() { return this.rows; }, appendChild(r) { this.rows.push(r); } };
var tok0 = 'a', pages = {}, fetched = [], clicks = 0, dpHref = 'https://www.amazon.com/dp/DPASIN0001';
function page(rows, next) { return { rows, next }; }
if (SCEN === 'circular') {
  ann.rows = [Row(1, 'alpha one'), Row(2, 'beta two'), Row(3, 'gamma three'), Row(4, 'delta four')];
  pages.a = page([Row(5, 'eps five'), Row(6, 'zeta six'), Row(7, 'beta two'), Row(5, 'eps five longer')], 'b');
  pages.b = page([Row(9, 'nine'), Row(10, null, true), Row(10, null, true), Row(12, 'twelve')], 'c');
  pages.c = page([Row(1, 'alpha one'), Row(2, 'beta two'), Row(3, 'gamma three'), Row(4, 'delta four')], 'a');
} else if (SCEN === 'long') {
  ann.rows = [Row(1, 'r0')]; tok0 = 'p1';
  for (let i = 1; i <= 70; i++) pages['p' + i] = page([Row(10 + i, 'r' + i)], i < 70 ? 'p' + (i + 1) : '');
} else if (SCEN === 'empty') {
  ann.rows = [Row(1, 'r0')]; pages.a = page([], '');
} else if (SCEN === 'mismatch') {
  ann.rows = [Row(1, 'r0')]; pages.a = page([Row(2, 'r2')], ''); window.__khAsin = 'KHASIN0001';
}
var document = {
  title: 'Mock notebook', body: { appendChild() {} },
  querySelector(sel) {
    if (sel === '#kp-notebook-annotations') return ann;
    if (sel === '.kp-notebook-annotations-next-page-start') return { value: tok0 };
    if (sel === '.kp-notebook-content-limit-state') return { value: 's0' };
    if (sel.indexOf('/dp/') >= 0) return { href: dpHref };
    return null;
  },
  querySelectorAll() { return ann.rows; },
  importNode(r) { return r; },
  createElement() { return { click() { clicks++; }, remove() {} }; },
};
var location = { pathname: '/notebook', search: '?asin=URLASIN000', href: 'https://read.amazon.com/notebook?asin=URLASIN000' };
function URLSearchParams(q) { this.q = q; }
URLSearchParams.prototype.get = function (k) { var m = this.q.match(new RegExp('[?&]' + k + '=([^&]*)')); return m ? m[1] : null; };
function Blob() {}
var URL = { createObjectURL() { return 'blob:x'; }, revokeObjectURL() {} };
var setTimeout = function () {};
function DOMParser() {}
DOMParser.prototype.parseFromString = function (key) {
  var p = pages[key] || page([], '');
  return { querySelectorAll() { return p.rows; },
    querySelector(sel) {
      if (sel === '.kp-notebook-annotations-next-page-start') return p.next ? { value: p.next } : null;
      if (sel === '.kp-notebook-content-limit-state') return { value: 's1' };
      return null; } };
};
var fetch = async function (url) {
  fetched.push(url);
  var tok = decodeURIComponent(url.match(/token=([^&]*)/)[1]);
  return { ok: true, status: 200, text: async () => tok };
};
function settle() { for (var i = 0; i < 2000; i++) drainMicrotasks(); }
function runPages() {
  load(SCRIPT); settle();
  var asins = [...new Set(fetched.map(u => u.match(/asin=([^&]*)/)[1]))];
  return { pg: window.__pg, fetchAsins: asins, total: ann.rows.length };
}
var res = {};
if (SCRIPT) { res.run1 = runPages(); if (SCEN === 'long') { fetched = []; res.run2 = runPages(); } }
if (EXTRACT) {
  if (arguments[3] === 'nodl') window.__khNoDownload = true;
  res.ret = JSON.parse(load(EXTRACT));
  res.clicks = clicks;
  res.payload = JSON.parse(window.__khl);
}
print(JSON.stringify(res));
"""


def jsc(d, *args):
    r = subprocess.run([JSC, str(d / 'mock.js'), '--', *map(str, args)], capture_output=True, text=True)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {'error': r.stdout + r.stderr}


def test_notebook(d):
    (d / 'mock.js').write_text(MOCK)
    nb, ex = SCRIPTS / 'notebook_pages.js', SCRIPTS / 'extract_highlights.js'
    r = jsc(d, nb, 'circular')['run1']
    check('notebook_pages stops when the token loops back', r['pg']['done'] and not r['pg']['capped'] and r['pg']['pages'] == 3, r)
    # 4 rows on the page, 4 new on page a, then 9, two hidden rows at location 10, and 12 on page b.
    check('notebook_pages keeps two hidden rows at one location and drops repeats', r['total'] == 12, r)
    check('notebook_pages takes the ASIN from the /dp/ link, not the URL', r['fetchAsins'] == ['DPASIN0001'], r)
    r = jsc(d, nb, 'long')
    check('notebook_pages stops at its 60-page cap', r['run1']['pg']['capped'] and r['run1']['total'] == 61, r['run1'])
    check('notebook_pages resumes where the cap stopped it', not r['run2']['pg']['capped'] and r['run2']['total'] == 71, r['run2'])
    r = jsc(d, nb, 'empty')['run1']
    check('notebook_pages reports a page with no rows', 'no rows' in (r['pg']['err'] or '') and r['total'] == 1, r)
    r = jsc(d, nb, 'mismatch')['run1']
    check('notebook_pages stops when window.__khAsin disagrees with the page', 'disagrees' in (r['pg']['err'] or '') and not r['fetchAsins'], r)
    r = jsc(d, '', 'circular', ex, 'nodl')
    check('extract_highlights skips the download when asked', r['clicks'] == 0 and r['ret']['downloaded'] is None, r)
    check('extract_highlights names the /dp/ link, not the URL', r['payload']['book']['asin'] == 'DPASIN0001', r)
    r = jsc(d, '', 'circular', ex)
    check('extract_highlights downloads by default', r['clicks'] == 1 and r['ret']['downloaded'] == 'DPASIN0001_highlights.json', r)


SWEEP_MOCK = r"""
// Drives reader_capture.js's sweep against a mocked book on a fake clock. A flip renders RENDER_MS after the click,
// later than the 1.3 s settle, so the sweep only sees it if it waits. SCEN picks the book and what goes wrong.
var SCEN = arguments[1], PLAN = arguments[2] ? JSON.parse(readFile(arguments[2])) : null;
var posted = [], bodies = [], atPost = [], now = 0, RENDER_MS = 2000;
Date.now = function () { return now; };
var window = this;
var document = { visibilityState: 'visible', querySelector: function () { return null; }, querySelectorAll: function () { return []; } };
var localStorage = { getItem: function () { return '{}'; }, setItem: function () {} };
// The post and its reply each settle on a later timer, and the state is recorded as each settles, so code that
// publishes sweepEnd between starting the post and reading its reply is caught.
// inflight counts the post's promises not yet settled. A setter on sweepEnd records it at the moment of publishing,
// whatever order the timers fire in.
var inflight = 0, publishes = [];
function settle(f) {
  inflight++;
  return new Promise(function (res, rej) {
    setTimeout(function () { inflight--; atPost.push({ endNull: K.sweepEnd === null, sweeping: K.sweeping }); f(res, rej); }, 0);
  });
}
function fetch(url, o) {
  posted.push(url); bodies.push(o.body);
  if (SCEN === 'postfail') return settle(function (res, rej) { rej(new Error('receiver down')); });
  var reply = 'saved ' + url.split('name=')[1] + ' ' + o.body.length;
  return settle(function (res) { res({ ok: SCEN !== 'logclash', status: SCEN === 'logclash' ? 409 : 200, text: function () { return settle(function (r2) { r2(reply); }); } }); });
}
load(arguments[0]);
var K = window.__kh;
var publishedEnd = K.sweepEnd;
Object.defineProperty(K, 'sweepEnd', { get: function () { return publishedEnd; }, set: function (v) {
  if (v !== null) publishes.push({ inflight: inflight, hasReply: !!v && ('saved' in v || 'saveErr' in v) });
  publishedEnd = v;
} });
if (SCEN === 'slow') { K.END_AFTER = 4; K.FLIP_WAIT_MS = 3000; }
var page = 0, pending = null, flips = 0, captured = 0, out = {};
var LAST = PLAN ? PLAN.filter(function (x) { return x.changed; }).length : 5;
K.sleep = function (ms) { now += ms; return Promise.resolve(); };
K.label = function () { return 'screen ' + page; };
K.imgSrc = function () { if (pending && now >= pending.at) { page = pending.to; pending = null; } return 'blob:' + page; };
K.next = function () {
  flips++;
  var moves = PLAN ? (PLAN[flips - 1] || { changed: false }).changed
    : page < LAST && !(SCEN === 'stall' && flips === 2) && !(SCEN === 'slowstart' && flips <= 2);
  if (moves) pending = { at: now + RENDER_MS, to: page + 1 };
};
K.capture = function (name) {
  captured++;
  if ((SCEN === 'stopped' || SCEN === 'twice') && captured === 2) K.stopSweep();
  if (SCEN === 'hidden' && captured === 2) document.visibilityState = 'hidden';
  if (SCEN === 'err' && (captured === 2 || captured === 4) || SCEN === 'twice' && captured === 1) return Promise.reject(new Error('canvas failed'));
  return Promise.resolve({ label: K.label() });
};
function report(r) {
  var body = bodies.length ? JSON.parse(bodies[bodies.length - 1]) : [];
  return { end: r, logged: K.sweepLog.length, posted: posted.slice(), sweeping: K.sweeping, page: page,
           bodyLen: body.length, bodyLast: body.length ? body[body.length - 1].name : null,
           unchangedWaits: K.sweepLog.filter(function (x) { return !x.changed; }).map(function (x) { return x.waited; }),
           changedWaits: K.sweepLog.filter(function (x) { return x.changed; }).map(function (x) { return x.waited; }),
           atPost: atPost.slice(), publishes: publishes.slice(), published: JSON.stringify(K.sweepEnd) === JSON.stringify(r),
           bodyBytes: bodies.length ? bodies[bodies.length - 1].length : 0,
           errs: K.sweepLog.filter(function (x) { return x.err; }).map(function (x) { return x.name; }) };
}
var n = SCEN === 'count' ? 3 : 500;
var run = K.sweep(1, n, 'b');
out.endNullWhileRunning = K.sweepEnd === null;
run.then(function (r) {
  out.first = report(r);
  if (SCEN !== 'twice') { print(JSON.stringify(out.first)); return; }
  posted = []; bodies = []; atPost = []; publishes = [];
  var again = K.sweep(100, 500, 'c');
  out.endNullAtSecondStart = K.sweepEnd === null;
  return again.then(function (r2) { out.second = report(r2); print(JSON.stringify(out)); });
});
"""

CAPTURE_MOCK = r"""
// Runs reader_capture.js's own capture() on a mocked page, against a receiver whose answers STATUS gives in order.
// A status of 0 is a post that never gets an answer. PRINT the capture's result, or the sweep's log and end.
var STATUS = arguments[1].split(',').map(Number), HOW = arguments[2], posted = [], during = [], now = 0;
Date.now = function () { return now; };
var window = this, devicePixelRatio = 1, innerWidth = 800, innerHeight = 600;
var box = { left: 0, top: 0, right: 400, bottom: 500, width: 400, height: 500 };
var img = { src: 'blob:1', complete: true, naturalWidth: 800, naturalHeight: 1000, getBoundingClientRect: function () { return box; } };
var word = { classList: ['10/23'], getBoundingClientRect: function () { return { left: 10, top: 10, width: 40, height: 20 }; } };
var document = {
  visibilityState: 'visible',
  querySelector: function (s) { return s === '.footer-label.position' ? { innerText: 'Location 7' } : null; },
  querySelectorAll: function (s) { return s === 'img' ? (HOW === 'nopage' ? [] : [img]) : s === '.kg-client-highlight' ? [word] : []; },
  createElement: function () {
    return { getContext: function () { return { fillRect: function () {}, drawImage: function () {} }; },
             toBlob: function (done) { if (HOW === 'throws') throw new Error('canvas failed'); done('png bytes'); } };
  }
};
var localStorage = { getItem: function () { return '{}'; }, setItem: function () {} };
function fetch(url) {
  var status = STATUS[posted.length];
  posted.push(url.split('8931')[1]); during.push(window.__kh.last);
  if (!status) return Promise.reject(new TypeError('Failed to fetch'));
  return Promise.resolve({ ok: status === 200, status: status, text: function () {
    return Promise.resolve(status === 200 ? 'saved it' : 'b100.png already exists'); } });
}
load(arguments[0]);
var K = window.__kh;
K.sleep = function (ms) { now += ms; return Promise.resolve(); };
K.next = function () {};
K.last = { r1: 'an earlier reply' };
var run = HOW === 'sweep' ? K.sweep(26, 1, 's') : K.capture('b100');
during.push(K.last);
run.then(
  function (r) { print(JSON.stringify({ result: r, posted: posted, log: K.sweepLog, during: during, last: K.last })); },
  function (e) { print(JSON.stringify({ threw: String(e), posted: posted })); });
"""


def test_capture(d):
    (d / 'capture.js').write_text(CAPTURE_MOCK)

    def run(status, how='capture'):
        r = subprocess.run([JSC, str(d / 'capture.js'), '--', str(SCRIPTS / 'reader_capture.js'), status, how],
                           capture_output=True, text=True, timeout=60)
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            return {'error': r.stdout + r.stderr}

    png, meta = '/page?name=b100.png', '/json?name=b100.json'
    r = run('200,200')
    c = r.get('result') or {}
    check('capture posts the PNG and the JSON and returns both replies', r.get('posted') == [png, meta] and c == {
        'r1': 'saved it', 'r2': 'saved it', 'nRects': 1, 'toks': ['10/23'], 'label': 'Location 7'}, r)
    r = run('409,200')
    c = r.get('result') or {}
    check('capture returns a 409 as err with the label, and posts no JSON for a PNG that was refused', r.get('posted') == [png]
          and c.get('err') == 'Error: 409 b100.png already exists' and c.get('label') == 'Location 7' and 'r1' not in c, r)
    r = run('200,200')
    # Read as the capture starts and at each of its two posts.
    check('__kh.last is null while a capture runs, then holds its result', r.get('during') == [None] * 3
          and r.get('last') == r.get('result') and r['last'].get('r2') == 'saved it', r)
    r = run('200,200', 'throws')
    check('a capture that throws returns its error and leaves it in __kh.last', 'canvas failed' in (r.get('last') or {}).get('err', '')
          and r.get('result') == r['last'], r)
    r = run('200,200', 'nopage')
    check('a capture with no page on screen returns an err and posts nothing', (r.get('result') or {}).get('err') == 'no page img'
          and r.get('posted') == [], r)
    r = run('200,500')
    check('capture returns a failed JSON post as err', (r.get('result') or {}).get('err', '').startswith('Error: 500'), r)
    r = run('0')
    check('capture returns a post with no answer as err', 'Failed to fetch' in (r.get('result') or {}).get('err', ''), r)
    r = run('409,200', 'sweep')
    log = (r.get('log') or [{}])[0]
    check('a refused name shows in sweepLog with its err and label', log.get('name') == 's026' and log.get('label') == 'Location 7'
          and log.get('err') == 'Error: 409 b100.png already exists', r)
    check('sweepEnd names the captures that were not saved', (r.get('result') or {}).get('failed') == ['s026'], r)
    check('a batch posts its log under its first capture\'s name', r.get('posted') == [
        '/page?name=s026.png', '/json?name=s026-sweeplog.json'], r)
    r = run('200,200,200', 'sweep')
    check('sweepEnd names no capture when every one was saved', (r.get('result') or {}).get('failed') == [], r)


SWEEP_FIXTURE = pathlib.Path(__file__).parent / 'fixtures' / 'sweeplog-2026-11-08.json'


def test_sweep(d):
    (d / 'sweep.js').write_text(SWEEP_MOCK)
    def run(scen, plan=''):
        try:
            r = subprocess.run([JSC, str(d / 'sweep.js'), '--', str(SCRIPTS / 'reader_capture.js'), scen, str(plan)],
                               capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return {'error': 'timed out: the sweep never ended'}
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            return {'error': r.stdout + r.stderr}
    settled = [{'inflight': 0, 'hasReply': True}]
    def ended(r, why, logged, last, first='b001'):
        e = r.get('end') or {}
        log = 'http://127.0.0.1:8931/json?name=%s-sweeplog.json' % first
        return (e.get('why') == why and r.get('logged') == logged and e.get('last') == last
                and r.get('posted') == [log] and e.get('saved') == 'saved %s-sweeplog.json %d' % (first, r.get('bodyBytes', -1))
                and r.get('publishes') == settled
                and r.get('published') is True and r.get('sweeping') is False
                and r.get('atPost') == [{'endNull': True, 'sweeping': True}] * 2
                and r.get('bodyLen') == logged and r.get('bodyLast') == last)
    r = run('end')
    # Five flips render the five screens, each 2 s after the click, then three flips change nothing.
    check('sweep waits for each render and stops after three unchanged flips', ended(r, 'end', 8, 'b008') and r['page'] == 5
          and r['end'].get('label') == 'screen 5', r)
    # An unchanged flip waits the full six seconds for a render, then the 1.3-second settle.
    check('an unchanged flip waits FLIP_WAIT_MS for a render', r.get('unchangedWaits') == [7300, 7300, 7300], r)
    # A flip whose page changes stops waiting at the next 150 ms poll after the 2 s render, then settles 1.3 s.
    check('a flip that changes the page stops waiting once it renders', r.get('changedWaits') == [3400] * 5, r)
    r = run('slowstart')
    # Two unchanged flips at the start, one short of END_AFTER, then the book turns: the sweep goes on.
    check('two unchanged flips at the start do not end the sweep', ended(r, 'end', 10, 'b010') and r['page'] == 5, r)
    r = run('slow')
    check('raising END_AFTER gives the sweep more unchanged flips', ended(r, 'end', 9, 'b009'), r)
    check('lowering FLIP_WAIT_MS shortens the wait on an unchanged flip', r.get('unchangedWaits') == [4300] * 4, r)
    r = run('postfail')
    e = r.get('end') or {}
    check('a log post that fails is reported and the sweep still ends', e.get('why') == 'end' and 'receiver down' in (e.get('saveErr') or '')
          and 'saved' not in e and r.get('sweeping') is False and r.get('published') is True
          and r.get('atPost') == [{'endNull': True, 'sweeping': True}] and r.get('publishes') == settled, r)
    r = run('logclash')
    e = r.get('end') or {}
    check('a log the receiver refuses is reported as saveErr, not saved', e.get('why') == 'end' and 'saved' not in e
          and (e.get('saveErr') or '').startswith('Error: 409') and r.get('publishes') == settled, r)
    r = run('stall')
    # The second flip renders nothing, then the book carries on: one unchanged flip mid-book does not end it.
    check('one unchanged flip mid-book resets once the page changes', ended(r, 'end', 9, 'b009') and r['page'] == 5, r)
    r = run('count')
    check('sweep stops after n screens and posts its log', ended(r, 'count', 3, 'b003'), r)
    r = run('stopped')
    check('stopSweep ends a sweep after the screen it is on and posts its log', ended(r, 'stopped', 2, 'b002'), r)
    r = run('hidden')
    check('sweep stops when the tab goes hidden and posts its log', ended(r, 'hidden', 2, 'b002'), r)
    r = run('err')
    check('a capture that fails is logged with its error and the sweep goes on', ended(r, 'end', 8, 'b008') and r['errs'] == ['b002', 'b004'], r)
    check('sweepEnd lists every capture that failed, whatever the error', (r.get('end') or {}).get('failed') == ['b002', 'b004'], r)
    r = run('twice')
    check('sweepEnd is null while a sweep runs', r.get('endNullWhileRunning') is True, r)
    check('a second sweep starts with sweepEnd cleared', r.get('endNullAtSecondStart') is True, r)
    check('a stop from the first sweep does not stop the second', (r.get('first') or {}).get('end', {}).get('why') == 'stopped'
          and (r.get('second') or {}).get('end', {}).get('why') == 'end', r)
    check('a second sweep lists only its own failed captures', (r.get('first') or {}).get('end', {}).get('failed') == ['b001']
          and (r.get('second') or {}).get('end', {}).get('failed') == [], r)
    # The first sweep logs two screens before its stop. The second picks up at screen 2 and adds screens 3 to 5 and three
    # unchanged flips, so its log holds eight entries, and six if each sweep started a fresh log.
    f, g = r.get('first') or {}, r.get('second') or {}
    check('the log stays cumulative across sweeps in one page load', f.get('logged') == 2 and g.get('logged') == 8 and g.get('bodyLen') == 8, r)
    check('each of two sweeps in one page load posts its own log before publishing', ended(f, 'stopped', 2, 'b002')
          and ended(g, 'end', 8, 'c105', first='c100'), r)
    plan = json.loads(SWEEP_FIXTURE.read_text())
    tail = next(k for k, x in enumerate(plan) if not x['changed'])
    r = run('replay', SWEEP_FIXTURE)
    # The 2026-11-08 sweep's own sequence of changed and unchanged flips: it stops three flips past the last change.
    check('the recorded 2026-11-08 sweep would stop three flips past its last screen',
          (r.get('end') or {}).get('why') == 'end' and r.get('logged') == tail + 3, {'tail': tail, 'r': r})
    (d / 'empty.json').write_text('[]')
    r = run('replay', d / 'empty.json')
    # A sweep started on the last screen: its first three flips change nothing, so it stops at the third.
    check('a sweep started at the end stops after END_AFTER flips', ended(r, 'end', 3, 'b003'), r)


def test_cjs_guard(d):
    guard = re.search(r"^GUARD='(.*)'$", (SCRIPTS / 'cjs.sh').read_text(), re.M).group(1)
    for origin, ok in (('https://read.amazon.com', True), ('https://read.amazon.com.evil.example', False),
                       ('https://www.amazon.com', False), ('http://read.amazon.com', False)):
        (d / 'g.js').write_text(f'var location = {{ origin: {json.dumps(origin)} }};\n'
                                f'try {{ {guard}\nprint("ran"); }} catch (e) {{ print("refused"); }}\n')
        out = subprocess.run([JSC, str(d / 'g.js')], capture_output=True, text=True).stdout.strip()
        check(f'cjs.sh guard {"runs" if ok else "refuses"} on {origin}', out == ('ran' if ok else 'refused'), out)


with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    for name, fn in (('hlmap', test_hlmap), ('locmap', test_locmap), ('build_notes', test_build_notes),
                     ('finalize', test_finalize), ('write_text', test_write_text),
                     ('align_extents', test_align_extents), ('cutter', test_cutter),
                     ('recapture', test_cutter_recapture), ('receiver', test_receiver), ('assemble', test_assemble),
                     ('inspect_highlight', test_inspect_highlight), ('crop', test_crop),
                     ('stitch', test_stitch), ('ascii_locale', test_ascii_locale)):
        (t / name).mkdir()
        fn(t / name)
    if os.path.exists(JSC):
        for name, fn in (('notebook', test_notebook), ('cjs', test_cjs_guard), ('sweep', test_sweep), ('capture', test_capture)):
            (t / name).mkdir()
            fn(t / name)
    elif os.environ.get('REQUIRE_JSC') == '1' or os.environ.get('JSC'):
        check('jsc exists, as REQUIRE_JSC or JSC asks', False, JSC)
    else:
        print('skip JavaScript checks: no jsc at ' + JSC)
print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(1 if failed else 0)
