#!/usr/bin/env python3
"""Fail on a tracked Python file that warns when Python compiles it.

An invalid escape such as `\\.` in a normal string compiles today, because
Python keeps an unknown escape as written, but it warns. Python 3.12 and later
raise a SyntaxWarning, earlier versions a DeprecationWarning, and the Python
documentation says a later version will make it an error. So the test compiles
every tracked file and fails on either warning, whichever version runs it.
"""
import pathlib
import subprocess
import sys
import warnings

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATEGORIES = (SyntaxWarning, DeprecationWarning)


def compile_warnings(source, name="<test>"):
    """Return each SyntaxWarning or DeprecationWarning compiling source raises, as text."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        compile(source, name, "exec")
    return [
        f"{name}:{w.lineno}: {w.category.__name__}: {w.message}"
        for w in caught
        if issubclass(w.category, CATEGORIES)
    ]


assert compile_warnings('x = "a\\.b"\n', "f.py")[0].startswith("f.py:1: ")
assert len(compile_warnings('x = "a\\.b"\n')) == 1
assert compile_warnings('x = "a\\\\.b"\n') == []
assert compile_warnings('x = r"a\\.b"\n') == []
assert len(compile_warnings('x = """\nline\n[0-9]+\\.\n"""\n')) == 1

files = subprocess.check_output(["git", "ls-files", "*.py"], cwd=ROOT, text=True).split()
for known in ("scripts/gen_team.py", "scripts/gen_seats.py", "hooks/board_guard.py", "tests/test_compile_warnings.py"):
    assert known in files, f"git ls-files did not list {known}"
failures = [
    found
    for name in files
    for found in compile_warnings((ROOT / name).read_text(encoding="utf-8"), name)
]
for failure in failures:
    print("FAIL", failure)
version = sys.version.split()[0]
if failures:
    print(f"FAIL {len(failures)} warnings in {len(files)} files compiled on Python {version}")
    sys.exit(1)
print(f"ok {len(files)} files compiled on Python {version}")
