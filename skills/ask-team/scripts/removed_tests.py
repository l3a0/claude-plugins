#!/usr/bin/env python3
"""List the test functions, and the named check calls, a fix removes between the last reviewed head and the commit about to be pushed.

Usage:
    removed_tests.py [--path DIR ...] [--calls NAME ...] CHECKOUT=FROM..TO [CHECKOUT=FROM..TO ...]

A fix that deletes a test also deletes the check it made, and a diff of hundreds of lines hides that. So for each
argument the script reads every `.py` file under each DIR, `tests` by default, at FROM and at TO, and prints each
name defined with `def test...` or `async def test...` that FROM holds more often than TO, with the files that held
it at each commit. A test moved to another file, or kept while its body changed, does not show. A test renamed shows
under its old name, and so does a test a merge of the base removed, so each name needs reading: a rename or a merge
into another test keeps its check, and a test cut outright removes one. It reads the commits rather than the working
tree, changes nothing, and exits 0 whatever it finds, unless a file it must parse does not parse.

It matches the names by pattern, as pytest's default does, so a function a decorator or a conftest hides from pytest
still counts, and a test generated at run time, such as one a parametrize id names, does not. A DIR that FROM does
not hold stops the run, because an empty list would read as no test removed.

Some repositories write their tests as plain scripts of calls such as `check('reads the body back', cond)`, where
the string names the check. `--calls check` also reads every call of `check` whose first argument is written as a
string, and prints three kinds of line under the test functions:

1. `gone`, for a name FROM holds more often than TO, with the files at each commit. A name the range added beside
   it may be its rename, so the line names each added name that passes the same other arguments, which makes the
   same check, and up to three added names spelled most like it. A gone name with neither is most likely a check
   the range cut.
2. `moved`, for a name TO holds as often as FROM, but in other files. A move keeps its check.
3. `fails`, for a file that names the function but does not parse at one of the commits. The run then exits 1
   after its report, because a file the script cannot read would hide what it removed.

The header line also counts the names the range added. The script parses each file, so a string that runs on over
several lines, as two literals Python joins, is one name, and rewrapping it changes nothing. A name built at run
time, such as an f-string in a loop, shows as its source with each value in braces, as in `check('cuts at {mark}')`.
A call of `obj.check`, or one whose name is a variable, does not count, and neither does a check kept under its name
while its other arguments changed. `--calls` repeats, for a repository with more than one such function.
"""

import argparse
import ast
import collections
import difflib
import re
import subprocess
import sys

SPEC = re.compile(r"^(?P<checkout>.+)=(?P<base>[^=\s]+?)\.\.(?P<head>[^=\s]+)$")
TEST = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)[ \t]*\(", re.MULTILINE)


def git(checkout, *args, stdin=None):
    done = subprocess.run(["git", "-C", checkout, *args], input=stdin, capture_output=True)
    if done.returncode:
        sys.exit(f"git {' '.join(args)} failed in {checkout}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def commit(checkout, name):
    done = subprocess.run(["git", "-C", checkout, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"],
                          capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"{name} is not a commit in {checkout}")
    return done.stdout.strip()


def files(checkout, commit, paths, required):
    listed = []
    for path in paths:
        found = git(checkout, "ls-tree", "-r", "-z", "--name-only", commit, "--", path).decode().split("\0")
        found = [f for f in found if f]
        if required and not found:
            sys.exit(f"{checkout} holds nothing at {path} in {commit}, so no test could be read there")
        listed += [f for f in found if f.endswith(".py")]
    return sorted(set(listed))


def bodies(checkout, commit, paths, required):
    """Return [(file, text), ...] for every `.py` file under the paths at the commit."""
    listed = files(checkout, commit, paths, required)
    odd = [f for f in listed if "\n" in f]
    if odd:
        sys.exit(f"{checkout} has a file name holding a line break at {commit}, which this script cannot read: {odd[0]!r}")
    if not listed:
        return []
    out = git(checkout, "cat-file", "--batch", stdin="".join(f"{commit}:{f}\n" for f in listed).encode())
    read, at = [], 0
    for path in listed:
        header_end = out.index(b"\n", at)
        size = int(out[at:header_end].split()[2])
        read.append((path, out[header_end + 1:header_end + 1 + size].decode(errors="replace")))
        at = header_end + 1 + size + 1
    return read


def tests(read):
    """Return {name: [file, ...]} with a file listed once per definition."""
    names = collections.defaultdict(list)
    for path, body in read:
        for name in TEST.findall(body):
            names[name].append(path)
    return names


def label(node):
    """Return a call's name as written, or None when it is not written as a string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for part in node.values:
            if isinstance(part, ast.Constant):
                parts.append(part.value)
            else:
                parts.append("{" + ast.unparse(part.value) + "}")
        return "".join(parts)
    return None


def calls(read, functions):
    """Return ({shown name: [file, ...]}, {shown name: {argument dump, ...}}, [file that does not parse, ...])."""
    names, made, broken = collections.defaultdict(list), collections.defaultdict(set), []
    for path, body in read:
        if not any(f in body for f in functions):
            continue
        try:
            tree = ast.parse(body)
        except SyntaxError as e:
            broken.append(f"{path} (line {e.lineno}: {e.msg})")
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in functions
                    and node.args):
                continue
            name = label(node.args[0])
            if name is None:
                continue
            shown = f"{node.func.id}({name!r})"
            names[shown].append(path)
            made[shown].add(node.func.id + ast.dump(ast.Call(func=ast.Name(id="", ctx=ast.Load()),
                                                              args=node.args[1:], keywords=node.keywords)))
    return names, made, broken


def where(found, name):
    return ", ".join(found[name]) if name in found else "no file"


def report(spec, paths, functions):
    m = SPEC.match(spec)
    if not m:
        sys.exit(f"not CHECKOUT=FROM..TO: {spec}")
    checkout = m["checkout"]
    base, head = commit(checkout, m["base"]), commit(checkout, m["head"])
    read_before, read_after = bodies(checkout, base, paths, True), bodies(checkout, head, paths, False)
    before, after = tests(read_before), tests(read_after)
    gone = sorted(name for name in before if len(before[name]) > len(after.get(name, [])))
    print(f"{checkout} {m['base']}..{m['head']}: {len(gone)} test name(s) gone")
    for name in gone:
        print(f"- {name}: was in {where(before, name)}; now in {where(after, name)}")
    if not functions:
        return True
    (before, made_before, broken_before), (after, made_after, broken_after) = (
        calls(read_before, functions), calls(read_after, functions))
    gone = sorted(n for n in before if len(before[n]) > len(after.get(n, [])))
    added = sorted(n for n in after if len(after[n]) > len(before.get(n, [])))
    moved = sorted(n for n in before if n in after and len(before[n]) == len(after[n])
                   and before[n] != after[n])
    kinds = " or ".join(f"{f}()" for f in functions)
    print(f"{checkout} {m['base']}..{m['head']}: {len(gone)} {kinds} name(s) gone, {len(moved)} moved, "
          f"{len(added)} added")
    for name in gone:
        same = [n for n in added if made_before[name] & made_after[n]]
        like = [n for n in difflib.get_close_matches(name, added, n=3, cutoff=0.6) if n not in same]
        also = "".join(f"; {kind} {', '.join(found)}" for kind, found in
                       (("added with the same other arguments:", same), ("added and spelled like it:", like)) if found)
        print(f"- gone {name}: was in {where(before, name)}; now in {where(after, name)}{also}")
    for name in moved:
        print(f"- moved {name}: was in {where(before, name)}; now in {where(after, name)}")
    for side, broken in ((m["base"], broken_before), (m["head"], broken_after)):
        for path in broken:
            print(f"- fails {path} does not parse at {side}, so its calls were not read")
    return not (broken_before or broken_after)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--path", action="append", help="folder to read, repeatable (default: tests)")
    parser.add_argument("--calls", action="append", metavar="NAME", default=[],
                        help="also read every call of NAME whose first argument is a string, repeatable")
    parser.add_argument("ranges", nargs="+", metavar="CHECKOUT=FROM..TO")
    args = parser.parse_args()
    if any(not f.isidentifier() for f in args.calls):
        sys.exit(f"--calls takes a function name: {next(f for f in args.calls if not f.isidentifier())}")
    readable = [report(spec, args.path or ["tests"], sorted(set(args.calls))) for spec in args.ranges]
    if not all(readable):
        sys.exit("a file that does not parse was not read, so the list above may miss a check it removed")


if __name__ == "__main__":
    main()
