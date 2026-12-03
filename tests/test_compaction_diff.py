#!/usr/bin/env python3
"""Tests for skills/decompose-problem/scripts/compaction_diff.py on bodies it writes to a temporary folder.

    python3 tests/test_compaction_diff.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'decompose-problem', 'scripts', 'compaction_diff.py')

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def run(before, after, *args, stdin=None):
    """Write both bodies, run the script on them, and return (exit code, stdout, stderr)."""
    with tempfile.TemporaryDirectory() as root:
        paths = []
        for name, text in (('before.md', before), ('after.md', after)):
            path = os.path.join(root, name)
            if text is not None:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(text)
            paths.append(path)
        argv = [sys.executable, SCRIPT, *paths, *args]
        if stdin is not None:
            argv = [sys.executable, SCRIPT, paths[0], '-', *args]
        done = subprocess.run(argv, capture_output=True, text=True, input=stdin)
    return done.returncode, done.stdout, done.stderr


def section(out, kind):
    """Return the lines the script printed under one kind, its summary line included."""
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(kind + ':'))
    end = start + 1
    while end < len(lines) and lines[end].startswith('  '):
        end += 1
    return lines[start:end]


BODY = """## Why

The `ShadowRun` job decides at close-20, per l3a0/ithildin-runtime#390 and #440.
It read 1,038 rows on 2026-12-03, 12.5% of them late.
The design is at https://arc42.org/overview.

## Tests

1. Run `pytest -k shadow` twice.

```bash
gh issue view 440  # a comment, not a heading
```
"""

# 1. A lost code span fails, and the span is named under code.
code, out, _ = run(BODY, BODY.replace('`pytest -k shadow`', 'the tests'))
check('a lost code span exits 1', code == 1)
check('a lost code span is named under code', section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   pytest -k shadow'])
check('a lost code span says FAIL', 'FAIL: the after side lost 1 item(s)' in out)

# 2. A lost heading fails. This is the loss #440's loop caught on pass 6.
code, out, _ = run(BODY, BODY.replace('## Tests\n\n', ''))
check('a lost heading exits 1', code == 1)
check('a lost heading is named with its level', section(out, 'headings') == ['headings: 1 lost, 0 gained', '  lost:   ## Tests'])

# 3. A lost issue reference fails, in both the bare and the qualified form.
code, out, _ = run(BODY, BODY.replace(' and #440', ''))
check('a lost bare reference exits 1', code == 1)
check('a lost bare reference is named under refs', section(out, 'refs') == ['refs: 1 lost, 0 gained', '  lost:   #440'])
code, out, _ = run(BODY, BODY.replace('l3a0/ithildin-runtime#390 and ', ''))
check('a lost qualified reference is named under refs',
      code == 1 and section(out, 'refs') == ['refs: 1 lost, 0 gained', '  lost:   l3a0/ithildin-runtime#390'])

# 4. A clean rewrite that keeps every fact passes, and says so.
REWORDED = BODY.replace('The `ShadowRun` job decides', 'The `ShadowRun` job now decides').replace(
    'The design is at', 'The design lives at')
code, out, _ = run(BODY, REWORDED)
check('a clean rewrite exits 0', code == 0)
check('a clean rewrite reports nothing lost', 'ok: the after side lost nothing' in out and ' lost:' not in out)

# 5. Text that moved, and a second telling that was cut, are not lost.
MOVED = """## Tests

1. Run `pytest -k shadow` twice.

```bash
gh issue view 440  # a comment, not a heading
```

## Why

It read 1,038 rows on 2026-12-03, 12.5% of them late.
Per #440 and l3a0/ithildin-runtime#390, the `ShadowRun` job decides at close-20.
The design is at https://arc42.org/overview.
"""
code, out, _ = run(BODY + '\nAgain, `ShadowRun` decides at close-20 (#440).\n', MOVED)
check('moved text and a cut second telling exit 0', code == 0)
check('moved text reports nothing lost', ' lost:' not in out)

# 6. A lost number and a lost link fail, each under its own kind.
code, out, _ = run(BODY, BODY.replace(' on 2026-12-03', ''))
check('a lost date is one item under numbers',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 0 gained', '  lost:   2026-12-03'])
code, out, _ = run(BODY, BODY.replace('1,038', '1038'))
check('a number whose separators changed shows as lost and gained',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 1 gained', '  lost:   1,038', '  gained: 1038'])
code, out, _ = run(BODY, BODY.replace('The design is at https://arc42.org/overview.\n', ''))
check('a lost link is named under links',
      code == 1 and section(out, 'links') == ['links: 1 lost, 0 gained', '  lost:   https://arc42.org/overview'])
check('a lost link reports no number from inside it', section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])

# 7. A link to an issue and the owner/name#N form are one item. With --repo, so is the bare #N.
LINKED = BODY.replace('l3a0/ithildin-runtime#390', '[the plan](https://github.com/l3a0/ithildin-runtime/issues/390#issuecomment-7)')
code, out, _ = run(BODY, LINKED)
check('a reference rewritten as a link to the issue is kept', code == 0 and section(out, 'refs') == ['refs: 0 lost, 0 gained'])
check('a link to an issue is not counted under links', section(out, 'links') == ['links: 0 lost, 0 gained'])
check('a link to an issue adds no number', section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])
code, out, _ = run(BODY, BODY.replace('l3a0/ithildin-runtime#390', 'https://github.com/l3a0/ithildin-runtime/pull/390'))
check('a link to a pull request is the same item as owner/name#N', code == 0)
BARE = BODY.replace('l3a0/ithildin-runtime#390', '#390')
code, out, _ = run(BODY, BARE)
check('without --repo, a bare #N is not the qualified reference',
      code == 1 and section(out, 'refs') == ['refs: 1 lost, 1 gained', '  lost:   l3a0/ithildin-runtime#390', '  gained: #390'])
code, out, _ = run(BODY, BARE, '--repo', 'L3A0/Ithildin-Runtime')
check('with --repo, a bare #N is the qualified reference, in any case', code == 0)
code, out, _ = run(BODY, BARE, '--repo', 'l3a0/marketlake')
check('with --repo naming another repository, the bare #N stays apart', code == 1)

code, out, _ = run('Step#3 of item.html#4 holds.\n', 'Step 3 of item.html 4 holds.\n')
check('a # that follows a word or a path is no reference', code == 0 and section(out, 'refs') == ['refs: 0 lost, 0 gained'])

# 8. A fenced block's lines are code, and a comment inside one is not a heading or a number.
code, out, _ = run(BODY, BODY.replace('gh issue view 440  # a comment, not a heading\n', ''))
check('a lost line of a fenced block is named under code',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   gh issue view 440  # a comment, not a heading'])
check('a comment in a fenced block is no heading', section(out, 'headings') == ['headings: 0 lost, 0 gained'])
check('a number in a fenced block is no number', section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])
TILDE = '## Notes\n\n~~~~\n## not a heading\n```\nstill inside\n~~~~\n\nAfter the fence, 7 rows.\n'
code, out, _ = run(TILDE, '## Notes\n\nAfter the fence, 7 rows.\n')
check('a tilde fence closes only on its own kind and length',
      section(out, 'code') == ['code: 3 lost, 0 gained', '  lost:   ## not a heading', '  lost:   ```', '  lost:   still inside']
      and section(out, 'headings') == ['headings: 0 lost, 0 gained'] and section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])

# 9. Rewrapping a paragraph can move a line break into a code span, and that is not a loss.
code, out, _ = run(BODY, BODY.replace('`pytest -k shadow`', '`pytest -k\nshadow`'))
check('a code span rewrapped across a line break is kept', code == 0)
code, out, _ = run('A `span\n\nthat breaks` here.\n', 'A `span that breaks` here.\n')
check('no code span runs past a blank line', section(out, 'code') == ['code: 0 lost, 1 gained', '  gained: span that breaks'])
code, out, _ = run('Run ``a `b` c`` now.\n', 'Run ``a `b` c`` now.\n')
check('a double-backtick span holding a backtick round-trips', code == 0)
code, out, _ = run('Run ``a `b` c`` now.\n', 'Run c now.\n')
check('a double-backtick span is one item', section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   a `b` c'])

# 10. A gained item is printed and does not fail.
code, out, _ = run(BODY, BODY + '\nSee also #500.\n')
check('a gained reference exits 0', code == 0)
check('a gained reference is printed', '  gained: #500' in section(out, 'refs'))

# 11. Headings keep their level, ignore closing hashes, and a line that starts with #N is no heading.
code, out, _ = run('### Tests ###\n\n#12 is done.\n', '### Tests\n\nDone: #12.\n')
check('closing hashes do not change a heading', code == 0)
code, out, _ = run('## Tests\n', '### Tests\n')
check('a heading that changed level shows as lost and gained',
      code == 1 and section(out, 'headings') == ['headings: 1 lost, 1 gained', '  lost:   ## Tests', '  gained: ### Tests'])

# 12. Either side can be standard input, and Windows line endings read the same.
code, out, _ = run(BODY, None, stdin=BODY.replace('\n', '\r\n'))
check('the after side read from standard input, with CRLF endings, matches', code == 0)
code, out, _ = run(BODY, None, stdin=BODY.replace('## Tests\n', ''))
check('a heading lost on standard input fails', code == 1 and '  lost:   ## Tests' in out)

# 13. A file it cannot read stops it with exit 2, and so do two standard inputs.
code, out, err = run(BODY, None)
check('a missing after file exits 2', code == 2 and 'cannot read' in err)
done = subprocess.run([sys.executable, SCRIPT, '-', '-'], capture_output=True, text=True, input='')
check('two standard inputs exit 2', done.returncode == 2)

# 14. The word counts of both sides are printed.
code, out, _ = run('one two three\n', 'one two\n')
check('word counts are printed', 'words: 3 -> 2' in out)

print(f'{failures} failure(s)' if failures else 'all passed')
sys.exit(1 if failures else 0)
