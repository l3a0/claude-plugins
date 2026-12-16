#!/usr/bin/env python3
"""Tests for .github/scripts/apt-install.sh against stand-ins for apt-get, apt-cache, sudo, sleep and ls.

    python3 tests/test_apt_install.py

The stand-ins write each call to a log, so the test needs no Ubuntu, no network and no root, and waits for nothing.
Each package becomes installable after a given number of updates, which is how a runner whose Ubuntu source arrives
late looks to apt. apt-get fails unless sudo started it, as it does on a runner.
"""
import glob, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
SCRIPT = os.path.join(ROOT, '.github', 'scripts', 'apt-install.sh')

STAND_IN = '''#!/usr/bin/env python3
import json, os, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
log = os.environ['STUB_LOG']
if name == 'sudo':
    os.environ['STUB_ROOT'] = '1'
    os.execvp(args[0], args)
if name == 'apt-get' and 'STUB_ROOT' not in os.environ:
    sys.exit(100)
with open(log, 'a') as f:
    f.write(' '.join([name] + args) + '\\n')
calls = open(log).read().splitlines()
updates = calls.count('apt-get update')
stub = json.loads(os.environ['STUB'])
if name == 'ls':
    sys.exit(2 if stub.get('ls_fails') else 0)
if name == 'apt-get' and args[0] == 'update':
    sys.exit(100 if stub.get('update_fails') else 0)
if name == 'apt-get' and args[0] == 'install':
    installs = sum(c.startswith('apt-get install') for c in calls)
    sys.exit(100 if installs <= stub.get('install_failures', 0) else 0)
if name == 'apt-cache':
    package = args[1]
    if updates >= stub['ready_after'].get(package, 10**6):
        print(package + ':\\n  Installed: (none)\\n  Candidate: ' + stub.get('version', '15.1.0-1ubuntu1') + '\\n  Version table:')
    elif package in stub.get('known', []):
        print(package + ':\\n  Installed: (none)\\n  Candidate: (none)\\n  Version table:')
'''

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def run(*packages, **stub):
    with tempfile.TemporaryDirectory() as folder:
        for name in ('apt-get', 'apt-cache', 'sudo', 'sleep', 'ls'):
            path = os.path.join(folder, name)
            with open(path, 'w') as f:
                f.write(STAND_IN)
            os.chmod(path, 0o755)
        log = os.path.join(folder, 'log')
        env = dict(os.environ, PATH=folder + os.pathsep + os.environ['PATH'], STUB_LOG=log, STUB=json.dumps(stub))
        done = subprocess.run(['sh', SCRIPT, *packages], capture_output=True, text=True, env=env)
        calls = open(log).read().splitlines() if os.path.exists(log) else []
    return done.returncode, done.stdout + done.stderr, calls


def installs(calls):
    return [c for c in calls if c.startswith('apt-get install')]


code, out, calls = run('rg', ready_after={'rg': 1})
check('a package apt can see installs on the first try',
      code == 0 and installs(calls) == ['apt-get install -y --no-install-recommends rg'])
check('the first try updates once and does not wait',
      calls.count('apt-get update') == 1 and not any(c.startswith('sleep') for c in calls))

code, out, calls = run('rg', ready_after={'rg': 3})
check('a package that appears on the third update installs then', code == 0 and len(installs(calls)) == 1)
check('it waits ten seconds before each new try', calls.count('apt-get update') == 3 and calls.count('sleep 10') == 2)
check('it says why each earlier try failed', all(
    f'Try {n} of 6: apt has no version to install of: rg' in out for n in (1, 2)) and 'Try 3' not in out)

code, out, calls = run('nope', ready_after={})
check('a package that never appears fails the step', code == 1)
check('it stops after six tries and five waits', calls.count('apt-get update') == 6 and calls.count('sleep 10') == 5)
check('it never runs an install that must fail', not installs(calls))
check('the error names the package and the tries',
      '::error title=apt install failed::After 6 tries, apt has no version to install of: nope.' in out)
check('it lists the source files with their times', calls[-1] == 'ls -l --time-style=full-iso /etc/apt/sources.list.d')

code, out, calls = run('nope', ready_after={}, known=['nope'])
check('a package whose candidate is (none) counts as missing', code == 1 and not installs(calls))

code, out, calls = run('rg', 'nope', ready_after={'rg': 1})
check('one missing package of two fails the step and is the one named',
      code == 1 and not installs(calls) and 'no version to install of: nope.' in out)

code, out, calls = run('a', 'b', ready_after={})
check('two missing packages are both named', code == 1 and 'no version to install of: a b.' in out)

code, out, calls = run('nope', ready_after={}, ls_fails=True)
check('a failed source listing still ends in the error', code == 1 and '::error title=apt install failed::' in out)

code, out, calls = run('a', 'b', ready_after={'a': 1, 'b': 1}, version='1:2.52.6-0ubuntu0.26.04.2')
check('two packages install in one call', installs(calls) == ['apt-get install -y --no-install-recommends a b'])

code, out, calls = run('rg', ready_after={'rg': 1}, update_fails=True)
check('a failed update does not stop a package apt can already see',
      code == 0 and calls.count('apt-get update') == 1 and len(installs(calls)) == 1)
check('a failed update shows as a warning on the run', '::warning title=apt-get update failed::' in out)

code, out, calls = run('rg', ready_after={'rg': 1}, install_failures=1)
check('a failed install is tried again after a new update',
      code == 0 and calls.count('apt-get update') == 2 and len(installs(calls)) == 2)

code, out, calls = run('rg', ready_after={'rg': 1}, install_failures=99)
check('an install that keeps failing stops after six tries and says so',
      code == 1 and len(installs(calls)) == 6 and 'After 6 tries, apt-get install failed for: rg.' in out)

code, out, calls = run(ready_after={})
check('no package is a usage error that runs nothing', code == 2 and not calls)

workflows = glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.y*ml'))
direct = [os.path.basename(w) for w in workflows
          if re.search(r'(?m)^(?!\s*#).*(\bapt-get\b|\bsudo apt\b)', open(w).read())]
check(f'no workflow installs a package without the script {direct}', len(workflows) >= 4 and not direct)

sys.exit(1 if failures else 0)
