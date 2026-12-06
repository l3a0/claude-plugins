#!/usr/bin/env python3
"""Run the facts that two role checks in scripts/gen_team.py state, and hold the sentences that state them.

    python3 tests/test_role_facts.py

`python3 scripts/gen_team.py --check` only compares the agent files with the
generator, so a check that states a false fact passes it. The review of pull
request 151 found that a mutant deleting the test engineer's sentence on
`__suppress_context__` survived. This test covers three facts:

1. Python sets `__suppress_context__` for any `raise ... from`, while the trace
   of a refusal raised `from err` still prints the chained error.
2. A pattern such as `.*` also matches a message that quotes its input.
3. The base64 of a fake value alone is often not found inside the base64 of a
   longer string that holds it, as whenever the value does not start a
   multiple of three bytes in, so a search decodes first.

For each fact it runs Python and asserts the outcome, and it asserts that the
check still holds the words that state the fact, so deleting or changing those
words fails the test and sends whoever edits them back here. A reversal written
elsewhere in the same sentence, or in any other clause of either check, still
passes, so the checks are still read by review.
"""

import base64
import pathlib
import re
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


# Python names a class by its module in a trace, except for __main__.
REFUSED = "Refused" if Refused.__module__ == "__main__" else f"{Refused.__module__}.Refused"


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
security = role_check("security-reviewer", "Check that error messages, exceptions and logs from code that holds a credential")
check("the test engineer's no-quote check is in gen_team.py", bool(tester))
check("the security reviewer's error-text check is in gen_team.py", bool(security))

# Fact 1: a chained error.
check("the test engineer's check states fact 1",
      "Python sets `__suppress_context__` for any `raise ... from`, so a refusal raised `from err` "
      "passes a check on that attribute while its trace still prints the error." in tester)
by_from = raised("from err")
check("`raise ... from err` sets __suppress_context__", by_from.__suppress_context__ is True)
check("`raise ... from None` sets it too", raised("from None").__suppress_context__ is True)
check("the trace of `raise ... from err` prints the chained error",
      trace_without_frames(by_from) == [
          "Traceback (most recent call last):",
          "ValueError: FAKE-KEY-123",
          "",
          "The above exception was the direct cause of the following exception:",
          "",
          "Traceback (most recent call last):",
          f"{REFUSED}: refused",
      ])
check("the trace of `raise ... from None` prints only the refusal",
      trace_without_frames(raised("from None")) == ["Traceback (most recent call last):", f"{REFUSED}: refused"])
check("str() of a chained refusal shows none of the chained error",
      str(by_from) == "refused" and str(raised("implicit")) == "refused")

# Fact 2: a loose pattern matches a quote.
check("the test engineer's check states fact 2",
      "matches it with a pattern that admits only that part's own format and no input the test supplied, "
      "since a pattern such as `.*` also matches a quote" in tester)
check("`.*` matches a message that quotes its input",
      re.fullmatch(r"refused at \d{2}:\d{2}:\d{2}: .*", "refused at 12:30:01: key FAKE-KEY-123") is not None)

# Fact 3: base64 is searched after decoding.
check("the security reviewer's check states fact 3",
      "after decoding each encoded run the output holds, such as base64 or URL encoding, because the encoding "
      "of a fake value alone is often not found inside the encoding of a longer string that holds it, as with "
      "base64 whenever the value does not start a multiple of three bytes in" in security)
fake = b"FAKE-PASS-456"
header = base64.b64encode(b"user:" + fake).decode()
check("the plain fake value is not in a base64 Basic header", fake.decode() not in header)
check("the base64 of the fake value alone is not in it, since `user:` is five bytes",
      base64.b64encode(fake).decode() not in header)
check("it is found after a prefix of three bytes when it ends the string",
      base64.b64encode(fake).decode() in base64.b64encode(b"ab:" + fake).decode())
check("decoding the header finds the fake value", fake in base64.b64decode(header))

if failures:
    sys.exit(f"{len(failures)} check(s) failed")
print("all role facts hold")
