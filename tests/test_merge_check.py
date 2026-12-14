#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/merge_check.py on real git repositories it builds in a temporary folder.

    python3 tests/test_merge_check.py

Each repository has a base branch, `main`, and a branch under review, `topic`, that merges it. The fault the
numbered-list check exists for is built from the one that failed markdownlint on l3a0/ithildin-runtime PR #694: a
clean merge left two numbered lists under one date in a Decisions section, the base's starting at 4.
"""
import importlib.util, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'merge_check.py')

failures = 0

spec = importlib.util.spec_from_file_location('merge_check', SCRIPT)
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)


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


def numbers(text):
    """Return each numbered list lists() finds, as its numbers, in the order of its first line."""
    return [[n for _, _, n in items] for _, _, found in mc.lists(text) for items in sorted(found)]


# The list reader, on strings, for each Markdown form its docstring names.
check('a ) delimiter is read', numbers('1) a\n3) b\n') == [[1, 3]])
check('a tilde fence hides a list', numbers('~~~\n1. a\n3. b\n~~~\n') == [])
check('a fence closes only on a fence as long', numbers('````\n```\n2. x\n````\n') == [])
check('a heading inside an item does not end the list', numbers('1. a\n\n   ## inner\n2. b\n') == [[1, 2]])
check('a bullet at the list\'s indent ends it', numbers('1. a\n- b\n2. c\n') == [[1], [2]])
check('a line indented four past a paragraph is not an item', numbers('para\n\n    5. x\n') == [])
check('a list of ones is fine', mc.bad_numbers([(1, 0, 1), (2, 0, 1), (3, 0, 1)]) is None)
check('a list starting at 0 is fine', mc.bad_numbers([(1, 0, 0), (2, 0, 1), (3, 0, 2)]) is None)
check('a list starting at 2 starts at 2', mc.bad_numbers([(1, 0, 2), (2, 0, 3)]) == 'starts at 2')
check('extra spaces after a marker move the content column',
      numbers('1.    a\n   2. b\n') == [[1, 2]])
check('CRLF closes a fence', numbers('# H\r\n\r\n```\r\ncode\r\n```\r\n\r\n1. a\r\n3. b\r\n') == [[1, 3]])
check('a numbered line inside a paragraph is text', numbers('The owner ruled in\n2026. Then more.\n') == [])
check('a numbered line that wraps inside an item is text', numbers('8. an order apart from item\n   9. more\n') == [[8]])
check('a paragraph line numbered 1 still starts a list', numbers('text\n1. a\n2. b\n') == [[1, 2]])
check('a fence indented four is code', numbers('# H\n\n    ```\n1. a\n3. b\n') == [[1, 3]])
check('a fence indented three is a fence', numbers('   ```\n\n1. a\n3. b\n   ```\n') == [])
check('a fence counts its indent from the item\'s content',
      numbers('10. a\n\n    ```\n\n    1. x\n    3. y\n    ```\n11. b\n') == [[10, 11]])
check('a numbered line 0 inside a paragraph is text', numbers('text\n0. a\n2. b\n') == [])
try:
    mc.git(os.path.join(HERE, 'no-such-folder'), 'status')
    check('a failed git command stops', False)
except SystemExit as e:
    check('a failed git command stops', 'failed in' in str(e))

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
    escaped = repository(root, 'escaped', {'c\x1bd.txt': 'one\n', 'tests/test_a.py': TESTS}, {'c\x1bd.txt': 'branch\n'},
                         {'c\x1bd.txt': 'main\n'}, resolve={'c\x1bd.txt': 'both\n'})
    code2, out2 = run(escaped)
    check('a conflicted file name is escaped', '- resolved by hand: c\\x1bd.txt' in out2 and '\x1b' not in out2)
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

    # A base list the merge touched next to one it did not: only the touched one is read.
    near_base = '# N\n\n## Steps\n\n5. kept on purpose\n6. as is\n\nmiddle\n\n\n\n1. a\n'
    near = repository(root, 'near', {'n.md': near_base, 'tests/test_a.py': TESTS, 'o.md': '# O\n'},
                      {'o.md': '# O\n\nb\n'}, {'n.md': near_base.replace('1. a\n', '1. a\n3. c\n')})
    code, out = run(near)
    lists = section(out, 'numbered lists')
    check('a list the merge did not touch is not read', 'starts at 5' not in lists)
    check('a touched list beside it is read', '- restart n.md:12 under ## Steps: a list goes from 1 to 3 at line 13' in lists)

    # File names and lines a diff header would garble, a deleted file, a .markdown file, and --base.
    odd_base = {'a b.md': '# A\n\n1. a\n\n\n\nend\n', 'del.md': '# D\n', 'x.markdown': '# X\n\n1. a\n',
                'z.md': '# Z\n\n1. a\n', 'tests/test_a.py': TESTS, 'o.txt': 'o\n',
                'two.txt': ''.join(f'line {i}\n' for i in range(1, 11)), 'a.txt': 'a\n', '[a].txt': 'b\n',
                'ins.txt': ''.join(f'line {i}\n' for i in range(1, 11)),
                'del.txt': ''.join(f'line {i}\n' for i in range(1, 11))}
    odd = repository(root, 'odd', odd_base, {'o.txt': 'branch\n'},
                     {'a b.md': '# A\n\n1. a\n3. b\n\n\n\nend\n', 'del.md': None,
                      'x.markdown': '# X\n\n1. a\n4. b\n', 'z.md': '# Z\n\n1. a\n++ in progress\n3. c\n',
                      'two.txt': ''.join(f'line {i}\n' for i in range(1, 11)).replace('line 2\n', 'changed 2\n')
                      .replace('line 9\n', 'line 9\nin progress late\n'),
                      'a.txt': 'a in progress\n', '[a].txt': 'b changed\n',
                      'ins.txt': ''.join(f'line {i}\n' for i in range(1, 11)).replace('line 1\n', 'line 1\nin progress inserted\n')
                      .replace('line 6\n', 'in progress six\n'),
                      'del.txt': ''.join(f'line {i}\n' for i in range(1, 11)).replace('line 2\n', '')
                      .replace('line 8\n', 'line 8\nin progress after a deletion\n')})
    git(odd, 'config', 'diff.dstPrefix', 'new/')
    git(odd, 'config', 'diff.srcPrefix', 'old/')
    code, out = run(odd, '--term', 'in progress', '--base', 'main')
    lists = section(out, 'numbered lists')
    check('a deleted Markdown file is skipped', code == 0 and 'del.md' not in lists)
    check('a file name with a space is read', '- restart a b.md:3 under # A: a list goes from 1 to 3 at line 4' in lists)
    check('a .markdown file is read', '- restart x.markdown:3 under # X: a list goes from 1 to 4 at line 4' in lists)
    terms = section(out, 'terms')
    check('a line starting ++ is a line', '- z.md:4 [in progress] ++ in progress' in terms)
    check('a second hunk in a file keeps its line number', '- two.txt:10 [in progress] in progress late' in terms)
    check('an insertion before a changed line keeps both line numbers',
          '- ins.txt:2 [in progress] in progress inserted' in terms and '- ins.txt:7 [in progress] in progress six' in terms)
    check('a deletion before an insertion keeps the line number',
          '- del.txt:8 [in progress] in progress after a deletion' in terms)
    check('a file name a glob would match reads only itself', '- a.txt:1 [in progress]' in terms and '[a].txt' not in terms)
    check('diff prefixes set in config change nothing', '3 list(s) flagged in 4 Markdown file(s)' in lists)
    code, out = run(odd, '--base', 'topic^1')
    check('a --base that is not the second parent stops', code == 1 and 'is not the merge\'s second parent' in out)

    # A split between one-item lists, and a bad list the branch added in a section the base did not touch.
    side_base = '# S\n\n## D\n\n1. a\n\nmid\n\n\n\nend\n\n## B\n\nb\n'
    sides = repository(root, 'sides', {'s.md': side_base, 'tests/test_a.py': TESTS},
                       {'s.md': side_base.replace('1. a\n', '1. a branch\n').replace('b\n', 'b\n\n1. x\n3. y\n')},
                       {'s.md': side_base.replace('end\n', 'end\n\n1. m\n')})
    code, out = run(sides)
    lists = section(out, 'numbered lists')
    check('a split names a one-item list by its line', '- split s.md:5 under ## D: 2 numbered lists, at line 5, line 13' in lists)
    check('a bad list in a section the base did not touch is not read', '## B' not in lists)

    # A list that holds only the branch's lines, in a section the base touched.
    only_base = '# B\n\n## Steps\n\nintro\n\n\n\nend\n'
    only = repository(root, 'only', {'b.md': only_base, 'tests/test_a.py': TESTS},
                      {'b.md': only_base.replace('intro\n', 'intro\n\n1. x\n3. y\n')},
                      {'b.md': only_base.replace('end\n', 'end, from the base\n')})
    code, out = run(only)
    check('a list holding only the branch\'s lines is read',
          '- restart b.md:7 under ## Steps: a list goes from 1 to 3 at line 8' in section(out, 'numbered lists'))

    # A file one side changed and the other deleted, kept as git keeps it: no markers.
    kept = os.path.join(root, 'kept')
    os.mkdir(kept)
    git(kept, 'init', '-q', '-b', 'main')
    commit(kept, {'a.txt': 'one\n', 'tests/test_a.py': TESTS})
    git(kept, 'checkout', '-q', '-b', 'topic')
    k_ours = commit(kept, {'a.txt': 'branch\n'})
    git(kept, 'checkout', '-q', 'main')
    k_theirs = commit(kept, {'a.txt': None})
    k_built = subprocess.run(['git', '-C', kept, 'merge-tree', '--write-tree', k_ours, k_theirs], capture_output=True,
                             text=True).stdout.split('\n')[0]
    k_merged = git(kept, 'commit-tree', k_built, '-p', k_ours, '-p', k_theirs, '-m', 'm')
    code, out = run(kept, '--merge', k_merged)
    check('a modify and delete conflict kept as git keeps it is named', "- git's result kept: a.txt" in section(out, 'tree'))
    check('a matching tree with a conflict names the count',
          'matches git merge-tree of the two parents, which could not merge 1 file(s)' in section(out, 'tree')
          and 'differs' not in section(out, 'tree'))
    check('a modify and delete conflict holds no markers, so it exits 0', code == 0 and 'markers committed' not in out)

    # A merge with a content conflict left marked, one resolved, and a modify and delete conflict kept.
    mixed = os.path.join(root, 'mixed')
    os.mkdir(mixed)
    git(mixed, 'init', '-q', '-b', 'main')
    commit(mixed, {'a.txt': 'one\n', 'b.txt': 'one\n', 'c.txt': 'one\n', 'd.txt': 'one\n', 'e.txt': 'one\n',
                   '.gitattributes': 'e.txt conflict-marker-size=10\n', 'tests/test_a.py': TESTS})
    git(mixed, 'checkout', '-q', '-b', 'topic')
    commit(mixed, {'a.txt': 'branch\n', 'b.txt': 'branch\n', 'c.txt': 'branch\n', 'd.txt': 'branch\n',
                   'e.txt': 'branch\n'})
    git(mixed, 'checkout', '-q', 'main')
    commit(mixed, {'a.txt': 'main\n', 'b.txt': 'main\n', 'c.txt': None, 'd.txt': None, 'e.txt': 'main\n'})
    git(mixed, 'checkout', '-q', 'topic')
    git(mixed, 'merge', '-q', '--no-edit', 'main', ok=True)
    write(mixed, {'b.txt': 'both\n  <<<<<<< indented, not a marker\n<<<<<<<<no space, not a marker\n<<<<<< six, not a marker\n'})
    os.remove(os.path.join(mixed, 'd.txt'))
    git(mixed, 'add', '-A')
    git(mixed, 'commit', '-q', '--no-edit')
    code, out = run(mixed)
    tree = section(out, 'tree')
    check('a marked file beside resolved ones is named', '- conflict markers committed: a.txt' in tree)
    check('a resolved file beside a marked one is resolved by hand', '- resolved by hand: b.txt' in tree)
    check('a kept file beside a marked one keeps its label', "- git's result kept: c.txt" in tree)
    check('a conflicted file the merge deleted is resolved by hand', '- resolved by hand: d.txt' in tree)
    check('a marker of a wider size is still a marker', '- conflict markers committed: e.txt' in tree)
    check('a marked file beside resolved ones exits 1', code == 1 and '## not checked' in out)

    # A merge that committed git's conflict markers as merge-tree writes them.
    marked = os.path.join(root, 'marked')
    os.mkdir(marked)
    git(marked, 'init', '-q', '-b', 'main')
    commit(marked, {'a.txt': 'one\n', 'tests/test_a.py': TESTS})
    git(marked, 'checkout', '-q', '-b', 'topic')
    ours = commit(marked, {'a.txt': 'branch\n'})
    git(marked, 'checkout', '-q', 'main')
    theirs = commit(marked, {'a.txt': 'main\n'})
    built = subprocess.run(['git', '-C', marked, 'merge-tree', '--write-tree', ours, theirs], capture_output=True,
                           text=True).stdout.split('\n')[0]
    merged = git(marked, 'commit-tree', built, '-p', ours, '-p', theirs, '-m', 'm')
    code, out = run(marked, '--merge', merged)
    check('committed conflict markers are named', '- conflict markers committed: a.txt' in section(out, 'tree'))
    check('committed conflict markers exit 1 after the report', code == 1 and '## not checked' in out)

    # Not a merge, and a removed_tests failure.
    code, out = run(clean, '--merge', 'HEAD^1')
    check('a commit with one parent stops', code == 1 and 'has 1 parent(s), so it is not a merge' in out)
    code, out = run(clean, '--path', 'no-such-folder')
    check('a removed_tests failure exits 1 after the report', code == 1 and '## numbered lists' in out
          and 'removed_tests.py exited 1' in out)
    check('a removed_tests failure prints its message', 'no-such-folder' in section(out, 'removed tests'))
    code, out = run(clean, '--merge', 'no-such-commit')
    check('a commit that does not exist stops', code == 1 and 'is not a commit' in out)

sys.exit(1 if failures else 0)
