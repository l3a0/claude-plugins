#!/usr/bin/env python3
"""Close one review round on one pull request: wait for CI, read the plugin scanner's score, post, write the next brief.

Usage:
    close_round.py OWNER/REPO#N=HEAD=ANCHOR=COMMENT --round R --brief BRIEF --scratch DIR
        (--cost OWNER/REPO#ISSUE=FILE | --no-cost) (--revision FILE | --no-revision)
        (--next-brief NEW_BRIEF [--fix SHA] [--reads TEXT | --reads-file FILE] [--left TEXT ...] [--ci-passed]
         | --no-next-brief)
        [--expect COUNT] [--no-scanner] [--timeout SECS] [--poll SECS] [--dry-run]

HEAD is the pushed commit the round's comment names, ANCHOR the commit the
round read, COMMENT the file with the round's `## Review` comment, and BRIEF
the brief the round ran on. The script takes four steps in order and stops at
the first that fails.

1. CI. It waits until every check run on HEAD has finished and two reads in a
   row agree. It stops when one did not pass, or when one that ran on ANCHOR
   did not run on HEAD, naming the first five and counting the rest. A skipped
   check did not run. A check can register late, so it gives a short list up to
   five minutes to grow. --expect compares the count alone, for a change that
   removes a check on purpose or an ANCHOR no check ran on. It is needed where
   HEAD is ANCHOR, because a commit's own count shows nothing missing.
2. The scanner. Where HEAD has a passed check named `scan`, it reads the plugin
   scanner's score and its count of findings at each severity from that job's
   log, and stops when the log holds no score from 0 to 100. The reviewed
   branch can change what that job prints.
3. The posts. It writes the results of steps 1 and 2 over the one `{{ci}}` in
   COMMENT, then runs `review_post.py comment`, `cost` and `revision`. It runs
   all three with --dry-run first, and the next step on a throwaway copy, so a
   file one of them refuses stops the run before anything posts.
4. The next brief. It runs `brief_anchors.py --next` with the link to the
   comment step 3 posted, and passes --fix to --ci-passed on as given.

Before the wait it checks what needs no CI: that each file exists, that BRIEF
is round R's and anchors at ANCHOR, that HEAD is the pull request's head, and
that COMMENT names HEAD and holds `{{ci}}` once. A step the round does not need
is named with its --no- option, so a forgotten file stops the run rather than
skipping a step.

A rerun of the same command posts only what is missing. A comment, a cost or a
revision line GitHub already shows is not sent, and a NEW_BRIEF already written
for this round and HEAD stays as it is. `review_post.py` writes a mark in DIR
just before it sends each of the three. Where a mark stands and GitHub does not
show that text, the earlier post may have landed unseen, or the text was edited
since, so the run stops, names the mark and posts nothing. The price is that a
post that never landed takes a person's look and a deleted file before a rerun
sends it. Nothing here can see that an earlier run, or a `review_post.py` or
`gh` it left behind, is still sending, and a mark deleted then lets the post
land twice, so the look covers that too. A rerun with another DIR sees no mark.
The filled comment is kept in DIR, and once its mark stands a rerun uses that
text, even where another check has since registered.

--dry-run reads GitHub and the files, posts nothing, and writes nothing that
outlives the run. It reads CI once rather than waiting, so it can check the
files while CI runs.

--timeout bounds the wait for CI. Each read of GitHub ends after two minutes
without an answer, and a post that hangs does not end.

It reads check runs only, not the older commit statuses. It takes one pull
request, so a round over companions uses the separate commands.
"""

import argparse
import collections
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brief_anchors  # noqa: E402
import review_post  # noqa: E402

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

TOKEN = "{{ci}}"
LATE = 300  # seconds a finished but short list of checks may still grow
MISSES = 3  # failed reads of CI in a row that end the wait
COLOUR = re.compile(r"\x1b\[[0-9;]*m")
SCAN = "scan"  # the plugin scanner's check
# The log belongs to the reviewed branch, so only numbers in the scanner's own form reach the public comment.
SCORE = re.compile(r"Final Score: (100|[0-9]{1,2}(?:\.[0-9]{1,2})?)/100(?![0-9])")
SEVERITY = r"(?:critical|high|medium|low|info):[0-9]{1,6}"
FINDINGS = re.compile(rf"Findings: ({SEVERITY}(?:, {SEVERITY}){{0,4}})[ \t\r]*$", re.MULTILINE)
LINK = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/(?:pull|issues)/\d+#issuecomment-\d+")


def tool(script, *args):
    """Run one of the skill's scripts and return its exit code and what it printed."""
    done = subprocess.run((sys.executable, os.path.join(HERE, script), *args), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, encoding="utf-8", errors="backslashreplace",
                          env=dict(os.environ, PYTHONIOENCODING="utf-8:backslashreplace"))
    return done.returncode, done.stdout.strip()


def same_pull(repo, num, other_repo, other_num):
    return repo.lower() == other_repo.lower() and int(num) == int(other_num)


def read_brief(path):
    """Return the round a brief's title names and the pull requests its items list."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    title = next((m for line in lines if line.startswith("# ") for m in [brief_anchors.TITLE.match(line)]), None)
    return int(title[2]) if title else None, [m for line in lines if (m := brief_anchors.ITEM.match(line))]


def check_brief(path, round_no, m, commit, what):
    """Stop unless the brief is this round's and anchors its one pull request at the commit."""
    found, items = read_brief(path)
    if found != round_no:
        sys.exit(f"posting nothing, because {path} is the brief of round {found}, not {round_no}")
    if len(items) != 1:
        sys.exit(f"posting nothing, because {path} lists {len(items)} pull requests, and this script closes a round on "
                 "one. Run review_post.py and brief_anchors.py for the others, as review-round.md says")
    it = items[0]
    if not same_pull(it["repo"], it["num"], m["repo"], m["num"]) or not review_post.same_commit(it["head"], commit):
        sys.exit(f"posting nothing, because {path} anchors {it['repo']}#{it['num']} at {it['head'][:7]}, not "
                 f"{m['repo']}#{m['num']} at {what} {commit[:7]}")


def ran(rows):
    return [r for r in rows if r[2] != "skipped"]


def gone(anchor_rows, rows):
    """Return the names of the checks that ran on the anchor and not on the head, once for each run missing."""
    missing = collections.Counter(r[0] for r in ran(anchor_rows)) - collections.Counter(r[0] for r in ran(rows))
    return sorted(missing.elements())


def quoted(names):
    """Quote the names, cut long ones and count those past the fifth, because the reviewed branch chooses them."""
    more = f" and {len(names) - 5} more" if len(names) > 5 else ""
    return ", ".join(repr(name[:60]) for name in names[:5]) + more


def wait_for_ci(repo, head, enough, timeout, poll):
    """Return the check runs on head once two reads in a row agree that all have finished, or stop at the timeout."""
    start = time.monotonic()
    before, settled_at, misses = None, None, 0
    while True:
        try:
            rows, misses = sorted(brief_anchors.check_runs(repo, head)), 0
        except SystemExit as failed:
            rows, misses = None, misses + 1
            if misses == MISSES:
                sys.exit(f"posting nothing, because CI could not be read {MISSES} times in a row: {failed}")
        now = time.monotonic()
        over = now - start >= timeout
        if rows and all(r[1] == "completed" for r in rows):
            settled_at = now if settled_at is None else settled_at
            failed = any(r[2] not in brief_anchors.PASSED for r in rows)
            if rows == before and (failed or enough(rows) or now - settled_at >= LATE or over):
                return rows
        elif rows is not None:
            settled_at = None
        if over:
            pending = [r[0] for r in rows or [] if r[1] != "completed"]
            sys.exit(f"posting nothing, because CI on {head[:7]} had not settled after {timeout:g} s: "
                     + (f"{quoted(pending)} had not finished" if pending else "no settled list of checks was read twice"))
        before = rows
        time.sleep(poll)


def judge_ci(head, rows, anchor, anchor_rows, expect):
    """Stop where a check did not pass or did not run, and return the sentence for the comment."""
    bad = [[r[0], r[2] or "gave no conclusion"] for r in rows if r[2] not in brief_anchors.PASSED]
    if bad:
        sys.exit(f"posting nothing, because not every check on {head[:7]} passed: {brief_anchors.named(bad)}. "
                 "Read each log and fix the cause, as review-round.md's step 5 says. This round posts with review_post.py, and its "
                 "comment names the check and the cause. Where a line above names a mark, do what it says first")
    count, missing = len(ran(rows)), gone(anchor_rows, rows)
    if (count < expect) if expect else missing:
        sys.exit(f"posting nothing, because {count} checks ran on {head[:7]}"
                 + (f" and {expect} were expected" if expect else "")
                 + (f". These ran on {anchor[:7]} and not here: {quoted(missing)}" if missing else "")
                 + ". A branch that conflicts with its base gets no pull_request run. Where the change removes a check on "
                 "purpose, pass --expect")
    skipped, neutral = len(rows) - count, sum(r[2] == "neutral" for r in rows)
    said = f"CI on `{head}`: every check that ran passed, {count} in all"
    said += f", {neutral} of them as neutral" if neutral else ""
    said += f", and {skipped} {'was' if skipped == 1 else 'were'} skipped" if skipped else ""
    return said + (f". Of the {len(ran(anchor_rows))} that ran on the anchor `{anchor[:7]}`, {len(missing)} did not run "
                   "here." if missing and not review_post.same_commit(head, anchor) else ".")


def scanner(repo, head):
    """Return the sentence on the plugin scanner's score, or None where no such check passed on the head."""
    ids = brief_anchors.run(
        "gh", "api", f"repos/{repo}/commits/{head}/check-runs?check_name={SCAN}",
        "--jq", '.check_runs[] | select(.app.slug == "github-actions" and .conclusion == "success") | .id').split()
    if not ids:
        return None
    scores = []
    for job in ids:
        log = COLOUR.sub("", brief_anchors.run("gh", "run", "view", "-R", repo, "--job", job, "--log"))
        score, findings = SCORE.findall(log), FINDINGS.findall(log)
        if not score:
            sys.exit(f"posting nothing, because the log of job {job}, the check {SCAN!r} on {head[:7]}, holds no "
                     "'Final Score' from 0 to 100. Pass --no-scanner where that check is something else")
        scores.append(f"{score[-1]} out of 100" + (f" (findings {findings[-1]})" if findings else ""))
    return f"The plugin scanner gave {' and '.join(sorted(set(scores)))}."


def mark_path(folder, m, round_no, step, issue=""):
    """Name the mark of one post, the same for each way of writing the pull request and the issue."""
    pull, *more = [f"{t['repo'].lower().replace('/', '-')}-{int(t['num'])}" for t in (m, review_post.SPEC.match(issue)) if t]
    return os.path.join(folder, f"sent-{pull}-r{round_no}-{m['anchor'][:7]}-{'-'.join([step, *more])}.txt")


def stop(step, out, left):
    sys.exit(f"{out}\nstopped at the {step}, so these did not run or were not checked: {', '.join(left) or 'nothing else'}. Do what the "
             "message above says first. A rerun of this command skips what GitHub already shows")


def parse():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", metavar="OWNER/REPO#N=HEAD=ANCHOR=COMMENT")
    parser.add_argument("--round", type=review_post.round_number, required=True)
    parser.add_argument("--brief", required=True)
    parser.add_argument("--scratch", required=True)
    cost = parser.add_mutually_exclusive_group(required=True)
    cost.add_argument("--cost", metavar="OWNER/REPO#ISSUE=FILE")
    cost.add_argument("--no-cost", action="store_true")
    revision = parser.add_mutually_exclusive_group(required=True)
    revision.add_argument("--revision", metavar="FILE")
    revision.add_argument("--no-revision", action="store_true")
    after = parser.add_mutually_exclusive_group(required=True)
    after.add_argument("--next-brief", metavar="NEW_BRIEF")
    after.add_argument("--no-next-brief", action="store_true")
    parser.add_argument("--fix")
    parser.add_argument("--reads")
    parser.add_argument("--reads-file")
    parser.add_argument("--left", action="append", default=[])
    parser.add_argument("--ci-passed", action="store_true")
    parser.add_argument("--expect", type=int)
    parser.add_argument("--no-scanner", action="store_true")
    parser.add_argument("--timeout", type=float, default=3600.0)
    parser.add_argument("--poll", type=float, default=20.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.no_next_brief and (args.fix or args.reads or args.reads_file or args.left or args.ci_passed):
        parser.error("--fix, --reads, --reads-file, --left and --ci-passed write the next brief, so they need --next-brief")
    if args.expect is not None and args.expect < 1:
        parser.error("--expect needs at least 1. A repository with no checks takes the separate commands, as review-round.md says")
    return args


def close(args, work):
    """Run the four steps. work is the folder for files, which a dry run throws away."""
    m = review_post.TARGET.match(args.target)
    if not m:
        sys.exit(f"not OWNER/REPO#N=HEAD=ANCHOR=COMMENT: {args.target}")
    repo, num, anchor = m["repo"], m["num"], m["anchor"]
    issue, _, cost_file = (args.cost or "").partition("=")
    for path in (m["file"], args.brief, cost_file, args.revision, args.reads_file):
        if path and not os.path.isfile(path):
            sys.exit(f"posting nothing, because there is no file at {path!r}")
    if args.cost and not cost_file:
        sys.exit(f"not OWNER/REPO#ISSUE=FILE: {args.cost}")
    with open(m["file"], encoding="utf-8") as f:
        text = f.read()
    if text.count(TOKEN) != 1:
        sys.exit(f"posting nothing, because {m['file']} holds {TOKEN} {text.count(TOKEN)} times, and CI's result goes "
                 "where it stands once, such as under ### Checks. A finding about it names it in words")
    if m["head"][:7] not in text:  # the filled comment always would, since CI's result names the head
        sys.exit(f"posting nothing, because {m['file']} does not name the head {m['head'][:7]}")
    if args.next_brief and review_post.first_line(text) == review_post.FINAL:
        sys.exit(f"posting nothing, because {m['file']} closes the review, so no brief follows. Pass --no-next-brief")
    check_brief(args.brief, args.round, m, anchor, "the anchor")
    written = args.next_brief and os.path.exists(args.next_brief)
    if written:
        check_brief(args.next_brief, args.round + 1, m, m["head"], "the head")
    closing = review_post.first_line(text) == review_post.FINAL
    marks = {"comment": mark_path(args.scratch, m, args.round, f"closing-{m['head'][:7]}" if closing else "comment")}
    if args.cost:
        marks["cost"] = mark_path(args.scratch, m, args.round, "cost", issue)
    if args.revision:
        marks["revision"] = mark_path(args.scratch, m, args.round, "revision")
    for step, mark in marks.items():
        if os.path.exists(mark):
            print(f"an earlier run may have sent the {step}, or be sending it still, by the mark {mark}. Post it by hand "
                  "only once no earlier run, nor a `review_post.py` or `gh` it started, is still running, and no version of the "
                  "text has shown some minutes after that")
    head, why = review_post.head_check(repo, num, m["head"])
    if why:
        sys.exit(f"posting nothing, because {why}")

    # Step 1, CI, and step 2, the scanner.
    if args.expect is None and review_post.same_commit(head, anchor):
        sys.exit(f"posting nothing, because the head is the anchor {anchor[:7]}, so no other commit's checks say how many "
                 "should run. Pass --expect with the count that ran on the last head before it, or on another recent pull "
                 "request's head where this is the first")
    anchor_rows = brief_anchors.check_runs(repo, anchor)
    if args.expect is None and not ran(anchor_rows):
        sys.exit(f"posting nothing, because GitHub shows no check that ran on the anchor {anchor[:7]}, so nothing says how "
                 "many to wait for. Pass --expect with the count that ran on the last commit whose checks all finished")

    def enough(rows):
        return len(ran(rows)) >= args.expect if args.expect else not gone(anchor_rows, rows)
    rows = (brief_anchors.check_runs(repo, head) if args.dry_run
            else wait_for_ci(repo, head, enough, args.timeout, args.poll))
    pending = [r[0] for r in rows if r[1] != "completed"]
    if args.dry_run and (pending or not rows):
        said = f"CI on `{head}` has not settled."
        print(f"{said} A real run would wait for {quoted(pending) or 'the first check'}")
    else:
        said = judge_ci(head, rows, anchor, anchor_rows, args.expect)
        score = None if args.no_scanner else scanner(repo, head)
        if not args.no_scanner and not score:
            print(f"{repo} has no passed check named {SCAN!r} on {head[:7]}, so no scanner score was read")
        said += f" {score}" if score else ""
        print(said)

    # Step 3, the posts. Once a comment was sent, a rerun takes the text that was sent, whatever CI shows since.
    key = hashlib.sha256("\0".join([text, head]).encode()).hexdigest()
    filled = os.path.join(args.scratch, f"comment-{repo.replace('/', '-')}-{num}-r{args.round}-{key[:12]}.md")
    if not (os.path.exists(filled) and os.path.exists(marks["comment"])):
        filled = os.path.join(work, os.path.basename(filled))
        part = f"{filled}.{os.getpid()}"  # moved into place whole, since another run may be reading the file
        with open(part, "w", encoding="utf-8") as f:
            f.write(text.replace(TOKEN, said))
        os.replace(part, filled)
    target = f"{repo}#{num}={m['head']}={anchor}={filled}"
    steps = [("comment", ["comment", "--round", str(args.round), target, "--mark", marks["comment"]])]
    if args.cost:
        steps.append(("cost", ["cost", "--round", str(args.round), issue, "--pull", f"{repo}#{num}", "--anchor", anchor,
                               "--file", cost_file, "--mark", marks["cost"]]))
    if args.revision:
        steps.append(("revision", ["revision", f"{repo}#{num}", "--scratch", work, "--file", args.revision,
                                   "--mark", marks["revision"]]))
    brief = ["--next", args.brief, "--out", args.next_brief]
    for option, values in (("--fix", [args.fix]), ("--reads", [args.reads]), ("--reads-file", [args.reads_file]),
                           ("--left", args.left)):
        brief += [part for value in values if value is not None for part in (option, value)]
    brief += (["--ci-passed"] if args.ci_passed else []) + [m["head"]]
    names = [step for step, _ in steps] + (["next brief"] if args.next_brief else [])

    link, shown = None, {"next brief"} if written else set()

    def left(steps):
        return [step for step in steps if step not in shown]
    for step, argv in steps:
        code, out = tool("review_post.py", *argv, "--dry-run")
        if code:
            stop(f"check of the {step} before anything posted", out, left(names))
        print(f"{step}: {out}")
        there = f"{repo}#{num}: {review_post.SECTION} already holds this text"  # at the start, since a new line prints too
        if out.startswith(there) if step == "revision" else ": would post " not in out:
            shown.add(step)  # GitHub shows it, so nothing runs that could send it again on an older read
            link = LINK.search(out) if step == "comment" else link
    if args.next_brief and not written:
        with tempfile.TemporaryDirectory() as trial:
            code, out = tool("brief_anchors.py", *brief[:3], os.path.join(trial, "brief.md"), *brief[4:])
        if code:
            stop("check of the next brief before anything posted", out, left(names))
    if args.dry_run:
        print("dry run: posted nothing and wrote no brief")
        return

    for i, (step, argv) in enumerate(steps):
        if step in shown:
            continue
        code, out = tool("review_post.py", *argv)
        if code:
            stop(step, out, left(names[i + 1:]))
        print(out)
        link = LINK.search(out) if step == "comment" else link

    # Step 4, the next brief.
    if written:
        print(f"{args.next_brief} already holds round {args.round + 1}'s brief at {head[:7]}, so it stays as it is")
    elif args.next_brief:
        if not link:
            stop("next brief", "review_post.py printed no link to the round's comment", [])
        code, out = tool("brief_anchors.py", *brief[:-1], "--comment", link[0], brief[-1])
        if code:
            stop("next brief", out, [])
        print(out)
    print(f"round {args.round} is closed on {repo}#{num}: {', '.join(names)} done")


def main():
    args = parse()
    try:
        if args.dry_run:
            with tempfile.TemporaryDirectory() as work:
                close(args, work)
        else:
            os.makedirs(args.scratch, exist_ok=True)
            close(args, args.scratch)
    except KeyboardInterrupt:
        sys.exit("interrupted, so a post under way may have landed. A rerun of this command looks before it posts")


if __name__ == "__main__":
    main()
