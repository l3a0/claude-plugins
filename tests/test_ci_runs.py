#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/ci_runs.py against a stand-in for its `gh` calls.

    python3 tests/test_ci_runs.py

The stand-in answers from a dictionary keyed by the exact `gh` arguments, and fails on any other call, so a script
that asked for the wrong run, attempt, repository, window or page size fails too. No network and no GitHub login are
needed. The fixture's shapes follow GitHub's own answers: 40-character commits, `gh run list` newest first, an empty
runner name on a job that never got a runner, and a rerun of failed jobs whose later attempt lists copies of the jobs
that passed, as run 46568527728 of l3a0/marketlake's Infra workflow does.
"""
import contextlib, importlib.util, io, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'ci_runs.py')

spec = importlib.util.spec_from_file_location('ci_runs', SCRIPT)
ci_runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_runs)
REAL_GH = ci_runs.gh

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


REPO = 'o/r'
WORKFLOW = 'JS checks'
FIELDS = 'databaseId,event,headSha,headBranch,createdAt,attempt'


def listing(created):
    return ('run', 'list', '-R', REPO, '--workflow', WORKFLOW, '--created', created, '--limit', '1000', '--json', FIELDS)


DAY = listing('2026-12-01T00:00:00Z..2026-12-01T23:59:59Z')
TO_18 = listing('2026-12-01T00:00:00Z..2026-12-01T17:59:59Z')


def sha(letter):
    return letter * 40


def run(run_id, event, commit, created, attempt=1, branch='feat'):
    return {'databaseId': run_id, 'event': event, 'headSha': sha(commit), 'headBranch': branch, 'createdAt': created,
            'attempt': attempt}


def T(clock):
    return f'2026-12-01T{clock}Z'


def job(job_id, name, queued, started, ended, runner, conclusion, steps, status='completed'):
    return {'id': job_id, 'name': name, 'status': status, 'conclusion': conclusion if status == 'completed' else None,
            'created_at': queued, 'started_at': started, 'completed_at': ended, 'runner_name': runner,
            'steps': [{}] * steps}


def ran(job_id, queued, started, ended, conclusion='success', name='test'):
    return job(job_id, name, queued, started, ended, 'GitHub Actions 1', conclusion, 3)


def never(job_id, queued, ended, name='test'):
    # GitHub gives a job that never got a runner an empty runner name and no steps.
    return job(job_id, name, queued, queued, ended, '', 'cancelled', 0)


def skipped(job_id, queued, name='apply'):
    # GitHub gives a skipped job no runner and a completion time before its creation time.
    return job(job_id, name, queued, queued, T('09:59:59'), None, 'skipped', 0)


def jobs_key(run_id, attempt):
    return ('api', f'repos/{REPO}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100')


def notes_key(job_id):
    return ('api', f'repos/{REPO}/check-runs/{job_id}/annotations?per_page=100')


# One day of runs, all on branch feat unless named:
#   aaa: a pair, push cancelled with no runner after 900 s, pull_request passed after a 60 s wait.
#   bbb: a pair, both passed.
#   ccc: a pair, both cancelled with no runner, and the push run rerun twice: attempt 2 cancelled, attempt 3 passed.
#   ddd: main's lone push run, which failed its tests on a runner.
#   eee: two push runs on two branches and one pull_request run, so no pair.
#   fff: a pull_request run whose three jobs are queued, waiting and in progress.
#   iii: a pair whose pull_request job never got a runner, and a workflow_dispatch run on the same commit.
#   jjj: a push run of four jobs whose failed job was rerun. Attempt 2 lists two copies of jobs that passed in
#        attempt 1, and the skipped job again.
#   ggg: a pair whose push run was created at 18:00:00 exactly, which --before 18:00 leaves out.
RUNS = [
    run(11, 'push', 'a', T('10:00:00')), run(12, 'pull_request', 'a', T('10:00:03')),
    run(21, 'push', 'b', T('11:00:00')), run(22, 'pull_request', 'b', T('11:00:02')),
    run(31, 'push', 'c', T('12:00:00'), attempt=3), run(32, 'pull_request', 'c', T('12:00:01')),
    run(41, 'push', 'd', T('13:00:00'), branch='main'),
    run(51, 'push', 'e', T('14:00:00')), run(52, 'push', 'e', T('14:00:00'), branch='other'),
    run(53, 'pull_request', 'e', T('14:00:01')),
    run(61, 'pull_request', 'f', T('15:00:00')),
    run(91, 'push', 'i', T('16:00:00')), run(92, 'pull_request', 'i', T('16:00:01')),
    run(93, 'workflow_dispatch', 'i', T('16:00:02')),
    run(101, 'push', 'j', T('17:00:00'), attempt=2),
    run(71, 'push', 'g', T('18:00:00')), run(72, 'pull_request', 'g', T('18:00:01')),
]
JOBS = {
    jobs_key(11, 1): [never(111, T('10:00:01'), T('10:15:01'))],
    jobs_key(12, 1): [ran(121, T('10:00:04'), T('10:01:04'), T('10:01:30'))],
    jobs_key(21, 1): [ran(211, T('11:00:01'), T('11:00:05'), T('11:00:20'))],
    jobs_key(22, 1): [ran(221, T('11:00:03'), T('11:00:06'), T('11:00:20'))],
    jobs_key(31, 1): [never(311, T('12:00:01'), T('12:16:31'))],
    jobs_key(31, 2): [never(312, T('12:30:00'), T('12:45:00'))],
    jobs_key(31, 3): [ran(313, T('13:00:00'), T('13:00:10'), T('13:00:30'))],
    jobs_key(32, 1): [never(321, T('12:00:02'), T('12:15:02'))],
    jobs_key(41, 1): [ran(411, T('13:00:01'), T('13:00:03'), T('13:00:40'), conclusion='failure')],
    jobs_key(51, 1): [ran(511, T('14:00:01'), T('14:00:02'), T('14:00:10'))],
    jobs_key(52, 1): [ran(521, T('14:00:01'), T('14:00:02'), T('14:00:10'))],
    jobs_key(53, 1): [ran(531, T('14:00:02'), T('14:00:03'), T('14:00:10'))],
    jobs_key(61, 1): [job(611, 'test', T('15:00:01'), None, None, None, None, 0, status='queued'),
                      job(612, 'lint', T('15:00:01'), None, None, None, None, 0, status='waiting'),
                      job(613, 'docs', T('15:00:01'), T('15:00:02'), None, 'GitHub Actions 2', None, 1,
                          status='in_progress')],
    jobs_key(91, 1): [ran(911, T('16:00:01'), T('16:00:06'), T('16:00:30'))],
    jobs_key(92, 1): [never(921, T('16:00:02'), T('16:15:52'))],
    jobs_key(93, 1): [ran(931, T('16:00:03'), T('16:00:10'), T('16:00:30'))],
    jobs_key(101, 1): [ran(1011, T('17:00:01'), T('17:00:21'), T('17:01:00'), conclusion='failure'),
                       ran(1012, T('17:00:01'), T('17:00:31'), T('17:01:00'), name='lint'),
                       ran(1013, T('17:00:01'), T('17:00:07'), T('17:01:00'), name='docs'),
                       skipped(1014, T('17:00:02'))],
    jobs_key(101, 2): [ran(1021, T('17:10:00'), T('17:10:09'), T('17:11:00')),
                       ran(1022, T('17:10:00'), T('17:00:31'), T('17:01:00'), name='lint'),
                       ran(1023, T('17:10:01'), T('17:00:07'), T('17:01:00'), name='docs'),
                       skipped(1024, T('17:10:01'))],
    jobs_key(71, 1): [ran(711, T('18:00:01'), T('18:00:02'), T('18:00:10'))],
    jobs_key(72, 1): [ran(721, T('18:00:02'), T('18:00:03'), T('18:00:10'))],
}
NOTE = 'The job was not acquired by Runner of type hosted'
NOTES = {notes_key(job_id): [{'annotation_level': 'failure', 'message': NOTE}] for job_id in (311, 312, 321, 921)}
NOTES[notes_key(111)] = [{'annotation_level': 'failure', 'message': NOTE + '\x1b[2K\nForged row\tx\x7f\\n'}]


def stand_in(answers, fallback=None):
    calls = []

    def gh(*args):
        calls.append(args)
        if args in answers:
            return answers[args]
        if fallback:
            return fallback(args)
        raise AssertionError(f'stand-in gh: unexpected call: {args}')
    return gh, calls


def wrap(found):
    return {'total_count': len(found), 'jobs': found}


def answers(runs=RUNS, jobs=JOBS, key=TO_18):
    # gh run list answers newest first, so the script must sort the runs itself.
    found = {key: sorted(runs, key=lambda r: (r['createdAt'], r['databaseId']), reverse=True)}
    found.update({k: wrap(v) for k, v in jobs.items()})
    found.update(NOTES)
    return found


def main_out(argv, found, fallback=None):
    ci_runs.gh, calls = stand_in(found, fallback)
    out, code = io.StringIO(), 0
    with contextlib.redirect_stdout(out):
        try:
            ci_runs.main(argv)
        except SystemExit as stop:
            code = stop.code
    return out.getvalue(), code, calls


BASE = [REPO, '--workflow', WORKFLOW, '--date', '2026-12-01']

# The counts, before 18:00. The stand-in answers every run, so the script's own filter must drop the 18:00 pair.
out, code, calls = main_out(BASE + ['--before', '18:00'], answers())
check('a full run exits cleanly', code == 0)
check('--before asks GitHub for the window up to one second before it', calls[0] == TO_18)
check('--before leaves out a run created at the cutoff itself', jobs_key(71, 1) not in calls and 'ggggggg' not in out)
check('every attempt of a rerun run is read', all(jobs_key(31, n) in calls for n in (1, 2, 3)))
check('no annotations are read without --annotations', not any('annotations' in call[1] for call in calls[1:]))
check('it counts the jobs, pending and skipped ones apart, and leaves the copies out',
      '24 jobs, 3 still pending, 2 skipped, 5 of the rest never got a runner. 2 jobs copied into a later attempt '
      'by a rerun of failed jobs are left out.' in out)
check('a pair is one push and one pull_request first attempt, and a third event leaves it a pair',
      '4 pairs, 8 jobs, 4 did not succeed: 2 push and 2 pull_request.' in out)
check('pairs are split by how many of their jobs did not succeed',
      'Pairs that lost no job, one, both: 1, 2, 1.' in out)
check('lone jobs include reruns, main\'s run, two push runs of one commit, the dispatch run and a failed rerun',
      '11 lone jobs, 3 of them reruns, 3 did not succeed, 1 of those reruns.' in out)
# The 14 waits of jobs that got a runner, sorted: 1 1 1 2 3 4 5 6 7 9 10 20 30 60, so the median is (5 + 6) / 2.
check('a job that got a runner waits from queued to started, and the median of an even count is the mean of two',
      'Wait for a runner, among jobs that got one: 1 s shortest, 5.5 s median, 60 s longest.' in out)
check('a job that never got a runner waits from queued to finished',
      'Queued to finished, among jobs that never got a runner: 900 s to 990 s.' in out)

lines = out.splitlines()
rows = [line.split('\t') for line in lines[1:lines.index('')]]
check('a row names its run, attempt, event, branch, short commit, job, conclusion, wait, runner and steps',
      rows[0] == [T('10:00:00'), '11', '1', 'push', 'feat', 'aaaaaaa', 'test', 'cancelled', '900', 'none', '0'])
check('a row that ran shows its runner and its steps', rows[1][8:] == ['60', 'GitHub Actions 1', '3'])
check('rows follow the runs\' creation order, then their ids', [row[1] for row in rows[:3]] == ['11', '12', '21']
      and [row[1] for row in rows].index('51') < [row[1] for row in rows].index('52'))
pending = [row for row in rows if row[1] == '61']
check('a queued, waiting or in-progress job shows its status and no wait',
      [row[7:9] for row in pending] == [['queued', '-'], ['waiting', '-'], ['in_progress', '-']])
check('a skipped job shows no wait', [row[8] for row in rows if row[7] == 'skipped'] == ['-', '-'])
check('a copied job is left out of the table', [row[6] for row in rows if row[1] == '101' and row[2] == '2']
      == ['test', 'apply'])

# Annotations are read only for finished, unskipped jobs that never got a runner, and print escaped.
out, code, calls = main_out(BASE + ['--before', '18:00', '--annotations'], answers())
asked = sorted(int(call[1].split('/')[4]) for call in calls if 'annotations' in call[1])
check('--annotations reads only the jobs that never got a runner', asked == [111, 311, 312, 321, 921])
lines = out.split('\n')
check('--annotations prints a note under its own job, with control characters escaped',
      lines[2] == '\tfailure: ' + NOTE + '\\x1b[2K\\nForged row\\tx\\x7f\\\\n')
rerun = next(i for i, line in enumerate(lines) if line.split('\t')[1:3] == ['31', '2'])
check('--annotations prints a rerun\'s note under that rerun', lines[rerun + 1] == '\tfailure: ' + NOTE)
check('a job with fewer than 100 notes says nothing about more', 'more annotations may exist' not in out)
check('no text from GitHub adds a row', sum(line.startswith('2026-12-01T') for line in lines) == 24)

# A window from --after: GitHub is asked for it, and the script keeps only runs inside it.
out, code, calls = main_out(BASE + ['--after', '12:00', '--before', '18:00'],
                            answers(key=listing('2026-12-01T12:00:00Z..2026-12-01T17:59:59Z')))
check('--after asks GitHub for the window from its first second', code == 0 and jobs_key(11, 1) not in calls)
check('--after leaves out the runs before it', '2 pairs, 4 jobs' in out and 'aaaaaaa' not in out)

# The whole day, with no window, takes the 18:00 pair in.
out, code, calls = main_out(BASE, answers(key=DAY))
check('with no window the whole day counts', calls[0] == DAY and '5 pairs, 10 jobs' in out
      and 'Pairs that lost no job, one, both: 2, 2, 1.' in out)

# A job copied into a later attempt is a copy even when it never started, since its times match all the same.
copied = {jobs_key(102, 1): [ran(1031, T('09:00:01'), T('09:00:02'), T('09:00:10'), conclusion='failure'),
                             job(1032, 'lint', T('09:00:01'), None, T('09:00:05'), None, 'cancelled', 0)],
          jobs_key(102, 2): [ran(1041, T('09:10:01'), T('09:10:02'), T('09:10:10')),
                             job(1042, 'lint', T('09:10:01'), None, T('09:00:05'), None, 'cancelled', 0)]}
out, code, calls = main_out(BASE, answers([run(102, 'push', 'n', T('09:00:00'), attempt=2)], copied, key=DAY))
check('a copied job with no start time is left out too', '1 jobs copied into a later attempt' in out
      and '3 jobs, 0 still pending' in out)

# A skipped job is in no pair, so its partner from the other event counts as lone.
half = {jobs_key(84, 1): [skipped(841, T('09:00:01'), name='test')],
        jobs_key(85, 1): [ran(851, T('09:00:02'), T('09:00:03'), T('09:00:10'))]}
out, code, calls = main_out(BASE, answers([run(84, 'push', 'p', T('09:00:00')),
                                           run(85, 'pull_request', 'p', T('09:00:01'))], half, key=DAY))
check('a skipped job leaves its partner lone', '0 pairs, 0 jobs' in out and '1 lone jobs' in out)

# A pair is counted per job name, so a workflow with two jobs gives two pairs per commit.
two = {
    jobs_key(81, 1): [ran(811, T('09:00:01'), T('09:00:02'), T('09:00:10')),
                      never(812, T('09:00:01'), T('09:15:01'), name='lint')],
    jobs_key(82, 1): [ran(821, T('09:00:02'), T('09:00:03'), T('09:00:10')),
                      ran(822, T('09:00:02'), T('09:00:03'), T('09:00:10'), name='lint')],
}
out, code, calls = main_out(BASE, answers([run(81, 'push', 'h', T('09:00:00')),
                                           run(82, 'pull_request', 'h', T('09:00:01'))], two, key=DAY))
check('a pair is counted per job name', '2 pairs, 4 jobs, 1 did not succeed: 1 push and 0 pull_request.' in out)

# Text from GitHub in a row is escaped too.
odd = {jobs_key(81, 1): [ran(811, T('09:00:01'), T('09:00:02'), T('09:00:10'),
                             name='test\n0 jobs\u202e\U000e0100\xe9\u2028\u0301\x1f\u0100\U00010000\r') | {'runner_name': 'r\u0301', 'conclusion': 'ok\x1f'},
                         never(812, T('09:00:01'), T('09:15:01'), name='lint')]}
found = answers([run(81, 'push\x1f', 'h', T('09:00:00'), branch='b\tx')
                 | {'headSha': '\x1b' + 'h' * 39, 'createdAt': T('09:00:00') + '\x1f'}], odd, key=DAY)
found[notes_key(812)] = [{'annotation_level': 'warn\u0301', 'message': 'm'}]
out, code, calls = main_out(BASE + ['--annotations'], found)
# U+0100 and U+10000 sit on the edges where the escape's form changes, so \\x100 or \\u10000 would read as two characters.
check('a job name, branch or commit with characters outside printable ASCII stays on its own row',
      out.splitlines()[1].split('\t')[4:7] == ['b\\tx', '\\x1bhhhhhh',
                                               'test\\n0 jobs\\u202e\\U000e0100\\xe9\\u2028\\u0301\\x1f\\u0100\\U00010000\\r'])
check('a run\'s creation time and event print escaped too',
      out.splitlines()[1].split('\t')[0] == T('09:00:00') + '\\x1f' and out.splitlines()[1].split('\t')[3] == 'push\\x1f')
check('a runner name, a conclusion and a note\'s level print escaped too',
      out.splitlines()[1].split('\t')[7] == 'ok\\x1f' and out.splitlines()[1].split('\t')[9] == 'r\\u0301'
      and '\twarn\\u0301: m' in out)
check('every printed character is printable ASCII, or a tab or newline', all(c in '\t\n' or 32 <= ord(c) < 127 for c in out))

# The window's last second is in it, a neutral job counts as skipped, and a job with 100 notes says more may exist.
edge = {jobs_key(83, 1): [ran(831, T('17:59:59'), T('18:00:01'), T('18:00:10')),
                          job(832, 'lint', T('17:59:59'), T('17:59:59'), T('17:59:59'), None, 'neutral', 0),
                          never(833, T('17:59:59'), T('18:14:59'), name='docs')]}
found = answers([run(83, 'push', 'm', T('17:59:59'))], edge)
found[notes_key(833)] = [{'annotation_level': 'notice', 'message': f'note {n}'} for n in range(100)]
edge[jobs_key(83, 1)].append(never(834, T('17:59:59'), T('18:14:59'), name='lint2'))
found[jobs_key(83, 1)] = wrap(edge[jobs_key(83, 1)])
found[notes_key(834)] = [{'annotation_level': 'notice', 'message': f'other {n}'} for n in range(99)]
out, code, calls = main_out(BASE + ['--before', '18:00', '--annotations'], found)
check('a run created in the window\'s last second is kept', jobs_key(83, 1) in calls and 'mmmmmmm' in out)
check('a neutral job counts as skipped', '4 jobs, 0 still pending, 1 skipped, 2 of the rest never got a runner.' in out)
check('a job with 100 annotations says more may exist, and one with 99 does not',
      out.count('\tmore annotations may exist past the first 100') == 1
      and out.index('more annotations may exist') < out.index('other 0'))

# Stops, and the limit's edge.
full = [run(1000 + n, 'push', 'k', T('08:00:00')) for n in range(1000)]
out, code, calls = main_out(BASE, {DAY: full})
check('it stops when gh run list returns as many runs as its limit', code and 'Narrow the window' in str(code)
      and out == '')
out, code, calls = main_out(BASE, {DAY: full[:999]}, fallback=lambda args: wrap([]))
check('it carries on with one run fewer than its limit', code == 0 and '0 jobs' in out)
paged = answers(key=DAY)
paged[jobs_key(11, 1)] = {'total_count': 101, 'jobs': JOBS[jobs_key(11, 1)]}
out, code, calls = main_out(BASE, paged)
check('it stops when an attempt holds more jobs than one page', code and 'are all of them' in str(code))
paged[jobs_key(11, 1)] = {'jobs': JOBS[jobs_key(11, 1)]}
out, code, calls = main_out(BASE, paged)
check('it stops when an attempt\'s answer gives no total', code and 'are all of them' in str(code))
for bad, said in ((['--date', '2026-13-01'], 'bad --date'),
                  (['--date', '2026-12-01', '--before', '25:00'], 'bad --date'),
                  (['--date', '2026-12-01', '--after', '16:00', '--before', '16:00'], 'the window is empty'),
                  (['--date', '2026-12-01', '--before', '00:00'], 'the window is empty')):
    out, code, calls = main_out([REPO, '--workflow', WORKFLOW] + bad, answers())
    check(f'it refuses {" ".join(bad)} before calling gh', code and said in str(code) and not calls)
out, code, calls = main_out(BASE + ['--after', '9:30', '--before', '10:00'],
                            answers(key=listing('2026-12-01T09:30:00Z..2026-12-01T09:59:59Z')))
check('a one-digit hour makes the same window as two digits', code == 0 and calls[0][7].startswith('2026-12-01T09:30:00Z'))
out, code, calls = main_out(['octocat_acme/r'] + BASE[1:], {}, fallback=lambda args: [])
check('an owner with an underscore, as an Enterprise Managed Users login has, is accepted',
      calls and calls[0][3] == 'octocat_acme/r')
for repo in ('o/r/../x', 'host/o/r', '-X/DELETE x', '-X/DELETE', '../..', 'o/..', 'o/.', 'a/b\n', '../x', 'o/r\xe9', '_o/r'):
    with contextlib.redirect_stderr(io.StringIO()):
        out, code, calls = main_out([repo] + BASE[1:], answers())
    # argparse itself refuses a repository that starts with a dash, as an option it does not know, with exit 2.
    check(f'it refuses the repository {repo!r} before calling gh',
          not calls and ('bad repository' in str(code) or (code == 2 and repo.startswith('-'))))

# gh's own error text prints escaped, so it cannot add a line either.
class Failed:
    returncode, stdout, stderr = 1, '', 'HTTP 404\n80 jobs\x1b[2K'


real_run = ci_runs.subprocess.run
ci_runs.subprocess.run = lambda *args, **kwargs: Failed()
try:
    REAL_GH('api', 'x\ty')
    stopped = ''
except SystemExit as stop:
    stopped = str(stop.code)
except Exception as error:
    stopped = type(error).__name__
finally:
    ci_runs.subprocess.run = real_run
check('gh\'s error text and the call print escaped', stopped == 'gh api x\\ty failed: HTTP 404\\n80 jobs\\x1b[2K')

print('RESULT: ' + ('FAILED' if failures else 'PASSED'))
sys.exit(1 if failures else 0)
