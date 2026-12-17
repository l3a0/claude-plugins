#!/usr/bin/env python3
"""Tests for skills/book-to-rules/scripts on a synthetic book.

    python3 tests/test_book_to_rules.py

The fixture is invented text in every header form booktext.py reads, printed pages and Kindle screens, so it holds
no book text and runs on the Linux CI runner. fine_merge.py runs on invented paragraphs in throwaway repositories.
"""
import glob, json, os, shutil, stat, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'skills', 'book-to-rules', 'scripts')
sys.path.insert(0, SCRIPTS)

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


PAGES = """===== pdf 1 | front 0 =====
Front matter about the edition.
===== pdf 2 | p. 1 =====
Chapter one opens with a claim about one writer per fact, which the
book makes once here.
===== pdf 3 | p. 2 =====
A sentence that breaks across the page with a hyphenated compu-
tation and ends on a “curly” quote. The tuning procedure starts
===== pdf 4 | p. 3 =====
measured before and after every change. The last line of this page splits a recon-
[margin]
A margin quote the owner highlighted.
===== pdf 5 | p. 4 =====
ciliation step across the break. Chapter two talks about estimates that converge late,
a high–low range, the ﬁrst ﬁle, and a soft­hyphen.
Repeated sentence for the mapper to find twice.
===== pdf 6 | front =====
Unnumbered front matter from an older run.
===== pdf 7 | p. 5 =====
Page five opens with a unique line for the anchor.
Repeated sentence for the mapper to find twice.
Closing words of page five come after the repeat.
"""

SCREENS = """===== b000 | Page 7 of 90 ● 0% | Location 52 of 900 =====
Preface text on the first screen.
===== b001 | Location 80 of 900 ● 9% =====
Screen two holds the lease and the fencing token.
===== b002 |  =====
A screen whose capture lost its footer.
===== b003 | Location 112 of 900 ● 12% =====
Screen four holds the outbox and the journal.
"""

KPAGES = """===== b000 | Page 160 of 300 ● 50% =====
The first screen of page one sixty.
===== b001 | Page 160 of 300 ● 50% =====
The second screen of the same page holds the claim.
===== b002 | Page 162 of 300 ● 51% =====
A later page entirely.
"""

APPROX = """===== b000 | Page 7 of 90 ● 0% | Location ~100 =====
Estimated screen one about replication lag.
===== b001 | Page 8 of 90 ● 1% | Location ~130 =====
Estimated screen two about quorum reads.
"""


def run(script, *args, cwd=None, env=None):
    p = subprocess.run([sys.executable, '-I', os.path.join(SCRIPTS, script), *args], capture_output=True, text=True,
                       cwd=cwd, env=env)
    return p.returncode, p.stdout, p.stderr


def oks(out):
    return sum(line.startswith('OK') for line in out.splitlines())


with tempfile.TemporaryDirectory() as d:
    def write(name, text):
        path = os.path.join(d, name)
        open(path, 'w', encoding='utf-8').write(text)
        return path

    pages, screens, kpages, approx = (write(n, t) for n, t in (('book_pages.txt', PAGES), ('book.txt', SCREENS),
                                                              ('kp.txt', KPAGES), ('approx.txt', APPROX)))

    import booktext
    blocks = booktext.load(pages)
    check('loader reads every page form, numbering a bare front from its pdf source',
          [b.cite() for b in blocks] == ['front0', '1', '2', '3', '4', 'front6', '5'])
    check('parse_key reads every key form',
          [booktext.parse_key(k) for k in ('73', 'xiv', 'front2', 'loc1500', 'L1500', 'L~1500', 'kp160')]
          == [('p', '73', False), ('p', 'xiv', False), ('front', 2, False), ('loc', 1500, False),
              ('loc', 1500, False), ('loc', 1500, True), ('kp', 160, False)])
    sb = booktext.load(screens)
    check('an empty label still opens a block', len(sb) == 4 and sb[2].kind == 'label')
    check('a label with a page and a location is cited by location', sb[0].cite() == 'loc52')
    check('a location falls in the screen that starts at or before it, the start itself included',
          booktext.find(sb, 'loc100') == (1, 1) and booktext.find(sb, 'loc80') == (1, 1)
          and booktext.find(sb, 'loc112') == (3, 3))
    check('a location before the first screen or past the last names none',
          booktext.find(sb, 'loc10') is None and booktext.find(sb, 'loc901') is None)
    check('a Kindle page takes every screen that shows it, and a missing page falls back',
          booktext.find(booktext.load(kpages), 'kp160') == (0, 1) and booktext.find(booktext.load(kpages), 'kp161')
          == (0, 1))
    check('an estimated location is read and cited with a tilde', booktext.load(approx)[1].cite() == 'L~130')
    code, _, err = run('pg.py', write('broken.txt', '===== p. 1 =====\nno separator\n===== pdf 2 | p. 2 =====\nx\n'),
                       '2:x y z')
    check('a header-like line that does not parse is reported', 'did not parse' in err)

    code, out, _ = run('pg.py', pages, '1:one writer per fact', '2:a hyphenated computation', '2:a "curly" quote',
                       '2:procedure starts measured before', '3:margin quote the owner')
    check('pg passes a phrase on its page, across a line-end hyphen, a curly quote, a page break and a margin',
          code == 0 and oks(out) == 5)
    code, out, _ = run('pg.py', pages, '3:splits a reconciliation step')
    check('pg passes a phrase that runs from a page with a margin onto the next, across a hyphen', code == 0)
    code, out, _ = run('pg.py', pages, '4:a high-low range, the first file, and a softhyphen')
    check('pg folds an en dash, a ligature and a soft hyphen', code == 0)
    code, out, _ = run('pg.py', pages, '2:measured before and after')
    check('pg flags a citation one page early as NEAR', code == 1 and out.startswith('NEAR') and "'3'" in out)
    code, out, _ = run('pg.py', pages, '3:ciliation step across the break')
    check('pg flags a phrase that only starts on the next page as NEAR', code == 1 and out.startswith('NEAR'))
    code, out, _ = run('pg.py', pages, '2:one writer per fact')
    check('pg flags a citation one page late as NEAR', code == 1 and out.startswith('NEAR') and "'1'" in out)
    code, out, _ = run('pg.py', pages, '4:one writer per fact')
    check('pg flags a citation two pages off as MISS and names the right page',
          code == 1 and out.startswith('MISS') and "['1']" in out)
    code, out, _ = run('pg.py', pages, '99:the outbox holds')
    check('pg flags a page the text lacks as NOKEY', code == 1 and out.startswith('NOKEY'))
    code, out, _ = run('pg.py', pages, '1:', '1:one', ':one writer per')
    check('pg refuses an empty phrase, a one-word phrase and an empty key',
          code == 1 and oks(out) == 0 and 'SHORT' in out and out.count('BAD') == 2)
    code, out, _ = run('pg.py', screens, 'loc100:the fencing token', 'L130:holds the outbox')
    check('pg checks Kindle locations', code == 0 and oks(out) == 2)
    code, out, _ = run('pg.py', kpages, 'kp160:same page holds the claim')
    check('pg checks a Kindle page across its screens', code == 0)
    code, out, _ = run('pg.py', approx, 'L~100:about quorum reads', 'loc100:about quorum reads')
    check('pg accepts a neighbouring screen only for a key written approximate',
          code == 1 and out.startswith('OK~') and 'NEAR' in out)
    cites = write('cites.txt', '# a comment\n1:one writer per\n\n4:estimates that converge\n')
    code, out, _ = run('pg.py', pages, '--file', cites)
    check('pg reads citations from a file and skips comments', code == 0 and '2 of 2 OK' in out)
    code, out, _ = run('pg.py', pages, '--file', write('empty.txt', '# nothing\n'))
    check('pg fails when there is nothing to check', code == 1)

    code, out, _ = run('ctx.py', pages, '4:estimates that converge')
    check('ctx prints the passage around the phrase', 'chapter two talks about estimates' in out)
    code, out, _ = run('ctx.py', pages, '3:splits a reconciliation step')
    check('ctx shows the joined passage pg passed', 'OK:' in out and 'reconciliation step across' in out)
    code, out, _ = run('ctx.py', pages, '4:one writer per')
    check('ctx says where a phrase it cannot find on the page is', 'MISS' in out and "['1']" in out)
    code, out, _ = run('ctx.py', '--grep', pages, '4:estimates? that (con|di)verge')
    check('ctx --grep takes a regular expression', code == 0 and 'Chapter two talks about estimates' in out)
    code, out, _ = run('ctx.py', '--grep', pages, '4:ESTIMATES THAT')
    check('ctx --grep ignores case', 'Chapter two talks about estimates' in out)
    code, out, _ = run('ctx.py', '--grep', pages, '3:talks about estimates')
    check('ctx --grep also searches the next block', '1 block(s)' in out and 'p. 4' in out)
    code, out, _ = run('ctx.py', '--grep', pages, '3:nothing in this book says this')
    check('ctx --grep says when no block matches', code == 0 and '0 block(s)' in out)
    code, out, _ = run('ctx.py', '--grep', pages, '4:(', '4:ESTIMATES THAT')
    check('ctx --grep names a bad pattern and goes on to the next', 'BADREGEX' in out and '1 block(s)' in out)
    code, out, _ = run('ctx.py', '--grep', pages, '4:', '4')
    check('ctx --grep refuses an empty pattern rather than match every block', out.count('EMPTY') == 2)
    code, out, _ = run('ctx.py', '--grep', pages, '999:estimates')
    check('ctx --grep says when the key names nothing', 'NOKEY' in out)

    parts = os.path.join(d, 'parts')
    code, out, _ = run('split_parts.py', pages, parts, '1-ch1=1', '2-ch2=4')
    one = open(os.path.join(parts, '1-ch1.txt'), encoding='utf-8').read()
    two = open(os.path.join(parts, '2-ch2.txt'), encoding='utf-8').read()
    check('split keeps headers and splits at the chapter start',
          one.startswith('===== pdf 2 | p. 1 =====') and '| p. 3 =====' in one and 'Chapter two' not in one
          and two.startswith('===== pdf 5 | p. 4 ====='))
    check('split reports the front matter it left out', 'left out 1 blocks' in out)
    code, out, err = run('split_parts.py', pages, parts, '1-a=3', '2-b=1')
    check('split refuses starts out of book order', code != 0 and 'book order' in err)
    code, out, err = run('split_parts.py', pages, parts, '1-a=1', '2-b=1')
    check('split refuses a repeated start', code != 0 and 'book order' in err)
    code, out, _ = run('pg.py', os.path.join(parts, '1-ch1.txt'), '3:margin quote the owner')
    check('a part file is itself checkable', code == 0)
    # The book's text can be the output of any part. A hard link shows on Linux what a change of case shows on macOS.
    home = os.path.join(d, 'same_folder')
    os.mkdir(home)
    book, other = os.path.join(home, 'book_pages.txt'), os.path.join(home, 'second_name.txt')
    shutil.copy(pages, book)
    os.link(book, other)
    code, out, err = run('split_parts.py', book, os.path.join(home, 'new', '..'), 'book_pages=4', '--force')
    check('split refuses the book text through a folder that does not exist yet', code != 0 and 'refusing to write' in err
          and open(book, encoding='utf-8').read() == PAGES)
    shutil.copy(pages, book)
    for names in (('ch', 'ch'), ('ch', 'CH'), ('./ch', 'ch'), ('caf\u00e9', 'cafe\u0301'),
                  ('stra\u00dfe', 'STRASSE'), ('ch', os.path.join(os.path.realpath(home), 'twice', 'ch'))):
        code, out, err = run('split_parts.py', book, os.path.join(home, 'twice'), names[0] + '=1', names[1] + '=4')
        check(f'split refuses two parts named {" and ".join(names)}', code != 0 and 'share a file' in err
              and not os.path.exists(os.path.join(home, 'twice')))
    linked = os.path.join(d, 'linked_parts')
    os.mkdir(linked)
    with open(os.path.join(linked, 'b.txt'), 'w') as f:
        f.write('an earlier part')
    os.symlink('b.txt', os.path.join(linked, 'a.txt'))
    code, out, err = run('split_parts.py', book, linked, 'a=1', 'b=4', '--force')
    check('split refuses two parts where one is a link to the other', code != 0 and 'share a file' in err
          and open(os.path.join(linked, 'b.txt')).read() == 'an earlier part')
    stitched = os.path.join(home, 'book.txt')
    with open(stitched, 'w') as f:
        f.write('another capture')
    os.unlink(other)
    shutil.copy(pages, other)
    for folder in (home, os.path.join(home, 'new', '..')):
        code, out, err = run('split_parts.py', book, folder, '1-first=1', 'second_name=3', 'book=4')
        check('split names every existing part file without --force, before it writes any part', code != 0
              and 'Pass --force' in err and 'second_name.txt' in err and 'book.txt' in err
              and open(stitched).read() == 'another capture' and not os.path.exists(os.path.join(home, '1-first.txt')))
        shutil.rmtree(os.path.join(home, 'new'), ignore_errors=True)
    os.unlink(other)
    os.link(book, other)
    code, out, err = run('split_parts.py', book, home, 'book=4', '--force')
    check('split replaces an existing part file with --force', code == 0 and open(stitched).read() != 'another capture')
    for part, kind in (('book_pages', 'its own name'), ('second_name', 'a hard link'), ('BOOK_PAGES', 'a change of case')):
        if not os.path.exists(os.path.join(home, part + '.txt')):
            print(f'skip split on {kind}: this filesystem respects case')
            continue
        code, out, err = run('split_parts.py', book, home, '1-first=1', part + '=4', '--force')
        check(f'split refuses a part that would replace the book text under {kind}, before it writes any part',
              code != 0 and 'refusing to write' in err and open(book, encoding='utf-8').read() == PAGES
              and not os.path.exists(os.path.join(home, '1-first.txt')))
        shutil.copy(pages, book)
        if os.path.exists(os.path.join(home, '1-first.txt')):
            os.unlink(os.path.join(home, '1-first.txt'))

    hl = write('hl.json', json.dumps({'highlights': [
        {'loc': '10', 'text': 'Chapter one opens with a claim about one writer per fact', 'note': 'keep'},
        {'loc': '20', 'text': 'A margin quote the owner highlighted.', 'note': ''},
        {'loc': '30', 'text': 'Nothing in this book says this sentence at all', 'note': ''},
        {'loc': '40', 'text': 'XQZJ damaged by OCR here, then: Chapter two talks about estimates that converge late',
         'note': ''},
        {'loc': '40', 'text': 'Page five opens with a unique line for the anchor.', 'note': ''},
        {'loc': '50', 'text': 'Repeated sentence for the mapper to find twice.', 'note': ''},
        {'loc': '55', 'text': 'Closing words of page five come after the repeat.', 'note': ''},
        {'loc': '60', 'text': 'A margin quote the owner highlighted ZZZZ junk junk', 'note': ''}]}))
    out_json = os.path.join(d, 'hl_pages.json')
    code, out, _ = run('hlmap.py', pages, hl, out_json)
    rows = json.load(open(out_json, encoding='utf-8'))
    check('hlmap maps body and margin highlights, falls back past a damaged start or a damaged end, marks a miss',
          [h['page'] for h in rows] == ['1', '3', '?', '4', '5', '5', '5', '3'] and 'mapped 7 of 8' in out)
    check('hlmap places a repeated match by location order, not at its first copy, and names the other copy',
          rows[5].get('also') == ['4'] and '1 repeats placed by location order' in out)
    check('hlmap flags a match that breaks location order, and not two highlights at one location on two pages',
          rows[7].get('check') == 'out of location order' and '1 out of location order' in out
          and not any(h.get('check') for h in rows[:7]))
    with open(out_json, 'rb') as f:
        earlier = f.read()
    with open(out_json, 'ab') as f:
        f.write(b' ')
    code, out, err = run('hlmap.py', pages, hl, out_json)
    with open(out_json, 'rb') as f:
        check('hlmap refuses to replace an existing output without --force', code != 0 and 'pass --force' in err
              and f.read() == earlier + b' ')
    code, out, err = run('hlmap.py', pages, hl, out_json, '--force')
    with open(out_json, 'rb') as f:
        check('hlmap replaces an existing output with --force', code == 0 and f.read() == earlier)
    code, out, _ = run('hlmap.py', pages, hl, os.path.join(d, 'nope', '..', 'hl_pages.json'))
    with open(out_json, 'rb') as f:
        check('hlmap writes nothing through a folder that does not exist', code != 0 and f.read() == earlier)
    code, out, err = run('hlmap.py', pages, hl, hl, '--force')
    check('hlmap refuses to write over its input even with --force', code != 0 and 'overwrite' in err)
    # A 300-byte limit on every file makes the write fail part way, as a full disk would.
    small = ("import resource, runpy, sys\nresource.setrlimit(resource.RLIMIT_FSIZE, (300, 300))\n"
             "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
    for script, args, kept_path in (('hlmap.py', [pages, hl, out_json, '--force'], out_json),
                                    ('split_parts.py', [pages, parts, '1-ch1=1', '2-ch2=4', '--force'],
                                     os.path.join(parts, '1-ch1.txt'))):
        with open(kept_path, 'rb') as f:
            before = f.read()
        names = os.listdir(os.path.dirname(kept_path))
        r = subprocess.run([sys.executable, '-I', '-c', small, os.path.join(SCRIPTS, script), *args],
                           capture_output=True, text=True)
        with open(kept_path, 'rb') as f:
            check(f'{script} exits non-zero on a failed write and keeps the earlier output', r.returncode != 0
                  and 'File too large' in r.stderr and f.read() == before)
        check(f'{script} leaves no temporary file after a failed write',
              sorted(os.listdir(os.path.dirname(kept_path))) == sorted(names))
    code, out, err = run('hlmap.py', pages, hl, hl)
    check('hlmap refuses to write over its input', code != 0 and 'overwrite' in err)
    # A hard link and a symlink are second names for one file on every filesystem, so they show on Linux what a change
    # of case shows on macOS. The last run fails every os.stat of the output, as a faulty disk would.
    disk_error = ("import errno, os, runpy, sys\n"
                  "real, out = os.stat, sys.argv[1]\n"
                  "def stat(path, *args, **kwargs):\n"
                  "    if path == out:\n"
                  "        raise OSError(errno.EIO, 'injected disk error', path)\n"
                  "    return real(path, *args, **kwargs)\n"
                  "os.stat = stat\n"
                  "sys.argv = sys.argv[2:]\n"
                  "runpy.run_path(sys.argv[0], run_name='__main__')\n")
    script, link = os.path.join(SCRIPTS, 'hlmap.py'), os.path.join(d, 'second_name')
    for name, path in (('book text', pages), ('highlights', hl)):
        with open(path, 'rb') as f:
            before = f.read()
        for kind, make, wrap, want in (
                ('refuses to write over a hard link to', os.link, [], 'overwrite'),
                ('refuses to write over a symlink to', os.symlink, [], 'overwrite'),
                ('stops on a disk error while comparing the output with', os.link, ['-c', disk_error, link],
                 'injected disk error')):
            make(path, link)
            r = subprocess.run([sys.executable, '-I', *wrap, script, pages, hl, link, '--force'], capture_output=True,
                               text=True)
            with open(path, 'rb') as f:
                kept = f.read() == before
            check(f'hlmap {kind} its {name}', r.returncode != 0 and want in r.stderr and kept)
            os.unlink(link)
            with open(path, 'wb') as f:
                f.write(before)
    code, out, err = run('hlmap.py', os.path.join(d, 'missing.txt'), hl, os.path.join(d, '.', 'missing.txt'))
    check('hlmap refuses an output named as an input that does not exist yet', code != 0 and 'overwrite' in err)
    code, out, err = run('hlmap.py', os.path.join(d, 'missing.txt'), hl, out_json, '--force')
    check('hlmap names a missing input rather than failing on the comparison', code != 0 and 'samefile' not in err
          and 'missing.txt' in err)

    # safe_output.py ships in five skills, and nothing else keeps the copies level.
    copies = {}
    for path in glob.glob(os.path.join(HERE, '..', 'skills', '*', 'scripts', 'safe_output.py')):
        with open(path, encoding='utf-8') as f:
            copies[os.path.basename(os.path.dirname(os.path.dirname(path)))] = f.read()
    check("the five skills' copies of safe_output.py are the same", len(set(copies.values())) == 1
          and set(copies) == {'ask-team', 'book-text', 'book-to-rules', 'kindle-highlights',
                              'rewrite-calls'})

    clean = write('clean.md', '+ A rule paraphrases the book and cites p. 4.\n')
    copied = write('copied.md', '+ The rule says: Chapter two talks about estimates that converge late.\n')
    code, out, _ = run('overlap.py', pages, clean)
    check('overlap passes a paraphrase', code == 0)
    code, out, _ = run('overlap.py', pages, copied)
    check('overlap flags a run of six words copied from any page', code == 1 and 'copied.md:1: 8 words' in out)

    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')

    def git(repo, *args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c',
                               'commit.gpgsign=false', *args], cwd=repo, capture_output=True, text=True)

    def two_sides(name, versions):
        """A repository whose main and theirs branches changed paths from one base, as {path: (base, ours, theirs)}."""
        repo = os.path.join(d, name)
        os.makedirs(repo)

        def commit(side):
            for path, texts in versions.items():
                full = os.path.join(repo, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                if texts[side] is None:
                    if os.path.exists(full):
                        os.remove(full)
                else:
                    text = texts[side]
                    open(full, 'wb').write(text if isinstance(text, bytes) else text.encode())
            git(repo, 'add', '.')
            git(repo, 'commit', '-m', 'change')

        git(repo, 'init', '-b', 'main')
        commit(0)
        git(repo, 'checkout', '-b', 'theirs')
        commit(2)
        git(repo, 'checkout', 'main')
        commit(1)
        return repo

    def stopped_merge(name, base, ours, theirs, path='doc.md', also=None):
        repo = two_sides(name, {path: (base, ours, theirs), **(also or {})})
        git(repo, 'merge', 'theirs')
        return repo, os.path.join(repo, path)

    def fine_merge(repo, *paths, cwd=None, env=None):
        return run('fine_merge.py', *paths, cwd=cwd or repo, env=env)

    def read(path):
        return open(path, 'rb').read().decode()

    def edited(text, *swaps):
        for old, new in swaps:
            text = text.replace(old, new)
        return f'{text}\n'

    para = 'First claim here, second claim here, third claim here, fourth claim here.'
    apart = f'{para}\n', edited(para, ('First', 'Opening')), edited(para, ('third', 'other'))
    joined = 'Opening claim here, second claim here, other claim here, fourth claim here.\n'

    repo, doc = stopped_merge('apart', *apart)
    check('fine_merge starts from a paragraph git itself stops on', '<<<<<<<' in read(doc))
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge joins changes to two clauses of one paragraph',
          code == 0 and 'doc.md: 0 conflicts' in out and read(doc) == joined)
    shown = git(repo, 'diff', '--', 'doc.md').stdout
    check('git diff lists the joined paragraph for reading, as the skill says', 'Opening claim here, second' in shown)

    repo, doc = stopped_merge('appended', f'{para}\n', f'{para} A fifth sentence on the end.\n',
                              edited(para, ('third', 'other')))
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge joins a sentence added to a paragraph\'s end with a change to a clause just before the last',
          code == 0 and read(doc)
          == 'First claim here, second claim here, other claim here, fourth claim here. A fifth sentence on the end.\n')

    repo, doc = stopped_merge('same', f'{para}\n', edited(para, ('second', 'ours')), edited(para, ('second', 'mine')))
    code, out, _ = fine_merge(repo, 'doc.md')
    expected = ['First claim here,', '<<<<<<< ours', ' ours claim here,', '=======', ' mine claim here,',
                '>>>>>>> theirs', ' third claim here, fourth claim here.', '']
    check('fine_merge keeps a clause both sides changed in conflict, each marker at the start of its own line',
          code == 1 and 'doc.md: 1 conflicts' in out and read(doc).split('\n') == expected)

    prose = ('Alpha one;\tbeta two? gamma  three! delta: epsilon, trailing one. \r\n'
             'next café line, no line end.').encode() + b' \xe9.'
    repo, doc = stopped_merge('exact', prose, prose.replace(b'Alpha', b'Ours'), prose.replace(b'epsilon', b'Theirs'))
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge keeps tabs, double spaces, a carriage return, stray bytes and a missing last line end exactly',
          code == 0 and open(doc, 'rb').read() == prose.replace(b'Alpha', b'Ours').replace(b'epsilon', b'Theirs'))

    repo, doc = stopped_merge('crlf', 'a\r\nb\r\nc\r\n', 'a\r\nours\r\nc\r\n', 'a\r\nmine\r\nc\r\n')
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge exits 1 on a conflict in a file with carriage returns',
          code == 1 and 'doc.md: 1 conflicts' in out and '<<<<<<< ours\r\n' in read(doc))

    shown = '<<<<<<< ours\n\n'
    repo, doc = stopped_merge('literal', shown + apart[0], shown + apart[1], shown + apart[2])
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge exits 0 on a clean merge of text that shows a conflict marker',
          code == 0 and 'doc.md: 0 conflicts' in out and read(doc) == shown + joined)

    for n, mark in enumerate('.,:;?!'):
        text = f'one{mark} keep{mark} two'
        repo, doc = stopped_merge(f'mark{n}', f'{text}\n', edited(text, ('one', 'ONE')), edited(text, ('two', 'TWO')))
        code, _, _ = fine_merge(repo, 'doc.md')
        check(f'fine_merge cuts at {mark}', code == 0 and read(doc) == edited(text, ('one', 'ONE'), ('two', 'TWO')))

    for n, mark in enumerate(')]"\'-'):
        text = f'one{mark} keep{mark} two'
        repo, doc = stopped_merge(f'no-mark{n}', f'{text}\n', edited(text, ('one', 'ONE')),
                                  edited(text, ('two', 'TWO')))
        code, out, _ = fine_merge(repo, 'doc.md')
        check(f'fine_merge does not cut at {mark}', code == 1 and 'doc.md: 1 conflicts' in out)

    repo, doc = stopped_merge('neighbours', 'One, two\n', '1, two\n', 'One, 2\n')
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge conflicts on two neighbouring clauses, since no unchanged clause sits between them',
          code == 1 and read(doc) == '<<<<<<< ours\n1, two\n=======\nOne, 2\n>>>>>>> theirs\n')

    def clauses(count, **swaps):
        """A paragraph of count changeable clauses, each followed by four that never change."""
        return ', '.join(f'{swaps.get(f"c{i}", f"c{i}")}, k{i}a, k{i}b, k{i}c, k{i}d' for i in range(count)) + '.\n'

    repo, doc = stopped_merge('two', clauses(2), clauses(2, c0='ours', c1='ours'), clauses(2, c0='mine', c1='mine'))
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge counts two conflicts in one file', code == 1 and 'doc.md: 2 conflicts' in out)

    for count, shown in ((126, '126'), (127, '127 or more'), (128, '127 or more')):
        ours, mine = (clauses(count, **{f'c{i}': word for i in range(count)}) for word in ('ours', 'mine'))
        repo, doc = stopped_merge(f'many{count}', clauses(count), ours, mine)
        code, out, _ = fine_merge(repo, 'doc.md')
        check(f'fine_merge writes all {count} conflicts and prints {shown}, past which git merge-file caps its status',
              code == 1 and f'doc.md: {shown} conflicts' in out and read(doc).count('<<<<<<< ours\n') == count)

    both = {'a.md': apart, 'b.md': (f'{para}\n', edited(para, ('second', 'ours')), edited(para, ('second', 'mine')))}
    for name, paths in (('ab', ('a.md', 'b.md')), ('ba', ('b.md', 'a.md'))):
        repo = two_sides(name, both)
        git(repo, 'merge', 'theirs')
        code, out, _ = fine_merge(repo, *paths)
        check(f'fine_merge merges every path and exits 1 when one conflicts, given {paths[0]} first',
              code == 1 and 'a.md: 0 conflicts' in out and 'b.md: 1 conflicts' in out
              and read(os.path.join(repo, 'a.md')) == joined and '<<<<<<< ours' in read(os.path.join(repo, 'b.md')))

    repo = two_sides('rebase', {'doc.md': apart})
    git(repo, 'checkout', 'theirs')
    git(repo, 'rebase', 'main')
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge keeps both sides at a rebase stop', code == 0 and read(os.path.join(repo, 'doc.md')) == joined)

    repo = two_sides('pick', {'doc.md': apart})
    git(repo, 'cherry-pick', 'theirs')
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge keeps both sides at a cherry-pick stop',
          code == 0 and read(os.path.join(repo, 'doc.md')) == joined)

    def commit_text(repo, text):
        open(os.path.join(repo, 'doc.md'), 'wb').write(text.encode())
        git(repo, 'add', '.')
        git(repo, 'commit', '-m', 'change')

    def line(beta, zeta, keep):
        return f'Alpha one, beta {beta}, gamma three, delta four, eps five, zeta {zeta}.\n\nkeep {keep}\n'

    repo = os.path.join(d, 'cross')
    os.makedirs(repo)
    git(repo, 'init', '-b', 'main')
    commit_text(repo, line('two', 'six', ''))
    git(repo, 'branch', 'side')
    commit_text(repo, line('MAIN', 'six', ''))
    first_main = git(repo, 'rev-parse', 'HEAD').stdout.strip()
    git(repo, 'checkout', 'side')
    commit_text(repo, line('two', 'six', 'SIDE'))
    first_side = git(repo, 'rev-parse', 'HEAD').stdout.strip()
    git(repo, 'checkout', 'main')
    git(repo, 'merge', '--no-edit', first_side)
    git(repo, 'checkout', 'side')
    git(repo, 'merge', '--no-commit', first_main)
    commit_text(repo, line('SIDE', 'six', 'SIDE'))
    git(repo, 'checkout', 'main')
    commit_text(repo, line('MAIN', 'LATE', 'SIDE'))
    bases = git(repo, 'merge-base', '--all', 'main', 'side').stdout.split()
    git(repo, 'merge', 'side')
    code, out, _ = fine_merge(repo, 'doc.md')
    check('fine_merge keeps both sides of a merge with two merge bases', len(bases) == 2 and code == 0
          and read(os.path.join(repo, 'doc.md')) == line('SIDE', 'LATE', 'SIDE'))

    repo, doc = stopped_merge('nested', *apart, path='docs/doc.md')
    code, out, _ = fine_merge(repo, 'doc.md', cwd=os.path.join(repo, 'docs'))
    check('fine_merge reads a path from the current folder, not the repository root', code == 0 and read(doc) == joined)

    repo, doc = stopped_merge('absolute', *apart)
    alias = os.path.join(d, 'alias')
    os.symlink(repo, alias)
    code, out, _ = fine_merge(repo, os.path.join(alias, 'doc.md'))
    check('fine_merge takes an absolute path, through a linked folder too', code == 0 and read(doc) == joined)

    repo, doc = stopped_merge('staged', *apart, also={'other.md': ('a\n\nb\n', 'A\n\nb\n', 'a\n\nB\n')})
    before = read(doc)
    code, _, err = fine_merge(repo, 'doc.md', 'other.md')
    check('fine_merge refuses a path git merged itself, and then writes no other path',
          code == 2 and 'other.md: is not conflicted' in err and read(doc) == before)
    code, _, err = fine_merge(repo, 'doq.md')
    check('fine_merge refuses a mistyped path', code == 2 and 'doq.md: is not conflicted' in err)

    repo = two_sides('idle', {'doc.md': apart})
    doc = os.path.join(repo, 'doc.md')
    open(doc, 'wb').write(b'an edit nobody committed\n')
    code, _, _ = fine_merge(repo, 'doc.md')
    check('fine_merge refuses an uncommitted edit with no merge stopped',
          code == 2 and read(doc) == 'an edit nobody committed\n')

    repo, doc = stopped_merge('hand', f'{para}\n', edited(para, ('second', 'ours')), edited(para, ('second', 'mine')))
    code, out, _ = fine_merge(repo, 'doc.md')
    first = out.strip().rpartition('previous text in ')[2]
    open(doc, 'wb').write(b'resolved by hand\n')
    code, out, _ = fine_merge(repo, 'doc.md')
    copy = out.strip().rpartition('previous text in ')[2]
    check('fine_merge saves a hand resolution before writing over it, and names the copy',
          read(os.path.join(repo, copy)) == 'resolved by hand\n'
          and git(repo, 'status', '--short').stdout == 'UU doc.md\n')
    check('fine_merge keeps every earlier copy', first != copy and '<<<<<<<' in read(os.path.join(repo, first)))
    check('fine_merge saves under the git folder', os.path.dirname(os.path.realpath(os.path.join(repo, copy)))
          == os.path.realpath(os.path.join(repo, '.git', 'fine-merge')))

    repo = two_sides('main-tree', {'docs/doc.md': apart})
    tree = os.path.join(d, 'tree')
    git(repo, 'worktree', 'add', '--detach', tree, 'main')
    git(tree, 'merge', 'theirs')
    code, out, _ = fine_merge(tree, 'doc.md', cwd=os.path.join(tree, 'docs'))
    copy = os.path.join(tree, 'docs', out.strip().rpartition('previous text in ')[2])
    check('fine_merge saves in a linked worktree\'s own git folder, from a subfolder', code == 0
          and read(copy).startswith('<<<<<<<') and os.path.dirname(os.path.realpath(copy))
          == os.path.realpath(os.path.join(repo, '.git', 'worktrees', 'tree', 'fine-merge')))

    repo, doc = stopped_merge('binary', f'{para}\n', edited(para, ('First', 'Opening')), 'not\0text\n')
    before = read(doc)
    code, _, err = fine_merge(repo, 'doc.md')
    check('fine_merge leaves the file alone when git merge-file fails', code == 2 and 'merge-file' in err
          and read(doc) == before)

    for name, step in (('killed', 'kill -9 $$'), ('fatal', 'exit 128')):
        repo, doc = stopped_merge(name, *apart)
        before = read(doc)
        tools = os.path.join(d, f'tools-{name}')
        os.makedirs(tools)
        stub = os.path.join(tools, 'git')
        with open(stub, 'w') as f:
            f.write(f'#!/bin/sh\ncase "$*" in *merge-file*) {step} ;; esac\nexec "{shutil.which("git")}" "$@"\n')
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
        path = f'{tools}{os.pathsep}{os.environ["PATH"]}'
        code, _, err = fine_merge(repo, 'doc.md', env={**os.environ, 'PATH': path})
        check(f'fine_merge leaves the file alone when git merge-file runs {step}', code == 2 and 'merge-file' in err
              and read(doc) == before)

    for side in range(3):
        texts = [f'{para}\n', edited(para, ('First', 'Opening')), edited(para, ('third', 'other'))]
        texts[side] = f'a\x01{texts[side]}'
        repo, doc = stopped_merge(f'marked{side}', *texts)
        before = read(doc)
        code, _, err = fine_merge(repo, 'doc.md')
        check(f'fine_merge refuses its own clause mark on side {side}', code == 2 and 'marks clause breaks' in err
              and read(doc) == before)

    repo, doc = stopped_merge('late', *apart,
                              also={'z.md': (f'{para}\n', edited(para, ('First', 'One')), 'not\0text\n')})
    before = read(doc)
    code, _, _ = fine_merge(repo, 'doc.md', 'z.md')
    check('fine_merge writes no path when git merge-file fails on a later one', code == 2 and read(doc) == before)

    repo, doc = stopped_merge('gone', *apart, also={'z.md': apart})
    before = read(doc)
    os.remove(os.path.join(repo, 'z.md'))
    code, _, err = fine_merge(repo, 'doc.md', 'z.md')
    check('fine_merge exits 2 and writes no path when a working file is missing', code == 2 and 'z.md' in err
          and read(doc) == before)

    if os.geteuid():  # root ignores a file's mode
        repo, doc = stopped_merge('readonly', *apart)
        os.chmod(doc, 0o444)
        code, out, err = fine_merge(repo, 'doc.md')
        check('fine_merge exits 2 on a failed write, and has already named the copy',
              code == 2 and 'Permission denied' in err and 'previous text in' in out)

    repo, doc = stopped_merge('deleted', f'{para}\n', edited(para, ('First', 'Opening')), None,
                              also={'other.md': apart})
    before = read(os.path.join(repo, 'other.md'))
    code, _, err = fine_merge(repo, 'other.md', 'doc.md')
    check('fine_merge refuses a path one side deleted, and then writes no other path', code == 2 and 'doc.md' in err
          and read(os.path.join(repo, 'other.md')) == before)

    repo, doc = stopped_merge('linked', *apart, also={'target.md': apart})
    target = os.path.join(repo, 'target.md')
    before = read(target)
    os.remove(doc)
    os.symlink('target.md', doc)
    code, _, err = fine_merge(repo, 'doc.md')
    check('fine_merge refuses a symlink whose target is conflicted too, so the write cannot reach another file',
          code == 2 and 'symlink' in err and read(target) == before)

    repo, doc = stopped_merge('added', None, f'{para}\n', edited(para, ('First', 'Opening')), also={'z.md': apart})
    before = read(os.path.join(repo, 'z.md')), read(doc)
    code, _, err = fine_merge(repo, 'z.md', 'doc.md')
    check('fine_merge refuses a path with no base, and then writes no other path', code == 2 and 'doc.md' in err
          and (read(os.path.join(repo, 'z.md')), read(doc)) == before)

    for name, attribute in (('filter', 'filter=up'), ('a filter named like unset', 'filter=unsetter'),
                            ('a filter named like unspecified', 'filter=unspecified2'),
                            ('encoding', 'working-tree-encoding=ISO-8859-1')):
        repo, doc = stopped_merge(name.replace(' ', '-'), *apart,
                                  also={'.gitattributes': (f'*.md {attribute}\n',) * 3})
        before = read(doc)
        code, _, err = fine_merge(repo, 'doc.md')
        check(f'fine_merge refuses a path whose attributes name a conversion, by {name}', code == 2
              and 'may convert' in err and read(doc) == before)

    repo, doc = stopped_merge('unfiltered', *apart, also={'.gitattributes': ('*.md -filter\n',) * 3})
    code, _, _ = fine_merge(repo, 'doc.md')
    check('fine_merge merges a path that turns the filter off', code == 0 and read(doc) == joined)

    repo, doc = stopped_merge('toolless', *apart)
    before = read(doc)
    empty = os.path.join(d, 'no-tools')
    os.makedirs(empty)
    code, _, err = fine_merge(repo, 'doc.md', env={**os.environ, 'PATH': empty})
    check('fine_merge exits 2 with no git to run', code == 2 and 'git' in err and read(doc) == before)

    repo, doc = stopped_merge('folder', *apart, path='docs/doc.md')
    code, _, err = fine_merge(repo, 'docs')
    check('fine_merge refuses a folder', code == 2 and '<<<<<<<' in read(doc))

    repo, doc = stopped_merge('corrupt', *apart)
    before = read(doc)
    open(os.path.join(repo, '.git', 'index'), 'wb').write(b'broken')
    code, _, err = fine_merge(repo, 'doc.md')
    check('fine_merge stops when git cannot read its index', code == 2 and read(doc) == before)

    code, _, err = fine_merge(repo)
    check('fine_merge asks for at least one path', code == 2 and 'fine_merge.py' in err)

print('all passed' if not failures else f'{failures} failed')
sys.exit(1 if failures else 0)
