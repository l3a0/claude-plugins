#!/usr/bin/env python3
"""Tests for skills/fast-mutation/scripts/mutate.py's script runner, on a repository it builds in a temporary folder.

    python3 tests/test_fast_mutation.py

The pytest runner and its coverage map need pytest, which CI does not install, so only the script runner is tested.
"""
import glob, json, os, py_compile, re, shutil, signal, stat, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'fast-mutation', 'scripts', 'mutate.py')

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


MOD = 'def add(a, b):\n    return a + b\n\n\ndef sign(x):\n    return 1 if x > 0 else -1\n'
NEAR = '''import sys
sys.path.insert(0, '.')
from mod import add
print('ok   setup')
bad = 0
for got, want in ((add(2, 3), 5),):
    print(('ok   ' if got == want else 'FAIL ') + 'add')
    bad += got != want
sys.exit(bad)
'''
FAR = '''import sys
sys.path.insert(0, '.')
from mod import sign
print('ok   sign' if sign(-2) == -1 else 'FAIL sign of a negative')
sys.exit(0 if sign(-2) == -1 else 1)
'''
CRASH = 'import sys\nsys.exit(3)\n'
LOUD = 'import sys\nprint("boom", file=sys.stderr)\nsys.exit(3)\n'
FAILED = 'import sys\nprint("ok   first")\nprint("FAILED the second check")\nsys.exit(1)\n'
ERRORS = 'import sys\nprint("ERROR: test_lookup (t.T)")\nsys.exit(1)\n'
SLOW = 'import sys, time\ntime.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 3)\n'
READS = 'import sys\nsys.stdin.read()\n'
DOC = (b'# Roll back a bad apply\r\n\r\nA revert is no rollback. Its job stops before it applies anything.\r\n\r\n'
       b'Until the owner clears the refusal, every apply stops.\r\n')
DOC_TEST = '''import sys
with open('run.md', 'rb') as f:
    text = f.read()
bad = 0
for name, ok in (('every line ends in CRLF', text.count(b'\\n') == text.count(b'\\r\\n')),
                 ('the stop is pinned', b'Its job stops before it applies anything.' in text),
                 ('the paragraphs stay apart', b'anything.\\r\\n\\r\\nUntil' in text)):
    print(('ok   ' if ok else 'FAIL ') + name)
    bad += not ok
sys.exit(bad)
'''

with tempfile.TemporaryDirectory() as root:
    repo = os.path.join(root, 'repo')
    os.makedirs(os.path.join(repo, 'tests'))
    for path, text in (('mod.py', MOD), ('tests/near.py', NEAR), ('tests/far.py', FAR), ('tests/crash.py', CRASH),
                       ('tests/loud.py', LOUD), ('tests/failed.py', FAILED), ('tests/errors.py', ERRORS),
                       ('tests/slow.py', SLOW), ('tests/reads.py', READS)):
        with open(os.path.join(repo, path), 'w') as f:
            f.write(text)
    subprocess.run(['git', '-C', repo, 'init', '-q'], check=True)

    def run(spec, *args, env=None):
        path = os.path.join(root, 'spec.json')
        with open(path, 'w') as f:
            json.dump(spec, f)
        out = os.path.join(root, 'out')
        # A pipe nobody writes to, so a child that read the runner's stdin would wait on it.
        quiet, held = os.pipe()
        try:
            done = subprocess.run([sys.executable, SCRIPT, path, '--out', out, *args], capture_output=True, text=True,
                                  stdin=quiet, timeout=120, env=env)
        finally:
            os.close(quiet), os.close(held)
        rows = []
        if os.path.exists(os.path.join(out, 'results.jsonl')):
            with open(os.path.join(out, 'results.jsonl')) as f:
                rows = [json.loads(line) for line in f]
        return done.returncode, done.stdout + done.stderr, rows

    spec = {'runner': 'script', 'root': repo, 'python': sys.executable,
            'baseline': [['tests/near.py'], ['tests/far.py']], 'select': ['tests/near.py'],
            'escalate': [['tests/near.py'], ['tests/far.py']],
            'mutants': [
                {'name': 'add subtracts', 'file': 'mod.py', 'edits': [['return a + b', 'return a - b']]},
                {'name': 'sign flips', 'file': 'mod.py', 'edits': [['else -1', 'else 1']]},
                {'name': 'not there', 'file': 'mod.py', 'edits': [['return a * b', 'return 0']]},
            ]}
    code, out, rows = run(spec)
    by = {r['name']: r for r in rows if not r.get('escalated')}
    wide = {r['name']: r for r in rows if r.get('escalated')}
    check('exits 0 on a green baseline', code == 0)
    check('reads a green baseline of two commands', 'BASE green' in out and by['BASE']['status'] == 'green'
          and by['BASE']['summary'] == '2 command(s), 0 failure(s)')
    check('catches a mutant the selection notices', by['add subtracts']['status'] == 'red' and 'CAUGHT' in out)
    check('names the failing line', by['add subtracts']['failed'] == ['FAIL add'])
    check('a survivor of the selection is caught by the full escalate run',
          by['sign flips']['status'] == 'green' and wide['sign flips']['status'] == 'red'
          and 'CAUGHT-WIDE' in out and 'scope=full (script runner, no coverage map)' in out)
    check('names the failing line of the escalate run', wide['sign flips']['failed'] == ['FAIL sign of a negative'])
    check('reports an edit that does not apply', by['not there']['status'] == 'not-applied')
    with open(os.path.join(repo, 'mod.py')) as f:
        check('restores the file byte for byte', f.read() == MOD)

    code, out, rows = run(dict(spec, escalate=[['tests/near.py']]))
    check('a survivor of every run reads SURVIVED-ALL', 'SURVIVED-ALL' in out)

    # Bytecode kept under a prefix. The script pins mod.py's mtime, so the mutant, which has the same size, matches
    # any bytecode of the original. Its first argument says where to import from. The caller's own settings are
    # dropped, because a session that sets PYTHONDONTWRITEBYTECODE would hide the fault.
    with open(os.path.join(repo, 'tests', 'pinned.py'), 'w') as f:
        f.write("import os, sys\nsys.path.insert(0, sys.argv[1])\nos.utime('mod.py', (1e9, 1e9))\n"
                "from mod import add\nif add(2, 3) != 5:\n    sys.exit('FAIL add')\n")
    os.symlink(repo, os.path.join(root, 'link'))
    os.makedirs(os.path.join(repo, '.venv'))
    os.makedirs(os.path.join(root, 'sibling'))
    for name in ('data.json', '.venv/dep.py', 'bare.pyc', '../sibling/mod.py'):
        open(os.path.join(repo, name), 'w').close()
    with open(os.path.join(repo, 'tool.cgi'), 'w') as f:
        f.write('X = 1\n')
    real = os.path.realpath(repo)
    bare = {k: v for k, v in os.environ.items() if k not in ('PYTHONDONTWRITEBYTECODE', 'PYTHONPYCACHEPREFIX')}
    for label, prefix, base, where, seeded in (
            ('the baseline could leave', os.path.join(root, 'p1'), os.path.join(root, 'p1'), real, False),
            ('the baseline could leave through a symlink', os.path.join(root, 'p2'), os.path.join(root, 'p2'),
             os.path.join(root, 'link'), False),
            ('an earlier run left', os.path.join(root, 'p3'), os.path.join(root, 'p3'), real, True),
            ('an earlier run left under a relative prefix', 'p4', os.path.join(repo, 'p4'), real, True)):
        env = dict(bare, PYTHONPYCACHEPREFIX=prefix)
        command = ['tests/pinned.py', where]
        home = base + real
        keep = []
        if seeded:
            subprocess.run([sys.executable, *command], cwd=repo, env=env, check=True)
            check(f'the test run by hand writes the bytecode {label}', glob.glob(os.path.join(home, 'mod.*.pyc')) != [])
            # Four files have no source, though two of them sit by a data file or a folder of that name. Two lack a
            # bytecode file's name, one is another folder's, one a virtualenv's and one another repository's.
            keep = [os.path.join(home, name) for name in (
                'shipped.cpython-314.pyc', 'bare.cpython-314.pyc', 'mod.pyc', 'mod.v1.pyc', 'a/mod.cpython-314.pyc',
                '.venv/dep.cpython-314.pyc', '../sibling/mod.cpython-314.pyc', 'data.cpython-314.pyc',
                'tests.cpython-314.pyc')]
            # Python names these for a file run with -O, an unmutated file, PyPy and GraalPy, and pytest the last two.
            gone = [os.path.join(home, name) for name in (
                'mod.cpython-314.opt-1.pyc', 'tests/near.cpython-314.pyc', 'mod.pypy310-pp73.pyc',
                'mod.graalpy242-312.pyc', 'tests/near.cpython-314-pytest-9.1.1.pyc',
                'tests/near.cpython-314-pytest-9.1.1.pyo')]
            for path in [*keep, *gone]:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, 'w').close()
        code, out, rows = run(dict(spec, baseline=command, select=command, mutants=[spec['mutants'][0]]),
                              '--no-escalate', '--no-setup', env=env)
        check(f'catches a same-size mutant despite the bytecode {label}', code == 0 and rows[1]['status'] == 'red'
              and rows[1]['failed'] == ['FAIL add'])
        left = glob.glob(os.path.join(base, '**', 'mod.*.pyc'), recursive=True)
        check(f'no bytecode is left of what {label}', set(left) <= set(map(os.path.normpath, keep)))
        if seeded:
            check(f'deletes every file Python can write again of what {label}',
                  not any(os.path.exists(path) for path in gone))
            check(f'deletes nothing else of what {label}', all(os.path.exists(path) for path in keep))
    one = dict(spec, baseline=['tests/pinned.py', real], select=['tests/pinned.py', real], mutants=[spec['mutants'][0]])
    quick = ('--no-escalate', '--no-setup')

    def seed(prefix):
        env = dict(bare, PYTHONPYCACHEPREFIX=prefix)
        subprocess.run([sys.executable, 'tests/pinned.py', real], cwd=repo, env=env, check=True)
        check(f'the test run by hand writes bytecode under {os.path.basename(prefix)}',
              glob.glob(os.path.join(repo, prefix) + real + '/mod.*.pyc') != [])
        return env

    # A test's child process that drops the setting writes bytecode during the baseline, after the first deletion. The
    # script fails unless the child wrote some, and with a third argument it makes the folder read-only.
    with open(os.path.join(repo, 'tests', 'child.py'), 'w') as f:
        f.write("import glob, os, subprocess, sys\nos.environ.pop('PYTHONDONTWRITEBYTECODE')\n"
                "code = subprocess.run([sys.executable, 'tests/pinned.py', sys.argv[1]]).returncode\n"
                "if not glob.glob(sys.argv[2] + '/mod.*.pyc'):\n    sys.exit('FAIL the child wrote no bytecode')\n"
                "if sys.argv[3:]:\n    os.chmod(sys.argv[2], 0o555)\nsys.exit(code)\n")
    written = os.path.join(root, 'p9') + real
    command = ['tests/child.py', real, written]
    code, out, rows = run(dict(one, baseline=command, select=command), *quick,
                          env=dict(bare, PYTHONPYCACHEPREFIX=os.path.join(root, 'p9')))
    check('catches a same-size mutant despite the bytecode a child process wrote in the baseline', code == 0
          and rows[1]['status'] == 'red' and rows[1]['failed'] == ['FAIL add'])
    check('the last restore deletes the bytecode a child process wrote', glob.glob(written + '/mod.*.pyc') == [])
    if os.geteuid():
        locked = os.path.join(root, 'p10') + real
        os.makedirs(locked)
        command = ['tests/child.py', real, locked, 'lock']
        code, out, rows = run(dict(one, baseline=command, select=command), *quick,
                              env=dict(bare, PYTHONPYCACHEPREFIX=os.path.join(root, 'p10')))
        os.chmod(locked, 0o755)
        check('warns of old bytecode it cannot delete after the baseline',
              f'WARNING: old bytecode is still at {locked}/mod.' in out.partition('BASE green')[2])

    # An interpreter with no prefix reads bytecode from __pycache__.
    cached = os.path.join(repo, '__pycache__', f'mod.{sys.implementation.cache_tag}.pyc')
    os.utime(os.path.join(repo, 'mod.py'), (1e9, 1e9))
    py_compile.compile(os.path.join(repo, 'mod.py'), cfile=cached, doraise=True)
    code, out, rows = run(one, *quick, env=bare)
    check('catches a same-size mutant despite the bytecode in __pycache__', code == 0 and rows[1]['status'] == 'red'
          and not os.path.exists(cached))

    # Bytecode that cannot be deleted, or listed, stops the run. Root can do both, so root skips this.
    held = seed(os.path.join(root, 'p5'))
    under = os.path.join(root, 'p5') + real
    # A file mutated through a link is found where the link leads, here to the folder that holds it.
    os.symlink('.', os.path.join(repo, 'alias'))
    through = dict(one, mutants=[dict(one['mutants'][0], file='alias/mod.py')])
    os.makedirs(os.path.join(repo, 'sub'))
    with open(os.path.join(repo, 'sub', 'deep.py'), 'w') as f:
        f.write('X = 1\n')
    deep = dict(one, mutants=[{'name': 'deep', 'file': 'sub/deep.py', 'edits': [['X = 1', 'X = 2']]}])
    name = os.path.basename(cached)
    cases = [('in a read-only folder', one, os.path.join(under, name), 0o555, held),
             ('in a folder that cannot be listed', one, os.path.join(under, name), 0o111, held),
             ('of a file mutated through a link', through, os.path.join(under, name), 0o555, held),
             ('of a file imported through a link', through, os.path.join(under, 'alias', name), 0o555, held),
             ('in a read-only __pycache__', one, os.path.join(real, '__pycache__', name), 0o555, bare),
             ('in a read-only __pycache__ under a prefix', one, os.path.join(real, '__pycache__', name), 0o555, held),
             ('in a read-only __pycache__ of a subfolder', deep,
              os.path.join(real, 'sub', '__pycache__', 'deep.cpython-314.pyc'), 0o555, bare)]
    if not os.geteuid():
        print('skip the checks on bytecode that cannot be deleted, because root can delete it')
        cases = []
    for label, what, path, mode, env in cases:
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        open(path, 'a').close()
        os.chmod(folder, mode)
        code, out, rows = run(what, *quick, env=env)
        os.chmod(folder, 0o755)
        warned = [line for line in out.splitlines() if line.startswith('WARNING')]
        at = folder if mode == 0o111 else path
        check(f'stops before the baseline on old bytecode {label}', code == 5 and 'BASE' not in out and rows == []
              and warned == [f'WARNING: old bytecode is still at {at}, so a survivor may be fake.'])
    os.remove(os.path.join(repo, 'alias'))
    # Bytecode with no .py file stays, because Python may not be able to write it again. A mutated file's stops the run.
    script = dict(one, mutants=[{'name': 'cgi', 'file': 'tool.cgi', 'edits': [['X = 1', 'X = 2']]}])
    tool = os.path.join(under, 'tool.cpython-314.pyc')
    open(tool, 'w').close()
    code, out, rows = run(script, *quick, env=held)
    check('stops on the old bytecode of a mutated file that is not a .py file', code == 5 and os.path.exists(tool))
    if os.geteuid():
        # An unmutated file's bytecode cannot fake a survivor, so it stops nothing. Nor does a folder that cannot be read.
        shutil.rmtree(os.path.dirname(cached), ignore_errors=True)
        os.makedirs(os.path.dirname(cached))
        open(os.path.join(os.path.dirname(cached), 'vendor.cpython-314.pyc'), 'w').close()
        os.chmod(os.path.dirname(cached), 0o555)
        code, out, rows = run(one, *quick, env=bare)
        check('goes on past an unmutated file\'s bytecode it cannot delete', code == 0 and rows[1]['status'] == 'red')
        os.chmod(os.path.dirname(cached), 0o755)
        shutil.rmtree(os.path.dirname(cached))
        os.makedirs(os.path.join(under, 'sub'))
        open(os.path.join(under, 'sub', 'deep.cpython-314.pyc'), 'w').close()
        os.chmod(os.path.join(repo, 'sub'), 0)
        code, out, rows = run(one, *quick, env=held)
        os.chmod(os.path.join(repo, 'sub'), 0o755)
        check('goes on past a source folder it cannot read', code == 0 and rows[1]['status'] == 'red')

    def program(name, body):
        path = os.path.join(root, name)
        with open(path, 'w') as f:
            f.write(f'#!/bin/sh\n{body}\n')
        os.chmod(path, 0o755)
        return path

    noisy = program('python-noisy', f'echo banner; "{sys.executable}" "$@"; code=$?; echo bye; exit $code')
    code, out, rows = run(dict(one, python=noisy), *quick, env=seed(os.path.join(root, 'p6')))
    check('reads the prefix among other lines the interpreter prints', code == 0 and rows[1]['status'] == 'red'
          and 'did not say' not in out)
    garbled = program('python-garbled', f'[ "$1" = -c ] && printf "\\377" && exit; exec "{sys.executable}" "$@"')
    code, out, rows = run(dict(one, python=garbled), *quick, env=bare)
    check('says so when the answer is not text', code == 0 and 'did not say where it keeps bytecode' in out)
    wrapped = program('run-tests', f'exec "{sys.executable}" "$@"')
    code, out, rows = run(dict(one, python=wrapped), *quick, env=seed('p7'))
    check('uses PYTHONPYCACHEPREFIX for a wrapper it does not ask', code == 0 and rows[1]['status'] == 'red')
    mute = program('PyPy3-mute', f'[ "$1" = -c ] && exit 0; exec "{sys.executable}" "$@"')
    code, out, rows = run(dict(one, python=mute), *quick, env=bare)
    check('says when the interpreter does not name its prefix, and goes on', code == 0 and rows[1]['status'] == 'red'
          and 'did not say where it keeps bytecode' in out)
    other = program('other-tool', 'echo "$@" >> "$(dirname "$0")/other-args"; grep -q "a + b" mod.py')
    code, out, rows = run(dict(one, python=other, baseline=['x'], select=['x']), *quick, env=bare)
    with open(os.path.join(root, 'other-args')) as f:
        check('runs a program that is not Python only with the commands the spec lists', code == 0
              and rows[1]['status'] == 'red' and f.read() == 'x\nx\n' and 'WARNING' not in out)

    code, out, rows = run(dict(spec, baseline=['tests/crash.py']))
    check('stops on a red baseline', code == 2 and 'baseline is not green' in out)

    crashing = dict(spec['mutants'][1], select=['tests/crash.py'])
    code, out, rows = run(dict(spec, mutants=[crashing]), '--no-escalate')
    check('names a command that failed without a FAIL line', rows[1]['status'] == 'red'
          and rows[1]['failed'] == ['tests/crash.py: exit 3'])
    code, out, rows = run(dict(spec, mutants=[dict(crashing, select=['tests/loud.py'])]), '--no-escalate')
    check('names a command that failed without a FAIL line by its last output line',
          rows[1]['failed'] == ['tests/loud.py: boom'])
    code, out, rows = run(dict(spec, mutants=[dict(crashing, select=[['tests/failed.py'], ['tests/errors.py']])]),
                          '--no-escalate')
    check('the default pattern reads FAILED and ERROR lines after an ok line',
          rows[1]['failed'] == ['FAILED the second check', 'ERROR: test_lookup (t.T)'])

    both = {'name': 'both broken', 'file': 'mod.py', 'edits': [['return a + b', 'return a - b'], ['else -1', 'else 1']]}
    code, out, rows = run(dict(spec, mutants=[both], select=[['tests/near.py'], ['tests/far.py']]), '--no-escalate')
    check('keeps the failures of every command that failed', rows[1]['failed'] == ['FAIL add', 'FAIL sign of a negative'])

    code, out, rows = run(dict(spec, mutants=[dict(both, select=['tests/slow.py'])], timeout=1), '--no-escalate')
    check('a script past its time limit reads TIMEOUT', rows[1]['status'] == 'timeout' and 'TIMEOUT' in out)
    code, out, rows = run(dict(spec, mutants=[dict(both, select=[['tests/slow.py', '0.7'], ['tests/slow.py', '0.7']])],
                               timeout=1), '--no-escalate')
    check('the time limit is shared by the commands of a selection', rows[1]['status'] == 'timeout')
    code, out, rows = run(dict(spec, mutants=[dict(both, select=[['tests/near.py'], ['tests/slow.py', '5']])], timeout=2),
                          '--no-escalate')
    check('a run that failed before its time ran out reads red', rows[1]['status'] == 'red'
          and rows[1]['failed'] == ['FAIL add'])

    survivor = {'name': 'comment only', 'file': 'mod.py', 'edits': [['def add(a, b):', 'def add(a, b):  # x']]}
    # A limit of 3 s gives 6 s by default, with 2 s of margin on each side for a loaded runner.
    code, out, rows = run(dict(spec, mutants=[survivor], timeout=3, escalate=[['tests/slow.py', '4']]))
    check('escalation gets more than the time limit by default', 'SURVIVED-ALL' in out and 'TIMEOUT-WIDE' not in out)
    code, out, rows = run(dict(spec, mutants=[survivor], timeout=3, escalate=[['tests/slow.py', '8']]))
    check('escalation gets no more than twice the time limit by default', 'TIMEOUT-WIDE' in out)
    code, out, rows = run(dict(spec, baseline=[['tests/slow.py', '2'], ['tests/slow.py', '2']], mutants=[], timeout=3))
    check('the baseline gets more than the time limit by default', code == 0 and 'BASE green' in out)
    code, out, rows = run(dict(spec, baseline=['tests/slow.py', '8'], mutants=[], timeout=3))
    check('the baseline gets no more than twice the time limit by default', code == 2 and 'BASE timeout' in out)
    code, out, rows = run(dict(spec, baseline=['tests/slow.py', '1.5'], mutants=[], timeout=3, escalate_timeout=1))
    check('the baseline runs under escalate_timeout when the spec sets it', code == 2 and 'BASE timeout' in out)
    code, out, rows = run(dict(spec, mutants=[survivor], timeout=1, escalate_timeout=1, escalate=[['tests/slow.py', '1.5']]))
    check('escalate_timeout limits escalation', 'TIMEOUT-WIDE' in out)
    code, out, rows = run({k: v for k, v in dict(spec, mutants=[survivor]).items() if k != 'escalate'})
    check('says when survivors were not escalated because escalate is missing', code == 0
          and 'no escalate selection' in out)
    code, out, rows = run({k: v for k, v in dict(spec, mutants=[dict(survivor, select=['tests/near.py'])]).items()
                           if k != 'select'}, '--no-escalate')
    check('needs no default select when every mutant has its own', code == 0 and 'SURVIVED' in out)
    code, out, rows = run({k: v for k, v in dict(spec, mutants=[survivor]).items() if k != 'escalate'}, '--no-escalate')
    check('says nothing about a missing escalate under --no-escalate', code == 0 and 'no escalate selection' not in out)
    check('prints the out folder before the baseline', out.splitlines()[0].startswith('out '))

    code, out, rows = run(dict(spec, baseline=['tests/reads.py'], mutants=[], timeout=20))
    check('a test that reads stdin gets an empty stdin and does not hang', code == 0 and 'BASE green' in out
          and rows[0]['secs'] < 10)

    with open(os.path.join(root, 'outside.py'), 'w') as f:
        f.write('X = 1\n')
    for label, name in (('a path that climbs out of root', '../outside.py'),
                        ('an absolute path outside root', os.path.join(root, 'outside.py'))):
        code, out, rows = run(dict(spec, mutants=[{'name': 'escape', 'file': name, 'edits': [['X = 1', 'X = 2']]}]))
        with open(os.path.join(root, 'outside.py')) as f:
            check(f'refuses {label}, and writes nothing', code != 0 and 'plain path relative to root' in out
                  and f.read() == 'X = 1\n')

    os.link(os.path.join(root, 'outside.py'), os.path.join(repo, 'linked.py'))
    code, out, rows = run(dict(spec, mutants=[{'name': 'linked', 'file': 'linked.py', 'edits': [['X = 1', 'X = 2']]}]))
    with open(os.path.join(root, 'outside.py')) as f:
        check('refuses a file with a second hard link, and writes nothing', code != 0 and 'hard link' in out
              and f.read() == 'X = 1\n')
    os.remove(os.path.join(repo, 'linked.py'))

    with open(os.path.join(repo, 'a__b.py'), 'w') as f:
        f.write('A = 1\n')
    os.makedirs(os.path.join(repo, 'a'), exist_ok=True)
    with open(os.path.join(repo, 'a', 'b.py'), 'w') as f:
        f.write('B = 1\n')
    both = [{'name': 'flat', 'file': 'a__b.py', 'edits': [['A = 1', 'A = 2']]},
            {'name': 'nested', 'file': 'a/b.py', 'edits': [['B = 1', 'B = 2']]}]
    # No test imports a__b.py, a/b.py or the dotfiles below, so the setup mutant would stop each of these runs.
    # They test the backups, so they pass --no-setup.
    code, out, rows = run(dict(spec, mutants=both), '--no-escalate', '--no-setup')
    backup = os.path.join(root, 'out', 'backup')
    with open(os.path.join(backup, 'a__b.py')) as f, open(os.path.join(backup, 'a', 'b.py')) as g:
        check('keeps each backup under its own path', code == 0 and f.read() == 'A = 1\n' and g.read() == 'B = 1\n')
    check('marks the worktree clean after a normal run', os.path.exists(os.path.join(root, 'out', 'clean')))

    with open(os.path.join(repo, 'a', 'b.py'), 'w') as f:
        f.write('B = 1\nC = 3\n')
    code, out, rows = run(dict(spec, mutants=[dict(both[1], name='nested again')]), '--no-escalate', '--no-setup')
    with open(os.path.join(backup, 'a', 'b.py')) as f:
        check('reruns with the same --out after a file was edited on purpose', code == 0 and f.read() == 'B = 1\nC = 3\n')

    path = os.path.join(root, 'spec-kill9.json')
    hold = {'name': 'held', 'file': 'a/b.py', 'edits': [['B = 1', 'B = 2']], 'select': ['tests/slow.py', '120']}
    with open(path, 'w') as f:
        json.dump(dict(spec, mutants=[hold], timeout=300), f)
    killed = os.path.join(root, 'out-kill9')
    proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate', '--no-setup'], start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    seen, deadline = False, time.monotonic() + 90
    while time.monotonic() < deadline and not seen:
        with open(os.path.join(repo, 'a', 'b.py')) as f:
            seen = 'B = 2' in f.read()
        time.sleep(0.05)
    # Killing the whole group stands in for a kill -9 and leaves no test script running.
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=60)
    check('a kill -9 during a mutant leaves no clean marker', seen and not os.path.exists(os.path.join(killed, 'clean')))
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate', '--no-setup'], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    with open(os.path.join(killed, 'backup', 'a', 'b.py')) as f:
        check('refuses to overwrite the backup a killed run left', done.returncode != 0
              and 'ended with a mutant applied' in done.stdout + done.stderr and 'a/b.py' in done.stdout + done.stderr
              and f.read() == 'B = 1\nC = 3\n')
    with open(os.path.join(killed, 'backup', 'a', 'b.py')) as f, open(os.path.join(repo, 'a', 'b.py'), 'w') as g:
        g.write(f.read())
    quick = os.path.join(root, 'spec-kill9-quick.json')
    with open(quick, 'w') as f:
        json.dump(dict(spec, mutants=[dict(hold, select=['tests/near.py'])]), f)
    done = subprocess.run([sys.executable, SCRIPT, quick, '--out', killed, '--no-escalate', '--no-setup'], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    check('reruns once the worktree matches the backup a killed run left', done.returncode == 0)

    # .x.tmp is shaped like a temporary file, .clean is the name an earlier version gave the marker,
    # and .d.py guards against a filter that skips every dotfile.
    for name in ('.d.py', '.x.tmp', '.clean'):
        with open(os.path.join(repo, name), 'w') as f:
            f.write('V = 1\n')
        dotted = os.path.join(root, 'out-dot' + name)
        hidden = {'name': 'hidden', 'file': name, 'edits': [['V = 1', 'V = 2']], 'select': ['tests/slow.py', '120']}
        path = os.path.join(root, 'spec-dot.json')
        with open(path, 'w') as f:
            json.dump(dict(spec, mutants=[hidden], timeout=300), f)
        proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', dotted, '--no-escalate', '--no-setup'], start_new_session=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        seen, deadline = False, time.monotonic() + 90
        while time.monotonic() < deadline and not seen:
            with open(os.path.join(repo, name)) as f:
                seen = 'V = 2' in f.read()
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=60)
        with open(path, 'w') as f:
            json.dump(dict(spec, mutants=[dict(hidden, select=['tests/near.py'])]), f)
        done = subprocess.run([sys.executable, SCRIPT, path, '--out', dotted, '--no-escalate', '--no-setup'], capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        with open(os.path.join(dotted, 'backup', name)) as f:
            check(f'refuses to overwrite the backup a killed run left of {name}', seen and done.returncode != 0
                  and 'ended with a mutant applied' in done.stdout + done.stderr and f.read() == 'V = 1\n')
        os.remove(os.path.join(repo, name))

    # A kill while the backups are being written, forced by making os.replace kill the process.
    torn = os.path.join(root, 'out-torn')
    path = os.path.join(root, 'spec-torn.json')
    with open(path, 'w') as f:
        json.dump(dict(spec, mutants=spec['mutants'][:1]), f)
    driver = ('import os, runpy, signal, sys\n'
              'os.replace = lambda *a: os.kill(os.getpid(), signal.SIGKILL)\n'
              'sys.argv = [sys.argv[1], sys.argv[2], "--out", sys.argv[3], "--no-escalate"]\n'
              'runpy.run_path(sys.argv[0], run_name="__main__")\n')
    first = subprocess.run([sys.executable, '-c', driver, SCRIPT, path, torn], capture_output=True, stdin=subprocess.DEVNULL)
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', torn, '--no-escalate'], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    check('reruns after a kill while the backups were being written', first.returncode == -signal.SIGKILL
          and done.returncode == 0)


    # A link planted between write_new's unlink and its open, so only O_EXCL and O_NOFOLLOW stop the write.
    # backup.writing carries a backup's bytes, so an open that follows the link changes the target even
    # without O_TRUNC, where the empty marker at clean would not.
    for name in ('clean', 'backup.writing'):
        raced = os.path.join(root, 'out-raced-' + name)
        os.makedirs(raced)
        target = os.path.join(root, 'precious-raced-' + name)
        with open(target, 'w') as f:
            f.write('precious\n')
        racer = ('import os, pathlib, runpy, sys\n'
                 'unlink, target, name = pathlib.Path.unlink, sys.argv[4], sys.argv[5]\n'
                 'def planted(self, missing_ok=False):\n'
                 '    unlink(self, missing_ok=missing_ok)\n'
                 '    if self.name == name:\n'
                 '        os.symlink(target, self)\n'
                 'pathlib.Path.unlink = planted\n'
                 'sys.argv = [sys.argv[1], sys.argv[2], "--out", sys.argv[3], "--no-escalate"]\n'
                 'runpy.run_path(sys.argv[0], run_name="__main__")\n')
        subprocess.run([sys.executable, '-c', racer, SCRIPT, path, raced, target, name], capture_output=True,
                       stdin=subprocess.DEVNULL)
        with open(target) as f:
            check(f'writes nothing through a link planted at {name} after write_new unlinks the path',
                  f.read() == 'precious\n')

    for name in ('clean', 'backup.writing'):
        planted = os.path.join(root, 'out-planted-' + name)
        os.makedirs(planted)
        target = os.path.join(root, 'precious-' + name)
        with open(target, 'w') as f:
            f.write('precious\n')
        os.symlink(target, os.path.join(planted, name))
        subprocess.run([sys.executable, SCRIPT, path, '--out', planted, '--no-escalate'], capture_output=True,
                       stdin=subprocess.DEVNULL)
        with open(target) as f:
            check(f'writes nothing through a link planted at {name} in --out', f.read() == 'precious\n'
                  and not os.path.islink(os.path.join(planted, name)))

    path = os.path.join(root, 'spec-kill-base.json')
    with open(path, 'w') as f:
        json.dump(dict(spec, baseline=['tests/slow.py', '120'], mutants=[both[1]], timeout=300), f)
    killed = os.path.join(root, 'out-kill-base')
    proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate', '--no-setup'], start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and not os.path.exists(os.path.join(killed, 'clean')):
        time.sleep(0.05)
    time.sleep(0.5)
    in_baseline = os.path.exists(os.path.join(killed, 'clean')) and proc.poll() is None
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=60)
    check('the kill lands during the baseline', in_baseline)
    with open(os.path.join(repo, 'a', 'b.py'), 'a') as f:
        f.write('D = 4\n')
    with open(path, 'w') as f:
        json.dump(dict(spec, mutants=[both[1]]), f)
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate', '--no-setup'], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    check('reruns after a run killed before its first mutant, once a file was edited', done.returncode == 0)

    path = os.path.join(root, 'spec-default.json')
    with open(path, 'w') as f:
        json.dump(dict(spec, mutants=spec['mutants'][:1]), f)
    # HOME points at the scratch folder, so the default folder is made there and not in the real ~/.cache.
    home = os.path.join(root, 'home')
    os.makedirs(home)
    outs = []
    for _ in range(2):
        done = subprocess.run([sys.executable, SCRIPT, path, '--no-escalate'], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=dict(os.environ, HOME=home))
        outs.append(done.stdout.splitlines()[0])
    check('without --out a rerun uses the same folder', outs[0] == outs[1] and outs[0].startswith('out '))
    folder = outs[0][len('out '):]
    check('without --out the folder is under the user cache, for the user alone',
          folder.startswith(os.path.realpath(os.path.join(home, '.cache', 'fast-mutation')) + os.sep)
          and stat.S_IMODE(os.stat(folder).st_mode) == 0o700)
    os.chmod(folder, 0o755)
    subprocess.run([sys.executable, SCRIPT, path, '--no-escalate'], capture_output=True, stdin=subprocess.DEVNULL,
                   env=dict(os.environ, HOME=home))
    check('a default folder found with looser permissions is made private again', stat.S_IMODE(os.stat(folder).st_mode) == 0o700)

    code, out, rows = run(dict(spec, mutants=[both[1]]), '--no-escalate', '--no-setup')
    code, out, rows = run(dict(spec, mutants=spec['mutants'][:1]), '--no-escalate')
    check('a clean run empties backup/ of an earlier spec\'s files', code == 0
          and not os.path.exists(os.path.join(root, 'out', 'backup', 'a', 'b.py'))
          and os.path.exists(os.path.join(root, 'out', 'backup', 'mod.py')))
    os.symlink(os.path.join(root, 'outside.py'), os.path.join(repo, 'leak.py'))
    code, out, rows = run(dict(spec, mutants=[{'name': 'leak', 'file': 'leak.py', 'edits': [['X = 1', 'X = 2']]}]))
    with open(os.path.join(root, 'outside.py')) as f:
        check('refuses a symlink inside root that points out, and writes nothing', code != 0 and 'must sit inside root' in out
              and f.read() == 'X = 1\n')
    os.remove(os.path.join(repo, 'leak.py'))
    for label, name in (('an absolute path inside root', os.path.join(repo, 'mod.py')), ('a path with ..', 'a/../mod.py')):
        code, out, rows = run(dict(spec, mutants=[{'name': 'odd', 'file': name, 'edits': [['return a + b', 'return a - b']]}]))
        with open(os.path.join(repo, 'mod.py')) as f:
            check(f'refuses {label}, and writes nothing', code != 0 and 'plain path relative to root' in out and f.read() == MOD)

    stub = os.path.join(root, 'stub-python')
    with open(stub, 'w') as f:
        f.write('#!/bin/sh\necho "$@" >> "$(dirname "$0")/stub-args"\necho "$PYTHONPATH" >> "$(dirname "$0")/stub-path"\n'
                'exit 0\n')
    os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
    code, out, rows = run({'root': repo, 'python': stub, 'baseline': ['tests'], 'select': ['tests'], 'mutants': []})
    with open(os.path.join(root, 'stub-args')) as f:
        asked, *ran = f.read().splitlines()
        check('asks the interpreter for its bytecode prefix before the baseline', 'sys.pycache_prefix' in asked)
        check('a spec with no runner key still runs pytest', code == 0 and ran and ran[0].startswith('-m pytest'))
    with open(os.path.join(root, 'stub-path')) as f:
        check('the pytest runner puts root first on PYTHONPATH too',
              f.readline().strip().split(os.pathsep)[0] == os.path.realpath(repo))
    # pytest exits 5 when it collects nothing. This stub does that only while mod.py raises on its first line.
    with open(stub, 'w') as f:
        f.write(f'#!/bin/sh\nhead -1 {os.path.join(repo, "mod.py")!r} | grep -q "setup mutant" && exit 5\nexit 0\n')
    code, out, rows = run({'root': repo, 'python': stub, 'baseline': ['tests'], 'select': ['tests'],
                           'mutants': [{'name': 'add subtracts', 'file': 'mod.py', 'edits': [['return a + b', 'return a - b']]}]})
    with open(os.path.join(repo, 'mod.py')) as f:
        check('a setup run that collects no tests stops with its own reason and a next step', code == 4
              and 'SETUP NO-TES' in out and 'collected no tests' in out and 'Point the baseline at tests that collect' in out
              and f.read() == MOD)

    slow_mutant = {'name': 'slow', 'file': 'mod.py', 'edits': [['return a + b', 'return a - b']], 'select': ['tests/slow.py', '120']}
    path = os.path.join(root, 'spec-term.json')
    with open(path, 'w') as f:
        json.dump(dict(spec, mutants=[slow_mutant], timeout=300), f)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', os.path.join(root, 'out-term'), '--no-escalate'],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        # A loaded machine can take a while to reach the mutant, so the wait is generous.
        seen, deadline = False, time.monotonic() + 90
        while time.monotonic() < deadline:
            with open(os.path.join(repo, 'mod.py')) as f:
                if 'a - b' in f.read():
                    seen = True
                    break
            time.sleep(0.05)
        proc.send_signal(sig)
        proc.wait(timeout=60)
        with open(os.path.join(repo, 'mod.py')) as f:
            check(f'{sig.name} during a mutant restores the file', seen and f.read() == MOD and proc.returncode == 128 + sig)

    # A Markdown runbook with CRLF line endings, whose sentence a plain test script pins by reading the file's bytes.
    with open(os.path.join(repo, 'run.md'), 'wb') as f:
        f.write(DOC)
    with open(os.path.join(repo, 'tests', 'doc.py'), 'w') as f:
        f.write(DOC_TEST)
    doc = dict(spec, baseline=[['tests/doc.py']], select=[['tests/doc.py']], escalate=None, mutants=[
        {'name': 'drop the pinned stop', 'file': 'run.md', 'edits': [['stops before it applies', 'stops after it applies']]},
        {'name': 'reword the title', 'file': 'run.md', 'edits': [['# Roll back', '# Undo']]},
        {'name': 'span two lines', 'file': 'run.md', 'edits': [['anything.\r\n\r\nUntil', 'anything. Until']]},
        {'name': 'lf where the file has crlf', 'file': 'run.md', 'edits': [['anything.\n\nUntil', 'x']]},
    ])
    code, out, rows = run(doc, '--no-escalate')
    by = {r['name']: r for r in rows}
    check('a Markdown mutant of a pinned sentence is caught', by['drop the pinned stop']['status'] == 'red'
          and by['drop the pinned stop']['failed'] == ['FAIL the stop is pinned'])
    check('a Markdown mutant no test pins survives, because its line endings stay CRLF',
          by['reword the title']['status'] == 'green' and 'SURVIVED' in out)
    check('an edit that spans lines matches the file\'s CRLF', by['span two lines']['status'] == 'red')
    check('an edit written with LF does not match a CRLF file', by['lf where the file has crlf']['status'] == 'not-applied')
    with open(os.path.join(repo, 'run.md'), 'rb') as f:
        check('the Markdown file is restored byte for byte after a caught and a surviving mutant', f.read() == DOC)
    with open(os.path.join(repo, 'latin.md'), 'wb') as f:
        f.write(b'caf\xe9\n')
    code, out, rows = run(dict(doc, mutants=[{'name': 'latin', 'file': 'latin.md', 'edits': [['caf', 'x']]}]),
                          '--no-escalate')
    with open(os.path.join(repo, 'latin.md'), 'rb') as f:
        check('a file that is not UTF-8 reads NOT-APPLIED and is left as it was',
              rows[1]['status'] == 'not-applied' and 'not UTF-8' in rows[1]['why'] and f.read() == b'caf\xe9\n')
    # A spec holding a non-ASCII edit, written as UTF-8 bytes, read under a locale whose encoding is not UTF-8.
    with open(os.path.join(repo, 'cafe.md'), 'wb') as f:
        f.write('caf\u00e9 au lait\n'.encode('utf-8'))
    path = os.path.join(root, 'spec-utf8.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(doc, baseline=[['tests/near.py']], select=[['tests/near.py']], mutants=[
            {'name': 'accent', 'file': 'cafe.md', 'edits': [['caf\u00e9', 'cafe']]}]), f, ensure_ascii=False)
    latin = dict(os.environ, LC_ALL='en_US.ISO8859-1', LANG='en_US.ISO8859-1', PYTHONUTF8='0')
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', os.path.join(root, 'out-utf8'), '--no-escalate'],
                          capture_output=True, text=True, env=latin, stdin=subprocess.DEVNULL, timeout=120)
    check('a spec is read as UTF-8 whatever the locale, so a non-ASCII edit applies',
          'SURVIVED' in done.stdout and 'accent' in done.stdout and 'NOT-APPLIED' not in done.stdout)
    crashing_doc = dict(doc['mutants'][1], select=[['tests/crash.py']])
    code, out, rows = run(dict(doc, mutants=[crashing_doc]), '--no-escalate')
    with open(os.path.join(repo, 'run.md'), 'rb') as f:
        check('the Markdown file is restored byte for byte after a run that crashed', rows[1]['status'] == 'red'
              and f.read() == DOC)
    path = os.path.join(root, 'spec-doc-int.json')
    with open(path, 'w') as f:
        json.dump(dict(doc, mutants=[dict(doc['mutants'][1], select=[['tests/slow.py', '120']])], timeout=300), f)
    proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', os.path.join(root, 'out-doc'), '--no-escalate'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    seen, deadline = False, time.monotonic() + 90
    while time.monotonic() < deadline:
        with open(os.path.join(repo, 'run.md'), 'rb') as f:
            if b'# Undo' in f.read():
                seen = True
                break
        time.sleep(0.05)
    proc.send_signal(signal.SIGINT)
    proc.wait(timeout=60)
    with open(os.path.join(repo, 'run.md'), 'rb') as f:
        check('Ctrl-C during a Markdown mutant restores the file byte for byte', seen and f.read() == DOC
              and proc.returncode == 128 + signal.SIGINT)

    code, out, rows = run(dict(spec, fail_pattern=r'add$'), '--only', 'add subtracts', '--no-escalate')
    check('reads failures with the spec\'s fail_pattern', rows[1]['status'] == 'red' and rows[1]['failed'] == ['add'])
    code, out, rows = run(dict(spec, mutants=spec['mutants'][:1], select=[['tests/near.py'], ['tests/far.py']]))
    check('runs every command of a selection and keeps each failure', code == 0
          and rows[1]['status'] == 'red' and rows[1]['failed'] == ['FAIL add'])

    # A script that exits before its last line, run by its test as a child process, the way this repository's own
    # tests run mutate.py. A raise added at the end of the file would never run.
    with open(os.path.join(repo, 'tool.py'), 'w') as f:
        f.write('import sys\nif __name__ == "__main__":\n    sys.exit(0)\n')
    with open(os.path.join(repo, 'tests', 'runs_tool.py'), 'w') as f:
        f.write('import subprocess, sys\ncode = subprocess.call([sys.executable, "tool.py"])\n'
                'print("ok   tool" if code == 0 else "FAIL tool")\nsys.exit(code)\n')
    code, out, rows = run(dict(spec, baseline=['tests/runs_tool.py'], select=['tests/runs_tool.py'], mutants=[
        {'name': 'tool fails', 'file': 'tool.py', 'edits': [['sys.exit(0)', 'sys.exit(1)']]}]), '--no-escalate')
    check('the setup mutant runs before a script exits, so a script its test runs as a child passes the check',
          code == 0 and 'SETUP ok' in out and rows[1]['status'] == 'red')
    with open(os.path.join(repo, 'tool.py')) as f:
        check('the script is restored after its setup mutant', f.read().startswith('import sys\n'))

    # A test that waits when mod.py cannot be imported, so the setup run is slow while the plain baseline is quick.
    with open(os.path.join(repo, 'tests', 'hangs.py'), 'w') as f:
        f.write('import sys, time\nsys.path.insert(0, ".")\ntry:\n    import mod\nexcept Exception:\n'
                '    time.sleep(float(sys.argv[1]))\n    sys.exit(1)\nprint("ok   imported")\n')
    code, out, rows = run(dict(spec, baseline=['tests/hangs.py', '10'], mutants=spec['mutants'][:1], timeout=1),
                          '--no-escalate')
    check('a setup run that times out stops with its own reason, not an import problem', code == 4
          and 'SETUP TIMEOUT' in out and 'timed out' in out and 'outside root' not in out)
    with open(os.path.join(repo, 'mod.py')) as f:
        check('mod.py is restored after a setup run that timed out', f.read() == MOD)

    path = os.path.join(root, 'spec-kill-setup.json')
    with open(path, 'w') as f:
        json.dump(dict(spec, baseline=['tests/hangs.py', '120'], mutants=spec['mutants'][:1], timeout=300), f)
    killed = os.path.join(root, 'out-kill-setup')
    proc = subprocess.Popen([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate'], start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    seen, deadline = False, time.monotonic() + 90
    while time.monotonic() < deadline and not seen:
        with open(os.path.join(repo, 'mod.py')) as f:
            seen = f.read().startswith('raise RuntimeError')
        time.sleep(0.05)
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=60)
    check('a kill -9 during a setup mutant leaves no clean marker', seen
          and not os.path.exists(os.path.join(killed, 'clean')))
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', killed, '--no-escalate'], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    with open(os.path.join(killed, 'backup', 'mod.py')) as f:
        check('a rerun after a kill -9 during a setup mutant refuses, and the backup keeps the original',
              done.returncode != 0 and 'ended with a mutant applied' in done.stdout + done.stderr and f.read() == MOD)
    shutil.copyfile(os.path.join(killed, 'backup', 'mod.py'), os.path.join(repo, 'mod.py'))

    code, out, rows = run(dict(spec, workers=4), '--no-escalate')
    check('says the script runner does not use workers', 'does not use them' in out)
    code, out, rows = run(dict(spec, runner='nose'))
    check('refuses an unknown runner', code != 0 and "runner must be 'pytest' or 'script'" in out)
    code, out, rows = run(dict(spec, select=[]))
    check('refuses an empty selection', code != 0 and 'names no command' in out)

# The OpenTofu spec in SKILL.md, run as written apart from its root and its tofu path. CI installs no tofu, so a
# stand-in that takes the same arguments and prints tofu test's output shape runs it everywhere, and the real tofu
# runs the spec's runner and fail_pattern on a module with no providers wherever tofu is on PATH.
SKILL = os.path.join(HERE, '..', 'skills', 'fast-mutation', 'SKILL.md')
# newline='' keeps a CR as it stands, so a block with CRLF endings, which bash reads as part of the line it ends,
# fails the pin below rather than reading as the pinned block.
with open(SKILL, encoding='utf-8', newline='') as f:
    skill_text = f.read()
TOFU_SPEC = json.loads(next(b.split('```')[0] for b in skill_text.split('```json\n')[1:] if '-chdir=' in b))
TOFU_SECTION = skill_text.split("## An OpenTofu module's tests\n")[1].split('\n## ')[0]
SAFETY = skill_text.split('\n## Safety\n')[1].split('\n## ')[0]
TRUST = 'the_role_trusts_drift_yml_on_main_in_its_drift_environment_alone_and_holds_one_policy'
TRUST_MESSAGE = 'The drift role does not trust drift.yml on main in the shadow-drift environment alone.'
# Real tofu prints each run block's verdict on stdout, and each failed assertion's Error line and error_message on
# stderr.
STAND_IN = '''import json, os, sys
args = sys.argv[1:]
for a in args:
    if a.startswith('-chdir='):
        os.chdir(a[len('-chdir='):])
if [a for a in args if not a.startswith('-chdir=')] != ['test', '-no-color']:
    print('Error: the stand-in takes -chdir=<folder> test -no-color')
    sys.exit(1)
with open('checks.json') as f:
    checks = json.load(f)
results = []
for name, path, needle, message in checks:
    with open(path) as f:
        results.append((name, needle in f.read(), message))
bad = sum(not ok for _, ok, _ in results)
print('tests/module.tftest.hcl... ' + ('fail' if bad else 'pass'))
for name, ok, message in results:
    print('  run "%s"... %s' % (name, 'pass' if ok else 'fail'))
    if not ok:
        print('\\nError: Test assertion failed\\n\\n' + message, file=sys.stderr)
print('\\n%s! %d passed, %d failed.' % ('Failure' if bad else 'Success', len(results) - bad, bad))
sys.exit(1 if bad else 0)
'''
DRIFT = 'resource "x" {\n  aud = "sts.amazonaws.com"\n  message_retention_seconds = 1209600\n}\n'
TINY = 'variable "days" {\n  type = number\n}\n\noutput "seconds" {\n  value = var.days * 86400\n}\n'
TINY_TEST = ('run "two_days_are_172800_seconds" {\n  command = plan\n  variables {\n    days = 2\n  }\n  assert {\n'
             '    condition     = output.seconds == 172800\n    error_message = "Two days are not 172,800 seconds."\n'
             '  }\n}\n')


def mutate(spec, out, *args):
    path = out + '.json'
    with open(path, 'w') as f:
        json.dump(spec, f)
    # A home inside the temporary folder, and no AWS setting, so a real tofu writes and reads nothing of the user's.
    env = {k: v for k, v in os.environ.items() if not k.startswith('AWS_')}
    env.update(HOME=os.path.dirname(out), AWS_EC2_METADATA_DISABLED='true')
    done = subprocess.run([sys.executable, SCRIPT, path, '--out', out, *args], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120, env=env)
    rows = []
    if os.path.exists(os.path.join(out, 'results.jsonl')):
        with open(os.path.join(out, 'results.jsonl')) as f:
            rows = [json.loads(line) for line in f]
    return done.returncode, done.stdout + done.stderr, rows


# The bash block, pinned byte for byte. Every tofu and mutate.py command in it runs under env -i with only the scratch
# settings, init runs without the backend, and nothing it runs writes outside /path/to/scratch. Four rounds of review
# each found a shell form that a check parsing the block misread, such as a comment or a doubled backslash that ends a
# continued command, a redirect, an argument after the program, or a loop that rebinds PATH. So any edit to the
# block, safe or not, fails here until this copy changes with it, and whoever reviews that change reads the new block.
TOFU_BASH_PINNED = (
    'mkdir -p /path/to/scratch/copy /path/to/scratch/home\n'
    'git -C <checkout> archive <head> | tar -x -C /path/to/scratch/copy\n'
    'for m in infra/modules/drift infra/modules/bootstrap infra/test/bootstrap; do\n'
    '  env -i PATH="$PATH" HOME=/path/to/scratch/home AWS_EC2_METADATA_DISABLED=true \\\n'
    '    AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \\\n'
    '    tofu -chdir=/path/to/scratch/copy/$m init -backend=false -input=false\n'
    'done\n'
    'env -i PATH="$PATH" HOME=/path/to/scratch/home AWS_EC2_METADATA_DISABLED=true \\\n'
    '  AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \\\n'
    '  python3 <this skill>/scripts/mutate.py spec.json --out /path/to/scratch/run1\n')


TEAM = sorted(glob.glob(os.path.join(HERE, '..', 'agents', 'team-*.md')))
ROLE_COUNT = len(re.findall(r'^\s*"slug":\s*"', open(os.path.join(HERE, '..', 'scripts', 'gen_team.py'), encoding='utf-8').read(),
                            re.M))
AGENT_TOFU = ("For `tofu test`, mutate only a suite that section's three checks allow and whose tests you would run as they stand, and run every `tofu` and `mutate.py` "
              "command, a baseline rerun by hand included, under the `env -i` settings it gives rather than the command above.")
# The JSON spec, pinned byte for byte too, because it names the commands mutate.py runs under the block above's env -i
# and the root it mutates.
TOFU_JSON_PINNED = r'''{
  "runner": "script",
  "root": "/path/to/scratch/copy",
  "python": "/path/to/tofu",
  "fail_pattern": "^\\s*run \"[^\"]+\"\\.\\.\\. fail$|^Error: .*",
  "baseline": [["-chdir=infra/modules/drift", "test", "-no-color"],
               ["-chdir=infra/modules/bootstrap", "test", "-no-color"],
               ["-chdir=infra/test/bootstrap", "test", "-no-color"]],
  "select": ["-chdir=infra/modules/drift", "test", "-no-color"],
  "escalate": [["-chdir=infra/modules/bootstrap", "test", "-no-color"],
               ["-chdir=infra/test/bootstrap", "test", "-no-color"]],
  "mutants": [
    {"name": "the role trusts any audience", "file": "infra/modules/drift/main.tf",
     "edits": [["= \"sts.amazonaws.com\"", "= \"sts.example.com\""]]},
    {"name": "the dead-letter queue keeps a page one day", "file": "infra/modules/drift/main.tf",
     "edits": [["message_retention_seconds = 1209600", "message_retention_seconds = 86400"]]}
  ]
}
'''
# The section holds no other block, so no second set of commands can arrive unread. Telling a command from a harmless
# snippet took a pattern that each review round got past, so a line that Markdown could draw as a block fails here even
# when it is harmless. It reads fences, lines indented four spaces or a tab, quotes, and <pre> and <code>. Other HTML and
# a command written out in plain prose are left to review.
TOFU_PROSE = TOFU_SECTION
for block in ('```json\n' + TOFU_JSON_PINNED + '```\n', '```bash\n' + TOFU_BASH_PINNED + '```\n'):
    TOFU_PROSE = TOFU_PROSE.replace('\n' + block, '\n', 1)
MARK = r'(?:[-*+]|\d+[.)])'
BLOCK_LINE = re.compile(rf'```|~~~|^(?: {{4}}| {{0,3}}\t)|^\s*(?:{MARK}\s+)*>|^\s*(?:{MARK}\s+)*{MARK}(?: *\t| {{5,}})|<(?:pre|code)\b', re.I)
refused = [line for line in TOFU_PROSE.split('\n') if BLOCK_LINE.search(line)]
for line in refused:
    print('     reads as a code block or a quote:', line[:120])
check("the OpenTofu section's only code blocks are the JSON spec and the bash block this test pins; change the pin with "
      "either one, indent a nested list three spaces, and write a quote as prose",
      '\n```json\n' + TOFU_JSON_PINNED + '```\n' in TOFU_SECTION and '\n```bash\n' + TOFU_BASH_PINNED + '```\n' in TOFU_SECTION
      and '\r' not in TOFU_SECTION and not refused)
# A span that is only `tofu test` or `mutate.py` names the program. Anything more could be copied and run outside env -i.
spans = [s[1] for s in re.findall(r'(`+)(.+?)(?<!`)\1(?!`)', TOFU_PROSE, re.S)]
refused = [s for s in spans if s not in ('tofu test', 'mutate.py') and re.search(r'''tofu[-_.\w]*["')}]*\s+\S|mutate\.py''', s)]
for span in refused:
    print('     a command a reader could run outside env -i:', span[:120])
check("the OpenTofu section's inline code holds no tofu or mutate.py command; name the subcommand or the flag alone, as "
      "`-filter=tests/<file>.tftest.hcl` does, and put a .tofu file name in a span of its own, or change this check for a command that has to hold one",
      not refused)
check("the OpenTofu section runs up to the next one, so no heading inside it ends what these checks read",
      skill_text.split("## An OpenTofu module's tests\n")[1][len(TOFU_SECTION):].startswith('\n## A sentence a test pins in a document\n'))


def lacking(text, sentences):
    """The pinned sentences that text does not hold, each printed, so a rewording shows which pin to change with it."""
    missing = [s for s in sentences if s not in text]
    for s in missing:
        print('     the section lacks this pinned text:', s)
    return missing


check("the OpenTofu section mutates only a suite in which every run block plans and every provider is mocked",
      not lacking(TOFU_SECTION, (
          '**Mutate a suite only when every `run` block plans, every provider is mocked and every command runs '
          'under `env -i`.**',
          "for every module the spec's baseline and `escalate` commands run",
          '1. **Every `run` block in every test file says `command = plan`.** A block with no `command` line '
          'applies. A plan creates no resource and runs no provisioner, and an apply can do both.',
          'A suite whose blocks apply, even against mocks, is not mutated this way.',
          'Read every test file the module runs to confirm it. `rg --files -uu -L --max-depth 1 <module folder> '
          "<module folder>/tests | rg '\\.(tftest|tofutest)\\.(hcl|json)$'` lists them, since `tofu test` reads both "
          'folders and both kinds of file, and no command here passes `-test-directory`. Where the module has no '
          '`tests` folder, it prints an error for that folder and still lists the rest.',
          '2. **Every provider a run uses is mocked.** A plan still reads every data source, and a data source '
          'through a real provider can write or run a program, such as an `http` one that posts or an `external` '
          'one. Mutate a suite only when it meets all six rules below, read after `init`.',
          '1. **Every configuration file is a plain `.tf` file.** `jq -r \'.Modules[] | "<module folder>/" + .Dir\' '
          '<module folder>/.terraform/modules/modules.json` lists the folder of every module a run reaches: the '
          'module itself and its children, with a registry module under the hidden `.terraform/modules` folder. '
          "Where `init` wrote no such file, read the module's own folder. In each of those folders, `rg --files "
          "-uu -L --max-depth 1 <folder> | rg '\\.tofu$|\\.(tf|tofu)\\.json$|(^|[/_])override\\.tf$'` has to print "
          'nothing. OpenTofu ignores `versions.tf` when `versions.tofu` sits beside it, and an override file '
          'replaces entries of the others, so a reader could check a block that OpenTofu does not use. A `.tofu` '
          'file with no `.tf` file beside it is refused too, so that the searches below read one kind of file. A '
          'JSON file can write a key in a form that no search of its text matches.',
          '2. **No child module declares a provider block of its own**, because a test file cannot mock it. In '
          "each of those folders, `rg -n -a -uu -L --max-depth 1 -g '*.tf' -w 'provider|alias|required_providers' "
          '<folder>` prints every line that holds a provider block, an alias or a `required_providers` block, '
          'since HCL has no escape for a block type or an argument name. `--max-depth 1` keeps the search to the '
          'files OpenTofu reads in that folder, and `-a` reads a file that holds a zero byte, which `rg` otherwise '
          'skips.',
          '3. **The module under test names every provider the lock file lists.** `rg -a -w provider <module '
          'folder>/.terraform.lock.hcl` prints the full source address of every provider the module and its child '
          'modules use, including one no block declares, such as `registry.opentofu.org/hashicorp/http`. The '
          "module under test's own `required_providers` block has to name every one of them, compared in full. "
          'Where it lacks one, add the entry to the copy and run `init` again. Where `init` succeeded and wrote no '
          'lock file, the module uses no provider but the built-in one. A `source` that leaves out the host means '
          '`registry.opentofu.org`, so `hashicorp/http` names that address and not '
          '`registry.terraform.io/hashicorp/http`, which the lock file lists as a provider of its own. A '
          '`required_providers` entry with no `source` means `hashicorp/<name>` on that same host, except '
          '`terraform`, which means the built-in provider. No two entries of the block give one address, each '
          'written out in full. OpenTofu only warns `Duplicate required provider`, and an alias under either name '
          'then stays real in some runs and not in others, so a clean baseline does not show it. A provider the '
          'module under test does not name, such as one only a child module uses, can stay real under every mock.',
          '4. **Every test file mocks each of those names.** A `mock_provider` replaces a provider by the name the '
          'module under test gives it, and a child module takes that mock whatever name the child gives the same '
          'source address. So a module that declares `web = { source = "hashicorp/http" }` needs `mock_provider '
          '"web"`, and a mock named `http` leaves that provider real. Every test file declares a `mock_provider` '
          'with each name and no alias, and one more for each alias the module under test declares, used or not. '
          'Where a test file lacks one, add it in the copy. Every `provider` block in the module under test is '
          'labelled with a name its `required_providers` block gives, or `terraform`, and the mock of its alias '
          'takes that same name. OpenTofu treats any other label as a second name for a provider, which can stay '
          'real under these mocks. An alias nothing uses still needs its mock, so that this check does not depend '
          'on finding every use of an alias.',
          '5. **No test file brings in a provider another way.** It declares no `provider` block of its own. No '
          '`run` block sets `providers`, because a provider its map leaves out runs for real under its mock. No '
          "`run` block names a setup module in a `module` block, because a setup module's providers take their "
          "mocks by the setup module's own names, which this check does not read.",
          '6. **Every test file mocks the built-in `terraform` provider too.** A `terraform_remote_state` data '
          'source reads through it, the lock file leaves it out, and no search finds every way to spell such a '
          'read. So every test file in the copy declares `mock_provider "terraform" {}` with no alias, added in '
          "the copy where the repository's file lacks one, and one more for each alias the module under test gives "
          'a `provider "terraform"` block. The mock replaces whatever the module under test names `terraform`, so '
          "that module's own `required_providers` block gives the name `terraform` no other source. Every other "
          'name in that block has a source the lock file lists, compared in full. The lock file never lists the '
          'built-in provider, so this refuses a second name for it however its address is spelled, and a read '
          "through a second name stays real, a child module's included. A child module may use any names, because "
          'it takes the mocks by source address. The mock is harmless where no module reads remote state. It gives '
          'a read no `outputs`, so a run that reads them fails until a `mock_data "terraform_remote_state"` block '
          'gives them, and a red baseline stops the runner before any mutant. A read wrapped in `try()` or a null '
          'check takes its fallback instead, and the baseline stays green, so a mutant of code behind that read is '
          'judged against the fallback unless `mock_data` gives the read its outputs.',
          'A mutant of a `.py` file the module reads needs `--no-setup`, because `tofu` imports no Python, so the '
          "runner's setup mutant would stop the run with exit code 4.",
          'Between the `init` loop and `mutate.py`, add `mock_provider "terraform" {}` to each test file in the '
          'copy that lacks one, as the second check below says.',
          'The checks read the files as they stand before any mutant, so a mutant edits no test file and adds no '
          'data source.',
          'It also adds or changes no `required_providers` block, module `source`, `providers` map of a `module` '
          'block, `provider` block, `provider` argument, `command` line or call to a provider-defined function. It '
          'adds no call to a function that reads a file, such as `file()`, and changes no path or pattern that '
          'such a function reads.',
          'For the drift module and both callers, every `run` block in the four test files says `command = plan`, '
          'and each lock file lists `registry.opentofu.org/hashicorp/aws` alone.',
          'No module reads a `terraform_remote_state` data source, calls a provider-defined function or ships a '
          'provider, and each suite stays green with `mock_provider "terraform" {}` added to its test files.',
          "No check stops the code of a module or its tests from reading a file, or a provider's program from "
          'running.',
          "A mock does not stop a provider's program from starting. `tofu test` starts every provider the lock "
          'file lists on every run, and a mock only keeps it from being configured, so it is given no credentials.',
          "A call to a provider-defined function, such as `provider::aws::arn_parse`, runs that program's own code "
          'as well.',
          'A provider the repository ships starts the same way, whether from a `terraform.d/plugins` folder, which '
          '`init` marks `(unauthenticated)`, or from a tracked `.terraform` folder whose hash the lock file holds, '
          'which `init` reuses with no mark, and either can be a symbolic link.',
          "`git -C <checkout> ls-tree -rz --name-only <head> | LC_ALL=C tr '\\0' '\\n' | rg -i "
          "'(^|/)(\\.terraform|terraform\\.d)(/|$)'` lists every such path in the commit the copy is taken from, a "
          'link included, in any letter case, since macOS opens `Terraform.D` as `terraform.d`.',
          'A run that times out is killed outright. That run, or one that crashes `tofu`, such as a test that '
          'reaches an `import` block, can leave provider processes running, which `pgrep -fl terraform-provider` '
          'lists.',
          'A `file()` or `fileset()` call, a symbolic link or a module `source` that climbs out of the copy can '
          'read any file the reader can, a credentials file included, and a failed assertion or an error prints '
          'what it read.',
          'The `env -i` settings keep credentials out of the environment, not out of reach, and `tofu test`, like '
          "every suite this skill drives, runs with the reader's own file access.",
          'No search bounds this, since a path built from `path.module` and `..` reaches the same files.',
          'So mutate only a module whose tests the reader would run as they stand.',
          'Every `required_providers` block of the modules those runs reach names it `aws`, and each test file '
          'mocks `aws`.',
          'No child module declares a provider block, no module declares an alias or has a `.tofu`, JSON or '
          'override file, and no test file declares a `provider` block, a setup module or a `providers` map.',
          'A provider block that names its own credentials, such as a literal `access_key`, wins over the '
          'environment.',
          '3. **Every `tofu` and `mutate.py` command runs under the `env -i` settings in the bash block**, `init` and a '
          'baseline rerun by hand included.',
          'The settings cover AWS alone.',
          "`git` still asks the macOS keychain, and `ssh` still reads the account's own `~/.ssh`, so `init` can still fetch a "
          'private module source.')))
check("each role agent mutates a tofu test suite only as the section allows, with every command under env -i",
      len(TEAM) == ROLE_COUNT > 0 and all(AGENT_TOFU in open(f, encoding='utf-8').read() for f in TEAM))
check("the Safety section limits a tofu test suite to plans with mocked providers, every command under env -i",
      'safe to mutate only when every `run` block plans, every provider is mocked and every command runs under the `env -i` settings, '
      "as `## An OpenTofu module's tests` says. Like any suite the runner drives, it reads files and starts programs with the reader's own access, so "
      'mutate only a module whose tests the reader would run as they stand.' in SAFETY)
SECURITY = ' '.join(open(os.path.join(HERE, '..', 'SECURITY.md'), encoding='utf-8').read().split())
check("SECURITY.md puts what a repository's own tests read or start out of scope, and says why",
      "Out of scope is what a repository's own tests read or start with the runner's file access, such as a `file()` call "
      "in an OpenTofu module, a mocked provider's program and the provider-defined functions it runs, or a provider the "
      'repository ships, since the skill drives only tests the owner would run as they stand, with mutants that add or '
      'change no path a module reads.' in SECURITY)

with tempfile.TemporaryDirectory() as root:
    copy = os.path.join(root, 'copy')
    checks = {'infra/modules/drift': [[TRUST, 'main.tf', '= "sts.amazonaws.com"', TRUST_MESSAGE]],
              'infra/modules/bootstrap': [['the_drift_role_is_named', '../drift/main.tf', 'resource "x"', 'unnamed']],
              'infra/test/bootstrap': [['the_drift_module_plans', '../../modules/drift/main.tf', 'aud =', 'no plan']]}
    for folder, held in checks.items():
        os.makedirs(os.path.join(copy, folder))
        with open(os.path.join(copy, folder, 'checks.json'), 'w') as f:
            json.dump(held, f)
    with open(os.path.join(copy, 'infra/modules/drift/main.tf'), 'w') as f:
        f.write(DRIFT)
    # A shell script, as tofu is no Python file, so a runner that ran the program under Python would fail here too.
    with open(os.path.join(root, 'stand_in.py'), 'w') as f:
        f.write(STAND_IN)
    stand_in = os.path.join(root, 'tofu')
    with open(stand_in, 'w') as f:
        f.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, os.path.join(root, 'stand_in.py')))
    os.chmod(stand_in, 0o755)
    code, out, rows = mutate(dict(TOFU_SPEC, root=copy, python=stand_in), os.path.join(root, 'out'))
    by = {r['name']: r for r in rows if not r.get('escalated')}
    wide = {r['name']: r for r in rows if r.get('escalated')}
    check('the OpenTofu spec in SKILL.md runs its python key as a program, with a green baseline of three modules',
          code == 0 and by['BASE']['summary'] == '3 command(s), 0 failure(s)')
    check("the OpenTofu spec's fail_pattern names the failing run block, then its Error line",
          by['the role trusts any audience']['status'] == 'red'
          and by['the role trusts any audience']['failed'] == ['run "%s"... fail' % TRUST, 'Error: Test assertion failed'])
    check("the OpenTofu spec's survivor re-runs against the callers' tests and survives them",
          by['the dead-letter queue keeps a page one day']['status'] == 'green'
          and wide['the dead-letter queue keeps a page one day']['status'] == 'green'
          and wide['the dead-letter queue keeps a page one day']['summary'] == '2 command(s), 0 failure(s)'
          and 'SURVIVED-ALL' in out and 'scope=full (script runner, no coverage map)' in out)
    with open(os.path.join(copy, 'infra/modules/drift/main.tf')) as f:
        check("the OpenTofu spec's module file is restored", f.read() == DRIFT)
    unpatterned = {k: v for k, v in TOFU_SPEC.items() if k != 'fail_pattern'}
    code, out, rows = mutate(dict(unpatterned, root=copy, python=stand_in, mutants=TOFU_SPEC['mutants'][:1]),
                             os.path.join(root, 'out-plain'), '--no-escalate')
    check("without fail_pattern a tofu failure is named by the last line of its stderr, the assertion's error message",
          rows[1]['status'] == 'red'
          and rows[1]['failed'] == ['-chdir=infra/modules/drift test -no-color: ' + TRUST_MESSAGE])

    tofu = shutil.which('tofu')
    if not tofu:
        print('skip tofu is not on PATH, so the spec did not run against the real tofu')
    else:
        os.makedirs(os.path.join(root, 'tiny', 'mod', 'tests'))
        with open(os.path.join(root, 'tiny', 'mod', 'main.tf'), 'w') as f:
            f.write(TINY)
        with open(os.path.join(root, 'tiny', 'mod', 'tests', 'mod.tftest.hcl'), 'w') as f:
            f.write(TINY_TEST)
        command = ['-chdir=mod', 'test', '-no-color']
        real = dict(TOFU_SPEC, root=os.path.join(root, 'tiny'), python=tofu, baseline=command, select=command,
                    mutants=[{'name': 'a day is one second longer', 'file': 'mod/main.tf',
                              'edits': [['var.days * 86400', 'var.days * 86401']]},
                             {'name': 'the type is any', 'file': 'mod/main.tf',
                              'edits': [['type = number', 'type = any']]},
                             {'name': 'the module no longer parses', 'file': 'mod/main.tf',
                              'edits': [['value = var.days * 86400', 'value = ']]}])
        code, out, rows = mutate(real, os.path.join(root, 'out-real'), '--no-escalate')
        by = {r['name']: r for r in rows}
        check("the real tofu reads a green baseline under the OpenTofu spec's runner and fail_pattern",
              code == 0 and by['BASE']['status'] == 'green')
        check("the real tofu's failing run block and its Error line are named by the OpenTofu spec's fail_pattern",
              by['a day is one second longer']['status'] == 'red'
              and by['a day is one second longer']['failed'] == ['run "two_days_are_172800_seconds"... fail',
                                                                 'Error: Test assertion failed'])
        check('the real tofu lets a mutant its test cannot see survive', by['the type is any']['status'] == 'green')
        check("the OpenTofu spec's fail_pattern names the Error line of a module that no longer parses",
              by['the module no longer parses']['status'] == 'red'
              and by['the module no longer parses']['failed'] == ['Error: Invalid expression'])
        coloured = ['-chdir=mod', 'test']
        code, out, rows = mutate(dict(real, baseline=coloured, select=coloured, mutants=real['mutants'][:1]),
                                 os.path.join(root, 'out-colour'), '--no-escalate')
        check('without -no-color the real tofu still fails the mutant, and the pattern names no run block',
              rows[1]['status'] == 'red' and not any(x.startswith('run "') for x in rows[1]['failed']))
        unpatterned = {k: v for k, v in real.items() if k != 'fail_pattern'}
        code, out, rows = mutate(dict(unpatterned, mutants=real['mutants'][:1]), os.path.join(root, 'out-plain'),
                                 '--no-escalate')
        check("without fail_pattern the real tofu's caught mutant is named by its assertion's error message, from stderr",
              rows[1]['status'] == 'red'
              and rows[1]['failed'] == ['-chdir=mod test -no-color: Two days are not 172,800 seconds.'])

# An editable install. A checkout's virtualenv holds a .pth line that puts the checkout's own source on the path,
# and a review lens runs the skill in an archive copy of that checkout with the checkout's interpreter.
EDITABLE_TEST = '''import sys
from pkg.mod import add
from tests.support import WANT
print(('ok   ' if add(2, 3) == WANT else 'FAIL ') + 'add')
sys.exit(add(2, 3) != WANT)
'''
FINDER = '''import importlib.util, sys
class Finder:
    @classmethod
    def find_spec(cls, name, path=None, target=None):
        if name == 'pkg':
            return importlib.util.spec_from_file_location('pkg', {pkg!r} + '/__init__.py',
                                                          submodule_search_locations=[{pkg!r}])
        return None
sys.meta_path.append(Finder)
'''
with tempfile.TemporaryDirectory() as root:
    root = os.path.realpath(root)
    venv = os.path.join(root, 'venv')
    subprocess.run([sys.executable, '-m', 'venv', '--without-pip', venv], check=True)
    py = os.path.join(venv, 'bin', 'python')
    site = subprocess.run([py, '-c', 'import sysconfig; print(sysconfig.get_paths()["purelib"])'], capture_output=True,
                          text=True, check=True).stdout.strip()

    def editable(layout, finder=False):
        """A checkout whose package sits under layout/, installed editable, and an archive copy of it.

        With finder, the .pth line imports a finder on sys.meta_path, the way setuptools installs one."""
        checkout, copy = os.path.join(root, layout + '-checkout'), os.path.join(root, layout + '-copy')
        os.makedirs(os.path.join(checkout, layout, 'pkg'))
        os.makedirs(os.path.join(checkout, 'tests'))
        for path, text in ((f'{layout}/pkg/__init__.py', ''), (f'{layout}/pkg/mod.py', MOD), ('tests/__init__.py', ''),
                           ('tests/support.py', 'WANT = 5\n'), ('tests/t.py', EDITABLE_TEST)):
            with open(os.path.join(checkout, path), 'w') as f:
                f.write(text)
        with open(os.path.join(site, '_editable_pkg.pth'), 'w') as f:
            f.write('import _editable_pkg_finder\n' if finder else os.path.join(checkout, layout) + '\n')
        if finder:
            with open(os.path.join(site, '_editable_pkg_finder.py'), 'w') as f:
                f.write(FINDER.format(pkg=os.path.join(checkout, layout, 'pkg')))
        shutil.copytree(checkout, copy)
        return checkout, copy, {'runner': 'script', 'root': copy, 'python': py, 'baseline': ['tests/t.py'],
                                'select': ['tests/t.py'], 'mutants': [
                                    {'name': 'add subtracts', 'file': f'{layout}/pkg/mod.py',
                                     'edits': [['return a + b', 'return a - b']]}]}

    out_dir = os.path.join(root, 'out')

    def run_copy(spec, *args, env=None, keep=False):
        path = os.path.join(root, 'spec.json')
        with open(path, 'w') as f:
            json.dump(spec, f)
        if not keep:
            shutil.rmtree(out_dir, ignore_errors=True)
        done = subprocess.run([sys.executable, SCRIPT, path, '--out', out_dir, '--no-escalate', *args],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120, env=env)
        rows = []
        if os.path.exists(os.path.join(out_dir, 'results.jsonl')):
            with open(os.path.join(out_dir, 'results.jsonl')) as f:
                rows = [json.loads(line) for line in f]
        return done.returncode, done.stdout + done.stderr, rows

    checkout, copy, spec = editable('src')
    code, out, rows = run_copy(spec)
    by = {r['name']: r for r in rows}
    check("in a copy of a checkout installed editable, the tests import the copy's src and its tests package",
          code == 0 and 'BASE green' in out and 'SETUP ok' in out)
    check('in a copy of a checkout installed editable, a mutant of src is caught',
          by.get('add subtracts', {}).get('status') == 'red' and by['add subtracts']['failed'] == ['FAIL add'])
    with open(os.path.join(copy, 'src', 'pkg', 'mod.py')) as f, open(os.path.join(checkout, 'src', 'pkg', 'mod.py')) as g:
        check('the copy is restored and the checkout is never written', f.read() == MOD and g.read() == MOD)
    code, out, rows = run_copy(spec, env=dict(os.environ, PYTHONPATH=os.path.join(checkout, 'src')))
    check("the copy's src comes ahead of an inherited PYTHONPATH that names the checkout's", code == 0
          and 'SETUP ok' in out and rows[1]['status'] == 'red')
    # With the checkout's .pth in place, a baseline that never imports pkg.mod must read as that, not as
    # Python finding it in the checkout: the search puts the copy's src first, as the tests do.
    with open(os.path.join(copy, 'tests', 'other.py'), 'w') as f:
        f.write('import sys\nsys.exit(0)\n')
    code, out, rows = run_copy(dict(spec, baseline=['tests/other.py'], select=['tests/other.py']))
    check("a baseline that never imports the file stops as that, though the checkout's install also holds it",
          code == 4 and 'no test it runs imports' in out and 'Python finds' not in out)
    # A module no test imports, named like the standard library's json, inside a package that resolves in root.
    with open(os.path.join(copy, 'src', 'pkg', 'json.py'), 'w') as f:
        f.write('X = 1\n')
    code, out, rows = run_copy(dict(spec, mutants=[{'name': 'x', 'file': 'src/pkg/json.py', 'edits': [['X = 1', 'X = 2']]}]))
    check("a file named like a standard-library module, which no test imports, is not read as found in the library",
          code == 4 and 'no test it runs imports' in out and 'Python finds' not in out)
    os.remove(os.path.join(copy, 'src', 'pkg', 'json.py'))
    # The same in a folder that is no package, where the only names are tools.json, in root, and json.
    os.makedirs(os.path.join(copy, 'tools'))
    with open(os.path.join(copy, 'tools', 'json.py'), 'w') as f:
        f.write('X = 1\n')
    code, out, rows = run_copy(dict(spec, mutants=[{'name': 'x', 'file': 'tools/json.py', 'edits': [['X = 1', 'X = 2']]}]))
    check("a file named like a standard-library module outside any package is not read as found in the library",
          code == 4 and 'no test it runs imports' in out and 'Python finds' not in out)
    shutil.rmtree(os.path.join(copy, 'tools'))

    # A layout the runner does not put on the path, so the copy's package stays hidden behind the checkout's.
    checkout, copy, spec = editable('lib')
    code, out, rows = run_copy(spec)
    check('the setup mutant stops a run whose tests import the mutated file from outside root', code == 4
          and 'SETUP GREEN' in out and 'setup mutant of lib/pkg/mod.py' in out and rows == []
          and 'add subtracts' not in out)
    check('the stop names where Python finds the module',
          f'Python finds pkg.mod at {os.path.join(checkout, "lib", "pkg", "mod.py")}, outside root' in out)
    check('a stop that found the module outside root says to set PYTHONPATH, and not to pass --no-setup',
          'first on PYTHONPATH' in out and '--no-setup would only hide this' in out
          and 'or pass --no-setup' not in out)
    with open(os.path.join(out_dir, 'results.txt')) as f:
        lines = f.read().splitlines()
    check('results.txt after exit 4 holds the BASE and SETUP lines and the reason', len(lines) == 3
          and lines[0].startswith('BASE green') and lines[1].startswith('SETUP GREEN') and 'outside root' in lines[2])
    code, out, rows = run_copy(dict(spec, mutants=[{'name': 'init', 'file': 'lib/pkg/__init__.py', 'edits': [['x', 'y']]}]))
    check("the stop names a package's __init__.py",
          code == 4 and f'Python finds pkg at {os.path.join(checkout, "lib", "pkg", "__init__.py")}, outside root' in out)
    # A module of the repository named like the standard library must not run in the search for the module.
    with open(os.path.join(copy, 'json.py'), 'w') as f:
        f.write('raise SystemExit("the repository\'s json.py ran")\n')
    code, out, rows = run_copy(spec, '--no-escalate')
    check("the search for the module runs no module of the repository", 'Python finds pkg.mod at' in out)
    os.remove(os.path.join(copy, 'json.py'))
    # With lib/ a package in the copy, lib.pkg.mod resolves inside root, and the search goes on to pkg.mod.
    with open(os.path.join(copy, 'lib', '__init__.py'), 'w') as f:
        f.write('')
    code, out, rows = run_copy(spec)
    check('the stop still names the module when the folder above the package is itself a package in root',
          code == 4 and f'Python finds pkg.mod at {os.path.join(checkout, "lib", "pkg", "mod.py")}, outside root' in out)
    os.remove(os.path.join(copy, 'lib', '__init__.py'))
    with open(os.path.join(copy, 'lib', 'pkg', 'mod.py')) as f:
        check('the setup mutant is restored byte for byte', f.read() == MOD)
    code, out, rows = run_copy(spec, '--no-setup')
    check('with --no-setup the same mutant survives, which is the trap the setup mutant catches',
          code == 0 and rows[1]['status'] == 'green' and 'SETUP' not in out)
    code, out, rows = run_copy(spec, keep=True)
    check("a run that stops at the setup mutant leaves no earlier run's results.jsonl in --out", code == 4 and rows == [])
    with open(os.path.join(out_dir, 'results.txt'), 'w') as f:
        f.write('BASE green from an earlier run\n')
    code, out, rows = run_copy(dict(spec, python=os.path.join(root, 'no-such-python')), keep=True)
    check("a run that crashes before its baseline leaves no earlier run's results.txt in --out",
          code != 0 and not os.path.exists(os.path.join(out_dir, 'results.txt')))

    checkout, copy, spec = editable('meta', finder=True)
    code, out, rows = run_copy(spec)
    check('the stop names where a finder on sys.meta_path, as setuptools installs one, finds the module', code == 4
          and f'Python finds pkg.mod at {os.path.join(checkout, "meta", "pkg", "mod.py")}, outside root' in out)

    # An interpreter whose standard library folder holds its site-packages, as a system Python's can:
    # a sitecustomize reports a fake stdlib folder and puts its site-packages on the path.
    checkout, copy, spec = editable('site')
    fake, custom = os.path.join(root, 'fake-stdlib'), os.path.join(root, 'custom')
    os.makedirs(os.path.join(fake, 'site-packages', 'pkg'))
    os.makedirs(custom)
    shutil.copy(os.path.join(checkout, 'site', 'pkg', 'mod.py'), os.path.join(fake, 'site-packages', 'pkg', 'mod.py'))
    open(os.path.join(fake, 'site-packages', 'pkg', '__init__.py'), 'w').close()
    with open(os.path.join(custom, 'sitecustomize.py'), 'w') as f:
        f.write(f'import sys, sysconfig\nsys.path.append({os.path.join(fake, "site-packages")!r})\n'
                f'paths = sysconfig.get_paths\nsysconfig.get_paths = lambda *a, **k: dict(paths(*a, **k), stdlib={fake!r})\n')
    os.remove(os.path.join(site, '_editable_pkg.pth'))
    code, out, rows = run_copy(dict(spec, python=sys.executable), env=dict(os.environ, PYTHONPATH=custom))
    check("the stop names an installed copy in a site-packages inside the standard library's folder", code == 4
          and f'Python finds pkg.mod at {os.path.join(fake, "site-packages", "pkg", "mod.py")}, outside root' in out)

# The signal functions run in a child, so the signals they ignore stay this process's own.
UNIT = '''import importlib.util, os, signal, sys
spec = importlib.util.spec_from_file_location('mutate', sys.argv[1])
mutate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mutate)
names = {s: s.name for s in mutate.STOP_SIGNALS}
print('stops', sorted(names.values()))
mutate.quiet_signals()
print('quiet', all(signal.getsignal(s) == signal.SIG_IGN for s in names))
for s in names:
    signal.signal(s, signal.SIG_DFL)
try:
    mutate.exit_on_signal(signal.SIGTERM, None)
except SystemExit as stop:
    print('exit', stop.code, all(signal.getsignal(s) == signal.SIG_IGN for s in names))
mutate._stopped = False
for s in names:
    signal.signal(s, signal.default_int_handler if s == signal.SIGINT else signal.SIG_DFL)
def defaults():
    for s in names:
        signal.signal(s, signal.default_int_handler if s == signal.SIGINT else signal.SIG_DFL)
defaults()
seen = []
def restore():
    seen.append(all(signal.getsignal(s) == signal.SIG_IGN for s in names))
    for s in names:
        os.kill(os.getpid(), s)
    seen.append(True)
mutate.finish(restore)
print('finish', seen == [True, True])
marker = lambda signum, frame: None
for s in names:
    signal.signal(s, marker)
mutate.finish(lambda: None)
print('handlers back', all(signal.getsignal(s) is marker for s in names))
def broken():
    raise OSError('disk full')
try:
    mutate.finish(broken)
except OSError:
    print('handlers back after a failed restore', all(signal.getsignal(s) is marker for s in names))
quiet, done = mutate.quiet_signals, []
def interrupted():
    raise SystemExit(143)
mutate.quiet_signals = interrupted
try:
    mutate.finish(lambda: done.append(True))
except SystemExit as stop:
    print('race', stop.code, done == [True])
mutate.quiet_signals, getsignal, done = quiet, signal.getsignal, []
def landed(sig):
    signal.getsignal = getsignal
    raise SystemExit(130)
signal.getsignal = landed
try:
    mutate.finish(lambda: done.append(True))
except SystemExit as stop:
    print('save window', stop.code, done == [True])
real, calls, done = mutate.finish, [], []
def entered(restore):
    calls.append(True)
    if len(calls) == 1:
        raise SystemExit(143)
    real(restore)
mutate.finish = entered
try:
    mutate.last_restore(lambda: done.append(True))
except SystemExit as stop:
    print('entry window', stop.code, done == [True], len(calls))
mutate._stopped, done, calls = False, [], []
def restored(restore):
    calls.append(True)
    real(restore)
    raise SystemExit(143)
mutate.finish = restored
try:
    mutate.last_restore(lambda: done.append(True))
except SystemExit as stop:
    print('done once', stop.code, done == [True], len(calls))
mutate.finish, mutate._stopped = real, False
defaults()
try:
    mutate.exit_on_signal(signal.SIGTERM, None)
except SystemExit:
    pass
for s in names:
    signal.signal(s, marker)
mutate._stopped = True
mutate.finish(lambda: None)
print('stay ignored after a stop', all(signal.getsignal(s) == signal.SIG_IGN for s in names))
mutate._stopped = False
for s in names:
    signal.signal(s, mutate.exit_on_signal)
count, getsignal = [], signal.getsignal
def mid_save(sig):
    count.append(sig)
    if len(count) == 2:
        signal.getsignal = getsignal
        mutate.exit_on_signal(signal.SIGTERM, None)
    return getsignal(sig)
signal.getsignal = mid_save
try:
    mutate.finish(lambda: None)
except SystemExit as stop:
    print('mid save', stop.code, all(signal.getsignal(s) == signal.SIG_IGN for s in names))
def hang(*args, **kwargs):
    if kwargs['timeout'] and kwargs['stdin'] == mutate.subprocess.DEVNULL:
        raise mutate.subprocess.TimeoutExpired('python', 60)
mutate.subprocess.run = hang
print('a hung question', mutate.prefixed_bytecode({'python': '/x/python3'}, mutate.Path('/')))
'''
done = subprocess.run([sys.executable, '-c', UNIT, SCRIPT], capture_output=True, text=True)
lines = done.stdout.splitlines()
check('Ctrl-C, SIGTERM and SIGHUP are the stop signals', "stops ['SIGHUP', 'SIGINT', 'SIGTERM']" in lines)
check('quiet_signals ignores every stop signal', 'quiet True' in lines)
check('a stop signal exits with 128 plus its number and ignores the rest', 'exit 143 True' in lines)
check('every stop signal is ignored during the last restore', 'finish True' in lines and 'KeyboardInterrupt' not in done.stderr)
check('the stop signals work again after the last restore', 'handlers back True' in lines)
check('the stop signals work again after a failed restore', 'handlers back after a failed restore True' in lines)
check('a signal while the handlers are being switched still reaches the restore', 'race 143 True' in lines)
check('a signal while the handlers are being saved still reaches the restore', 'save window 130 True' in lines)
with open(SCRIPT) as f:
    source = f.read()
check('a signal as the last restore is entered gets a second restore', 'entry window 143 True 2' in lines)
check('a restore that finished is not run a second time', 'done once 143 True 1' in lines)
check('finish leaves the stop signals ignored once a stop signal has fired', 'stay ignored after a stop True' in lines)
check('a stop signal halfway through the save leaves every stop signal ignored', 'mid save 143 True' in lines)
check('an interpreter that hangs when asked for its prefix counts as no answer', 'a hung question None' in lines)
check("main's last restore runs through last_restore", 'finally:\n        last_restore(restore)\n' in source)

print('all passed' if not failures else f'{failures} failed')
sys.exit(1 if failures else 0)
