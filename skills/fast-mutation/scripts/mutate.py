#!/usr/bin/env python3
"""Run a batch of hand-written mutants in one call, scoped to the tests that reach each one.

    python mutate.py SPEC.json [--only NAME ...] [--no-escalate] [--escalate-full]
                     [--no-setup] [--workers N] [--out DIR]

The spec is JSON:

    {
      "root": "/path/to/worktree",            # the worktree or archive copy to mutate
      "python": ".venv/bin/python",           # relative to root, or absolute
      "baseline": ["tests/a.py", "tests/b.py"],     # pytest args run once, unmutated
      "select": ["tests/a.py", "-k", "entitlement"],  # default pytest args per mutant
      "escalate": ["tests"],                  # optional: pytest args a survivor is re-run against
      "timeout": 300,                         # seconds per test run, see below for scripts
      "workers": 8,                           # optional: pytest-xdist workers on wide runs
      "workers_min_secs": 10,                 # optional: see below
      "mutants": [
        {"name": "ignore batch_size",
         "file": "src/pkg/mod.py",
         "edits": [["batch_size=batch_size, ", ""]],
         "select": ["tests/a.py", "-k", "batch"]}   # optional, overrides the default
      ]
    }

Each edit is an exact [old, new] string pair. ``old`` must occur exactly once in the file,
or the mutant is reported NOT-APPLIED and nothing is written. Any UTF-8 text file can be
mutated, such as a Markdown runbook whose sentences a test pins. The file is read and
written as bytes with no newline translation, so a file with CR or CRLF line endings keeps
them. An edit that spans lines names ``\\r\\n`` where the file has it. One with a bare
``\\n`` after other text there reads NOT-APPLIED, while one whose only ``\\n`` is its
first character still matches, at the ``\\n`` of a ``\\r\\n``. A file that is not UTF-8 reads NOT-APPLIED, and the
spec is read as UTF-8. Every mutated file is restored
from a byte copy taken before the run, never from git, and the restore is checked byte for
byte.

A same-length edit can leave a module's old bytecode file looking current, so the tests would run
the old code and fake a survivor. Two steps prevent that. Every test run gets
``PYTHONDONTWRITEBYTECODE=1``, so Python writes no bytecode in it. Bytecode already there is deleted
after every write: each ``__pycache__`` folder under root, and the bytecode of root's ``.py`` files under the
target interpreter's ``sys.pycache_prefix``, the folder it keeps bytecode in when
``PYTHONPYCACHEPREFIX`` is set. macOS's own ``/usr/bin/python3`` has one without that variable. A
``.venv`` keeps its bytecode. When a mutated file's bytecode is still there before the baseline, the
run stops with exit code 5, and later in the run it prints a warning.

The runner asks the interpreter for that folder before the baseline. When the interpreter gives no
answer, the runner says so and goes on. Under the script runner it asks only a program whose name
starts with ``python`` or ``pypy``, since another program might act on the question, and for any other
it uses ``PYTHONPYCACHEPREFIX``. Bytecode in a folder the runner does not look in can still fake a
survivor, such as that of a second interpreter with a prefix of its own, of a relative prefix read from
a folder other than root, or of root imported through a symlink outside it. So can bytecode a test's
child process writes while that test runs, when it drops ``PYTHONDONTWRITEBYTECODE``. So can bytecode
that cannot be deleted, when the tests import the mutated file through a link the spec does not name.

Every test run gets root's ``src``, when it exists, and root itself first on ``PYTHONPATH``,
ahead of any ``PYTHONPATH`` the runner inherited. A checkout's virtualenv often holds an
editable install, a ``.pth`` line that puts the checkout's ``src`` on the path, and a lens runs
this in an archive copy with the checkout's interpreter. ``PYTHONPATH`` comes before that
line, so the tests import the copy. Root is there for test helpers such as ``tests.support``.

A red baseline stops the run, because a baseline that already fails makes every mutant read
as caught. After a green baseline, each mutated ``.py`` file gets a setup mutant, a ``raise``
on its first line, and the baseline must fail on it. When it does not, the tests import that
file from outside root, or never import it, so the run stops with exit code 4 before any
mutant runs. When the interpreter finds the module outside root, the message names where and
says to put the copy's folder first on ``PYTHONPATH``. It finds the module without importing
it, from --out, so no module in root or its src runs, though one in --out or on an inherited
``PYTHONPATH`` still can. A setup run that times out or collects no
tests stops with its own reason. ``--no-setup`` skips this. Survivors are re-run one at a time against ``escalate``. Mutants cannot share a
run, since two survivors applied together can mask each other and a failure cannot be
attributed.

Escalation is scoped by coverage by default. The ``escalate`` selection runs once, unmutated,
with the ``cover_map`` plugin from this directory, which records which tests start each
function in the mutated files. A survivor is then re-run only against the tests that start
the function its edits change. The one assumption is that a test which never starts the
mutated function cannot observe the mutation. Three cases fall back to the full ``escalate``
run for that mutant: an edit outside every function body, a function that runs outside any
test (at import or collection), and a file the map run never imported. The map credits a
function started by a wider-than-function fixture to every test using that fixture, and
adds every test that spawns a process to every selection. A survivor no test starts is
reported UNREACHED without a run. A red map run skips escalation, exit code 3.
``--escalate-full`` restores the full run per survivor. Coverage needs Python 3.12 in the
target interpreter, and an older one falls back to the full run.

``workers`` (or ``--workers N``, which wins) passes ``-n N`` to pytest-xdist on the wide runs
only: the map run, every full-escalation run, and a coverage-scoped escalation whose tests
took at least ``workers_min_secs`` (default 10) in the map run. The baseline and the
per-mutant runs stay serial, because starting workers costs 2 to 3 s and a narrow run takes
about 5 s. Under xdist each worker writes its own map and the plugin merges them. When the
target interpreter cannot import xdist, the runner says so and runs everything serially.
Without the key nothing changes. Leave ``-n`` out of ``escalate`` itself, or every scoped
escalation pays the worker startup.

``"runner": "script"`` runs a suite of plain test scripts instead of pytest. Each selection is
then one command, a list of arguments the target interpreter runs, such as
``["tests/test_x.py"]``, or a list of such commands that must all pass. Each command reads an
empty stdin. A run is green when every command exits 0. Its failures are the output lines that
match ``fail_pattern``, by default ``^(?:FAIL|ERROR)(?:ED)?\b.*``, which reads ``FAIL``,
``FAILED`` and ``unittest``'s ``ERROR:`` lines, and a command that exits
non-zero with no such line is named by its last line of output. ``timeout`` is one budget for
all the commands of a selection, and a run that has already failed when the budget runs out
reads red, not timeout. The baseline and escalation run the whole suite, so they run under
``escalate_timeout``, which defaults to twice ``timeout``. Escalation runs the full ``escalate``
selection, because the coverage map is a pytest plugin.
Workers are not used. The interpreter can be any program that exits non-zero when a test fails,
such as ``tofu``, named by its absolute path, as the skill's ``## An OpenTofu module's tests`` says.

Every mutated ``file`` must be a plain path relative to ``root``, with no ``..`` part,
that resolves inside ``root`` and has no second hard link, or the run stops before it writes
anything. SIGINT (Ctrl-C), SIGTERM and SIGHUP restore every file before the runner exits, and any of
them arriving during that last restore is ignored. SIGKILL cannot be caught, so after one, copy each
file back from ``backup/`` in --out, which holds each file under its path, such as
``backup/a/b.py``, and holds nothing else. ``clean`` in --out marks that the worktree matches
``backup/``, so a run that
finds ``backup/`` without it, holding other bytes than the worktree, refuses to start, and one
that finds it empties ``backup/`` before taking fresh backups. Without --out the folder is
``~/.cache/fast-mutation/<hash of root>``, created for the user alone, so a rerun finds it. The runner prints the --out path before
the baseline runs.

Output: one line per mutant on stdout, ``results.jsonl`` and ``results.txt`` in --out, and
``cover_map.json`` when escalation was scoped. A red baseline stops the run with exit code 2 and
writes only ``results.txt``. A setup mutant the baseline does not catch stops the run with
exit code 4 and writes only ``results.txt``, which then holds the BASE and SETUP lines and the reason.
A mutated file's old bytecode that is still there after the first deletion stops the run with exit code 5
before the baseline, and it writes neither file.
Each run that passes its checks of root and --out first deletes the ``results.jsonl`` and ``results.txt`` an earlier run left there. A map run that is not green exits with code 3.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

# Where the target interpreter keeps the bytecode of root's files when it has a
# ``sys.pycache_prefix``, or None, and the mutated files' paths under root, each as the spec names
# it and with its links resolved. main sets both before the baseline.
_prefixed: Path | None = None
_mutated: set[Path] = set()
# The name Python gives a bytecode file: mod.cpython-314.pyc, mod.cpython-314.opt-1.pyc under -O, or
# test_mod.cpython-314-pytest-9.1.1.pyc for a test file that pytest rewrites, which ends .pyo under -O.
BYTECODE = re.compile(r"(.+)\.(?:cpython-|pypy|graalpy)\d[^.]*(?:-pytest-.+?)?(?:\.opt-\w+)?\.py[co]")


def clear_pycache(root: Path) -> list[str]:
    """Delete root's old bytecode, and return any of a mutated file's that is still there."""
    for cache in root.rglob("__pycache__"):
        if ".venv" in cache.parts or ".git" in cache.parts:
            continue
        shutil.rmtree(cache, ignore_errors=True)
    if _prefixed is not None:
        # A prefix of / makes this folder root itself. So a file goes only when its Python version
        # can write it again: it has a bytecode file's name, and root holds its .py file at the matching place.
        for folder, subs, names in os.walk(_prefixed):
            subs[:] = [d for d in subs if d != ".venv"]
            here = root / os.path.relpath(folder, _prefixed)
            for name in names:
                if (m := BYTECODE.fullmatch(name)) and os.path.isfile(here / f"{m[1]}.py"):
                    try:
                        os.unlink(os.path.join(folder, name))
                    except OSError:
                        pass  # The check below reports it when it is a mutated file's.
    # Only a mutated file's bytecode can fake a survivor. __pycache__ counts under a prefix too, because
    # a child process started with -I ignores PYTHONPYCACHEPREFIX.
    left = []
    for f in sorted(_mutated):
        for folder in (root / f.parent / "__pycache__", _prefixed and _prefixed / f.parent):
            try:
                names = os.listdir(folder) if folder else []
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError:
                left.append(str(folder))
                continue
            left += [str(folder / n) for n in names if (m := BYTECODE.fullmatch(n)) and m[1] == f.stem]
    for path in left:
        print(f"WARNING: old bytecode is still at {path}, so a survivor may be fake.", flush=True)
    return left


SCRIPTS = Path(__file__).resolve().parent


def interpreter(spec: dict, root: Path) -> str:
    py = spec.get("python", sys.executable)
    return py if os.path.isabs(py) else str(root / py)


def test_env(root: Path, *first: Path, **extra: str) -> dict:
    """The environment every test run gets: root's ``src`` and root itself first on ``PYTHONPATH``.

    A checkout's virtualenv often holds an editable install of the package, a ``.pth`` line that
    puts the checkout's ``src`` on the path. When root is an archive copy run with that checkout's
    interpreter, the tests would import the checkout's code and never see a mutant. ``PYTHONPATH``
    comes before ``site-packages``, so these entries win over that line. Root itself is there for
    imports of test helpers, such as ``tests.support``, from a plain script. ``first`` goes ahead
    of both, and an existing ``PYTHONPATH`` follows them.
    """
    env = dict(os.environ)
    paths = [*first, *(p for p in (root / "src", root) if p.is_dir())]
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (*(str(q) for q in paths), env.get("PYTHONPATH", "")) if p)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra)
    return env


def prefixed_bytecode(spec: dict, root: Path) -> Path | None:
    """The folder that holds root's bytecode under the target interpreter's ``sys.pycache_prefix``.

    Python puts the bytecode of /a/b/mod.py at <prefix>/a/b/mod.<tag>.pyc, and reads a relative prefix
    from its current folder, which for a test run is root. The interpreter is asked, because macOS's
    own python3 has a prefix that no variable shows. The script runner's program may not be Python, and
    a wrapper that ignores its arguments would run a whole suite, so only a program named like Python
    is asked there. Any other may still start Python, which reads the variable.
    """
    py = interpreter(spec, root)
    home = root.relative_to(root.anchor)
    if is_script(spec) and not os.path.basename(py).lower().startswith(("python", "pypy")):
        prefix = os.environ.get("PYTHONPYCACHEPREFIX")
        return root / prefix / home if prefix else None
    ask = "import sys; print('fast-mutation prefix', ascii(sys.pycache_prefix))"
    try:
        out = subprocess.run([py, "-c", ask], cwd=root, env=test_env(root), capture_output=True,
                             encoding="utf-8", errors="backslashreplace", timeout=60,
                             stdin=subprocess.DEVNULL).stdout
    except subprocess.TimeoutExpired:
        out = ""
    answer = re.search(r"^fast-mutation prefix (.+)$", out, flags=re.M)
    if not answer:
        print(f"WARNING: {py} did not say where it keeps bytecode. If it has a sys.pycache_prefix, old"
              f" bytecode there may fake a survivor.", flush=True)
        return None
    prefix = ast.literal_eval(answer[1])
    return root / prefix / home if prefix else None


def pytest(spec: dict, root: Path, args: list[str], env: dict | None = None,
           timeout: float | None = None, workers: int = 0) -> dict:
    env = env if env is not None else test_env(root)
    cmd = [interpreter(spec, root), "-m", "pytest", "-q", "-p", "no:cacheprovider",
           "-p", "no:randomly", *args]
    if workers:
        cmd += ["-n", str(workers)]
    start = time.monotonic()
    try:
        done = subprocess.run(
            cmd, cwd=root, capture_output=True, encoding="utf-8", errors="backslashreplace", env=env,
            timeout=timeout or spec.get("timeout", 300)
        )
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "secs": round(time.monotonic() - start, 2), "failed": [],
                "_out": ""}
    out = done.stdout + done.stderr
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", out, flags=re.M)
    summary = next(
        (ln for ln in reversed(out.splitlines()) if re.search(r"\d+ (passed|failed|error)", ln)),
        "",
    )
    if done.returncode == 5:
        status = "no-tests"
    elif done.returncode == 0:
        status = "green"
    else:
        status = "red"
    return {"status": status, "secs": round(time.monotonic() - start, 2),
            "failed": failed, "summary": summary.strip(), "code": done.returncode,
            "workers": workers, "_out": out}


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
_stopped = False
_restored = False
# --out/clean while the worktree matches backup/. Applying a mutant removes it, and a restore
# writes it again.
_clean_marker: Path | None = None


def quiet_signals() -> None:
    """Ignore every stop signal, so nothing can cut a restore short."""
    for sig in STOP_SIGNALS:
        signal.signal(sig, signal.SIG_IGN)


def exit_on_signal(signum, frame) -> None:
    """Turn a stop signal into SystemExit, which unwinds through main's restore.

    Later signals are ignored first, so a second Ctrl-C or SIGTERM cannot interrupt that restore.
    """
    global _stopped
    quiet_signals()
    _stopped = True
    raise SystemExit(128 + signum)


def finish(restore) -> None:
    """The last restore, with every stop signal ignored, so one arriving now cannot cut it short.

    A signal that lands while the handlers are being saved or switched still reaches the restore,
    through ``finally``. After a normal run the handlers come back afterwards, so a run blocked
    writing its results can still be stopped. After a stop signal they stay ignored until the
    process exits.
    """
    global _restored
    saved = {}
    try:
        for sig in STOP_SIGNALS:
            saved[sig] = signal.getsignal(sig)
        quiet_signals()
    finally:
        try:
            restore()
            _restored = True
        finally:
            if not _stopped:
                for sig, handler in saved.items():
                    signal.signal(sig, handler)


def last_restore(restore) -> None:
    """``finish``, run again when a stop signal lands before its restore has finished.

    By then ``exit_on_signal`` has set every stop signal to ignore, so the second run cannot be
    interrupted. Python runs a signal handler only between bytecodes, so this narrows the window
    in which a signal can skip the restore to the call itself, and ``backup/`` in --out stays the
    copy to trust after any exit other than 0, 2, 3, 4 or 5.
    """
    global _restored
    _restored = False
    try:
        finish(restore)
    except SystemExit:
        if not _restored:
            finish(restore)
        raise


def write_new(path: Path, data: bytes) -> None:
    """Write a file the runner owns in --out, never through a link planted where it sits."""
    path.unlink(missing_ok=True)
    # O_CREAT with O_EXCL fails on any path that exists, a link included, and O_NOFOLLOW fails on a link.
    # Either one alone refuses a link planted after the unlink, and both are kept.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def is_script(spec: dict) -> bool:
    runner = spec.get("runner", "pytest")
    if runner not in ("pytest", "script"):
        raise SystemExit(f"runner must be 'pytest' or 'script', not {runner!r}")
    return runner == "script"


def commands(selection: list) -> list[list[str]]:
    """A script selection as a list of commands, each a list of arguments."""
    if not selection:
        raise SystemExit("a script selection names no command")
    if all(isinstance(a, str) for a in selection):
        return [selection]
    if all(isinstance(c, list) and c and all(isinstance(a, str) for a in c) for c in selection):
        return selection
    raise SystemExit(f"a script selection is a list of arguments or a list of commands: {selection!r}")


def scripts(spec: dict, root: Path, selection: list, env: dict | None = None,
            timeout: float | None = None) -> dict:
    """Run each command of a script selection, and read failures from its output."""
    env = env if env is not None else test_env(root)
    pattern = re.compile(spec.get("fail_pattern", r"^(?:FAIL|ERROR)(?:ED)?\b.*"), re.M)
    start, outs, failed, code = time.monotonic(), [], [], 0
    limit = timeout or spec.get("timeout", 300)
    for cmd in commands(selection):
        left = limit - (time.monotonic() - start)
        try:
            if left <= 0:
                raise subprocess.TimeoutExpired(cmd, limit)
            done = subprocess.run([interpreter(spec, root), *cmd], cwd=root, capture_output=True,
                                  encoding="utf-8", errors="backslashreplace", env=env, timeout=left,
                                  stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            # A command that already failed decided the run, whatever a later one would do.
            return {"status": "red" if code else "timeout",
                    "secs": round(time.monotonic() - start, 2), "failed": failed,
                    "code": code, "workers": 0, "_out": "".join(outs)}
        out = done.stdout + done.stderr
        outs.append(out)
        found = [m.group(0).strip() for m in pattern.finditer(out)]
        if done.returncode and not found:
            tail = (out.strip().splitlines() or [f"exit {done.returncode}"])[-1]
            found = [f"{' '.join(cmd)}: {tail}"]
        failed += found
        code = code or done.returncode
    return {"status": "red" if code else "green", "secs": round(time.monotonic() - start, 2),
            "failed": failed, "summary": f"{len(commands(selection))} command(s), {len(failed)} failure(s)",
            "code": code, "workers": 0, "_out": "".join(outs)}


def run_tests(spec: dict, root: Path, args: list, env: dict | None = None,
              timeout: float | None = None, workers: int = 0) -> dict:
    if is_script(spec):
        return scripts(spec, root, args, env=env, timeout=timeout)
    return pytest(spec, root, args, env=env, timeout=timeout, workers=workers)


def resolve_workers(spec: dict, root: Path, opts) -> int:
    """The xdist worker count for wide runs, or 0 when they run serially."""
    wanted = opts.workers if opts.workers is not None else int(spec.get("workers", 0) or 0)
    if wanted <= 0:
        return 0
    if is_script(spec):
        print(f"workers: {wanted} was asked for, but the script runner does not use them."
              f" Running every run serially.", flush=True)
        return 0
    py = interpreter(spec, root)
    probe = subprocess.run([py, "-c", "import xdist"], capture_output=True)
    if probe.returncode != 0:
        print(f"workers: {wanted} was asked for, but {py} cannot import xdist. Install"
              f" pytest-xdist in that environment to use workers. Running every run"
              f" serially.", flush=True)
        return 0
    return wanted


def apply(root: Path, mutant: dict) -> str | None:
    """Write the mutant, or return why it cannot apply. Writes nothing unless all edits fit.

    The file is read and written as UTF-8 bytes with no newline translation, so a mutant changes only what its
    edits name. Text mode would turn every CRLF into LF, and a test that reads the file's bytes would then catch a
    change no edit made."""
    path = root / mutant["file"]
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        return f"the file is not UTF-8 ({e.reason} at byte {e.start})"
    for old, new in mutant["edits"]:
        count = text.count(old)
        if count != 1:
            return f"{old[:60]!r} occurs {count} times"
        text = text.replace(old, new)
    if _clean_marker is not None:
        _clean_marker.unlink(missing_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return None


def clean(result: dict) -> dict:
    """A pytest result without its captured output, for the results files."""
    return {k: v for k, v in result.items() if k != "_out"}


def child_env(root: Path, **extra: str) -> dict:
    """The environment for a pytest run that loads ``cover_map`` from this directory."""
    return test_env(root, SCRIPTS, **extra)


# The first line, so that no earlier ``sys.exit`` can skip it. Ahead of a ``from __future__``
# import it is a SyntaxError, which fails the import all the same.
SETUP_RAISE = "raise RuntimeError('fast-mutation setup mutant: this file was imported')\n"

# Finds where the target interpreter would import a file's module from, without importing it.
# It runs from --out with the inherited environment, so its own imports come before root and
# root's src join the path, and a module there named like json cannot replace them. A module in
# --out itself, or a .pth file or a sitecustomize on the interpreter's own path or an inherited
# PYTHONPATH, still runs, as it does in the tests. argv: the file's path relative to root, then the folders the tests put first.
# Prints [[name, origin], ...] for each dotted name the path could carry, longest first, leaving out
# a name it cannot resolve and an origin in the interpreter's standard library, unless a folder on
# its path is a site-packages or dist-packages, which hold installed copies. So a file named like
# json that no test imports is never read as the library's json.
FIND_ORIGIN = """
import importlib.machinery, json, os, sys, sysconfig
sys.path[0:0] = sys.argv[2:]
library = tuple(os.path.join(os.path.realpath(sysconfig.get_paths()[k]), '') for k in ('stdlib', 'platstdlib'))
installed = ('site-packages', 'dist-packages')
parts = sys.argv[1][:-3].split('/')
if parts[-1] == '__init__':
    parts = parts[:-1]
found = []
for i in range(len(parts)):
    names, spec = parts[i:], None
    try:
        for finder in sys.meta_path:
            try:
                spec = finder.find_spec(names[0], None)
            except Exception:
                spec = None
            if spec:
                break
        for j in range(1, len(names)):
            places = spec.submodule_search_locations if spec else None
            spec = importlib.machinery.PathFinder.find_spec('.'.join(names[:j + 1]), list(places)) if places else None
    except Exception:
        spec = None
    here = os.path.realpath(spec.origin) if spec and spec.origin else ''
    if here and (not here.startswith(library) or any(p in installed for p in here.split(os.sep))):
        found.append(['.'.join(names), spec.origin])
print(json.dumps(found))
"""


def found_elsewhere(spec: dict, root: Path, out: Path, rel: str) -> tuple[str, str] | None:
    """The dotted name and origin where the tests' interpreter finds ``rel`` outside root."""
    first = [str(p) for p in (root / "src", root) if p.is_dir()]
    try:
        done = subprocess.run([interpreter(spec, root), "-c", FIND_ORIGIN, rel, *first], cwd=out,
                              capture_output=True, encoding="utf-8", errors="backslashreplace", timeout=60)
        found = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    for name, origin in found:
        stem = os.sep + os.path.join(*name.split("."))
        tails = (stem + ".py", stem + os.sep + "__init__.py")
        here = os.path.realpath(origin)
        if not Path(here).is_relative_to(root) and (here.endswith(tails) or origin.endswith(tails)):
            return name, origin
    return None


def setup_mutants(spec: dict, root: Path, out: Path, files: list[str], restore) -> list[str]:
    """Check that the baseline imports root's copy of each mutated Python file.

    Each file gets one mutant that raises on its first line, and the baseline must fail on it. When it
    does not, the tests import that module from somewhere else, such as a checkout's editable
    install, or never import it, and every mutant of the file would read as survived. Returns the
    lines that say why the run stops, or an empty list when every file passed.
    """
    limit = spec.get("escalate_timeout", 2 * spec.get("timeout", 300)) if is_script(spec) else None
    for f in files:
        if not f.endswith(".py"):
            continue
        name = f"setup mutant of {f}"
        path = root / f
        text = path.read_bytes()
        if _clean_marker is not None:
            _clean_marker.unlink(missing_ok=True)
        path.write_bytes(SETUP_RAISE.encode() + text)
        clear_pycache(root)
        result = run_tests(spec, root, spec["baseline"], timeout=limit)
        restore()
        if result["status"] == "red":
            print(f"SETUP ok     {result['secs']!s:>7}  {name}", flush=True)
            continue
        line = f"SETUP {result['status'].upper():6} {result['secs']!s:>7}  {name}"
        if result["status"] == "timeout":
            why = (f"the baseline timed out with {f} raising on its first line, so the run cannot tell"
                   f" whether the tests import root's copy of it. Raise the spec's timeout, or its"
                   f" escalate_timeout where the script runner sets one, or pass --no-setup. Stopping.")
        elif result["status"] == "no-tests":
            why = (f"the baseline collected no tests with {f} raising on its first line, so the tests"
                   f" import it while collecting and then skip or drop what fails, as a conftest's"
                   f" collect_ignore can. Point the baseline at tests that collect and fail when {f}"
                   f" cannot be imported, or pass --no-setup. Stopping.")
        elif (where := found_elsewhere(spec, root, out, f)):
            module, origin = where
            why = (f"the baseline did not fail when {f} raised on its first line, because Python"
                   f" finds {module} at {origin}, outside root. A checkout's editable install, run"
                   f" from an archive copy, does this. Put the copy's folder that holds the package"
                   f" {module.split('.')[0]} first on PYTHONPATH before the command. --no-setup would only hide this, and"
                   f" every mutant of {f} would read as survived. Stopping.")
        else:
            why = (f"the baseline did not fail when {f} raised on its first line, so no test it runs"
                   f" imports root's copy of {f}. The tests may never import it, read it only as"
                   f" text, or import it from outside root where the runner cannot find it. Point"
                   f" the baseline at tests that import {f} from root, or pass --no-setup if the"
                   f" tests only read it as text. Stopping.")
        print(line, flush=True)
        print(why, flush=True)
        return [line, why]
    return []


_SPANS: dict = {}


def function_of_edits(spec: dict, root: Path, original: bytes, mutant: dict,
                      backup_path: Path) -> tuple[list[str], str | None]:
    """Qualnames of the functions a mutant's edits sit in, or the reason one is global.

    Each edit is located in the original text, and attributed to the outermost function whose
    body holds every byte the edit changes. Context shared by ``old`` and ``new`` is ignored. The spans come from ``cover_map.py --spans`` run under the
    target interpreter, because this script's own Python may not parse the target's syntax.
    """
    key = str(backup_path)
    if key not in _SPANS:
        done = subprocess.run([interpreter(spec, root), str(SCRIPTS / "cover_map.py"),
                               "--spans", key], capture_output=True, encoding="utf-8", errors="backslashreplace")
        _SPANS[key] = (json.loads(done.stdout) if done.returncode == 0
                       else done.stderr.strip().splitlines()[-1:])
    spans = _SPANS[key]
    if spans and isinstance(spans[0], str):
        return [], f"cannot parse {mutant['file']}: {spans[0]}"
    quals: list[str] = []
    for old, new in mutant["edits"]:
        needle, replacement = old.encode(), new.encode()
        if original.count(needle) != 1:
            return [], f"edit {old[:40]!r} is not unique in the original file"
        # An edit often carries unchanged context to make ``old`` unique. Only the bytes that
        # differ say where the mutation is, so trim the shared prefix and suffix.
        same = min(len(needle), len(replacement))
        head = next((i for i in range(same) if needle[i] != replacement[i]), same)
        tail = next((i for i in range(same - head) if needle[-1 - i] != replacement[-1 - i]),
                    same - head)
        start = original.index(needle) + head
        end = original.index(needle) + len(needle) - tail
        owner = next((q for s, e, q in spans if s <= start and end <= e), None)
        if owner is None:
            line = original.count(b"\n", 0, start) + 1
            return [], f"global edit at line {line}"
        if owner not in quals:
            quals.append(owner)
    return quals, None


def load_map(path: Path) -> dict | None:
    """The map JSON, or None when the map run wrote none."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def plan_scope(spec: dict, root: Path, out: Path, survivors: list[dict], backups: dict,
               opts) -> tuple[dict, list[dict]]:
    """Decide each survivor's escalation scope. Returns per-mutant plans and extra rows.

    A plan is {"kind": "full" | "coverage" | "unreached", "tests": [...], "reason": str}.
    """
    plans: dict = {}
    rows: list[dict] = []

    def everyone(reason: str) -> dict:
        return {m["name"]: {"kind": "full", "tests": [], "reason": reason} for m in survivors}

    if opts.escalate_full:
        return everyone("--escalate-full"), rows
    if is_script(spec):
        return everyone("script runner, no coverage map"), rows
    py = interpreter(spec, root)
    probe = subprocess.run([py, "-c", "import sys; print(sys.version_info >= (3, 12))"],
                           capture_output=True, encoding="utf-8", errors="backslashreplace")
    if probe.stdout.strip() != "True":
        print(f"coverage-scoped escalation needs Python 3.12 in {py}; running full escalation.",
              flush=True)
        return everyone("python older than 3.12"), rows

    targets = sorted({str((root / m["file"]).resolve()) for m in survivors})
    map_path = out / "cover_map.json"
    map_path.unlink(missing_ok=True)
    for stale in out.glob("cover_map.gw*.json"):
        stale.unlink()
    env = child_env(root, MUTATE_COVER_OUT=str(map_path),
                    MUTATE_COVER_TARGETS=os.pathsep.join(targets))
    clear_pycache(root)
    result = pytest(spec, root, [*spec["escalate"], "-p", "cover_map"], env=env,
                    timeout=2 * spec.get("timeout", 300), workers=opts.workers_n)
    row = {"name": "MAP", "map": str(map_path), **clean(result)}
    rows.append(row)
    shown = f" workers={opts.workers_n}" if opts.workers_n else ""
    print(f"MAP {result['status']} {result['secs']}s {result.get('summary', '')}{shown}"
          f"  -> {map_path}", flush=True)
    # A test that failed means the suite is red, whatever the plugin said. Under xdist a
    # crashed worker also leaves a cover_map line, and a full escalation of a red suite would
    # read every mutant as caught.
    if "cover_map:" in result["_out"] and not result["failed"]:
        reason = next(ln for ln in result["_out"].splitlines() if "cover_map:" in ln).strip()
        print(f"the coverage plugin failed ({reason}); running full escalation.", flush=True)
        return everyone("coverage plugin failed"), rows
    if result["status"] != "green":
        (out / "map.log").write_text(result["_out"], encoding="utf-8")
        first = result.get("failed", [])[:1]
        print(f"the unmutated escalate run is not green{' (' + first[0] + ')' if first else ''},"
              f" so every wide verdict would read as caught. Skipping escalation. Log:"
              f" {out / 'map.log'}", flush=True)
        return {}, rows
    cover = load_map(map_path)
    if cover is None:
        print(f"the map run wrote no {map_path.name}; running full escalation.", flush=True)
        return everyone("map run wrote no map"), rows
    if os.path.realpath(cover["rootpath"]) != str(root):
        print(f"the map's rootpath {cover['rootpath']} differs from root {root}; node IDs would"
              f" not resolve, so running full escalation.", flush=True)
        return everyone("map rootpath differs from root"), rows
    if cover["spawns_outside_tests"]:
        print("a process was spawned outside any test; its effect cannot be credited to tests,"
              " so running full escalation.", flush=True)
        return everyone("process spawned outside tests"), rows

    spawners = cover["spawning_tests"]
    warned: set[str] = set()
    for m in survivors:
        target = str((root / m["file"]).resolve())
        backup = out / "backup" / m["file"]
        quals, global_reason = function_of_edits(spec, root, backups[m["file"]], m, backup)
        if target not in cover["targets_seen"]:
            if target not in warned:
                warned.add(target)
                elsewhere = cover["lookalikes"].get(target)
                print(f"WARNING: the map run never imported {m['file']}. The venv may import a"
                      f" different copy of the source"
                      f"{': ' + ', '.join(elsewhere) if elsewhere else ''}.", flush=True)
            plans[m["name"]] = {"kind": "full", "tests": [], "reason": "file never imported"}
            continue
        if global_reason:
            plans[m["name"]] = {"kind": "full", "tests": [], "reason": global_reason}
            continue
        outside = [q for q in quals if q in cover["outside_tests"].get(target, [])]
        if outside:
            plans[m["name"]] = {"kind": "full", "tests": [],
                                "reason": f"{', '.join(outside)} runs outside tests"}
            continue
        reached = cover["by_function"].get(target, {})
        tests = sorted(set().union(*(reached.get(q, []) for q in quals)) | set(spawners))
        durations = cover.get("durations", {})
        mapped_secs = round(sum(durations.get(t, 0.0) for t in tests), 2)
        plans[m["name"]] = {"kind": "coverage" if tests else "unreached", "tests": tests,
                            "functions": quals, "reason": "", "mapped_secs": mapped_secs}
    return plans, rows


def escalate(spec: dict, root: Path, out: Path, survivors: list[dict], backups: dict,
             restore, opts) -> list[dict]:
    """Re-run each survivor on its own against the escalate scope it was given."""
    plans, rows = plan_scope(spec, root, out, survivors, backups, opts)
    min_secs = float(spec.get("workers_min_secs", 10))
    for m in survivors:
        plan = plans.get(m["name"])
        if plan is None:
            continue
        kind = plan["kind"]
        if kind == "unreached":
            esc = {"status": "unreached", "secs": 0.0, "failed": []}
        else:
            if kind == "coverage":
                select = out / "select.json"
                report = out / "select-report.json"
                select.write_text(json.dumps(plan["tests"]), encoding="utf-8")
                report.unlink(missing_ok=True)
                env = child_env(root, MUTATE_SELECT_FILE=str(select), MUTATE_SELECT_REPORT=str(report))
                args = [*spec["escalate"], "-p", "cover_map"]
                # Workers pay only when the selection ran long enough in the map run to
                # cover their startup.
                workers = opts.workers_n if plan["mapped_secs"] >= min_secs else 0
            else:
                env, args, workers = None, spec["escalate"], opts.workers_n
            apply(root, m)
            clear_pycache(root)
            limit = (spec.get("escalate_timeout", 2 * spec.get("timeout", 300))
                     if is_script(spec) else None)
            esc = run_tests(spec, root, args, env=env, timeout=limit, workers=workers)
            restore()
            if kind == "coverage" and esc["status"] != "red":
                seen = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
                if not seen or seen["missing_count"]:
                    # The map's node IDs did not all collect, so the scoped run is not the
                    # selection it claims to be. Fall back rather than trust it.
                    missing = seen["missing"][:3] if seen else "no select report"
                    plan = {"kind": "full", "tests": [],
                            "reason": f"map node IDs not collected: {missing}"}
                    apply(root, m)
                    clear_pycache(root)
                    esc = pytest(spec, root, spec["escalate"], workers=opts.workers_n)
                    restore()
        if plan["kind"] == "full":
            note = f"scope=full ({plan['reason']})"
        else:
            note = f"scope=coverage ({len(plan['tests'])} tests)"
        if esc.get("workers"):
            note += f" workers={esc['workers']}"
        rows.append({"name": m["name"], "escalated": True, **clean(esc),
                     "scope": plan["kind"], "scope_tests": len(plan["tests"]),
                     "scope_reason": plan["reason"], "functions": plan.get("functions", []),
                     "mapped_secs": plan.get("mapped_secs")})
        verdict = {"red": "CAUGHT-WIDE", "unreached": "UNREACHED",
                   "timeout": "TIMEOUT-WIDE"}.get(esc["status"], "SURVIVED-ALL")
        first = esc.get("failed", [])[:1]
        print(f"{verdict:12} {esc['secs']!s:>7}  {m['name']}"
              f"{'  <- ' + first[0] if first else ''}  {note}", flush=True)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("spec")
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--no-escalate", action="store_true")
    parser.add_argument("--no-setup", action="store_true",
                        help="skip the setup mutant that checks the baseline imports each"
                             " mutated Python file from root")
    parser.add_argument("--escalate-full", action="store_true",
                        help="re-run each survivor against the whole escalate selection")
    parser.add_argument("--workers", type=int, default=None,
                        help="pytest-xdist workers for the wide runs; overrides the spec's"
                             " workers key, and 0 turns workers off")
    parser.add_argument("--out", default=None)
    opts = parser.parse_args()

    spec = json.loads(Path(opts.spec).read_text(encoding="utf-8"))
    root = Path(spec["root"]).resolve()
    # A folder only this user can reach, fixed per root, so a rerun finds the earlier backups.
    default = Path.home() / ".cache" / "fast-mutation" / hashlib.sha1(str(root).encode()).hexdigest()[:12]
    if not opts.out:
        default.mkdir(parents=True, exist_ok=True, mode=0o700)
        default.chmod(0o700)
    out = Path(opts.out or default).resolve()
    out.mkdir(parents=True, exist_ok=True)
    mutants = [m for m in spec["mutants"] if opts.only is None or m["name"] in opts.only]
    opts.workers_n = resolve_workers(spec, root, opts)

    files = sorted({m["file"] for m in mutants})
    # backup/ keys each copy on this path, so it must not climb out or be absolute.
    unplain = [f for f in files if Path(f).is_absolute() or ".." in Path(f).parts]
    if unplain:
        raise SystemExit(f"a mutated file must be a plain path relative to root, with no .. part: {', '.join(unplain)}")
    outside = [f for f in files if not (root / f).resolve().is_relative_to(root)]
    if outside:
        raise SystemExit(f"every mutated file must sit inside root {root}: {', '.join(outside)}")
    # A hard link shares its bytes with a file the root check cannot see.
    linked = [f for f in files if (root / f).stat().st_nlink > 1]
    if linked:
        raise SystemExit(f"a mutated file has another hard link, which may sit outside root: {', '.join(linked)}")
    backups = {f: (root / f).read_bytes() for f in files}
    backup_dir = out / "backup"
    # The marker and the write-in-progress file sit beside backup/, so backup/ holds only backups
    # and the check below reads every file in it.
    marker = out / "clean"
    pending = out / "backup.writing"
    # A backup/ without its marker comes from a run that ended with a mutant applied, so it may
    # hold the only copy of a file's original bytes. A rerun must not overwrite it.
    if backup_dir.exists() and not marker.exists():
        held = [p.relative_to(backup_dir).as_posix() for p in sorted(backup_dir.rglob("*")) if p.is_file()]
        differ = [f for f in held if not (root / f).is_file() or (root / f).read_bytes() != (backup_dir / f).read_bytes()]
        if differ:
            raise SystemExit(f"backup/ in {out} is from a run that ended with a mutant applied, and"
                             f" {', '.join(differ)} differ from it, which that run may have caused. Compare"
                             f" each with backup/, copy back only what the run changed, then delete"
                             f" {backup_dir} or use a new --out")
    # A clean backup/ may still hold copies from a run of another spec, which would make the
    # marker's promise false, so it starts empty.
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    backup_dir.mkdir(parents=True)
    for f, data in backups.items():
        dest = backup_dir / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_new(pending, data)
        os.replace(pending, dest)
    write_new(marker, b"")
    global _clean_marker
    _clean_marker = marker

    def restore() -> None:
        for f, data in backups.items():
            (root / f).write_bytes(data)
            assert (root / f).read_bytes() == data, f"restore of {f} did not stick"
        clear_pycache(root)
        write_new(marker, b"")

    for sig in STOP_SIGNALS:
        signal.signal(sig, exit_on_signal)

    print(f"out {out}", flush=True)
    # An earlier run's results would sit beside those of a run that stops or crashes early.
    (out / "results.jsonl").unlink(missing_ok=True)
    (out / "results.txt").unlink(missing_ok=True)
    global _prefixed
    _prefixed = prefixed_bytecode(spec, root)
    _mutated.update(p for f in files for p in (Path(f), (root / f).resolve().relative_to(root)))
    if clear_pycache(root):
        print("the tests could run that old bytecode instead of a mutant. Delete it, then run again."
              " Stopping.", flush=True)
        return 5
    base = run_tests(spec, root, spec["baseline"],
                     timeout=spec.get("escalate_timeout", 2 * spec.get("timeout", 300))
                     if is_script(spec) else None)
    line = f"BASE {base['status']} {base['secs']}s {base.get('summary', '')}"
    print(line, flush=True)
    rows = [{"name": "BASE", **clean(base)}]
    if base["status"] != "green":
        print("baseline is not green; every mutant would read as caught. Stopping.", flush=True)
        (out / "results.txt").write_text(line + "\n", encoding="utf-8")
        return 2

    survivors = []
    try:
        stop = [] if opts.no_setup else setup_mutants(spec, root, out, files, restore)
        if stop:
            (out / "results.txt").write_text("\n".join([line, *stop]) + "\n", encoding="utf-8")
            return 4
        for m in mutants:
            why = apply(root, m)
            if why:
                row = {"name": m["name"], "status": "not-applied", "why": why}
            else:
                clear_pycache(root)
                row = {"name": m["name"],
                       **clean(run_tests(spec, root, m["select"] if "select" in m else spec["select"]))}
                restore()
                if row["status"] == "green":
                    survivors.append(m)
                elif row["status"] == "no-tests":
                    row["why"] = "the selection collected no tests"
            rows.append(row)
            verdict = {"red": "CAUGHT", "green": "SURVIVED", "timeout": "TIMEOUT"}.get(
                row["status"], row["status"].upper())
            first = row.get("failed", [])[:1]
            print(f"{verdict:12} {row.get('secs', '')!s:>7}  {m['name']}"
                  f"{'  <- ' + first[0] if first else ''}{'  (' + row['why'] + ')' if row.get('why') else ''}",
                  flush=True)

        if survivors and not opts.no_escalate and spec.get("escalate"):
            rows.extend(escalate(spec, root, out, survivors, backups, restore, opts))
        elif survivors and not opts.no_escalate:
            print("the spec has no escalate selection, so the survivors were not escalated.",
                  flush=True)
    finally:
        last_restore(restore)

    with (out / "results.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    scoped = [r for r in rows if r["name"] not in ("BASE", "MAP") and not r.get("escalated")]
    caught = sum(1 for r in scoped if r.get("status") == "red")
    applied = sum(1 for r in scoped if r.get("status") != "not-applied")
    print(f"applied {applied} caught {caught} survived-scoped {len(survivors)} results {out}",
          flush=True)
    (out / "results.txt").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return 3 if any(r.get("name") == "MAP" and r.get("status") != "green" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
