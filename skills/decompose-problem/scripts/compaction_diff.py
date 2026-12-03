#!/usr/bin/env python3
"""Check that a rewrite of an issue body lost no fact a reader could look up.

Usage:
    compaction_diff.py BEFORE AFTER [--repo OWNER/NAME]

BEFORE and AFTER are two versions of one Markdown body, such as an issue body
before and after a compaction. Either may be `-`, which reads standard input,
so a live body can come straight from `gh issue view N --json body -q .body`.

The script collects five kinds of item from each side and compares them as
sets, so an item that moved, or a second telling that was cut, counts as kept.

1. code: each inline code span, and each non-blank line of a fenced code block.
   Whitespace inside a span is collapsed, because rewrapping a paragraph can
   move a line break into one.
2. refs: each issue or pull request reference, written `#12`, `owner/name#12`,
   or as a link to an issue or pull request on github.com. A link and the
   `owner/name#12` form count as the same item. With --repo, a reference into
   that repository also counts as the same item as the bare `#12`.
3. links: each other URL.
4. headings: each ATX heading, with its level, such as `## Tests`.
5. numbers: each number in the prose outside code, references and links. A
   number keeps its separators, so `1,038`, `2026-12-03` and `15:40` are each
   one item.

It reads Markdown by patterns rather than with a parser, so some forms pass
unread, and a fact held only in one of them can be lost without a report.

1. A setext heading, a title underlined with `===` or `---`.
2. An indented code block. Its lines count as prose, so its numbers count.
3. A number written as a word, such as "three".
4. A reference in another form, such as "issue 12" or `GH-12`.
5. How often an item appears. A count is not compared, so cutting one of two
   tellings is never reported, and neither is cutting the only telling of a
   fact whose every item also stands elsewhere in the body.

It prints, for each kind, what the after side lost and what it gained, then the
word counts of both sides. It exits 1 when the after side lost any item, so a
loop can gate on it, and 0 when it lost none. A gained item is printed for
review and does not fail the check. A file it cannot read stops it with exit 2.
It uses the standard library only, and reads no network and writes no file.
"""

import argparse
import re
import sys

KINDS = ("code", "refs", "links", "headings", "numbers")

FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
GITHUB_REF_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)[^\s)>\]]*")
URL = re.compile(r"https?://[^\s)>\]]+")
REF = re.compile(r"(?<![\w/#])(?:([\w.-]+/[\w.-]+))?#(\d+)\b")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$", re.M)
NUMBER = re.compile(r"(?<!\d)\d+(?:[.,:/-]\d+)*%?")


def split_fences(text):
    """Return the text outside fenced code blocks, and the stripped lines inside them."""
    outside, inside = [], []
    fence = None
    for line in text.split("\n"):
        if fence is None:
            opened = FENCE_OPEN.match(line)
            if opened:
                fence = opened.group(1)
                outside.append("")
            else:
                outside.append(line)
            continue
        closing = re.match(r"^ {0,3}(" + re.escape(fence[0]) + "{" + str(len(fence)) + r",})[ \t]*$", line)
        if closing:
            fence = None
        elif line.strip():
            inside.append(line.strip())
        outside.append("")
    return "\n".join(outside), inside


def ref_key(repo, number, home):
    if repo and home and repo.lower() == home.lower():
        repo = None
    return f"{repo}#{number}" if repo else f"#{number}"


def collect(text, home=None):
    """Return a dict of the five kinds, each a set of strings."""
    prose, fenced = split_fences(text)
    found = {kind: set() for kind in KINDS}

    found["code"].update(fenced)

    for level, title in HEADING.findall(prose):
        found["headings"].add(f"{level} {title.strip()}")
    prose = HEADING.sub(lambda m: m.group(2), prose)

    def take_span(match):
        body = " ".join(match.group(2).split())
        if body:
            found["code"].add(body)
        return " "

    # A blank line ends a paragraph, and no code span runs past one.
    prose = "\n\n".join(SPAN.sub(take_span, block) for block in re.split(r"\n[ \t]*\n", prose))

    def take_ref_url(match):
        found["refs"].add(ref_key(match.group(1), match.group(2), home))
        return " "

    prose = GITHUB_REF_URL.sub(take_ref_url, prose)

    def take_url(match):
        found["links"].add(match.group(0).rstrip(".,;:!?"))
        return " "

    prose = URL.sub(take_url, prose)

    def take_ref(match):
        found["refs"].add(ref_key(match.group(1), match.group(2), home))
        return " "

    prose = REF.sub(take_ref, prose)
    found["numbers"].update(NUMBER.findall(prose))
    return found


def read(path):
    try:
        if path == "-":
            return sys.stdin.read()
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        print(f"compaction_diff.py: cannot read {path}: {error}", file=sys.stderr)
        sys.exit(2)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--repo", help="OWNER/NAME whose references may be written as a bare #N")
    args = parser.parse_args(argv)
    if args.before == "-" and args.after == "-":
        parser.error("only one side can read standard input")

    before_text, after_text = read(args.before), read(args.after)
    before, after = collect(before_text, args.repo), collect(after_text, args.repo)

    lost_total = 0
    for kind in KINDS:
        lost = sorted(before[kind] - after[kind])
        gained = sorted(after[kind] - before[kind])
        lost_total += len(lost)
        print(f"{kind}: {len(lost)} lost, {len(gained)} gained")
        for item in lost:
            print(f"  lost:   {item}")
        for item in gained:
            print(f"  gained: {item}")
    print(f"words: {len(before_text.split())} -> {len(after_text.split())}")
    if lost_total:
        print(f"FAIL: the after side lost {lost_total} item(s). Restore each one, or account for it.")
        return 1
    print("ok: the after side lost nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
