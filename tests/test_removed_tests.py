#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/removed_tests.py on real git repositories it builds in a temporary folder.

    python3 tests/test_removed_tests.py
"""
import ast, importlib.util, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'removed_tests.py')

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def git(repo, *args):
    subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], check=True,
                   capture_output=True)


def commit(repo, files):
    for path, text in files.items():
        full = os.path.join(repo, path)
        if text is None:
            os.remove(full)
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as f:
            f.write(text)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', 'c')
    return subprocess.run(['git', '-C', repo, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()


def run(*args):
    done = subprocess.run([sys.executable, '-I', SCRIPT, *args], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


A = '''import pytest


def test_kept():
    pass


async def test_async_cut():
    pass


class TestGroup:
    def test_method_cut(self):
        pass

    def test_twice(self):
        pass


def test_multi_line(
    x,
):
    pass


def helper_test_not_a_test():
    pass
'''
B = 'def test_twice():\n    pass\n\ndef test_moved():\n    pass\n'

with tempfile.TemporaryDirectory() as root:
    repo = os.path.join(root, 'repo')
    os.mkdir(repo)
    git(repo, 'init', '-q')
    c1 = commit(repo, {'tests/test_a.py': A, 'tests/test_b.py': B, 'tests/notes.md': 'def test_in_markdown():\n',
                       'src/test_outside.py': 'def test_outside():\n    pass\n'})

    code, out = run(f'{repo}={c1}..{c1}')
    check('exits 0 with nothing gone', code == 0 and '0 test name(s) gone' in out)

    c2 = commit(repo, {
        'tests/test_a.py': A.replace('async def test_async_cut', 'async def kept_async')
                            .replace('def test_method_cut', 'def method_kept')
                            .replace('    def test_twice(self):\n        pass\n', '')
                            .replace('def test_multi_line(', 'def renamed_multi_line('),
        'tests/test_b.py': B.replace('def test_moved():\n    pass\n', ''),
        'tests/test_c.py': 'def test_moved():\n    pass\n',
        'tests/notes.md': None,
        'src/test_outside.py': None,
    })
    code, out = run(f'{repo}={c1}..{c2}')
    check('exits 0 with tests gone', code == 0)
    check('counts the names gone', '4 test name(s) gone' in out)
    check('finds an async test cut', '- test_async_cut: was in tests/test_a.py; now in no file' in out)
    check('finds a method cut from a class', '- test_method_cut: was in tests/test_a.py' in out)
    check('finds a definition split over lines', '- test_multi_line:' in out)
    check('finds one of two definitions of a name cut, and says where the other is',
          '- test_twice: was in tests/test_a.py, tests/test_b.py; now in tests/test_b.py' in out)
    check('does not count a test moved to another file', 'test_moved' not in out)
    check('does not count a test kept', 'test_kept' not in out)
    check('does not count a function whose name does not start with test', 'helper_test' not in out)
    check('reads only .py files', 'test_in_markdown' not in out)
    check('reads only the tests folder by default', 'test_outside' not in out)

    code, out = run('--path', 'src', f'{repo}={c1}..{c2}')
    check('--path reads another folder', '1 test name(s) gone' in out and '- test_outside: was in src/test_outside.py' in out)
    code, out = run('--path', 'src', '--path', 'tests', f'{repo}={c1}..{c2}')
    check('--path repeats', '5 test name(s) gone' in out)

    code, out = run(f'{repo}=HEAD~1..HEAD')
    check('takes refs as well as hashes', code == 0 and '4 test name(s) gone' in out)

    code, out = run(f'{repo}={c2}..{c1}')
    check('a range read backwards lists nothing it added', '0 test name(s) gone' in out)

    other = os.path.join(root, 'other')
    os.mkdir(other)
    git(other, 'init', '-q')
    o1 = commit(other, {'tests/test_x.py': 'def test_x():\n    pass\n'})
    o2 = commit(other, {'tests/test_x.py': None, 'README.md': 'gone\n'})
    code, out = run(f'{repo}={c1}..{c2}', f'{other}={o1}..{o2}')
    check('reads each checkout it is given', f'{other} {o1}..{o2}: 1 test name(s) gone' in out
          and '- test_x: was in tests/test_x.py; now in no file' in out and '4 test name(s) gone' in out)

    code, out = run('--path', 'missing', f'{repo}={c1}..{c2}')
    check('stops on a folder FROM does not hold', code != 0 and 'holds nothing at missing' in out)
    code, out = run(f'{repo}=nosuch..{c2}')
    check('stops on a name that is not a commit', code != 0 and 'nosuch is not a commit' in out and 'Traceback' not in out)
    code, out = run(f'{repo}')
    check('stops on a malformed range', code != 0 and 'not CHECKOUT=FROM..TO' in out)
    code, out = run(f'{root}/nowhere={c1}..{c2}')
    check('stops on a checkout that is not a repository', code != 0 and 'Traceback' not in out)

# Tests written as a plain script of check('<name>', cond) calls, as this repository's own tests are.
S = '''import sys


def check(name, cond):
    pass


check('kept', True)
check('cut outright', 1 == 1)
check('a name that runs on '
      'over a second line', 2 == 2)
check('rewrapped later onto two lines', 3 == 3)
check('renamed with its check kept', code == 4)
check('reads the body back after an edit', 'x' in out)
check("a name that's in double quotes", 5 == 5)
check('twice', 6 == 6)
check('twice', 7 == 7)
for mark in ('a', 'b'):
    check(f'cuts at {mark}', mark in 'ab')
t.check('a method call', True)
label = 'a variable'
check(label, True)
check()
expect('another function', 8 == 8)
'''
T = "check('moves', True)\n"
U = 'def test_broken(:\n'


def cut(text, *pairs):
    for old, new in pairs:
        assert old in text, old
        text = text.replace(old, new)
    return text


with tempfile.TemporaryDirectory() as root:
    repo = os.path.join(root, 'repo')
    os.mkdir(repo)
    git(repo, 'init', '-q')
    c1 = commit(repo, {'tests/test_s.py': S, 'tests/test_t.py': T, 'tests/test_u.py': U})

    code, out = run('--calls', 'check', f'{repo}={c1}..{c1}')
    check('--calls exits 0 with nothing gone', code == 0 and '0 check() name(s) gone, 0 moved, 0 added' in out)
    check('--calls does not parse a file that does not name the function', 'test_u.py' not in out)
    code, out = run(f'{repo}={c1}..{c1}')
    check('without --calls no call is read', code == 0 and 'check()' not in out and 'fails' not in out)

    c2 = commit(repo, {
        'tests/test_s.py': cut(
            S,
            ("check('cut outright', 1 == 1)\n", ''),
            ("check('a name that runs on '\n      'over a second line', 2 == 2)\n", ''),
            ("check('rewrapped later onto two lines', 3 == 3)",
             "check('rewrapped later '\n      'onto two lines', 3 == 3)"),
            ("check('renamed with its check kept', code == 4)", "check('renamed, and its check kept', code == 4)"),
            ("check('reads the body back after an edit', 'x' in out)",
             "check('reads the body back after the edit', 'y' in out)"),
            ('check("a name that\'s in double quotes", 5 == 5)\n', ''),
            ("check('twice', 7 == 7)\n", ''),
            ("check(f'cuts at {mark}', mark in 'ab')", 'pass'),
            ("t.check('a method call', True)\n", ''),
            ("check(label, True)\n", ''),
            ("expect('another function', 8 == 8)\n", ''),
        ) + "check('moves', True)\n",
        'tests/test_t.py': None,
    })
    code, out = run('--calls', 'check', f'{repo}={c1}..{c2}')
    check('--calls exits 0 with checks gone', code == 0)
    check('--calls counts the names gone, moved and added', '7 check() name(s) gone, 1 moved, 2 added' in out)
    check('--calls finds a check cut outright, and names no rename for it',
          "- gone check('cut outright'): was in tests/test_s.py; now in no file\n" in out)
    check('--calls joins a name that runs on over a second line',
          "- gone check('a name that runs on over a second line'): was in tests/test_s.py; now in no file\n" in out)
    check('--calls does not count a name rewrapped onto two lines', 'rewrapped' not in out)
    check('--calls names a rename that passes the same other arguments',
          "- gone check('renamed with its check kept'): was in tests/test_s.py; now in no file; added in the same "
          "file with the same other arguments: check('renamed, and its check kept')\n" in out)
    check('--calls names a rename whose check changed, by its spelling',
          "- gone check('reads the body back after an edit'): was in tests/test_s.py; now in no file; added and "
          "spelled like it: check('reads the body back after the edit')\n" in out)
    check('--calls reads a name in double quotes', '- gone check("a name that\'s in double quotes")' in out)
    check('--calls finds one of two calls of a name cut, and says where the other is',
          "- gone check('twice'): was in tests/test_s.py, tests/test_s.py; now in tests/test_s.py\n" in out)
    check('--calls shows an f-string name as its source', "- gone check('cuts at {mark}')" in out)
    check('--calls shows a moved name as moved, not gone',
          "- moved check('moves'): was in tests/test_t.py; now in tests/test_s.py\n" in out
          and "gone check('moves')" not in out)
    check('--calls does not count a method call or a variable name', 'a method call' not in out and 'a variable' not in out)
    check('--calls reads only the function it names', 'another function' not in out)
    check('--calls keeps the test function report', f'{repo} {c1}..{c2}: 0 test name(s) gone' in out)

    code, out = run('--calls', 'check', '--calls', 'expect', f'{repo}={c1}..{c2}')
    check('--calls repeats', '8 check() or expect() name(s) gone' in out
          and "- gone expect('another function'): was in tests/test_s.py; now in no file" in out)
    code, out = run('--calls', 'check(', f'{repo}={c1}..{c2}')
    check('--calls refuses what is not a function name', code != 0 and '--calls takes a function name' in out)

    c3 = commit(repo, {'tests/test_s.py': cut(S, ("check('kept', True)", "check('kept', True")), 'tests/test_t.py': T})
    code, out = run('--calls', 'check', f'{repo}={c1}..{c3}', f'{repo}={c1}..{c1}')
    check('--calls names a file that cannot be read at TO, and exits 1 after every report',
          code == 1 and '- fails tests/test_s.py (line ' in out and f'cannot be read at {c3}' in out
          and f'{repo} {c1}..{c1}: 0 check() name(s) gone' in out and 'may miss a check it removed' in out)
    code, out = run('--calls', 'check', f'{repo}={c3}..{c1}')
    check('--calls names a file that cannot be read at FROM', code == 1 and f'cannot be read at {c3}' in out)

# The leads to a rename, the forms of f-string field, and files the script will not read.
L = '''check('cut beside a shared condition', code == 0)
check('kept with that condition', code == 0)
check('kw', cond=a)
check('one file', unique_here)
check('exits 0', ok_short)
check('cut a b c d', ok_spell)
check(f'part {bad!r} at {x:>3}', ok_field)
check(42, True)
expect('x one', ok_func)
check('first of two cut alike', pair_cond)
check('second of two cut alike', pair_cond)
check('cut beside two added alike', only_once_before)
'''
M = '''check('kept with that condition', code == 0)
check('prints the help', code == 0)
check('kw renamed', cond=b)
check('counts all', ok_short2)
check('cut a b c e', 1)
check('cut a b c f', 2)
check('cut a b c g', 3)
check('cut a b c h', 4)
check(f'part {bad} at {x:>3}', ok_field)
check('y two', ok_func)
check('x one too', 9)
check('one added alike', pair_cond)
check('first added alike', only_once_before)
check('second added alike', only_once_before)
'''

with tempfile.TemporaryDirectory() as root:
    repo = os.path.join(root, 'repo')
    os.mkdir(repo)
    git(repo, 'init', '-q')
    d1 = commit(repo, {'tests/test_l.py': L, 'tests/test_o.py': 'pass\n'})
    d2 = commit(repo, {'tests/test_l.py': M, 'tests/test_o.py': "check('in another file', unique_here)\n"})
    code, out = run('--calls', 'check', '--calls', 'expect', f'{repo}={d1}..{d2}')
    lines = {line.split('): ')[0] + ')': line for line in out.splitlines() if line.startswith('- ')}

    def lead(name):
        return lines.get(f'- gone {name}', '')

    check('a shared condition such as code == 0 gives no lead to a rename',
          lead("check('cut beside a shared condition')") != '' and 'same other arguments' not in lead("check('cut beside a shared condition')"))
    check('a keyword whose value changed gives no lead', lead("check('kw')") != '' and 'same other arguments' not in lead("check('kw')"))
    check('the same other arguments in another file give no lead',
          lead("check('one file')") != '' and 'same other arguments' not in lead("check('one file')"))
    check('the same other arguments under another function give no lead',
          lead("expect('x one')") != '' and 'same other arguments' not in lead("expect('x one')")
          and "check('y two')" not in lead("expect('x one')"))
    check('a name under another function is not listed as spelled like it',
          lead("expect('x one')") != '' and "check('x one too')" not in lead("expect('x one')"))
    check('other arguments two cut checks shared at FROM give no lead',
          lead("check('first of two cut alike')") != '' and 'same other arguments' not in lead("check('first of two cut alike')")
          and 'same other arguments' not in lead("check('second of two cut alike')"))
    check('other arguments two added checks share at TO give no lead',
          lead("check('cut beside two added alike')") != ''
          and 'same other arguments' not in lead("check('cut beside two added alike')"))
    check('a short name is compared without the check() around it', lead("check('exits 0')") != ''
          and 'spelled like it' not in lead("check('exits 0')"))
    check('at most three names spelled like it are listed',
          lead("check('cut a b c d')").split('spelled like it: ')[-1].count("check('cut a b c ") == 3)
    check("an f-string field keeps its conversion and its format spec",
          lead("check('part {bad!r} at {x:>3}')").endswith("same other arguments: check('part {bad} at {x:>3}')"))
    check('a first argument that is a constant but not a string does not count', 'check(42' not in out)

    # Python 3.9 raises ValueError on a NUL byte, where 3.12 raises SyntaxError, so only a run on 3.9 reaches the
    # ValueError handler from real source. CI runs this file on 3.9 as well as on a recent Python, with
    # REMOVED_TESTS_PY39 set so a run on another Python fails rather than skip the 3.9 checks. Nesting 100000
    # deep makes the parser raise MemoryError from 3.9.10 on, and nesting 2000 deep parses but makes ast.dump raise
    # RecursionError on every version, so each of those handlers is checked on its own fixture.
    d3 = commit(repo, {'tests/test_nul.py': "check('a', 1)\x00\n"})
    code, out = run('--calls', 'check', f'{repo}={d2}..{d3}')
    check('a file holding a NUL byte gets a fails line rather than a crash',
          code == 1 and '- fails tests/test_nul.py (' in out and 'line None' not in out and 'Traceback' not in out)
    old = sys.version_info[:2] == (3, 9)
    if os.environ.get('REMOVED_TESTS_PY39'):
        check('REMOVED_TESTS_PY39 is set, and this is Python 3.9, so the 3.9 checks run', old)
    if old:
        check('on Python 3.9 a NUL byte reaches the ValueError handler', '- fails tests/test_nul.py (ValueError: ' in out)
    d4 = commit(repo, {'tests/test_deep.py': "check('deep', " + '-' * 100000 + "1)\n", 'tests/test_nul.py': None})
    code, out = run('--calls', 'check', f'{repo}={d2}..{d4}')
    check('a file nested too deep to read gets a fails line rather than a crash',
          code == 1 and '- fails tests/test_deep.py (' in out and 'Traceback' not in out)
    if sys.version_info >= (3, 9, 10):
        check('nesting the parser cannot hold reaches the MemoryError handler',
              '- fails tests/test_deep.py (MemoryError: ' in out)
    held = "check('deep', " + '-' * 2000 + "1)\n"
    try:
        ast.parse(held)
        parsed = True
    except (RecursionError, MemoryError):
        parsed = False
    check('the parser holds nesting 2000 deep, so the next check reaches ast.dump', parsed)
    d5 = commit(repo, {'tests/test_deep.py': held})
    code, out = run('--calls', 'check', f'{repo}={d2}..{d5}')
    check('nesting the parser holds but ast.dump cannot reaches the RecursionError handler',
          code == 1 and '- fails tests/test_deep.py (RecursionError: ' in out and 'Traceback' not in out)

    # Python 3.9's hint for a print statement quotes the source line and 3.14's does not, so only a run on a Python
    # that quotes it tests this call of plain(), which is why CI also runs this file on 3.9. The check of plain()
    # itself below holds on every version.
    p2 = "check('a', 1)\nprint 'x\x1b[31mRED'\n"
    try:
        compile(p2, 'test_p2.py', 'exec')
        quoted = False
    except SyntaxError as e:
        quoted = "'x" in e.msg
    if old or os.environ.get('REMOVED_TESTS_PY39'):
        check("on Python 3.9 the parser's hint quotes the source line, so the next check tests the escape", quoted)
    d6 = commit(repo, {'tests/test_deep.py': None, 'tests/test_p2.py': p2})
    code, out = run('--calls', 'check', f'{repo}={d2}..{d6}')
    check('a fails line escapes a raw character the parser quotes from the source',
          code == 1 and '- fails tests/test_p2.py (' in out and '\x1b' not in out
          and (not quoted or "print('x\\x1b[31mRED')" in out))
    spec = importlib.util.spec_from_file_location('removed_tests', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    check('plain() escapes each character that cannot be printed and keeps the rest',
          module.plain('a\x1b[2K\u202e\x00\x7f\x9b\n\r\t b') == 'a\\x1b[2K\\u202e\\x00\\x7f\\x9b\\n\\r\\t b')
    # Each handler for an error other than SyntaxError, and its escape of the message, checked on every Python by
    # making the parser raise the error, since which source reaches which handler changes between versions.
    real_parse = module.ast.parse
    try:
        for error in (ValueError('v\x1b[2K'), RecursionError('r\x1b[2K'), MemoryError('m\x1b[2K')):
            def parse(body, error=error):
                raise error
            module.ast.parse = parse
            name = type(error).__name__
            try:
                found, broken = module.calls([('tests/t.py', "check('a', 1)\n")], ['check'])
                held = found == [] and broken == [f'tests/t.py ({name}: {str(error)[0]}\\x1b[2K)']
            except BaseException as e:
                held = False
                print(f'     {name} raised {type(e).__name__} out of calls()')
            check(f'calls() reports a {name} from the parser as a fails entry with its message escaped', held)
    finally:
        module.ast.parse = real_parse
    with tempfile.TemporaryDirectory() as place:
        git(place, 'init', '-q')
        e1 = commit(place, {'tests/test_a.py': "check('a', 1)\n"})
        e2 = commit(place, {'tests/test_a.py': None, 'tests/test_b\x1b[2K.py': "check('a', 1)\n"})
        code, out = run('--calls', 'check', f'{place}={e1}..{e2}')
        check('a file name that cannot be printed is refused at TO too',
              code != 0 and 'cannot be printed' in out and '\x1b[' not in out and 'moved' not in out)
    for odd in ('\r\x1b[2K', '\x7f', '\x9b2J', '\u202e'):
        with tempfile.TemporaryDirectory() as place:
            git(place, 'init', '-q')
            e1 = commit(place, {f'tests/test_b{odd}.py': "check('hidden', 1)\n"})
            code, out = run(f'{place}={e1}..{e1}')
            check(f'a file name holding {odd!r} is refused, and not printed raw',
                  code != 0 and 'cannot be printed' in out and odd not in out and 'Traceback' not in out)
    with tempfile.TemporaryDirectory() as place:
        git(place, 'init', '-q')
        e1 = commit(place, {'tests/test_ok.py': "check('kept', 1)\n"})
        blob = subprocess.run(['git', '-C', place, 'hash-object', '-w', '--stdin'], input=b"check('a', 1)\n",
                              capture_output=True, check=True).stdout.decode().strip()
        subprocess.run([b'git', b'-C', place.encode(), b'update-index', b'--add', b'--cacheinfo',
                        b'100644,' + blob.encode() + b',tests/test_\xff.py'], check=True, capture_output=True)
        git(place, 'commit', '-qm', 'c')
        code, out = run(f'{place}=HEAD..HEAD')
        check('a file name that is not UTF-8 is refused rather than crashing',
              code != 0 and 'cannot be printed or read as UTF-8' in out and 'Traceback' not in out)

print('all passed' if not failures else f'{failures} failed')
sys.exit(1 if failures else 0)
