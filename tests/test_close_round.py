#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/close_round.py against a stand-in `gh`.

    python3 tests/test_close_round.py

The script under test runs the real review_post.py and brief_anchors.py, so a change to what either prints or takes
fails here. Only `gh` is a stand-in. It keeps one pull request and its issue in a JSON file, writes down each call that
changes something, in order, and fails on any call it does not know. So a step that is skipped, repeated or run out of
order shows in that list. It is a stand-in, so these tests say nothing about what the real `gh` prints.

Each case has a folder and a pull request of its own, so the cases run at the same time, a few at once.
"""
import concurrent.futures, json, os, stat, subprocess, sys, tempfile, time, traceback, types

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'close_round.py')
HEAD, ANCHOR, BASE = 'a' * 40, 'b' * 40, 'c' * 40

# -IS skips the site packages, which halves the time each of the stand-in's many calls takes.
GH = f'#!{sys.executable} -IS\n' + '''
import json, os, sys
path = os.environ['STUB_STATE']
s = json.load(open(path))
args = sys.argv[1:]
HEAD, ANCHOR, BASE = 'a' * 40, 'b' * 40, 'c' * 40
def save(): json.dump(s, open(path, 'w'))
def fail(why='unexpected call'): sys.exit('stand-in gh: ' + why + ': ' + ' '.join(args))
def arg(name): return args[args.index(name) + 1]
if args == ['api', 'user', '--jq', '.login']:
    print('me')
elif args[:2] == ['api', '--paginate'] and args[2].endswith('/check-runs'):
    # Each read of a commit's checks takes the next list the test gave, and the last one repeats.
    sha = args[2].split('/')[-2]
    if not args[2].startswith('repos/o/r/commits/'): fail()
    reads = next(v for k, v in s['checks'].items() if k.startswith(sha))
    now = reads.pop(0) if len(reads) > 1 else reads[0]
    s['ci_reads'] = s.get('ci_reads', 0) + HEAD.startswith(sha)
    save()
    if now == 'fail': fail('502')
    for row in now: print('\\t'.join(row))
elif args[0] == 'api' and 'check-runs?check_name=' in args[1]:
    if args[1] != 'repos/o/r/commits/' + HEAD + '/check-runs?check_name=scan' or s.get('no_scan'): sys.exit(0)
    # The stand-in runs no jq, so it checks that the filter asks for passed GitHub Actions checks.
    if '.app.slug == "github-actions" and .conclusion == "success"' not in arg('--jq'): fail()
    print('\\n'.join(s['logs']))
elif args[:2] == ['run', 'view']:
    if arg('-R') != 'o/r' or args[-1] != '--log': fail()
    print(s['logs'][arg('--job')])
elif args[0] == 'api' and args[1] == 'repos/o/r/compare/' + ANCHOR + '...' + s['head'] + '?per_page=100':
    print('ahead\\n1\\n' + s['head'])
elif args[0] == 'api' and args[1] == 'repos/o/r/compare/main...' + HEAD:
    # Only brief_anchors.py asks this: first in the trial, after the checks of the posts, and then for the brief itself.
    if 'race' in s: open(os.path.join(s['scratch'], s['race']), 'x').close()
    if s.get('late_fail') and s['writes']: fail('502')
    print(BASE)
elif args[0] == 'api' and args[1].startswith('repos/o/r/compare/') and args[-1] == '.status':
    print('ahead')
elif args[1] == 'view' and args[0] in ('pr', 'issue') and '--json' in args:
    kind, fields = args[0], arg('--json').split(',')
    if (kind, args[2], arg('-R')) not in (('pr', '5', 'o/r'), ('issue', '9', 'o/r'), ('issue', '8', 'o/r')): fail()
    if args[2] == '8': kind = 'wrong'
    if fields == ['comments']:
        # hide_after counts down the reads that still show every comment, and later reads hide them.
        left = s.get('hide_after', {}).get(kind)
        if left is not None:
            s['hide_after'][kind] = left - 1
            save()
        hidden = [c['url'] for c in s[kind]] if left is not None and left <= 0 else s.get('hide', [])
        print(json.dumps({'comments': [c for c in s[kind] if c['url'] not in hidden]}))
    else:
        if fields == ['headRefOid'] and 'heads' in s:
            s['head'] = s['heads'].pop(0) if len(s['heads']) > 1 else s['heads'][0]
            save()
        body = s['body']
        if fields == ['body'] and 'old_body' in s:
            # The first read shows the body as it is, and each later one an older copy.
            body = s['old_body'] if s.get('body_read') else body
            s['body_read'] = True
            save()
        known = {'headRefOid': s['head'], 'headRefName': 'feat', 'baseRefName': 'main', 'state': 'OPEN',
                 'body': body, 'closingIssuesReferences': []}
        print(json.dumps({f: known[f] for f in fields}))
elif args[1] == 'comment' and (args[0], args[2], arg('-R')) in (('pr', '5', 'o/r'), ('issue', '9', 'o/r'), ('issue', '8', 'o/r')):
    kind = 'wrong' if args[2] == '8' else args[0]
    if s.get('refuse') == kind: fail('refused')
    if s.get('no_mark_ok') is None and not any(n.startswith('sent-') and open(os.path.join(s['scratch'], n)).read() == ''
                                               for n in os.listdir(s['scratch'])): fail('sent with no mark')
    s['next'] = s.get('next', 100) + 1
    url = 'https://github.com/o/r/' + ('pull/5' if kind == 'pr' else 'issues/9') + '#issuecomment-' + str(s['next'])
    s[kind].append({'author': {'login': 'me'}, 'body': open(arg('--body-file')).read(), 'url': url})
    s['writes'].append(kind)
    if s.get('lag') == kind: s['hide'] = [url]
    save()
    if s.get('lost') == kind: fail('connection lost')
    if s.get('no_link') != kind: print(url)
elif args[:3] == ['pr', 'edit', '5'] and arg('-R') == 'o/r':
    if s.get('refuse') == 'body': fail('refused')
    if not any(n.endswith('-revision.txt') for n in os.listdir(s['scratch'])): fail('sent with no mark')
    if s.get('lag') == 'body': s.update(old_body=s['body'], body_read=True)
    s['body'] = open(arg('--body-file')).read()
    s['writes'].append('body')
    save()
else:
    fail()
'''

COMMENT = f'''## Review, round 2

Round 2, of `{ANCHOR}`. `{HEAD}` applies this round's changes.

### Checks

{{{{ci}}}} Before the push, CI had passed on the anchor.
'''
COST = f'''## Cost

Review round 2, of {ANCHOR}, on https://github.com/o/r/pull/5

1. 3 lenses: at least 1.00 US dollars.
'''
REVISION = '`aaaaaaa` answers round 2, at `bbbbbbb`. The review comments list each finding.\n'
BODY = '''## Why

Because.

## Revision

1. `bbbbbbb` answers round 1.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
'''
BRIEF = '''# Review brief: a thing, round 2

## Subject and anchors

1. **o/r PR #5**, head `bbbbbbb`, base `ccccccc` on `main`. Branch `feat`, no checkout given. Diff: `git diff ccccccc bbbbbbb`. Earlier rounds read round 1 `ddddddd`.

   Changes `thing.py`.

This round reads round 1's fixes.

## Facts not to re-derive

- Plain scripts.

## Out of scope

- Prose style.
'''
DECOY = 'scan\tRun x\t2026 Findings: critical:9\nscan\tRun x\t2026 Final Score: 7/100\n'
LOG = DECOY + ('scan\tRun x\t2026 Findings: critical:0, high:0, info:18\n'
       'scan\tRun x\t2026 \x1b[1mFinal Score: \x1b[32m100/100\x1b[0m (A - Excellent)\n')
GOOD = [['test', 'completed', 'success'], ['test', 'completed', 'success'], ['scan', 'completed', 'success'],
        ['apply', 'completed', 'skipped']]
# The unfinished check comes last, where the read strips the empty conclusion from the end of the list.
CLEAR = ('only once no earlier run, nor a `review_post.py` or `gh` it started, is still running, and either no version of '
         'the text has shown on GitHub some minutes after that or a person deleted it')
WAITING = GOOD[:2] + [GOOD[3], ['scan', 'in_progress', '']]
LATE = GOOD + [['CodeQL', 'completed', 'success']]
SENTENCE = (f'CI on `{HEAD}`: every check that ran passed, 3 in all, and 1 was skipped. '
            'The plugin scanner gave 100 out of 100 (findings critical:0, high:0, info:18).')

failed, cases = [], []


def check(name, cond, detail=''):
    print(('ok   ' if cond else 'FAIL ') + name + (f'\n{detail}' if not cond and detail else '') + '\n', end='')
    if not cond:
        failed.append(name)


def case(test):
    cases.append(test)
    return test


def attempt(test, *args):
    """Run one case, and count one that stops part way as failed, since a worker thread would hide it."""
    try:
        test(*args)
    except Exception:
        check(f'{test.__name__} {args} ran to its end', False, traceback.format_exc())


class Round:
    """One pull request, its files and its scratch folder, all fresh."""

    def __init__(self, **state):
        self.dir = tempfile.mkdtemp(dir=ROOT)
        self.scratch = os.path.join(self.dir, 'scratch')
        self.next = os.path.join(self.dir, 'r3', 'brief.md')
        for name, text in (('comment.md', COMMENT), ('cost.md', COST), ('line.md', REVISION), ('brief.md', BRIEF)):
            self.write(name, text)
        self.save({'head': HEAD, 'body': BODY, 'pr': [], 'issue': [], 'wrong': [], 'writes': [], 'logs': {'71': LOG, '72': LOG},
                   'checks': {HEAD: [GOOD], ANCHOR: [GOOD]}, 'scratch': self.scratch, **state})

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, text):
        with open(self.path(name), 'w', encoding='utf-8') as f:
            f.write(text)

    def save(self, state):
        self.write('state.json', json.dumps(state))

    def state(self, **change):
        with open(self.path('state.json'), encoding='utf-8') as f:
            state = json.load(f)
        for key, value in change.items():
            state[key] = value
        if change:
            self.save(state)
        return state

    def checks(self, *reads, anchor=GOOD):
        self.state(checks={HEAD: list(reads), ANCHOR: [anchor]})
        return self

    def marks(self):
        found = os.listdir(self.scratch) if os.path.isdir(self.scratch) else []
        return sorted(name for name in found if name.startswith('sent-'))

    def unmark(self):
        """Delete each mark that holds no link, as a person does who has seen that the post did not land."""
        for name in self.marks():
            if not os.path.getsize(os.path.join(self.scratch, name)):
                os.remove(os.path.join(self.scratch, name))

    def argv(self, *extra, drop=(), round_no='2', timeout='5', target=None):
        parts = {'--cost': 'o/r#9=' + self.path('cost.md'), '--revision': self.path('line.md'), '--next-brief': self.next}
        argv = [target or f"o/r#5={HEAD}={ANCHOR}={self.path('comment.md')}", '--round', round_no, '--brief', self.path('brief.md'),
                '--scratch', self.scratch, '--timeout', timeout, '--poll', '0.02']
        argv += [part for name, value in parts.items() if name not in drop for part in (name, value)]
        env = dict(os.environ, PATH=BIN + os.pathsep + os.environ['PATH'], STUB_STATE=self.path('state.json'))
        return [sys.executable, SCRIPT, *argv, *extra], env

    def start(self, log, **how):
        argv, env = self.argv(**how)
        return subprocess.Popen(argv, stdout=log, stderr=log, env=env)

    def run(self, *extra, **how):
        argv, env = self.argv(*extra, **how)
        done = subprocess.run(argv, capture_output=True, encoding='utf-8', env=env)
        return done.returncode, done.stdout + done.stderr

    def untouched(self):
        return self.state()['writes'] == [] and not os.path.exists(self.next)


@case
def whole_round():
    r = Round()
    r.write('reads.md', 'The fixes touch one function.\n')
    code, out = r.run('--reads-file', r.path('reads.md'), '--fix', 'f' * 40, '--left', 'A gap.', '--ci-passed')
    s = r.state()
    check('a whole round exits 0', code == 0, out)
    check('it posts the comment, the cost and the revision line, once each and in that order',
          s['writes'] == ['pr', 'issue', 'body'], str(s['writes']))
    check("the comment holds CI's result and the scanner's score in place of the token",
          s['pr'][0]['body'] == COMMENT.replace('{{ci}}', SENTENCE), s['pr'][0]['body'])
    check('the cost goes to the issue as written', s['issue'][0]['body'] == COST)
    check('the revision line is the next item', '2. `aaaaaaa` answers round 2' in s['body'])
    with open(r.next, encoding='utf-8') as f:
        brief = f.read()
    check('the next brief is round 3 at the new head', 'a thing, round 3' in brief and 'head `aaaaaaa`' in brief)
    check('the next brief links the comment just posted', 'https://github.com/o/r/pull/5#issuecomment-101' in brief)
    check('the options reach the next brief', 'The fixes touch one function.' in brief and '- Round 2: A gap.' in brief
          and '- CI passed on o/r PR #5 at `bbbbbbb`.' in brief and 'fffffff' in brief, brief)
    code, out = r.run()
    check('a second run posts nothing and leaves the brief', code == 0 and r.state()['writes'] == ['pr', 'issue', 'body']
          and open(r.next, encoding='utf-8').read() == brief, out)


# Step 1, CI.

@case
def waits():
    r = Round().checks([], WAITING, WAITING, GOOD)
    code, out = r.run()
    check('it waits through an empty list and unfinished checks, then posts', code == 0 and r.state()['ci_reads'] >= 5
          and len(r.state()['writes']) == 3, out)


@case
def late_check():
    r = Round().checks(GOOD, GOOD, GOOD, LATE, anchor=LATE)
    code, out = r.run()
    check('a check that registers late is waited for', code == 0 and '4 in all' in r.state()['pr'][0]['body'], out)


@case
def one_read():
    r = Round().checks(GOOD, LATE)
    code, out = r.run()
    check('one settled read is not enough', code == 0 and '4 in all' in r.state()['pr'][0]['body'], out)


@case
def two_misses():
    r = Round().checks('fail', 'fail', GOOD)
    code, out = r.run()
    check('two failed reads of CI do not end the wait', code == 0, out)


@case
def three_misses():
    r = Round().checks('fail')
    code, out = r.run()
    check('three failed reads in a row do', code != 0 and r.untouched() and 'could not be read 3 times' in out, out)


@case
def red_check():
    r = Round().checks([['test', 'completed', 'failure']] + GOOD[1:])
    code, out = r.run()
    check('a failed check stops the round before any post', code != 0 and r.untouched() and "'test' failure" in out, out)


def not_passed(conclusion, said):
    r = Round().checks([['test', 'completed', conclusion]] + GOOD[1:])
    code, out = r.run()
    check(f'a check that finished as {conclusion or "nothing"} did not pass', code != 0 and r.untouched()
          and f"'test' {said}" in out, out)


@case
def long_name():
    r = Round().checks([['x' * 80, 'completed', 'failure']] + GOOD[1:])
    code, out = r.run()
    check("a check's name is quoted and cut", code != 0 and f"'{'x' * 60}' failure" in out, out)
    r.checks([[f'job {n}', 'completed', 'failure'] for n in range(9)])
    code, out = r.run()
    check('nine failed checks print as five names and a count', "'job 4' failure; and 4 more." in out and 'job 5' not in out, out)
    for state in ('completed', 'failure'), ('queued', ''):
        r.checks([[f'job {n}', *state] for n in range(5)])
        code, out = r.run('--dry-run')
        check(f'five {state[0]} checks print with no count', "'job 4'" in out and ' more' not in out, out)
    r.checks([[f'job {n}', 'queued', ''] for n in range(9)])
    code, out = r.run('--dry-run')
    check('and so do nine unfinished ones', "'job 4' and 4 more" in out and 'job 5' not in out, out)
    r.checks(GOOD, anchor=GOOD + [['one\u2028two', 'completed', 'success']])
    code, out = r.run('--dry-run')
    check('a name that holds a line separator stays one check', code != 0 and "not here: 'one\\u2028two'" in out, out)


@case
def red_and_short():
    r = Round().checks([['test', 'completed', 'failure']])
    code, out = r.run(timeout='30')
    check('a failed check does not wait for a short list to grow', code != 0 and "'test' failure" in out
          and r.state()['ci_reads'] == 2, out)


@case
def swapped_check():
    swapped = GOOD[:2] + [['noop', 'completed', 'success'], GOOD[3]]
    r = Round().checks(swapped)
    code, out = r.run(timeout='4')
    check('another check in place of one the anchor ran stops it', code != 0 and r.untouched()
          and "not here: 'scan'" in out, out)
    r.checks(swapped, swapped, swapped, swapped + [GOOD[2]])
    code, out = r.run()
    check('a check the anchor ran is waited for whatever the count', code == 0
          and '4 in all' in r.state()['pr'][0]['body'], out)


@case
def neutral_check():
    r = Round().checks([['test', 'completed', 'neutral']] + GOOD[1:])
    code, out = r.run()
    check('a neutral check passes and the comment counts it', code == 0
          and 'passed, 3 in all, 1 of them as neutral, and 1 was skipped.' in r.state()['pr'][0]['body'], out)


@case
def misses_apart():
    r = Round().checks('fail', 'fail', WAITING, 'fail', 'fail', GOOD)
    code, out = r.run()
    check('a read that works starts the count of failed reads again', code == 0, out)


@case
def same_commit():
    r = Round(head=ANCHOR)
    r.write('comment.md', COMMENT.replace(HEAD, ANCHOR))
    at = f"o/r#5={ANCHOR}={ANCHOR}={r.path('comment.md')}"
    code, out = r.run('--no-next-brief', drop=('--next-brief',), target=at)
    check('a head that is the anchor asks for --expect', code != 0 and r.untouched() and 'the head is the anchor' in out, out)
    r = Round(head=ANCHOR, checks={ANCHOR: [GOOD + [['slow', 'in_progress', '']], GOOD + [['slow', 'completed', 'skipped']]]})
    r.write('comment.md', COMMENT.replace(HEAD, ANCHOR))
    code, out = r.run('--no-next-brief', '--no-scanner', '--expect', '3', drop=('--next-brief',),
                      target=f"o/r#5={ANCHOR}={ANCHOR}={r.path('comment.md')}")
    check('and the comment compares the commit with no other', code == 0 and 'and 2 were skipped. Before'
          in r.state()['pr'][0]['body'], out)


@case
def failed_anchor():
    r = Round().checks(GOOD, anchor=GOOD + [['x' * 80, 'completed', 'failure']])
    code, out = r.run('--ci-passed', '--expect', '3')
    check("a failed check on the anchor is quoted and cut where --ci-passed names it", code != 0 and r.untouched()
          and f"'{'x' * 60}' completed failure" in out, out)


@case
def same_commit_closes():
    r = Round(head=ANCHOR)
    r.write('comment.md', COMMENT.replace(HEAD, ANCHOR))
    code, out = r.run('--no-next-brief', '--no-scanner', '--expect', '3', drop=('--next-brief',),
                      target=f"o/r#5={ANCHOR}={ANCHOR}={r.path('comment.md')}")
    check('with --expect it closes', code == 0 and 'every check that ran passed, 3 in all' in r.state()['pr'][0]['body'], out)


@case
def short_list():
    r = Round().checks(GOOD, anchor=LATE)
    code, out = r.run(timeout='4')
    check('fewer checks than the anchor stop it, naming the missing one', code != 0 and r.untouched()
          and '3 checks ran' in out and "not here: 'CodeQL'" in out, out)


@case
def anchor_running():
    r = Round().checks(GOOD, anchor=GOOD + [['slow', 'in_progress', '']])
    code, out = r.run('--dry-run')
    check('a check still running on the anchor counts as one it ran', code != 0 and "not here: 'slow'" in out, out)


@case
def skipped_check():
    skipped = GOOD[:2] + [['scan', 'completed', 'skipped'], GOOD[3]]
    r = Round().checks(skipped)
    code, out = r.run(timeout='4')
    check('a check that was skipped did not run', code != 0 and r.untouched() and '2 checks ran' in out, out)


@case
def expect_fewer():
    r = Round().checks(GOOD, anchor=LATE)
    code, out = r.run('--expect', '3')
    check('--expect accepts a shorter list and the comment says so', code == 0
          and 'Of the 4 that ran on the anchor `bbbbbbb`, 1 did not run here.' in r.state()['pr'][0]['body'], out)
    r = Round().checks(LATE)
    code, out = r.run('--expect', '3')
    check('--expect accepts a longer list', code == 0 and '4 in all' in r.state()['pr'][0]['body'], out)
    r = Round().checks(GOOD)
    code, out = r.run('--expect', '4', timeout='4')
    check('--expect stops a list shorter than it says', code != 0 and r.untouched() and '4 were expected' in out, out)
    code, out = r.run('--expect', '0')
    check('--expect 0 is refused', code == 2 and r.untouched() and 'at least 1' in out, out)


@case
def empty_anchor():
    r = Round().checks(GOOD, anchor=[])
    code, out = r.run()
    check('an anchor with no checks asks for --expect', code != 0 and r.untouched() and 'Pass --expect' in out, out)
    r = Round().checks(GOOD, anchor=[['test', 'completed', 'skipped']])
    code, out = r.run()
    check('and so does one whose checks were all skipped', code != 0 and r.untouched() and 'Pass --expect' in out, out)


@case
def timeout():
    r = Round().checks(WAITING)
    code, out = r.run(timeout='0.2')
    check('the timeout names what had not finished', code != 0 and r.untouched() and "'scan' had not finished" in out, out)


# Step 2, the scanner.

@case
def two_scores():
    low = LOG.replace('100/100', '98.5/100')
    r = Round(logs={'71': LOG, '72': low})
    code, out = r.run()
    check('two runs with different scores give both, from the last lines of each log', code == 0
          and 'gave 100 out of 100 (findings critical:0, high:0, info:18) and 98.5 out of 100' in r.state()['pr'][0]['body'], out)


@case
def no_score():
    r = Round()
    for log in ('no score here', 'Final Score: 987654321/100', 'Final Score: 101/100', 'Final Score: 100/1000', 'Final Score: best/100'):
        r.state(logs={'71': log + '\n'})
        code, out = r.run()
        check(f'a scan log with no score stops the round: {log}', code != 0 and r.untouched() and "no 'Final Score'" in out, out)
    code, out = r.run('--no-scanner')
    check('--no-scanner leaves the score out', code == 0 and 'scanner' not in r.state()['pr'][0]['body'], out)


@case
def chosen_findings():
    r = Round(logs={'71': 'Findings: this:1, merge:5\nFindings: critical:0 [x](https://e.x)\nFindings: ' + ', '.join(['info:1'] * 6) + '\nFinal Score: 90/100\n'})
    code, out = r.run()
    check("words a log chose stay out of the comment", code == 0
          and 'The plugin scanner gave 90 out of 100. Before' in r.state()['pr'][0]['body'], r.state()['pr'])


@case
def no_scan_check():
    r = Round(no_scan=True)
    code, out = r.run()
    check('a repository with no scanner check says so and goes on', code == 0 and 'no scanner score was read' in out
          and 'scanner' not in r.state()['pr'][0]['body'], out)


# Nothing posts when any later step would be refused.

REFUSED = (
    ('comment.md', COMMENT.replace('{{ci}}', ''), 'holds {{ci}} 0 times'),
    ('comment.md', COMMENT + '{{ci}}\n', 'holds {{ci}} 2 times'),
    ('comment.md', COMMENT.replace('ound 2, of', 'ound 4, of'), "is not 'round 2, of bbbbbbb'"),
    ('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'), 'closes the review'),
    ('comment.md', COMMENT.replace(HEAD, 'e' * 40), 'does not name the head aaaaaaa'),
    ('cost.md', COST.replace('## Cost', '## Costs'), "'## Cost'"),
    ('line.md', '2. ' + REVISION, 'its own list marker'),
    ('brief.md', BRIEF.replace(', round 2\n', ', round 1\n'), 'the brief of round 1, not 2'),
    ('brief.md', BRIEF.replace('head `bbbbbbb`', 'head `eeeeeee`'), 'at eeeeeee, not'),
    ('brief.md', BRIEF.replace('o/r PR #5', 'o/r PR #6'), 'anchors o/r#6'),
    ('brief.md', BRIEF.replace(' Earlier rounds read round 1 `ddddddd`.', ''), 'lists earlier rounds none'))


def refused_file(name, text, why):
    r = Round()
    r.write(name, text)
    code, out = r.run()
    check(f'a refused {name} posts nothing: {why}', code != 0 and r.untouched() and why in out, out)


@case
def missing_files():
    r = Round()
    r.checks(WAITING)
    code, out = r.run('--reads-file', r.path('none.md'))
    check('a missing --reads-file stops the run before the wait', code != 0 and r.untouched() and 'there is no file' in out, out)
    for name in ('line.md', 'cost.md', 'brief.md', 'comment.md'):
        os.remove(r.path(name))
        code, out = r.run()
        check(f'a missing {name} stops the run before the wait', code != 0 and r.untouched()
              and 'there is no file' in out and name in out, out)


@case
def moved_head():
    r = Round(head='e' * 40)
    code, out = r.run()
    check('a moved head posts nothing', code != 0 and r.untouched() and 'is at eeeeeee, not aaaaaaa' in out, out)


@case
def companions():
    r = Round()
    r.write('brief.md', BRIEF.replace('\n   Changes', '\n   X\n2. **o/s PR #6**, head `bbbbbbb`\n\n   Changes'))
    code, out = r.run()
    check('a brief with companions is refused', code != 0 and r.untouched() and 'lists 2 pull requests' in out, out)


# A step is left out only by name.

LEFT_OUT = (('--cost', '--no-cost', ['pr', 'body']), ('--revision', '--no-revision', ['pr', 'issue']),
            ('--next-brief', '--no-next-brief', ['pr', 'issue', 'body']))


def left_out(option, other, writes):
    r = Round()
    code, out = r.run(drop=(option,))
    check(f'leaving out {option} without {other} stops the run', code == 2 and r.untouched(), out)
    code, out = r.run(other, drop=(option,))
    check(f'{other} leaves that step out and runs the others', code == 0 and r.state()['writes'] == writes
          and os.path.exists(r.next) == (option != '--next-brief'), out)


@case
def stray_option():
    r = Round()
    code, out = r.run('--no-next-brief', '--left', 'A gap.', drop=('--next-brief',))
    check('an option for the next brief needs one', code == 2 and r.untouched(), out)


@case
def last_round():
    r = Round()
    r.write('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'))
    code, out = r.run('--no-next-brief', drop=('--next-brief',))
    check("the last round's own comment closes the review", code == 0
          and r.state()['pr'][0]['body'].startswith('## Review complete\n'), out)


# A failure part way, then the same command again.

BROKEN = (('pr', [], 'cost, revision, next brief'), ('issue', ['pr'], 'revision, next brief'),
          ('body', ['pr', 'issue'], 'next brief'))


def refused_write(broken, first, left):
    r = Round(refuse=broken)
    code, out = r.run()
    check(f'a refused {broken} write stops the steps after it', code != 0 and r.state()['writes'] == first
          and not os.path.exists(r.next), out)
    check(f'the message after a refused {broken} write says a rerun stops at the mark',
          'a rerun that finds no copy stops at' in out, out)
    check(f'the message after a refused {broken} write names what did not run', ', so these did not run: ' in out
          and out.split('these did not run: ')[-1].startswith(left + '. '), out)
    r.state(refuse=None)
    for how in (('--dry-run',), ()):
        code, out = r.run(*how)
        check(f'a rerun {how} after an unanswered {broken} post stops at its mark', code != 0
              and r.state()['writes'] == first and 'holds no link back yet' in out, out)
    r.unmark()
    code, out = r.run()
    check(f'the rerun after a refused {broken} write posts only what is missing', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and os.path.exists(r.next), out)
    with open(r.next, encoding='utf-8') as f:
        check(f'the brief after a refused {broken} write links the one comment', '#issuecomment-101' in f.read())


def lost_answer(kind):
    r = Round(lost=kind)
    code, out = r.run()
    landed = r.state()['writes']
    r.state(lost=None)
    code2, out2 = r.run()
    check(f'a {kind} post that landed with its answer lost is not sent again', code != 0 and code2 == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and landed[-1] == kind, out2)


def lagging_read(kind):
    r = Round(lag=kind)
    code, out = r.run()
    landed, url = r.state()['writes'], r.state()[kind][0]['url']
    code2, out2 = r.run()
    check(f'a {kind} post GitHub does not show yet is not sent again', code != 0 and code2 != 0
          and r.state()['writes'] == landed and f'another run sent this as {url}, ' in out2, out2)
    r.state(hide=[], lag=None)
    code, out = r.run()
    check(f'once GitHub shows the {kind} post the rerun finishes', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'], out)


def stale_read(kind, same_scratch):
    """The rerun's first read shows the post and every later one hides it, as an older copy of GitHub's answer would."""
    r = Round(refuse='body')
    r.run()
    r.unmark()
    r.state(refuse=None, hide_after={kind: 1 if kind == 'pr' else 2})  # review_post.py reads the issue twice in a run
    if not same_scratch:
        r.scratch = r.path('other')
        r.state(scratch=r.scratch)
    code, out = r.run()
    check(f'a {kind} post GitHub showed once is not sent again, same scratch folder {same_scratch}', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'], out)


@case
def not_sent():
    # The head moves between the check of the comment and its post, so review_post.py refuses before it sends.
    r = Round(heads=[HEAD, HEAD, 'e' * 40])
    code, out = r.run()
    check('a post refused before it was sent leaves no mark', code != 0 and r.untouched() and not r.marks(), out)
    r.state(heads=[HEAD])
    code, out = r.run()
    check('so the rerun posts it', code == 0 and r.state()['writes'] == ['pr', 'issue', 'body'], out)


@case
def two_runs_at_once():
    r = Round(race='sent-o-r-5-r2-bbbbbbb-comment.txt')
    code, out = r.run()
    check('a mark another run writes after the checks stops the post', code != 0 and r.untouched()
          and 'holds no link back yet' in out, out)


@case
def edited_after_post():
    r = Round(refuse='body')
    r.run()
    r.unmark()
    r.state(refuse=None)
    r.write('comment.md', COMMENT + '\nA corrected line.\n')
    code, out = r.run()
    check('a comment edited after it posted stops the rerun', code != 0 and r.state()['writes'] == ['pr', 'issue']
          and 'different text' in out, out)


@case
def brief_fails_late():
    r = Round(late_fail=True)
    code, out = r.run()
    check('a next brief that fails after the posts is not reported as done', code != 0 and 'is closed' not in out
          and r.state()['writes'] == ['pr', 'issue', 'body'] and not os.path.exists(r.next), out)
    r.state(late_fail=False)
    code, out = r.run('--reads', 'It touches two functions.')
    check('--reads reaches the next brief', 'It touches two functions.' in open(r.next, encoding='utf-8').read(), out)
    check('the rerun writes only the brief', code == 0 and r.state()['writes'] == ['pr', 'issue', 'body']
          and os.path.exists(r.next), out)


@case
def stale_body():
    r = Round(late_fail=True)
    r.run()
    body = r.state()['body']
    r.state(late_fail=False, old_body=BODY, body=body.replace('Because.', 'A person wrote this.'))
    code, out = r.run()
    check("a revision line GitHub showed once is not sent over a person's later edit", code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and 'A person wrote this.' in r.state()['body'], out)


@case
def lagging_body():
    r = Round(lag='body')
    code, out = r.run()
    r.state(body=r.state()['body'].replace('Because.', 'A person wrote this.'))
    code2, out2 = r.run()
    check('a revision line GitHub does not show yet is not sent again', code != 0 and code2 != 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and '-revision.txt says another run sent this' in out2, out2)
    r.state(old_body=r.state()['body'])
    code, out = r.run()
    check("once GitHub shows it the rerun finishes, and a person's later edit stays", code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and 'A person wrote this.' in r.state()['body'], out)


@case
def edited_line():
    r = Round(late_fail=True)
    r.run()
    r.state(late_fail=False)
    r.write('line.md', REVISION.replace('The review comments', 'The comments'))
    code, out = r.run()
    check('a revision line edited after it posted stops the rerun', code != 0 and r.state()['writes'] == ['pr', 'issue', 'body']
          and '-revision.txt says another run sent this' in out and "make this command's input and GitHub's text match, and keep the mark" in out
          and 'Delete the mark and rerun ' + CLEAR in out and 'stopped at the check of the revision, before this run posted anything. ' in out, out)
    r.write('line.md', REVISION)
    code, out = r.run()
    check('and once the file matches GitHub again the rerun finishes', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'], out)


@case
def what_is_left():
    r = Round(late_fail=True)
    r.run()
    r.state(late_fail=False)
    code, out = r.run('--reads', '')
    r.run()
    check('a stop before a run posts names no step', code != 0 and 'before this run posted anything. ' in out
          and 'did not run' not in out, out)
    os.remove(os.path.join(r.scratch, next(n for n in r.marks() if n.endswith('-comment.txt'))))
    r.state(pr=[], refuse='pr')
    code, out = r.run()
    check('a stop at a post names no later one GitHub shows, nor a brief already written', code != 0
          and 'stopped at the comment. ' in out, out)


@case
def said_while_waiting():
    r = Round(lag='pr')
    r.run()
    r.checks(WAITING)
    log = r.path('log.txt')
    with open(log, 'w', encoding='utf-8') as f:
        done = r.start(f, timeout='30')
        for _ in range(500):
            with open(log, encoding='utf-8') as g:
                said = g.read()
            if said or done.poll() is not None:
                break
            time.sleep(0.02)
        waiting = done.poll() is None
        done.kill()
        done.wait()
    check('a mark that stands is named while the run still waits', waiting and 'may have sent the comment' in said, said)


@case
def closes_at_a_later_head():
    r = Round()
    later = 'e' * 40
    args, drop = ('--no-cost', '--no-revision', '--no-next-brief', '--no-scanner'), ('--cost', '--revision', '--next-brief')
    r.write('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'))
    first = r.run(*args, drop=drop)
    r.write('comment.md', COMMENT.replace('## Review, round 2', '## Review complete').replace(HEAD, later))
    r.state(head=later, checks={ANCHOR: [GOOD], later: [GOOD]})
    code, out = r.run(*args, drop=drop, target=f"o/r#5={later}={ANCHOR}={r.path('comment.md')}")
    check('a closing comment at a later head posts too', first[0] == 0 and code == 0
          and r.state()['writes'] == ['pr', 'pr'], first[1] + out)


@case
def lagging_close():
    r = Round(lag='pr')
    args, drop = ('--no-cost', '--no-revision', '--no-next-brief'), ('--cost', '--revision', '--next-brief')
    r.write('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'))
    r.run(*args, drop=drop)
    code, out = r.run(*args, drop=drop, target=f"o/r#5={HEAD[:9]}={ANCHOR}={r.path('comment.md')}")
    check('a closing comment GitHub hides is not sent again under a shorter head', code != 0
          and r.state()['writes'] == ['pr'] and 'says another run sent this' in out, out)


@case
def quoting_line():
    r = Round()
    line = '`aaaaaaa` answers round 2. A rerun skips o/r#5: ## Revision already holds this text.'
    r.write('line.md', line + '\n')
    code, out = r.run()
    check("a revision line that quotes the skip's own words still posts", code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and '2. ' + line in r.state()['body'], out)


@case
def stopped_after_lag():
    r = Round(lag='body')
    r.run()
    for why, change in (('a failed check', {'checks': {HEAD: [[['test', 'completed', 'failure']]], ANCHOR: [GOOD]}}),
                        ('a moved head', {'head': 'e' * 40})):
        r.state(**change)
        code, out = r.run()
        check(f'a rerun stopped by {why} still names each mark that stands', code != 0
              and r.state()['writes'] == ['pr', 'issue', 'body']
              and all(f'may have sent the {step}, or be sending it still, by the mark' in out
                      for step in ('comment', 'cost', 'revision'))
              and ('send that post by hand ' + CLEAR in out) == (why == 'a failed check'), out)


@case
def two_heads():
    r = Round(refuse='body')
    later = 'e' * 40
    r.write('comment.md', COMMENT + f'\nThen {later}.\n')
    r.run()
    r.unmark()
    r.state(refuse=None, head=later, checks={HEAD: [GOOD], ANCHOR: [GOOD], later: [LATE]})
    code, out = r.run('--no-next-brief', '--no-scanner', drop=('--next-brief',),
                      target=f"o/r#5={later}={ANCHOR}={r.path('comment.md')}")
    check("a rerun at a later head does not take the first head's result as its own", code != 0
          and r.state()['writes'] == ['pr', 'issue'] and 'different text' in out, out)


@case
def refilled():
    r = Round()
    r.write('line.md', '2. ' + REVISION)
    r.run()
    old = [name for name in os.listdir(r.scratch) if name.startswith('comment-')]
    os.link(os.path.join(r.scratch, old[0]), r.path('held'))
    r.write('line.md', REVISION)
    r.checks(LATE, anchor=GOOD)
    code, out = r.run()
    with open(r.path('held'), encoding='utf-8') as f:
        check('the filled comment is replaced whole and never cut while another run reads it', '3 in all' in f.read()
              and [name for name in os.listdir(r.scratch) if name.startswith('comment-')] == old)
    check("a rerun after a run that posted nothing takes CI's result afresh", code == 0
          and '4 in all' in r.state()['pr'][0]['body'], out)


@case
def two_rounds():
    r = Round()
    r.run()
    r.write('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'))
    code, out = r.run('--no-cost', '--no-revision', '--no-next-brief', drop=('--cost', '--revision', '--next-brief'))
    check('a closing comment posts from the folder of the round it closes', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body', 'pr'], out)
    r.write('comment.md', COMMENT.replace('ound 2', 'ound 3'))
    r.write('cost.md', COST.replace('round 2', 'round 3'))
    r.write('brief.md', BRIEF.replace(', round 2\n', ', round 3\n'))
    r.write('line.md', REVISION.replace('ound 2', 'ound 3'))
    r.state(pr=[], issue=[])
    code, out = r.run('--no-next-brief', drop=('--next-brief',), round_no='3')
    check('two rounds share one folder', code == 0 and r.state()['writes'][4:] == ['pr', 'issue', 'body'], out)
    r.state(pr=[], issue=[])
    code, out = r.run('--no-next-brief', drop=('--next-brief',), round_no='3')
    check('while a mark stands, the round is not sent twice', code != 0
          and r.state()['writes'][4:] == ['pr', 'issue', 'body'], out)


@case
def wrong_issue():
    r = Round()
    args = ('--no-revision', '--no-next-brief')
    first = r.run('--cost', 'o/r#8=' + r.path('cost.md'), *args, drop=('--cost', '--revision', '--next-brief'))
    # A person deletes the cost posted on the wrong issue, and the right one then takes it.
    code, out = r.run(*args, drop=('--revision', '--next-brief'))
    check('a cost sent to a wrong issue does not block the right one', first[0] == 0 and code == 0
          and r.state()['writes'] == ['pr', 'wrong', 'issue'], first[1] + out)


@case
def no_link():
    r = Round(no_link='pr')
    code, out = r.run()
    check('a post that gave no link stops before the brief', code != 0 and not os.path.exists(r.next)
          and 'printed no link' in out, out)
    code, out = r.run()
    check('the rerun reads the link from GitHub', code == 0 and r.state()['writes'] == ['pr', 'issue', 'body']
          and '#issuecomment-101' in open(r.next, encoding='utf-8').read(), out)


@case
def new_check_between_runs():
    r = Round(refuse='body')
    r.run()
    r.unmark()
    r.state(refuse=None)
    r.checks(LATE, anchor=GOOD)
    code, out = r.run()
    check('a check that registers between two runs does not change the comment', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'] and '3 in all' in r.state()['pr'][0]['body'], out)


@case
def wrong_next_brief():
    r = Round()
    os.makedirs(os.path.dirname(r.next))
    with open(r.next, 'w', encoding='utf-8') as f:
        f.write(BRIEF)
    code, out = r.run()
    check('a next brief from another round stops the run', code != 0 and r.state()['writes'] == []
          and 'the brief of round 2, not 3' in out, out)
    with open(r.next, 'w', encoding='utf-8') as f:
        f.write(BRIEF.replace(', round 2\n', ', round 3\n'))
    code, out = r.run()
    check('a next brief at another head stops the run', code != 0 and r.state()['writes'] == []
          and 'at the head aaaaaaa' in out, out)


# The dry run.

@case
def dry_run():
    r = Round()
    code, out = r.run('--dry-run')
    check('a dry run posts nothing and writes nothing', code == 0 and r.untouched() and not os.path.exists(r.scratch)
          and SENTENCE in out and 'posted nothing' in out, out)
    check('a dry run names each post it would make', all(f'{s}: ' in out for s in ('comment', 'cost', 'revision')), out)


@case
def dry_run_early():
    r = Round().checks(WAITING)
    code, out = r.run('--dry-run')
    check('a dry run does not wait for CI', code == 0 and r.untouched() and r.state()['ci_reads'] == 1
          and "would wait for 'scan'" in out, out)
    r.write('line.md', '2. ' + REVISION)
    code, out = r.run('--dry-run')
    check('a dry run still checks the files', code != 0 and r.untouched() and 'its own list marker' in out, out)


def one_mark():
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import close_round, review_post
    names = {close_round.mark_path('d', review_post.TARGET.match(f'{pull}={HEAD}={anchor}=x'), 2, 'cost', issue)
             for pull, anchor, issue in (('o/r#5', ANCHOR, 'o/r#9'), ('O/R#05', ANCHOR[:7], 'O/r#09'))}
    check('one post has one mark however its command is written',
          names == {os.path.join('d', 'sent-o-r-5-r2-bbbbbbb-cost-o-r-9.txt')}, str(names))


def no_answer():
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import brief_anchors, review_post
    for module in (brief_anchors, review_post):
        limit, module.ANSWER = module.ANSWER, 0.2
        try:
            module.run(sys.executable, '-c', 'import time; time.sleep(9)')
            why = 'it ran to its end'
        except SystemExit as stopped:
            why = str(stopped)
        module.ANSWER = limit
        check(f"a read in {module.__name__} that gives no answer ends", 'gave no answer in 0.2 s' in why and limit == 120, why)
    direct = [line for line in open(review_post.__file__, encoding='utf-8') if 'subprocess.run(' in line]
    check('review_post.py starts a command in two places, one read with the limit and one write', len(direct) == 2
          and sum('timeout=ANSWER, **how' in line for line in direct) == 1, str(direct))


def clock():
    """Run wait_for_ci on a clock of its own, so its five minutes and its hour take no time."""
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import brief_anchors, close_round
    real, read = close_round.time, brief_anchors.check_runs

    def wait(*reads):
        now, left = [0], list(reads)
        close_round.time = types.SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        brief_anchors.check_runs = lambda repo, sha: left.pop(0) if len(left) > 1 else left[0]
        try:
            return close_round.wait_for_ci('o/r', HEAD, lambda rows: len(close_round.ran(rows)) >= 4, 3600, 20), now[0]
        except SystemExit as why:
            return str(why), now[0]
    try:
        rows, took = wait(GOOD)
        check('a short list gets five minutes to grow', rows == sorted(GOOD) and took == 300, str(took))
        rows, took = wait(*[GOOD] * 15, WAITING, GOOD)
        check('a check that starts again starts the five minutes again', rows == sorted(GOOD) and took == 620, str(took))
        rows, took = wait(LATE, LATE[::-1])
        check('the order GitHub lists checks in does not matter', rows == sorted(LATE) and took == 20, str(took))
        why, took = wait(WAITING)
        check('the wait ends at its timeout', "'scan' had not finished" in why and took == 3600, f'{why} {took}')
    finally:
        close_round.time, brief_anchors.check_runs = real, read


STALE = [(stale_read, kind, same) for kind in ('pr', 'issue') for same in (True, False)]
NOT_PASSED = [(not_passed, 'cancelled', 'cancelled'), (not_passed, 'timed_out', 'timed_out'), (not_passed, '', 'gave no conclusion')]
JOBS = ([(test,) for test in cases] + STALE + NOT_PASSED + [(refused_file, *row) for row in REFUSED] + [(left_out, *row) for row in LEFT_OUT]
        + [(refused_write, *row) for row in BROKEN] + [(test, kind) for test in (lost_answer, lagging_read)
                                                       for kind in ('pr', 'issue')])
attempt(one_mark)
attempt(no_answer)
attempt(clock)
with tempfile.TemporaryDirectory() as ROOT:
    BIN = os.path.join(ROOT, 'bin')
    os.makedirs(BIN)
    with open(os.path.join(BIN, 'gh'), 'w') as f:
        f.write(GH)
    os.chmod(os.path.join(BIN, 'gh'), stat.S_IRWXU)
    with concurrent.futures.ThreadPoolExecutor(min(6, (os.cpu_count() or 2) + 2)) as pool:
        list(pool.map(lambda job: attempt(*job), JOBS))

print(f'{len(failed)} failed' if failed else 'all passed')
sys.exit(1 if failed else 0)
