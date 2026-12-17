#!/usr/bin/env python3
"""Hold every script to UTF-8, whatever text encoding the machine uses.

    python3 tests/test_text_encoding.py

Python reads a file, and what another program prints, in the machine's own encoding unless the code names one. On a
machine whose encoding is not UTF-8, a script then stops on an accented letter or garbles it, and a script that
prints such a letter stops part way. A default Mac and CI both use UTF-8, so nothing there shows the fault. It took
three pull requests to clear, so this file guards it in two ways.

1. A check of the source. It reads every tracked Python file outside the tests and lists each text read or write
   that names no encoding, and each script that prints without setting an error handler on standard output.
2. Runs of the scripts under an encoding that is not UTF-8, on text with letters that encoding lacks. `gh` is a
   stand-in, so nothing here reaches GitHub.

The source check knows calls by name and runs nothing. So it passes `subprocess.run(..., **options)`, an `open` whose
mode is a variable on any object but the built-in, and a script that sets the print handler after it prints or in a
function it never calls, standard input read under another name, and other ways to run a program, such as
`os.popen`. It reads no Python inside a Markdown file or a shell script. A false alarm is cleared by
adding the line to a list of exceptions below, with its reason.
"""
import ast, json, os, pathlib, stat, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = ROOT / 'skills'
failures = 0


def check(name, cond, detail=''):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name + (f'\n     {detail}' if not cond and detail else ''))
    failures += not cond


# --- the source ----------------------------------------------------------------------------------------------------

# Scripts that print and may leave standard output alone, each with the reason.
PRINTS_ASCII = {
    'hooks/board_guard.py': 'prints one JSON object, which json.dumps writes in ASCII',
    'scripts/gen_seats.py': 'prints names this repository fixes',
    'scripts/gen_team.py': 'prints names this repository fixes',
    'skills/ask-team/scripts/ci_runs.py': 'escapes every character outside printable ASCII',
    'skills/fast-mutation/scripts/cover_map.py': 'prints one JSON list, and pytest loads it as a plugin, whose '
                                                 'standard output is not its own to change',
}
# Reads that keep the machine's encoding on purpose, as each line's own code.
MACHINE_ENCODING = {
    f'skills/kindle-highlights/scripts/{script}': ('open(DICT)', "a person's own word list, which may be saved in the "
                                                                 "machine's encoding, as the review of PR #197 settled")
    for script in ('assemble.py', 'qa_words.py')
}
PROGRAMS = {'run', 'Popen', 'check_output', 'check_call', 'call'}


def sets_handler(tree):
    """Whether a script has standard output print an escape for a character the terminal lacks."""
    return any(isinstance(node, ast.Call) and ast.unparse(node.func) == 'sys.stdout.reconfigure'
               and any(k.arg == 'errors' and ast.unparse(k.value) == "'backslashreplace'" for k in node.keywords)
               for node in ast.walk(tree))


def text_mode(mode):
    """Whether a mode, as its node in the source, can open text. One that cannot be read here counts as text."""
    if isinstance(mode, ast.IfExp):
        return text_mode(mode.body) or text_mode(mode.orelse)
    return not (isinstance(mode, ast.Constant) and 'b' in str(mode.value))


def faults(source, siblings=()):
    """Return [(line, what is wrong)] for a script's source. siblings are the sources of the files it imports."""
    found, prints, tree = [], None, ast.parse(source)
    # Uses of standard input that read no text with it: these attributes, handing it to a program, a test for None.
    stdin_fine = {id(node.value) for node in ast.walk(tree)
                  if isinstance(node, ast.Attribute) and node.attr in ('buffer', 'reconfigure', 'isatty', 'close')}
    stdin_fine |= {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.keyword) and node.arg == 'stdin'}
    stdin_fine |= {id(node.left) for node in ast.walk(tree) if isinstance(node, ast.Compare)}
    stdin_named = any(isinstance(node, ast.Call) and ast.unparse(node.func) == 'sys.stdin.reconfigure'
                      and any(k.arg == 'encoding' and ast.unparse(k.value) == "'utf-8'" for k in node.keywords)
                      for node in ast.walk(tree))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and ast.unparse(node) == 'sys.stdin' and id(node) not in stdin_fine \
                and not stdin_named:
            found.append((node.lineno, 'reads standard input with no encoding named'))
        if (isinstance(node, ast.ImportFrom) and node.module == 'subprocess' and {a.name for a in node.names} & PROGRAMS) \
                or (isinstance(node, ast.Import) and any(a.name == 'subprocess' and a.asname for a in node.names)):
            found.append((node.lineno, 'imports subprocess under another name, which this check cannot follow'))
        if not isinstance(node, ast.Call):
            continue
        func, named = node.func, {k.arg: k.value for k in node.keywords}
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, 'id', '')
        owner = ast.unparse(func.value) if isinstance(func, ast.Attribute) else ''
        to_stdout = 'file' not in named or ast.unparse(named['file']) == 'sys.stdout'
        if (name == 'print' and to_stdout) or (name in ('write', 'writelines') and owner == 'sys.stdout'):
            prints = prints or node.lineno
        encoding = named.get('encoding')
        what = None
        if name in ('open', 'fdopen') and owner in ('', 'io', 'os') and (owner, name) != ('os', 'open'):
            encoding = encoding or (node.args[3] if len(node.args) > 3 else None)
            if text_mode(named.get('mode', node.args[1] if len(node.args) > 1 else None)):
                what = f'{name}() of a text file'
        elif name == 'open' and owner:
            # path.open(mode). A first argument that is no mode, as in webbrowser.open(url), is another kind of open.
            mode = named.get('mode', node.args[0] if node.args else ast.Constant('r'))
            if isinstance(mode, ast.Constant) and set(str(mode.value)) <= set('rwaxt+'):
                what = 'open() of a text file'
        elif name in ('NamedTemporaryFile', 'TemporaryFile'):
            if text_mode(named.get('mode', node.args[0] if node.args else ast.Constant('w+b'))):
                what = f'{name}() of a text file'
        elif name in ('read_text', 'write_text') and owner:
            at = 1 if name == 'write_text' else 0
            encoding, what = encoding or (node.args[at] if len(node.args) > at else None), f'{name}()'
        elif name in PROGRAMS and owner == 'subprocess' and {'text', 'universal_newlines', 'errors', 'encoding'} & named.keys():
            what = f'subprocess.{name}() reads text'
        if what and (encoding is None or ast.unparse(encoding).lower() != "'utf-8'"):
            found.append((node.lineno, f'{what} with no encoding named, or one that is not UTF-8'))
    if prints and not sets_handler(tree) and not any(sets_handler(ast.parse(s)) for s in siblings):
        found.append((prints, 'prints with no backslashreplace handler on standard output, so a character the terminal '
                              'lacks stops it or is lost'))
    return found


for source, wrong in (
        ("open(p)", 1), ("open(p, 'w')", 1), ("open(p, 'rb')", 0), ("open(p, mode='ab')", 0), ("open(p, m)", 1),
        ("open(p, encoding='utf-8')", 0), ("io.open(p)", 1), ("p.open()", 1), ("p.open('rb')", 0),
        ("os.open(p, os.O_RDONLY)", 0), ("os.fdopen(fd)", 1), ("os.fdopen(fd, 'wb')", 0), ("Image.open(p)", 0),
        ("p.read_text()", 1), ("p.read_text('utf-8')", 0), ("p.write_text(t)", 1), ("p.write_text(t, 'utf-8')", 0),
        ("write_text(p, t)", 0), ("subprocess.run(a, text=True)", 1), ("subprocess.run(a, errors='replace')", 1),
        ("subprocess.check_output(a, universal_newlines=True)", 1), ("subprocess.run(a, capture_output=True)", 0),
        ("subprocess.run(a, text=True, encoding='utf-8')", 0), ("sys.stdin.read()", 1), ("json.load(sys.stdin)", 1),
        ("for line in sys.stdin: pass", 1), ("sys.stdin.buffer.read()", 0),
        ("sys.stdin.reconfigure(encoding='utf-8')\nsys.stdin.read()", 0), ("print(t)", 1), ("print(t, file=f)", 0),
        ("open(p, encoding='latin-1')", 1), ("open(p, encoding=None)", 1), ("open(p, 'r', -1, 'utf-8')", 0),
        ("open(p, 'rb' if b else 'wb')", 0), ("open(p, 'rb' if b else 'r')", 1), ("gzip.open(p, 'rb')", 0),
        ("webbrowser.open(u)", 0), ("tempfile.NamedTemporaryFile('w')", 1), ("tempfile.NamedTemporaryFile()", 0),
        ("from subprocess import run", 1), ("import subprocess as sp", 1), ("from subprocess import DEVNULL", 0),
        ("subprocess.run(a, stdin=sys.stdin)", 0), ("sys.stdin.close()", 0), ("sys.stdin is None", 0),
        ("subprocess.run(a, encoding='latin-1')", 1),
        ("# sys.stdin.reconfigure(encoding='utf-8')\nsys.stdin.read()", 1), ("print(t, file=sys.stdout)", 1),
        ("sys.stdout.writelines(t)", 1), ("sys.stdout.reconfigure(errors='strict')\nprint(t)", 1),
        ("sys.stdout.write(t)", 1), ("sys.stdout.reconfigure(errors='backslashreplace')\nprint(t)", 0)):
    check(f'the source check finds {wrong} fault(s) in {source!r}', len(faults(source)) == wrong, faults(source))
check('a script that imports a file which sets the handler passes',
      not faults('import helper\nprint(t)', ["sys.stdout.reconfigure(errors='backslashreplace')"]))


def imported(path, seen):
    """Return the sources of the files beside path that it imports as it starts, and that they import. An import inside
    a function is left out, because the script may print before it runs."""
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
        for beside in (path.parent / f'{name}.py' for name in names):
            if beside.exists() and beside not in seen:
                seen.append(beside)
                imported(beside, seen)
    return [p.read_text(encoding='utf-8') for p in seen]


listed = subprocess.run(['git', 'ls-files', '-z', '*.py'], cwd=ROOT, capture_output=True, encoding='utf-8', check=True)
tracked = [name for name in listed.stdout.split('\0') if name and 'tests' not in name.split('/')]
for known in ('hooks/board_guard.py', 'scripts/next_version.py', 'skills/ask-team/scripts/review_post.py'):
    check(f'the source check reads {known}', known in tracked)
for name in tracked:
    path = ROOT / name
    source = path.read_text(encoding='utf-8')
    found = faults(source, imported(path, []))
    if name in MACHINE_ENCODING:
        kept = MACHINE_ENCODING[name][0]
        check(f'{name} still holds the one read MACHINE_ENCODING lists', source.count(kept) == 1)
        found = [f for f in found if kept not in source.split('\n')[f[0] - 1]]
    printing = [f for f in found if f[1].startswith('prints')]
    if name in PRINTS_ASCII:
        check(f'{name} still needs its place in PRINTS_ASCII', bool(printing))
        found = [f for f in found if f not in printing]
    check(f'{name} names its encodings', not found, '; '.join(f'line {line}: {what}' for line, what in found))
check('the two lists of exceptions name only tracked files', {*PRINTS_ASCII, *MACHINE_ENCODING} <= set(tracked))

# --- the scripts, run under another encoding -------------------------------------------------------------------------

# Makes ASCII the encoding Python prints in and reads files and other programs' output in. It stands in for every
# locale that is not UTF-8, because the C locale is on every machine and stops on any character Latin-1 would garble.
ASCII_LOCALE = dict(os.environ, LC_ALL='C', PYTHONCOERCECLOCALE='0', PYTHONUTF8='0')

# Runs a script with Latin-1 as the encoding of other programs' output that is read as text and names none. Latin-1
# reads every byte as some character, so it garbles where ASCII stops. The default is changed here, because the locale
# need not be installed.
LATIN_1 = """import os, runpy, subprocess, sys
class Popen(subprocess.Popen):
    def __init__(self, *args, text=None, encoding=None, **kwargs):
        super().__init__(*args, encoding=encoding or ('latin-1' if text else None), **kwargs)
subprocess.Popen = Popen
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""

WORDS = 'café — “naïve” ✓'
PRINTED = ascii(WORDS)[1:-1]  # how a script prints the words where the terminal holds only ASCII

# Keeps one pull request's body, and answers the calls review_post.py, push_body.py, brief_anchors.py, ci_runs.py and
# next_version.py make here. $STATE/body holds raw bytes, so a case can hold a body that is not UTF-8.
GH = '''#!%s
import base64, json, os, sys
state, args = os.environ['STATE'], sys.argv[1:]
path, words = os.path.join(state, 'body'), %r
def out(text):
    sys.stdout.buffer.write(text if isinstance(text, bytes) else text.encode('utf-8'))
    sys.exit(0)
def sent():
    name = args[args.index('--body-file') + 1]
    data = sys.stdin.buffer.read() if name == '-' else open(name, 'rb').read()
    open(path, 'wb').write(data)
    open(os.path.join(state, 'sent'), 'ab').write(data)
    noise = os.path.join(state, 'noise')
    if os.path.exists(noise):
        out(open(noise, 'rb').read())
    sys.exit(0)
def field(raw):
    # JSON leaves UTF-8 as it is, so only a quote, a backslash and a line break need an escape here.
    return raw.replace(b'\\\\', b'\\\\\\\\').replace(b'"', b'\\\\"').replace(b'\\n', b'\\\\n')
if args[:2] in (['pr', 'edit'], ['issue', 'edit']):
    sent()
asked = args[args.index('--json') + 1] if '--json' in args else ''
if asked == 'body':
    out(b'{"body": "' + field(open(path, 'rb').read()) + b'"}')
if asked == 'closingIssuesReferences':
    out('{"closingIssuesReferences": []}')
if asked.startswith('headRefOid,headRefName'):
    out(json.dumps({'headRefOid': 'a' * 40, 'headRefName': words, 'baseRefName': 'main', 'state': 'OPEN'},
                   ensure_ascii=False))
if asked.startswith('number,title'):
    out(json.dumps([{'number': 1, 'title': words, 'headRefOid': 'a' * 40, 'isCrossRepository': False}],
                   ensure_ascii=False))
if '/contents/' in args[1]:
    out(base64.b64encode(b'{"version": "1.2.3"}'))
if '/compare/' in args[1]:
    out('b' * 40 + '\\n')
if args[:2] == ['run', 'list']:
    out(json.dumps([{'databaseId': 1, 'event': 'push', 'headSha': 'a' * 40, 'headBranch': words,
                     'createdAt': '2026-01-01T00:00:00Z', 'attempt': 1}], ensure_ascii=False))
if '/jobs' in args[1]:
    at = '2026-01-01T00:00:00Z'
    out(json.dumps({'total_count': 1, 'jobs': [{'id': 1, 'name': words, 'started_at': at, 'completed_at': at,
        'created_at': at, 'status': 'completed', 'conclusion': 'success', 'runner_name': 'r'}]}, ensure_ascii=False))
sys.exit('stand-in gh: unexpected call: ' + ' '.join(args))
''' % (sys.executable, WORDS)

# Runs a script, and prints the arguments of each Python program it starts on standard error.
CHILD_OPTIONS = """import os, runpy, subprocess, sys
class Popen(subprocess.Popen):
    def __init__(self, args, **kwargs):
        if args[0] == sys.executable:
            print(*args, file=sys.stderr)
        super().__init__(args, **kwargs)
subprocess.Popen = Popen
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp).resolve()
    (tmp / 'bin').mkdir()
    (tmp / 'bin' / 'gh').write_text(GH, encoding='utf-8')
    (tmp / 'bin' / 'gh').chmod(0o755)
    state = tmp / 'state'
    state.mkdir()

    def run(script, *args, latin=False, given=None, cwd=tmp):
        """Run a script under ASCII, or under Latin-1 for what it reads, and return its result with bytes decoded."""
        env = dict(os.environ if latin else ASCII_LOCALE, STATE=str(state),
                   PATH=f'{tmp / "bin"}{os.pathsep}{os.environ["PATH"]}')
        if latin:
            env['PYTHONUTF8'] = '1'  # so that only the programs' output is read in another encoding
        start = [sys.executable, *(['-c', LATIN_1] if latin else []), str(script)]
        done = subprocess.run([*start, *map(str, args)], cwd=cwd, env=env, input=(given or '').encode('utf-8'),
                              capture_output=True)
        done.stdout, done.stderr = done.stdout.decode('utf-8', 'replace'), done.stderr.decode('utf-8', 'replace')
        return done

    def passes(name, done, *shown):
        check(name, done.returncode == 0 and all(text in done.stdout for text in shown), done.stderr or done.stdout)

    def put(name, text):
        path = tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return path

    def git(*args, repo=tmp / 'repo'):
        return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                              capture_output=True, encoding='utf-8', check=True).stdout.strip()

    # review_post.py edits a body it read, and sends the whole of it back.
    team = SKILLS / 'ask-team' / 'scripts'
    body = f'## What\n\n{WORDS} one.\n\n## Evidence\n\n{WORDS} two.\n'
    line, part = put('line.txt', f'Round 1 {WORDS}.\n'), put('part.txt', f'{WORDS} new.\n')
    old, new = put('old.txt', 'one.\n'), put('new.txt', 'three.\n')
    edits = {
        'revision': (['revision', 'o/r#1', '--scratch', tmp / 'scratch', '--file', line],
                     body + f'\n## Revision\n\n1. Round 1 {WORDS}.\n'),
        'section': (['section', 'o/r#1', '--heading', '## Evidence', '--scratch', tmp / 'scratch', '--file', part],
                    body.replace('two.', 'new.')),
        'reword': (['reword', 'o/r#1', '--old', old, '--new', new, '--closes', 'none', '--scratch', tmp / 'scratch',
                    '--wait', '0.1'], body.replace('one.', 'three.')),
    }
    for command, (args, want) in edits.items():
        for encoding, latin in (('ASCII', False), ('Latin-1', True)):
            put('state/body', body)
            (state / 'sent').unlink(missing_ok=True)
            done = run(team / 'review_post.py', *args, latin=latin)
            got = (state / 'sent').read_bytes().decode('utf-8') if (state / 'sent').exists() else 'nothing'
            check(f'review_post {command} sends the body back as it was, apart from its edit, under {encoding}',
                  done.returncode == 0 and got.strip() == want.strip(), f'sent {got!r}, {done.stderr}')
        put('state/body', body)
        passes(f'review_post {command} --dry-run prints a character the terminal lacks as an escape',
               run(team / 'review_post.py', *args, '--dry-run'), PRINTED)
        put('state/body', body.encode('utf-8') + b'\xff\n')
        (state / 'sent').unlink(missing_ok=True)
        done = run(team / 'review_post.py', *args)
        check(f'review_post {command} sends nothing when the body is not UTF-8, and says why', done.returncode != 0
              and 'not UTF-8' in done.stderr and 'Traceback' not in done.stderr and not (state / 'sent').exists(),
              done.stderr)
        # The text a person gives is posted too, so a file that is not UTF-8 stops the run rather than losing a character.
        for flag in ('--file', '--old', '--new'):
            if flag in args:
                at = args.index(flag) + 1
                swapped = [*args[:at], put('bad.txt', b'one \xff.\n'), *args[at + 1:]]
                put('state/body', body)
                (state / 'sent').unlink(missing_ok=True)
                done = run(team / 'review_post.py', *swapped)
                check(f'review_post {command} sends nothing when its {flag} is not UTF-8', done.returncode != 0
                      and 'codec' in done.stderr + done.stdout and not (state / 'sent').exists(), done.stderr)
    put('state/body', body)
    put('state/noise', b'\xff\n')
    done = run(team / 'review_post.py', *edits['revision'][0])
    check('review_post finishes when gh prints text that is not UTF-8 after an edit it made', done.returncode == 0
          and 'Traceback' not in done.stderr, done.stderr)
    (state / 'noise').unlink()

    push = SKILLS / 'decompose-problem' / 'scripts' / 'push_body.py'
    put('7/after.md', f'{WORDS} after\n')
    put('7/before.md', f'{WORDS} before\n')
    put('state/body', f'{WORDS} before\n')
    done = run(push, 7, tmp / '7', '--repo', 'o/r')
    passes('push_body sends the new body as it was written', done, 'landed:')
    check('push_body leaves the new body on the issue', (state / 'body').read_bytes().decode('utf-8') == f'{WORDS} after\n')
    # U+FFFD is what a lenient read puts in place of a byte it cannot read, so this file would match that read.
    put('7/before.md', 'cut � before\n')
    put('state/body', b'cut \xff before\n')
    (state / 'sent').unlink()
    done = run(push, 7, tmp / '7', '--repo', 'o/r')
    check('push_body sends nothing when the live body is not UTF-8', done.returncode == 2
          and done.stdout.startswith('error: the live body could not be read') and 'not UTF-8' in done.stderr
          and not (state / 'sent').exists(), done.stdout + done.stderr)
    for name in ('before.md', 'after.md'):
        put('7/before.md', f'{WORDS} before\n')
        put('7/after.md', f'{WORDS} after\n')
        put('state/body', f'{WORDS} before\n')
        put(f'7/{name}', b'one \xff\n')
        done = run(push, 7, tmp / '7', '--repo', 'o/r')
        check(f'push_body sends nothing when {name} is not UTF-8', done.returncode == 2
              and not (state / 'sent').exists(), done.stdout + done.stderr)
    done = run(push, WORDS, tmp / '7', '--repo', 'o/r')
    check('push_body prints its outcome for an argument the terminal lacks', done.returncode == 2
          and done.stdout.startswith('error:'), done.stdout + done.stderr)

    passes('brief_anchors reads a branch name as UTF-8', run(team / 'brief_anchors.py', 'o/r#1'), PRINTED)
    done = run(team / 'ci_runs.py', 'o/r', '--workflow', 'w', '--date', '2026-01-01')
    passes('ci_runs reads a job and a branch as UTF-8', done)
    check('ci_runs escapes each character once', done.stdout.count(PRINTED) == 2, done.stdout)
    passes('next_version does not stop on an accented title', run(ROOT / 'scripts' / 'next_version.py', '--repo', 'o/r'),
           'next free version is 1.2.4')

    # A branch that cuts a test and a passage, changes a file the base also changed, then merges the base.
    (tmp / 'repo').mkdir()
    git('init', '-q', '-b', 'main')
    cut = f'{WORDS} passage that the branch takes out again'
    put('repo/tests/test_a.py', f"def test_café():\n    check('{WORDS}', 1)\n")
    put('repo/doc.md', f'{cut}\n')
    put('repo/shared.md', 'a\nb\nc\nd\ne\n')
    git('add', '-A'), git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    git('checkout', '-qb', 'topic')
    put('repo/tests/test_a.py', 'x = 1\n')
    put('repo/doc.md', 'nothing\n')
    put('repo/shared.md', f'1. {WORDS}\nb\nc\nd\ne\n')
    put('repo/café.md', 'topic\n')
    git('add', '-A'), git('commit', '-qm', 'topic')
    topic = git('rev-parse', 'HEAD')
    span = f'{tmp / "repo"}={base}..{topic}'
    passes('removed_tests prints a name the terminal lacks as an escape',
           run(team / 'removed_tests.py', '--calls', 'check', span), 'test_caf\\xe9', PRINTED)
    passes('removed_text prints a passage the terminal lacks as an escape', run(team / 'removed_text.py', span), PRINTED)
    git('checkout', '-q', 'main')
    put('repo/shared.md', f'a\nb\nc\nd\n1. {WORDS}\n')
    git('add', '-A'), git('commit', '-qm', 'main moves')
    git('checkout', '-q', 'topic'), git('merge', '-q', '--no-edit', 'main')
    git('branch', 'cuts', base), git('checkout', '-q', 'cuts')
    put('repo/tests/test_a.py', 'x = 1\n')
    git('add', '-A'), git('commit', '-qm', 'main cuts the test')
    git('checkout', '-qb', 'side', base)
    put('repo/other.md', 'side\n')
    git('add', '-A'), git('commit', '-qm', 'side'), git('merge', '-q', '--no-edit', 'cuts')
    done = run(team / 'merge_check.py', '--checkout', tmp / 'repo', '--base', 'cuts', '--calls', 'check')
    passes('merge_check prints the names removed_tests found', done, 'test_caf\\xe9', PRINTED)
    # It reads what removed_tests.py prints as UTF-8, so that child must print UTF-8. Under the C locale the child does
    # so on some machines whatever it is told, so this reads the options it is given.
    given = subprocess.run([sys.executable, '-c', CHILD_OPTIONS, str(team / 'merge_check.py'), '--checkout',
                            str(tmp / 'repo'), '--base', 'cuts'], capture_output=True, encoding='utf-8',
                           errors='replace', cwd=tmp)
    check('merge_check has removed_tests print UTF-8', '-X utf8' in given.stderr, given.stderr)

    (tmp / 'charts').mkdir()
    git('init', '-q', '-b', 'main', repo=tmp / 'charts')
    chart = f'```mermaid\nflowchart LR\n  a["{WORDS}"] --> b["done"]\n```\n'
    put('charts/café.md', chart)
    git('add', '-A', repo=tmp / 'charts'), git('commit', '-qm', 'base', repo=tmp / 'charts')
    put('charts/café.md', chart.replace('a["', 'c["'))
    done = run(team / 'diagram_words.py', 'compare', tmp / 'charts', 'HEAD')
    check('diagram_words prints a file name the terminal lacks as an escape', 'caf\\xe9.md' in done.stdout
          and 'RESULT: FAILED' in done.stdout and 'Traceback' not in done.stderr, done.stderr or done.stdout)

    record = {'uuid': 'u', 'message': {'id': 'm', 'role': 'assistant', 'model': 'claude-opus-5-5', 'content': [
        {'type': 'text', 'text': 'é' * 4000}], 'usage': {'input_tokens': 0, 'output_tokens': 1}}}
    put('agents/agent-a1.jsonl', json.dumps(record, ensure_ascii=False) + '\n')
    put('agents/agent-a1.meta.json', json.dumps({'description': f'lens {WORDS}'}, ensure_ascii=False))
    cost, agents = SKILLS / 'loop-cost' / 'scripts' / 'agent-cost.py', ['--dir', tmp / 'agents']
    ids = put('ids.txt', f'a1  # {WORDS}\n')
    for how, args, given in (('a transcript', ['a1'], None), ('an agent description', ['--match', 'lens'], None),
                             ('a group named in other letters', ['--group', f'{WORDS}=a1'], None)):
        passes(f'agent-cost reads {how} as UTF-8', run(cost, *args, *agents, given=given), '1 turns, 1,000 tokens')

    for how, args, given in (('an ids file', ['--ids-file', ids], None),
                             ('ids on standard input', ['--ids-file', '-'], f'a1  # {WORDS}\n')):
        passes(f'agent-cost does not stop on an accented comment in {how}', run(cost, *args, *agents, given=given), '1 turns')

    cash = SKILLS / 'find-free-cash' / 'scripts'
    held = {'cash': 100.0, 'open_order_reserve': 0, 'stocks': {WORDS: 1}, 'options': {}}
    passes('free_cash does not stop on an accented symbol', run(
        cash / 'free_cash.py', put('cash.json', json.dumps(held, ensure_ascii=False))), 'FREE CASH')
    held['working_orders'] = {'stocks': {WORDS: 1}}
    done = run(cash / 'free_cash.py', put('cash.json', json.dumps(held, ensure_ascii=False)))
    check('free_cash reads its input as UTF-8', f'working shares of {PRINTED} must be below zero' in done.stderr, done.stderr)
    passes('latest_fills reads its input, and prints a symbol the terminal lacks as an escape', run(
        cash / 'latest_fills.py', put('orders.json', json.dumps({'orders': [{
            'time_executed': '2026-01-01', 'action': 'BUY', 'filled_quantity': '1', 'execution_price': '2',
            'universal_symbol': {'symbol': WORDS}}]}, ensure_ascii=False))), PRINTED)

    # The suite prints a byte that is no UTF-8 at all, so the runner must read past it.
    put('suite/mod.py', 'VALUE = 1\n')
    put('suite/check.py', 'import sys\nimport mod\nsys.stdout.buffer.write(%r)\nsys.exit(mod.VALUE != 1)\n'
        % (f'{WORDS} '.encode('utf-8') + b'\xff\n'))
    put('suite/fail.py', 'import sys\nimport mod\nif mod.VALUE != 1:\n    sys.stdout.buffer.write(%r)\n    sys.exit(1)\n'
        % (f'FAIL {WORDS} '.encode('utf-8') + b'\xff\n'))
    spec = put('spec.json', json.dumps({
        'root': str(tmp / 'suite'), 'python': sys.executable, 'runner': 'script', 'baseline': ['check.py'],
        'select': ['fail.py'], 'mutants': [{'name': WORDS, 'file': 'mod.py', 'edits': [['VALUE = 1', 'VALUE = 2']]}]}))
    done = run(SKILLS / 'fast-mutation' / 'scripts' / 'mutate.py', spec, '--out', tmp / 'mutants')
    passes('mutate reads what a suite prints, whatever its bytes', done, 'CAUGHT', f'<- FAIL {PRINTED} \\xff')

    book = SKILLS / 'book-to-rules' / 'scripts'
    pages = put('book_pages.txt', ''.join(f'===== pdf {n} | p. {n} =====\n{WORDS} {text} of an invented book.\n'
                                          for n, text in ((1, 'the first page'), (2, 'the second page'))))
    passes('ctx prints a passage the terminal lacks as an escape', run(book / 'ctx.py', pages, '1:the first page'), 'caf\\xe9')
    passes('pg prints a phrase the terminal lacks as an escape', run(
        book / 'pg.py', pages, '--file', put('cites.txt', f'1:{WORDS} the first page\n')), 'OK', 'caf\\xe9', '1 of 1 OK')
    draft = put('café.md', 'A draft with the first page of an invented book.\n')
    done = run(book / 'overlap.py', pages, draft)
    check('overlap prints a draft name the terminal lacks as an escape', done.returncode == 1
          and 'words shared' in done.stdout and 'Traceback' not in done.stderr, done.stderr)
    passes('split_parts prints a part name the terminal lacks as an escape', run(
        book / 'split_parts.py', pages, tmp / 'parts', '1-café=1'), '2 blocks')
    check('split_parts writes the part', WORDS in (tmp / 'parts' / '1-café.txt').read_text(encoding='utf-8'))
    (tmp / 'fine').mkdir()
    git('init', '-q', '-b', 'main', repo=tmp / 'fine')
    for branch, text in (('main', 'One, two, three.\n'), ('left', 'One left, two, three.\n'),
                         ('right', 'One, two, three right.\n')):
        if branch != 'main':
            git('checkout', '-qb', branch, 'main', repo=tmp / 'fine')
        put('fine/café.md', text)
        git('add', '-A', repo=tmp / 'fine'), git('commit', '-qm', branch, repo=tmp / 'fine')
    subprocess.run(['git', '-C', str(tmp / 'fine'), '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'merge', '-q',
                    'left'], capture_output=True)
    done = run(book / 'fine_merge.py', 'café.md', cwd=tmp / 'fine')
    passes('fine_merge prints a path the terminal lacks as an escape', done, '0 conflicts')
    check('fine_merge writes the merge after printing that path',
          (tmp / 'fine' / 'café.md').read_text(encoding='utf-8') == 'One left, two, three right.\n')

    before, diff = put('before.md', f'`{WORDS}`\n'), SKILLS / 'decompose-problem' / 'scripts' / 'compaction_diff.py'
    passes('compaction_diff reads standard input as UTF-8', run(diff, before, '-', given=f'`{WORDS}`\n'), 'ok:')
    call = {'cwd': str(tmp), 'agent_type': 'l3a0:board-cfo', 'tool_name': 'Grep', 'tool_input': {'pattern': WORDS}}
    done = run(ROOT / 'hooks' / 'board_guard.py', given=json.dumps(call, ensure_ascii=False))
    check("the board's guard hook hands a search back as it was written", done.returncode == 0
          and json.loads(done.stdout)['hookSpecificOutput']['updatedInput']['pattern'] == WORDS, done.stdout + done.stderr)

print('all passed' if not failures else f'{failures} failed')
sys.exit(1 if failures else 0)
