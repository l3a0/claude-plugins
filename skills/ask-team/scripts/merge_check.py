#!/usr/bin/env python3
"""Check a merge of the base branch into a branch under review, before it is pushed, in one call.

Usage:
    merge_check.py [--checkout DIR] [--merge COMMIT] [--base REF] [--term TEXT ...] [--path DIR ...] [--calls NAME ...]

A branch kept current by merging its base takes a review round after every merge, and the same checks each time.
This script runs five of them on one merge commit, HEAD by default, whose first parent is the branch's last head and
whose second is the base it merged, such as `origin/main`. `--base` names that base, and the run stops unless it is
the second parent, which catches a merge made the other way round and a base that moved after the merge. The script
reads the commits rather than the working tree and changes nothing. It prints a line naming the commits, one
section per check, and a closing `## not checked` section:

1. `tree`: whether the merge's tree is the tree `git merge-tree --write-tree` builds from the two parents. A match
   with no file git could not merge means nothing was resolved or edited by hand. Each file git could not merge is
   named as `conflict markers committed` where it holds a line that starts with seven or more `<` and a space, as
   git opens a conflict at its default marker size or larger, as `resolved by hand` where the merge differs from
   git's result in it, and as `git's result kept` otherwise, such as a file one side changed and the other deleted.
   A marker size set below seven with the `conflict-marker-size` attribute is not read as a marker. A file that
   already held such a line on purpose, such as Markdown that quotes a conflict, reads as `conflict markers
   committed` too. Each other file the merge commit changed is named as `changed in the merge`, such as a list
   renumbered by hand. Each needs reading against both parents.
2. `removed tests`: what `removed_tests.py`, beside this script, prints for the range from the first parent to the
   merge, with each `--path` and `--calls` passed on to it. A name the base removed shows there too, so each one
   needs reading as that script's docstring says.
3. `both sides`: each file that both the branch and the base changed since their last common commit. A clean merge
   of such a file can still join two edits that contradict each other.
4. `terms`: each line the base added since that common commit that holds a `--term`, matched as plain text with case
   ignored, with its file and its line number in the base. A line longer than 160 characters is cut to the part
   around the first term it holds. Pass the names, phrases and numbers the branch changed, so a line the base wrote
   against the old behaviour shows up.
5. `numbered lists`: in each Markdown file the merge changed on the branch, the script reads each heading's section
   where the merge added or changed a line, and checks the numbered lists there that hold a line either side
   brought. A `restart` line names such a list that starts at a number other than 0 or 1, or whose numbers do not
   each rise by one, unless every item is numbered 1. The second kind fails markdownlint's MD029 rule, which checks
   the numbers of an ordered list, and the first usually means a list that continues one above it. A `split` line
   names a section that holds two or more numbered lists starting at the left margin, where one of them holds a
   line the base brought and another a line the branch brought. Two lists under one heading can be meant, so a
   `split` needs reading. It is how two sides' entries under one date show up after a clean merge, when each side
   numbered its own entries after the ones it knew of.

What it does not catch is stated rather than left to be found. It reads no meaning, so a sentence the base wrote
that is now false, such as one that still calls the branch's change unbuilt or in progress, shows only where it
holds a term passed in. A contradiction between two files that only one side changed, a count that one side moved
and the other quotes, and a test that still passes but no longer means what it claims all need reading. Its list
reader follows CommonMark's common forms: numbers followed by `.` or `)`, items indented under items, blank lines
inside a list, lines that continue a paragraph without indent, a numbered line inside a paragraph, which starts a
list only when its number is 1, fences of three or more backticks or tildes indented at most three spaces, and CRLF
line endings. It does not read HTML blocks, block quotes, a list inside a block quote, or tabs, so a marker followed
by a tab is not an item. It reads a section from one heading to the next of any level, and a heading counts only
when it starts with `#`, so a heading underlined with `=` or `-` does not start a section. It needs git 2.38 or
later, for `merge-tree --write-tree`.

It exits 0 after printing, whatever it found, apart from three cases that exit 1 after the report: the merge holds
git's conflict markers, `removed_tests.py` fails, or it reports a file it could not read, because a list it could
not finish would read as nothing removed. It exits 1 at once when a git command fails, when the merge does not have
exactly two parents, or when `--base` is not its second parent. Text from the repository is printed with each
character that cannot be printed escaped, so no file name or line can rewrite the report on a terminal.
"""

import argparse
import os
import re
import subprocess
import sys

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

HERE = os.path.dirname(os.path.abspath(__file__))
REMOVED_TESTS = os.path.join(HERE, "removed_tests.py")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
ITEM = re.compile(r"^( *)(?:(\d{1,9})([.)])|[-*+])( +|$)")
FENCE = re.compile(r"^ *(`{3,}|~{3,})")
WIDTH = 160
HEADING = re.compile(r"^ {0,3}#{1,6}(?: |$)")


def git(checkout, *args, ok=(0,)):
    done = subprocess.run(["git", "-C", checkout, "-c", "core.quotepath=off", *args], capture_output=True,
                          env=dict(os.environ, GIT_LITERAL_PATHSPECS="1"))
    if done.returncode not in ok:
        sys.exit(f"git {' '.join(args)} failed in {checkout}: {done.stderr.decode(errors='replace').strip()}")
    return done.returncode, done.stdout.decode(errors="replace")


def plain(text):
    """Return text with each character that cannot be printed escaped."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in text)


def names(output):
    return [p for p in output.split("\0") if p]


def rev(checkout, name):
    return git(checkout, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}", ok=(0, 1))[1].strip()


def tree_check(checkout, merge, ours, theirs):
    """Print the `tree` section, and return False when the merge holds git's conflict markers."""
    print("## tree")
    code, out = git(checkout, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs,
                    ok=(0, 1))
    parts = names(out)
    built, conflicted = parts[0], sorted(set(parts[1:]))
    actual = git(checkout, "rev-parse", f"{merge}^{{tree}}")[1].strip()
    marked = [path for path in conflicted if markers(checkout, merge, path)]
    differ = [] if built == actual else names(
        git(checkout, "diff", "--name-only", "-z", "--no-renames", built, actual)[1])
    if built == actual and not conflicted:
        print("matches git merge-tree of the two parents: nothing was resolved or edited by hand")
        return True
    if built == actual:
        print(f"matches git merge-tree of the two parents, which could not merge {len(conflicted)} file(s); "
              "read each against both parents")
    else:
        print(f"differs from git merge-tree of the two parents in {len(differ)} file(s); read each against both "
              "parents")
    for path in conflicted:
        kind = ("conflict markers committed" if path in marked else
                "resolved by hand" if path in differ else "git's result kept")
        print(f"- {kind}: {plain(path)}")
    for path in differ:
        if path not in conflicted:
            print(f"- changed in the merge: {plain(path)}")
    return not marked


def markers(checkout, merge, path):
    """Say whether the file at the merge holds a line that opens a conflict at git's default marker size or larger."""
    code, text = git(checkout, "show", f"{merge}:{path}", ok=(0, 128))
    return not code and any(re.match(r"<{7,} ", line) for line in text.split("\n"))


def removed_tests(checkout, ours, merge, paths, functions):
    print("## removed tests")
    # -X utf8 makes the script print UTF-8 whatever the machine's encoding is, because it is read as UTF-8 below.
    argv = [sys.executable, "-I", "-X", "utf8", REMOVED_TESTS]
    for path in paths:
        argv += ["--path", path]
    for function in functions:
        argv += ["--calls", function]
    done = subprocess.run(argv + [f"{checkout}={ours}..{merge}"], capture_output=True, encoding="utf-8",
                          errors="replace")
    sys.stdout.write(done.stdout)
    if done.stderr:
        print(done.stderr.rstrip())
    if done.returncode:
        print(f"removed_tests.py exited {done.returncode}, so the list above may be incomplete")
    return done.returncode == 0


def changed(checkout, a, b):
    return set(names(git(checkout, "diff", "--name-only", "-z", "--no-renames", a, b)[1]))


def both_sides(checkout, base, ours, theirs):
    print("## both sides")
    shared = sorted(changed(checkout, base, ours) & changed(checkout, base, theirs))
    print(f"{len(shared)} file(s) changed on both the branch and the base since {base[:12]}")
    for path in shared:
        print(f"- {plain(path)}")


def added_lines(checkout, a, b, paths=None):
    """Yield (file, line number in b, text) for each line b adds over a.

    Each file is diffed on its own, named from `--name-only -z`, and each hunk is read by the line counts in its
    header. So no file name is read back from a diff header, which git quotes, prefixes or ends with a tab, and an
    added line that itself starts with `++ ` is still a line.
    """
    for path in sorted(changed(checkout, a, b) if paths is None else paths):
        out = git(checkout, "diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", a, b, "--", path)[1]
        lines = out.split("\n")
        at = 0
        while at < len(lines):
            m = HUNK.match(lines[at])
            at += 1
            if not m:
                continue
            number, left = int(m.group(3)), (int(m.group(2)) if m.group(2) is not None else 1)
            right = int(m.group(4)) if m.group(4) is not None else 1
            while (left or right) and at < len(lines):
                line = lines[at]
                at += 1
                if line.startswith("-"):
                    left -= 1
                elif line.startswith("+"):
                    yield path, number, line[1:]
                    number += 1
                    right -= 1
                elif line.startswith("\\"):
                    continue


def terms(checkout, base, theirs, wanted):
    print("## terms")
    if not wanted:
        print("no --term given, so no line was searched")
        return
    lowered = [(t, t.casefold()) for t in wanted]
    hits = [(path, number, text, [t for t, low in lowered if low in text.casefold()])
            for path, number, text in added_lines(checkout, base, theirs)]
    hits = [h for h in hits if h[3]]
    print(f"{len(hits)} line(s) the base added hold a term")
    for path, number, text, found in hits:
        print(f"- {plain(path)}:{number} [{', '.join(plain(t) for t in found)}] {plain(excerpt(text, found[0]))}")


def excerpt(text, term, width=WIDTH):
    """Return the line cut to about width characters around the first place it holds the term."""
    text = text.strip()
    if len(text) <= width:
        return text
    at = text.casefold().find(term.casefold())
    start = max(0, min(at - width // 3, len(text) - width))
    return ("..." if start else "") + text[start:start + width] + ("..." if start + width < len(text) else "")


def lists(text):
    """Return [(first line, heading, [list, ...]), ...] for each section, a list being [(line, indent, number), ...].

    A section runs from one heading to the next, of any level. Only numbered lists are returned, but bullet lists are
    followed too, because a bullet item at a numbered list's own indent ends it.
    """
    sections, heading, start, found = [], "(before the first heading)", 1, []
    stack = []  # each open list: [marker indent, content column, delimiter, items]
    fence, after_text = None, False

    def close(level=0):
        while len(stack) > level:
            entry = stack.pop()
            if entry[2] != "bullet":
                found.append(entry[3])

    for number, line in enumerate(text.split("\n"), 1):
        line = line[:-1] if line.endswith("\r") else line
        if fence:
            if re.match(r"^ *" + re.escape(fence[0]) + "{" + str(len(fence)) + r",} *$", line):
                fence = None
            continue
        if not line.strip():
            after_text = False
            continue
        indent = len(line) - len(line.lstrip(" "))
        if HEADING.match(line) and (not stack or indent < stack[-1][1]):
            close()
            sections.append((start, heading, found))
            heading, start, found, after_text = line.strip(), number, [], False
            continue
        m = ITEM.match(line)
        if m and m.group(2) and int(m.group(2)) != 1 and after_text and (not stack or indent >= stack[-1][1]):
            m = None  # CommonMark: a numbered item interrupts a paragraph only when it starts at 1
        if m and indent < (stack[-1][1] + 4 if stack else 4):
            delimiter = m.group(3) if m.group(2) else "bullet"
            content = indent + len(m.group(2) or "") + 1 + len(m.group(4) or " ")
            while stack and indent < stack[-1][0]:
                close(len(stack) - 1)
            if stack and indent < stack[-1][1] and stack[-1][2] == delimiter:
                stack[-1][1] = content
                stack[-1][3].append((number, indent, int(m.group(2) or 0)))
            else:
                if stack and indent < stack[-1][1]:
                    close(len(stack) - 1)
                stack.append([indent, content, delimiter, [(number, indent, int(m.group(2) or 0))]])
            after_text = True
            continue
        opens = FENCE.match(line)
        if opens and indent - (stack[-1][1] if stack and indent >= stack[-1][1] else 0) > 3:
            opens = None  # indented four or more: code, not a fence
        while stack and indent < stack[-1][1] and (opens or not after_text):
            close(len(stack) - 1)
        if opens:
            fence, after_text = opens.group(1), False
            continue
        after_text = True
    close()
    sections.append((start, heading, found))
    return sections


def bad_numbers(items):
    """Say how a numbered list breaks MD029's numbering, or return None for 1, 2, 3, for 0, 1, 2 or for all ones."""
    numbers = [n for _, _, n in items]
    if all(n == 1 for n in numbers):
        return None
    if numbers[0] not in (0, 1):
        return f"starts at {numbers[0]}"
    for (_, _, a), (line, _, b) in zip(items, items[1:]):
        if b != a + 1:
            return f"goes from {a} to {b} at line {line}"
    return None


def numbered_lists(checkout, ours, theirs, merge):
    print("## numbered lists")
    files = sorted(p for p in changed(checkout, ours, merge) if p.lower().endswith((".md", ".markdown")))
    from_base, from_branch = {}, {}
    for side, other in ((from_base, ours), (from_branch, theirs)):
        if files:
            for path, number, _ in added_lines(checkout, other, merge, files):
                side.setdefault(path, set()).add(number)
    flagged = 0
    for path in files:
        code, text = git(checkout, "show", f"{merge}:{path}", ok=(0, 128))
        if code:
            continue  # the merge deleted it
        base_lines, branch_lines = from_base.get(path, set()), from_branch.get(path, set())
        sections = lists(text)
        ends = [s[0] for s in sections[1:]] + [len(text.split("\n")) + 1]
        for (start, heading, found), end in zip(sections, ends):
            if not any(start <= n < end for n in base_lines):
                continue
            found = sorted(found)
            for items in found:
                if not any(items[0][0] <= n <= items[-1][0] for n in base_lines | branch_lines):
                    continue
                why = bad_numbers(items)
                if why:
                    flagged += 1
                    print(f"- restart {plain(path)}:{items[0][0]} under {plain(heading)}: a list {why}")
            spans = [(items[0][0], items[-1][0]) for items in found if items[0][1] == 0]
            holds = lambda lines: {i for i, (a, b) in enumerate(spans) if any(a <= n <= b for n in lines)}
            base_held, branch_held = holds(base_lines), holds(branch_lines)
            if base_held and branch_held and (len(base_held | branch_held) > 1):
                flagged += 1
                where = ", ".join(f"lines {a} to {b}" if a != b else f"line {a}" for a, b in spans)
                print(f"- split {plain(path)}:{spans[0][0]} under {plain(heading)}: {len(spans)} numbered lists, "
                      f"at {where}, with lines from the base in one and from the branch in another")
    print(f"{flagged} list(s) flagged in {len(files)} Markdown file(s) the merge changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkout", default=".", help="the branch's checkout (default: the current folder)")
    parser.add_argument("--merge", default="HEAD", help="the merge commit to check (default: HEAD)")
    parser.add_argument("--base", help="the base the merge brought in, such as origin/main; the run stops unless it "
                        "is the merge's second parent")
    parser.add_argument("--term", action="append", default=[], help="text to find in the base's added lines")
    parser.add_argument("--path", action="append", default=[], help="passed to removed_tests.py, repeatable")
    parser.add_argument("--calls", action="append", default=[], metavar="NAME",
                        help="passed to removed_tests.py, repeatable")
    args = parser.parse_args()
    checkout = args.checkout
    merge = rev(checkout, args.merge)
    if not merge:
        sys.exit(f"{args.merge} is not a commit in {checkout}")
    parents = git(checkout, "rev-list", "--parents", "-n", "1", merge)[1].split()[1:]
    if len(parents) != 2:
        sys.exit(f"{args.merge} has {len(parents)} parent(s), so it is not a merge of two commits")
    ours, theirs = parents
    if args.base is not None and rev(checkout, args.base) != theirs:
        sys.exit(f"{args.base} is not the merge's second parent {theirs[:12]}, so the parents are not the branch's "
                 f"last head and then the base, or the base moved after the merge")
    base = git(checkout, "merge-base", ours, theirs)[1].strip()
    print(f"merge {merge[:12]} of the base {theirs[:12]} into the branch's last head {ours[:12]}, "
          f"from their common commit {base[:12]}")
    clean_tree = tree_check(checkout, merge, ours, theirs)
    finished = removed_tests(checkout, ours, merge, args.path, args.calls)
    both_sides(checkout, base, ours, theirs)
    terms(checkout, base, theirs, args.term)
    numbered_lists(checkout, ours, theirs, merge)
    print("## not checked")
    print("prose that is now false without holding a term, contradictions between files only one side changed, "
          "and counts one side moved: read the files under both sides and the hits under terms")
    if not finished:
        sys.exit("removed_tests.py did not finish cleanly, so the removed tests above may be incomplete")
    if not clean_tree:
        sys.exit("the merge holds git's conflict markers")


if __name__ == "__main__":
    main()
