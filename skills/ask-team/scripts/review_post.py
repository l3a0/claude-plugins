#!/usr/bin/env python3
"""Post a review round's comments and its cost on the issue, check a comment posted by hand, and edit a pull request's Revision section, another named section, or one passage that may close an issue.

Usage:
    review_post.py revision OWNER/REPO#N --scratch DIR --file PATH [--replace ITEM] [--mark PATH] [--dry-run]
    review_post.py section OWNER/REPO#N --heading HEADING --scratch DIR --file PATH [--dry-run]
    review_post.py reword OWNER/REPO#N --old PATH --new PATH --closes REFS --scratch DIR [--wait SECS] [--dry-run]
    review_post.py comment --round R OWNER/REPO#N=HEAD=ANCHOR=FILE [...] [--mark PATH] [--dry-run]
    review_post.py check OWNER/REPO#N=HEAD=ANCHOR=FILE | OWNER/REPO@BRANCH=ANCHOR=FILE [...]
    review_post.py cost --round R OWNER/REPO#ISSUE --pull OWNER/REPO#N --anchor ANCHOR --file PATH [--mark PATH] [--dry-run]

`revision` adds the one line in PATH to the body's `## Revision` section as a
numbered item, or replaces item ITEM, and adds the section before the closing lines and footer
of a body that has none. The section runs from its heading to its last
numbered item. Each run saves the body as read to a file of its own. It sends
only when every changed line sits inside the section and a second run would
change nothing, and it reads the body back. A line already in the section is
not added twice, so a retry changes nothing. It sends nothing on a body with
two Revision headings, a heading written any other way, or two items with one
number, and says to edit by hand. It refuses a line that starts with a list
number or bullet of its own, such as `1. `, because the script numbers the
item itself and would write `2. 1. `. It refuses rather than strips the mark,
so the line in PATH is the line the section holds, and a retry finds it.
It refuses a line that may close an issue, because a Revision line closes
nothing, and refuses to replace an item, continuation lines included, that
names an issue after a closing keyword the body after the edit does not name. After the read back it compares the issues GitHub reads the body as
closing with those before, as `section` does, and exits non-zero naming any
change.

`section` replaces the content of one named section of the body with the text
in PATH, and keeps its heading. HEADING is the heading's whole line, such as
`## Decision`. The section runs from that line to the next heading of the same
or a higher level, or to the closing lines and footer when none follows.
Headings inside code fences do not count. A line that is wholly a closing
line, such as `Closes #12`, `Closes: #12` or `Closes #12, part of #9.`, starts
the closing lines. Any other line that may close an issue, such as a bullet, a
full issue address, or a sentence that opens with a closing word, stays inside
the section, and the command refuses an edit that would remove a line holding
a closing keyword and a reference outside code, or add one anywhere, code
spans and fences included, editing a line that already holds one too, and
names `reword` for a plain closing line or an edit to a line the body already
holds. Neither command takes an edit after which an issue is named after a
closing keyword only inside a code span or a fence and was not before, so
such a keyword goes in only once reworded. A removal
still treats a code span as cover, since dropping a closing phrase closes
nothing. Its patterns cannot
know every form GitHub reads, so after the read back it also compares the
issues GitHub says the body closes with those it closed before, each named
with its repository, and exits non-zero naming any it lost or gained, with the
body as read to restore. It catches only what GitHub has re-read by then, so a
change GitHub is slow to register still reads as success, which `reword`'s wait
avoids. It finds the
heading by its whole line, ignoring trailing spaces. It sends nothing on a body
where that line appears more than once, or, when it appears nowhere, where the
heading's words appear on no heading or on more than one at any level, or on
one written another way, which it names. It also refuses a HEADING that is not
a heading line, `## Revision`, whose numbered lines `revision` keeps, and a
PATH that holds a heading of the section's level or higher outside a code
fence, which would end the section early. Like `revision`, it saves the body
as read, sends only when every changed line sits inside the section, read
from the body as it was, and a second run would change nothing, and reads the
body back. So a retry changes nothing. A rerun of `section` or `revision` that
finds its edit already made prints what GitHub reads the body as closing, since
the earlier run's own check may have been lost with its reply. The checks for
an added closing line, and `reword`'s check against REFS, read only the
keywords GitHub closes on, and leave out `part of`, which `section` still keeps
from being removed.

`reword` replaces the one passage of the body that the file at --old holds
with the text the file at --new holds, and then checks which issues GitHub
reads the body as closing. It is the route for a line `section` refuses to
add or remove because it may close an issue, such as a sentence that names
another repository's issue after "closes". Each file's last newline is not
part of its passage. REFS is every issue the body should close once the edit
lands, as `none` or a comma list of OWNER/REPO#N, where `#N` means this
repository, so the run states what it means to close rather than what it means
to stop closing.

It predicts what GitHub will read the body as closing after the edit: what
GitHub reads now, less the issues the edit stops naming after a closing
keyword anywhere in the body, plus every issue the new body names after one.
A keyword outside the passage counts, GitHub also lists issues linked by hand,
and GitHub's list can lag an earlier edit, which is why every named issue
counts. It refuses an edit whose prediction differs from REFS, and says for
each issue why it is there. An issue the body names that GitHub does not count,
such as one inside an HTML comment or on a pull request whose base is not the
default branch, looks the same as one GitHub has not yet re-read. With REFS
leaving it out the run refuses and names both causes, and with REFS naming it
the run sends and then reports the mismatch, so reword cannot make that edit.
An issue both linked by hand and named, whose name the edit removes, is
predicted dropped, so with REFS naming it the run refuses, and without it the
run sends and then reports the mismatch. SECS must be above 0, except with
`--dry-run`, which never waits. It sends nothing when the body holds the old passage
other than once, counting copies that overlap, when the passage starts or ends
inside a word or a number, when the edit would change the body's headings or
code fences, which `section` or a hand edit changes, or when the passage sits
in `## Revision`, whose lines `revision` keeps. It saves the body as read,
reads it again just before sending and sends nothing when that differs, sends,
and reads the body back. GitHub's edit takes no condition on what it replaces,
so an owner's edit in the moment between that last read and the send is
overwritten, and GitHub's edit history keeps it.

GitHub re-reads the closing keywords some time after an edit, so it then reads
GitHub's `closingIssuesReferences` for SECS seconds, 60 by default. A matching
read may be GitHub catching up on an earlier edit rather than this one, so once
a read matches, every read until the wait runs out must match too. Where REFS
is the set before, that holds from the first read, and a lag longer than the
wait still reads as success, so the check before sending is what catches an
edit the patterns read. On a mismatch it exits non-zero naming each issue it
still closes, now closes, no longer closes or does not yet close, with the
body from before the edit to restore. A rerun sent nothing, so it points at
the earlier run's own message and GitHub's edit history instead.

A squash merge carries the body to the default branch as plain text, so a
code span or a fence gives no cover there. The check before sending reads the
whole body before and after the edit as plain text, fences and code spans
included, and refuses an edit after which an issue is named only inside code
that was not before, whatever REFS names, since GitHub does not list such an
issue for the body. Quoting a plain closing line in a code span counts, since
the squash commit still carries it. The refusal names
the issue and advises rewording rather than quoting, in the new text or in a
copy inside code elsewhere, which goes first in a run of its own. An issue
already named only inside code passes, and the dry run, the success line and
a rerun's line name each such issue that GitHub does not list.
Whether GitHub closes an issue on such a commit is not yet checked, which
l3a0/claude-plugins#126 holds. Otherwise it reads a code span as CommonMark
does, so a run of backticks with no closing run of the same length hides no
keyword. It misses a keyword in five forms, which only the wait can catch: a
code span across a line break, a backslash before a run of backticks, a code
fence opened inside a list item and left open after it, a fence line inside an
HTML block, and a backtick inside an autolink or an HTML attribute.

A rerun finds the new passage, with every copy of the old one inside it, sends
nothing, refuses a body that names an issue REFS leaves out, and checks again.
A rerun cannot tell an edit that never landed from one that landed and was
put back by hand, so it sends again over a body put back. A passage removed
outright leaves nothing to find, so its rerun stops as missing. `--dry-run`
prints the diff, what GitHub reads now and what REFS asks for.

`comment` takes each comment's heading from its file's first line. It refuses a
file that does not start with a heading and name the round, its anchor and the
head, because a retry could not recognise that post, and a pull request named
twice. It also refuses a file whose first `round K, of <anchor>` is not this
round and anchor, because that phrase is how a later run reads which anchor a
comment used. It then checks every pull request's head, that each anchor is the head
or an ancestor of it on GitHub, and every earlier comment by the same login,
since anyone can comment on a public pull request. An anchor outside the
head's history still stands when GitHub's timeline records a force push on
that same pull request that replaced a head holding the anchor, such as a
rebase, and the script says so. It cannot tell who pushed. A comment headed
`## Review complete`, closing or not, gets no such exception, because no lens
read a head a force push wrote. It posts on none of them if a head differs, an
anchor is neither in the head's history nor held by a head a recorded force
push replaced, GitHub cannot answer either question, a `## Review complete`
comment's anchor stands only through a force push, or an earlier comment has
the same key with other text. The anchor check catches an anchor copied from
another branch or another pull request, unless a head a recorded force push
replaced held it. It also posts on none of them where a comment by the
same login that opens with a heading names the anchor as its own, in its first
`round K, of <anchor>`, for another round, and also names a commit the head
holds after the anchor, or names a commit the head holds after the anchor as
its own. A round's comment names its head, so either way that round read past
the anchor. That catches an anchor copied forward from a round that pushed a
fix, which is still an ancestor, and a closing comment for a round a later
round has read past. It reads only the compare it already makes, and refuses
a compare whose pages disagree or whose list of commits does not match its
count or leaves out the head. An anchor that stands only through a force push
is outside the head's history, so the head holds no commit after it and this
check refuses none. l3a0/claude-plugins#120 holds that case. A pull request that a round left untouched is read at the same commit
by the next round, and the earlier comment names no later commit, so that post
goes through. So does a round rerun on the same commit, such as after a lens
failed, which keeps its round number. The script cannot tell that companion
from a round followed by a commit that no round's comment names, such as the
owner's ruling applied after a round that waited. So an anchor copied from
such a round posts: its anchor where it pushed nothing, or the head its comment
named where it pushed a fix. The session checks by hand. A comment that does not say `round K, of <anchor>` is
not read, and a commit of the base that a merge brought in, named in an
earlier comment, refuses a post it should not. This check reads only the pull
request it posts on. It skips a pull request that already
carries this comment, so a retry posts only what is missing. GitHub takes no
key on a comment, so this narrows the window for a double post rather than
closing it. So it counts the copies after posting, and exits non-zero naming
any pull request that does not hold exactly one. Where every copy holds the
same text, it names the one to keep, the lowest comment number, so two
sessions that follow it keep the same one. Where a copy holds other text,
which may be another session's post, it says to delete and edit nothing.
Where the read after posting shows none, it names the link the post returned
and says to rerun nothing.
`cost` does the same. A closing comment posts the
same way, with R the round it closes and ANCHOR the commit that round read. It
refuses a first line that reads `Review complete` and is not exactly
`## Review complete`, such as one with a space before or after it or another
heading level, because a build board counts only that whole line. Where a
comment that opens with `## Review complete` already names the same round,
anchor and head, that comment closes the review, so it posts nothing and says
so. One naming an older head does not count, because a build board counts it
only when posted after the head commit, so a closing comment at the new head
posts.

`check` runs the head and anchor checks of `comment` and posts nothing, for a
comment that names an anchor and goes by hand, such as one on an issue. For
OWNER/REPO#N=HEAD=ANCHOR=FILE it checks that the pull request's head is HEAD,
that ANCHOR is that head or an ancestor of it, or stands only through a
recorded force push as for `comment`, and that FILE names both. For
OWNER/REPO@BRANCH=ANCHOR=FILE it reads the branch's tip from GitHub, and checks
that ANCHOR is that tip or an ancestor of it and that FILE names ANCHOR, which
suits a plan read against `main`. On a pull request it also refuses an anchor
another round's comment by the same login shows it read past, as `comment`
does. It skips the file's own round, read from its first "round K, of
<anchor>" where that names ANCHOR, and checks every round otherwise. It encodes
the branch's name in the request
and refuses an answer for any other branch, so a name holding `#` reads that
branch. It stops at the first target it cannot parse or whose file is
missing. Otherwise it exits non-zero naming each file that does not name its
anchor or head, each head and each branch that fails, and when those all
pass, each anchor that fails, then a `## Review complete` file whose anchor
stands only through a force push, and on a pull request an anchor another round
read past. It reads comments only for that last check, because
each route keys its retry by its own lines. It cannot show that the file it
read is the file then posted, and like `comment` it reads the file for the
anchor and head by substring.

`cost` posts a round's `## Cost` comment on the issue the main pull request
tracks. It refuses a file whose first line is not exactly `## Cost`, which is
the only form the `## Cost total` sweep reads, or whose next non-blank line is
not `Review round R, of ANCHOR, on <the pull request's URL>`, because that line
is how a retry recognises the post. It takes the issue on trust, since a pull
request that is only part of an issue names it only in its body's text, which
the script does not parse. It skips the
post when the issue already carries a comment by the same login with that
heading and line, stops when one carries them with other text, and counts the
copies after posting, as `comment` does. It also stops when the issue carries
a `## Cost` comment by the same login for this round and pull request under
another anchor, because a `## Cost total` would count the round twice. It
runs no check that the anchor is in the pull request's history, because only
`cost` reads that anchor, to recognise a retry. In the usual order the round's
comment posts first, through `comment`, which checks it. That holds after a
force push dropped the anchor too, where GitHub still records a replaced head
that is or holds the anchor, because `comment` then accepts it. Where `comment`
refuses such an anchor, what the round's figures do waits on
l3a0/claude-plugins#120.

A write that fails says the outcome is unknown, since the request may have
landed. Rerun the same command, which looks before it writes. A read can lag
behind a write. While it lags, a rerun posts a second copy wherever the read
still hides the first, and the count after posting counts one, so nothing
reports it. A rerun can follow a write that failed or had an unknown outcome,
or a read that failed after a post landed, whose message gives no advice. In a
run over several pull requests, a failed write or a failed read after a post
ends the run with only its own message, and drops every finding the run held
on any pull request, such as a double already there on one after it, or a
read after posting that showed none on one before it. l3a0/claude-plugins#117
owns reruns that a lagging read cannot double. `comment` on one pull request,
`cost` and `revision` take --mark PATH, which close_round.py passes. The script
creates that file just before it sends, writes the link `gh` prints in it
after, and sends nothing where the file already stands and GitHub does not show
the text. So once it stands, a rerun with the same PATH cannot double a
comment, or send an older body over a later edit, while the read lags. A file
that stands with nothing to show on GitHub stops the run, and the message says
when a person may delete it. The tests run against a stand-in `gh`, so no test
covers what the real one prints.
"""

import argparse
import difflib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

SPEC = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#(?P<num>\d+)$")
TARGET = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#(?P<num>\d+)=(?P<head>[0-9a-f]{7,40})=(?P<anchor>[0-9a-f]{7,40})=(?P<file>.+)$")
HEADING = re.compile(r"^ {0,3}#{1,6}(\s|$)")
REVISION = re.compile(r"^ {0,3}#{1,6}\s+Revision\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
ITEM = re.compile(r"^(\d+)\. (.*)$")
LIST_MARK = re.compile(r"^\s*(\d+[.)]|[-*+])(\s|$)")
FINAL = "## Review complete"
NEAR_FINAL = re.compile(r"^#{1,6}\s*Review[\W_]*complete\b", re.IGNORECASE)
CHECK_BRANCH = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)@(?P<branch>[^\s=]+)=(?P<anchor>[0-9a-f]{7,40})=(?P<file>.+)$")
OWN_ROUND = re.compile(r"\bround (?P<round>\d+),? of `?(?P<anchor>[0-9a-f]{7,40})(?![0-9a-f])", re.IGNORECASE)
COST_HEADING = "## Cost"
COST_LINE = re.compile(r"^Review round (?P<round>\d+), of `?(?P<anchor>[0-9a-f]{7,40})`?, on (?P<link>.+?)\s*$")
PULL_LINK = re.compile(r"^(?:\[[^\]\n]*\]\()?https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/pull/(?P<num>\d+)(?!\d)", re.IGNORECASE)
CLOSING = re.compile(r"^(close[sd]?|fix(es|ed)?|resolve[sd]?|part of)\s+(no issue|([\w.-]+/[\w.-]+)?#\d+)", re.IGNORECASE)
SECTION = "## Revision"
ANSWER = 120  # seconds one read of GitHub may take. A write has no limit, since its outcome would be unknown


def answer(args, **how):
    """Run one read. One that hangs would hold the run open with nothing said, so it stops after ANSWER seconds."""
    try:
        return subprocess.run(args, capture_output=True, timeout=ANSWER, **how)
    except subprocess.TimeoutExpired:
        sys.exit(f"{' '.join(args[:3])} gave no answer in {ANSWER} s")


def run(*args):
    """Run a command and return what it printed. A body read here is edited and sent back, so text that is not UTF-8
    stops the run. The machine's own encoding would garble the body, and an escape would be posted in it."""
    done = answer(args)
    if done.returncode:
        sys.exit(f"{' '.join(args)} failed: {done.stderr.decode('utf-8', 'backslashreplace').strip()}")
    try:
        return done.stdout.decode("utf-8")
    except UnicodeDecodeError as error:
        sys.exit(f"{' '.join(args)} printed text that is not UTF-8, so it cannot be read: {error}")


def write(*args, where=""):
    try:
        done = subprocess.run(args, capture_output=True, encoding="utf-8", errors="backslashreplace")
    except KeyboardInterrupt:
        sys.exit(f"{' '.join(args[:3])} was interrupted, so the outcome is unknown. Rerun this command, which looks "
                 f"before it writes. {where}")
    if done.returncode:
        sys.exit(f"{' '.join(args[:3])} exited {done.returncode}, so the outcome is unknown. "
                 f"Rerun this command, which looks before it writes. {where}{done.stderr.strip()}")
    return done.stdout.strip()


# When a person may send again what a mark stands for.
CLEAR = ("only once no earlier run, nor a `review_post.py` or `gh` it started, is still running, and either no version of "
         "the text has shown on GitHub some minutes after that or a person deleted it")


def marked(mark):
    """Return why nothing is sent where the file mark stands. It holds the link `gh` printed, or nothing where no answer came."""
    with open(mark, encoding="utf-8") as f:
        link = f.read().strip()
    return (f"posting nothing, because {mark} says another run sent this{f' as {link}' if link else ' and holds no link back yet'}, "
            "and GitHub shows no such text, which its read can do for a while. Read it again later. Where the text was "
            "edited since it was sent, make this command's input and GitHub's text match, and keep the mark. Delete the mark "
            f"and rerun {CLEAR}")


def send(mark, *args, where=""):
    """Write, creating the file mark first where there is one, so no rerun that names it sends the same post again."""
    if mark:
        try:
            open(mark, "x", encoding="utf-8").close()
        except FileExistsError:
            sys.exit(marked(mark))
    link = write(*args, where=where + (f"With --mark, a rerun that finds no copy stops at {mark}. " if mark else ""))
    if mark:
        with open(mark, "w", encoding="utf-8") as f:
            f.write(link)
    return link


def view(repo, num, field, kind="pr"):
    # --jq would print one newline more than the string holds, so parse the JSON.
    return json.loads(run("gh", kind, "view", num, "-R", repo, "--json", field))[field]


def outside_fences(lines):
    fence = None
    for i, line in enumerate(lines):
        m = FENCE.match(line.rstrip("\r"))
        if fence is None:
            if m and not (m[1][0] == "`" and "`" in m[2]):
                fence = m[1]
            else:
                yield i, line
        elif m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
            fence = None


def find_section(lines):
    """Return (heading index, one past the section's last item), or None."""
    visible = list(outside_fences(lines))
    starts = [i for i, line in visible if REVISION.match(line.rstrip("\r"))]
    if len(starts) > 1:
        sys.exit(f"the body has {len(starts)} Revision headings, so the section is ambiguous. Edit it by hand")
    if not starts:
        return None
    if lines[starts[0]].rstrip() != SECTION:
        sys.exit(f"the Revision heading is not written {SECTION!r}. Edit it by hand")
    end = starts[0] + 1
    seen = False
    for i, line in visible:
        if i <= starts[0]:
            continue
        plain = line.rstrip("\r")
        if HEADING.match(plain):
            break
        if ITEM.match(plain):
            end, seen = i + 1, True
        elif plain.strip():
            if not seen or not plain.startswith((" ", "\t")):
                break
            end = i + 1
    return starts[0], end


def items(lines, start, end):
    found = {}
    for i in range(start + 1, end):
        m = ITEM.match(lines[i].rstrip("\r"))
        if m:
            if int(m[1]) in found:
                sys.exit(f"the {SECTION} section numbers two items {m[1]}, so a retry could not find its line. Edit it by hand")
            found[int(m[1])] = (i, m[2])
    return found


def insertion_point(lines):
    def trim(end):
        while end and not lines[end - 1].strip():
            end -= 1
        return end

    end = trim(len(lines))
    if end and lines[end - 1].startswith("🤖"):
        end = trim(end - 1)
    while end and CLOSING.match(lines[end - 1].rstrip("\r")):
        end = trim(end - 1)
    return end


def splice(body, text, replace):
    """Return the new body, or None when there is nothing to do."""
    lines = body.split("\n")
    found = find_section(lines)
    if found is None:
        if replace is not None:
            sys.exit(f"the body has no {SECTION} section, so item {replace} does not exist")
        at = insertion_point(lines)
        added = ["", SECTION, "", f"1. {text}"]
        if at == len(lines) or lines[at].strip():
            added.append("")
        return "\n".join(lines[:at] + added + lines[at:])
    start, end = found
    current = items(lines, start, end)
    if replace is not None:
        if replace not in current:
            sys.exit(f"the {SECTION} section has no item {replace}")
        i = current[replace][0]
        stop = i + 1
        while stop < end and not ITEM.match(lines[stop].rstrip("\r")):
            stop += 1
        if [line.rstrip("\r") for line in lines[i:stop]] == [f"{replace}. {text}"]:
            return None
        return "\n".join(lines[:i] + [f"{replace}. {text}"] + lines[stop:])
    if any(existing == text for _, existing in current.values()):
        return None
    added = [f"{max(current, default=0) + 1}. {text}"]
    if not current:
        added.insert(0, "")
    return "\n".join(lines[:end] + added + lines[end:])


def changed_outside(old, new):
    """True when new differs from old outside the section. Reads the bounds from old, apart from splice."""
    a, b = old.split("\n"), new.split("\n")
    found = find_section(a)
    first, last = (found[0] + 1, found[1]) if found else (insertion_point(a),) * 2
    if last < len(a) and not a[last].strip():
        last += 1
    shared = min(len(a), len(b))
    head = 0
    while head < shared and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < shared - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return head < first or len(a) - tail > last


def keep(prefix, folder, text):
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".md", dir=folder)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return path


def revision(args):
    m = SPEC.match(args.pull)
    if not m:
        sys.exit(f"not OWNER/REPO#N: {args.pull}")
    repo, num = m["repo"], m["num"]
    with open(args.file, encoding="utf-8") as f:
        text = f.read().strip()
    if not text or "\n" in text or "\r" in text:
        sys.exit("a revision entry is one non-empty line")
    mark = LIST_MARK.match(text)
    if mark:
        sys.exit(f"the line starts with its own list marker {mark[1]!r}, and the script numbers the item itself, "
                 f"and the item would start '<n>. {mark[1]}'. Remove the marker from {args.file} and rerun")
    body = view(repo, num, "body")
    closes = closing_numbers(repo, num)
    os.makedirs(args.scratch, exist_ok=True)
    name = f"body-{repo.replace('/', '-')}-{num}-"
    saved = keep(name, args.scratch, body)
    new = splice(body, text, args.replace)
    if new is None:
        unchanged_rerun(repo, num, SECTION)
        return
    if args.replace is not None:
        lines = body.split("\n")
        start, end = find_section(lines)
        first = items(lines, start, end)[args.replace][0]
        stop = first + 1
        while stop < end and not ITEM.match(lines[stop].rstrip("\r")):
            stop += 1
        lost = closing_refs("\n".join(lines[first:stop]), repo) - closing_refs(new, repo)
        if lost:
            sys.exit(f"{repo}#{num}: refusing to send, item {args.replace} names {', '.join(sorted(lost))} after a "
                     f"closing keyword, and the body after the edit does not, so replacing it would stop the body closing that. "
                     f"Edit {SECTION} by hand. The body as read is at {saved}")
    if changed_outside(body, new):
        sys.exit(f"{repo}#{num}: refusing to send, a line changed outside {SECTION}. The body as read is at {saved}")
    if splice(new, text, args.replace) is not None:
        sys.exit(f"{repo}#{num}: refusing to send, a second run would change the body again, so {SECTION} "
                 f"was not found as written. Edit it by hand. The body as read is at {saved}")
    added = added_closing(body, new) or ([text] if CLOSES.search(text) or CLOSES.search(CODE_SPAN.sub(" ", text)) else [])
    if added:
        sys.exit(f"{repo}#{num}: refusing to send, the line holds {added[0]!r}, which may close an issue, and a "
                 f"{SECTION} line closes nothing, even inside a code span. Remove the closing words from {args.file}")
    if args.mark and os.path.exists(args.mark):
        sys.exit(marked(args.mark))
    if args.dry_run:
        old = set(body.split("\n"))
        print("".join(f"+{line}\n" for line in new.split("\n") if line not in old))
        return
    sent = keep("sent-" + name, args.scratch, new)
    send(args.mark, "gh", "pr", "edit", num, "-R", repo, "--body-file", sent, where=f"As read: {saved}. As sent: {sent}. ")
    try:
        back = view(repo, num, "body")
    except (SystemExit, KeyboardInterrupt) as failed:
        sys.exit(f"{str(failed) or 'Interrupted.'} The edit may have landed, so the outcome is unknown. Rerun this command, which "
                 f"looks before it writes. As read: {saved}. As sent: {sent}")
    if back != new:
        sys.exit(f"{repo}#{num}: the body read back differs from what was sent, so nothing was resent. "
                 f"As read before the edit: {saved}. As sent: {sent}")
    closing_changed(repo, num, closes, SECTION, saved, f"Change the line with revision --replace, or edit {SECTION} by hand")
    print(f"{repo}#{num}: {SECTION} updated and read back")


def heading_level(line):
    # A closing run of #s counts only after a space, so "## Using C#" keeps its words.
    m = re.match(r"^ {0,3}(#{1,6})(?:\s+(.*?))?(?:\s+#+)?\s*$", line.rstrip("\r"))
    return (len(m[1]), (m[2] or "").strip().lower()) if m and HEADING.match(line) else None


_KEYWORD = r"(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?|part of):?"
_REF = r"(?:no issue|(?:[\w.-]+/[\w.-]+)?#\d+)"
# A whole closing line: a keyword and a reference, then more references, each after a comma or "and" and a keyword.
CLOSING_LINE = re.compile(rf"^{_KEYWORD}\s+{_REF}(?:\s*(?:,|\band\b)\s*(?:{_KEYWORD}\s+)?{_REF})*\.?\s*$", re.IGNORECASE)
# A closing keyword followed by a reference, anywhere in a line, as GitHub reads it in a body: in a bullet, after
# a colon, mid-sentence, or with a full issue address. Deleting a line that holds one is refused.
MAY_CLOSE = re.compile(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?|part of)\b:?\s+\S*?(?:#\d|/issues/\d)", re.IGNORECASE)
# A code span as CommonMark reads one: an opening run of backticks that no backslash or other backtick precedes,
# closed by a run of the same length that no backtick follows. A run with no such close is plain text, so a keyword
# after it is read.
CODE_SPAN = re.compile(r"(?<![\\`])(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# The keywords GitHub closes an issue on. MAY_CLOSE also reads "part of", so that no edit drops such a line unseen,
# but GitHub closes nothing on it, so a check of what an edit adds or what --closes names leaves it out.
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\b:?\s+\S*?(?:#\d|/issues/\d)", re.IGNORECASE)


def section_end_limit(lines):
    """Return where the closing lines and footer start, counting only lines that are wholly a closing line."""
    def trim(end):
        while end and not lines[end - 1].strip():
            end -= 1
        return end

    end = trim(len(lines))
    if end and lines[end - 1].startswith("🤖"):
        end = trim(end - 1)
    while end and CLOSING_LINE.match(lines[end - 1].strip()):
        end = trim(end - 1)
    return end


def section_bounds(lines, heading):
    """Return (heading index, end) of the section the heading names, or exit naming why not."""
    wanted = heading_level(heading)
    visible = list(outside_fences(lines))
    exact = [i for i, line in visible if line.rstrip() == heading.rstrip()]
    if len(exact) != 1:
        named = [i for i, line in visible if (found := heading_level(line)) and found[1] == wanted[1]]
        if len(exact) > 1 or len(named) > 1:
            sys.exit(f"the body has {max(len(exact), len(named))} headings reading {wanted[1]!r}, so the section is "
                     "ambiguous. Edit it by hand")
        if not named:
            sys.exit(f"the body has no heading reading {wanted[1]!r}, so the section is missing. Edit it by hand")
        sys.exit(f"the heading is written {lines[named[0]].rstrip()!r}, not {heading.rstrip()!r}. Name it as written")
    start, level = exact[0], wanted[0]
    limit = section_end_limit(lines)
    end = limit if start < limit else len(lines)
    for i, line in visible:
        if start < i < end and (found := heading_level(line)) and found[0] <= level:
            end = i
            break
    return start, end


def replace_section(body, heading, text):
    """Return the new body, or None when the section already holds the text."""
    lines = body.split("\n")
    start, end = section_bounds(lines, heading)
    content = text.strip("\n").split("\n")
    rest = lines[end:]
    new = lines[:start + 1] + [""] + content + ([""] if rest and rest[0].strip() else []) + rest
    return None if new == lines else "\n".join(new)


def removed_closing(old, new, heading):
    """Return the lines the edit removes from the section that may close an issue, apart from how the edit was built."""
    a = old.split("\n")
    start, end = section_bounds(a, heading)
    # GitHub reads no keyword inside code, so a line counts only outside fences and code spans, on both sides.
    kept = {line.strip() for _, line in outside_fences(new.split("\n"))}
    section = [line for i, line in outside_fences(a) if start < i < end]
    return [line.strip() for line in section if MAY_CLOSE.search(CODE_SPAN.sub(" ", line)) and line.strip() not in kept]


def changed_outside_section(old, new, heading):
    """True when new differs from old outside the section, with the bounds read from old, apart from replace_section."""
    a, b = old.split("\n"), new.split("\n")
    start, end = section_bounds(a, heading)
    # Compare the lines before the section and after it exactly. Matching the shared start and end instead lets the
    # two runs overlap when the new text ends like the lines after the section, so an added paragraph read as outside.
    after = len(a) - end
    return len(b) < start + 1 + after or b[:start + 1] != a[:start + 1] or b[len(b) - after:] != a[end:]


def closing_numbers(repo, num):
    """Return each issue GitHub reads the body as closing, as OWNER/REPO#N, since two repositories can share a number."""
    found = set()
    for ref in view(repo, num, "closingIssuesReferences"):
        owner = ((ref.get("repository") or {}).get("owner") or {}).get("login")
        name = (ref.get("repository") or {}).get("name")
        found.add(f"{owner}/{name}#{ref['number']}".lower() if owner and name else f"{repo}#{ref['number']}".lower())
    return found


CLOSED_REF = re.compile(r"(?:https://github\.com/)?(?:([\w.-]+/[\w.-]+)(?:/issues/|#)|#)(\d+)", re.IGNORECASE)


def closing_refs(text, repo, plain_text=False):
    """Return each issue a closing keyword names in text, outside fences and code spans, as closing_numbers names it.

    plain_text=True reads every line, fences and code spans included, as a squash commit's plain text carries them.
    """
    found = set()
    lines = enumerate(text.split("\n")) if plain_text else outside_fences(text.split("\n"))
    for _, line in lines:
        plain = line if plain_text else CODE_SPAN.sub(" ", line)
        for m in CLOSES.finditer(plain):
            ref = CLOSED_REF.search(plain, m.start())
            if ref:
                found.add(f"{ref[1] or repo}#{ref[2]}".lower())
    return found


def added_closing(old, new):
    """Return the lines new holds, fences and code spans included, that may close an issue and old does not hold.

    A squash merge carries the body to the default branch as plain text, so neither a code span nor a fence gives
    cover there.
    """
    old_lines = old.split("\n")
    anywhere = {line.strip() for line in old_lines}
    plain = {line.strip() for _, line in outside_fences(old_lines)}
    new_lines = new.split("\n")
    unfenced = {i for i, _ in outside_fences(new_lines)}
    # A line is new when it is new anywhere, or new outside fences, so a fenced copy elsewhere does not let a plain one
    # through. Read each line both raw and with code spans removed, since a span can sit between a keyword and its
    # reference.
    return [line.strip() for i, line in enumerate(new_lines)
            if (CLOSES.search(line) or CLOSES.search(CODE_SPAN.sub(" ", line)))
            and (line.strip() not in anywhere or (i in unfenced and line.strip() not in plain))]


def unchanged_rerun(repo, num, what):
    """On a rerun that finds its edit already made, say what GitHub reads the body as closing."""
    # The first run refused before sending a line that may close an issue, so only a form the patterns miss, or another
    # edit, can have changed what the body closes. That run's own read after sending may have been lost, so say what
    # GitHub reads now rather than report nothing.
    now = closing_numbers(repo, num)
    print(f"{repo}#{num}: {what} already holds this text, so nothing changed. GitHub reads the body as closing "
          f"{', '.join(sorted(now)) or 'nothing'}, so compare that with what it should close")


def closing_changed(repo, num, before, what, saved, remedy):
    """Exit naming each issue GitHub now reads the body as closing, or no longer reads it as closing, after an edit."""
    try:
        after = closing_numbers(repo, num)
    except (SystemExit, KeyboardInterrupt) as failed:
        sys.exit(f"{str(failed) or 'Interrupted.'} The edit landed, and GitHub's reading of what the body closes is "
                 f"unknown. The body as read before the edit is at {saved}")
    lost, gained = sorted(before - after), sorted(after - before)
    if not (lost or gained):
        return
    changes = ([f"no longer reads it as closing {', '.join(lost)}"] if lost else []) + \
              ([f"now reads it as closing {', '.join(gained)}"] if gained else [])
    sys.exit(f"{repo}#{num}: {what} was updated, and GitHub {' and '.join(changes)}. {remedy}, or restore the "
             f"body as read with gh pr edit --body-file {saved}, and report it. An earlier edit GitHub had not yet "
             f"re-read can also cause this, so compare the body as read with what it should close first")


def section(args):
    m = SPEC.match(args.pull)
    if not m:
        sys.exit(f"not OWNER/REPO#N: {args.pull}")
    repo, num = m["repo"], m["num"]
    if not heading_level(args.heading) or not heading_level(args.heading)[1]:
        sys.exit(f"not a heading line such as '## Decision': {args.heading!r}")
    if args.heading.rstrip() == SECTION:
        sys.exit(f"{args.heading!r} is the Revision section, whose numbered lines the revision command keeps. "
                 "Use revision, with --replace for a line already there")
    with open(args.file, encoding="utf-8") as f:
        text = f.read()
    level = heading_level(args.heading)[0]
    inner = [line for _, line in outside_fences(text.split("\n")) if (found := heading_level(line)) and found[0] <= level]
    if inner:
        sys.exit(f"{args.file} holds the heading {inner[0].strip()!r}, which would end the section early. "
                 "Remove it, or edit by hand")
    body = view(repo, num, "body")
    closes = closing_numbers(repo, num)
    os.makedirs(args.scratch, exist_ok=True)
    name = f"body-{repo.replace('/', '-')}-{num}-"
    saved = keep(name, args.scratch, body)
    new = replace_section(body, args.heading, text)
    if new is None:
        unchanged_rerun(repo, num, args.heading)
        return
    gone = removed_closing(body, new, args.heading)
    if gone:
        sys.exit(f"{repo}#{num}: refusing to send, the edit removes {gone[0]!r}, which may close an issue. Keep it in "
                 f"{args.file}, or change it with reword, which checks what GitHub then reads the body as closing. "
                 f"The body as read is at {saved}")
    if changed_outside_section(body, new, args.heading):
        sys.exit(f"{repo}#{num}: refusing to send, a line changed outside {args.heading}. The body as read is at {saved}")
    if replace_section(new, args.heading, text) is not None:
        sys.exit(f"{repo}#{num}: refusing to send, a second run would change the body again. Edit it by hand. "
                 f"The body as read is at {saved}")
    added = added_closing(body, new)
    if added:
        sys.exit(f"{repo}#{num}: refusing to send, the edit adds {added[0]!r}, which may close an issue. Remove it "
                 f"from {args.file}, or reword the line so no closing keyword comes right before the reference. "
                 "A plain closing line, or an edit to a line the body already holds, can go in with reword, which "
                 "takes the issues the body should close, unless after the edit an issue is named only inside a "
                 "code span or a fence and was not before, since GitHub does not list such an issue for the body. "
                 f"The body as read is at {saved}")
    if args.dry_run:
        print("\n".join(difflib.unified_diff(body.split("\n"), new.split("\n"), "as read", "as it would be sent",
                                             lineterm="")))
        return
    sent = keep("sent-" + name, args.scratch, new)
    write("gh", "pr", "edit", num, "-R", repo, "--body-file", sent, where=f"As read: {saved}. As sent: {sent}. ")
    try:
        back = view(repo, num, "body")
    except (SystemExit, KeyboardInterrupt) as failed:
        sys.exit(f"{str(failed) or 'Interrupted.'} The edit may have landed, so the outcome is unknown. Rerun this command, which "
                 f"looks before it writes. As read: {saved}. As sent: {sent}")
    if back != new:
        sys.exit(f"{repo}#{num}: the body read back differs from what was sent, so nothing was resent. "
                 f"As read before the edit: {saved}. As sent: {sent}")
    # GitHub's own reading of the closing keywords is the check the patterns above can only approach.
    closing_changed(repo, num, closes, args.heading, saved, "Change the closing words with reword")
    print(f"{repo}#{num}: {args.heading} updated and read back")


CLOSES_REF = re.compile(r"^(?:(?P<repo>[\w.-]+/[\w.-]+))?#(?P<num>\d+)$")


def expected_closes(spec, repo):
    """Parse --closes, 'none' or a comma list of OWNER/REPO#N or #N, into the form closing_numbers returns."""
    if spec.strip().lower() == "none":
        return set()
    found = set()
    for part in spec.split(","):
        m = CLOSES_REF.match(part.strip())
        if not m:
            sys.exit(f"--closes takes 'none' or a comma list of OWNER/REPO#N or #N, not {part.strip()!r}")
        found.add(f"{m['repo'] or repo}#{m['num']}".lower())
    return found


def read_passage(path):
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    # A file ends in one newline that is not part of the passage, so a passage can end mid-line.
    return text[:-1] if text.endswith("\n") else text


def where_in(body, passage):
    """Return the line numbers the one copy of passage spans in body."""
    at = body.index(passage)
    first = body.count("\n", 0, at)
    return first, first + passage.count("\n")


UNCOUNTED = ("GitHub does not count that line, such as one inside an HTML comment or on a pull request whose base "
             "is not the default branch")


def why_added(added, before, unnamed, named):
    """Say, for each issue a prediction adds, why it is there and what to do about it."""
    # A squash merge carries the body to the default branch as plain text, so a code span gives no cover there, and
    # the advice is to reword rather than to quote.
    reword_it = "reword the line so no closing keyword comes right before the reference"
    parts = []
    for ref in added:
        if ref in named and ref not in unnamed:
            parts.append(f"The edit adds a closing keyword naming {ref}, so add it to --closes, unless the number "
                         f"names a pull request, which GitHub never lists as closed, or {reword_it}.")
        elif ref in named and ref not in before:
            parts.append(f"The body already names {ref} after a closing keyword and GitHub's list lacks it. Either "
                         "GitHub has not yet re-read an earlier edit, and waiting and rerunning helps, or GitHub does "
                         "not close on that line, because the number names a pull request, the line is in an HTML "
                         "comment or is a form GitHub does not read, or the pull request's base is not the default "
                         f"branch. Waiting does not help then, so {reword_it}, or edit the body by hand.")
        elif ref in named:
            parts.append(f"The body names {ref} after a closing keyword, so add it to --closes, or {reword_it}.")
        else:
            parts.append(f"GitHub lists {ref} with no closing keyword in the body naming it. If it is linked by hand "
                         "in the sidebar, add it to --closes. If GitHub has not yet re-read an earlier edit that "
                         "removed it, wait and rerun.")
    return " ".join(parts)


def reword(args):
    m = SPEC.match(args.pull)
    if not m:
        sys.exit(f"not OWNER/REPO#N: {args.pull}")
    repo, num = m["repo"], m["num"]
    want = expected_closes(args.closes, repo)
    old, new_text = read_passage(args.old), read_passage(args.new)
    if not old.strip():
        sys.exit(f"{args.old} holds no passage to replace")
    if old == new_text:
        sys.exit(f"{args.old} and {args.new} hold the same text, so there is nothing to reword")
    if not args.dry_run and (not math.isfinite(args.wait) or args.wait <= 0):
        sys.exit(f"--wait takes a number of seconds above 0, not {args.wait:g}, because GitHub re-reads a body late")
    body = view(repo, num, "body")

    def carried(text, listed):
        """Name each issue text names after a closing keyword only inside code, which a squash commit still carries.

        An issue GitHub lists, such as one linked by hand, is left out, because the same line already says it closes.
        listed is what GitHub listed when the line's numbers were read: before the edit on a dry run, after it otherwise.
        """
        refs = sorted(closing_refs(text, repo, plain_text=True) - closing_refs(text, repo) - set(listed))
        return (f" The body also names {', '.join(refs)} after a closing keyword only inside a code span or a fence, "
                "which GitHub does not list for the body but a squash commit carries as plain text." if refs else "")

    try:
        before = closing_numbers(repo, num)
    except SystemExit as failed:
        sys.exit(f"{failed} Nothing was sent, and GitHub's reading of what the body closes is unknown. Rerun this command")
    os.makedirs(args.scratch, exist_ok=True)
    name = f"body-{repo.replace('/', '-')}-{num}-"
    saved = keep(name, args.scratch, body)
    at = [i for i in range(len(body)) if body.startswith(old, i)]
    if new_text and body.count(new_text) == 1 and (
            not at or (old in new_text and all(body.index(new_text) <= i <= body.index(new_text) + len(new_text)
                                               - len(old) for i in at))):
        # Every copy of the old passage sits inside the one copy of the new, so an earlier run made this edit.
        print(f"{repo}#{num}: the body already holds the new text"
              f"{'' if at else ' and not the text in ' + args.old + ', which a mistyped passage also explains'}"
              ", so nothing was sent")
        # This run read the body after the edit, so it holds no body from before it to restore.
        sent_now, restore = False, None
        extra = sorted(closing_refs(body, repo) - want)
        if extra:
            sys.exit(f"{repo}#{num}: the body names {', '.join(extra)} after a closing keyword, which --closes does "
                     f"not name, so GitHub will read it as closing that once it re-reads the body, unless {UNCOUNTED} "
                     "or the number names a pull request. "
                     "Reword it again, or restore the body from before the edit from GitHub's edit history")
        if args.dry_run:
            print(f"GitHub reads it as closing {', '.join(sorted(before)) or 'nothing'} now, "
                  f"and --closes asks for {', '.join(sorted(want)) or 'nothing'}.{carried(body, before)}")
            return
    elif len(at) != 1:
        sys.exit(f"{repo}#{num}: the body holds the text in {args.old} {len(at)} times, so the passage to replace is "
                 f"{'missing' if not at else 'ambiguous'}. Quote more of it, or edit by hand. "
                 f"The body as read is at {saved}")
    else:
        i = at[0]
        # A passage that starts or ends inside a word or a number, such as #12 inside #123, edits something else.
        if (old[0].isalnum() and i and body[i - 1].isalnum()) or \
                (old[-1].isalnum() and i + len(old) < len(body) and body[i + len(old)].isalnum()):
            sys.exit(f"{repo}#{num}: the text in {args.old} starts or ends inside a word or a number in the body, "
                     f"so it would edit more than the passage. Quote the whole word. The body as read is at {saved}")
        found = find_section(body.split("\n"))
        first, last = where_in(body, old)
        if found and found[0] <= last and first < found[1]:
            sys.exit(f"{repo}#{num}: the passage sits in {SECTION}, whose numbered lines the revision command keeps. "
                     "Use revision with --replace")
        new = body[:i] + new_text + body[i + len(old):]
        # Predict the edit from the closing keywords in the whole body before and after it, because a keyword can sit
        # outside the passage and the passage can change the reference after it.
        # GitHub's list also holds issues linked by hand, which no body names, so start from what GitHub reads now, less
        # what the edit stops naming. GitHub's list can lag an earlier edit, so add every issue the new body names,
        # not only those this edit starts naming.
        named, unnamed = closing_refs(new, repo), closing_refs(body, repo)
        predicted = (before - (unnamed - named)) | named
        added, dropped = sorted(predicted - want), sorted(want - predicted)
        if added:
            sys.exit(f"{repo}#{num}: after the edit GitHub would read the body as closing {', '.join(added)}, which "
                     f"--closes does not name. {why_added(added, before, unnamed, named)} The body as read is at {saved}")
        if dropped:
            sys.exit(f"{repo}#{num}: after the edit GitHub would not read the body as closing {', '.join(dropped)}, "
                     "which --closes names. Keep the closing words, or leave it out of --closes. An issue linked by "
                     f"hand in the sidebar still closes, so check there too. The body as read is at {saved}")
        # A keyword inside a code span or a fence closes nothing in the body, but a squash commit carries it as plain
        # text, so refuse one the edit adds there.
        # GitHub never lists such an issue for the body, so --closes cannot name it either: refuse it outright.
        # Compare the issues named only inside code before and after the edit, so quoting a plain closing line to stop
        # it closing counts as adding one, since the squash commit still carries it.
        hidden_after = closing_refs(new, repo, plain_text=True) - named
        hidden_before = closing_refs(body, repo, plain_text=True) - unnamed
        quoted = sorted(hidden_after - hidden_before)
        if quoted:
            # The keyword can sit in the new text or in a copy elsewhere that the edit leaves as the only one, and
            # guessing which from the body's shape went wrong in several forms, so name the issue and both places.
            sys.exit(f"{repo}#{num}: after the edit the body names {', '.join(quoted)} after a closing keyword only "
                     "inside a code span or a fence, which GitHub does not list for the body, though a squash merge "
                     "carries the body to the default branch as plain text. Reword it so no closing keyword comes "
                     "right before the reference, in the new text or in a copy inside code elsewhere, and reword such "
                     f"a copy first, in a run of its own. The body as read is at {saved}")
        if structure(new) != structure(body):
            sys.exit(f"{repo}#{num}: the edit would add, remove or change a heading or a code fence in the body. "
                     f"reword changes words, and section or an edit by hand changes structure. "
                     f"The body as read is at {saved}")
        if args.dry_run:
            print("\n".join(difflib.unified_diff(body.split("\n"), new.split("\n"), "as read",
                                                 "as it would be sent", lineterm="")))
            print(f"GitHub reads it as closing {', '.join(sorted(before)) or 'nothing'} now, "
                  f"and --closes asks for {', '.join(sorted(want)) or 'nothing'}.{carried(new, before)}")
            return
        # The owner can edit the body at any time, so read it again just before sending, and send nothing over an edit.
        if view(repo, num, "body") != body:
            sys.exit(f"{repo}#{num}: the body changed after it was read, so nothing was sent. Rerun this command. "
                     f"The body as first read is at {saved}")
        sent = keep("sent-" + name, args.scratch, new)
        write("gh", "pr", "edit", num, "-R", repo, "--body-file", sent, where=f"As read: {saved}. As sent: {sent}. ")
        sent_now, restore = True, saved
        try:
            back = view(repo, num, "body")
        except (SystemExit, KeyboardInterrupt) as failed:
            sys.exit(f"{str(failed) or 'Interrupted.'} The edit may have landed, so the outcome is unknown. Rerun this command, which "
                     f"looks before it writes. As read: {saved}. As sent: {sent}")
        if back != new:
            sys.exit(f"{repo}#{num}: the body read back differs from what was sent, so nothing was resent. "
                     f"As read before the edit: {saved}. As sent: {sent}")
    # GitHub re-reads a body's closing keywords some time after an edit, so one read can still show the old set.
    limit = time.monotonic() + args.wait
    pause = min(2.0, max(args.wait / 10, 0.05))
    steady = want == before

    def read_closes():
        try:
            return closing_numbers(repo, num)
        except SystemExit as failed:
            sys.exit(f"{failed} {'The edit landed' if sent_now else 'Nothing was sent'}, and GitHub's reading of "
                     f"what the body closes is unknown. Rerun this command, which looks before it writes"
                     f"{f'. The body from before the edit is at {restore}' if restore else ''}")

    # A read that matches may be GitHub catching up on an earlier edit rather than this one, so once a read matches,
    # every read until the wait runs out must match too. Where --closes is the set before, that holds from the start.
    try:
        now, matched = read_closes(), steady
        while time.monotonic() < limit:
            if now == want:
                matched = True
            elif matched:
                break
            time.sleep(pause)
            now = read_closes()
    except KeyboardInterrupt:
        sys.exit(f"{repo}#{num}: interrupted while reading what GitHub reads the body as closing. "
                 f"{'The edit landed' if sent_now else 'Nothing was sent'}"
                 f"{f'. The body from before the edit is at {restore}' if restore else ''}")
    if now != want:
        extra, missing = sorted(now - want), sorted(want - now)
        lost = [r for r in missing if r in before]
        never = [r for r in missing if r not in before]
        kept, gained = [r for r in extra if r in before], [r for r in extra if r not in before]
        took = args.wait - max(0.0, limit - time.monotonic())
        sys.exit(f"{repo}#{num}: after {took:.1f} s GitHub reads the body as closing "
                 f"{', '.join(sorted(now)) or 'nothing'}, not {', '.join(sorted(want)) or 'nothing'}"
                 f"{'. It still closes ' + ', '.join(kept) if kept else ''}"
                 f"{'. It now closes ' + ', '.join(gained) if gained else ''}"
                 f"{'. It no longer closes ' + ', '.join(lost) if lost else ''}"
                 f"{'. It does not yet close ' + ', '.join(never) if never else ''}. "
                 f"GitHub may still be re-reading it, or {UNCOUNTED}. Read it again later, then reword again or "
                 + (f"restore the body from before the edit with gh pr edit --body-file {restore}" if restore else
                    "restore the body from before the edit, which the run that sent it named in its own message "
                    "and GitHub's edit history keeps. This run sent nothing"))
    if not sent_now:
        print(f"{repo}#{num}: nothing was reworded, and GitHub reads it as closing "
              f"{', '.join(sorted(now)) or 'nothing'}, as --closes asks.{carried(body, now)}")
        return
    print(f"{repo}#{num}: reworded and read back, and GitHub reads it as closing "
          f"{', '.join(sorted(now)) or 'nothing'}, as --closes asks"
          f", on every read {'' if steady else 'from the first match '}until the {args.wait:g} s wait ran out."
          f"{carried(new, now)} The body from before the edit is at {saved}")


def structure(body):
    """Return the body's headings and code fence lines, outside and at fences, which reword must leave alone."""
    lines = body.split("\n")
    heads = [(i, line.rstrip()) for i, line in outside_fences(lines) if heading_level(line)]
    fences = [line.strip() for line in lines if (m := FENCE.match(line.rstrip("\r"))) and not (m[1][0] == "`" and "`" in m[2])]
    return [line for _, line in heads], fences


def first_line(text):
    return text.split("\n", 1)[0].strip()


def raw_first_line(text):
    # The file is read in text mode, so no carriage return reaches here.
    return text.split("\n", 1)[0]


def same_text(a, b):
    return a.replace("\r\n", "\n").strip() == b.replace("\r\n", "\n").strip()


def carries(comment, heading, round_no, anchor):
    return first_line(comment) == heading and anchor[:7] in comment \
        and re.search(rf"\bround {round_no}\b", comment, re.IGNORECASE) is not None


def by_login(m, login):
    return [c for c in view(m["repo"], m["num"], "comments") if (c.get("author") or {}).get("login") == login]


def copies(m, heading, round_no, records):
    # A closing comment counts only after the head it names, so one naming an older head is
    # not this post, and a later closing comment names the head it is posted at.
    return [c for c in records if carries(c["body"], heading, round_no, m["anchor"])
            and (heading != FINAL or m["head"][:7] in c["body"])]


def own_round(text):
    """Return (round, anchor) from the first 'round K, of <anchor>' in a comment that opens with a heading, or None."""
    if not HEADING.match(first_line(text)):
        return None
    m = OWN_ROUND.search(text)
    return (int(m["round"]), m["anchor"].lower()) if m else None


def same_commit(a, b):
    # Two abbreviations name one commit when the shorter is the start of the longer.
    n = min(len(a), len(b))
    return a[:n].lower() == b[:n].lower()


def names(body, commit):
    """True when the body names the commit by its first seven characters, and not as the end of a longer hash."""
    return re.search(rf"(?<![0-9a-f]){commit[:7]}", body, re.IGNORECASE) is not None


def pushed_after(bodies, round_no, anchor, later):
    """Return (round, why) for each other round whose comment shows it read past this anchor.

    later holds the commits the head holds after the anchor. A round's comment names its head, so one that names
    this anchor as its own and also a later commit read the anchor before that commit was pushed. One whose own
    anchor is a later commit read past this anchor itself. Either way this round should read from there.
    """
    found = []
    for body in bodies:
        own = own_round(body)
        if not own or own[0] == round_no:
            continue
        if same_commit(own[1], anchor):
            named = [c for c in later if names(body, c)]
            if named:
                found.append((own[0], f"round {own[0]}'s comment names {anchor[:7]} as its anchor and also "
                                      f"{named[0][:7]}, which the head holds after it"))
        elif any(same_commit(own[1], c) for c in later):
            found.append((own[0], f"round {own[0]}'s comment reads {own[1][:7]} as its anchor, which the head "
                                  f"holds after {anchor[:7]}"))
    return sorted(found)


def compare_status(repo, anchor, head):
    """Return why the anchor is not the head or an ancestor of it, or None, the commits the head holds after it, and
    GitHub's status, which is None where the call failed or its answer cannot be read."""
    if head.startswith(anchor):
        return None, [], "identical"
    # GitHub's compare API says "ahead" when the second commit descends from the first, and answers 404 for a
    # commit the repository does not hold. Unpaged, it lists at most 250 commits, so the call pages through
    # them 100 at a time, and --jq then prints the status and the count again at the top of each page.
    done = answer(("gh", "api", f"repos/{repo}/compare/{anchor}...{head}?per_page=100", "--paginate",
                   "--jq", ".status, .ahead_by, .commits[].sha"), encoding="utf-8", errors="backslashreplace")
    if done.returncode:
        return f"GitHub could not compare {anchor[:7]} with the head {head[:7]}: {done.stderr.strip()}", [], None
    statuses, counts, later = [], [], []
    for line in (line.strip() for line in done.stdout.split("\n")):
        if re.fullmatch(r"[0-9a-f]{40}", line):
            later.append(line)
        elif line.isdigit():
            counts.append(int(line))
        elif line:
            statuses.append(line)
    if len(set(statuses)) > 1:
        return (f"GitHub's pages comparing {anchor[:7]} with the head {head[:7]} gave different statuses, "
                f"{', '.join(sorted(set(statuses)))}"), [], None
    status = statuses[0] if statuses else ""
    # Two commits that differ never compare "identical", so only "ahead" passes.
    if status == "ahead":
        # The head is itself one of the commits it holds after the anchor, so a list without it is not whole.
        has_head = any(c.startswith(head) for c in later)
        if set(counts) != {len(set(later))} or not has_head:
            return (f"GitHub says the head {head[:7]} is ahead by {', '.join(map(str, sorted(set(counts))))} commits "
                    f"of the anchor {anchor[:7]} and listed {len(set(later))}"
                    + ("" if has_head else ", without the head among them")
                    + ", so the commits after it are not known"), [], None
        return None, later, status
    if status == "identical":
        return (f"GitHub answered identical for the anchor {anchor[:7]} and the head {head[:7]}, which it gives only for "
                f"one commit, though the head does not start with the anchor"), [], None
    if status not in ("behind", "diverged"):
        return (f"GitHub compared {anchor[:7]} with the head {head[:7]} and answered {status!r}, which is none of "
                f"ahead, behind, diverged, identical"), [], None
    return f"the head {head[:7]} is {status} against the anchor {anchor[:7]}, so the anchor is not in its history", [], status


def compare_range(repo, anchor, head):
    """Return (why the anchor is not the head or an ancestor of it, or None, and the commits the head holds after it)."""
    return compare_status(repo, anchor, head)[:2]


FORCE_PUSHES = ("query($owner: String!, $name: String!, $num: Int!, $endCursor: String) { repository(owner: $owner, "
                "name: $name) { pullRequest(number: $num) { timelineItems(itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT], "
                "first: 100, after: $endCursor) { pageInfo { hasNextPage endCursor } nodes { ... on "
                "HeadRefForcePushedEvent { beforeCommit { oid } } } } } } }")


def replaced_head(repo, num, anchor):
    """Return a head that a force push on this pull request replaced and that is or holds the anchor, and why one
    could not be read."""
    owner, name = repo.split("/", 1)
    # GitHub records each force push on the pull request's timeline, with the head it replaced. A commit GitHub no
    # longer holds has no beforeCommit, and the jq filter skips it.
    done = answer(("gh", "api", "graphql", "--paginate", "-f", f"query={FORCE_PUSHES}", "-f", f"owner={owner}",
                   "-f", f"name={name}", "-F", f"num={num}", "--jq",
                   ".data.repository.pullRequest.timelineItems.nodes[].beforeCommit.oid // empty"),
                  encoding="utf-8", errors="backslashreplace")
    if done.returncode:
        return None, f"GitHub's record of force pushes on {repo}#{num} could not be read: {done.stderr.strip()}"
    befores = list(dict.fromkeys(line.strip() for line in done.stdout.split("\n") if line.strip()))
    # compare_status answers None for an anchor that is the replaced head itself, so one loop covers both.
    unread = []
    for before in befores:
        why, _, status = compare_status(repo, anchor, before)
        if why is None:
            return before, None
        if status is None:
            unread.append(f"GitHub's compare of the anchor with the replaced head {before[:7]} gave no usable "
                          f"answer: {why}")
    return None, "; ".join(unread) or None


def force_pushed(repo, num, anchor, head, why, replaced):
    """Return why an anchor outside the head's history is refused, or None where a recorded force push replaced a head
    that holds it, and no commits for the reuse check, which reads none for such an anchor (#120)."""
    before, unread = replaced_head(repo, num, anchor)
    if before:
        if replaced is not None:
            replaced["before"] = before
            replaced["note"] = (f"the anchor {anchor[:7]} is not in the head {head[:7]}'s history, and GitHub records a "
                                f"force push on this pull request that replaced the head {before[:7]}, which holds it, "
                                f"so the anchor stands. The next round reads the whole change, as review-round.md's "
                                f"step 1 says")
        return None, []
    why += ", and no force push GitHub records on this pull request replaced a head that holds it"
    return why + (f" ({unread})" if unread else ""), []


def check_anchor(repo, num, anchor, head, replaced):
    """Return why the anchor is refused, or None, and the commits read after it, for the reuse check.

    Those are the commits the head holds after the anchor, and none for an anchor that stands only through a force
    push. The force-push record is read only when GitHub answers behind or diverged, so a compare that failed or gave
    no usable answer still refuses.
    """
    why, later, status = compare_status(repo, anchor, head)
    if why and num is not None and status in ("behind", "diverged"):
        return force_pushed(repo, num, anchor, head, why, replaced)
    return why, later


def outside_history(repo, anchor, head, num=None, replaced=None):
    """Return why the anchor is not the head or an ancestor of it, or None when it is.

    With the pull request's number, an anchor outside the head's history also stands when a head a recorded force
    push on that pull request replaced is the anchor or holds it. Then it returns None, and puts that head and a note
    for the session in the dict `replaced`. Without a number, as for a branch, it reads no force push.
    """
    if num is None:
        return compare_range(repo, anchor, head)[0]
    return check_anchor(repo, num, anchor, head, replaced)[0]


def comment_number(c):
    found = re.search(r"issuecomment-(\d+)$", c.get("url") or "")
    return int(found[1]) if found else None


def settle(name, found, text, link=None):
    """Say what to do about a post that is not held exactly once, so two sessions that follow it keep one copy."""
    if not found:
        return (f"{name} should hold this comment once, and the read after posting {link} shows none, which GitHub's "
                "read can do for a while. Rerun nothing and post nothing by hand. Read the comments again later, and "
                "report it if it is still missing")
    links = ", ".join(c.get("url") or "(no link)" for c in found)
    if any(not same_text(c["body"], text) for c in found):
        return (f"{name} should hold this comment once and also holds its key with other text, which may be another "
                f"session's post: {links}. Delete and edit nothing, and report these links")
    if any(comment_number(c) is None for c in found):
        return (f"{name} should hold this comment once and holds it {len(found)} times, and GitHub gave no comment "
                f"number to order them by: {links}. Delete nothing, and report it")
    first, *rest = sorted(found, key=comment_number)
    return (f"{name} should hold this comment once and holds it {len(found)} times. Keep {first['url']}, the one with "
            f"the lowest comment number, delete {', '.join(c['url'] for c in rest)}, read the comments again to "
            "confirm one is left, and report it")


def head_check(repo, num, named):
    """Return the pull request's head on GitHub, and why it is not the head named, or None when it is."""
    head = view(repo, num, "headRefOid")
    if head.startswith(named):
        return head, None
    # Two heads that share their first seven characters are named in full, so the message tells them apart.
    width = 7 if head[:7] != named[:7] else len(head)
    return head, f"{repo}#{num} is at {head[:width]}, not {named[:width]}"


def comment(args):
    if args.mark and len(args.targets) != 1:
        sys.exit("posting nothing, because --mark names one post, and this command names more than one pull request")
    targets, seen = [], set()
    for spec in args.targets:
        m = TARGET.match(spec)
        if not m:
            sys.exit(f"not OWNER/REPO#N=HEAD=ANCHOR=FILE: {spec}")
        if not os.path.isfile(m["file"]):
            sys.exit(f"no comment file at {m['file']}")
        with open(m["file"], encoding="utf-8") as f:
            text = f.read()
        heading = first_line(text)
        if NEAR_FINAL.match(heading) and raw_first_line(text) != FINAL:
            sys.exit(f"posting nothing, because {m['file']} starts {raw_first_line(text)!r}, and a build board counts a "
                     f"closing comment only when its whole first line is {FINAL!r}")
        if not HEADING.match(heading) or not carries(text, heading, args.round, m["anchor"]):
            sys.exit(f"posting nothing, because {m['file']} does not start with a heading and name "
                     f"round {args.round} and {m['anchor'][:7]}, so a retry could not recognise it")
        own = own_round(text)
        if not own or own[0] != args.round or not same_commit(own[1], m["anchor"]):
            sys.exit(f"posting nothing, because the first 'round <K>, of <anchor>' in {m['file']} is not "
                     f"'round {args.round}, of {m['anchor'][:7]}', so a later round could not read which anchor this one used")
        if m["head"][:7] not in text:
            sys.exit(f"posting nothing, because {m['file']} does not name the head {m['head'][:7]}")
        pull = (m["repo"].lower(), int(m["num"]))
        if pull in seen:
            sys.exit(f"posting nothing, because {m['repo']}#{m['num']} is named twice")
        seen.add(pull)
        targets.append((m, text, heading))
    checked = [head_check(m["repo"], m["num"], m["head"]) for m, _, _ in targets]
    heads, wrong = [head for head, _ in checked], [why for _, why in checked if why]
    if wrong:
        sys.exit("posting nothing, because a head does not match: " + "; ".join(wrong))
    history, unread, notes = [], [], []
    for (m, text, heading), head in zip(targets, heads):
        found = {}
        why, later = check_anchor(m["repo"], m["num"], m["anchor"], head, found)
        history.append((why, later))
        if not why and found:
            # A closing comment ends the review, and no lens read a head a force push wrote, so the review takes a
            # round at the new head first, as step 6 of review-round.md says.
            if heading == FINAL:
                unread.append(f"{m['repo']}#{m['num']}: the anchor {m['anchor'][:7]} stands only because a force "
                              f"push replaced {found['before'][:7]}")
            else:
                notes.append(f"{m['repo']}#{m['num']}: {found['note']}")
    outside = [f"{m['repo']}#{m['num']}: {why}" for (m, _, _), (why, _) in zip(targets, history) if why]
    if outside:
        sys.exit("posting nothing, because an anchor was not shown to be the head or an ancestor of it: " + "; ".join(outside)
                 + ". Check that each anchor is the commit this round's brief anchors at, and post nothing by hand")
    if unread:
        sys.exit(f"posting nothing, because a {FINAL!r} comment would close the review at a head no lens read: "
                 + "; ".join(unread) + ". A round's own comment posts under '## Review, round <N>' instead, and a "
                 "closing comment posts nothing. Then run a round at the new head, whose comment can close the "
                 "review, as review-round.md's step 6 says")
    for note in notes:
        print(note)
    login = run("gh", "api", "user", "--jq", ".login").strip()
    read = [by_login(m, login) for m, _, _ in targets]
    # This runs before the checks below, because one of them sends the session to post by hand.
    reused = [f"{m['repo']}#{m['num']}: {why}"
              for (m, _, _), bodies, (_, later) in zip(targets, read, history)
              for _, why in pushed_after([c["body"] for c in bodies], args.round, m["anchor"], later)]
    if reused:
        landed = [f"{m['repo']}#{m['num']}" for (m, _, heading), bodies in zip(targets, read)
                  if copies(m, heading, args.round, bodies)]
        sys.exit("posting nothing, because another round read past this anchor: " + "; ".join(reused)
                 + ". Every commit pushed after a round gets a round of its own, so check that each anchor is the "
                 "commit this round's brief anchors at. Where that later commit is not this pull request's own, "
                 "such as a commit of the base a merge brought in, report it"
                 + (f". This round's comment is already on {', '.join(landed)}" if landed else ""))
    pending, doubled = [], []
    for (m, text, heading), bodies in zip(targets, read):
        name = f"{m['repo']}#{m['num']}"
        mine = copies(m, heading, args.round, bodies)
        if heading == FINAL and any(not same_text(c["body"], text) for c in mine):
            sys.exit(f"posting nothing, because {name} already carries a {FINAL!r} comment on round "
                     f"{args.round} and {m['anchor'][:7]} at the head {m['head'][:7]}, which closes the "
                     "review, whether it is that round's own comment or an earlier closing comment. "
                     "Report it, and post no second one")
        if any(not same_text(c["body"], text) for c in mine):
            sys.exit(f"posting nothing, because {name} already carries this heading, round and anchor with "
                     "different text. Report it, and once it is settled post by hand after the checks review-round.md's step 7 "
                     "gives for a hand post")
        if len(mine) > 1:
            doubled.append(settle(name, mine, text))
        elif mine:
            # The link lets close_round.py name the comment in the next brief on a rerun.
            print(f"{name}: already carries this comment, so skipped {mine[0].get('url') or ''}".rstrip())
        else:
            pending.append((name, m, text, heading))
    for name, m, text, heading in pending:
        if args.dry_run:
            if args.mark and os.path.exists(args.mark):
                sys.exit(marked(args.mark))
            print(f"{name}: would post {m['file']}")
            continue
        link = send(args.mark, "gh", "pr", "comment", m["num"], "-R", m["repo"], "--body-file", m["file"])
        print(f"{name}: posted {link}")
        found = copies(m, heading, args.round, by_login(m, login))
        if len(found) != 1:
            doubled.append(settle(name, found, text, link))
    if doubled:
        sys.exit("; ".join(doubled))


def branch_tip(repo, branch):
    """Return the branch's tip on GitHub, and why it could not be read, or None when it could."""
    # A raw "#" or "?" would end the path, and GitHub resolves "..", so the name is encoded and the name
    # GitHub answers for must be the one asked for.
    done = answer(("gh", "api", f"repos/{repo}/branches/{urllib.parse.quote(branch, safe='/')}",
                   "--jq", ".name, .commit.sha"), encoding="utf-8", errors="backslashreplace")
    lines = done.stdout.strip().split("\n")
    if done.returncode or len(lines) != 2 or not re.fullmatch(r"[0-9a-f]{40}", lines[1]):
        return None, f"GitHub did not give the tip of {branch} in {repo}: {done.stderr.strip() or done.stdout.strip()!r}"
    if lines[0] != branch:
        return None, f"GitHub answered for the branch {lines[0]!r}, not {branch!r}"
    return lines[1], None


def check(args):
    parsed, tips, wrong = [], [], []
    for spec in args.targets:
        m = TARGET.match(spec) or CHECK_BRANCH.match(spec)
        if not m:
            sys.exit(f"not OWNER/REPO#N=HEAD=ANCHOR=FILE or OWNER/REPO@BRANCH=ANCHOR=FILE: {spec}")
        if not os.path.isfile(m["file"]):
            sys.exit(f"no comment file at {m['file']}")
        parsed.append(m)
    for m in parsed:
        pull = "num" in m.groupdict()
        name = f"{m['repo']}#{m['num']}" if pull else f"{m['repo']}@{m['branch']}"
        with open(m["file"], encoding="utf-8") as f:
            text = f.read()
        missing = [f"the anchor {m['anchor'][:7]}"] if m["anchor"][:7] not in text else []
        if pull and m["head"][:7] not in text:
            missing.append(f"the head {m['head'][:7]}")
        if missing:
            wrong.append(f"{m['file']} does not name {' and '.join(missing)}")
        tip, why = head_check(m["repo"], m["num"], m["head"]) if pull else branch_tip(m["repo"], m["branch"])
        tips.append((name, tip))
        if why:
            wrong.append(why if pull else f"{name}: {why}")
    if wrong:
        sys.exit("post nothing, because a file, a head or a branch does not match: " + "; ".join(wrong))
    # On a pull request, an anchor that stands only through a force push passes as it does for comment, and a file
    # headed "## Review complete" whose anchor stands only that way does not, because no lens read the head.
    history, pushed, unread = [], [], []
    for m, (name, tip) in zip(parsed, tips):
        found = {}
        if "num" in m.groupdict():
            history.append(check_anchor(m["repo"], m["num"], m["anchor"], tip, found))
        else:
            history.append(compare_range(m["repo"], m["anchor"], tip))
        pushed.append(found)
        if found and not history[-1][0]:
            with open(m["file"], encoding="utf-8") as f:
                if first_line(f.read()) == FINAL:
                    unread.append(f"{name}: the anchor {m['anchor'][:7]} stands only because a force push replaced "
                                  f"{found['before'][:7]}")
    outside = [f"{name}: {why}" for (name, _), (why, _) in zip(tips, history) if why]
    if outside:
        sys.exit("post nothing, because an anchor was not shown to be the head or an ancestor of it: " + "; ".join(outside))
    if unread:
        sys.exit(f"post nothing, because a {FINAL!r} file would close the review at a head no lens read: "
                 + "; ".join(unread) + ". Run a round at the new head first, as review-round.md's step 6 says")
    # On a pull request, refuse an anchor another round read past, as comment does. The round is the comment's own.
    pulls = [(m, later) for m, (_, later) in zip(parsed, history) if "num" in m.groupdict()]
    if pulls:
        login = run("gh", "api", "user", "--jq", ".login").strip()
        reused = []
        for m, later in pulls:
            with open(m["file"], encoding="utf-8") as f:
                own = own_round(f.read())
            bodies = [c["body"] for c in by_login(m, login)]
            # Skip only the file's own round, and only when its round line names this anchor.
            mine = own[0] if own and same_commit(own[1], m["anchor"]) else None
            reused += [f"{m['repo']}#{m['num']}: {why}" for _, why in pushed_after(bodies, mine, m["anchor"], later)]
        if reused:
            sys.exit("post nothing, because another round read past this anchor: " + "; ".join(reused)
                     + ". Check that each anchor is the commit this round's brief anchors at")
    for m, (name, tip), found in zip(parsed, tips, pushed):
        where = ("is the head" if tip.startswith(m["anchor"]) else
                 f"stands through a force push that replaced {found['before'][:7]}, beside the head" if found else
                 "is an ancestor of the head")
        named = "names them" if "num" in m.groupdict() else "names the anchor"
        print(f"{name}: the anchor {m['anchor'][:7]} {where} {tip[:7]}, and {m['file']} {named}, so it may post")


def cost_key(text):
    """Return (round, anchor's first seven, repo, number) from a ## Cost comment, or None."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[0] != COST_HEADING:
        return None
    rest = [line for line in lines[1:] if line.strip()]
    m = COST_LINE.match(rest[0]) if rest else None
    link = PULL_LINK.match(m["link"]) if m else None
    if not link:
        return None
    return int(m["round"]), m["anchor"][:7], link["repo"].lower(), int(link["num"])


def cost_copies(repo, num, key, login):
    return [c for c in view(repo, num, "comments", kind="issue")
            if (c.get("author") or {}).get("login") == login and cost_key(c["body"]) == key]


def other_anchors(repo, num, key, login):
    """Return this login's ## Cost comments for the same round and pull request under another anchor."""
    return [c for c in view(repo, num, "comments", kind="issue")
            if (c.get("author") or {}).get("login") == login and (k := cost_key(c["body"]))
            and k[0] == key[0] and k[2:] == key[2:] and k[1] != key[1]]


def cost(args):
    issue, pull = SPEC.match(args.issue), SPEC.match(args.pull)
    if not issue:
        sys.exit(f"not OWNER/REPO#N: {args.issue}")
    if not pull:
        sys.exit(f"not OWNER/REPO#N: {args.pull}")
    if not re.fullmatch(r"[0-9a-f]{7,40}", args.anchor):
        sys.exit(f"not a commit of 7 to 40 hex characters: {args.anchor}")
    if not os.path.isfile(args.file):
        sys.exit(f"no comment file at {args.file}")
    with open(args.file, encoding="utf-8") as f:
        text = f.read()
    key = (args.round, args.anchor[:7], pull["repo"].lower(), int(pull["num"]))
    if cost_key(text) != key:
        sys.exit(f"posting nothing, because {args.file} does not start with the line {COST_HEADING!r} and then "
                 f"'Review round {args.round}, of `{args.anchor[:7]}`, on <the URL of {args.pull}>', "
                 "so a retry could not recognise it")
    repo, num, name = issue["repo"], issue["num"], args.issue
    login = run("gh", "api", "user", "--jq", ".login").strip()
    others = other_anchors(repo, num, key, login)
    if others:
        anchors = ", ".join(sorted({cost_key(c["body"])[1] for c in others}))
        links = ", ".join(c.get("url") or "(no link)" for c in others)
        sys.exit(f"posting nothing, because {name} already carries round {args.round}'s {COST_HEADING} comment for "
                 f"{args.pull} under the anchor {anchors}, not {key[1]}, at {links}, and a {COST_HEADING} total would "
                 "count the round twice. Delete and edit nothing, since either may hold another session's spend, "
                 "and report the links")
    mine = cost_copies(repo, num, key, login)
    if any(not same_text(c["body"], text) for c in mine):
        links = ", ".join(c.get("url") or "(no link)" for c in mine)
        sys.exit(f"posting nothing, because {name} already carries this round's {COST_HEADING} comment with "
                 f"different text at {links}. Where that comment is this file's text plus the build's line this session added at "
                 "the closing comment or the handover, as review-round.md's steps 6 and 7 ask, that is expected, so post nothing "
                 "more. Otherwise edit nothing, since it may hold another session's spend, and report it")
    if len(mine) > 1:
        sys.exit(settle(name, mine, text))
    if mine:
        print(f"{name}: already carries this comment, so skipped")
        return
    if args.dry_run:
        if args.mark and os.path.exists(args.mark):
            sys.exit(marked(args.mark))
        print(f"{name}: would post {args.file}")
        return
    link = send(args.mark, "gh", "issue", "comment", num, "-R", repo, "--body-file", args.file)
    print(f"{name}: posted {link}")
    found = cost_copies(repo, num, key, login)
    if len(found) != 1:
        sys.exit(settle(name, found, text, link))


def round_number(value):
    if not re.fullmatch(r"[0-9]+", value):
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a round's number. Give the number of the round the comment reports, "
            "and for a closing comment the round it closes, as in --round 12")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    edit = commands.add_parser("revision")
    edit.add_argument("pull")
    edit.add_argument("--scratch", required=True)
    edit.add_argument("--file", required=True)
    edit.add_argument("--replace", type=int)
    edit.add_argument("--mark", metavar="PATH")
    edit.add_argument("--dry-run", action="store_true")
    edit.set_defaults(handler=revision)

    part = commands.add_parser("section")
    part.add_argument("pull")
    part.add_argument("--heading", required=True)
    part.add_argument("--scratch", required=True)
    part.add_argument("--file", required=True)
    part.add_argument("--dry-run", action="store_true")
    part.set_defaults(handler=section)

    words = commands.add_parser("reword")
    words.add_argument("pull")
    words.add_argument("--old", required=True)
    words.add_argument("--new", required=True)
    words.add_argument("--closes", required=True)
    words.add_argument("--scratch", required=True)
    words.add_argument("--wait", type=float, default=60.0)
    words.add_argument("--dry-run", action="store_true")
    words.set_defaults(handler=reword)

    post = commands.add_parser("comment")
    post.add_argument("targets", nargs="+")
    post.add_argument("--round", type=round_number, required=True)
    post.add_argument("--mark", metavar="PATH")
    post.add_argument("--dry-run", action="store_true")
    post.set_defaults(handler=comment)

    gate = commands.add_parser("check")
    gate.add_argument("targets", nargs="+")
    gate.set_defaults(handler=check)

    price = commands.add_parser("cost")
    price.add_argument("issue")
    price.add_argument("--round", type=round_number, required=True)
    price.add_argument("--pull", required=True)
    price.add_argument("--anchor", required=True)
    price.add_argument("--file", required=True)
    price.add_argument("--mark", metavar="PATH")
    price.add_argument("--dry-run", action="store_true")
    price.set_defaults(handler=cost)

    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
