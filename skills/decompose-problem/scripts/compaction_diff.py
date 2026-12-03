#!/usr/bin/env python3
"""Check that a rewrite of an issue body lost none of five kinds of item.

Usage:
    compaction_diff.py BEFORE AFTER [--repo OWNER/NAME]

BEFORE and AFTER are two versions of one Markdown body, such as an issue body
before and after a compaction. Either may be `-`, which reads standard input.

The script collects five kinds of item from each side and compares them as
sets, so an item that moved, or a second telling that was cut, counts as kept.

1. code: each inline code span, and each non-blank line of a fenced code block,
   with the fence's own indent removed. Whitespace inside a span is collapsed,
   because rewrapping a paragraph can move a line break into one.
2. refs: each issue or pull request reference, written `#12`, `owner/name#12`,
   or as a link to an issue or pull request on github.com. A link and the
   `owner/name#12` form count as the same reference. With --repo, a reference
   into that repository also counts as the same item as the bare `#12`.
3. links: each other URL, and each link to an issue or pull request that goes
   further than the number, such as one to a comment on it.
4. headings: each ATX heading, with its level, such as `## Tests`.
5. numbers: each word of the prose that holds a digit, outside code,
   references and links, kept whole with its sign, separators, letters and
   any unit written against it, so `close-20`, `-0.5%`, `~3`, `1,038`,
   `18.3M` and `4af721b` are each one item. Punctuation around a word is
   trimmed, and so is a trailing "'s". The markers of a numbered list, such as
   `3.`, are not counted, so merging or renumbering list items is not a loss.
   A line that starts like a marker counts as one only where a list can start:
   after a blank line, inside a list, or as `1.`, so a number that a hard wrap
   put at the start of a line in a paragraph still counts.

It reads Markdown by patterns rather than with a parser, so some forms pass
unread, and a fact held only in one of them can be lost without a report.

1. A setext heading, a title underlined with `===` or `---`.
2. An indented code block. Its lines count as prose, so its numbers count, and
   a fence line inside one opens a fence.
3. A fact held in words alone, such as "three", "halts" against "does not
   halt", a time zone, a unit written as its own word, or which row of a table
   a number sits in. A fence's info string, such as `bash`, is not compared.
4. A reference in another form, such as "issue 12" or `GH-12`.
5. How often an item appears. A count is not compared, so cutting one of two
   tellings is never reported, and neither is cutting the only telling of a
   fact whose every item also stands elsewhere in the body.

So the script narrows what the prose read must catch, and does not replace it.

It prints, for each kind, what the after side lost and what it gained, with
control characters shown as escapes, then the word counts of both sides. It
exits 1 when the after side lost any item, and lists each one, and 0 when it
lost none. Exit 1 stops a loop until each lost item is restored or accounted
for, as the skill's steps say. A gained item is printed for review and does
not fail the check. A file it cannot read, a side that is empty, or an error
inside the script stops it with exit 2, so exit 1 always comes with its list.
An empty side exits 2 because a failed fetch saved as an empty file would
otherwise compare as a body with nothing to lose. It uses the standard library
only, and reads no network and writes no file.
"""

import argparse
import re
import sys

KINDS = ("code", "refs", "links", "headings", "numbers")

FENCE_OPEN = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
GITHUB_REF_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)([^\s)>\]]*)")
URL = re.compile(r"https?://[^\s)>\]]+")
HASH_REF = re.compile(r"#(\d+)\b")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+([^\n]*)$", re.M)
LIST_MARKER = re.compile(r"^[ \t]*(\d{1,9})[.)](?=[ \t]|$)")
BULLET = re.compile(r"^[ \t]*[-*+](?=[ \t]|$)")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

URL_TAIL = ".,;:!?"
WORD_LEAD = "([{<\"'*_|\\“‘"
WORD_TAIL = ".,;:!?([)]}>\"'*_~|”’"


def split_fences(text):
    """Return the text outside fenced code blocks, and the lines inside them."""
    outside, inside = [], []
    fence = indent = None
    for line in text.split("\n"):
        if fence is None:
            opened = FENCE_OPEN.match(line)
            # A backtick in a backtick fence's info string makes the line an inline span, as in CommonMark.
            if opened and not (opened.group(2)[0] == "`" and "`" in opened.group(3)):
                indent, fence = opened.group(1), opened.group(2)
                outside.append("")
            else:
                outside.append(line)
            continue
        bare = line.strip()
        if bare and set(bare) == {fence[0]} and len(bare) >= len(fence):
            fence = None
        else:
            if line.startswith(indent):
                line = line[len(indent):]
            if line.strip():
                inside.append(line.rstrip())
        outside.append("")
    return "\n".join(outside), inside


def heading_title(raw):
    """Return a heading's text without its closing run of hashes."""
    title = raw.rstrip(" \t")
    bare = title.rstrip("#")
    if bare != title and (not bare or bare[-1] in " \t"):
        title = bare.rstrip(" \t")
    return title


def ref_key(repo, number, home):
    if repo and home and repo.lower() == home.lower():
        repo = None
    return f"{repo}#{number}" if repo else f"#{number}"


def name_char(ch):
    return ch.isalnum() or ch in "_.-"


def qualifier_before(text, end):
    """Return (start, "owner/name") when text[:end] ends with one, else None.

    A walk stops at the `#` before it, so the walks of every reference together
    cover the text about once, where a pattern search would rescan each run.
    """
    i = end
    while i > 0 and name_char(text[i - 1]):
        i -= 1
    if i == end or i == 0 or text[i - 1] != "/":
        return None
    j = k = i - 1
    while k > 0 and name_char(text[k - 1]):
        k -= 1
    if k == j or (k > 0 and (name_char(text[k - 1]) or text[k - 1] in "/#")):
        return None
    return k, f"{text[k:j]}/{text[i:end]}"


def take_refs(prose, found, home):
    """Collect each `#N` and `owner/name#N`, and return the prose without them."""
    pieces, last = [], 0
    for match in HASH_REF.finditer(prose):
        start, repo = match.start(), None
        if start and (name_char(prose[start - 1]) or prose[start - 1] in "/#"):
            qualified = qualifier_before(prose, start)
            if qualified is None:
                continue  # A # after a word or a path, such as `item.html#4`, is no reference.
            start, repo = qualified
        found["refs"].add(ref_key(repo, match.group(1), home))
        pieces.append(prose[last:start])
        pieces.append(" ")
        last = match.end()
    pieces.append(prose[last:])
    return "".join(pieces)


def drop_list_markers(prose):
    """Return the prose with each numbered-list marker blanked, where a list can start or goes on."""
    out, in_list, after_blank = [], False, True
    for line in prose.split("\n"):
        if not line.strip():
            after_blank = True
            out.append(line)
            continue
        marker = LIST_MARKER.match(line)
        if marker and (after_blank or in_list or marker.group(1) == "1"):
            in_list = True
            line = " " + line[marker.end():]
        elif BULLET.match(line):
            in_list = True
        elif after_blank and not line[:1].isspace():
            in_list = False
        after_blank = False
        out.append(line)
    return "\n".join(out)


def number_words(prose):
    """Yield each word of the prose that holds a digit, trimmed of the punctuation around it."""
    for word in drop_list_markers(prose).split():
        word = word.lstrip(WORD_LEAD).rstrip(WORD_TAIL)
        for suffix in ("'s", "’s"):
            if word.endswith(suffix):
                word = word[: -len(suffix)].rstrip(WORD_TAIL)
        if any(ch.isdigit() for ch in word):
            yield word


def collect(text, home=None):
    """Return a dict of the five kinds, each a set of strings."""
    prose, fenced = split_fences(text)
    found = {kind: set() for kind in KINDS}

    found["code"].update(fenced)

    for level, raw in HEADING.findall(prose):
        title = heading_title(raw)
        if title:
            found["headings"].add(f"{level} {title}")
    prose = HEADING.sub(lambda m: heading_title(m.group(2)), prose)

    def take_span(match):
        body = " ".join(match.group(2).split())
        if body:
            found["code"].add(body)
        return " "

    # A blank line ends a paragraph, and no code span runs past one.
    prose = "\n\n".join(SPAN.sub(take_span, block) for block in re.split(r"\n[ \t]*\n", prose))

    def take_ref_url(match):
        found["refs"].add(ref_key(match.group(1), match.group(2), home))
        tail = match.group(3).rstrip(URL_TAIL)
        if tail.strip("/"):
            found["links"].add(match.group(0).rstrip(URL_TAIL))
        return " "

    prose = GITHUB_REF_URL.sub(take_ref_url, prose)

    def take_url(match):
        found["links"].add(match.group(0).rstrip(URL_TAIL))
        return " "

    prose = URL.sub(take_url, prose)
    prose = take_refs(prose, found, home)
    found["numbers"].update(number_words(prose))
    return found


def read(path):
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        print(f"compaction_diff.py: cannot read {path}: {error}", file=sys.stderr)
        sys.exit(2)
    # Standard input keeps Windows line endings where open() does not.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        print(f"compaction_diff.py: {path} is empty, so there is nothing to compare", file=sys.stderr)
        sys.exit(2)
    return text


def shown(item):
    return CONTROL.sub(lambda m: f"\\x{ord(m.group()):02x}", item)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--repo", help="OWNER/NAME whose references may be written as a bare #N")
    args = parser.parse_args(argv)
    if args.before == "-" and args.after == "-":
        parser.error("only one side can read standard input")

    before_text, after_text = read(args.before), read(args.after)
    try:
        before, after = collect(before_text, args.repo), collect(after_text, args.repo)
    except Exception as error:  # Exit 1 must always come with its list of lost items.
        print(f"compaction_diff.py: failed while reading the bodies: {error!r}", file=sys.stderr)
        return 2

    lost_total = 0
    for kind in KINDS:
        lost = sorted(before[kind] - after[kind])
        gained = sorted(after[kind] - before[kind])
        lost_total += len(lost)
        print(f"{kind}: {len(lost)} lost, {len(gained)} gained")
        for item in lost:
            print(f"  lost:   {shown(item)}")
        for item in gained:
            print(f"  gained: {shown(item)}")
    print(f"words: {len(before_text.split())} -> {len(after_text.split())}")
    if lost_total:
        print(f"FAIL: the after side lost {lost_total} item(s). Restore each one, or account for it.")
        return 1
    print("ok: the after side lost none of the five kinds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
