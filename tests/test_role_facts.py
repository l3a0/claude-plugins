#!/usr/bin/env python3
"""Run the Python facts that two role checks in scripts/gen_team.py state.

    python3 tests/test_role_facts.py

`python3 scripts/gen_team.py --check` only compares the agent files with the
generator, so a check that states a false fact about Python passes it. The
review of pull request 151 found that a mutant deleting the test engineer's
sentence on `__suppress_context__` survived. This test raises the exceptions
the checks describe and asserts what Python does, and it asserts that each
check still states the fact, so a change to either the fact or the sentence
fails here. It pins facts, not wording: each check is searched for the one name
the fact is about.
"""

import base64
import pathlib
import sys
import traceback

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gen_team  # noqa: E402

failures = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def role_check(slug, opening):
    role = next(r for r in gen_team.ROLES if r["slug"] == slug)
    found = [c for c in role["checks"] if c.startswith(opening)]
    return found[0] if len(found) == 1 else ""


def trace_without_frames(exc):
    """Every printed line of exc's trace apart from its stack frames."""
    lines = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).splitlines()
    kept, in_frame = [], False
    for line in lines:
        if line.lstrip().startswith('File "'):
            in_frame = True
            continue
        if in_frame and line.startswith("    "):
            continue
        in_frame = False
        kept.append(line)
    return kept


class Refused(Exception):
    pass


def refuse(chain):
    try:
        raise ValueError("FAKE-KEY-123")
    except ValueError as err:
        if chain == "from err":
            raise Refused("refused") from err
        if chain == "from None":
            raise Refused("refused") from None
        raise Refused("refused")


def raised(chain):
    try:
        refuse(chain)
    except Refused as exc:
        return exc
    raise AssertionError("refuse() did not raise")


tester = role_check("test-engineer", "Where a test asserts that a message must not quote its input")
check("the test engineer's no-quote check is in gen_team.py", bool(tester))
check("that check names `__suppress_context__` and `raise ... from`",
      "`__suppress_context__`" in tester and "`raise ... from`" in tester)

by_from = raised("from err")
check("`raise ... from err` sets __suppress_context__", by_from.__suppress_context__ is True)
check("the trace of `raise ... from err` still prints the chained error",
      any("FAKE-KEY-123" in line for line in trace_without_frames(by_from)))
check("a check on __suppress_context__ alone cannot tell `from err` from `from None`",
      raised("from None").__suppress_context__ is True)
check("the trace of `raise ... from None` prints only the refusal",
      trace_without_frames(raised("from None")) == ["Traceback (most recent call last):", "Refused: refused"])
check("str() of a chained refusal shows none of the chained error",
      str(by_from) == "refused" and str(raised("implicit")) == "refused")

security = role_check("security-reviewer", "Check that error messages, exceptions and logs from code that holds a credential")
check("the security reviewer's error-text check is in gen_team.py", bool(security))
check("that check names base64 as a form a search must also try", "base64" in security)
basic = base64.b64encode(b"user:FAKE-PASS-456").decode()
check("a search for a planted value misses it inside a base64 Basic header", "FAKE-PASS-456" not in basic)

if failures:
    sys.exit(f"{len(failures)} check(s) failed")
print("all role facts hold")
