#!/usr/bin/env python3
"""Run the worktree loop printed in sync-prune-next's SKILL.md on real git worktrees.

A round removes a worktree whose line reads `live=[]`, so a sign of a session
that the loop misses can cost that session its checkout. Each check builds a
worktree that shows one sign and no other, and reads what the loop prints for
it. `gh` and `lsof` are stand-ins that print what a check gives them. The loop
runs under bash, and under zsh too where it is installed, because a Claude Code
session on macOS runs commands in zsh.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "skills/sync-prune-next/SKILL.md").read_text()
NOW = int(time.time())
OLD = NOW - 3 * 86400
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


LOOP = block("HOURS=24\n")
CALLER = block("mkdir -p <scratch>/caller/")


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
        self.stub("gh", 'case "$1 $2" in "repo view") echo o/r ;; "pr list") cat "$STUB/open" && exit "$(cat "$STUB/gh-exit")" ;; esac')
        self.stub("lsof", 'cat "$STUB/cwds"')
        self.git(self.root, "init", "-q", "--bare", "-b", "main", "origin.git")
        self.git(self.root, "init", "-q", "-b", "main", "repo")
        self.git(self.repo, "remote", "add", "origin", str(self.root / "origin.git"))
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "first")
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

    def worktree(self, name, commit=False):
        """A worktree whose every time is three days old, on a branch of its own."""
        tree = self.root / "trees" / name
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
        (self.root / "open").write_text("".join(f"{sha} {branch} {n}\n" for sha, branch, n in rows))
        (self.root / "gh-exit").write_text(str(code))

    def processes(self, *rows):
        """What lsof prints with -Fcn. The first row stands for a process elsewhere."""
        rows = (("launchd", "/"), *rows)
        (self.root / "cwds").write_text("".join(f"p{i}\nc{name}\nfcwd\nn{cwd}\n" for i, (name, cwd) in enumerate(rows, 1)))

    def transcript(self, tree, when, inner="a.jsonl"):
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(tree))
        path = self.projects / slug / inner
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        os.utime(path, (when, when))

    def run(self, shell, script, cwd=None):
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "STUB": str(self.root),
               "CLAUDE_CONFIG_DIR": str(self.root / "claude"), "GIT_CONFIG_GLOBAL": os.devnull}
        flags = ["-f"] if shell == "zsh" else []
        done = subprocess.run([shell, *flags, "-c", script.replace("<scratch>", str(self.scratch))],
                              cwd=cwd or self.repo, env=env, capture_output=True, text=True)
        return done.stdout, done.stderr

    def live(self, shell, tree):
        out, err = self.run(shell, LOOP)
        found = re.findall(rf"^{re.escape(str(tree))} .* live=\[(.*?)\] safe=", out, re.M)
        return found[0] if len(found) == 1 else f"no single line for {tree}\n{out}{err}"


def signs(shell):
    def expect(name, want, build):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(tmp)
            got = repo.live(shell, build(repo))
            check(f"{shell}: {name}", got == want, f"wanted {want!r}, got {got!r}")

    def quiet(repo):
        return repo.worktree("quiet")
    expect("a worktree idle for three days shows nothing", "", quiet)

    def pr_by_head(repo):
        tree = repo.worktree("local-name", commit=True)
        repo.open_prs(("0" * 40, "other", 4), (repo.git(tree, "rev-parse", "HEAD"), "pushed-name", 7))
        return tree
    expect("HEAD is an open pull request's head", "open-pr/7", pr_by_head)

    def pr_by_branch(repo):
        tree = repo.worktree("feat")
        repo.open_prs(("0" * 40, "feat", 8))
        return tree
    expect("the branch is an open pull request's, at another commit", "open-pr/8", pr_by_branch)

    def pr_elsewhere(repo):
        tree = repo.worktree("feat")
        repo.open_prs(("0" * 40, "feat-2", 8))
        return tree
    expect("another branch's pull request is no sign", "", pr_elsewhere)

    def pushed(when):
        def build(repo):
            tree = repo.worktree("feat", commit=True)
            repo.git(tree, "push", "-q", "origin", "feat:renamed", when=when)
            return tree
        return build
    expect("an old commit pushed today", "pushed", pushed(NOW))
    expect("a push three days ago is no sign", "", pushed(OLD))

    def main_moved(repo):
        tree = repo.worktree("feat", commit=True)
        repo.git(tree, "push", "-q", "origin", "feat:main", when=NOW)
        return tree
    expect("main moving to the same commit is no sign", "", main_moved)

    def committed(repo):
        tree = repo.worktree("feat")
        repo.git(tree, "commit", "-q", "--allow-empty", "-m", "now", when=NOW)
        return tree
    expect("a commit made today", "head-moved", committed)

    def made_without_log(repo):
        tree = repo.worktree("feat")
        shutil.rmtree(repo.gitdir(tree) / "logs")
        os.utime(repo.gitdir(tree) / "HEAD", (NOW, NOW))
        return tree
    expect("a worktree made today with no log of HEAD", "head-moved", made_without_log)

    def log_rewritten(repo):
        tree = repo.worktree("feat")
        os.utime(repo.gitdir(tree) / "logs/HEAD", (NOW, NOW))
        os.utime(repo.gitdir(tree) / "index", (NOW, NOW))
        return tree
    expect("git gc rewriting the log, or git status the index, is no sign", "", log_rewritten)

    def wrote(when, inner="a.jsonl"):
        def build(repo):
            tree = repo.worktree("feat.x_1")
            repo.transcript(tree, when, inner)
            return tree
        return build
    expect("a transcript written today", "transcript", wrote(NOW))
    expect("a sub-agent's transcript written today", "transcript", wrote(NOW, "a/subagents/agent-b.jsonl"))
    expect("a transcript three days old is no sign", "", wrote(OLD))

    def neighbour(repo):
        tree = repo.worktree("feat")
        repo.transcript(Path(f"{tree}-2"), NOW)
        repo.processes(("claude", f"{tree}-2"))
        return tree
    expect("signs in a folder whose name starts the same are not this one's", "", neighbour)

    def process(inner=""):
        def build(repo):
            tree = repo.worktree("feat")
            repo.processes(("claude", f"{tree}{inner}"), ("my helper", f"{tree}"), ("claude", f"{tree}"))
            return tree
        return build
    expect("processes in the worktree, each name once", "process:claude,my-helper", process())
    expect("a process in a folder inside it", "process:claude,my-helper", process("/src"))

    def no_list(repo):
        tree = repo.worktree("feat")
        repo.open_prs(code=1)
        return tree
    expect("a failed list of pull requests clears nothing", "unchecked", no_list)

    def no_lsof(repo):
        tree = repo.worktree("feat")
        (repo.root / "cwds").write_text("")
        return tree
    expect("an empty list of processes clears nothing", "unchecked", no_lsof)

    def all_at_once(repo):
        tree = repo.worktree("feat")
        repo.git(tree, "commit", "-q", "--allow-empty", "-m", "now", when=NOW)
        repo.git(tree, "push", "-q", "origin", "feat", when=NOW)
        repo.open_prs((repo.git(tree, "rev-parse", "HEAD"), "feat", 9))
        repo.transcript(tree, NOW)
        repo.processes(("claude", str(tree)))
        return tree
    expect("every sign prints, in order", "open-pr/9 pushed head-moved transcript process:claude", all_at_once)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Repo(tmp)
        first, second = repo.worktree("one", commit=True), repo.worktree("two")
        repo.git(first, "push", "-q", "origin", "one", when=NOW)
        out, err = repo.run(shell, LOOP)
        check(f"{shell}: a line for every worktree, after one that was pushed",
              all(f"{tree} head=" in out for tree in (first, second)), out + err)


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
        out, err = repo.run(shell, CALLER + "cat .github/workflows/board.yml\ngit remote get-url origin\n")
        check(f"{shell}: the caller comes from origin/main when the checkout has none",
              out == f"on: main\n{repo.root / 'origin.git'}\n", out + err)


for name in ("bash", "zsh"):
    if shutil.which(name):
        signs(name)
        caller(name)
    else:
        print(f"skip {name}: not installed")

sys.exit(1 if failures else 0)
