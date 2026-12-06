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


def run(before, after, *args, stdin=None, stdin_first=False, env=None):
    """Write both bodies, run the script on them, and return (exit code, stdout, stderr).

    With stdin, that text is the after side, or the before side when stdin_first is set.
    """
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
            argv = [sys.executable, SCRIPT, *(('-', paths[1]) if stdin_first else (paths[0], '-')), *args]
        done = subprocess.run(argv, capture_output=True, text=True, input=stdin,
                              env=None if env is None else {**os.environ, **env})
    return done.returncode, done.stdout, done.stderr


def section(out, kind):
    """Return the lines the script printed under one kind, its summary line included."""
    lines = out.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(kind + ':')), None)
    if start is None:
        return []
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
check('a clean rewrite reports nothing lost', 'ok: the after side lost none of the five kinds' in out and ' lost:' not in out)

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
LINKED = BODY.replace('l3a0/ithildin-runtime#390', '[the plan](https://github.com/l3a0/ithildin-runtime/issues/390)')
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
check('a # that follows a word or a path is no reference', section(out, 'refs') == ['refs: 0 lost, 0 gained'])

# A link to a comment on an issue is a link as well as a reference, so dropping it while #N stays is a loss.
COMMENT = 'Builds on #12. Ruled [here](https://github.com/o/r/issues/12#issuecomment-111).\n'
code, out, _ = run(COMMENT, 'Builds on #12.\n', '--repo', 'o/r')
check('a dropped link to an issue comment is lost under links, while the reference stays',
      code == 1 and section(out, 'links') == ['links: 1 lost, 0 gained', '  lost:   https://github.com/o/r/issues/12#issuecomment-111']
      and section(out, 'refs') == ['refs: 0 lost, 0 gained'])
code, out, _ = run(COMMENT, COMMENT.replace('-111', '-999'), '--repo', 'o/r')
check('a link swapped to another comment shows as lost and gained', code == 1 and '  gained: https://github.com/o/r/issues/12#issuecomment-999' in out)
code, out, _ = run('See https://github.com/o/r/pull/7/.\n', 'See o/r#7.\n')
check('a link to an issue with only a trailing slash is the reference alone', code == 0)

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

BACKTICK_LEN = '~~~~\n~~~\n## Kept\n~~~~\n\nAfter.\n'
code, out, _ = run(BACKTICK_LEN, 'After.\n')
check('a shorter fence of the same kind does not close a fence',
      section(out, 'code') == ['code: 2 lost, 0 gained', '  lost:   ## Kept', '  lost:   ~~~'])
check('a heading inside a fence closed only by its own length is no heading', section(out, 'headings') == ['headings: 0 lost, 0 gained'])
code, out, _ = run('```\nx\n````\n\n## After\n', '## After\n')
check('a longer run of the same kind closes a fence',
      section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   x'] and section(out, 'headings') == ['headings: 0 lost, 0 gained'])
code, out, _ = run('```\nmake\n```bash\n## Kept\n```\n', '```\nmake\n```\n')
check('a fence line with an info string does not close a fence', section(out, 'headings') == ['headings: 0 lost, 0 gained'])
code, out, _ = run('```\nx\n~~~\n## Kept\n```\n', '```\nx\n```\n')
check('a fence of the other character does not close a fence', section(out, 'headings') == ['headings: 0 lost, 0 gained'])
INLINE = '```make test``` runs first.\n\n## Tests\n\nSee #12 and 3 runs, then\nmore.\n'
code, out, _ = run(INLINE, INLINE.replace('then\nmore', 'then more'))
check('a line that opens with an inline triple-backtick span is no fence', code == 0)
LISTED = '10. Apply:\n\n    ```bash\n    terraform plan\n    terraform apply -target=module.bootstrap\n    ```\n'
code, out, _ = run(LISTED, LISTED.replace('    terraform apply -target=module.bootstrap\n', ''))
check('a lost line of a fence indented under a list item is lost under code',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   terraform apply -target=module.bootstrap'])
code, out, _ = run(LISTED, 'Apply:\n\n```bash\nterraform plan\nterraform apply -target=module.bootstrap\n```\n')
check('a fence moved out of a list keeps its lines', section(out, 'code') == ['code: 0 lost, 0 gained'])
code, out, _ = run('  ```\n  root:\n    key: 1\n  ```\n', '  ```\n  root:\n  key: 1\n  ```\n')
check('a change of nesting inside a fence is a loss', code == 1 and '  lost:     key: 1' in out)

# 9. Rewrapping a paragraph can move a line break into a code span, and that is not a loss.
code, out, _ = run(BODY, BODY.replace('`pytest -k shadow`', '`pytest -k\nshadow`'))
check('a code span rewrapped across a line break is kept', code == 0)
code, out, _ = run('A `span\n\nthat breaks` here.\n', 'A `span that breaks` here.\n')
check('no code span runs past a blank line', section(out, 'code') == ['code: 0 lost, 1 gained', '  gained: span that breaks'])
code, out, _ = run('Run ``a `b` c`` now.\n', 'Run ``a `b` c`` now.\n')
check('a double-backtick span holding a backtick round-trips', code == 0)
code, out, _ = run('Run ``a `b` c`` now.\n', 'Run c now.\n')
check('a double-backtick span is one item', section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   a `b` c'])

# Numbers are whole words, with sign, suffix and letters, and a number that opens a line is its own item, kept with its dot.
for before, after, lost in (('It is 12.5% late.', 'It is 12.5 late.', '12.5%'),
                            ('Fires at close-20.', 'Fires at close+20.', 'close-20'),
                            ('Moved by -0.5%.', 'Moved by 0.5%.', '-0.5%'),
                            ('It used 18.3M tokens.', 'It used 18.3k tokens.', '18.3M'),
                            ('Read at 4af721b.', 'Read at 4bf721b.', '4af721b')):
    code, out, _ = run(before + '\n', after + '\n')
    check(f'{lost} changed is lost whole under numbers', code == 1 and f'  lost:   {lost}' in section(out, 'numbers'))
code, out, _ = run('Rows: (1,038), and #440\'s 3.\n', 'Rows: 1,038 and #440 3\n')
check('punctuation around a number and a trailing \'s are trimmed', code == 0)
code, out, _ = run('Rule 9\'s check holds.\n', 'Rule 9 holds.\n')
check('a number with a trailing \'s is the same number', code == 0)
code, out, _ = run('About ~3 days.\n', 'About \\~3 days.\n')
check('an escaped tilde is the same number', code == 0)
code, out, _ = run('About ~3 days.\n', 'About 3 days.\n')
check('a dropped approximately tilde is lost', code == 1 and '  lost:   ~3' in out)
code, out, _ = run('See [step 3](https://example.com/x) and ![fig 2](https://example.com/y.png).\n',
                   'See step 3 (https://example.com/x) and fig 2 (https://example.com/y.png).\n')
check('link text holding a number keeps the number whole', code == 0)
code, out, _ = run('Wait\n3. days is the limit.\n', 'Wait days is the limit.\n')
check('a number a hard wrap put at the start of a line is its own item, kept with its dot',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 0 gained', '  lost:   3.'])
code, out, _ = run('1. a\n2. b\n\nAfter it, wait\n3. days.\n', '1. a\n2. b\n\nAfter it, wait days.\n')
check('a number a hard wrap put at the start of a line after a list still counts', code == 1 and '  lost:   3.' in out)
STEPS = '1. Fetch.\n2. Rewrite.\n3. Check.\n4. Push.\n5. Post.\n\nThe broker retries 3 times.\n'
code, out, _ = run(STEPS, '1. Fetch and rewrite.\n2. Check, push and post.\n\nThe broker retries 3 times.\n')
check('merging numbered list items shows the markers it dropped as lost',
      code == 1 and section(out, 'numbers') == ['numbers: 3 lost, 0 gained', '  lost:   3.', '  lost:   4.', '  lost:   5.'])
code, out, _ = run('Steps:\n\n1. a\n   more of a\n2. b\n3. c\n', 'Steps:\n\n- a, more of a\n- b\n- c\n')
check('bulleting a numbered list shows every marker as lost',
      code == 1 and section(out, 'numbers') == ['numbers: 3 lost, 0 gained', '  lost:   1.', '  lost:   2.', '  lost:   3.'])
code, out, _ = run(STEPS, STEPS.replace('\nThe broker retries 3 times.\n', ''))
check('a number lost from the prose is reported while a list marker of the same value stays',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 0 gained', '  lost:   3'])
code, out, _ = run('3. Fetch.\n4. Store.\n5. Post.\n', '1. Fetch.\n2. Store.\n3. Post.\n')
check('renumbering a list shows the markers it dropped as lost and the new ones as gained',
      code == 1 and section(out, 'numbers') == ['numbers: 2 lost, 2 gained', '  lost:   4.', '  lost:   5.', '  gained: 1.', '  gained: 2.'])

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

code2, out2, _ = run('```\nx\n```\n\n' + BODY, None, stdin=('```\nx\n```\n\n' + BODY).replace('\n', '\r\n'))
check('a fence read from standard input with CRLF endings closes, so the heading after it is kept', code2 == 0)

# 13. A file it cannot read, or an empty side, stops it with exit 2, and so do two standard inputs.
code, out, err = run(BODY, None)
check('a missing after file exits 2', code == 2 and 'cannot read' in err)
with tempfile.TemporaryDirectory() as root:
    bad = os.path.join(root, 'bad.md')
    with open(bad, 'wb') as f:
        f.write(b'\xff\xfe## Tests\n')
    done = subprocess.run([sys.executable, SCRIPT, bad, bad], capture_output=True, text=True)
check('a file that is not UTF-8 exits 2', done.returncode == 2 and 'cannot read' in done.stderr)
code, out, err = run('', BODY)
check('an empty before side exits 2', code == 2 and 'is empty' in err)
code, out, err = run(BODY, ' \n\n')
check('a blank after side exits 2', code == 2 and 'is empty' in err)
code, out, err = run(BODY, None, stdin='')
check('an empty standard input exits 2', code == 2 and 'is empty' in err)
done = subprocess.run([sys.executable, SCRIPT, '-', '-'], capture_output=True, text=True, input='')
check('two standard inputs exit 2', done.returncode == 2)
code, out, err = run(BODY, 'x' * 262144 + '\n')
check('a side longer than 262,144 characters exits 2', code == 2 and 'more than 262,144 characters' in err and out == '')
code, out, err = run(BODY, 'x' * 262144)
check('a side of exactly 262,144 characters is read', code == 1 and err == '')
code, out, err = run(BODY, None, stdin=('x' * 99 + '\r\n') * 2600)
check('the size limit counts a Windows line ending as one character', code == 1 and err == '')

import importlib.util
import io
import contextlib
spec = importlib.util.spec_from_file_location('compaction_diff', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with tempfile.TemporaryDirectory() as root:
    path = os.path.join(root, 'body.md')
    with open(path, 'w') as f:
        f.write(BODY)
    def broken(text, home=None):
        raise RuntimeError('boom')
    real = module.collect
    with contextlib.redirect_stdout(io.StringIO()) as printed, contextlib.redirect_stderr(io.StringIO()):
        try:
            healthy = module.main([path, path])
        except SystemExit as stop:
            healthy = stop.code
    check('called in-process on two equal bodies, the script exits 0', healthy == 0 and 'ok:' in printed.getvalue())
    module.collect = broken
    with contextlib.redirect_stdout(io.StringIO()) as printed, contextlib.redirect_stderr(io.StringIO()):
        try:
            status = module.main([path, path])
        except SystemExit as stop:
            status = stop.code
    module.collect = real
check('an error inside the script exits 2 and prints no verdict', status == 2 and printed.getvalue() == '')

# 14. The word counts of both sides are printed.
code, out, _ = run('one two three\n', 'one two\n')
check('word counts are printed', 'words: 3 -> 2' in out)

# 15. Control characters in an item are printed as escapes, not sent to the terminal.
code, out, _ = run('Run `x\x1b]52;c;ZmFrZQ==\x07y` now.\n', 'Run it now.\n')
check('a control character in a lost item prints as an escape', '\x1b' not in out and '\\x1b' in out)

# 16. Hostile input stays fast: a long heading line, and long runs of dots before a #.
import time
for name, text in (('a heading line of 65,000 spaces', '# a' + ' ' * 65000 + 'b\n'),
                   ('65,000 dots and dashes before #1', '.-' * 32500 + '#1\n'),
                   ('a long run of name characters before many #N', 'a' * 30000 + '/b#1' * 5000 + '\n')):
    started = time.monotonic()
    run(text, 'x\n')
    check(f'{name} takes under 3 seconds', time.monotonic() - started < 3)

# 17. Every number at the start of a line counts, wherever it sits.
for name, number, before, after in (
        ('a wrapped line inside a numbered item', '30.', '1. The cap is\n   30. The floor is 5.\n', '1. The cap is 40. The floor is 5.\n'),
        ('a wrapped line inside a bullet', '30.', '- The cap is\n  30. The floor is 5.\n', '- The cap is 40. The floor is 5.\n'),
        ('a line after a heading that closed a list', '42.', '1. a\n## Results\nThe rate fell to\n42. percent.\n', '1. a\n## Results\nThe rate fell to percent.\n'),
        ('a line that starts with a code span', '7', '1. Set\n`max_retries` 7. Then rerun.\n', '1. Set\n`max_retries` Then rerun.\n'),
        ('a line of an indented code block', '12.', 'Config:\n\n    12. retries max\n', 'Config:\n\n    retries max\n'),
        ('a code block indented under a list item', '12.', '1. a\n\n       12. x\n', '1. a\n\n       x\n'),
        ('a paragraph under a heading that closed a list', '42.', '- a\n## H\n  text\n 42. x\n', '- a\n## H\n  text\n x\n'),
        ('a line that ran on from a bullet', '42.', '- item two\nThe rate fell to\n42. percent\n', '- item two\nThe rate fell to percent\n'),
        ('a line that ran on from an item without its indent', '2.', '1. a long item\nwrapped lazily\n2. next\n', '1. a long item wrapped lazily, next\n'),
        ('raw HTML that opens a details block', '2.', 'Steps:\n1. Fetch\n<details>\n2. Store 40 rows\n</details>\n', 'Steps:\n1. Fetch\n<details>\n3. Store 40 rows\n</details>\n'),
        ('a pre block across a blank line', '3.', '<pre>\nrun one\n\n3. retries left\n</pre>\n', '<pre>\nrun one\n\nretries left\n</pre>\n'),
        ('raw HTML that holds a fence', '12.', '<details>\n<summary>Log</summary>\n```\nlog\n```\n12. sessions failed\n</details>\n', '<details>\n<summary>Log</summary>\n```\nlog\n```\nsessions failed\n</details>\n'),
        ('a list right after a fence', '3.', '```\nx\n```\n2. Second\n3. Third\n', '```\nx\n```\n2. Second and third\n'),
        ('a nested list', '2.', '1. a\n\n   1. sub\n   2. sub2\n2. b\n', '1. a, sub, sub2, b\n'),
        ('an empty 1. that ends a paragraph', '1.', 'The factor was\n1.\n', 'The factor was\n')):
    code, out, _ = run(before, after)
    check(f'a number lost from {name} is reported', code == 1 and '  lost:   ' + number in section(out, 'numbers'))
code, out, _ = run('Run `a\n3.\nb` then `rm -rf /tmp/x` now.\n', 'Run `a\n3.\nb` then `rm -rf /tmp/y` now.\n')
check('a line holding only a number does not split a paragraph, so the code spans after it still pair',
      code == 1 and section(out, 'code') == ['code: 1 lost, 1 gained', '  lost:   rm -rf /tmp/x', '  gained: rm -rf /tmp/y'])
code, out, _ = run('1. a\n2. b\n3. c\n\nRun `retry --n\n3. --x` now.\n', '1. a\n2. b\n3. c\n\nRun `retry --n --x` now.\n')
check('a number that opens a line inside a code span stays in the span, and is not a line-start number',
      code == 1 and section(out, 'code') == ['code: 1 lost, 1 gained', '  lost:   retry --n 3. --x', '  gained: retry --n --x']
      and section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])
code, out, _ = run('> 1. Fetch.\n> 2. Check.\n> 3. Push.\n\nThe broker retries 3 times.\n', '> 1. Fetch.\n> 2. Check.\n> 3. Push.\n\nThe broker retries.\n')
check('a number of a list inside a quote is a line-start number, so a 3 lost from a sentence is reported',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 0 gained', '  lost:   3'])
code, out, _ = run('Run `\x00z\x00 now`.\n', 'Run `\x00z\x00 now`.\n')
check("a NUL in the body cannot pass for the script's own placeholder", code == 0)
code, out, _ = run('Run `x\n3. y` now.\n', 'Run `x 3. y` now.\n')
check('rewrapping a code span so a number no longer opens a line is no loss', code == 0)
LONG = ''.join(f'{n}. step\n' for n in range(1, 61))
code, out, _ = run(LONG + '\nRun `x\n59. y` and `z\n60. w`.\n', LONG + '\nRun `x 59. y` and `z 60. w`.\n')
check('placeholders past the 26th each give their own span back its text', code == 0)
for name, before in (('a bullet', '- ```bash\n  gh issue view 5\n  ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('a numbered item', '1. ```bash\n   gh issue view 5\n   ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('a numbered item with a parenthesis', '1) ```bash\n   gh issue view 5\n   ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('a star bullet', '* ```bash\n  gh issue view 5\n  ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('a plus bullet', '+ ```bash\n  gh issue view 5\n  ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('a nine-digit numbered item', '123456789. ```bash\n           gh issue view 5\n           ```\n\n```\nrm -rf /data/raw\n```\n'),
                     ('two markers', '- 1. ```bash\n     gh issue view 5\n     ```\n\n```\nrm -rf /data/raw\n```\n')):
    code, out, _ = run(before, before.replace('rm -rf /data/raw\n', ''))
    check(f'a fence opened on the line of {name} closes under it, so the fence after it is still code',
          code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm -rf /data/raw'])
# GitHub ends a list item at a line left of the item's text, and a fence inside the item ends with it,
# so a fence line there opens a new fence.
for name, before in (('an unindented line', '1. ```bash\ngh issue view 5\n```\nrm -rf /data/raw\n```\n'),
                     ('a fence line left of the text', '1. ```bash\n   make test\n```\nrm -rf /data/raw\n```\n'),
                     ('a fence line left of a bullet\'s text', '- ```\n  a\n```\nrm -rf /data/raw\n```\n')):
    code, out, _ = run(before, before.replace('rm -rf /data/raw\n', ''))
    check(f"{name} ends a list item's fence, so the fence it opens is code",
          code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm -rf /data/raw'])
# A line that opens no fence keeps its next lines in the prose, so a number lost from them is a
# number, not code, as GitHub shows it.
for name, before in (('a marker followed by five spaces', '-     ```bash\n      rm 1\n\nEnd\n'),
                     ('a marker with no space after it', '-```\n rm 1\n\nEnd\n'),
                     ('a marker of ten digits', '1234567890. ```bash\n            rm 1\n\nEnd\n')):
    code, out, _ = run(before, before.replace('rm 1\n', 'rm\n'))
    check(f'{name} opens no fence',
          code == 1 and section(out, 'code') == ['code: 0 lost, 0 gained'] and '  lost:   1' in section(out, 'numbers'))
for name, before in (('after a blank line', 'Text\n\n2. ```text\n   rm 1\n   ```\n'),
                     ('after a quote', '> quote\n2. ```text\n   rm 1\n   ```\n'),
                     ('after a table', '| a | b |\n| --- | --- |\n| x | y |\n2. ```text\n   rm 1\n   ```\n'),
                     ('after a thematic break', 'Text\n\n---\n2. ```text\n   rm 1\n   ```\n'),
                     ('after an indented line', 'Text\n\n    indented\n2. ```text\n   rm 1\n   ```\n'),
                     ('after an item that opened a fence and has text after it', '1. ```bash\n   gh issue view 5\n   ```\n   Read it.\n2. ```text\n   rm 1\n   ```\n'),
                     ('after an item of its list', '1. a\n2. ```text\n   rm 1\n   ```\n'),
                     ("after a line that continues an item's text", '1. a\nlazy\n2. ```text\n   rm 1\n   ```\n'),
                     ('after a heading', '## H\n2. ```text\n   rm 1\n   ```\n'),
                     ('after a bullet on the same line', 'It holds\n- 2. ```text\n     rm 1\n     ```\n')):
    code, out, _ = run(before, ''.join(line for line in before.splitlines(True) if 'rm 1' not in line))
    check(f'a numbered marker other than 1 {name} opens a fence',
          code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
# A marker line inside a paragraph opens a fence here, though GitHub opens none for a numbered
# marker other than 1. Lines at column 0 after it end the item, so the fence after them is still
# read the way GitHub reads it.
code, out, _ = run('The guard holds more than\n2. ```text\nrows in all.\n```\nrm -rf /data/raw\n```\n',
                   'The guard holds more than\n2. ```text\nrows in all.\n```\n```\n')
check('a numbered marker other than 1 inside a paragraph, with lines at column 0, leaves the fence after it code',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm -rf /data/raw'])
code, out, _ = run('1. ```bash\n   make test\n```\nrm -rf /data/raw\n\nrm 2\n```\n', '1. ```bash\n   make test\n```\nrm -rf /data/raw\n\n```\n')
check('the fence line that ends an item opens a fence that holds a blank line',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 2'])
code, out, _ = run('- ```\n  a\n\n  rm 1\n  ```\n', '- ```\n  a\n\n  ```\n')
check("a blank line inside a list item's fence does not end the item",
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
code, out, _ = run('1. ```\n  rm 1\n   ```\n', '1. ```\n   ```\n')
check("a line one column left of the item's text ends the item's fence",
      code == 1 and section(out, 'code') == ['code: 0 lost, 0 gained'] and '  lost:   1' in section(out, 'numbers'))
code, out, _ = run('-    ```bash\n     rm 1\n     ```\n', '-    ```bash\n     ```\n')
check('four spaces after a marker still open a fence', code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
code, out, _ = run('It holds\n1. ```text\n   rm 1\n   ```\n', 'It holds\n1. ```text\n   ```\n')
check('a marker 1 inside a paragraph opens a fence', code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
# The script reads a fence on a list item's line by patterns and misreads some forms, such as a
# numbered marker other than 1 inside a paragraph, so it lists each one it opens for the side-by-side read
# rather than reading it again here. These bodies pin that listing on forms it misreads.
for name, before in (('a fence line under it', 'The guard holds more than\n2. ```text\n   ```bash\nrm -rf /data/raw\n```\n\nEnd.\n'),
                     ('a tilde fence line under it', 'The guard holds more than\n2. ~~~text\n   ~~~bash\nrm -rf /data/raw\n~~~\n\nEnd.\n'),
                     ('lines indented under the marker', 'The guard holds more than\n2. ```text\n   x\n   ```\n   rm -rf /data/raw\n   ```\n')):
    code, out, _ = run(before, ''.join(line for line in before.splitlines(True) if 'rm -rf' not in line))
    check(f'a numbered marker other than 1 inside a paragraph, with {name}, is listed for the side-by-side read on both sides',
          "read side by side: before line 2 is where the script read a fence opening on a list item's line\n"
          "read side by side: after line 2 is where the script read a fence opening on a list item's line\n" in out)
code, out, _ = run('Intro\n\n```\na\n```\n\n- b\n\n  - ```\n    rm 1\n    ```\n', 'Intro\n\n```\na\n```\n\n- b\n\n  - ```\n    ```\n')
check("each fence on a list item's line is listed by its own line number, and a fence on no item's line is not",
      [line for line in out.splitlines() if line.startswith('read side by side:')]
      == ["read side by side: before line 9 is where the script read a fence opening on a list item's line",
          "read side by side: after line 9 is where the script read a fence opening on a list item's line"])
code, out, _ = run('Intro\n\n```\na\n```\n\n- b\n\n  - ```\n    rm 1\n    ```\n', 'Intro\n\n```\na\n```\n\n- b\n\n  - ```\n    ```\n')
check('a listed fence still ends the output with the FAIL line when an item was lost',
      code == 1 and out.splitlines()[-1].startswith('FAIL:'))
check('the listed lines come after the word counts',
      [line.split(':')[0] for line in out.splitlines()[-4:-1]] == ['words', 'read side by side', 'read side by side'])
code, out, _ = run('- ```\n  rm 1\n  ```\n', 'Intro\n\n- ```\n  ```\n')
check("each side's listing names that side's own line",
      [line for line in out.splitlines() if line.startswith('read side by side:')]
      == ["read side by side: before line 1 is where the script read a fence opening on a list item's line",
          "read side by side: after line 3 is where the script read a fence opening on a list item's line"])
code, out, _ = run('- ```\n  a\n  ```\n- ```\n  b 1\n  ```\n', '- ```\n  a\n  ```\n- ```\n  b 1\n  ```\n')
check('two fences on list items on one side are both listed, in order',
      [line for line in out.splitlines() if line.startswith('read side by side: before')]
      == ["read side by side: before line 1 is where the script read a fence opening on a list item's line",
          "read side by side: before line 4 is where the script read a fence opening on a list item's line"])
code, out, _ = run('Steps:\n> 1. ~~~bash\n>    rm -rf /data/raw\n>    ~~~\n', 'Steps:\n> 1. ~~~bash\n>    ~~~\n')
check('a lost line of a tilde fence inside a quote passes unlisted, the gap the docstring names', code == 0 and 'read side by side' not in out)
for name, ch in (('a space', ' '), ('a tab', '\t')):
    code, out, _ = run(f'```\nkeep\n```{ch}\nThe limit is 5.\n', f'```\nkeep\n```{ch}\nThe limit is.\n')
    check(f'{name} after a fence line still closes the fence',
          code == 1 and section(out, 'code') == ['code: 0 lost, 0 gained'] and '  lost:   5' in section(out, 'numbers'))
code, out, _ = run('- ```bash\n  echo a\n \n  rm 1\n  ```\n', '- ```bash\n  echo a\n \n  ```\n')
check("a line of one no-break space left of the item's text ends the item's fence, as on GitHub",
      code == 1 and section(out, 'code') == ['code: 0 lost, 0 gained'] and '  lost:   1' in section(out, 'numbers'))
code, out, _ = run('- ```\n  a\n  ```\n', '- ```\n  a\n  ```\n')
check("a listed fence does not change the exit code or the exit-0 line",
      code == 0 and "read side by side: before line 1 is where" in out
      and out.splitlines()[-1] == 'ok: the after side lost none of the five kinds. The two bodies still need reading side by side, every fenced block included.')
code, out, _ = run('```\nrm 1\n```\n', '```\n```\n')
check("a body with no fence on a list item's line lists none", code == 1 and 'read side by side' not in out)
code, out, _ = run('a 1\n', 'a 1\n')
check('a clean result still says the two bodies need reading side by side',
      out.splitlines()[-1] == 'ok: the after side lost none of the five kinds. The two bodies still need reading side by side, every fenced block included.')
code, out, _ = run('~~~ sh `x`\nrm 1\n~~~\n', '~~~ sh `x`\n~~~\n')
check('a tilde fence whose info string holds a backtick opens a fence', code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
for name, ch in (('a no-break space', ' '), ('an em space', ' '), ('a form feed', '\x0c')):
    code, out, _ = run(f'```\nkeep\n```{ch}\nrm 1\n```\n', f'```\nkeep\n```{ch}\n```\n')
    check(f'{name} after a fence line keeps the fence open, so the line after it is code',
          code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
code, out, _ = run('1. ```bash\n   \trm 1\n   ```\n', '1. ```bash\n   ```\n')
check("a tab at the item's text column stays at the start of the code line",
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   \trm 1'])
code, out, _ = run('  ```\nrm 1\n  ```\n', '  ```\n  ```\n')
check("a line left of a fence's indent stays in the fence where no list item opened it",
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
code, out, _ = run('- ```\n  a\n  \t```\n  rm b\n', '- ```\n  a\n  \t```\n')
check('a tab after two spaces reaches column four, so the fence line closes the fence', code == 0)
code, out, _ = run('-\t```\n    rm x\n    ```\n', '```\nrm x\n```\n')
check("a tab after a marker puts the item's text at column four", code == 0)
code, out, _ = run('-\t```\n    rm 1\n    ```\n', '-\t```\n    ```\n')
check("a tab after a marker counts from the marker's column, so a line at column four is the item's code",
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm 1'])
code, out, _ = run('- ```\n  a\n \tb\n  ```\n', '- ```\n  a\n  ```\n')
check('a tab that starts at column 1 and runs past the fence\'s width leaves its other columns as spaces',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:     b'])
code, out, _ = run('- ```\n  a\n\tb\n  ```\n', '- ```\n  a\n  ```\n')
check("a tab that opens a line under a fence's item counts as four columns", code == 1 and '  lost:   \tb' not in out and '  lost:     b' in out)
code, out, _ = run('```\nkeep 1\n   ```\nThe cap is 42 rows.\n', '```\nkeep 1\n```\nThe cap is 42 rows.\n')
check('a fence line three columns deeper than the fence still closes it', code == 0)
code, out, _ = run('- ```\n  a\n\t```\nThe cap is 42 rows.\n', '- ```\n  a\n  ```\nThe cap is 42 rows.\n')
check('a tab before a fence line counts to the next stop of four columns', code == 0)
code, out, _ = run('```\nx\n\t```\nrm a\n```\n', '```\nx\n\t```\n```\n')
check('a fence line led by a tab is four columns deeper, so it does not close the fence',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   rm a'])
code, out, _ = run('Cap is\n2.5% of x\n', 'Cap is 2.6% of x\n')
check('a decimal that opens a line stays one word',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 1 gained', '  lost:   2.5%', '  gained: 2.6%'])
code, out, _ = run('Run `x\n3) y` now.\n', 'Run `x 3. y` now.\n')
check('a marker inside a code span gives the span back its own mark', code == 1 and '  lost:   x 3) y' in out)
code, out, _ = run('```python3\nx\n```\n', '```python\nx\n```\n')
check("a fence's info string is not compared", code == 0 and section(out, 'numbers') == ['numbers: 0 lost, 0 gained'])
code, out, _ = run('```\nkeep\n    ```\ngh issue lock\n```\n\nend\n', '```\nkeep\n    ```\n```\n\nend\n')
check('a fence line indented four spaces deeper than the fence does not close it',
      code == 1 and section(out, 'code') == ['code: 1 lost, 0 gained', '  lost:   gh issue lock'])
code, _, _ = run('1. Run `a\n   b` now.\n', '1. Run `a b` now.\n')
check('a code span wrapped onto an indented line is kept', code == 0)
code, out, _ = run('## 3. Results\n', '## Results\n')
check('a number that opens a heading is a number of its text, not a line-start number',
      code == 1 and section(out, 'numbers') == ['numbers: 1 lost, 0 gained', '  lost:   3'])
code, _, _ = run('1) Fetch.\n2) Store.\n', '1. Fetch.\n2. Store.\n')
check('a marker written with a parenthesis is the same item as one written with a dot', code == 0)
code, out, _ = run('```\na\u200bb\n```\n', '```\na\\u200bb\n```\n')
check('a backslash prints doubled, so a lost character and its escaped text differ',
      code == 1 and '  lost:   a\\u200bb' in out and '  gained: a\\\\u200bb' in out)
code, out, _ = run('See <https://x.com/report_v2_>.\n', 'See <https://x.com/report_v2>.\n')
check('an autolink keeps its trailing underscore', code == 1 and '  lost:   https://x.com/report_v2_' in section(out, 'links'))
code, out, _ = run('```\na\tb\n```\n', '```\n```\n')
check('a tab in a lost item prints as itself', code == 1 and '  lost:   a\tb' in out)

# 18. Round 2: line endings read from standard input on the before side.
code, out, _ = run(None, 'Wait days.\n', stdin='Wait\r\n3. days.\r\n', stdin_first=True)
check('a Windows line ending on standard input makes no blank line that hides a number', code == 1 and '  lost:   3.' in section(out, 'numbers'))
code, out, _ = run(None, 'a\n', stdin='a\r## Tests\r', stdin_first=True)
check('a body with bare carriage returns has its headings read', code == 1 and '  lost:   ## Tests' in section(out, 'headings'))

# 19. Round 2: headings, references and words at their edges.
code, out, _ = run('## Use C#\n', '## Use C\n')
check('hashes glued to the last word of a heading are part of its title', code == 1 and '  lost:   ## Use C#' in section(out, 'headings'))
code, out, _ = run('See a/o/r#12 and x/a/b#1.\n', 'See it.\n')
check('an owner/name after a slash is no reference', section(out, 'refs') == ['refs: 0 lost, 0 gained'])
code, _, _ = run('Rule 9’s text.\n', 'Rule 9 text.\n')
check('a curly apostrophe-s after a number is trimmed', code == 0)
code, out, _ = run('Latency stays <5ms at p99.\n', 'Latency stays 5ms at p99.\n')
check('a leading < stays part of a number', code == 1 and '  lost:   <5ms' in section(out, 'numbers'))
code, _, _ = run('See **https://github.com/l3a0/x/issues/5**.\n', 'See https://github.com/l3a0/x/issues/5.\n')
check('closing bold after an issue link is not part of the link', code == 0)
code, _, _ = run('See ~~https://x.com/a~~ and |https://x.com/b|\n', 'See https://x.com/a and | https://x.com/b |\n')
check('strikethrough and a table bar after a link are not part of it', code == 0)
code, out, _ = run('[doc](https://example.com/report_v2_)\n', '[doc](https://example.com/report_v2)\n')
check("an inline link's target keeps its last character", code == 1 and '  lost:   https://example.com/report_v2_' in section(out, 'links'))

# 20. Round 2: what reaches the terminal.
code, out, _ = run('Run `a\x9bb` now.\n', 'Run it now.\n')
check('a C1 control character prints as an escape', '\x9b' not in out and '\\x9b' in out)
code, out, _ = run('close-20\n', 'close-2\u200b0\n')
check('a zero-width space prints as an escape', '\u200b' not in out and '  gained: close-2\\u200b0' in out)
for ch in ('\u061c', '\u180e', '\u00ad', '\u2066', '\u2028', '\u2029', '\u00a0', '\ufe0f', '\u3164', '\u2065', '\ue000', '\U000e0041'):
    # A fenced line keeps U+2028, which a code span would collapse as whitespace.
    code, out, _ = run(f'```\na{ch}b\n```\n', 'Run it now.\n')
    shown = f'\\u{ord(ch):04x}' if ord(ch) > 0xff else f'\\x{ord(ch):02x}'
    shown = f'\\U{ord(ch):08x}' if ord(ch) > 0xffff else shown
    check(f'U+{ord(ch):04X} in a lost item prints as an escape', ch not in out and f'  lost:   a{shown}b' in out)
code, out, err = run('x `naïve`\n', 'x\n', env={'PYTHONIOENCODING': 'ascii'})
check('a terminal that cannot show a lost item still gets the whole list and exit 1',
      code == 1 and '  lost:   na\\xefve' in out and 'FAIL' in out and 'Traceback' not in err)

print(f'{failures} failure(s)' if failures else 'all passed')
sys.exit(1 if failures else 0)
