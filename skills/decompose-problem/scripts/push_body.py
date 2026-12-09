#!/usr/bin/env python3
"""Push a compacted issue body, read it back, and post the pass's comment only once the body is live.

Usage:
    python3 -I push_body.py N FOLDER --repo OWNER/NAME [--timeout SECONDS]

N is the issue's number and OWNER/NAME its repository. FOLDER is the issue's
folder that the skill's `## Compacting` section names. It holds three files.

1. `before.md`, the body as it was saved before the rewrite.
2. `after.md`, the new body.
3. `comment.md`, the pass's comment, when the pass has one.

One run takes five steps, and stops at the first one that fails.

1. Fetch the live body. When it matches `before.md`, go on to step 2. When it
   matches `after.md` instead, an earlier run's push has landed, so go on to
   step 4 without pushing again. When it matches neither, stop with exit 3,
   having written nothing.
2. Push `after.md` with `gh issue edit N --repo OWNER/NAME --body-file`.
3. Read the body back, whatever `gh` said about the push, and go on only when
   it matches `after.md`. A push that `gh` reports as failed but that reads
   back as `after.md` has landed. A push that `gh` reports as done but that
   does not read back has not, and the run stops with exit 4.
4. With no `comment.md`, stop with exit 0. Otherwise read the issue's
   comments, keep the newest 20 that `gh` marks with `viewerDidAuthor`, those
   written by the login `gh` writes as, and stop with exit 0 without posting
   when one of them holds the text of `comment.md`. A comment by any other
   login never counts, because anyone can comment on a public issue.
5. Post `comment.md` with `gh issue comment N --repo OWNER/NAME --body-file`,
   then read those comments again, whatever `gh` said about the post. Exit 0
   when one holds the text of `comment.md`, and 6 when none does or they
   cannot be read, because a post that got no answer, or that GitHub has not
   yet shown, may still land.

Two texts compare equal when they differ only in line endings, `\\r\\n` or
`\\r` against `\\n`, and in spaces, tabs and line breaks at their end. So a
body saved with `gh issue view N --json body -q .body`, which prints one more
newline than GitHub holds, matches the body it was saved from. Any other
difference, such as a space at the end of a line inside the body or a blank
line or an indent at its start, makes them differ.

It exits with one code per outcome, and prints one line naming the outcome on
standard output, starting with the word before the colon below.

- 0, `landed:` the new body is live, and `comment.md` is posted, was already
  among the newest 20 comments by the same login, or does not exist.
- 2, `error:` nothing was written, because an argument or a file was wrong, a
  file is a link, the first fetch of the live body could not be read, or the
  script failed before it sent any write.
- 3, `changed:` the live body matches neither `before.md` nor `after.md`, so
  nothing was written.
- 4, `not landed:` the body read back after the push does not match
  `after.md`, or could not be read, so no comment was posted.
- 5, `comment not posted:` the new body is live, and the comments could not be
  read before posting, so nothing was posted.
- 6, `unknown:` a write was sent and what it did is not known. Either the
  comment was sent and is not yet among the comments read back, or the script
  failed after it sent a write.

A rerun is safe after any exit, once a post that may still land has had time
to land. It pushes only while the live body still matches `before.md`, and
once the body matches `after.md` it only posts the comment, unless the
comment is already among the newest 20 by the same login. So after exit 6, or
a run that ended with no exit code, wait before running it again.

No body or comment text reaches a command line. Each one goes to `gh` by
file, and the script runs `gh` with an argument list and no shell. The issue
number must be a positive integer and the repository a plain OWNER/NAME, so
neither can pass for an option. A blank `after.md` or `comment.md`, and any of
the three files that is a link, stops the run with exit 2, so a run never
empties an issue's body, posts an empty comment, or sends a file the pass did
not write.

Each `gh` call runs once, with a limit of 60 seconds unless `--timeout` says
otherwise. A run that posts makes six calls, so the shell that runs it needs a
limit of at least six times the timeout.

What it does not do:

1. It does not run `compaction_diff.py`, and does not check that a run of it
   allowed the push, or that `comment.md` was written after that run. The
   skill's rules still decide both.
2. It cannot stop an edit that lands between its fetch in step 1 and its push
   in step 2, because `gh issue edit` takes no expected version. GitHub's edit
   history keeps the overwritten body.
3. It retries nothing and waits for nothing. The pass decides whether to run
   the script again, and when.
4. It reads only the newest 20 comments by the same login. A comment with the
   same text further back is posted again, and one among the newest 20 that an
   earlier pass posted with the same text stops this one from being posted.
5. It sends `after.md` and `comment.md` by path, so `gh` reads each file again
   after the script checked it. The pass writes the folder and nothing else
   does, as the skill's rules say.

It uses the standard library only, writes no file, and makes no network call
of its own. Every read and write of the issue goes through `gh`, found on
PATH.
"""

import argparse
import json
import os
import re
import subprocess
import sys

# How many of the issue's newest comments by the running login are read for the text of comment.md.
RECENT = 20
# How long one gh call may run, in seconds, unless --timeout says otherwise.
TIMEOUT = 60
REPO = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*/[A-Za-z0-9_.][A-Za-z0-9_.-]*")

LANDED, ERROR, CHANGED, NOT_LANDED, COMMENT_NOT_POSTED, UNKNOWN = 0, 2, 3, 4, 5, 6


class Run:
    """What one run has sent, so a failure inside the script knows whether a write may have landed."""
    sent = False
    timeout = TIMEOUT


def normal(text):
    """Return the text with every line ending written as `\\n` and the whitespace at its end removed."""
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip(" \t\n")


def same(one, other):
    return normal(one) == normal(other)


def note(message):
    print(f"push_body.py: {message}", file=sys.stderr)


def finish(code, line):
    print(line, flush=True)
    return code


def gh(*args):
    """Run gh with the arguments, and return its standard output, or None when it fails or gives no answer."""
    try:
        done = subprocess.run(("gh",) + args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=Run.timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        note(f"gh {args[0]} {args[1]} did not run to the end: {error}")
        return None
    if done.returncode:
        first = (done.stderr.strip().splitlines() or [""])[0]
        note(f"gh {args[0]} {args[1]} exited {done.returncode}: {first}")
        return None
    return done.stdout


def write(*args):
    """Send one write through gh. Its exit status is not returned, because a read-back decides what landed."""
    Run.sent = True
    gh(*args)


def view(number, repo, field):
    """Return one field of the issue as gh's JSON gives it, or None when it cannot be read."""
    out = gh("issue", "view", str(number), "--repo", repo, "--json", field)
    if out is None:
        return None
    try:
        value = json.loads(out)[field]
    except (ValueError, KeyError, TypeError) as error:
        note(f"gh issue view gave no {field}: {error!r}")
        return None
    return value


def live_body(number, repo):
    body = view(number, repo, "body")
    if body is None:
        return None
    if not isinstance(body, str):
        note("gh issue view gave a body that is not text")
        return None
    return body


def newest_comments(number, repo):
    """Return the text of the newest comments written by the login gh writes as, oldest first, or None when they
    cannot be read."""
    comments = view(number, repo, "comments")
    if not isinstance(comments, list):
        return None
    texts = []
    for item in comments:
        if not isinstance(item, dict):
            note("gh issue view gave a comment that is not an object")
            return None
        # gh marks each comment the login it writes as wrote. Any other comment is never this pass's comment.
        if item.get("viewerDidAuthor") is not True:
            continue
        if not isinstance(item.get("body"), str):
            note("gh issue view gave a comment that is not text")
            return None
        texts.append(item["body"])
    return texts[-RECENT:]


def read(path, required):
    """Return the file's text, None for a missing file that is not required, or False on an error."""
    if os.path.islink(path):
        note(f"{path} is a link, and only a file the pass wrote is pushed or posted")
        return False
    if not required and not os.path.lexists(path):
        return None
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        note(f"cannot read {path}: {error}")
        return False


def positive(text):
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive issue number")
    return int(text)


def repository(text):
    if not REPO.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not of the form OWNER/NAME")
    return text


def seconds(text):
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number of seconds")
    return int(text)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.exit(finish(ERROR, f"error: {message}, so nothing was written"))


def main(argv=None):
    parser = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("number", type=positive, help="the issue's number")
    parser.add_argument("folder", help="the issue's folder, holding before.md, after.md and any comment.md")
    parser.add_argument("--repo", required=True, type=repository, help="the issue's repository, as OWNER/NAME")
    parser.add_argument("--timeout", type=seconds, default=TIMEOUT, help=f"seconds one gh call may run, {TIMEOUT} by default")
    args = parser.parse_args(argv)
    number, repo, Run.timeout = args.number, args.repo, args.timeout

    folder = os.path.abspath(args.folder)
    before_path, after_path, comment_path = (os.path.join(folder, name)
                                             for name in ("before.md", "after.md", "comment.md"))
    before, after, comment = read(before_path, True), read(after_path, True), read(comment_path, False)
    if before is False or after is False or comment is False:
        return finish(ERROR, "error: a file in the issue's folder could not be read or is a link, so nothing was written")
    if not normal(after):
        return finish(ERROR, "error: after.md is blank, and a run never empties an issue's body, so nothing was written")
    if comment is not None and not normal(comment):
        return finish(ERROR, "error: comment.md is blank, so nothing was written. Remove it when the pass has no comment")

    live = live_body(number, repo)
    if live is None:
        return finish(ERROR, "error: the live body could not be read, so nothing was written")
    if same(live, before):
        if not same(live, after):
            write("issue", "edit", str(number), "--repo", repo, "--body-file", after_path)
            live = live_body(number, repo)
            if live is None:
                return finish(NOT_LANDED, "not landed: the body could not be read back after the push, so comment.md was not posted")
            if not same(live, after):
                return finish(NOT_LANDED, "not landed: the body read back after the push does not match after.md, so comment.md was not posted")
    elif not same(live, after):
        return finish(CHANGED, "changed: the live body matches neither before.md nor after.md, so nothing was written")

    if comment is None:
        return finish(LANDED, "landed: the new body is live, and there is no comment.md to post")
    recent = newest_comments(number, repo)
    if recent is None:
        return finish(COMMENT_NOT_POSTED, f"comment not posted: the new body is live, and the comments could not be read, so comment.md was not posted")
    if any(same(text, comment) for text in recent):
        return finish(LANDED, f"landed: the new body is live, and comment.md is already among the newest {RECENT} comments by this login, so it was not posted again")
    write("issue", "comment", str(number), "--repo", repo, "--body-file", comment_path)
    recent = newest_comments(number, repo)
    if recent is None:
        return finish(UNKNOWN, "unknown: the new body is live, comment.md was sent, and the comments could not be read back, so whether it landed is unknown")
    if not any(same(text, comment) for text in recent):
        return finish(UNKNOWN, f"unknown: the new body is live, comment.md was sent, and it is not among the newest {RECENT} comments by this login, so it may still land")
    return finish(LANDED, "landed: the new body is live, and comment.md is posted")


def run(argv=None):
    try:
        return main(argv)
    except Exception as error:  # Every exit carries one of the codes above, with its line.
        if Run.sent:
            return finish(UNKNOWN, f"unknown: the script failed after a write was sent: {error!r}")
        return finish(ERROR, f"error: the script failed before any write: {error!r}, so nothing was written")


if __name__ == "__main__":
    sys.exit(run())
