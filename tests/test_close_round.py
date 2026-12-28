#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/close_round.py against a stand-in `gh`.

    python3 tests/test_close_round.py

The script under test runs the real review_post.py and brief_anchors.py, so a change to what either prints or takes
fails here. Only `gh` is a stand-in. It keeps one pull request and its issue in a JSON file, writes down each call that
changes something, in order, and fails on any call it does not know. So a step that is skipped, repeated or run out of
order shows in that list. It is a stand-in, so these tests say nothing about what the real `gh` prints.

Each case has a folder and a pull request of its own, so the cases run at the same time, a few at once.
"""
import concurrent.futures, json, os, stat, subprocess, sys, tempfile, traceback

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
    if args[1] != 'repos/o/r/commits/' + HEAD + '/check-runs?check_name=' + s.get('scan_name', 'scan'):
        sys.exit(0)
    print('\\n'.join(s['logs']))
elif args[:2] == ['run', 'view']:
    if arg('-R') != 'o/r' or args[-1] != '--log': fail()
    print(s['logs'][arg('--job')])
elif args[0] == 'api' and args[1] == 'repos/o/r/compare/' + ANCHOR + '...' + HEAD + '?per_page=100':
    print('ahead\\n1\\n' + HEAD)
elif args[0] == 'api' and args[1] == 'repos/o/r/compare/main...' + HEAD:
    print(BASE)
elif args[0] == 'api' and args[1].startswith('repos/o/r/compare/') and args[-1] == '.status':
    print('ahead')
elif args[1] == 'view' and args[0] in ('pr', 'issue') and '--json' in args:
    kind, fields = args[0], arg('--json').split(',')
    if (kind, args[2], arg('-R')) not in (('pr', '5', 'o/r'), ('issue', '9', 'o/r')): fail()
    if fields == ['comments']:
        hidden = s.get('hide', [])
        print(json.dumps({'comments': [c for c in s[kind] if c['url'] not in hidden]}))
    else:
        known = {'headRefOid': s['head'], 'headRefName': 'feat', 'baseRefName': 'main', 'state': 'OPEN',
                 'body': s['body'], 'closingIssuesReferences': []}
        print(json.dumps({f: known[f] for f in fields}))
elif args[1] == 'comment' and (args[0], args[2], arg('-R')) in (('pr', '5', 'o/r'), ('issue', '9', 'o/r')):
    kind = args[0]
    if s.get('refuse') == kind: fail('refused')
    s['next'] = s.get('next', 100) + 1
    url = 'https://github.com/o/r/' + ('pull/5' if kind == 'pr' else 'issues/9') + '#issuecomment-' + str(s['next'])
    s[kind].append({'author': {'login': 'me'}, 'body': open(arg('--body-file')).read(), 'url': url})
    s['writes'].append(kind)
    if s.get('lag') == kind: s['hide'] = [url]
    save()
    if s.get('lost') == kind: fail('connection lost')
    print(url)
elif args[:3] == ['pr', 'edit', '5'] and arg('-R') == 'o/r':
    if s.get('refuse') == 'body': fail('refused')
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
LOG = ('scan\tRun x\t2026 Findings: critical:0, high:0, info:18\n'
       'scan\tRun x\t2026 \x1b[1mFinal Score: \x1b[32m100/100\x1b[0m (A - Excellent)\n')
GOOD = [['test', 'completed', 'success'], ['test', 'completed', 'success'], ['scan', 'completed', 'success'],
        ['apply', 'completed', 'skipped']]
WAITING = GOOD[:2] + [['scan', 'in_progress', ''], GOOD[3]]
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
        self.save({'head': HEAD, 'body': BODY, 'pr': [], 'issue': [], 'writes': [], 'logs': {'71': LOG, '72': LOG},
                   'checks': {HEAD: [GOOD], ANCHOR: [GOOD]}, **state})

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

    def run(self, *extra, drop=(), round_no='2', timeout='5'):
        parts = {'--cost': 'o/r#9=' + self.path('cost.md'), '--revision': self.path('line.md'), '--next-brief': self.next}
        argv = [f"o/r#5={HEAD}={ANCHOR}={self.path('comment.md')}", '--round', round_no, '--brief', self.path('brief.md'),
                '--scratch', self.scratch, '--timeout', timeout, '--poll', '0.02']
        argv += [part for name, value in parts.items() if name not in drop for part in (name, value)]
        env = dict(os.environ, PATH=BIN + os.pathsep + os.environ['PATH'], STUB_STATE=self.path('state.json'))
        done = subprocess.run([sys.executable, SCRIPT, *argv, *extra], capture_output=True, encoding='utf-8', env=env)
        return done.returncode, done.stdout + done.stderr

    def untouched(self):
        return self.state()['writes'] == [] and not os.path.exists(self.next)


@case
def whole_round():
    r = Round()
    code, out = r.run('--reads', 'The fixes touch one function.', '--left', 'A gap.', '--ci-passed')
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
          and '- CI passed on o/r PR #5 at `bbbbbbb`.' in brief)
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
    check('a failed check stops the round before any post', code != 0 and r.untouched() and 'test failure' in out, out)


@case
def short_list():
    r = Round().checks(GOOD, anchor=LATE)
    code, out = r.run(timeout='0.4')
    check('fewer checks than the anchor stop it, naming the missing one', code != 0 and r.untouched()
          and '3 checks ran' in out and '4 were expected' in out and 'CodeQL' in out, out)


@case
def skipped_check():
    skipped = GOOD[:2] + [['scan', 'completed', 'skipped'], GOOD[3]]
    r = Round().checks(skipped)
    code, out = r.run(timeout='0.4')
    check('a check that was skipped did not run', code != 0 and r.untouched() and '2 checks ran' in out, out)


@case
def expect_fewer():
    r = Round().checks(GOOD, anchor=LATE)
    code, out = r.run('--expect', '3')
    check('--expect accepts a shorter list and the comment says so', code == 0
          and 'The anchor `bbbbbbb` had 4.' in r.state()['pr'][0]['body'], out)


@case
def empty_anchor():
    r = Round().checks(GOOD, anchor=[])
    code, out = r.run()
    check('an anchor with no checks asks for --expect', code != 0 and r.untouched() and 'Pass --expect' in out, out)


@case
def timeout():
    r = Round().checks(WAITING)
    code, out = r.run(timeout='0.2')
    check('the timeout names what had not finished', code != 0 and r.untouched() and 'scan had not finished' in out, out)


# Step 2, the scanner.

@case
def two_scores():
    low = LOG.replace('100/100', '98/100')
    r = Round(logs={'71': LOG, '72': low})
    code, out = r.run()
    check('two runs with different scores give both', code == 0 and 'gave 100 out of 100 (findings critical:0, high:0, info:18)'
          ' and 98 out of 100' in r.state()['pr'][0]['body'], out)


@case
def no_score():
    r = Round(logs={'71': 'no score here\n'})
    code, out = r.run()
    check('a scan log with no score stops the round', code != 0 and r.untouched() and "no 'Final Score'" in out, out)
    code, out = r.run('--no-scanner')
    check('--no-scanner leaves the score out', code == 0 and 'scanner' not in r.state()['pr'][0]['body'], out)


@case
def no_scan_check():
    r = Round(scan_name='none')
    code, out = r.run()
    check('a repository with no scanner check says so and goes on', code == 0 and 'no scanner score was read' in out
          and 'scanner' not in r.state()['pr'][0]['body'], out)


# Nothing posts when any later step would be refused.

REFUSED = (
    ('comment.md', COMMENT.replace('{{ci}}', ''), 'holds {{ci}} 0 times'),
    ('comment.md', COMMENT + '{{ci}}\n', 'holds {{ci}} 2 times'),
    ('comment.md', COMMENT.replace('ound 2, of', 'ound 4, of'), "is not 'round 2, of bbbbbbb'"),
    ('comment.md', COMMENT.replace('## Review, round 2', '## Review complete'), 'closes the review'),
    ('cost.md', COST.replace('## Cost', '## Costs'), "'## Cost'"),
    ('line.md', '2. ' + REVISION, 'its own list marker'),
    ('brief.md', BRIEF.replace(', round 2\n', ', round 1\n'), 'the brief of round 1, not 2'),
    ('brief.md', BRIEF.replace('head `bbbbbbb`', 'head `eeeeeee`'), 'at eeeeeee, not'),
    ('brief.md', BRIEF.replace(' Earlier rounds read round 1 `ddddddd`.', ''), 'lists earlier rounds none'))


def refused_file(name, text, why):
    r = Round()
    r.write(name, text)
    code, out = r.run()
    check(f'a refused {name} posts nothing: {why}', code != 0 and r.untouched() and why in out, out)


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

BROKEN = (('pr', []), ('issue', ['pr']), ('body', ['pr', 'issue']))


def refused_write(broken, first):
    r = Round(refuse=broken)
    code, out = r.run()
    check(f'a refused {broken} write stops the steps after it', code != 0 and r.state()['writes'] == first
          and not os.path.exists(r.next), out)
    check(f'the message after a refused {broken} write names what did not run', 'did not run: ' in out
          and ('next brief' in out.split('did not run: ')[-1]), out)
    r.state(refuse=None)
    code, out = r.run()
    if broken != 'body':
        check(f'a rerun after an unanswered {broken} post stops at its mark', code != 0
              and r.state()['writes'] == first and 'got no answer' in out, out)
        for name in os.listdir(r.scratch):
            if name.startswith('sent-') and not open(os.path.join(r.scratch, name)).read():
                os.remove(os.path.join(r.scratch, name))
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
    landed = r.state()['writes']
    code2, out2 = r.run()
    check(f'a {kind} post GitHub does not show yet is not sent again', code != 0 and code2 != 0
          and r.state()['writes'] == landed and 'issuecomment-' in out2.split('sent the')[-1], out2)
    r.state(hide=[], lag=None)
    code, out = r.run()
    check(f'once GitHub shows the {kind} post the rerun finishes', code == 0
          and r.state()['writes'] == ['pr', 'issue', 'body'], out)


@case
def new_check_between_runs():
    r = Round(refuse='body')
    r.run()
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
          and 'would wait for scan' in out, out)
    r.write('line.md', '2. ' + REVISION)
    code, out = r.run('--dry-run')
    check('a dry run still checks the files', code != 0 and r.untouched() and 'its own list marker' in out, out)


JOBS = ([(test,) for test in cases] + [(refused_file, *row) for row in REFUSED] + [(left_out, *row) for row in LEFT_OUT]
        + [(refused_write, *row) for row in BROKEN] + [(test, kind) for test in (lost_answer, lagging_read)
                                                       for kind in ('pr', 'issue')])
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
