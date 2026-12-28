#!/usr/bin/env python3
"""Hold the limits of the held-out-test skill, the order of its steps and its links.

    python3 tests/test_held_out_test.py

The skill's safety is text that a session and its reviewing agents read, so a
dropped line fails nothing on its own. This holds the lines that keep an agent
off the held-out prices and keep the window from loading twice, and it holds
that the skill quotes no pass bar while the owner's ruling is open. It cannot
tell whether the text is good advice, which is for review.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FOLDER = ROOT / "skills/held-out-test"
SKILL = (FOLDER / "SKILL.md").read_text(encoding="utf-8")
PLANTED = (FOLDER / "planted-mistakes.md").read_text(encoding="utf-8")
LIMITS = (FOLDER / "templates/review-limits.md").read_text(encoding="utf-8")

failures = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def section(text, heading):
    """The text under one heading, up to the next heading of its level or above."""
    level = len(heading) - len(heading.lstrip("#"))
    body = text.split(f"\n{heading}", 1)[1]
    return re.split(rf"\n#{{1,{level}}} ", body, maxsplit=1)[0]


def anchors(path):
    """GitHub's anchor for each heading of a page."""
    heads = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in heads}


listed = re.findall(r"^\d+\. (.+)\.$", section(SKILL, "## The steps").split("\n### ")[0], re.M)
heads = re.findall(r"^### \d+\. (.+)$", SKILL, re.M)
check("the list of steps names each step's heading, in order", len(heads) == 8 and listed == heads)
places = [next((i for i, head in enumerate(heads) if head.startswith(start)), -1)
          for start in ("Write the rules", "Rehearse", "Review it", "Load the window once", "Save the run", "Report")]
check("the rules, the rehearsal and the merge come before the load, and the save before the report",
      -1 not in places and places == sorted(places))

always = section(SKILL, "## Three limits that hold throughout")
check("only the owner's merge approves the load", "Only the owner's merge of the written test approves the load." in always)
check("the session itself keeps off the prices", "That covers the session as well as its agents" in always)
check("no price, store name, account or path is published",
      "No price, bucket name, account id or machine path goes in a tracked file, an issue, a pull request or a comment." in always)

load = section(SKILL, "### 6. Load the window once")
check("a second load needs five conditions", "only where all five of these hold" in load
      and len(re.findall(r"^\d\. ", load.split("only where all five of these hold")[1].split("Otherwise load nothing")[0], re.M)) == 5)
check("the session never signs in itself", "The session never signs in itself." in load)

hard = section(LIMITS, "## HARD LIMIT ON EVERY AGENT")
for words in (
    "Look up no price of the window by any route: a file, a chart, a web page, a market-data tool or memory.",
    "Never load the window.",
    "Run no cloud command and sign in nowhere.",
    "Quote no price, fill or daily result in a reply, a file or a comment.",
    "Work out no new figure on those years",
):
    check(f"the hard limit says: {words}", words in hard)
check("each prompt carries the hard limit too", "Copy the hard limit into each lens's and each verifier's prompt too." in LIMITS)

bar = section(SKILL, "### 2. Write the rules and the pass bar")
check("the pass bar points at the open ruling", "https://github.com/l3a0/quantitative-trading/issues/852" in bar)
check("no page of the skill quotes a pass bar or a ratio",
      not re.search(r"(?<![\d.])\d\.\d+(?![\d.])", SKILL + PLANTED + LIMITS))

for page in sorted(FOLDER.rglob("*.md")):
    for target in re.findall(r"\]\((?!https?:)([^)]+)\)", page.read_text(encoding="utf-8")):
        name, _, anchor = target.partition("#")
        file = (page.parent / name).resolve() if name else page
        ok = file.is_file() and (not anchor or anchor in anchors(file))
        check(f"{page.relative_to(FOLDER)} links to {target}", ok)

sys.exit(1 if failures else 0)
