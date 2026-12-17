#!/usr/bin/env python3
"""Tests for skills/book-text/scripts on synthetic inputs.

    uv run -q --with 'pillow>=10' python tests/test_book_text.py

Every fixture is made here: a PDF written byte by byte, page images drawn with Pillow, and hand-written OCR rows.
None holds book text. The text-layer test needs pdftotext and the image tests need Pillow, and each is skipped
when its tool is missing, except under CI, where a missing tool fails. The OCR test runs only on macOS with swiftc,
because Apple Vision does the OCR.
"""
import contextlib, io, os, pathlib, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / 'skills' / 'book-text' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import booktext, ctx, stitch, text_layer  # noqa: E402

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def skip(name, why):
    global failures
    if os.environ.get('CI'):
        print(f'FAIL {name}: {why}, and CI must run it')
        failures += 1
    else:
        print(f'skip {name}: {why}')


def run(main, argv):
    """Run a script's main() and return (exit code, stdout)."""
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out):
        try:
            main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue()


# --- the offset finder ---------------------------------------------------------------------------------------------

# PDF pages 1-3 are front matter. Printed page N sits on PDF page N + 3, its number in the header on odd pages and in
# the footer on even ones. Page 7 carries a stray number in its body, and page 8 a chapter number in its header.
pages = [['Title'], ['Copyright 2001'], ['Contents']]
for printed in range(1, 9):
    body = ['Some prose.', 'More prose.', 'Middle.', '17', 'And more.', 'Still more.', 'The end of the page.']
    pages.append([str(printed)] + body if printed % 2 else body + [str(printed)])
pages[6 + 3 - 1][3] = '412'
pages[8 + 3 - 1] = ['Chapter', '9'] + pages[8 + 3 - 1]
offset, agree, votes = booktext.find_offset(pages)
check('the offset is the most common header and footer vote', offset == 3)
check('every numbered page agrees with it', agree == 8)
check('a number deep in the body casts no vote, and a chapter number in a header casts one', set(votes) == {3, 2})
check('a page with no number gives no offset', booktext.find_offset([['a'], ['b']])[0] is None)
# Printed pages 100-105 on PDF pages 110-115, each number on the third line from the top, under a running head.
late = [['x']] * 109 + [['Running head', 'Chapter title', str(n), 'Body line.', 'More body.', 'And more.', 'End.']
                        for n in range(100, 106)]
check('a three-digit number on the third line votes', booktext.find_offset(late)[:2] == (10, 6))
check('a page before printed page 1 is front matter', booktext.label(3, 3) == 'front 3' and booktext.label(4, 3) == 'p. 1')
check('a block header carries both page numbers', booktext.block(40, 37, 'x') == '===== pdf 40 | p. 3 =====\nx\n')
check('a part is NAME:FIRST-LAST', booktext.parse_part('1-intro:1-50') == ('1-intro', 1, 50))
check('a part can be one page', booktext.parse_part('x:5-5') == ('x', 5, 5))
for bad in ('intro', 'intro:50-1', 'a b:1-2'):
    try:
        booktext.parse_part(bad)
        check(f'part {bad!r} is refused', False)
    except ValueError:
        check(f'part {bad!r} is refused', True)


def exits(fn, *args):
    try:
        fn(*args)
    except SystemExit:
        return True
    return False


check('-p image names map to their pages', booktext.image_pages(['p-002-000', 'p-001-000']) == {1: 'p-001-000', 2: 'p-002-000'})
check('plain image names map from 0, past 999', booktext.image_pages([f'p-{i:03d}' for i in range(1001)])[1001] == 'p-1000')
check('a page with two images stops the run', exits(booktext.image_pages, ['p-001-000', 'p-001-001', 'p-002-000']))
check('a page with no image stops the run', exits(booktext.image_pages, ['p-001-000', 'p-003-000']))
check('a gap in plain names stops the run', exits(booktext.image_pages, ['p-000', 'p-002']))
check('mixed names stop the run', exits(booktext.image_pages, ['p-000', 'p-001-000']))


# --- the text-layer route ------------------------------------------------------------------------------------------

check('split_pages drops only the empty piece after the final form feed',
      text_layer.split_pages('a\fb\f') == ['a', 'b'] and text_layer.split_pages('a\f\f') == ['a', ''])


def write_pdf(path, pages):
    """Write a PDF with one Helvetica text line per entry in each page's list, top to bottom."""
    objs = [None, '<< /Type /Catalog /Pages 2 0 R >>', None, '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica '
            '/Encoding /WinAnsiEncoding >>']
    kids = []
    for lines in pages:
        esc = [ln.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') for ln in lines]
        stream = 'BT /F1 12 Tf 14 TL 72 720 Td ' + ' '.join(f'({ln}) Tj T*' for ln in esc) + ' ET'
        objs.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
        objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objs) - 1} 0 R '
                    '/Resources << /Font << /F1 3 0 R >> >> >>')
        kids.append(f'{len(objs) - 1} 0 R')
    objs[2] = f'<< /Type /Pages /Kids [{" ".join(kids)}] /Count {len(kids)} >>'
    out, offsets = b'%PDF-1.4\n', []
    for n, body in enumerate(objs[1:], 1):
        offsets.append(len(out))
        out += f'{n} 0 obj\n{body}\nendobj\n'.encode('latin-1')
    xref = len(out)
    out += f'xref\n0 {len(objs)}\n0000000000 65535 f \n'.encode()
    out += b''.join(f'{o:010d} 00000 n \n'.encode() for o in offsets)
    out += f'trailer\n<< /Size {len(objs)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    pathlib.Path(path).write_bytes(out)


MARK = 'Shared from www.example.com'
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    if not shutil.which('pdftotext'):
        skip('text-layer route', 'pdftotext is not installed')
    else:
        book = [['A Made-Up Book'], ['Contents']]
        for printed in range(1, 6):
            book.append([str(printed), f'Chapter text on printed page {printed}, invent\u00e9.', 'A plain closing line.'])
        book[3].append(MARK)
        book[5].append(MARK)
        book[4] += ['see www.once.org', 'and www.twice.org', 'again www.twice.org']  # on one page each
        write_pdf(tmp / 'book.pdf', book)
        code, out = run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'run'), '--drop', '^Shared from ',
                                          '--part', 'first:1-2', '--part', 'rest:3-5'])
        check('text_layer finishes', code == 0)
        check('text_layer finds the offset from the header numbers', 'offset 2 agrees with 5 pages' in out)
        check('text_layer reports the lines it dropped', 'dropped 2 lines' in out)
        check('text_layer names each dropped line and its pages', f"dropped '{MARK}' from 2 lines on PDF pages [4, 6]" in out)
        code, out = run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'look')])
        check('text_layer names a watermark that carries a web address', f"(2, '{MARK}')" in out)
        check('a web address on only one page is not reported', 'once.org' not in out and 'twice.org' not in out)
        run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'look'), '--drop', r'example\.com'])
        check('--drop matches anywhere in a line', MARK not in (tmp / 'look' / 'book_pages.txt').read_text())
        text = (tmp / 'run' / 'book_pages.txt').read_text(encoding='utf-8')
        check('every PDF page gets one block', text.count('===== pdf ') == 7)
        check('front matter is labelled front', '===== pdf 2 | front 2 =====\nContents' in text)
        check('a page is labelled with its printed number', '===== pdf 5 | p. 3 =====\n3\n' in text)
        check('the watermark is gone', MARK not in text)
        got = booktext.read_book(tmp / 'run' / 'book_pages.txt')
        check('read_book keys pages by printed number', sorted(got) == [1, 2, 3, 4, 5])
        check('read_book keeps the page text', 'printed page 4, invent\u00e9.' in got[4] and 'printed page 5' not in got[4])
        first = (tmp / 'run' / 'parts' / 'first.txt').read_text(encoding='utf-8')
        check('a part holds exactly its printed range', first.count('=====\n') == 2 and '| p. 3 ' not in first)
        code, out = run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'run2'), '--offset', '1'])
        check('--offset overrides the vote', '===== pdf 2 | p. 1 =====' in (tmp / 'run2' / 'book_pages.txt').read_text())
        code, out = run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'run'), '--part', 'tail:4-9'])
        check('a part that runs past the book says so', 'tail: 2 pages, short of the 6 in its range' in out)
        check('a rerun removes part files it does not write',
              sorted(p.name for p in (tmp / 'run' / 'parts').iterdir()) == ['tail.txt'])

        if shutil.which('git'):
            subprocess.run(['git', 'init', '-q', str(tmp / 'repo')], check=True)
            code, _ = run(text_layer.main, [str(tmp / 'book.pdf'), str(tmp / 'repo' / 'run')])
            check('a run directory inside a git repository is refused',
                  code not in (0, None) and not (tmp / 'repo' / 'run').exists())

        write_pdf(tmp / 'bare.pdf', [['no numbers'], ['anywhere here']])
        code, _ = run(text_layer.main, [str(tmp / 'bare.pdf'), str(tmp / 'run3')])
        check('text_layer stops when no page carries a number', code not in (0, None))


# --- a write that fails --------------------------------------------------------------------------------------------

# Runs a script with a limit in bytes on every file it writes, so a longer write fails part way. Python ignores the
# signal the limit sends, so the write raises OSError instead. The word "part" sets the limit at the first part, which
# is never larger than book_pages.txt, so no limit on the whole run fails a part alone.
SMALL_FILES = f"""import resource, runpy, sys
sys.path.insert(0, {str(SCRIPTS)!r})
import booktext
limit, when = int(sys.argv[1]), sys.argv[2]
set_limit = lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
printed_page = booktext.printed_page
def at_the_first_part(block):
    set_limit()
    return printed_page(block)
if when == 'part':
    booktext.printed_page = at_the_first_part
else:
    set_limit()
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def check_failed_write(script, args, run_dir, changed, limit, when='run'):
    """Run script over earlier outputs with a write that fails part way. Only the outputs in changed may differ."""
    files = lambda: {p.relative_to(run_dir).as_posix(): p.read_bytes() for p in run_dir.rglob('*') if p.is_file()}
    before = files()
    r = subprocess.run([sys.executable, '-I', '-c', SMALL_FILES, str(limit), when, str(SCRIPTS / script),
                        *map(str, args)], capture_output=True, text=True)
    after = files()
    what = 'a part' if when == 'part' else 'the first output'
    check(f'{script} exits non-zero when the write of {what} fails part way',
          r.returncode != 0 and 'File too large' in r.stderr)
    check(f'{script} keeps every earlier output that write had not replaced, and leaves no temporary file',
          after.keys() == before.keys() and {k for k in before if after[k] != before[k]} == changed)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    (tmp / 'pages').mkdir()
    (tmp / 'ocr').mkdir()
    (tmp / 'run' / 'clean').mkdir(parents=True)
    for n in (1, 2):
        (tmp / 'run' / 'clean' / f'p-{n:03d}-000_body.png').write_bytes(b'')
        (tmp / 'pages' / f'p-{n:03d}-000.png').write_bytes(b'')
        (tmp / 'ocr' / f'p-{n:03d}-000_body.ocr.tsv').write_text(f'0.1\t0.3\tInvented text of page {n}.\n')
    args = [str(tmp / 'pages'), str(tmp / 'ocr'), str(tmp / 'run'), '--offset', '0']
    code, _ = run(stitch.main, args + ['--part', 'all:1-2', '--part', 'old:1-1'])
    check('stitch writes the outputs the next checks try to replace', code == 0)
    for name in ('book_pages.txt', 'parts/all.txt', 'parts/old.txt'):
        (tmp / 'run' / name).write_text('an earlier run ' * 20)
    check_failed_write('stitch.py', args + ['--part', 'all:1-2'], tmp / 'run', set(), 50)
    check_failed_write('stitch.py', args + ['--part', 'all:1-2'], tmp / 'run', {'book_pages.txt'}, 50, 'part')
    code, _ = run(stitch.main, args + ['--part', 'ALL:1-2'])
    parts = tmp / 'run' / 'parts'
    names = [p.name for p in parts.iterdir()]
    check('a rerun leaves one part where an earlier name differs only in case, and it holds the new text', code == 0
          and [n.lower() for n in names] == ['all.txt'] and 'page 2' in (parts / names[0]).read_text())
    # Where the disk respects case, ALL.txt and all.txt are two files, so a stand-in for same_file calls them one.
    (parts / names[0]).rename(parts / 'all.txt')
    same_file, booktext.same_file = booktext.same_file, lambda a, b: a.name.lower() == b.name.lower()
    code, _ = run(stitch.main, args + ['--part', 'ALL:1-2'])
    booktext.same_file = same_file
    check('a rerun keeps an earlier part that same_file says it has just written',
          code == 0 and (parts / 'all.txt').exists())

    (tmp / 'run' / 'book.txt').write_text('the whole text')
    (parts / 'notes.md').write_text('typed by hand')
    (parts / 'deeper').mkdir()
    (parts / 'deeper' / 'old.txt').write_text('typed by hand')
    code, _ = run(stitch.main, args + ['--part', 'a:1-1'])
    check('a rerun removes only the .txt files directly in parts',
          code == 0 and (tmp / 'run' / 'book.txt').exists() and (tmp / 'run' / 'book_pages.txt').exists()
          and sorted(p.name for p in parts.iterdir()) == ['a.txt', 'deeper', 'notes.md']
          and (parts / 'deeper' / 'old.txt').exists())

    (tmp / 'mine.txt').write_text('typed by hand')
    (parts / 'a.txt').unlink()
    (parts / 'a.txt').symlink_to(tmp / 'mine.txt')
    (parts / 'b.txt').symlink_to('a.txt')
    (parts / 'stale.txt').symlink_to('b.txt')
    (parts / 'loop.txt').symlink_to('loop.txt')
    (parts / 'c.txt').symlink_to(tmp / 'missing.txt')
    code, _ = run(stitch.main, args + ['--part', 'a:1-1', '--part', 'b:2-2', '--part', 'c:1-2'])
    check('a rerun writes nothing through a part that is a symlink', code == 0
          and (tmp / 'mine.txt').read_text() == 'typed by hand' and not (tmp / 'missing.txt').exists())
    check('a part that was a symlink to another part holds its own pages',
          'page 1' in (parts / 'a.txt').read_text() and 'page 2' in (parts / 'b.txt').read_text()
          and 'page 2' not in (parts / 'a.txt').read_text())
    check('a rerun removes a symlink it did not write, even one to a part it wrote or to itself',
          sorted(p.name for p in parts.glob('*.txt')) == ['a.txt', 'b.txt', 'c.txt'])
    if shutil.which('pdftotext'):
        write_pdf(tmp / 'book.pdf', [['1', 'Invented text. ' * 5]])
        (tmp / 'run' / 'book.txt').write_text('an earlier run ' * 20)
        check_failed_write('text_layer.py', [tmp / 'book.pdf', tmp / 'run'], tmp / 'run', set(), 50)
        (tmp / 'junk.pdf').write_text('not a PDF')
        r = subprocess.run([sys.executable, str(SCRIPTS / 'text_layer.py'), str(tmp / 'junk.pdf'), str(tmp / 'run')],
                           capture_output=True, text=True)
        check('text_layer exits non-zero when pdftotext fails, and keeps the earlier book.txt', r.returncode != 0
              and (tmp / 'run' / 'book.txt').read_text() == 'an earlier run ' * 20)
    else:
        skip('a failed write of book.txt', 'pdftotext is not installed')


# --- a machine whose text encoding is not UTF-8 ---------------------------------------------------------------------

# Makes ASCII the encoding Python prints in and reads other programs' output in. It stands in for every locale that is
# not UTF-8, such as Latin-1, because the C locale is on every machine and stops on any character Latin-1 would garble.
ASCII_LOCALE = dict(os.environ, LC_ALL='C', PYTHONCOERCECLOCALE='0', PYTHONUTF8='0')


def run_in_ascii(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True,
                          env=ASCII_LOCALE)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    (tmp / 'img').mkdir()
    (tmp / 'img' / 'p-000.png').write_bytes(b'')
    stub = tmp / 'stub.sh'
    stub.write_text("#!/bin/sh\nprintf '0.1\\t0.2\\tinvent\\303\\251\\342\\200\\231s word\\n'\n")
    stub.chmod(0o755)
    r = run_in_ascii('ocr_pages.py', tmp / 'img', tmp / 'ocr', '--ocr', stub)
    rows = tmp / 'ocr' / 'p-000.ocr.tsv'
    check("ocr_pages reads the OCR program's output as UTF-8", r.returncode == 0
          and rows.read_bytes() == '0.1\t0.2\tinvent\u00e9\u2019s word\n'.encode())
    (tmp / 'book_pages.txt').write_text(booktext.block(1, 0, 'It\u2019s the caf\u00e9.'), encoding='utf-8')
    r = run_in_ascii('ctx.py', tmp / 'book_pages.txt', "1:It's the caf")
    check('ctx prints a character the terminal lacks as an escape', r.returncode == 0
          and 'It\\u2019s the caf\\xe9.' in r.stdout)
    r = subprocess.run(['/bin/sh', '-c', 'exec "$@" >&-', 'sh', sys.executable, str(SCRIPTS / 'ocr_pages.py'),
                        str(tmp / 'img'), str(tmp / 'closed'), '--ocr', str(stub)], capture_output=True, text=True)
    check('ocr_pages runs with its standard output closed', r.returncode == 0
          and (tmp / 'closed' / 'p-000.ocr.tsv').exists())
    repo = tmp / 'caf\u00e9'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    r = run_in_ascii('ocr_pages.py', tmp / 'img', repo / 'ocr', '--ocr', stub)
    check('an output folder in a repository whose path is not ASCII is refused', r.returncode != 0
          and 'is inside a git repository' in r.stderr and not (repo / 'ocr').exists())
    if shutil.which('pdftotext'):
        # Byte 0x92 is a curly apostrophe in the encoding write_pdf's font uses.
        write_pdf(tmp / 'web.pdf', [['1', 'Invented text.', 'It\u0092s at www.example.com'],
                                    ['2', 'More of it.', 'It\u0092s at www.example.com']])
        r = run_in_ascii('text_layer.py', tmp / 'web.pdf', tmp / 'run', '--part', 'all:1-2')
        check('text_layer prints a character the terminal lacks as an escape, and goes on to write the parts',
              r.returncode == 0 and 'It\\u2019s at www.example.com' in r.stdout
              and 'It\u2019s' in (tmp / 'run' / 'parts' / 'all.txt').read_text(encoding='utf-8'))
    else:
        skip('text_layer under an ASCII locale', 'pdftotext is not installed')


# --- the citation checker ------------------------------------------------------------------------------------------

with tempfile.TemporaryDirectory() as tmp:
    bp = pathlib.Path(tmp) / 'book_pages.txt'
    bp.write_text('\n'.join([
        booktext.block(1, 1, 'Front words.'),
        booktext.block(2, 1, 'Alpha Beta Gamma. The first page talks about\ncoupling and cohe-\nsion at length. It ends '
                             'with the start of a quote that'),
        booktext.block(3, 1, 'runs onto the second page. The second page is about schedules and a self-\ncontained '
                             'unit, then a dash -\nNext word.\n[margin] A side note.'),
        booktext.block(4, 1, 'The third page says It\u2019s the Programmer\u2019s job. Zeta Eta Theta.')]), encoding='utf-8')
    code, out = run(ctx.main, [str(bp), '1:Coupling and cohesion', '2:a side note', '2:self-contained unit',
                               '2:dash - Next word', "3:It's the Programmer's job",
                               '1:start of a quote that runs onto the second page'])
    check('ctx finds split words, compounds, curly quotes and a quote over the page break',
          'NOT FOUND' not in out and code == 0)
    code, out = run(ctx.main, [str(bp), '1:coupling'])
    check('ctx prints 260 characters either side by default, in the book\'s case',
          'Alpha Beta Gamma. The first page' in out and 'runs onto the second' in out)
    code, out = run(ctx.main, [str(bp), '1:page talks', '--width', '5'])
    check('--width limits the context', 'irst page talks abou' in out and 'Gamma' not in out and 'coupling' not in out)
    code, out = run(ctx.main, [str(bp), '3:coupling'])
    check('ctx says NOT FOUND for a quote on another page, and exits 1', 'NOT FOUND' in out and code == 1)
    code, out = run(ctx.main, [str(bp), '1:second page is about'])
    check('a quote that starts on the next page is not on the cited page', 'NOT FOUND' in out)
    code, out = run(ctx.main, [str(bp), '--check', '1:cohesion at length', '3:about schedules', '1:about schedules'])
    check('--check says OK on the cited page', out.startswith('OK   1 [1]'))
    check('--check says NEAR for the page before', 'NEAR 3 [2]' in out)
    check('--check says NEAR for the page after', 'NEAR 1 [2]' in out)
    check('--check exits 0 when nothing is a MISS', code == 0)
    code, out = run(ctx.main, [str(bp), '--check', '1:no such words'])
    check('--check says MISS and exits 1 otherwise', 'MISS 1 []' in out and code == 1)
    check('front matter is not a citable page', 'Front' not in ''.join(booktext.read_book(bp).values()))


# --- the scan route: stitch ----------------------------------------------------------------------------------------

def tsv(path, rows):
    path.write_text(''.join(f'{y}\t{x}\t{t}\n' for y, x, t in rows), encoding='utf-8')


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    for d in ('pages', 'text', 'text2', 'run/clean'):
        (tmp / d).mkdir(parents=True)
    clean = tmp / 'run' / 'clean'
    for i in range(6):
        (tmp / 'pages' / f'p-{i:03d}.png').write_bytes(b'')  # stitch reads only the names
        (clean / f'p-{i:03d}_body.png').write_bytes(b'')
    (clean / 'p-002_margin.png').write_bytes(b'')
    # Printed page N is on PDF page N + 2, so image p-00(N+1). Image p-004 is blank.
    for i in (2, 3, 5):
        tsv(tmp / 'text' / f'p-{i:03d}.ocr.tsv', [(0.05, 0.5, str(i - 1)), (0.1, 0.3, 'body')])
    tsv(tmp / 'text2' / 'p-000_body.ocr.tsv', [(0.4, 0.4, 'A Title')])
    tsv(tmp / 'text2' / 'p-002_body.ocr.tsv', [(0.1, 0.3, 'A line that ends in a broken compu-'),
                                                 (0.2, 0.3, 'tation and a kept dash -'), (0.3, 0.3, 'Next line')])
    tsv(tmp / 'text2' / 'p-002_margin.ocr.tsv', [(0.1, 0.1, 'See also'), (0.12, 0.1, 'Chapter 9.')])
    tsv(tmp / 'text2' / 'p-003_body.ocr.tsv', [(0.1, 0.3, 'Page two “naïve”\u2028text.')])
    tsv(tmp / 'text2' / 'p-005_body.ocr.tsv', [(0.1, 0.3, 'Page four text.')])
    for i in (1, 4):
        tsv(tmp / 'text2' / f'p-{i:03d}_body.ocr.tsv', [])  # OCR of a blank page writes an empty file
    args = [str(tmp / 'pages'), str(tmp / 'text2'), str(tmp / 'run'), '--first-pass', str(tmp / 'text'),
            '--part', 'one:1-2', '--part', 'two:3-4']
    code, out = run(stitch.main, args)
    check('stitch finds the offset from the first pass', 'offset 2 agrees with 3 of 6 pages' in out)
    check('stitch lists the blank pages by PDF page number', 'PDF pages [2, 5]' in out)
    text = (tmp / 'run' / 'book_pages.txt').read_text(encoding='utf-8')
    check('stitch labels front matter', text.startswith('===== pdf 1 | front 1 =====\nA Title\n'))
    check('stitch joins a word split at a line end', 'broken computation and' in text)
    check('stitch keeps a dash before a capital', 'kept dash -\nNext line' in text)
    check('stitch puts the margin after the body on one line', 'Next line\n[margin] See also Chapter 9.\n' in text)
    check('stitch keeps an accent, a curly quote and the words after a line separator', 'Page two “naïve”\u2028text.\n' in text)
    check('a blank page still gets its block', '===== pdf 5 | p. 3 =====\n\n' in text)
    two = (tmp / 'run' / 'parts' / 'two.txt').read_text(encoding='utf-8')
    check('a part holds its printed range', '| p. 3 =' in two and '| p. 4 =' in two and '| p. 2 =' not in two)
    code, _ = run(stitch.main, [str(tmp / 'pages'), str(tmp / 'text2'), str(tmp / 'run2'), '--crops', str(clean)])
    check('stitch stops when it has neither an offset nor a first pass', code not in (0, None))
    run(stitch.main, args + ['--offset', '1'])
    check('--offset overrides the first pass', '===== pdf 2 | p. 1 =====' in (tmp / 'run' / 'book_pages.txt').read_text())
    code, _ = run(stitch.main, args + ['--pages', '7'])
    check('stitch stops when the images fall short of the page count', code not in (0, None))

    def stitch_run(*more, out='run'):
        """Run stitch.py as a command, so its message is read too, and return (exit code, stderr)."""
        r = subprocess.run([sys.executable, str(SCRIPTS / 'stitch.py'), args[0], args[1], str(tmp / out), '--offset', '2',
                            *more], capture_output=True, text=True)
        return r.returncode, r.stderr

    margin, kept = tmp / 'text2' / 'p-002_margin.ocr.tsv', (tmp / 'run' / 'book_pages.txt').read_text(encoding='utf-8')
    rows = margin.read_bytes()
    margin.unlink()
    code, err = stitch_run()
    check('stitch stops when a margin crop has no OCR file, names its page, and leaves the earlier text',
          code not in (0, None) and 'no margin OCR for PDF pages [3]' in err
          and (tmp / 'run' / 'book_pages.txt').read_text(encoding='utf-8') == kept)
    (clean / 'p-002_margin.png').unlink()
    check('a page with no margin crop needs no margin OCR file', stitch_run()[0] == 0)
    margin.write_bytes(rows)
    again = f"Delete the _body and _margin files in {clean} and {tmp / 'text2'}, then rerun prep.py and ocr_pages.py"
    code, err = stitch_run()
    check('stitch stops on OCR of a margin crop the folder does not hold', code not in (0, None)
          and 'no margin crop for PDF pages [3]' in err and err.strip().endswith(again))
    (clean / 'p-002_margin.png').write_bytes(b'')
    for name in ('margin', 'body'):
        text, crop = tmp / 'text2' / f'p-002_{name}.ocr.tsv', clean / f'p-002_{name}.png'
        at = text.stat().st_mtime
        os.utime(crop, (at + 9, at + 9))
        code, err = stitch_run()
        check(f'stitch stops on {name} OCR older than its crop', code not in (0, None)
              and f'no {name} OCR for PDF pages [3], or it is older' in err and err.strip().endswith(again))
        os.utime(crop, (at, at))
        check(f'stitch takes {name} OCR as old as its crop', stitch_run()[0] == 0)
    margin.write_bytes(b'')
    check('a margin crop whose OCR found no text passes', stitch_run()[0] == 0)
    margin.write_bytes(rows)
    code, err = stitch_run(out='elsewhere')
    check('stitch stops when it finds no crops, and says to pass --crops', code not in (0, None)
          and '--crops' in err and not (tmp / 'elsewhere' / 'book_pages.txt').exists())
    check('--crops names the folder of crops', stitch_run('--crops', str(clean), out='elsewhere')[0] == 0)
    (clean / 'p-004_body.png').unlink()
    code, err = stitch_run()
    check('stitch stops when the crops folder lacks a page', code not in (0, None) and 'PDF pages [5]' in err)
    (clean / 'p-004_body.png').write_bytes(b'')
    (clean / 'p-004_margin.png').write_bytes(b'')
    for name, rows in (('body', []), ('margin', [(0.1, 0.1, 'Only a margin.')])):
        tsv(tmp / 'text2' / f'p-004_{name}.ocr.tsv', rows)
    code, out = run(stitch.main, args)
    check('stitch lists a page with margin text but no body', 'an empty body: PDF pages [5]' in out)
    (tmp / 'text2' / 'p-003_body.ocr.tsv').unlink()
    margin.unlink()
    code, err = stitch_run()
    check('stitch stops when a body OCR file is missing, and names every page whose OCR failed', code not in (0, None)
          and 'no body OCR for PDF pages [4] and no margin OCR for PDF pages [3]' in err)
    (tmp / 'pages' / 'p-003.png').unlink()
    code, err = stitch_run()
    check('stitch stops when a page image is missing', code not in (0, None) and 'no page image for PDF pages [4]' in err)


# --- the scan route: the OCR runner, with a stand-in OCR program ----------------------------------------------------

import ocr_pages  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    (tmp / 'img').mkdir()
    stub = tmp / 'stub.sh'
    stub.write_text('#!/bin/sh\ncase "$1" in *bad*) echo broken >&2; exit 3;; esac\n'
                    'printf "0.1\\t0.2\\tread %s\\n" "$(basename "$1")"\n')
    stub.chmod(0o755)
    for name in ('p-a.png', 'p-bad.png', 'p-gone.png'):
        (tmp / 'img' / name).write_bytes(b'')
    ocr = lambda: run(ocr_pages.main, [str(tmp / 'img'), str(tmp / 'out'), '--ocr', str(stub), '--jobs', '2'])
    code, out = ocr()
    check('ocr_pages exits 1 when an image fails', code == 1)
    check('a failed image gets no .tsv', not (tmp / 'out' / 'p-bad.ocr.tsv').exists())
    check('a good image gets its rows', (tmp / 'out' / 'p-a.ocr.tsv').read_text() == '0.1\t0.2\tread p-a.png\n')
    check('no partial file is left behind', all(p.name.endswith('.ocr.tsv') for p in (tmp / 'out').iterdir()))
    (tmp / 'out' / 'p-a.ocr.tsv').write_text('kept\n')
    (tmp / 'img' / 'p-gone.png').unlink()
    ocr()
    check('a rerun keeps a .tsv newer than its image', (tmp / 'out' / 'p-a.ocr.tsv').read_text() == 'kept\n')
    check('a rerun removes a .tsv whose image is gone', not (tmp / 'out' / 'p-gone.ocr.tsv').exists())
    future = (tmp / 'out' / 'p-a.ocr.tsv').stat().st_mtime + 60
    os.utime(tmp / 'img' / 'p-a.png', (future, future))
    (tmp / 'out' / 'p-bad.ocr.tsv').write_text('old\n')
    os.utime(tmp / 'img' / 'p-bad.png', (future, future))
    ocr()
    check('a rerun reads an image remade since its .tsv', 'read p-a.png' in (tmp / 'out' / 'p-a.ocr.tsv').read_text())
    check('a failed rerun removes the older .tsv', not (tmp / 'out' / 'p-bad.ocr.tsv').exists())
    (tmp / 'img' / 'p-bad.png').unlink()
    future += 60
    os.utime(tmp / 'img' / 'p-a.png', (future, future))
    r = subprocess.run([sys.executable, '-I', '-c', SMALL_FILES, '10', 'run', str(SCRIPTS / 'ocr_pages.py'),
                        str(tmp / 'img'), str(tmp / 'out'), '--ocr', str(stub)], capture_output=True, text=True)
    check('ocr_pages exits non-zero when its write fails part way', r.returncode != 0 and 'File too large' in r.stderr)
    check('a .tsv older than its image does not outlive a failed write, and no part of the new one stays',
          not list((tmp / 'out').iterdir()))
    (tmp / 'out' / 'p-a.ocr.tsv').write_text('old\n')
    os.utime(tmp / 'out' / 'p-a.ocr.tsv', (1, 1))
    r = subprocess.run([sys.executable, str(SCRIPTS / 'ocr_pages.py'), str(tmp / 'img'), str(tmp / 'out'), '--ocr',
                        str(tmp / 'absent')], capture_output=True, text=True)
    check('a .tsv older than its image does not outlive an OCR program that cannot start', r.returncode != 0
          and not (tmp / 'out' / 'p-a.ocr.tsv').exists())


# --- the scan route: prep and OCR ----------------------------------------------------------------------------------

try:
    from PIL import Image, ImageDraw, ImageFont
    import prep
except ImportError:
    Image = None
    skip('image tests', 'Pillow is not installed')

if Image:
    W, H, GRAY, INK, SOFT = 800, 600, 200, 0, 100
    page = Image.new('L', (W, H), 255)
    d = ImageDraw.Draw(page)
    d.rectangle((300, 100, 760, 300), fill=GRAY)       # a shaded box in the body column
    d.rectangle((320, 150, 700, 170), fill=INK)        # a text line inside it
    d.rectangle((320, 400, 700, 420), fill=SOFT)       # a lighter line below it
    d.rectangle((40, 150, 200, 170), fill=INK)         # a margin note left of the body column
    white = prep.whiten(page, 185)
    check('whiten turns the gray box white', white.getpixel((750, 110)) == 255)
    check('whiten keeps black text black', white.getpixel((400, 160)) == 0)
    check('whiten stretches a darker gray', white.getpixel((400, 410)) == int(SOFT * 255 / 185))
    check('the threshold is a setting', prep.whiten(page, 201).getpixel((750, 110)) < 255)
    check('a pixel exactly at the threshold turns white', prep.whiten(Image.new('L', (1, 1), 185), 185).getpixel((0, 0)) == 255)

    first_pass = '0.25\t0.40\tshort\n0.30\t0.38\t' + 'x' * 50 + '\n0.40\t0.40\t' + 'y' * 50 + '\n0.5\t0.42\t' + 'z' * 46
    check('the body column starts at the 10th percentile x of long lines', prep.body_left(first_pass, 45) == 0.38)
    check('--percentile picks another rank', prep.body_left(first_pass, 45, 50) == 0.40)
    # 14 body lines at the column edge and 17 indented ones, the shape that pulled a median cut into the text.
    indented = ''.join(f'0.{k:02d}\t0.27\t{"b" * 50}\n' for k in range(14))
    indented += ''.join(f'0.{k:02d}\t{0.31 + (k % 2) / 100}\t{"i" * 50}\n' for k in range(14, 31))
    check('indented lines do not move the body edge', prep.body_left(indented, 45) == 0.27)
    check('no long line gives no body column', prep.body_left('0.1\t0.4\tshort', 45) is None)
    check('a line of exactly --min-chars is not long', prep.body_left('0.1\t0.4\t' + 'a' * 45, 45) is None)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        for d_ in ('pages', 'text'):
            (tmp / d_).mkdir()
        page.save(tmp / 'pages' / 'p-000.png')
        page.save(tmp / 'pages' / 'p-001.png')
        (tmp / 'text' / 'p-000.ocr.tsv').write_text(first_pass)  # p-001 has no first pass
        code, out = run(prep.main, [str(tmp / 'pages'), str(tmp / 'text'), str(tmp / 'clean')])
        check('prep lists a page with no first pass', "1 pages had no first-pass .tsv: ['p-001']" in out)
        check('prep writes a body and a margin crop, and only a body crop with no first pass',
              sorted(p.name for p in (tmp / 'clean').iterdir()) == ['p-000_body.png', 'p-000_margin.png', 'p-001_body.png'])
        body = Image.open(tmp / 'clean' / 'p-000_body.png')
        margin = Image.open(tmp / 'clean' / 'p-000_margin.png')
        cut = int(W * (0.38 - 0.02))
        check('the body crop starts just left of the body column, padded and doubled',
              body.size == ((W - cut + 128) * 2, (H + 128) * 2))
        check('the margin crop is the rest, padded and doubled', margin.size == ((cut + 128) * 2, (H + 128) * 2))
        check('the margin note lands in the margin crop', margin.getpixel(((64 + 100) * 2, (64 + 160) * 2)) == 0)
        check('the body crop has no margin note', body.crop((0, 0, 64 * 2 + 10, body.height)).getextrema() == (255, 255))
        check('the gray box is white in the body crop', body.getpixel(((64 + 740 - cut) * 2, (64 + 110) * 2)) == 255)
        run(prep.main, [str(tmp / 'pages'), str(tmp / 'text'), str(tmp / 'fixed'), '--split', '0.5',
                        '--border', '10', '--scale', '1'])
        check('--split, --border and --scale override the defaults',
              Image.open(tmp / 'fixed' / 'p-001_body.png').size == (W // 2 + 20, H + 20))
        run(prep.main, [str(tmp / 'pages'), str(tmp / 'text'), str(tmp / 'clean'), '--split', '0.04'])
        dots = Image.frombytes('L', (W, H), bytes(n * n % 251 for n in range(W * H)))  # so the crops compress badly
        dots.save(tmp / 'pages' / 'p-000.png')
        check_failed_write('prep.py', [tmp / 'pages', tmp / 'text', tmp / 'clean', '--split', '0.5'], tmp / 'clean',
                           set(), 300)
        (tmp / 'wide').mkdir()
        Image.new('L', (1000, 100), 255).save(tmp / 'wide' / 'p-000.png')
        (tmp / 'wtext').mkdir()
        (tmp / 'wtext' / 'p-000.ocr.tsv').write_text(indented)
        run(prep.main, [str(tmp / 'wide'), str(tmp / 'wtext'), str(tmp / 'wclean')])
        check('the default cut sits 0.02 left of the edge, between the margin notes and the body',
              Image.open(tmp / 'wclean' / 'p-000_margin.png').size == ((250 + 128) * 2, (100 + 128) * 2))
        run(prep.main, [str(tmp / 'wide'), str(tmp / 'wtext'), str(tmp / 'wclean'), '--percentile', '50'])
        check('--percentile reaches the cut', Image.open(tmp / 'wclean' / 'p-000_margin.png').size[0] == (290 + 128) * 2)
        (tmp / 'wtext' / 'p-000.ocr.tsv').write_text('0.1\t0.3\tonly short lines\n')
        code, out = run(prep.main, [str(tmp / 'wide'), str(tmp / 'wtext'), str(tmp / 'wclean')])
        check('prep lists a page with no long line', "1 pages had no line over 45 characters: ['p-000']" in out)
        check('a margin narrower than --min-margin gets no crop, and its old crop is removed',
              sorted(p.name for p in (tmp / 'clean').iterdir()) == ['p-000_body.png', 'p-001_body.png'])

    font = next((f for f in ('/System/Library/Fonts/Helvetica.ttc', '/System/Library/Fonts/Supplemental/Arial.ttf')
                 if os.path.exists(f)), None)
    if sys.platform != 'darwin' or not shutil.which('swiftc') or not font:
        print('skip Vision OCR test: it needs macOS, swiftc and a system font')
    else:
        import ocr_pages
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            for d_ in ('pages', 'text'):
                (tmp / d_).mkdir()
            big, small = ImageFont.truetype(font, 26), ImageFont.truetype(font, 20)
            im = Image.new('L', (1100, 1400), 255)
            d = ImageDraw.Draw(im)
            d.rectangle((330, 180, 1060, 420), fill=210)
            lines = ['Shaded boxes hold the case studies in this book', 'and their words must survive the second pass',
                     'even when the gray behind them is quite dark', 'so the threshold whitens the shading first']
            for k, s in enumerate(lines):
                d.text((350, 200 + 50 * k), s, font=big, fill=0)
            for k, s in enumerate(['Body text continues below the box with a', 'second line of ordinary prose here']):
                d.text((350, 520 + 50 * k), s, font=big, fill=0)
            d.text((40, 520), 'CROSS-REF', font=small, fill=0)
            d.text((40, 550), 'See chapter nine.', font=small, fill=0)
            im.save(tmp / 'pages' / 'p-000.png')
            code, _ = run(ocr_pages.main, [str(tmp / 'pages'), str(tmp / 'text'), '--jobs', '2'])
            check('ocr_pages OCRs a whole page', code == 0 and (tmp / 'text' / 'p-000.ocr.tsv').exists())
            run(prep.main, [str(tmp / 'pages'), str(tmp / 'text'), str(tmp / 'clean')])
            code, _ = run(ocr_pages.main, [str(tmp / 'clean'), str(tmp / 'text2'), '--glob', '*.png',
                                           '--ocr', str(tmp / 'bin' / 'ocr')])
            run(stitch.main, [str(tmp / 'pages'), str(tmp / 'text2'), str(tmp / 'run'), '--crops',
                              str(tmp / 'clean'), '--offset', '0'])
            text = (tmp / 'run' / 'book_pages.txt').read_text(encoding='utf-8')
            body_text, _, margin_text = text.partition('[margin]')
            check('the shaded box text survives the second pass', 'gray behind them is quite dark' in body_text)
            check('the margin note lands on the margin line', 'See chapter nine.' in margin_text)
            check('no margin word leaks into the body', 'CROSS-REF' not in body_text)

print('all passed' if not failures else f'{failures} failed')
sys.exit(1 if failures else 0)
