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
   trimmed, and so is a trailing "'s". A number of up to nine digits that
   opens a line, or a line of a quote, and ends in a dot or a parenthesis,
   such as a list's `3.` or `> 3)`, is its own item, printed as `3.`, so a
   `3` cut from a sentence is reported while a list still holds `3.`. One
   inside a code span is code. Merging, renumbering or bulleting a numbered
   list therefore shows the markers it dropped as lost. Such an item is a
   false alarm only where it was a list marker. In three cases a number at
   the start of a line and another number of the same value count as one
   item, so cutting one passes while the other stays, and the side-by-side
   read checks them:
   1. A sentence's number that a hard wrap put at the start of a line, such
      as the `2.` in `holds more than` / `2. It halts`, counts the same as a
      list marker `2.`.
   2. A numbered marker after a bullet on the same line, such as `- 3.`,
      counts the same as a `3` in a sentence.
   3. A number of ten digits or more at the start of a line counts the same
      as that number in a sentence.

It reads Markdown by patterns rather than with a parser, so some forms pass
unread, and a fact held only in one of them can be lost without a report.

1. A setext heading, a title underlined with `===` or `---`, and a heading
   inside a quote or a list item, including one on the marker's line, such as
   `- ## Tests`.
2. An indented code block. Its lines count as prose, so its numbers count, and
   a fence line inside one opens a fence, as does a fence line indented four or
   more columns that continues a paragraph. The script finds fences by
   patterns, so a fence it misreads turns the code and prose after it around,
   and every fenced block still needs reading side by side. It misreads some
   fences on a list marker's line, such as `2. ```text` inside a paragraph,
   which GitHub reads as text, so it lists each fence it opens on a list
   marker's line, outside a quote, by its line number for that read. A
   tilde-fenced block inside a quote, such as `> ~~~bash` or `> 1. ~~~bash`,
   is read as prose and not listed, so a code line in it with no digit can be
   lost without a report. A backtick-fenced one is read as one code span, so a
   change inside it is reported.
3. A fact held in words alone, such as "three", "halts" against "does not
   halt", a time zone, a unit written as its own word, a mark of feet or
   inches, as in `6'` against `6"`, or which row of a table a number sits in.
   A fence's info string, such as `bash`, is not compared.
4. A reference in another form, such as "issue 12" or `GH-12`.
5. How often an item appears. A count is not compared, so cutting one of two
   tellings is never reported, and neither is cutting the only telling of a
   fact whose every item also stands elsewhere in the body.
6. Code written as HTML, such as `<code>`, a link with a relative target, a
   URL whose scheme is not `http` or `https`, such as `mailto:`, a link
   written without a scheme, such as `www.example.org`, and the part of a URL
   after a `)`, `]` or `>`, such as `_fraction` in
   `wiki/Kelly_(criterion)_fraction`.
7. A backtick escaped with a backslash, which shifts how the code spans after
   it pair up.

So the script narrows what the prose read must catch, and does not replace it.

It prints, for each kind, what the after side lost and what it gained, then
the word counts of both sides, then the line of each fence it opens on a list
marker's line, on each side, with `read side by side:` before it. Its line
numbers count a lone carriage return as a line break, as GitHub does. Three sorts of character print as an escape,
written `\\xNN`, `\\uNNNN` or `\\UNNNNNNNN`.

1. Every control, format, separator, private-use or unassigned character,
   other than a tab and a plain space.
2. Every character Unicode marks as default-ignorable, such as variation
   selectors and fillers.
3. Any character the terminal cannot show.

A backslash prints doubled, so the text of an escape never looks like the
character it stands for. A NUL is read as U+FFFD, as GitHub shows it, so it
prints as that character. It exits 1 when the after side lost any item, and
lists each one, and 0 when it lost none. Exit 1 stops a loop until each lost
item is restored or accounted for, as the skill's rules say. A gained item is printed for review and does
not fail the check. A file it cannot read, a side that is empty, a side
longer than 262,144 characters once each Windows line ending counts as one,
or an error inside the script stops it with exit 2, so exit 1 always comes
with its list.
An empty side exits 2 because a failed fetch saved as an empty file would
otherwise compare as a body with nothing to lose. It uses the standard library
only, and reads no network and writes no file.
"""

import argparse
import re
import sys
import unicodedata

KINDS = ("code", "refs", "links", "headings", "numbers")

# Four times the 65,536 characters GitHub allows in an issue body. A longer side exits 2, because some
# crafted inputs take time that grows with the square of their length.
MAX_CHARS = 262144
# A number at the start of a line, or of a quoted line, followed by a dot or a parenthesis, such as a
# list's `3.` or `> 3)`.
LINE_NUMBER = re.compile(r"^([ \t]*(?:>[ \t]*)*)(\d{1,9})([.)])(?=[ \t]|$)", re.M)
# What stands in the prose for a line-start number until code spans are read. It is not blank, so no
# line turns blank, and it holds no digit. The body's own NUL characters are read as U+FFFD first, as
# GitHub shows them, so none can pass for one.
PLACE = re.compile("\x00([a-z]+)\x00")
# A list marker, such as `-`, `*`, `+`, `3.` or `3)`.
MARKER = re.compile(r"(\d{1,9})[.)]|[-*+]")
FENCE_OPEN = re.compile(r"(`{3,}|~{3,})(.*)$")
SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
GITHUB_REF_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)([^\s)>\]]*)")
URL = re.compile(r"https?://[^\s)>\]]+")
HASH_REF = re.compile(r"#(\d+)\b")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+([^\n]*)$", re.M)
# Control characters, format characters such as zero-width and bidirectional marks, unassigned and
# private-use characters, surrogates, and separators. A tab and a plain space print as they are.
HIDDEN = {"Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp", "Zs"}
# Characters Unicode marks as default-ignorable that are not format characters, such as
# variation selectors and fillers, which print as nothing.
IGNORABLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x3164, 0x3164),
             (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))

URL_TAIL = ".,;:!?*_\"'~|"
WORD_LEAD = "([{\"'*_|\\“‘"
WORD_TAIL = ".,;:!?([)]}>\"'*_~|”’"


def columns(lead, start=0):
    """Return how many columns the text fills from column `start`, with tab stops every four columns."""
    width = start
    for ch in lead:
        width = width + 4 - width % 4 if ch == "\t" else width + 1
    return width - start


def dedent(line, width):
    """Remove up to `width` columns of the spaces and tabs that open the line.

    A tab that runs past `width` leaves the columns it has left as spaces.
    """
    done = 0
    for index, ch in enumerate(line):
        if ch not in " \t" or done >= width:
            return " " * (done - width) + line[index:] if done > width else line[index:]
        done = done + 4 - done % 4 if ch == "\t" else done + 1
    return ""


def fence_opening(line):
    """Return (width, fence, item) when the line opens a fenced code block, else None.

    `width` is the column the block's lines are measured from. `item` is true when the fence opens
    on the line of one or more list markers, as in `1. ```bash` or `- 1. ```bash`, where the
    block's lines sit under the item's text, from the column after the marker and the one to four
    columns of space that follow it, as GitHub reads a list item.
    """
    rest = line.lstrip(" \t")
    width = columns(line[:len(line) - len(rest)])
    item = False
    while True:
        marker = MARKER.match(rest)
        if not marker:
            break
        after = rest[marker.end():]
        gap = after[:len(after) - len(after.lstrip(" \t"))]
        width += marker.end()
        spaces = columns(gap, width)
        if not 1 <= spaces <= 4:
            return None
        width += spaces
        rest = after[len(gap):]
        item = True
    opened = FENCE_OPEN.match(rest)
    # A backtick in a backtick fence's info string makes the line an inline span, as in CommonMark.
    if not opened or (opened.group(1)[0] == "`" and "`" in opened.group(2)):
        return None
    return width, opened.group(1), item


def split_fences(text):
    """Return the text outside fenced code blocks, the lines inside them, and the line numbers,
    counted from 1, of each fence it opens on a list marker's line, which `main` lists for the
    side-by-side read."""
    outside, inside, items = [], [], []
    fence = width = None
    item = False
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        bare = line.strip(" \t")
        if fence is None:
            opened = fence_opening(line)
            if opened:
                width, fence, item = opened
                if item:
                    items.append(index + 1)
                outside.append("")
            else:
                outside.append(line)
            index += 1
            continue
        deeper = columns(line[:len(line) - len(line.lstrip(" \t"))]) - width
        if item and bare and deeper < 0:
            # A line left of the item's text ends the item, and the fence with it, as GitHub reads
            # it, so the line is read again as a line outside any fence.
            fence = None
            continue
        if bare and set(bare) == {fence[0]} and len(bare) >= len(fence) and deeper <= 3:
            fence = None
        else:
            line = dedent(line, width)
            if line.strip():
                inside.append(line.rstrip())
        outside.append("")
        index += 1
    return "\n".join(outside), inside, items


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


def number_words(prose):
    """Yield each word of the prose that holds a digit, trimmed of the punctuation around it."""
    for word in prose.split():
        word = word.lstrip(WORD_LEAD).rstrip(WORD_TAIL)
        for suffix in ("'s", "’s"):
            if word.endswith(suffix):
                word = word[: -len(suffix)].rstrip(WORD_TAIL)
        if any(ch.isdigit() for ch in word):
            yield word


def collect(text, home=None, item_fences=None):
    """Return a dict of the five kinds, each a set of strings. A list passed as `item_fences` gets
    the line number of each fence `split_fences` opens on a list marker's line."""
    prose, fenced, items = split_fences(text.replace("\x00", "\ufffd"))
    if item_fences is not None:
        item_fences.extend(items)
    found = {kind: set() for kind in KINDS}

    found["code"].update(fenced)
    # A number that opens a line is its own item, kept with its dot, so a list's `3.` and a `3` in a
    # sentence never stand for each other. A placeholder holds its place until code spans are read,
    # and one inside a span gives the span back its text and counts as code, not as a number.
    starts, in_code = [], set()

    def place(match):
        starts.append((match.group(2) + match.group(3), match.group(2) + "."))
        index, letters = len(starts) - 1, ""
        while True:
            index, digit = divmod(index, 26)
            letters += chr(97 + digit)
            if not index:
                break
        return match.group(1) + "\x00" + letters + "\x00"

    def index_of(letters):
        return sum((ord(ch) - 97) * 26 ** power for power, ch in enumerate(letters))

    prose = LINE_NUMBER.sub(place, prose)

    for level, raw in HEADING.findall(prose):
        title = heading_title(raw)
        if title:
            found["headings"].add(f"{level} {title}")
    prose = HEADING.sub(lambda m: heading_title(m.group(2)), prose)

    def restore(match):
        in_code.add(index_of(match.group(1)))
        return starts[index_of(match.group(1))][0]

    def take_span(match):
        body = " ".join(PLACE.sub(restore, match.group(2)).split())
        if body:
            found["code"].add(body)
        return " "

    # A blank line ends a paragraph, and no code span runs past one.
    prose = "\n\n".join(SPAN.sub(take_span, block) for block in re.split(r"\n[ \t]*\n", prose))

    def trimmed(match, text):
        # An inline link's target, as in `[doc](url)` or `<url>`, is kept whole, as GitHub keeps it.
        start = match.start()
        if prose_now[max(0, start - 2):start] == "](" or prose_now[start - 1:start] == "<":
            return text
        return text.rstrip(URL_TAIL)

    def take_ref_url(match):
        found["refs"].add(ref_key(match.group(1), match.group(2), home))
        tail = trimmed(match, match.group(3))
        if tail.strip("/"):
            found["links"].add(trimmed(match, match.group(0)))
        return " "

    prose_now = prose
    prose = GITHUB_REF_URL.sub(take_ref_url, prose)

    def take_url(match):
        found["links"].add(trimmed(match, match.group(0)))
        return " "

    prose_now = prose
    prose = URL.sub(take_url, prose)
    prose = take_refs(prose, found, home)
    found["numbers"].update(item for index, (_, item) in enumerate(starts) if index not in in_code)
    found["numbers"].update(number_words(PLACE.sub(" ", prose)))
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
    if len(text) > MAX_CHARS:
        print(f"compaction_diff.py: {path} holds more than {MAX_CHARS:,} characters, four times GitHub's limit on an issue body", file=sys.stderr)
        sys.exit(2)
    return text


def escape(ch):
    code = ord(ch)
    if code < 0x100:
        return f"\\x{code:02x}"
    return f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}"


def hidden(ch):
    if ch in "\t ":
        return False
    code = ord(ch)
    return unicodedata.category(ch) in HIDDEN or any(low <= code <= high for low, high in IGNORABLE)


def shown(item):
    # A backslash prints doubled, so the text of an escape never looks like the escape itself.
    return "".join(escape(ch) if hidden(ch) else "\\\\" if ch == "\\" else ch for ch in item)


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
        # A character the terminal's encoding lacks prints as an escape rather than stopping the list.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")
        before_items, after_items = [], []
        before = collect(before_text, args.repo, before_items)
        after = collect(after_text, args.repo, after_items)
        lines, lost_total = [], 0
        for kind in KINDS:
            lost = sorted(before[kind] - after[kind])
            gained = sorted(after[kind] - before[kind])
            lost_total += len(lost)
            lines.append(f"{kind}: {len(lost)} lost, {len(gained)} gained")
            lines.extend(f"  lost:   {shown(item)}" for item in lost)
            lines.extend(f"  gained: {shown(item)}" for item in gained)
        lines.append(f"words: {len(before_text.split())} -> {len(after_text.split())}")
        # The script reads a fence on a list item's line by patterns and misreads some of them, so
        # each one it opens is listed for the side-by-side read rather than trusted. The line says
        # what the script read, because GitHub may read no fence there.
        for side, items in (("before", before_items), ("after", after_items)):
            lines.extend(f"read side by side: {side} line {number} is where the script read a fence opening on a list item's line"
                         for number in items)
        if lost_total:
            lines.append(f"FAIL: the after side lost {lost_total} item(s). Restore each one, or account for it.")
        else:
            lines.append("ok: the after side lost none of the five kinds. The two bodies still need reading side by side, every fenced block included.")
        print("\n".join(lines), flush=True)
    except Exception as error:  # Exit 1 must always come with its whole list of lost items.
        print(f"compaction_diff.py: failed while comparing the bodies: {error!r}", file=sys.stderr)
        return 2
    return 1 if lost_total else 0


if __name__ == "__main__":
    sys.exit(main())
