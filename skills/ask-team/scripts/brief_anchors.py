#!/usr/bin/env python3
"""Print the "Subject and anchors" list of a review brief, or write the next round's brief from the last.

Usage:
    brief_anchors.py OWNER/REPO#N[=CHECKOUT] [OWNER/REPO#N[=CHECKOUT] ...]
    brief_anchors.py --next PREVIOUS_BRIEF --out NEW_BRIEF [--fix OWNER/REPO#N=FIX ...] [OPTIONS] OWNER/REPO#N=HEAD [...]
    brief_anchors.py --next PREVIOUS_BRIEF --out NEW_BRIEF [--fix FIX] [OPTIONS] HEAD

OPTIONS, each given at most once except --comment and --left:
    --comment URL      the last round's review comment on one pull request the brief lists
    --reads TEXT       what the last round's fixes changed, which fills the blank on what the round reads
    --reads-file FILE  the same from a file, which may hold a list under its first line, in place of --reads
    --left TEXT        one finding left for a follow-up issue, added under `## Out of scope`
    --ci-passed        add the last round's head to the facts' list of heads CI passed at, once GitHub shows
                       every check run on it passed

The first form prints one numbered item per pull request, with its head
commit, the merge base it is diffed against, its branch, its checkout and its
diff command. The merge base comes from GitHub's compare API rather than the
base branch's tip, so a base that moved after the branch was cut adds nothing
to the diff. A checkout whose HEAD is not the pull request's head is flagged,
because a lens reading it would review other code than the anchor. Each item
ends with a placeholder paragraph for what the pull request changes, which the
session writes by hand.

The `--next` form reads a brief this script's items anchor, and writes the
next round's brief to NEW_BRIEF. HEAD is the commit the next round anchors at,
named for every pull request the brief lists, or bare when it lists one. FIX is
the commit that holds the last round's fixes, where a later commit, such as a
merge of the base, sits on top of it. It defaults to HEAD, and the run stops on
a FIX that GitHub does not show as HEAD or an ancestor of it. Where the last
round's head is not FIX or an ancestor of it, it stops when HEAD still holds
that head, because FIX then names a commit from before the round's fixes. When
HEAD does not hold it, as after a force push such as a rebase, it says so on
standard error and writes the brief, because the diff from that head to FIX
then holds the whole rebase rather than the round's fixes. That pull request's
part of the blank then names the whole change, from the merge base to HEAD,
as review-round.md's step 1 says. It stops, writing nothing, when GitHub cannot
compare the two, such as for a head it no longer holds, or gives an answer it
does not document. The run changes up to seven things and keeps every other line.

1. The round number at the end of the title goes up by one.
2. Each item's first line is printed again from GitHub, as the first form
   prints it, so a merge of the base moves the merge base too. It stops when
   GitHub's head is not the HEAD given, because the brief would anchor at a
   commit no one pushed. The line's list of earlier rounds' anchors gains
   the round just finished and its head.
3. Every `archive <commit>` that names a pull request's old head names its new
   one. One that names another commit stops the run. Neither reaches
   `## Out of scope`, where earlier rounds' findings may quote a command.
4. The paragraph that starts `This round reads`, with any list right under
   it and the indented lines inside that list, is replaced by a blank, in
   angle brackets, for the session to fill. The blank names the diff from
   the last round's head to FIX, or the whole change for a pull request a
   force push replaced. It reads the Markdown by pattern
   rather than with a parser, so each line it replaces from the first one that
   starts like a list item on is named on standard error, where a misread
   shows. It never replaces an item line. A
   brief with no such paragraph gets the blank after its items, which ends at
   the first line that is neither blank nor indented. Each --comment adds a
   sentence naming the last round's review comment on its pull request, which
   the URL names, and it stops on a URL that is not a comment or review on a
   pull request the brief lists, or on a second URL for the same one. --reads
   fills the blank: the paragraph then carries no angle brackets, and TEXT
   follows the diffs it names. --reads-file fills it the same way from a
   file whose first line continues the paragraph, or starts a list under it,
   and whose other lines may be a list with indented lines inside it, such
   as one bullet per passage the fixes changed. It stops on a heading, a code
   fence or an item line in FILE, and on any FILE the next run would not
   replace whole, such as a second paragraph after a blank line, because that
   run reads the paragraph by the same rule. No other change reaches that
   paragraph.
5. Every "at `<commit>`" under `## Facts not to re-derive`, outside a code
   fence, that names a pull request's old head, such as the commit the charter
   is read at, names its new head, cut to the same length. Each line it moves
   is named on standard error, since a fact can tell history. An "at" mention
   anywhere else, such as the commit a passage is frozen at, stays, and so does
   one on a `- CI passed on` line, with or without --ci-passed.
6. Each --left TEXT becomes a line `  - Round <N>: TEXT` under the bullet that
   starts `- Left for a follow-up issue` and a comma or a colon, in
   `## Out of scope`, after its last entry. Where that section has no such
   bullet, the run adds one after the section's first list of `- ` bullets.
   It stops on a brief with no `## Out of scope` section, or one that holds
   no such list, before it calls GitHub. It reads an item's wrapped lines,
   and an entry's, only when they are indented by two spaces or more, so a
   line indented less, or by a tab, ends the list. The template's items each
   sit on one line. The scan for
   lines that still name an old head skips the entries it adds, and numbers
   lines as the written brief does.
7. With --ci-passed, each pull request's line `- CI passed on OWNER/REPO PR
   #N at ...` under `## Facts not to re-derive` gains the last round's head,
   or the run adds that line at the end of the facts. It first asks GitHub for
   the check runs on that head, and stops, writing nothing, when there are
   none or any one has not finished as a success, neutral or skipped, naming
   the first five and counting the rest. It reads check runs only, not the
   older commit statuses, so a repository whose CI reports only statuses
   cannot use it. The move of "at"
   mentions in change 5 skips these lines, and so does the scan for lines that
   still name an old head, because each lists earlier heads on purpose. It
   stops on a brief with no facts section before it calls GitHub. After it
   reads GitHub, it stops on a CI line that holds more than its list of
   commits, such as a note on a flaky job, because it rewrites the line from
   the commits alone. Such a note goes on a line of its own, naming its
   commit as "on `<commit>`", because change 5 would move an "at `<commit>`"
   there to the new head.

Changes 3, 5, 6 and 7 read a section as the lines under a `# ` or `## ` heading,
and skip a heading or a bullet inside a code fence. As in CommonMark, a
backtick fence's opening line holds no other backtick, and a fence closes only
on a line of the character that opened it, at least as long.

TEXT for --reads and --left is one line, because a line break would start a
paragraph or a list item the next run reads as its own. --reads-file is the
way to give more than one line.

It also stops on an item's first line that holds anything it did not print,
such as a description an older version put there, because a reprint would
drop it. It writes nothing when it stops, and refuses a NEW_BRIEF that already exists,
so a rerun cannot overwrite a brief the session has filled. On standard error
it names each other line that still names an old head, for the session to
read. That scan skips item lines, the entries --left adds, the CI-passed lines
and the whole paragraph on what the round reads, whether the blank, --reads or
--reads-file wrote it, because that paragraph names the last round's head on
purpose.
"""

import json
import os
import re
import subprocess
import sys

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

SPEC = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)#(?P<num>\d+)(?:=(?P<checkout>.+))?$")
NEXT_SPEC = re.compile(r"^(?:(?P<repo>[\w.-]+/[\w.-]+)#(?P<num>\d+)=)?(?P<head>[0-9a-f]{7,40})$")
PLAIN_REF = re.compile(r"^[\w./-]+$")
TITLE = re.compile(r"^(# .*, round )(\d+)\s*$")
ITEM = re.compile(r"^(?P<n>\d+)\. \*\*(?P<repo>[\w.-]+/[\w.-]+) PR #(?P<num>\d+)\*\*, head `(?P<head>[0-9a-f]{7,40})`")
CHECKOUT = re.compile(r" Checkout: `(?P<checkout>[^`]+)` \(branch ")
EARLIER = re.compile(r" Earlier rounds read (?P<list>round \d+ `[0-9a-f]{7,40}`(?:, round \d+ `[0-9a-f]{7,40}`)*)\.\s*$")
EARLIER_ITEM = re.compile(r"round (\d+) `([0-9a-f]{7,40})`")
ARCHIVE = re.compile(r"\barchive\s+([0-9a-f]{7,40})\b")
AT = re.compile(r"\bat `([0-9a-f]{7,40})`")
COMMENT = re.compile(r"^https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/pull/(?P<num>\d+)"
                     r"#(?:issuecomment|pullrequestreview)-\d+$")
LEFT = "- Left for a follow-up issue, so not a new finding unless this change made it worse:"
FACTS = "## Facts not to re-derive"
CI_LINE = re.compile(r"^- CI passed on (?P<repo>[\w.-]+/[\w.-]+) PR #(?P<num>\d+) at (?P<list>.*?)\.?\s*$")
CI_SHA = re.compile(r"`([0-9a-f]{7,40})`")
CI_LIST = re.compile(r"`[0-9a-f]{7,40}`(?:(?:, | and |, and )`[0-9a-f]{7,40}`)*")
# The conclusions a finished check run may have and still count as passed. GitHub documents the others, such as
# failure, cancelled, timed_out, action_required, stale and startup_failure, and each counts as not passed.
PASSED = ("success", "neutral", "skipped")
ANSWER = 120  # seconds one call to gh may take
# The bullet the script reads, which round 1 may have worded more briefly, as `- Left for a follow-up issue:`. A
# bullet such as "- Left for a follow-up issue already filed" is another one.
LEFT_BULLET = re.compile(r"- Left for a follow-up issue[,:]")
# A backtick fence's opening line holds no other backtick, as in CommonMark, so "```x``` reads" is inline code.
FENCE = re.compile(r"^\s*(`{3,}(?!.*`)|~{3,})")
HEADING = re.compile(r"^#{1,2}\s")
OUT_OF_SCOPE = "## Out of scope"
READS = ("This round reads", "<This round reads", "<From round 2 on,")
LIST_LINE = re.compile(r"^\s*(\d+[.)]|[-*+])\s")
# Inside a paragraph only a list that starts at 1, or a bullet, begins a list, as in Markdown, so a wrapped line
# such as "2026. It also reads" stays prose.
LIST_IN_PARAGRAPH = re.compile(r"^\s*(1[.)]|[-*+])\s")
REF_FORM = r"(?:`[\w./-]+`|\*\*unusual branch name .+?\*\*)"
# The whole first line as anchor() prints it, with the list --next adds. Anything else on it is the session's text,
# which a reprint would drop.
PRINTED = re.compile(
    rf"^\d+\. \*\*[\w.-]+/[\w.-]+ PR #\d+\*\*, head `[0-9a-f]{{7}}`, base `[0-9a-f]{{7}}` on {REF_FORM}\."
    rf"(?: Checkout: `[^`]+` \(branch {REF_FORM}\)\.(?: \*\*Checkout HEAD is `[0-9a-f]{{7}}`, not the head\. "
    rf"Update it first\.\*\*)?| Branch {REF_FORM}, no checkout given\.)(?: \*\*State: [A-Z_]+\.\*\*)?"
    rf" Diff: `git diff [0-9a-f]{{7}} [0-9a-f]{{7}}`\."
    rf"(?: Earlier rounds read round \d+ `[0-9a-f]{{7,40}}`(?:, round \d+ `[0-9a-f]{{7,40}}`)*\.)?\s*$")


def ref(name):
    # A fork's author picks its branch name, and git allows backticks in one,
    # so a name outside the plain set is printed flagged rather than in a code span.
    if PLAIN_REF.match(name):
        return f"`{name}`"
    return f"**unusual branch name {name!r}**"


def run(*args):
    try:
        done = subprocess.run(args, capture_output=True, encoding="utf-8", errors="backslashreplace", timeout=ANSWER)
    except subprocess.TimeoutExpired:
        sys.exit(f"{' '.join(args)} gave no answer in {ANSWER} s")
    if done.returncode:
        sys.exit(f"{' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def anchor(repo, num, checkout):
    """Return the item's first line, without its number, the pull request's full head and its merge base."""
    pr = json.loads(run("gh", "pr", "view", num, "-R", repo,
                        "--json", "headRefOid,headRefName,baseRefName,state"))
    head = pr["headRefOid"]
    base = run("gh", "api", f"repos/{repo}/compare/{pr['baseRefName']}...{head}",
               "--jq", ".merge_base_commit.sha")
    line = (f"**{repo} PR #{num}**, head `{head[:7]}`, base `{base[:7]}` "
            f"on {ref(pr['baseRefName'])}.")
    if checkout:
        line += f" Checkout: `{checkout}` (branch {ref(pr['headRefName'])})."
        local = run("git", "-C", checkout, "rev-parse", "HEAD")
        if local != head:
            line += f" **Checkout HEAD is `{local[:7]}`, not the head. Update it first.**"
    else:
        line += f" Branch {ref(pr['headRefName'])}, no checkout given."
    if pr["state"] != "OPEN":
        line += f" **State: {pr['state']}.**"
    line += f" Diff: `git diff {base[:7]} {head[:7]}`."
    return line, head, base


# The four answers GitHub documents. Two different commits never compare "identical", which is listed because GitHub
# documents it, not because a run reaches it.
STATUSES = ("ahead", "behind", "diverged", "identical")


def status(repo, base, head):
    """GitHub's compare status of head against base, stopping on a failure or an answer GitHub does not document."""
    answer = run("gh", "api", f"repos/{repo}/compare/{base}...{head}", "--jq", ".status")
    if answer not in STATUSES:
        sys.exit(f"GitHub compared {base[:7]} with {head[:7]} on {repo} and answered {answer!r}, which is none of "
                 f"{', '.join(STATUSES)}. Writing nothing")
    return answer


def same(a, b):
    return a.startswith(b) or b.startswith(a)


def placeholder(n):
    return " " * len(f"{n}. ") + "<What it changes.>"


def print_anchors(specs):
    matches, seen = [], set()
    for spec in specs:
        m = SPEC.match(spec)
        if not m:
            sys.exit(f"not OWNER/REPO#N[=CHECKOUT]: {spec}")
        key = f"{m['repo']}#{int(m['num'])}".lower()
        if key in seen:
            sys.exit(f"{spec}: that pull request is named twice")
        seen.add(key)
        matches.append(m)
    for i, m in enumerate(matches, 1):
        line, _, _ = anchor(m["repo"], m["num"], m["checkout"])
        if i > 1:
            print()
        print(f"{i}. {line}\n\n{placeholder(i)}")


def paragraph_end(lines, i):
    while i < len(lines) and lines[i].strip():
        i += 1
    return i


def block_end(lines, i):
    """The end of the block that starts at i, which also ends at an item line, since an item never belongs to it."""
    i += 1
    while i < len(lines) and lines[i].strip() and not ITEM.match(lines[i]):
        i += 1
    return i


def resolve(specs, names, what):
    """Map each spec to the pull request it names, keyed by OWNER/REPO#N in lower case."""
    found = {}
    for spec in specs:
        s = NEXT_SPEC.match(spec)
        if not s:
            sys.exit(f"not OWNER/REPO#N={what} or {what}: {spec}")
        if s["repo"] is None:
            if len(specs) != 1 or len(names) != 1:
                sys.exit(f"a bare {what} works only for a brief that lists one pull request")
            key = names[0].lower()
        else:
            key = f"{s['repo']}#{int(s['num'])}".lower()
        if key not in (n.lower() for n in names):
            sys.exit(f"{spec}: the brief lists no such pull request")
        if key in found:
            sys.exit(f"{spec}: that pull request's {what} is named twice")
        found[key] = s["head"]
    return found


def reads_end(lines, start):
    """Where the paragraph on what the round reads, which starts at start, ends, and its first list-like line.

    A list right under the paragraph, such as the commits it read, belongs to it, with or without a blank line
    above it, and so do the indented lines inside that list."""
    end = block_end(lines, start)
    first = next((k for k in range(start + 1, end) if LIST_IN_PARAGRAPH.match(lines[k])), end)
    named = next((k for k in range(start + 1, end) if LIST_LINE.match(lines[k])), end)
    listed = first < end
    while True:
        after = end
        while after < len(lines) and not lines[after].strip():
            after += 1
        if after < len(lines) and not ITEM.match(lines[after]) and (
                LIST_LINE.match(lines[after]) or (listed and lines[after][0] in " \t")):
            end, listed = block_end(lines, after), True
        else:
            return end, named


def reads_lines(path):
    """The lines of --reads-file, refusing what would end the paragraph or be read as another part of the brief."""
    try:
        # newline="" keeps a lone CR, which text mode would turn into a line break, so the check below sees it.
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"--reads-file {path}: {e}. Writing nothing")
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        sys.exit(f"--reads-file {path} is empty. Writing nothing")
    for n, line in enumerate(lines, 1):
        if "\r" in line:
            sys.exit(f"--reads-file {path}: line {n} holds a carriage return. Writing nothing")
        if re.match(r"^\s{0,3}#{1,6}\s", line) or FENCE.match(line) or ITEM.match(line):
            sys.exit(f"--reads-file {path}: line {n} is a heading, a code fence or an item line, which would end "
                     f"the paragraph on what the round reads: {line.strip()}. Writing nothing")
    return lines


def one_line(option, text):
    if not text.strip() or "\n" in text or "\r" in text:
        sys.exit(f"{option} takes one line of text, not {text!r}. Writing nothing")
    return text.strip()


def add_left(lines, left, finished, previous):
    """Add each finding left for a follow-up issue under the LEFT bullet of `## Out of scope`."""
    where = sections(lines)
    inside = [i for i, (section, _) in enumerate(where) if section == OUT_OF_SCOPE]
    if not inside:
        sys.exit(f"{previous}: no '{OUT_OF_SCOPE}' section to add --left to. Writing nothing")
    start, end = inside[0], inside[-1] + 1
    new = [f"  - Round {finished}: {text}" for text in left]
    # A line counts only under `## Out of scope` and outside a fence, since another section can sit between two
    # headings of that name.
    usable = [where[i] == (OUT_OF_SCOPE, False) for i in range(len(lines))]
    bullet = next((i for i in range(start + 1, end) if usable[i] and LEFT_BULLET.match(lines[i])), None)
    if bullet is not None:
        at = bullet + 1
        # A blank line inside the list of entries does not end it, so a new entry goes after the last one.
        while at < end and (lines[at].startswith("  ") or (
                not lines[at].strip() and at + 1 < end and lines[at + 1].startswith("  "))):
            at += 1
        lines[at:at] = new
        return range(at, at + len(new))
    first = next((i for i in range(start + 1, end) if usable[i] and lines[i].startswith("- ")), None)
    if first is None:
        sys.exit(f"{previous}: '{OUT_OF_SCOPE}' holds no list of `- ` bullets to add --left to. Writing nothing")
    at = first
    # A blank line between two items of a loose list does not end it, so the new bullet goes after its last item.
    while at < end and (lines[at].startswith("- ") or lines[at].startswith("  ") or (
            not lines[at].strip() and at + 1 < end and lines[at + 1].startswith(("- ", "  ")))):
        at += 1
    lines[at:at] = [LEFT] + new
    return range(at, at + 1 + len(new))


def sections(lines):
    """The `#` or `## ` heading each line sits under, and whether it sits inside a code fence.

    As in CommonMark, a backtick fence's opening line holds no other backtick, and a fence closes only on a line of
    the character that opened it, at least as long, so a `~~~` inside a backtick fence, or three backticks inside a
    fence of four, stays inside it. A `###` heading or deeper sits inside the section above it."""
    found, section, fence = [], None, None
    for line in lines:
        m = FENCE.match(line)
        if fence is None and m:
            fence = m[1]
            found.append((section, True))
            continue
        if fence is not None:
            if m and line.strip() == line.strip()[0] * len(line.strip()) and line.strip()[0] == fence[0] \
                    and len(line.strip()) >= len(fence):
                fence = None
            found.append((section, True))
            continue
        if HEADING.match(line):
            section = line.strip()
        found.append((section, False))
    return found


def check_runs(repo, sha):
    """Return the name, status and conclusion of every check run GitHub shows on sha."""
    answer = run("gh", "api", "--paginate", f"repos/{repo}/commits/{sha}/check-runs",
                 "--jq", '.check_runs[] | [.name, .status, (.conclusion // "")] | @tsv')
    # run() strips the tab that ends the last line of a run with no conclusion, so each short row is filled up again.
    rows = [line.split("\t") for line in answer.split("\n") if line.strip()]
    return [row + [""] * (3 - len(row)) for row in rows]


def named(rows):
    """Name the first five of the checks and count the rest. The reviewed branch chooses a name, so it is quoted and cut."""
    more = f"; and {len(rows) - 5} more" if len(rows) > 5 else ""
    return "; ".join(" ".join([repr(r[0][:60])] + [part for part in r[1:] if part]) for r in rows[:5]) + more


def ci_passed(repo, sha):
    """Stop unless GitHub shows check runs on sha and every one of them finished as passed."""
    runs = check_runs(repo, sha)
    if not runs:
        sys.exit(f"--ci-passed: GitHub shows no check run on {repo} at {sha}, so nothing shows CI passed there. "
                 f"Writing nothing")
    bad = [r for r in runs if r[1] != "completed" or r[2] not in PASSED]
    if bad:
        sys.exit(f"--ci-passed: not every check run on {repo} at {sha} passed: {named(bad)}. Writing nothing")


def and_list(shas):
    quoted = [f"`{s}`" for s in shas]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def add_ci(lines, moves):
    """Add each pull request's last round head to its line of heads CI passed at, under the facts."""
    where = sections(lines)
    for it, old, *_ in moves:
        key = f"{it['repo']}#{int(it['num'])}".lower()
        at = next((i for i, line in enumerate(lines) if where[i] == (FACTS, False) and CI_LINE.match(line)
                   and f"{CI_LINE.match(line)['repo']}#{int(CI_LINE.match(line)['num'])}".lower() == key), None)
        if at is not None:
            listed = CI_LINE.match(lines[at])["list"]
            if not CI_LIST.fullmatch(listed):
                sys.exit(f"the line '{lines[at].strip()}' holds more than a list of commits, which --ci-passed would "
                         "drop when it rewrites the line. Move the rest to a line of its own, naming a commit there as "
                         "'on `<commit>`', since change 5 moves an 'at `<commit>`' to the new head. Writing nothing")
            shas = CI_SHA.findall(listed)
            if not any(same(s, old) for s in shas):
                shas.append(old)
            lines[at] = f"- CI passed on {it['repo']} PR #{it['num']} at {and_list(shas)}."
            continue
        inside = [i for i, (section, _) in enumerate(where) if section == FACTS and lines[i].strip()]
        at = inside[-1] + 1
        lines.insert(at, f"- CI passed on {it['repo']} PR #{it['num']} at `{old}`.")
        where.insert(at, (FACTS, False))


def next_brief(previous, out, specs, fix_specs=(), comments=(), reads=None, left=(), reads_file=None, ci=False):
    if reads is not None and reads_file is not None:
        sys.exit("give --reads or --reads-file, not both. Writing nothing")
    if reads is not None:
        reads = one_line("--reads", reads)
    extra = reads_lines(reads_file) if reads_file is not None else None
    left = [one_line("--left", text) for text in left]
    if os.path.exists(out):
        sys.exit(f"{out} already exists. Writing nothing, so a brief already filled is not overwritten")
    with open(previous, encoding="utf-8") as f:
        lines = f.read().split("\n")
    if left:
        # Find where --left goes before any call to GitHub, so a brief with nowhere to put it stops first.
        add_left(list(lines), left, finished=0, previous=previous)
    if ci and not any(where == (FACTS, False) for where in sections(lines)):
        sys.exit(f"{previous}: no '{FACTS}' section to add --ci-passed to. Writing nothing")

    title = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    m = TITLE.match(lines[title]) if title is not None else None
    if not m:
        sys.exit(f"{previous}: the title does not end ', round <N>', so the round is unknown")
    finished = int(m[2])
    lines[title] = f"{m[1]}{finished + 1}"

    items = [(i, ITEM.match(line)) for i, line in enumerate(lines) if ITEM.match(line)]
    if not items:
        sys.exit(f"{previous}: no item in the form brief_anchors.py prints, so no head is known")
    names = [f"{it['repo']}#{int(it['num'])}" for _, it in items]
    if len(set(n.lower() for n in names)) != len(names):
        sys.exit(f"{previous}: a pull request is listed twice")

    heads = resolve(specs, names, "HEAD")
    fixes = resolve(fix_specs, names, "FIX")
    linked = {}
    for url in comments:
        c = COMMENT.match(url)
        if not c:
            sys.exit(f"--comment {url}: not the link to a comment or review on a pull request, in the form "
                     "https://github.com/OWNER/REPO/pull/N#issuecomment-ID. Writing nothing")
        key = f"{c['repo']}#{int(c['num'])}".lower()
        if key not in (n.lower() for n in names):
            sys.exit(f"--comment {url}: the brief lists no such pull request. Writing nothing")
        if key in linked:
            sys.exit(f"--comment {url}: that pull request's comment is named twice. Writing nothing")
        linked[key] = url
    missing = [n for n in names if n.lower() not in heads]
    if missing:
        sys.exit(f"name the head for every pull request the brief lists. Missing: {', '.join(missing)}")

    for i, it in items:
        if not PRINTED.match(lines[i]):
            sys.exit(f"{previous}: line {i + 1} holds text the script did not print, such as a description written "
                     f"on {it['repo']} PR #{it['num']}'s first line, which a reprint would drop. Move that text to an "
                     f"indented paragraph under the item, then rerun. Writing nothing")

    moves, rewritten, heads_full = [], [], {}
    for i, it in items:
        old = it["head"]
        earlier = EARLIER.search(lines[i])
        rounds = [(int(r), h) for r, h in EARLIER_ITEM.findall(earlier["list"])] if earlier else []
        expected = list(range(1, finished))
        if [r for r, _ in rounds] != expected:
            have = ", ".join(str(r) for r, _ in rounds) or "none"
            sys.exit(f"{previous}: {it['repo']} PR #{it['num']} lists earlier rounds {have}, but the title says "
                     f"round {finished}, so its anchors are not all known. Fix that line's 'Earlier rounds read' "
                     f"list by hand first")
        checkout = CHECKOUT.search(lines[i])
        line, head, base = anchor(it["repo"], it["num"], checkout["checkout"] if checkout else None)
        want = heads[f"{it['repo']}#{int(it['num'])}".lower()]
        if not same(head, want):
            sys.exit(f"{it['repo']} PR #{it['num']} is at {head[:7]} on GitHub, not {want[:7]}. Push the fix "
                     f"first, or name the head GitHub shows. Writing nothing")
        fix = fixes.get(f"{it['repo']}#{int(it['num'])}".lower(), head)
        # "ahead" means the second commit descends from the first, as for the merge base above. Two commits that
        # differ never compare "identical", so each check accepts only "ahead".
        if same(head, fix):
            fix = head
        else:
            answer = status(it["repo"], fix, head)
            if answer != "ahead":
                sys.exit(f"{it['repo']} PR #{it['num']}'s head {head[:7]} is {answer} against the fix {fix[:7]}, so "
                         f"the fix is not in the head's history. Name a fixing commit the head holds. Writing nothing")
        dropped = False
        if not same(old, fix):
            answer = status(it["repo"], old, fix)
            if answer != "ahead":
                # The head drops the last head only where it neither is that head nor descends from it.
                dropped = fix == head or (not same(old, head) and status(it["repo"], old, head) != "ahead")
                if not dropped:
                    sys.exit(f"{it['repo']} PR #{it['num']}'s fix {fix[:7]} is {answer} against round {finished}'s "
                             f"head {old}, which the head still holds, so the fix names a commit from before the "
                             f"round's fixes. Name a fixing commit that comes after {old}. Writing nothing")
                print(f"{it['repo']} PR #{it['num']}: round {finished}'s head {old} is not in the head's history on "
                      f"GitHub, as after a force push such as a rebase, so `git diff {old} {fix[:7]}` holds more than "
                      f"the round's fixes. The blank names the whole change from the merge base {base[:7]} instead, "
                      f"as review-round.md's step 1 says", file=sys.stderr)
        rounds.append((finished, old))
        listed = ", ".join(f"round {r} `{h}`" for r, h in rounds)
        lines[i] = f"{it['n']}. {line} Earlier rounds read {listed}."
        moves.append((it, old, head[:7], fix[:7], checkout["checkout"] if checkout else "<checkout>"))
        heads_full[old] = head
        if dropped:
            rewritten.append((it, base[:7], head[:7]))

    if ci:
        for it, old, *_ in moves:
            ci_passed(it["repo"], old)

    diffs = "; ".join(f"`git -C {where} diff {old} {fix}` on {it['repo']} PR #{it['num']}"
                      for it, old, _, fix, where in moves)
    said = (f"This round reads round {finished}'s fixes: {diffs}, leaving out what a merge of the base "
            "brought, and any passage or function that diff touches or that states the same fact.")
    ask = ("Name those here, say so where a fix rewrote the subject and the round reads the whole change, and "
           "remove the angle brackets.")
    if rewritten:
        # A force push replaced a head the last round read, so the diff from it holds the whole rebase, and the
        # conflict edits a rebase made sit inside its commits, where no diff of the fixes shows them.
        parts = []
        for it, old, new, fix, where in moves:
            whole = next((base for done, base, _ in rewritten if done is it), None)
            if whole:
                parts.append(f"the whole change, `git -C {where} diff {whole} {new}`, on {it['repo']} PR #{it['num']}, "
                             f"because a force push replaced round {finished}'s head {old}")
            else:
                parts.append(f"round {finished}'s fixes, `git -C {where} diff {old} {fix}`, on {it['repo']} "
                             f"PR #{it['num']}, leaving out what a merge of the base brought")
        said = (f"This round reads {'; '.join(parts)}, and any passage or function a diff of fixes touches or "
                "that states the same fact.")
        ask = "Name those here, and remove the angle brackets."
    for it, *_ in moves:
        url = linked.get(f"{it['repo']}#{int(it['num'])}".lower())
        if url:
            said += f" Round {finished}'s review comment on {it['repo']} PR #{it['num']} is {url}."
    if extra is not None:
        # A file that opens with a list puts it under the paragraph. Otherwise its first line continues it.
        block = [said] + extra if LIST_LINE.match(extra[0]) else [f"{said} {extra[0]}"] + extra[1:]
    else:
        block = [f"{said} {reads}" if reads is not None else f"<{said} {ask}>"]
    start = next((i for i, line in enumerate(lines) if line.startswith(READS)), None)
    if start is not None:
        # Every line replaced from the first one that starts like a list item on is named on standard error, since
        # it may have been meant to stay.
        end, named = reads_end(lines, start)
        for line in lines[named:end]:
            if line.strip():
                print(f"replaced with the paragraph on what round {finished} read: {line.strip()}", file=sys.stderr)
        lines[start:end] = block
        reads_at = start
    else:
        at = items[-1][0] + 1
        while at < len(lines) and (not lines[at].strip() or lines[at][0] in " \t"):
            at += 1
        while at > items[-1][0] + 1 and not lines[at - 1].strip():
            at -= 1
        lines[at:at] = [""] + block
        reads_at = at + 1
    in_reads = range(reads_at, reads_at + len(block))
    if extra is not None and reads_end(lines, reads_at)[0] != in_reads.stop:
        # The next run finds this paragraph's end by the same rule, so a block it would not replace whole stops here.
        sys.exit(f"--reads-file {reads_file}: the next run would not read the paragraph on what the round reads "
                 f"as these {len(block)} lines, so it would leave part of it or take the text after it. Keep FILE "
                 f"to one paragraph and a list under it. Writing nothing")

    # The old paragraph is gone by now, so an earlier round's commit it named stops nothing.
    def archived(match):
        sha = match[1]
        for _, old, new, _, _ in moves:
            if same(sha, old):
                return f"archive {new}"
        sys.exit(f"{previous}: an archive line names {sha}, which is no pull request's round {finished} head. "
                 f"Fix it by hand first. Writing nothing")

    # The paragraph on what the round reads is the session's own text from --reads, and `## Out of scope` holds the
    # earlier rounds' findings, so no move reaches either.
    where = sections(lines)
    lines = [line if i in in_reads or where[i][0] == OUT_OF_SCOPE else ARCHIVE.sub(archived, line)
             for i, line in enumerate(lines)]

    # An "at `<commit>`" in the facts that names an old head, such as the commit the charter is read at, moves with
    # it, cut to the length it was written at. Only the facts, outside a code fence, because a commit elsewhere,
    # such as one a passage is frozen at or one an earlier round's finding names, records the past. Each moved line
    # is named on standard error, since a fact can be history too.
    def at_head(match):
        sha = match[1]
        for _, old, _, _, _ in moves:
            if same(sha, old):
                return f"at `{heads_full[old][:len(sha)]}`"
        return match[0]

    for i, (line, (section, fenced)) in enumerate(zip(lines, sections(lines))):
        if section == FACTS and not fenced and not CI_LINE.match(line):
            moved = AT.sub(at_head, line)
            if moved != line:
                lines[i] = moved
                print(f"line {i + 1} moved to the new head: {moved.strip()}", file=sys.stderr)

    # The findings --left adds are the session's own words, so the scan below names none of them, and it runs after
    # they are in so its line numbers are the written brief's.
    # The CI lines go in first, because they sit above `## Out of scope` in the template, and an insert there would
    # move the lines --left adds after the range that names them.
    if ci:
        add_ci(lines, moves)
    added = add_left(lines, left, finished, previous) if left else range(0)
    # Both additions sit under later headings in the template, but a brief may order its sections otherwise.
    reads_at = lines.index(block[0])
    in_reads = range(reads_at, reads_at + len(block))
    where = sections(lines)
    skip = ({i for i, line in enumerate(lines) if ITEM.match(line)} | set(in_reads) | set(added)
            | {i for i, line in enumerate(lines) if where[i] == (FACTS, False) and CI_LINE.match(line)})
    for n, line in enumerate(lines, 1):
        if n - 1 in skip:
            continue
        for it, old, new, _, _ in moves:
            if old != new and re.search(rf"\b{old}", line):
                print(f"line {n} still names round {finished}'s head {old} of {it['repo']} PR #{it['num']}: "
                      f"{line.strip()}", file=sys.stderr)

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "x", encoding="utf-8") as f:
        f.write("\n".join(lines))
    fill = "" if reads is not None or extra is not None else "Fill the blank that starts '<This round reads', and "
    print(f"wrote round {finished + 1}'s brief to {out}. {fill}{'a' if fill else 'A'}dd the owner's rulings since "
          f"round {finished} to the facts, and re-read '{OUT_OF_SCOPE}'", file=sys.stderr)


def main(argv):
    if not argv:
        sys.exit(__doc__)
    if argv[0] != "--next":
        print_anchors(argv)
        return
    usage = ("usage: brief_anchors.py --next PREVIOUS_BRIEF --out NEW_BRIEF [--fix OWNER/REPO#N=FIX ...] "
             "[--comment URL ...] [--reads TEXT | --reads-file FILE] [--left TEXT ...] [--ci-passed] OWNER/REPO#N=HEAD "
             "[...], or --next PREVIOUS_BRIEF --out NEW_BRIEF [--fix FIX] [--comment URL] [--reads TEXT | --reads-file "
             "FILE] [--left TEXT ...] [--ci-passed] HEAD")
    if len(argv) < 5 or argv[2] != "--out":
        sys.exit(usage)
    specs, rest = [], argv[4:]
    given = {"--fix": [], "--comment": [], "--reads": [], "--reads-file": [], "--left": []}
    ci = 0
    while rest:
        if rest[0] == "--ci-passed":
            ci += 1
            rest = rest[1:]
        elif rest[0] in given:
            if len(rest) < 2:
                sys.exit(usage)
            given[rest[0]].append(rest[1])
            rest = rest[2:]
        else:
            specs.append(rest.pop(0))
    if not specs:
        sys.exit(usage)
    if len(given["--reads"]) > 1:
        sys.exit("--reads is given once, for the whole paragraph. Writing nothing")
    if len(given["--reads-file"]) > 1 or ci > 1:
        sys.exit("--reads-file and --ci-passed are each given once. Writing nothing")
    reads = given["--reads"][0] if given["--reads"] else None
    reads_file = given["--reads-file"][0] if given["--reads-file"] else None
    next_brief(argv[1], argv[3], specs, given["--fix"], given["--comment"], reads, given["--left"], reads_file,
               bool(ci))


if __name__ == "__main__":
    main(sys.argv[1:])
