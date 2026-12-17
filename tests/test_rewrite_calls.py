#!/usr/bin/env python3
"""Tests for the rewrite-calls skill's three scripts, on small files written to a temporary folder.

    python3 tests/test_rewrite_calls.py

Each check runs a script as the skill tells a session to, then reads the file it left. The scripts need
Python 3.12 or later, so on an older interpreter run it with `uv run --no-project --python '>=3.12' python`.
"""
import ast, os, stat, subprocess, sys, tempfile, textwrap

if sys.version_info < (3, 12):
    print('FAIL the rewrite-calls scripts need Python 3.12 or later, and this is '
          f'{sys.version_info.major}.{sys.version_info.minor}')
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'skills', 'rewrite-calls', 'scripts')

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def run(script, *args, cwd=None):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True,
                          cwd=cwd)


# Runs a script with a limit in bytes on every file it writes, so a longer write fails part way, as on a full disk.
# Python ignores the signal the limit sends, so the write raises OSError instead.
SMALL_FILES = """import os, resource, runpy, sys
resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[1]),) * 2)
sys.argv = sys.argv[2:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""

# Runs a script over two files. An edit is saved to the second file right after the first one's swap, and a kill comes
# right before the second one's swap.
# It also stops when another user could have read a temporary file that already holds its text.
SECOND_SWAP = """import os, runpy, shutil, sys
os.umask(0o022)  # so a file made without care can be read by other users, whatever this machine's own setting
when, files, swap, swaps, copymode = sys.argv[1], sys.argv[2:4], os.replace, [], shutil.copymode
def private(a, b):
    if os.stat(b).st_mode & 0o077:
        sys.exit('another user could read the text')
    copymode(a, b)
shutil.copymode = private
def replace(a, b):
    swaps.append(b)
    if when == 'kill' and len(swaps) == 2:
        DOES
    swap(a, b)
    if when == 'edit' and len(swaps) == 1:
        DOES
os.replace = replace
sys.argv = sys.argv[4:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""

# Makes ASCII the encoding Python prints in and reads other programs' output in. It stands in for every locale that is
# not UTF-8, such as Latin-1, because the C locale is on every machine and stops on any character Latin-1 would garble.
ASCII_LOCALE = dict(os.environ, LC_ALL='C', PYTHONCOERCECLOCALE='0', PYTHONUTF8='0')


def run_in_ascii(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True,
                          env=ASCII_LOCALE)


def write(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(textwrap.dedent(text).lstrip('\n'))


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def same_program(a, b):
    return ast.dump(ast.parse(a)) == ast.dump(ast.parse(b))


with tempfile.TemporaryDirectory() as root:
    path = os.path.join(root, 'mod.py')

    # rewrite_calls.py
    CALLS = '''
    class S:
        def run(self, name):
            self._alerts.alarm("disk full", code=3)
            self._alerts.alarm(
                f"restart of {name}",  # the supervisor's count
                code=4,
            )
            other.self._alerts.alarm("not a match")
            self._alerts.alarm_later("not a match either")
            x = "é"; self._alerts.alarm("after a two-byte letter")
    '''
    write(path, CALLS)
    before = read(path)
    done = run('rewrite_calls.py', 'self._alerts.alarm', '{func}(Alarm({args}))', path, '--check')
    check('rewrite --check exits 1 when calls would change', done.returncode == 1)
    check('rewrite --check prints a diff', '+        self._alerts.alarm(Alarm("disk full", code=3))' in done.stdout)
    check('rewrite --check writes nothing', read(path) == before)

    done = run('rewrite_calls.py', 'self._alerts.alarm', '{func}(Alarm({args}))', path)
    after = read(path)
    check('rewrite exits 0 and counts the calls', done.returncode == 0 and '3 calls rewritten' in done.stdout)
    check('rewrite wraps a one-line call', 'self._alerts.alarm(Alarm("disk full", code=3))' in after)
    check('rewrite keeps a comment between arguments',
          'Alarm(f"restart of {name}",  # the supervisor\'s count\n            code=4)' in after)
    check('rewrite leaves a call whose name only ends with the target', 'other.self._alerts.alarm("not a match")' in after)
    check('rewrite leaves a call whose last name differs', 'alarm_later("not a match either")' in after)
    check('rewrite finds a call after a non-ASCII letter on its line',
          'x = "é"; self._alerts.alarm(Alarm("after a two-byte letter"))' in after)

    write(path, 'log.warn("a", 1, level=2)\nlog.warn()\n')
    done = run('rewrite_calls.py', 'log.warn', 'log.warning({1}, {0}, lvl={level})', path)
    check('a missing field stops the run and names the call', done.returncode == 2 and 'line 2' in done.stderr)
    check('a stopped run writes nothing', read(path) == 'log.warn("a", 1, level=2)\nlog.warn()\n')

    write(path, 'f(1)\n')
    done = run('rewrite_calls.py', 'f', 'g({sev})', path)
    check('a missing keyword field stops the run', done.returncode == 2 and '{sev}' in done.stderr
          and read(path) == 'f(1)\n')

    other = os.path.join(root, 'other.py')
    write(path, 'f(1, sev=2)\n')
    write(other, 'f(1)\n')
    done = run('rewrite_calls.py', 'f', 'g({0}, {sev})', path, other)
    check('a refusal in a later file writes no earlier file', done.returncode == 2 and read(path) == 'f(1, sev=2)\n'
          and 'no file was written' in done.stderr)

    for name in ('call', 'func', 'args'):
        write(path, f'f(1, {name}=2)\n')
        done = run('rewrite_calls.py', 'f', 'g({args})', path)
        check(f'a keyword named {name} stops the run', done.returncode == 2 and read(path) == f'f(1, {name}=2)\n')

    write(path, 'log.warn("a", 1, level=2)\n')
    run('rewrite_calls.py', 'log.warn', 'log.warning({1}, {0}, lvl={level}, d={{}})', path)
    check('positional and keyword fields fill, and doubled braces stay literal',
          read(path) == 'log.warning(1, "a", lvl=2, d={})\n')

    write(path, 'f(1)\nf(2)\nf(3)\n')
    spec = os.path.join(root, 'spec.json')
    with open(spec, 'w') as f:
        f.write('["g({args})", null, "h({0}, {0})"]')
    done = run('rewrite_calls.py', 'f', '--spec', spec, path)
    check('a spec rewrites each call by its own entry and leaves a null', read(path) == 'g(1)\nf(2)\nh(3, 3)\n')
    write(path, 'f(1)\nf(2)\n')
    with open(spec, 'w') as f:
        f.write('["g({args})"]')
    done = run('rewrite_calls.py', 'f', '--spec', spec, path)
    check('a spec with too few entries stops the run', done.returncode == 2 and '1 entries' in done.stderr)
    with open(spec, 'w') as f:
        f.write('["g({args})", null, null]')
    done = run('rewrite_calls.py', 'f', '--spec', spec, path)
    check('a spec with too many entries stops the run', done.returncode == 2 and '3 entries' in done.stderr)
    done = run('rewrite_calls.py', 'f', '--spec', spec, path, other)
    check('a spec given two files stops the run', done.returncode == 2 and read(path) == 'f(1)\nf(2)\n')
    with open(spec, 'w') as f:
        f.write('{"0": "g({args})"}')
    done = run('rewrite_calls.py', 'f', '--spec', spec, path)
    check('a spec that is not a list stops the run', done.returncode == 2 and read(path) == 'f(1)\nf(2)\n')

    write(path, 'if x:\n    f(1)\nf(2)\n')
    done = run('rewrite_calls.py', 'f', '--list', path)
    check('--list numbers calls in source order whatever their depth',
          done.stdout == f'0: {path}:2: f(1)\n1: {path}:3: f(2)\n')
    with open(spec, 'w') as f:
        f.write('[null, "g({args})"]')
    run('rewrite_calls.py', 'f', '--spec', spec, path)
    check('a spec entry rewrites the call in that source position', read(path) == 'if x:\n    f(1)\ng(2)\n')

    write(path, 'f(f(1))\n')
    done = run('rewrite_calls.py', 'f', 'g({args})', path)
    check('a call inside a matching call stops the run', done.returncode == 2 and 'inside' in done.stderr)
    check('a nested-call refusal writes nothing', read(path) == 'f(f(1))\n')

    write(path, 'f(1)\n')
    done = run('rewrite_calls.py', 'f', 'g({args}', path)
    check('a rewrite that would not parse is refused', done.returncode == 2 and read(path) == 'f(1)\n')

    write(path, 'f(\n    1,  # why\n)\n')
    done = run('rewrite_calls.py', 'f', 'g({args})', path)
    check('a comment after the last argument stops the run rather than being dropped',
          done.returncode == 2 and 'line 2' in done.stderr and read(path) == 'f(\n    1,  # why\n)\n')
    done = run('rewrite_calls.py', 'f', 'g({args})  # was {{call}}', path)
    check('an escaped {call} in a template does not keep the comment', done.returncode == 2)
    done = run('rewrite_calls.py', 'f', 'g({call})', path)
    check('a template that keeps the whole call keeps the comment',
          done.returncode == 0 and read(path) == 'g(f(\n    1,  # why\n))\n')

    write(path, 'f(  # why\n    1,\n)\n')
    done = run('rewrite_calls.py', 'f', 'g({args})', path)
    check('a comment before the first argument stops the run', done.returncode == 2 and 'line 1' in done.stderr
          and read(path) == 'f(  # why\n    1,\n)\n')

    write(path, 'f(\n    "a",  # why\n    code=3,\n)\n')
    done = run('rewrite_calls.py', 'f', 'g({0}, code={code})', path)
    check('a comment between arguments that only {args} carries stops a {0} template', done.returncode == 2)

    with open(path, 'w', encoding='utf-8') as f:  # not write(), whose dedent can drop a line holding only a form feed
        f.write('x = 1\n\x0c\nf(1)\nf(2)\n')
    done = run('rewrite_calls.py', 'f', '--list', path)
    check('a form feed does not shift line numbers', done.stdout == f'0: {path}:3: f(1)\n1: {path}:4: f(2)\n')
    done = run('rewrite_calls.py', 'f', 'g({args})', path)
    check('a form feed does not shift a rewrite', done.returncode == 0 and read(path) == 'x = 1\n\x0c\ng(1)\ng(2)\n')

    write(path, 'f(\n  1)\nf(2\n')
    done = run('rewrite_calls.py', 'f', 'g({args})', path, '--check')
    check('an unclosed bracket exits 2 rather than reading as a change', done.returncode == 2
          and 'Traceback' not in done.stderr)

    write(path, 'f(1)\nx.f(2)\n')
    done = run('rewrite_calls.py', 'f', '--list', path)
    check('--list numbers the matching calls', done.stdout == f'0: {path}:1: f(1)\n')

    write(path, 'g(1)\n')
    done = run('rewrite_calls.py', 'f', 'h({args})', path, '--check')
    check('rewrite --check exits 0 when nothing matches', done.returncode == 0 and done.stdout == '')

    # reflow_strings.py
    def reflow(src, *args):
        write(path, src)
        old = read(path)
        done = run('reflow_strings.py', path, '--line-length', '40', *args)
        return old, read(path), done

    old, new, done = reflow('''
    f(
        f"the job {name} failed after {count} tries"
    )
    ''')
    check('an f-string splits at a space next to a placeholder', new == textwrap.dedent('''\
    f(
        f"the job {name} failed after "
        f"{count} tries"
    )
    '''))
    check('the split keeps the program the same', same_program(old, new))

    old, new, done = reflow('''
    f(
        f"the job {name} did fail after many retries"
    )
    ''')
    check('a piece with no placeholder drops the f prefix', new == textwrap.dedent('''\
    f(
        f"the job {name} did fail after "
        "many retries"
    )
    '''))

    old, new, done = reflow('''
    f(
        f"result: {a if flag else b} and so on and so forth"
    )
    ''')
    check('a placeholder that holds spaces is kept whole', '{a if flag else b}' in new and same_program(old, new))

    old, new, done = reflow('''
    f(
        f"some words here then {a if flag else b} end"
    )
    ''')
    check('a break that would fall inside a placeholder moves before it',
          new == 'f(\n    "some words here then "\n    f"{a if flag else b} end"\n)\n')

    old, new, done = reflow('''
    f(
        f"a brace {{ and some words then {x}"
    )
    ''')
    check('a piece with only an escaped brace becomes a plain string with one brace',
          new == 'f(\n    "a brace { and some words then "\n    f"{x}"\n)\n' and same_program(old, new))

    old, new, done = reflow('''
    f(
        f"{x} with several more words of text }} end"
    )
    ''')
    check('a piece with only an escaped closing brace becomes a plain string with one brace',
          new == 'f(\n    f"{x} with several more words of "\n    "text } end"\n)\n' and same_program(old, new))

    old, new, done = reflow('''
    f(
        "short "
        "pieces "
        "that "
        f"{x} fit"
    )
    ''')
    check('by default a ragged run with no long line is left alone', new == old)
    old, new, done = reflow('''
    f(
        "short "
        "pieces "
        "that "
        f"{x} fit"
    )
    ''', '--ragged')
    check('--ragged joins a ragged run into as few lines as fit', new == 'f(\n    f"short pieces that {x} fit"\n)\n')

    old, new, done = reflow('''
    f(
        "a a a a a a a a a a a a a a a a "
        "ab"
    )
    ''', '--ragged')
    check('a joined line exactly at the length stays one line', new == 'f(\n    "a a a a a a a a a a a a a a a a ab"\n)\n')
    old, new, done = reflow('''
    f(
        "a a a a a a a a a a a a a a a a "
        "abc"
    )
    ''', '--ragged')
    check('a joined line one past the length splits', new == old)
    old, new, done = reflow('''
    f(
        "a a a a a a a a a a a a a a a a ab"
        "cd"
    )
    ''')
    check('by default a run whose longest line is exactly the length is left alone', new == old)

    old, new, done = reflow('''
    f(g(
        "aaaa bbbb cccc dddd eeee ffff g h"))
    ''')
    check('the closing brackets count toward the last line', all(len(line) <= 40 for line in new.splitlines())
          and new != old and same_program(old, new))

    old, new, done = reflow('''
    x = \\
        "a long string that needs splitting here"
    ''')
    check('a split that would stop the file parsing is left alone', new == old and 'left as it was' in done.stderr)

    old, new, done = reflow('''
    f(
        "plain {braces} "
        f"next to {x}"
    )
    ''', '--ragged')
    check('joining a plain piece with braces into an f-string keeps its text', same_program(old, new) and
          new == 'f(\n    f"plain {{braces}} next to {x}"\n)\n')

    old, new, done = reflow('''
    f(
        "a message long enough to need a split",  # note
        2,
    )
    ''')
    check('a trailing comma and comment stay on the last piece',
          '    "split",  # note\n' in new and same_program(old, new))
    check('every line but the commented one fits the length',
          all(len(line) <= 40 for line in new.splitlines() if '#' not in line))

    old, new, done = reflow('''
    def g():
        """
        "a docstring line that looks like a literal and runs long"
        """
    ''')
    check('a too-long line inside a docstring must not be split', new == old)
    check('the docstring line is reported as left alone', 'left as it was' in done.stderr)

    old, new, done = reflow('''
    "a statement that is one long string literal on its line"
    ''')
    check('a statement-level literal must not split into two statements', new == old)

    old, new, done = reflow('''
    f(
        "averyveryveryverylongsinglewordwithnospacesinitatall"
    )
    ''')
    check('a long literal with no space to cut at is left alone', new == old)

    old, new, done = reflow('''
    f(
        r"a raw string that runs long enough to need a split"
    )
    g(
        b"a bytes literal that runs long enough to need a split"
    )
    ''')
    check('raw and bytes literals are left alone', new == old)

    old, new, done = reflow('''
    f(
        "one "  # a comment in the middle
        "two "
        "three"
    )
    ''', '--ragged')
    check('a comment on a middle line ends the run', new.startswith('f(\n    "one "  # a comment in the middle\n'))

    old, new, done = reflow('''
    f(
        "a string long enough to split",  # noqa: E501
    )
    # fmt: off
    g(
        "a string long enough to split here too"
    )
    # fmt: on
    ''')
    check('a noqa line and a fmt: off region are left alone', new == old)

    old, new, done = reflow('f(\n\t"a tab-indented string of thirty-eight"\n)\n')
    check('a tab counts as four columns', new != old and all(len(line.expandtabs(4)) <= 40 for line in new.splitlines()))

    write(path, 'f(\n    "short "\n    "pieces"\n)\n')
    done = run('reflow_strings.py', path, '--line-length', '40', '--check', '--ragged')
    check('reflow --check exits 1 and prints a diff', done.returncode == 1 and '+    "short pieces"' in done.stdout)
    check('reflow --check writes nothing', read(path) == 'f(\n    "short "\n    "pieces"\n)\n')

    with open(os.path.join(root, 'pyproject.toml'), 'w') as f:
        f.write('[project]\nname = "x"\n\n[tool.ruff]\nline-length = 30\n\n[tool.ruff.lint]\nselect = ["E"]\n')
    write(path, 'f(\n    "a string of thirty-five letters"\n)\n')
    done = run('reflow_strings.py', path)
    check('the line length comes from pyproject.toml', 'reflowed at 30 columns' in done.stdout and
          all(len(line) <= 30 for line in read(path).splitlines()))
    with open(os.path.join(root, 'pyproject.toml'), 'w') as f:
        f.write('[tool.black]\nline-length = 30\n\n[tool.ruff.lint]\nselect = ["E"]\n')
    write(path, 'f(\n    "a string of thirty-five letters"\n)\n')
    done = run('reflow_strings.py', path)
    check("only pyproject's own [tool.ruff] table sets the length", read(path) == 'f(\n    "a string of thirty-five letters"\n)\n')
    with open(os.path.join(root, 'ruff.toml'), 'w') as f:
        f.write('line-length = 30\n')
    done = run('reflow_strings.py', path)
    check('ruff.toml is read, and beats pyproject.toml in its folder', 'reflowed at 30 columns' in done.stdout)
    write(path, 'f(\n    "a string of thirty-five letters"\n)\n')
    with open(os.path.join(root, '.ruff.toml'), 'w') as f:
        f.write('line-length = 120\n')
    done = run('reflow_strings.py', path)
    check('.ruff.toml beats ruff.toml', read(path) == 'f(\n    "a string of thirty-five letters"\n)\n')
    for name in ('pyproject.toml', 'ruff.toml', '.ruff.toml'):
        os.remove(os.path.join(root, name))
    deep = os.path.join(root, 'deep')
    os.makedirs(deep)
    with open(os.path.join(root, 'ruff.toml'), 'w') as f:
        f.write('line-length = 30\n')
    with open(os.path.join(deep, 'ruff.toml'), 'w') as f:
        f.write('[lint]\nselect = ["E"]\n')
    deep_file = os.path.join(deep, 'm.py')
    write(deep_file, 'f(\n    "a string of thirty-five letters"\n)\n')
    done = run('reflow_strings.py', deep_file, '--check')
    check('the closest config wins even when it sets no length, as in ruff', done.returncode == 0)
    os.remove(os.path.join(root, 'ruff.toml'))

    # writing over the source file
    CALLS = ''.join(f'log.warn("invented message number {n}", {n})\n' for n in range(40))
    LONG = ''.join(f'f(\n    "invented message number {n} that runs past the length"\n)\n' for n in range(40))
    for script, before, after, source, changed in (
            ('rewrite_calls.py', ['log.warn', 'log.warning({args})'], [], CALLS, b'log.warning("invented message number 39"'),
            ('reflow_strings.py', [], ['--line-length', '40'], LONG, b'    "runs past the length"')):
        folder = os.path.join(root, script.removesuffix('.py'))
        os.makedirs(folder)
        file, link = os.path.join(folder, 'm.py'), os.path.join(folder, 'link.py')
        write(file, source)
        done = subprocess.run([sys.executable, '-c', SMALL_FILES, '300', os.path.join(SCRIPTS, script), *before, file,
                               *after], capture_output=True, text=True)
        check(f'{script} exits non-zero when its write fails part way', done.returncode != 0
              and 'File too large' in done.stderr)
        check(f'{script} keeps the source file when its write fails part way', read(file) == source)
        check(f'{script} leaves no temporary file when its write fails', os.listdir(folder) == ['m.py'])

        with open(file, 'wb') as f:
            f.write(source.replace('\n', '\r\n').encode())
        os.chmod(file, 0o750)
        os.symlink('m.py', link)
        done = run(script, *before, link, *after)
        with open(file, 'rb') as f:
            new = f.read()
        check(f'{script} rewrites the file a symlink names and keeps the symlink', done.returncode == 0
              and os.path.islink(link) and changed in new)
        check(f"{script} keeps the source file's mode", stat.S_IMODE(os.stat(file).st_mode) == 0o750)
        check(f"{script} keeps the source file's line endings", new.count(b'\r\n') == new.count(b'\n') >= 40)
        os.remove(file)
        write(file, source)
        done = subprocess.run(['/bin/sh', '-c', 'exec "$@" >&-', 'sh', sys.executable, os.path.join(SCRIPTS, script),
                               *before, file, *after], capture_output=True, text=True)
        check(f'{script} rewrites a file with its standard output closed', done.returncode == 0
              and changed in read(file).encode())

        # The run stops at the second swap, once by an edit saved after the script read the file and once by a kill.
        write(link := os.path.join(folder, 'n.py'), source)
        for name, does in (('edit', "open(files[1], 'a').write('saved = 1\\n')"), ('kill', 'os.kill(os.getpid(), 9)')):
            write(file, source)
            write(link, source)
            os.chmod(link, 0o600)
            done = subprocess.run([sys.executable, '-c', SECOND_SWAP.replace('DOES', does), name, file, link,
                                   os.path.join(SCRIPTS, script), *before, file, link, *after],
                                  capture_output=True, text=True)
            check(f'{script} lets no other user read the copy it is writing before the {name}',
                  'another user could read' not in done.stderr)
            check(f'{script} has printed each file it wrote before the {name}', changed in read(file).encode()
                  and done.stdout.startswith(f'{file}: ') and link not in done.stdout)
            if name == 'edit':
                check(f'{script} stops on a file that changed after it was read, and keeps the change',
                      done.returncode == 2 and read(link) == source + 'saved = 1\n' and f'{link}: changed' in done.stderr)
            else:
                left = [n for n in os.listdir(folder) if n.endswith('.tmp')]
                check(f'{script} killed before a swap leaves the source whole, and a copy no other user can read',
                      done.returncode == -9 and read(link) == source and len(left) == 1
                      and stat.S_IMODE(os.stat(os.path.join(folder, left[0])).st_mode) == 0o600)
                for n in left:
                    os.remove(os.path.join(folder, n))
        os.remove(link)

        # A reader that stops reading, and one file named twice.
        many = [os.path.join(folder, f'm{n}.py') for n in range(12)]
        for unbuffered in ('', '1'):  # an empty value leaves Python's output buffered
            for name in many:
                write(name, source)
            reader, writer = os.pipe()
            os.close(reader)
            done = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *before, *many, *after], stdout=writer,
                                  stderr=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONUNBUFFERED=unbuffered))
            os.close(writer)
            check(f'{script} rewrites every file when nothing reads what it prints, and names each on standard error'
                  + (', unbuffered' if unbuffered else ''), done.returncode == 0
                  and all(changed in read(name).encode() for name in many)
                  and [line.split(': ')[0] for line in done.stderr.splitlines()] == many)
        once = read(many[0])
        for name in many[:2]:
            write(name, source)
        os.symlink('m0.py', link)
        done = run(script, *before, many[0], link, many[0], many[1], *after)
        check(f'{script} rewrites a file named twice once, and the files after it', done.returncode == 0
              and read(many[0]) == read(many[1]) == once and done.stdout.count('already holds the new text') == 2)
        for name in many[:3]:
            write(name, source)
        log = os.path.join(folder, 'log')
        write(log, 'x' * 100_000)
        with open(log, 'r+') as f:
            f.seek(0, os.SEEK_END)
            done = subprocess.run([sys.executable, '-c', SMALL_FILES, '100000', os.path.join(SCRIPTS, script), *before,
                                   *many[:3], *after], stdout=f, stderr=subprocess.PIPE, text=True)
        check(f'{script} rewrites every file when its log cannot grow, and names each on standard error',
              done.returncode == 0 and all(read(name) == once for name in many[:3])
              and [line.split(': ')[0] for line in done.stderr.splitlines()] == many[:3])
        for name in many[:3]:
            write(name, source)
        reader, writer = os.pipe()
        os.close(reader)
        done = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *before, *many[:3], *after], stdout=writer,
                              stderr=writer)
        os.close(writer)
        check(f'{script} rewrites every file when nothing reads its errors either', done.returncode == 0
              and all(read(name) == once for name in many[:3]))
        os.remove(file)
        write(file, source)
        os.chmod(file, 0o440)
        if os.access(file, os.W_OK):
            print(f'skip {script} on a read-only file: this user may write to any file')
        else:
            done = run(script, *before, file, *after)
            check(f'{script} refuses a read-only source file', done.returncode != 0 and read(file) == source)

    idle = os.path.join(root, 'idle.py')
    write(idle, 'x = 1\n')
    write(path, 'f(1)\n')
    reader, writer = os.pipe()
    os.close(reader)
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'rewrite_calls.py'), 'f', 'g({args})', idle, path],
                          stdout=writer, stderr=subprocess.DEVNULL, env=dict(os.environ, PYTHONUNBUFFERED='1'))
    os.close(writer)
    check('a file with no call does not stop a run that nothing reads', done.returncode == 0 and read(path) == 'g(1)\n')

    # a machine whose text encoding is not UTF-8
    write(path, 'f("caf\u00e9 \u2019 one two three four five six")\n')
    done = run_in_ascii('rewrite_calls.py', 'f', '--list', path)
    check('--list prints a character the terminal lacks as an escape', done.returncode == 0
          and 'caf\\xe9 \\u2019' in done.stdout)
    done = run_in_ascii('rewrite_calls.py', 'f', 'g({args})', path, '--check')
    check('rewrite --check prints a character the terminal lacks as an escape', done.returncode == 1
          and '+g("caf\\xe9 \\u2019' in done.stdout)
    write(path, 'f(\n    "caf\u00e9 \u2019 one two three four five six seven"\n)\n')
    done = run_in_ascii('reflow_strings.py', path, '--line-length', '40', '--check')
    check('reflow --check prints a character the terminal lacks as an escape', done.returncode == 1
          and '+    "caf\\xe9 \\u2019' in done.stdout)
    repo = os.path.join(root, 'utf8')
    os.makedirs(repo)
    git = lambda *args: subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                                       check=True, capture_output=True)
    git('init', '-q')
    file = os.path.join(repo, 'm.py')
    write(file, 'f("caf\u00e9 \u2019")\n')
    git('add', '.')
    git('commit', '-qm', 'x')
    done = run_in_ascii('check_strings.py', file)
    check("check_strings reads git's copy as UTF-8", done.returncode == 0 and 'every string unchanged' in done.stdout)
    write(file, 'f("na\u00efve \u2019")\n')
    done = run_in_ascii('check_strings.py', file)
    check('check_strings prints a character the terminal lacks as an escape', done.returncode == 1
          and 'caf\\xe9' in done.stdout and 'na\\xefve' in done.stdout)
    write(file, 'f(\n    "caf\u00e9 one two three four five six seven"\n)\n')
    done = run_in_ascii('reflow_strings.py', file, '--line-length', '40', '--changed-since', 'HEAD')
    check('--changed-since reads a diff that holds a character outside ASCII', done.returncode == 0
          and 'reflowed' in done.stdout)
    with open(file, 'wb') as f:
        f.write('f("caf\u00e9")\n'.encode('latin-1'))
    git('commit', '-qam', 'y')
    write(file, 'f(\n    "caf\u00e9 one two three four five six seven"\n)\n')
    done = run('reflow_strings.py', file, '--line-length', '40', '--changed-since', 'HEAD')
    check('--changed-since reads a diff whose older lines are not UTF-8', done.returncode == 0
          and 'reflowed' in done.stdout)

    write(path, 'f(\n')
    done = run('reflow_strings.py', path)
    check('a file that does not parse is refused', done.returncode == 2)

    # check_strings.py
    repo = os.path.join(root, 'repo')
    os.makedirs(repo)
    git = ['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid']
    subprocess.run(git + ['init', '-q'], check=True)
    target = os.path.join(repo, 'mod.py')
    write(target, '"""Doc."""\nf(f"the job {name} failed after {count} tries", code=1)\n')
    subprocess.run(git + ['add', 'mod.py'], check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'base'], check=True)

    write(target, '"""Doc."""\nf(\n    Alarm(\n        f"the job {name} failed after "\n        f"{count} tries",\n'
                  '        code=1,\n    )\n)\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a split and wrapped string passes the check', done.returncode == 0 and 'every string unchanged' in done.stdout)

    write(target, '"""Doc."""\nf(f"the job {name} failed after {count} retries", code=1)\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a changed word fails the check and shows both texts', done.returncode == 1 and 'gone 1x' in done.stdout
          and 'new 1x' in done.stdout)

    write(target, '"""Doc."""\nf(Alarm(f"the job {name} failed after {count} tries", key="job"), code=1)\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a string a template adds is listed and passes', done.returncode == 0 and "new 1x: 'job'" in done.stdout)

    write(os.path.join(repo, 'new.py'), 'x = 1\n')
    done = run('check_strings.py', 'new.py', cwd=repo)
    check('a file git does not know is skipped', done.returncode == 0 and 'skipped' in done.stdout)

    write(target, '"""Doc."""\nf(f"the job {name} failed after {count} retries", code=1)\n')
    done = run('check_strings.py', target, cwd=root)
    check('an absolute path from outside the repository is compared', done.returncode == 1 and 'gone 1x' in done.stdout)
    done = run('check_strings.py', 'mod.py', '--ref', 'mian', cwd=repo)
    check('a ref that names no commit stops the run', done.returncode == 2 and 'mian' in done.stderr)
    done = run('check_strings.py', '--ref=--output=x', 'mod.py', cwd=repo)
    check('a ref that starts with a dash is refused', done.returncode == 2 and not os.path.exists(os.path.join(repo, 'x')))
    loose = os.path.join(root, 'loose.py')
    write(loose, 'x = "a"\n')
    done = run('check_strings.py', loose, cwd=root)
    check('a file outside any git work tree stops the run', done.returncode == 2)

    write(target, '"""Doc."""\nf("failed")\nf("failed")\ng(f"job {count} done")\n')
    subprocess.run(git + ['commit', '-q', '-am', 'second'], check=True)
    write(target, '"""Doc."""\nf("failed")\ng(f"job {count} done")\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a string that appeared twice and now once fails', done.returncode == 1 and "gone 1x: 'failed'" in done.stdout)
    write(target, '"""Doc."""\nf("failed")\nf("failed")\ng(f"job {cnt} done")\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a changed placeholder fails', done.returncode == 1 and 'gone 1x' in done.stdout)
    write(target, '"""Docs."""\nf("failed")\nf("failed")\ng(f"job {count} done")\n')
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('a changed docstring fails', done.returncode == 1 and "gone 1x: 'Doc.'" in done.stdout)
    write(target, '"""Doc."""\nf("failed")\nf("failed")\ng(f"job {count} done")\n')
    done = run('check_strings.py', 'mod.py', '--ref', 'HEAD~1', cwd=repo)
    check('--ref compares against that commit', done.returncode == 1 and 'gone 1x' in done.stdout)
    done = run('check_strings.py', 'mod.py', cwd=repo)
    check('the file as committed passes against HEAD', done.returncode == 0)

sys.exit(1 if failures else 0)
