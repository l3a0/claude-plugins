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
   `3.`, are not counted, so merging or renumbering the items of a plain list
   is not a loss. A numbered line with text after it counts as a marker only in the plain
   case: the line before it is blank, a heading or indented code, or its
   number is 1, or the line before it belongs to a list item and this line
   sits left of that item's text. Every other number at the start of a line
   still counts, such as one a hard wrap put under an item's text, one after a
   line that runs on from an item without the item's indent, and one inside raw
   HTML. Raw HTML starts at a line that opens, at any indent, with an HTML
   block tag such as `<details>`, a raw tag such as `<pre>` or `<script>`, or
   a comment, or that holds any tag alone. It runs to the comment's or the raw
   tag's closing mark, or else to the next blank line. A fence inside it, with
   any blank line or closing mark the fence holds, does not end it. So a doubtful case shows as a false alarm rather than
   hiding a loss.

It reads Markdown by patterns rather than with a parser, so some forms pass
unread, and a fact held only in one of them can be lost without a report.

1. A setext heading, a title underlined with `===` or `---`, and a heading
   inside a quote or indented under a list item.
2. An indented code block. Its lines count as prose, so its numbers count, and
   a fence line inside one opens a fence.
3. A fact held in words alone, such as "three", "halts" against "does not
   halt", a time zone, a unit written as its own word, a mark of feet or
   inches, as in `6'` against `6"`, or which row of a table a number sits in.
   A fence's info string, such as `bash`, is not compared.
4. A reference in another form, such as "issue 12" or `GH-12`.
5. How often an item appears. A count is not compared, so cutting one of two
   tellings is never reported, and neither is cutting the only telling of a
   fact whose every item also stands elsewhere in the body.
6. Code written as HTML, such as `<code>`, a link with a relative target, and
   a URL whose scheme is not `http` or `https`, such as `mailto:`.

So the script narrows what the prose read must catch, and does not replace it.

It prints, for each kind, what the after side lost and what it gained, then
the word counts of both sides. Three sorts of character print as an escape,
written `\\xNN`, `\\uNNNN` or `\\UNNNNNNNN`.

1. Every control, format, separator, private-use or unassigned character,
   other than a tab and a plain space.
2. Every character Unicode marks as default-ignorable, such as variation
   selectors and fillers.
3. Any character the terminal cannot show.

A backslash prints doubled, so the text of an escape never looks like the
character it stands for. It exits 1 when the after side lost any item, and
lists each one, and 0 when it lost none. Exit 1 stops a loop until each lost
item is restored or accounted for, as the skill's rules say. A gained item is printed for review and does
not fail the check. A file it cannot read, a side that is empty, or an error
inside the script stops it with exit 2, so exit 1 always comes with its list.
An empty side exits 2 because a failed fetch saved as an empty file would
otherwise compare as a body with nothing to lose. It uses the standard library
only, and reads no network and writes no file.
"""

import argparse
import re
import sys
import unicodedata

KINDS = ("code", "refs", "links", "headings", "numbers")

FENCE_OPEN = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
GITHUB_REF_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)([^\s)>\]]*)")
URL = re.compile(r"https?://[^\s)>\]]+")
HASH_REF = re.compile(r"#(\d+)\b")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+([^\n]*)$", re.M)
LIST_MARKER = re.compile(r"^([ \t]*)(\d{1,9})[.)](?:[ \t]+|$)")
BULLET = re.compile(r"^([ \t]*)[-*+](?:[ \t]+|$)")
ATX_LINE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
# The tags that open a raw HTML block in CommonMark, which GitHub renders, even inside a paragraph.
# Any other tag opens one only when it stands alone on its line, as TAG_LINE reads it, at any indent
# and after any line. GitHub needs a blank line or another block before it, so a tag line inside a
# paragraph is a false alarm here. `<account>` wrapped out of a code span, with text after it, is text.
RAW_TAGS = ("pre", "script", "style", "textarea")
BLOCK_TAGS = (
    "address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|"
    "dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|"
    "hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|"
    "search|section|source|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul")
HTML_OPEN = re.compile(
    rf"^[ \t]*<(!--|(?:{'|'.join(RAW_TAGS)})(?=[\s>]|$)|/?(?:{BLOCK_TAGS})(?=[\s/>]|$))", re.I)
# One opening or closing tag alone on its line, whose quoted values may hold `>`. A looser match
# only makes more lines text.
TAG_LINE = re.compile(r"""^[ \t]*</?[A-Za-z][A-Za-z0-9-]*(?:\s(?:[^<>"']|"[^"]*"|'[^']*')*)?/?>[ \t]*$""")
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


# What split_fences leaves in place of a fence's line, so that drop_list_markers can tell it from a
# blank line. GitHub reads a fence inside raw HTML as text, so it must not end the HTML there.
FENCED = "\x00"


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
                outside.append(FENCED)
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
        outside.append(FENCED)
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
    """Return the prose with each numbered-list marker blanked in the plain case, as the docstring says.

    `items` holds the column where the text of each open list item starts, innermost last, and
    `before` says what the line before was: blank, heading, code, item or text. A line of raw
    HTML, and every line after it to the next blank line or its closing tag, is text.
    """
    out, items, before, html = [], [], "blank", None
    for line in prose.split("\n"):
        if line == FENCED:
            out.append("")
            if html is None:
                before = "blank"
            continue
        bare = line.strip()
        if html is not None:
            done = not bare if html == "blank" else html(line)
            if done:
                html = None
            before = "blank" if not bare else "text"
            out.append(line)
            continue
        if not bare:
            before = "blank"
            out.append(line)
            continue
        if ATX_LINE.match(line):
            items, before = [], "heading"
            out.append(line)
            continue
        # Raw HTML closes only the list items whose text sits right of it.
        indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
        opened = HTML_OPEN.match(line)
        if opened:
            name = opened.group(1).lower().lstrip("/")
            if name == "!--":
                # CommonMark ends a comment block only at "-->", and GitHub keeps one closed by "--!>" open.
                end = lambda text: "-->" in text
            elif name in RAW_TAGS:
                end = re.compile(rf"</{name}\s*>", re.I).search
            else:
                end = "blank"
            if end == "blank" or not end(line[opened.end():]):
                html = end
            items, before = [c for c in items if c <= indent], "text"
            out.append(line)
            continue
        if TAG_LINE.match(line):
            html, before = "blank", "text"
            items = [c for c in items if c <= indent]
            out.append(line)
            continue
        width = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
        base = items[-1] if items else 0
        marker = LIST_MARKER.match(line)
        bullet = BULLET.match(line)
        if marker and line[marker.end():].strip() and width - base < 4 and (
                before in ("blank", "heading", "code") or marker.group(2) == "1"
                or (before == "item" and width < base)):
            items = [col for col in items if col <= width] + [len(marker.group(0).expandtabs(4))]
            line = " " * marker.end() + line[marker.end():]
            before = "item"
        elif bullet and line[bullet.end():].strip() and width - base < 4:
            items = [col for col in items if col <= width] + [len(bullet.group(0).expandtabs(4))]
            before = "item"
        elif items and ((before == "item" and width >= items[-1]) or (before == "blank" and width >= items[0])):
            # The item's text goes on indented under it, or a new paragraph of an item starts after a blank line.
            items = [col for col in items if col <= width]
            before = "item"
        elif not items and width >= 4 and before in ("blank", "heading", "code"):
            before = "code"
        else:
            items, before = [], "text"
        out.append(line)
    return "\n".join(out)


def number_words(prose):
    """Yield each word of the prose that holds a digit, trimmed of the punctuation around it."""
    for word in prose.split():
        word = word.lstrip(WORD_LEAD).rstrip(WORD_TAIL)
        for suffix in ("'s", "’s"):
            if word.endswith(suffix):
                word = word[: -len(suffix)].rstrip(WORD_TAIL)
        if any(ch.isdigit() for ch in word):
            yield word


def collect(text, home=None):
    """Return a dict of the five kinds, each a set of strings."""
    # GitHub shows a NUL as U+FFFD, so a NUL line is text, never a stand-in for a fence's line.
    prose, fenced = split_fences(text.replace("\x00", "\ufffd"))
    prose = drop_list_markers(prose)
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
        before, after = collect(before_text, args.repo), collect(after_text, args.repo)
        lines, lost_total = [], 0
        for kind in KINDS:
            lost = sorted(before[kind] - after[kind])
            gained = sorted(after[kind] - before[kind])
            lost_total += len(lost)
            lines.append(f"{kind}: {len(lost)} lost, {len(gained)} gained")
            lines.extend(f"  lost:   {shown(item)}" for item in lost)
            lines.extend(f"  gained: {shown(item)}" for item in gained)
        lines.append(f"words: {len(before_text.split())} -> {len(after_text.split())}")
        if lost_total:
            lines.append(f"FAIL: the after side lost {lost_total} item(s). Restore each one, or account for it.")
        else:
            lines.append("ok: the after side lost none of the five kinds")
        print("\n".join(lines), flush=True)
    except Exception as error:  # Exit 1 must always come with its whole list of lost items.
        print(f"compaction_diff.py: failed while comparing the bodies: {error!r}", file=sys.stderr)
        return 2
    return 1 if lost_total else 0


if __name__ == "__main__":
    sys.exit(main())
