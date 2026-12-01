#!/usr/bin/env python3
"""Tests for skills/ask-team/scripts/ci_runs.py against a stand-in for its `gh` calls.

    python3 tests/test_ci_runs.py

The stand-in answers from a dictionary keyed by the exact `gh` arguments, and fails on any other call, so a script
that asked for the wrong run, attempt, repository or page size fails too. No network and no GitHub login are needed.
"""
import contextlib, importlib.util, io, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'ask-team', 'scripts', 'ci_runs.py')

spec = importlib.util.spec_from_file_location('ci_runs', SCRIPT)
ci_runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_runs)

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


REPO = 'o/r'
WORKFLOW = 'JS checks'
LIST = ('run', 'list', '-R', REPO, '--workflow', WORKFLOW, '--created', '2026-12-01', '--limit', '1000',
        '--json', 'databaseId,event,headSha,headBranch,createdAt,attempt')


def run(run_id, event, sha, created, attempt=1, branch='feat'):
    return {'databaseId': run_id, 'event': event, 'headSha': sha, 'headBranch': branch, 'createdAt': created,
            'attempt': attempt}


def job(job_id, queued, started=None, ended=None, runner=None, conclusion='success', steps=3, name='test',
        status='completed'):
    return {'id': job_id, 'name': name, 'status': status, 'conclusion': conclusion if status == 'completed' else None,
            'created_at': queued, 'started_at': started or queued, 'completed_at': ended, 'runner_name': runner,
            'steps': [{}] * steps}


def jobs_key(run_id, attempt):
    return ('api', f'repos/{REPO}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100')


def ran(job_id, queued, started, ended, conclusion='success', name='test'):
    return job(job_id, queued, started, ended, runner='GitHub Actions 1', conclusion=conclusion, name=name)


def never(job_id, queued, ended):
    return job(job_id, queued, queued, ended, runner=None, conclusion='cancelled', steps=0)


def T(clock):
    return f'2026-12-01T{clock}Z'


# One day of runs:
#   aaa: a pair, push cancelled with no runner after 900 s, pull_request passed after a 60 s wait.
#   bbb: a pair, both passed.
#   ccc: a pair, both cancelled with no runner, and the push run rerun twice: attempt 2 cancelled, attempt 3 passed.
#   ddd: main's lone push run, which failed its tests on a runner.
#   eee: two push runs on two branches and one pull_request run, so no pair.
#   fff: a pull_request run whose job is still queued.
#   ggg: a pair whose push run was created at 18:00:00 exactly, which --before 18:00 leaves out.
RUNS = [
    run(11, 'push', 'aaa1111', T('10:00:00')), run(12, 'pull_request', 'aaa1111', T('10:00:03')),
    run(21, 'push', 'bbb2222', T('11:00:00')), run(22, 'pull_request', 'bbb2222', T('11:00:02')),
    run(31, 'push', 'ccc3333', T('12:00:00'), attempt=3), run(32, 'pull_request', 'ccc3333', T('12:00:01')),
    run(41, 'push', 'ddd4444', T('13:00:00'), branch='main'),
    run(51, 'push', 'eee5555', T('14:00:00')), run(52, 'push', 'eee5555', T('14:00:00'), branch='other'),
    run(53, 'pull_request', 'eee5555', T('14:00:01')),
    run(61, 'pull_request', 'fff6666', T('15:00:00')),
    run(71, 'push', 'ggg7777', T('18:00:00')), run(72, 'pull_request', 'ggg7777', T('18:00:01')),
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
    jobs_key(61, 1): [job(611, T('15:00:01'), status='queued')],
    jobs_key(71, 1): [ran(711, T('19:00:01'), T('19:00:02'), T('19:00:10'))],
    jobs_key(72, 1): [ran(721, T('19:00:02'), T('19:00:03'), T('19:00:10'))],
}
NOTES = {
    ('api', f'repos/{REPO}/check-runs/{job_id}/annotations'): [
        {'annotation_level': 'failure', 'message': 'The job was not acquired by Runner of type hosted'}]
    for job_id in (111, 311, 312, 321)
}


def stand_in(answers):
    calls = []

    def gh(*args):
        calls.append(args)
        if args not in answers:
            raise AssertionError(f'stand-in gh: unexpected call: {args}')
        return answers[args]
    return gh, calls


def wrap(answer):
    return {'total_count': len(answer), 'jobs': answer}


def answers(runs=RUNS, jobs=JOBS):
    # gh run list answers newest first, so the script must sort the runs itself.
    found = {LIST: list(reversed(runs))}
    found.update({key: wrap(value) for key, value in jobs.items()})
    found.update(NOTES)
    return found


def main_out(argv, found):
    ci_runs.gh, calls = stand_in(found)
    out, code = io.StringIO(), 0
    with contextlib.redirect_stdout(out):
        try:
            ci_runs.main(argv)
        except SystemExit as stop:
            code = stop.code
    return out.getvalue(), code, calls


BASE = [REPO, '--workflow', WORKFLOW, '--date', '2026-12-01']

# The counts, before 18:00.
out, code, calls = main_out(BASE + ['--before', '18:00'], answers())
check('a full run exits cleanly', code == 0)
check('--before leaves out a run created at the cutoff itself', jobs_key(71, 1) not in calls and '7777' not in out)
check('every attempt of a rerun run is read', all(jobs_key(31, n) in calls for n in (1, 2, 3)))
check('no annotations are read without --annotations', not any('annotations' in call[1] for call in calls[1:]))
check('it counts every job, the pending one included',
      '13 jobs, 1 still pending, 4 of the finished ones never got a runner.' in out)
check('a pair is one commit\'s push and pull_request first attempts, and a commit with two push runs is no pair',
      '3 pairs, 6 jobs, 3 did not succeed: 2 push and 1 pull_request.' in out)
check('pairs are split by how many of their jobs did not succeed',
      'Pairs that lost no job, one, both: 1, 1, 1.' in out)
check('lone jobs include reruns, main\'s run and the commit with two push runs, and a failure on a runner counts',
      '6 lone jobs, 2 of them reruns, 2 did not succeed, 1 of those reruns.' in out)
check('a job that got a runner waits from queued to started',
      'Wait for a runner, among jobs that got one: 1 s shortest, 2 s median, 60 s longest.' in out)
check('a job that never got a runner waits from queued to completed',
      'Queued to cancelled, among jobs that never got a runner: 900 s to 990 s.' in out)

lines = out.splitlines()
first = lines[1].split('\t')
check('a row names its run, attempt, event, branch, short commit, job, conclusion, wait, runner and steps',
      first == [T('10:00:00'), '11', '1', 'push', 'feat', 'aaa1111', 'test', 'cancelled', '900', 'none', '0'])
check('rows follow the runs\' creation order', [line.split('\t')[1] for line in lines[1:4]] == ['11', '12', '21'])
pending = next(line for line in lines if line.split('\t')[1:2] == ['61'])
check('a pending job shows its status and no wait', pending.split('\t')[7:9] == ['queued', '-'])

# Annotations are read only for finished jobs that never got a runner.
out, code, calls = main_out(BASE + ['--before', '18:00', '--annotations'], answers())
asked = sorted(int(call[1].split('/')[4]) for call in calls if 'annotations' in call[1])
check('--annotations reads only the jobs that never got a runner', asked == [111, 311, 312, 321])
check('--annotations prints each note under its job',
      '\tfailure: The job was not acquired by Runner of type hosted' in out.split('\n')[2])

# The whole day, with no --before, takes the 19:00 pair in.
out, code, calls = main_out(BASE, answers())
check('with no --before the whole day counts', '4 pairs, 8 jobs' in out and 'Pairs that lost no job, one, both: 2, 1, 1.' in out)

# A pair is counted per job name, so a workflow with two jobs gives two pairs per commit.
two = {
    jobs_key(81, 1): [ran(811, T('09:00:01'), T('09:00:02'), T('09:00:10')),
                      never(812, T('09:00:01'), T('09:15:01')) | {'name': 'lint'}],
    jobs_key(82, 1): [ran(821, T('09:00:02'), T('09:00:03'), T('09:00:10')),
                      ran(822, T('09:00:02'), T('09:00:03'), T('09:00:10'), name='lint')],
}
out, code, calls = main_out(BASE, answers([run(81, 'push', 'hhh8888', T('09:00:00')),
                                           run(82, 'pull_request', 'hhh8888', T('09:00:01'))], two))
check('a pair is counted per job name', '2 pairs, 4 jobs, 1 did not succeed: 1 push and 0 pull_request.' in out)

# Stops.
full = [run(1000 + n, 'push', f'{n:07d}', T('08:00:00')) for n in range(1000)]
out, code, calls = main_out(BASE, {LIST: full})
check('it stops when gh run list returns as many runs as its limit', code and 'limit' in str(code) and out == '')
paged = answers()
paged[jobs_key(11, 1)] = {'total_count': 101, 'jobs': JOBS[jobs_key(11, 1)]}
out, code, calls = main_out(BASE, paged)
check('it stops when an attempt holds more jobs than one page', code and 'more than one page' in str(code))
for bad in (['--date', '2026-13-01'], ['--date', '2026-12-01', '--before', '25:00']):
    out, code, calls = main_out([REPO, '--workflow', WORKFLOW] + bad, answers())
    check(f'it refuses {bad[-1]!r} before calling gh', code and 'bad --date or --before' in str(code) and not calls)

print('RESULT: ' + ('FAILED' if failures else 'PASSED'))
sys.exit(1 if failures else 0)
