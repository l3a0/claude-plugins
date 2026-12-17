#!/usr/bin/env python3
"""Run sync-prune-next's scripts/worktrees.sh on real git worktrees.

A round removes a worktree whose line reads `live=[]`, so a sign of a session
that the loop misses can cost that session its checkout. Each check builds a
worktree that shows one sign and no other, and reads what the loop prints for
it. `gh` and `lsof` are stand-ins that fail unless they are called with the
arguments the script needs, and `gh` runs the script's own `--jq` filter on JSON.
One check runs the real `lsof` where it is installed. Two blocks in SKILL.md, the
branch loop and the lines that read the board's caller, run under bash, and under
zsh too where it is installed, because a Claude Code session on macOS pastes them
into zsh.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# An inherited GIT_DIR, as a git hook sets, would point every git call here at a real repository.
for name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[name]
if not shutil.which("jq"):
    sys.exit("jq is not installed, and the gh stand-in runs the script's filter with it")

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills/sync-prune-next/scripts/worktrees.sh"
SKILL = (ROOT / "skills/sync-prune-next/SKILL.md").read_text()
NOW = int(time.time())
OLD = NOW - 3 * 86400
INSIDE, OUTSIDE = NOW - 23 * 3600, NOW - 25 * 3600
failures = 0


def check(name, ok, detail=""):
    global failures
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures += 1
        if detail:
            print("     " + detail.strip().replace("\n", "\n     "))


def block(first_line):
    """The one bash fence in SKILL.md that starts with this line."""
    found = [b for b in re.findall(r"^```bash\n(.*?)^```$", SKILL, re.M | re.S) if b.startswith(first_line)]
    if len(found) != 1:
        sys.exit(f"SKILL.md holds {len(found)} bash fences starting {first_line!r}, not one")
    return found[0]


CALLER = block("cd <checkout>\n")
BRANCHES = block("{ git branch --no-column --format=").replace("<this skill>", str(SCRIPT.parent.parent))


class Repo:
    """A clone with an origin, and stand-ins for gh, lsof and the projects folder."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.repo = self.root / "repo"
        self.scratch = self.root / "scratch"
        self.projects = self.root / "claude/projects"
        self.bin = self.root / "bin"
        for folder in (self.scratch, self.projects, self.bin):
            folder.mkdir(parents=True)
        for name in ("merged-commits.txt", "merged-prs.txt"):
            (self.scratch / name).write_text("")
        self.stub("gh", 'case "$*" in\n"repo view "*) echo o/r; exit ;;\n'
                  '"pr list --repo o/r --state open --limit 1000 --json number,headRefOid,headRefName,isCrossRepository --jq "*) ;;\n'
                  '*) exit 9 ;;\nesac\nfor filter; do :; done\n'
                  'jq -r "$filter" "$STUB/open"; exit "$(cat "$STUB/gh-exit")"')
        # The script may call it from a subshell, so SELF stands for the caller and its parent.
        self.stub("lsof", '[ "$*" = "-a -d cwd -u $(id -un) -Fcn" ] || exit 9\n'
                  'grep -qx pSELF "$STUB/cwds" && printf "p%s\\n" "$PPID" "$(ps -o ppid= -p "$PPID" | tr -d " ")"\n'
                  'cat "$STUB/cwds"; exit "$(cat "$STUB/lsof-exit")"')
        self.git(self.root, "init", "-q", "--bare", "-b", "main", "origin.git")
        self.git(self.root, "init", "-q", "-b", "main", "repo")
        self.git(self.repo, "remote", "add", "origin", str(self.root / "origin.git"))
        (self.repo / "readme").write_text("tracked")
        self.git(self.repo, "add", "readme")
        self.git(self.repo, "commit", "-q", "-m", "first")
        self.git(self.repo, "push", "-q", "origin", "main")
        self.open_prs()
        self.processes()

    def stub(self, name, body):
        script = self.bin / name
        script.write_text(f"#!/bin/sh\n{body}\n")
        script.chmod(0o755)

    def git(self, cwd, *args, when=OLD):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
               "GIT_AUTHOR_DATE": f"{when} +0000", "GIT_COMMITTER_DATE": f"{when} +0000"}
        return subprocess.run(("git", *args), cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def worktree(self, name, commit=False, folder=None):
        """A worktree whose every time is three days old, on a branch of its own."""
        tree = self.root / "trees" / (folder or name)
        self.git(self.repo, "worktree", "add", "-q", "-b", name, str(tree), "main")
        if commit:
            self.git(tree, "commit", "-q", "--allow-empty", "-m", name)
        self.age(tree)
        return tree

    def gitdir(self, tree):
        return Path(self.git(tree, "rev-parse", "--absolute-git-dir"))

    def age(self, tree):
        os.utime(self.gitdir(tree) / "HEAD", (OLD, OLD))

    def open_prs(self, *rows, code=0):
        """Each row is a head commit, a branch and a number, then True for a fork."""
        (self.root / "open").write_text(json.dumps([
            {"headRefOid": row[0], "headRefName": row[1], "number": row[2], "isCrossRepository": len(row) > 3} for row in rows]))
        (self.root / "gh-exit").write_text(str(code))

    def processes(self, *rows, me="SELF", code=0):
        """What lsof prints with -Fcn. The first row stands for the script's own process."""
        rows = (("bash", self.repo), *rows)
        (self.root / "cwds").write_text("".join(
            f"p{i or me}\nc{name}\nfcwd\nn{cwd}\n" for i, (name, cwd) in enumerate(rows)))
        (self.root / "lsof-exit").write_text(str(code))

    def transcript(self, tree, when, inner="a.jsonl"):
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(tree))
        path = self.projects / slug / inner
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        os.utime(path, (when, when))

    def run(self, *args, **extra):
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "STUB": str(self.root),
               "CLAUDE_CONFIG_DIR": str(self.root / "claude"), "GIT_CONFIG_GLOBAL": os.devnull, "HOURS": None, **extra}
        env = {key: value for key, value in env.items() if value is not None}
        return subprocess.run(args, cwd=self.repo, env=env, capture_output=True, text=True)

    def live(self, tree, **extra):
        done = self.run("bash", str(SCRIPT), str(self.scratch), **extra)
        found = re.findall(rf"^{re.escape(str(tree))} .* live=\[(.*?)\] safe=", done.stdout, re.M)
        return found[0] if len(found) == 1 else f"no single line for {tree}\n{done.stdout}{done.stderr}"


def expect(name, want, build, **extra):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        got = repo.live(build(repo), **extra)
        check(name, got == want, f"wanted {want!r}, got {got!r}")


def pull_requests():
    def by_head(repo):
        tree = repo.worktree("local-name", commit=True)
        head = repo.git(tree, "rev-parse", "HEAD")
        repo.open_prs(("0" * 40, "local-name", 4), (head, "pushed-name", 7), ("1" * 40, "local-name", 5))
        return tree
    expect("HEAD is an open pull request's head, which wins over a name", "open-pr/7", by_head)

    def by_branch(repo):
        tree = repo.worktree("feat")
        repo.open_prs(("0" * 40, "feat", 8))
        return tree
    expect("the branch is an open pull request's, at another commit", "open-pr/8", by_branch)

    def by_upstream(repo):
        tree = repo.worktree("local", commit=True)
        repo.git(tree, "push", "-q", "-u", "origin", "local:renamed")
        repo.open_prs(("0" * 40, "renamed", 9))
        return tree
    expect("the branch tracks an open pull request's branch", "open-pr/9", by_upstream)

    def elsewhere(repo):
        tree = repo.worktree("feat")
        repo.open_prs(("0" * 40, "feat-2", 8), ("0" * 40, "feat", 9, True))
        return tree
    expect("another branch's pull request, or a fork's branch of one name, is no sign", "", elsewhere)

    def failed(repo):
        tree = repo.worktree("feat")
        repo.open_prs(code=1)
        return tree
    expect("a failed list of pull requests clears nothing", "unchecked", failed)


def moves():
    def pushed(when):
        def build(repo):
            tree = repo.worktree("feat", commit=True)
            repo.git(tree, "push", "-q", "origin", "feat:renamed", when=when)
            return tree
        return build
    expect("an old commit pushed 23 hours ago", "pushed", pushed(INSIDE))
    expect("a push 25 hours ago is no sign", "", pushed(OUTSIDE))

    def log_is(text):
        def build(repo):
            tree = pushed(NOW)(repo)
            log = repo.repo / ".git/logs/refs/remotes/origin/renamed"
            log.unlink() if text is None else log.write_text(text)
            return tree
        return build
    expect("a branch with no log, as git clone leaves it, is no sign", "", log_is(None))
    expect("a branch whose log has expired to nothing is no sign", "", log_is(""))
    expect("a branch whose log gives no time clears nothing", "unchecked", log_is("junk\n"))

    def sealed(repo):
        tree = pushed(NOW)(repo)
        (repo.repo / ".git/logs/refs/remotes/origin").chmod(0)
        return tree
    if os.geteuid():
        expect("a log in a folder that cannot be opened clears nothing", "unchecked", sealed)

    def logs_are(value):
        def build(repo):
            repo.git(repo.repo, "config", "core.logAllRefUpdates", value)
            return repo.worktree("feat")
        return build
    expect("a repository that logs every ref prints nothing more", "", logs_are("always"))

    def junk_head(repo):
        tree = repo.worktree("feat")
        repo.git(tree, "checkout", "-q", "--detach")
        (repo.gitdir(tree) / "logs/HEAD").write_text("junk\n")
        repo.age(tree)
        return tree
    expect("a log of HEAD that gives no time clears nothing", "unchecked", junk_head)
    expect("a repository with git's logs off clears nothing", "unchecked", logs_are("off"))

    def behind(repo):
        tree = repo.worktree("behind", commit=True)
        repo.git(repo.repo, "branch", "ahead", "behind")
        ahead = repo.worktree("tip", commit=True)
        repo.git(ahead, "reset", "-q", "--hard", "ahead")
        repo.git(ahead, "commit", "-q", "--allow-empty", "-m", "more")
        repo.git(ahead, "push", "-q", "origin", "tip", when=NOW)
        return tree
    expect("a push of a later commit is no sign", "", behind)

    def not_a_branch(repo):
        tree = repo.worktree("feat", commit=True)
        for ref in ("refs/remotes/origin/main", "refs/remotes/pr/7"):
            repo.git(repo.repo, "update-ref", "--create-reflog", ref, "feat", when=NOW)
        repo.git(repo.repo, "symbolic-ref", "-m", "set", "refs/remotes/origin/HEAD", "refs/remotes/origin/main", when=NOW)
        return tree
    expect("main, origin/HEAD or a ref outside origin at the commit is no sign", "", not_a_branch)

    def committed(when):
        def build(repo):
            tree = repo.worktree("feat")
            repo.git(tree, "commit", "-q", "--allow-empty", "-m", "now", when=when)
            return tree
        return build
    expect("a commit made 23 hours ago", "head-moved", committed(INSIDE))
    expect("a commit made 25 hours ago is no sign", "", committed(OUTSIDE))
    expect("a commit made 25 hours ago, when HOURS asks for 26", "head-moved", committed(OUTSIDE), HOURS="26")

    def made(when):
        def build(repo):
            tree = repo.worktree("feat")
            shutil.rmtree(repo.gitdir(tree) / "logs")
            os.utime(repo.gitdir(tree) / "HEAD", (when, when))
            return tree
        return build
    expect("a worktree made 23 hours ago with no log of HEAD", "head-moved", made(INSIDE))
    expect("a worktree made 25 hours ago is no sign", "", made(OUTSIDE))
    expect("a worktree made 25 hours ago, when HOURS asks for 26", "head-moved", made(OUTSIDE), HOURS="26")

    def rewritten(repo):
        tree = repo.worktree("feat")
        for name in ("logs/HEAD", "index"):
            os.utime(repo.gitdir(tree) / name, (NOW, NOW))
        return tree
    expect("git gc rewriting the log, or git status the index, is no sign", "", rewritten)


def transcripts():
    def wrote(when, inner="a.jsonl"):
        def build(repo):
            tree = repo.worktree("feat.x_1")
            repo.transcript(tree, when, inner)
            return tree
        return build
    expect("a transcript written 23 hours ago", "transcript", wrote(INSIDE))
    expect("a transcript written 25 hours ago is no sign", "", wrote(OUTSIDE))
    expect("a transcript written 25 hours ago, when HOURS asks for 26", "transcript", wrote(OUTSIDE), HOURS="26")
    expect("a sub-agent's transcript", "transcript", wrote(NOW, "a/subagents/agent-b.jsonl"))
    expect("a file that is no transcript is no sign", "", wrote(NOW, "a.txt"))

    def linked(repo):
        tree = wrote(NOW)(repo)
        folder = next(repo.projects.iterdir())
        folder.rename(repo.root / "moved")
        folder.symlink_to(repo.root / "moved")
        return tree
    expect("a transcript folder that is a link", "transcript", linked)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        tree = wrote(NOW)(repo)
        (repo.root / "claude").rename(repo.root / ".claude")
        got = repo.live(tree, CLAUDE_CONFIG_DIR=None, HOME=str(repo.root))
        check("transcripts are read under HOME when CLAUDE_CONFIG_DIR is not set", got == "transcript", got)

    def missing(repo):
        repo.projects.rmdir()
        return repo.worktree("feat")
    expect("a missing transcripts folder clears nothing", "unchecked", missing)

    def unreadable(repo):
        tree = wrote(NOW)(repo)
        next(repo.projects.iterdir()).chmod(0)
        return tree
    if os.geteuid():
        expect("an unreadable transcript folder clears nothing", "unchecked", unreadable)

        def sealed(repo):
            tree = wrote(NOW)(repo)
            repo.projects.chmod(0)
            return tree
        expect("an unreadable folder of transcript folders clears nothing", "unchecked", sealed)


def processes():
    def process(inner=""):
        def build(repo):
            tree = repo.worktree("feat")
            repo.processes(("claude", f"{tree}{inner}"), ("my helper", f"{tree}"), ("claude", f"{tree}"))
            return tree
        return build
    expect("processes in the worktree, each name once", "process:claude,my-helper", process())
    expect("a process in a folder inside it", "process:claude,my-helper", process("/src"))

    def neighbour(repo):
        tree = repo.worktree("feat")
        repo.transcript(Path(f"{tree}-2"), NOW)
        repo.processes(("claude", f"{tree}-2"))
        return tree
    expect("signs in a folder whose name starts the same are not this one's", "", neighbour)

    def listed(**how):
        def build(repo):
            repo.processes(**how)
            return repo.worktree("feat")
        return build
    expect("a list without the script's own process clears nothing, even with another in its folder", "unchecked", listed(me="1"))
    expect("an lsof that fails after a full list clears nothing", "unchecked", listed(code=1))

    for name in ("caf\u00e9", "back\\slash"):
        expect(f"the path {ascii(name)} clears nothing", "unchecked", lambda repo: repo.worktree("feat", folder=name))

    def long(repo):
        return repo.worktree("feat", folder="x" * (201 - len(str(repo.root / "trees")) - 1))
    expect("a path over 200 characters clears nothing", "unchecked", long)

    def outer(repo):
        tree = repo.worktree("feat")
        repo.git(repo.repo, "worktree", "add", "-q", "-b", "in", str(tree / "in"), "main")
        repo.worktree("feat-2")
        return tree
    expect("a worktree that holds another one", "holds-worktree", outer)

    def broken_name(repo):
        tree = repo.worktree("feat")
        repo.git(repo.repo, "worktree", "add", "-q", "-b", "in", str(tree / "a\nb"), "main")
        return tree
    expect("a worktree that holds one with a line break in its path", "holds-worktree", broken_name)

    def emptied(repo):
        tree = outer(repo)
        shutil.rmtree(tree / "in")
        return tree
    expect("a worktree that held one whose folder is gone", "", emptied)

    if shutil.which("lsof"):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(tmp)
            tree = repo.worktree("feat")
            (repo.bin / "lsof").unlink()
            sleeper = subprocess.Popen(["sleep", "60"], cwd=tree)
            try:
                got = repo.live(tree)
            finally:
                sleeper.kill()
                sleeper.wait()
            check("the real lsof shows a process in the worktree", got == "process:sleep", got)
    else:
        print("skip the real lsof: not installed")


def whole():
    expect("a worktree idle for three days shows nothing", "", lambda repo: repo.worktree("quiet"))

    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        busy, quiet = repo.worktree("busy"), repo.worktree("quiet")
        repo.git(busy, "commit", "-q", "--allow-empty", "-m", "now", when=NOW)
        repo.git(busy, "push", "-q", "origin", "busy", when=NOW)
        repo.open_prs((repo.git(busy, "rev-parse", "HEAD"), "busy", 9))
        repo.transcript(busy, NOW)
        repo.processes(("claude", str(busy)))
        got = repo.live(busy)
        check("every sign prints, in order", got == "open-pr/9 pushed head-moved transcript process:claude", got)
        got = repo.live(quiet, GIT_DIR=str(repo.repo / ".git"))
        check("an exported GIT_DIR changes nothing, and each worktree has its line", got == "", got)

    def clears(name, want, shows, build, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(tmp)
            tree = build(repo)
            done = repo.run("bash", str(SCRIPT), str(repo.scratch), str(tree), **extra)
            out = done.stdout + done.stderr
            check(f"with a path, {name}", (done.returncode == 0) == want and shows in out and out.count("live=[") <= 1,
                  f"exit {done.returncode}, wanted {shows!r}\n{out}")

    def edited(repo):
        tree = repo.worktree("feat")
        (tree / "new.txt").write_text("x")
        return tree

    def hidden(repo):
        repo.git(repo.repo, "config", "status.showUntrackedFiles", "no")
        return edited(repo)

    def ignored(repo):
        repo.git(repo.repo, "config", "status.showUntrackedFiles", "no")
        (repo.repo / ".git/info/exclude").write_text("new.txt\n")
        return edited(repo)

    def marked(flag, name="cfg"):
        def build(repo):
            (repo.repo / name).write_text("one")
            repo.git(repo.repo, "add", name)
            repo.git(repo.repo, "commit", "-q", "-m", "cfg")
            repo.git(repo.repo, "push", "-q", "origin", "main")
            tree = repo.worktree("feat")
            repo.git(tree, "update-index", flag, name)
            (tree / name).write_text("two")
            return tree
        return build

    def paused(repo):
        tree = repo.worktree("feat", commit=True)
        repo.git(tree, "push", "-q", "origin", "feat")
        (tree / "readme").write_text("edited")
        repo.git(tree, "-c", "sequence.editor=echo break >", "rebase", "-q", "-i", "--autostash", "main")
        repo.git(tree, "checkout", "-q", "--detach", "feat")
        repo.age(tree)
        return tree

    def marker(name):
        def build(repo):
            tree = repo.worktree("feat")
            (repo.gitdir(tree) / name).write_text("")
            return tree
        return build

    def namesake(repo):
        tree = repo.worktree("feat", commit=True)
        repo.git(repo.repo, "update-ref", "refs/heads/origin/main", "feat")
        return tree

    def stubbed(name, body):
        def build(repo):
            repo.stub(name, f'{body}\nexec {shutil.which(name)} "$@"')
            return repo.worktree("feat")
        return build

    def relinked(repo):
        tree = marked("--skip-worktree")(repo)
        (tree / "cfg").unlink()
        (tree / "cfg").symlink_to("nowhere")
        return tree

    def sparse(repo):
        tree = marked("--skip-worktree")(repo)
        (tree / "cfg").unlink()
        return tree

    def closed(repo):
        tree = repo.worktree("feat")
        (tree / "shut").mkdir(mode=0)
        return tree

    def corrupt(repo):
        tree = repo.worktree("feat")
        (repo.gitdir(tree) / "index").write_text("junk")
        return tree

    def held(ref, *listed):
        def build(repo):
            tree = repo.worktree("feat", commit=True)
            if ref:
                repo.git(repo.repo, "update-ref", ref, "feat")
            commits = {"own": repo.git(tree, "rev-parse", "HEAD"), "other": repo.git(tree, "rev-parse", "main")}
            (repo.scratch / "merged-commits.txt").write_text("".join(f"{commits[name]}\n" for name in listed))
            (repo.scratch / "merged-prs.txt").write_text("8\n")
            return tree
        return build

    def broken(repo):
        tree = repo.repo / "inner"
        repo.git(repo.repo, "worktree", "add", "-q", "-b", "in", str(tree), "main")
        repo.age(tree)
        (tree / ".git").unlink()
        os.utime(repo.repo / ".git/HEAD", (OLD, OLD))
        return tree

    def used(repo):
        tree = repo.worktree("feat")
        repo.processes(("claude", str(tree)))
        return tree
    clears("a finished worktree exits 0", True, "live=[] safe=[main] dirty=0 ignored=0", lambda repo: repo.worktree("feat"))
    clears("a sign of a session exits non-zero", False, "live=[process:claude]", used)
    clears("an unpushed commit exits non-zero", False, "safe=[]", held(None))
    clears("a commit only local main holds exits non-zero", False, "safe=[]", held("refs/heads/main"))
    clears("a commit only a local branch named origin/main holds exits non-zero", False, "safe=[]", namesake)
    clears("a commit only a remote other than origin holds exits non-zero", False, "safe=[]", held("refs/remotes/pr/7"))
    clears("a commit only an unmerged pull request holds exits non-zero", False, "safe=[]", held("refs/pr-heads/18"))
    clears("a commit only another remote's origin/ branch holds exits non-zero", False, "safe=[]", held("refs/remotes/fork/origin/x"))
    clears("a commit only a local branch named like a merged pull request's number holds exits non-zero", False, "safe=[]", held("refs/heads/8"))
    clears("a commit a merged pull request holds exits 0", True, "safe=[merged-pr/8]", held("refs/pr-heads/8"))
    clears("a commit listed as merged exits 0", True, "safe=[merged-pr]", held(None, "other", "own"))
    clears("another commit listed as merged exits non-zero", False, "safe=[]", held(None, "other"))
    clears("a worktree inside the checkout with its .git file gone exits non-zero", False, "unreadable", broken)
    clears("an uncommitted file exits non-zero", False, "dirty=1", edited)
    clears("an untracked file the config hides exits non-zero", False, "dirty=1", hidden)
    clears("an ignored file the config hides is counted", True, "dirty=0 ignored=1", ignored)
    clears("an edit under skip-worktree exits non-zero", False, "dirty=1", marked("--skip-worktree"))
    clears("an edit under assume-unchanged exits non-zero", False, "dirty=1", marked("--assume-unchanged"))
    clears("a rebase paused with edits set aside exits non-zero", False, "live=[unfinished] safe=[origin/feat] dirty=0", paused)
    for name in ("rebase-apply", "sequencer", "MERGE_HEAD", "MERGE_AUTOSTASH", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "NOTES_MERGE_PARTIAL"):
        clears(f"a worktree with {name} exits non-zero", False, "unfinished]", marker(name))
    def notes_merged(repo):
        tree = repo.worktree("feat")
        (repo.gitdir(tree) / "NOTES_MERGE_WORKTREE").mkdir()
        return tree
    clears("the empty folder a finished notes merge leaves exits 0", True, "live=[]", notes_merged)

    def set_aside(repo):
        tree = repo.worktree("feat")
        repo.git(tree, "update-ref", "MERGE_AUTOSTASH", "HEAD")
        return tree

    def by_uri(repo):
        tree = set_aside(repo)
        repo.git(repo.repo, "config", "extensions.refStorage", f"reftable://{repo.repo}/.git")
        return tree

    def lookalike(repo):
        repo.git(repo.repo, "branch", "MERGE_AUTOSTASH")
        return repo.worktree("feat")
    os.environ["GIT_DEFAULT_REF_FORMAT"] = "reftable"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            stored = Repo(tmp).git(Path(tmp).resolve() / "repo", "config", "--default", "", "extensions.refStorage")
        if stored == "reftable":
            clears("a merge paused with edits set aside, in reftable storage, exits non-zero", False, "live=[unfinished]", set_aside)
            clears("a branch named like a marker, in reftable storage, exits 0", True, "live=[]", lookalike)
            with tempfile.TemporaryDirectory() as tmp:
                repo = Repo(tmp)
                by_uri(repo)
                uri = repo.run("git", "status").returncode == 0
            if uri:
                clears("the same paused merge, with the storage named by a URI, exits non-zero", False, "live=[unfinished]", by_uri)
            else:
                print("skip storage named by a URI: this git does not read it")
            clears("a finished worktree in reftable storage exits 0", True, "live=[]", lambda repo: repo.worktree("feat"))
        else:
            print("skip reftable storage: this git does not make it")
    finally:
        del os.environ["GIT_DEFAULT_REF_FORMAT"]
    clears("a git too old for worktree list -z exits non-zero", False, "live=[unchecked]",
           stubbed("git", 'case "$*" in "worktree list --porcelain -z") exit 129 ;; esac'))
    clears("a finished worktree exits 0 when ls words errors in another language", True, "live=[]",
           stubbed("ls", '[ "$LC_ALL" = C ] || exit 1'))
    clears("a finished worktree exits 0 with GIT_INDEX_FILE exported", True, "dirty=0",
           lambda repo: repo.worktree("feat"), GIT_INDEX_FILE="/nowhere")
    for name in ("caf\u00e9", "a\nb"):
        clears(f"a hidden edit to {ascii(name)} exits non-zero", False, "dirty=1", marked("--skip-worktree", name))
    clears("a hidden edit that leaves a link to nothing exits non-zero", False, "dirty=1", relinked)
    clears("a file a sparse checkout left out exits 0", True, "dirty=0", sparse)
    if os.geteuid():
        clears("a folder git status cannot open exits non-zero", False, "dirty=1", closed)
    clears("a git status that fails exits non-zero", False, "dirty=unread ignored=unread", corrupt)
    clears("a path with a line break exits non-zero", False, "live=[unchecked]", lambda repo: repo.worktree("feat", folder="a\nb"))
    clears("a folder that is gone exits non-zero", False, "unreadable", lambda repo: repo.root / "gone")
    clears("an empty path exits non-zero", False, "unreadable", lambda repo: "")
    for hours in ("72h", "1.5", "08", "0", "-5", "week", "2 4", "10000"):
        clears(f"HOURS={hours} exits non-zero", False, "HOURS must be", lambda repo: repo.worktree("feat"), HOURS=hours)
    clears("HOURS=1 is accepted", True, "live=[]", lambda repo: repo.worktree("feat"), HOURS="1")
    clears("HOURS=9999 is accepted, and keeps more", False, "live=[head-moved]", lambda repo: repo.worktree("feat"), HOURS="9999")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        tree = repo.worktree("feat")
        repo.git(repo.repo, "worktree", "lock", "--reason", "an agent", str(tree))
        done = repo.run("bash", str(SCRIPT), str(repo.scratch))
        check("a whole run lists a locked worktree and its reason",
              f"worktree {tree}\n" in done.stdout and "locked an agent" in done.stdout, done.stdout)


def branches(shell):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        tree = repo.worktree("side", commit=True)
        head = repo.git(tree, "rev-parse", "HEAD")
        repo.git(repo.repo, "update-ref", "refs/heads/origin/main", "side")
        done = repo.run(shell, "-c", BRANCHES.replace("<scratch>", str(repo.scratch)))
        check(f"{shell}: the branch loop finds nothing backing a commit only a local origin/main holds",
              f"side {head[:7]} ahead=1 safe=[]\n" in done.stdout, done.stdout + done.stderr)


def branch_list(shell):
    """`git branch -D` acts on this list, so every line is compared, and so is the set of names."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        want = {}

        def commit(parent, name):
            return repo.git(repo.repo, "commit-tree", f"{parent}^{{tree}}", "-p", parent, "-m", name)

        def ref(name, at):
            repo.git(repo.repo, "update-ref", name, at)

        def case(name, at, ahead, safe, says):
            ref(name if name.startswith("refs/") else f"refs/heads/{name}", at)
            want[name] = (f"{name} {at[:7]} ahead={ahead} safe=[{safe}]", says)

        first = repo.git(repo.repo, "rev-parse", "main")
        main = commit(first, "second")
        ref("refs/remotes/origin/main", main)
        # One commit further than GitHub's main, and a branch at that commit.
        local = commit(main, "local")
        ref("refs/heads/main", local)
        case("main-local", local, 1, "", "a commit only local main holds is not safe")
        case("main-old", first, 0, "main merged-pr/8", "an older commit of origin/main is safe")

        pushed = commit(main, "pushed")
        later = commit(pushed, "pushed later")
        for name in ("renamed", "renamed-2"):
            ref(f"refs/remotes/origin/{name}", later)
        case("pushed", pushed, 1, "origin/renamed", "a commit two branches on origin hold is safe, and the first is named")

        elsewhere = commit(main, "elsewhere")
        case("elsewhere", elsewhere, 1, "", "a commit only another remote holds is not safe")
        case("refs/remotes/fork/origin/x", elsewhere, 1, "", "a ref outside origin is listed by its full name, and is not safe")
        sibling = commit(main, "sibling")
        case("sibling", sibling, 1, "", "a commit only a remote named origin-fork holds is not safe")
        case("refs/remotes/origin-fork/x", sibling, 1, "", "a ref of a remote named origin-fork is listed, and is not safe")

        # git prints such a branch as heads/tagged, and plain `tagged` would read the tag.
        tagged = commit(main, "tagged")
        ref("refs/tags/tagged", main)
        ref("refs/heads/tagged", tagged)
        want["heads/tagged"] = (f"heads/tagged {tagged[:7]} ahead=1 safe=[]", "a branch that shares a tag's name is judged by its own commit")
        case("domain", commit(main, "domain"), 1, "", "a branch whose name ends in main is listed")

        # Pull requests 8 and 9 are merged. 18 is not, and its number holds an 8.
        (repo.scratch / "merged-prs.txt").write_text("8\n9\n")
        unmerged = commit(main, "unmerged")
        ref("refs/pr-heads/18", unmerged)
        case("unmerged", unmerged, 1, "", "a commit only an unmerged pull request holds is not safe")
        merged = commit(main, "merged")
        head = commit(merged, "merged later")
        for number in (8, 9):
            ref(f"refs/pr-heads/{number}", head)
        case("merged", merged, 1, " merged-pr/8", "a commit two merged pull requests hold is safe, and the first is named")
        case("8", commit(main, "8"), 1, "", "a local branch named like a merged pull request's number backs no commit")
        case("onward", commit(head, "onward"), 3, "", "a commit made after a merged pull request's head is not safe")

        listed = commit(main, "listed")
        (repo.scratch / "merged-commits.txt").write_text(f"{main}\n{listed}\n")
        case("listed", listed, 1, " merged-pr", "a commit listed as merged is safe")

        script = BRANCHES.replace("<scratch>", str(repo.scratch))
        done = repo.run(shell, "-c", script)
        for line, says in want.values():
            check(f"{shell}: in the branch loop, {says}", line in done.stdout.splitlines(), f"wanted {line!r}\n{done.stdout}{done.stderr}")

        def names(says, shown):
            done = repo.run(shell, "-c", script)
            got = sorted(line.split(" ")[0] for line in done.stdout.splitlines())
            row = repo.run("git", "branch").stdout.splitlines()[0]
            check(f"{shell}: the branch loop leaves out main and {says}",
                  got == sorted(want) and row.startswith(shown) and not done.stderr,
                  f"git branch starts {row!r}\n{done.stdout}{done.stderr}")
        names("nothing else", "")
        repo.git(repo.repo, "checkout", "-q", "--detach")
        names("a detached HEAD", "* (HEAD detached at ")
        repo.git(repo.repo, "commit", "-q", "--allow-empty", "-m", "on no branch")
        names("a detached HEAD that has moved", "* (HEAD detached from ")
        (repo.repo / ".git/logs/HEAD").unlink()
        names("a HEAD whose log does not record the detach", "* (no branch)")
        repo.git(repo.repo, "bisect", "start")
        names("a HEAD during a bisect", "* (no branch, bisect started on ")


def hash_name(shell):
    """git reads a name of 40 hex characters as the commit it spells, not as the branch."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        name = repo.git(repo.repo, "rev-parse", "main")
        own = repo.git(repo.repo, "commit-tree", "main^{tree}", "-p", "main", "-m", "own")
        repo.git(repo.repo, "update-ref", f"refs/heads/{name}", own)
        done = repo.run(shell, "-c", BRANCHES.replace("<scratch>", str(repo.scratch)))
        check(f"{shell}: the branch loop judges a branch named like a commit on main by its own commit",
              done.stdout == f"{name} {own[:7]} ahead=1 safe=[]\n", done.stdout + done.stderr)


def columns(shell):
    """git can put several branches on one line, and the loop reads one branch from each line."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        main = repo.git(repo.repo, "rev-parse", "main")
        own = repo.git(repo.repo, "commit-tree", "main^{tree}", "-p", "main", "-m", "own")
        for name, at in (("done", main), ("unpushed", own)):
            repo.git(repo.repo, "update-ref", f"refs/heads/{name}", at)
        repo.git(repo.repo, "config", "column.ui", "always")
        done = repo.run(shell, "-c", BRANCHES.replace("<scratch>", str(repo.scratch)), COLUMNS="200")
        check(f"{shell}: the branch loop prints one line for each branch when git is set to print columns",
              done.stdout == f"done {main[:7]} ahead=0 safe=[main]\nunpushed {own[:7]} ahead=1 safe=[]\n", done.stdout + done.stderr)


def unjudged(shell):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        repo.git(repo.repo, "branch", "side")
        head = repo.git(repo.repo, "rev-parse", "side")
        done = repo.run(shell, "-c", BRANCHES.replace("<scratch>", str(repo.scratch)), HOURS="x")
        check(f"{shell}: the branch loop prints no safe= for a commit the script could not judge",
              done.stdout == f"side {head[:7]} ahead=0 \n", done.stdout + done.stderr)


def one_commit():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        tree = repo.worktree("feat", commit=True)
        head, main = repo.git(tree, "rev-parse", "HEAD"), repo.git(tree, "rev-parse", "main")
        for name in ("gh", "lsof"):
            repo.stub(name, 'touch "$STUB/called"')

        def prints(name, code, out, *args):
            done = repo.run("bash", str(SCRIPT), str(repo.scratch), "--safe", *args)
            check(f"with --safe, {name}", (done.returncode, done.stdout) == (code, out) and bool(done.stderr) == (code == 2),
                  f"exit {done.returncode}\n{done.stdout}{done.stderr}")
        prints("a commit on origin/main exits 0", 0, "safe=[main]\n", main)
        prints("a commit nothing on GitHub holds exits 1", 1, "safe=[]\n", head)
        for ref in ("aaa/f", "origin/f", "zzz/f"):
            repo.git(repo.repo, "update-ref", f"refs/remotes/{ref}", "feat")
        for setting in ("column.ui", "color.ui"):
            repo.git(repo.repo, "config", setting, "always")
            done = repo.run("bash", str(SCRIPT), str(repo.scratch), "--safe", head, COLUMNS="200")
            check(f"with --safe, {setting}=always hides no branch on origin", done.stdout == "safe=[origin/f]\n", done.stdout + done.stderr)
            repo.git(repo.repo, "config", "--unset", setting)
        tree_hash = repo.git(tree, "rev-parse", "HEAD^{tree}")
        for name, *args in (("a missing commit", ), ("an empty one", ""), ("a branch's name", "main"), ("a short hash", main[:7]),
                            ("a hash no commit here has", "1" * 40), ("a hash that is no commit's", tree_hash)):
            prints(f"{name} is refused", 2, "", *args)
        check("with --safe, neither gh nor lsof runs", not (repo.root / "called").exists())


def caller(shell):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        board = repo.repo / ".github/workflows/board.yml"
        board.parent.mkdir(parents=True)
        board.write_text("on: main\n")
        repo.git(repo.repo, "add", ".")
        repo.git(repo.repo, "commit", "-q", "-m", "board")
        repo.git(repo.repo, "push", "-q", "origin", "main")
        repo.git(repo.repo, "checkout", "-q", "-b", "older", "HEAD~1")
        script = CALLER.replace("<scratch>", str(repo.scratch)).replace("<checkout>", str(repo.repo))
        read = "cat .github/workflows/board.yml\ngit remote get-url origin\n"
        flags = ["-f"] if shell == "zsh" else []
        # The second half stands for a later call, which starts where the first one ended.
        done = repo.run(shell, *flags, "-c", f"{script}{read}unset GIT_DIR\n{script}{read}")
        check(f"{shell}: the caller comes from origin/main when the checkout has none, twice over",
              done.stdout == f"on: main\n{repo.root / 'origin.git'}\n" * 2, done.stdout + done.stderr)


whole()
one_commit()
pull_requests()
moves()
transcripts()
processes()
for name in ("bash", "zsh"):
    if shutil.which(name):
        branches(name)
        branch_list(name)
        hash_name(name)
        columns(name)
        unjudged(name)
        caller(name)
    else:
        print(f"skip {name}: not installed")

sys.exit(1 if failures else 0)
