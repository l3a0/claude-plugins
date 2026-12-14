#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/merge_check.py on real git repositories it builds in a temporary folder.

    python3 tests/test_merge_check.py

Each repository has a base branch, `main`, and a branch under review, `topic`, that merges it. The fault the
numbered-list check exists for is built from the one that failed markdownlint on l3a0/ithildin-runtime PR #694: a
clean merge left two numbered lists under one date in a Decisions section, the base's starting at 4.
"""
import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'merge_check.py')

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def git(repo, *args, ok=False):
    done = subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                          capture_output=True, text=True)
    if done.returncode and not ok:
        raise SystemExit(f'git {args} failed: {done.stderr}')
    return done.stdout.strip()


def write(repo, files):
    for path, text in files.items():
        full = os.path.join(repo, path)
        if text is None:
            os.remove(full)
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as f:
            f.write(text)


def commit(repo, files):
    write(repo, files)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', 'c')
    return git(repo, 'rev-parse', 'HEAD')


def run(repo, *args):
    done = subprocess.run([sys.executable, '-I', SCRIPT, '--checkout', repo, *args], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def section(out, name):
    """Return the lines under `## name` up to the next `## ` line."""
    lines = out.split('\n')
    start = lines.index('## ' + name) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith('## ')), len(lines))
    return '\n'.join(lines[start:end])


def repository(root, name, base, branch, main, merge_edit=None, resolve=None):
    """Build a repository whose `topic` branch merges `main`, and return its folder.

    base, branch and main are dicts of files. merge_edit adds files to the merge commit. resolve gives the files
    written after a conflicted merge.
    """
    repo = os.path.join(root, name)
    os.mkdir(repo)
    git(repo, 'init', '-q', '-b', 'main')
    commit(repo, base)
    git(repo, 'checkout', '-q', '-b', 'topic')
    commit(repo, branch)
    git(repo, 'checkout', '-q', 'main')
    commit(repo, main)
    git(repo, 'checkout', '-q', 'topic')
    git(repo, 'merge', '-q', '--no-ff', '--no-edit', 'main', ok=resolve is not None)
    if resolve is not None or merge_edit:
        write(repo, {**(resolve or {}), **(merge_edit or {})})
        git(repo, 'add', '-A')
        git(repo, 'commit', '-q', '--amend', '--no-edit') if resolve is None else git(repo, 'commit', '-q', '--no-edit')
    return repo


TESTS = '''def check(name, cond):
    pass


def test_kept():
    check('kept check', True)


def test_cut_on_main():
    check('cut check', True)
'''

DECISIONS_BASE = '''# Design

## Decisions

### 2026-12-12

1. Older entry.

### 2026-12-13

Entries of this date.

1. First entry.

Context the base keeps.

Another line of context.

The end of the date.

## Later

Text.
'''
DECISIONS_BRANCH = DECISIONS_BASE.replace('1. First entry.\n', '1. First entry.\n2. Branch two.\n3. Branch three.\n')
DECISIONS_MAIN = DECISIONS_BASE.replace('The end of the date.\n',
                                        'The end of the date.\n\n2. Main two.\n3. Main three.\n')

GUIDE = '''# Guide

## Untouched

1. one
3. three

## Steps

```text
4. inside a fence
```

1. only
1. ones
1. here

Body.
'''

with tempfile.TemporaryDirectory() as root:
    # A clean merge: the base removes a test and a check, adds a line holding a term, and changes a file the
    # branch also changed. The Decisions section ends up with two numbered lists under one date.
    base = {'tests/test_a.py': TESTS, 'docs/design.md': DECISIONS_BASE, 'docs/guide.md': GUIDE,
            'shared.txt': 'top\n\n\nmiddle\n\n\nbottom\n', 'only_main.txt': 'x\n', 'only_branch.txt': 'x\n'}
    branch = {'docs/design.md': DECISIONS_BRANCH, 'shared.txt': 'top branch\n\n\nmiddle\n\n\nbottom\n',
              'only_branch.txt': 'y paper-vm reviewer\n'}
    main = {'tests/test_a.py': TESTS.split('\n\ndef test_cut_on_main')[0] + '\n',
            'docs/design.md': DECISIONS_MAIN, 'docs/guide.md': GUIDE.replace('Body.\n', 'Body.\n\nMore body.\n'),
            'shared.txt': 'top\n\n\nmiddle\n\n\nbottom main\nThe Paper-VM Reviewer is still in progress.\n',
            'only_main.txt': 'y\nterm\x1b[2Kescape here\n'}
    clean = repository(root, 'clean', base, branch, main)
    code, out = run(clean, '--term', 'paper-vm reviewer', '--term', 'in progress', '--term', 'escape here',
                    '--calls', 'check')
    check('a clean merge exits 0', code == 0)
    check('the header names the two parents and their common commit', out.startswith('merge ') and 'common commit' in out)
    tree = section(out, 'tree')
    check('a clean merge matches merge-tree', 'matches git merge-tree' in tree and 'differs' not in tree)
    removed = section(out, 'removed tests')
    check('removed tests lists the test the base cut', '- test_cut_on_main: was in tests/test_a.py' in removed)
    check('removed tests passes --calls on', "- gone check('cut check')" in removed)
    check('removed tests keeps a test both still hold', 'test_kept' not in removed)
    sides = section(out, 'both sides')
    check('both sides counts the two files', sides.startswith('2 file(s) changed on both'))
    check('both sides lists a file both changed', '- shared.txt' in sides and '- docs/design.md' in sides)
    check('both sides leaves out a file one side changed', 'only_main.txt' not in sides and 'only_branch' not in sides)
    terms = section(out, 'terms')
    check('terms finds a base line by term with case ignored',
          '- shared.txt:8 [paper-vm reviewer, in progress] The Paper-VM Reviewer is still in progress.' in terms)
    check('terms reads only the base side', 'only_branch.txt' not in terms)
    check('terms counts its hits', terms.startswith('2 line(s) the base added hold a term'))
    check('terms escapes a control character', 'term\\x1b[2Kescape here' in terms and '\x1b' not in out)
    lists = section(out, 'numbered lists')
    check('numbered lists flags the base list that starts at 2 under the date',
          '- restart docs/design.md:23 under ### 2026-12-13: a list starts at 2' in lists)
    check('numbered lists flags two lists under the date',
          '- split docs/design.md:13 under ### 2026-12-13: 2 numbered lists, at lines 13 to 15, lines 23 to 24, with lines from the base in one and from the branch in another' in lists)
    check('numbered lists leaves alone a section the merge did not touch', 'Untouched' not in lists)
    check('numbered lists leaves alone a fence and a list of ones', 'Steps' not in lists)
    check('numbered lists leaves alone a date the merge did not touch', '2026-12-12' not in lists)
    check('numbered lists counts what it flagged', '2 list(s) flagged in 2 Markdown file(s)' in lists)
    check('not checked names stale prose', 'prose that is now false' in section(out, 'not checked'))

    code, out = run(clean)
    check('with no term no line is searched', 'no --term given' in section(out, 'terms'))

    # A conflict resolved by hand, and another file edited inside the merge commit.
    conflict = repository(root, 'conflict', {'a.txt': 'one\n', 'b.txt': 'b\n', 'tests/test_a.py': TESTS},
                          {'a.txt': 'branch\n'}, {'a.txt': 'main\n'},
                          resolve={'a.txt': 'both\n'}, merge_edit={'b.txt': 'edited in the merge\n'})
    code, out = run(conflict)
    tree = section(out, 'tree')
    check('a conflict exits 0', code == 0)
    check('a hand resolution differs from merge-tree', 'differs from git merge-tree' in tree and '2 file(s)' in tree)
    check('a conflicted file is resolved by hand', '- resolved by hand: a.txt' in tree)
    check('another edit is changed in the merge', '- changed in the merge: b.txt' in tree)
    check('a conflicted file is not also changed in the merge', 'changed in the merge: a.txt' not in tree)

    # A clean merge whose list the session renumbered by hand inside the merge commit.
    renumbered = repository(root, 'renumbered', base, branch, main,
                            merge_edit={'docs/design.md': DECISIONS_BRANCH.replace(
                                'The end of the date.\n', 'The end of the date.\n\n4. Main two.\n5. Main three.\n')})
    code, out = run(renumbered)
    check('a list renumbered in the merge is changed in the merge',
          '- changed in the merge: docs/design.md' in section(out, 'tree'))
    check('a list renumbered in the merge still starts at 4',
          'a list starts at 4' in section(out, 'numbered lists'))

    # One list whose numbers repeat after the merge joins two sides' items.
    joined_base = '# J\n\n## Steps\n\n1. a\n2. b\n\n\n\n\nend\n'
    joined = repository(root, 'joined', {'j.md': joined_base, 'tests/test_a.py': TESTS},
                        {'j.md': joined_base.replace('2. b\n', '2. b\n3. branch\n')},
                        {'j.md': joined_base.replace('\n\n\n\nend\n', '\n\n\n\nend\n\n3. main\n')})
    code, out = run(joined)
    check('a base list that carries on the numbers of a list above it is a restart',
          '- restart j.md:14 under ## Steps: a list starts at 3' in section(out, 'numbered lists'))
    repeat_base = '# R\n\n## Steps\n\n1. a\n\nmore\n'
    repeat = repository(root, 'repeat', {'r.md': repeat_base, 'tests/test_a.py': TESTS},
                        {'r.md': repeat_base.replace('1. a\n', '1. a\n2. b\n')},
                        {'r.md': repeat_base.replace('more\n', 'more\n\nother\n')}, merge_edit={
                            'r.md': '# R\n\n## Steps\n\n1. a\n2. b\n2. c\n\nmore\n\nother\n'})
    code, out = run(repeat)
    check('a list that repeats a number is a restart',
          '- restart r.md:5 under ## Steps: a list goes from 2 to 2 at line 7' in section(out, 'numbered lists'))

    # Two lists under one heading, both the base's own, are no split. A long line is cut around its term.
    two_base = '# T\n\n## Steps\n\n1. a\n\nmiddle\n\n1. b\n\nend\n'
    own = repository(root, 'own', {'t.md': two_base, 'tests/test_a.py': TESTS, 'other.md': '# O\n'},
                     {'other.md': '# O\n\nbranch\n'},
                     {'t.md': two_base.replace('1. a\n', '1. a\n2. aa\n').replace('1. b\n', '1. b\n2. bb\n'),
                      'long.txt': 'x' * 300 + ' needle ' + 'y' * 300 + '\n'})
    code, out = run(own, '--term', 'NEEDLE')
    check('two lists of the base alone are no split', 'split' not in section(out, 'numbered lists'))
    check('the section the base changed is still read', '0 list(s) flagged in 1 Markdown file(s)' in out)
    hit = next(line for line in section(out, 'terms').split('\n') if line.startswith('- long.txt:1'))
    check('a long line is cut around its term', 'needle' in hit and hit.count('x') < 100 and hit.count('y') < 160
          and '...x' in hit and hit.endswith('y...'))

    # One list, with a list nested in it, that holds lines from both sides is no split. A line that carries on an
    # item's paragraph without indent keeps the list open.
    nested_base = ('# N\n\n## Steps\n\n1. top\n\n   1. sub one\n   2. sub two\n   3. sub three\n   4. sub four\n'
                   '2. second\ncarried on lazily\n3. third\n')
    nested = repository(root, 'nested', {'n.md': nested_base, 'tests/test_a.py': TESTS},
                        {'n.md': nested_base.replace('1. top\n', '1. top branch\n')},
                        {'n.md': nested_base.replace('4. sub four\n', '4. sub four main\n')})
    code, out = run(nested)
    lists = section(out, 'numbered lists')
    check('one list holding both sides, with a nested list, is no split', 'split' not in lists)
    check('a lazy line keeps a list open', 'restart' not in lists and '0 list(s) flagged in 1' in lists)

    # A merge of three parents.
    octopus = os.path.join(root, 'octopus')
    os.mkdir(octopus)
    git(octopus, 'init', '-q', '-b', 'main')
    commit(octopus, {'a.txt': 'a\n', 'tests/test_a.py': TESTS})
    for name in ('one', 'two'):
        git(octopus, 'checkout', '-q', '-b', name, 'main')
        commit(octopus, {name + '.txt': name + '\n'})
    git(octopus, 'checkout', '-q', 'main')
    commit(octopus, {'main.txt': 'main\n'})
    git(octopus, 'merge', '-q', '--no-edit', 'one', 'two')
    code, out = run(octopus)
    check('a merge of three parents stops', code == 1 and 'has 3 parent(s), so it is not a merge' in out)

    # Not a merge, and a removed_tests failure.
    code, out = run(clean, '--merge', 'HEAD^1')
    check('a commit with one parent stops', code == 1 and 'has 1 parent(s), so it is not a merge' in out)
    code, out = run(clean, '--path', 'no-such-folder')
    check('a removed_tests failure exits 1 after the report', code == 1 and '## numbered lists' in out
          and 'removed_tests.py exited 1' in out)
    code, out = run(clean, '--merge', 'no-such-commit')
    check('a commit that does not exist stops', code == 1 and 'is not a commit' in out)

sys.exit(1 if failures else 0)
