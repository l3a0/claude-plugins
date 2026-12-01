#!/usr/bin/env python3
"""Print one workflow's jobs on one day, with each job's wait for a runner, and count how the jobs fared.

Usage:
    ci_runs.py OWNER/REPO --workflow NAME --date YYYY-MM-DD [--before HH:MM] [--annotations]

A claim about CI, such as "the push run is cancelled while the pull_request run
passes", rests on a table of jobs that GitHub's pages do not show in one place.
In the review of PR #138 every lens rebuilt that table by hand from `gh run
list` and each attempt's jobs, and two of the corrections came from hand counts
that disagreed by a few jobs. This script prints the table and its counts with
one command, so a lens checks the claim rather than rebuilding the data.

It reads every run of the workflow created on DATE, a UTC day, and with
--before only those created before HH:MM UTC. Each run is placed by when it was
created, so a rerun queued later still counts on its run's day. For every
attempt of every run it reads the jobs, and prints one line per job:

1. when its run was created, the run's id and the attempt,
2. the event, the branch and the commit,
3. the job's name and conclusion,
4. its wait, in seconds from being queued to starting on a runner, or to being
   cancelled where it never got one,
5. its runner, or `none`, and how many steps it ran.

With --annotations it also prints, under each job that never got a runner,
the annotations GitHub left on it, which name the reason, such as "The job was
not acquired by Runner of type hosted".

Then it counts the jobs in three groups.

1. **Pairs.** One commit's first attempts of the same job, from a `push` run
   and a `pull_request` run, which a workflow that runs on both events starts
   together on every push to a pull request branch. The pairs are counted by
   how many of their two jobs did not succeed, and the jobs that did not
   succeed are counted by event.
2. **Lone jobs.** Every other job, which includes every rerun, with how many
   were reruns.
3. **Waits.** The shortest, median and longest wait of the jobs that got a
   runner, and the range for the jobs that never got one.

A job did not succeed when its conclusion is anything but `success`, so a test
that failed on a runner counts as well as a job GitHub never started. The
runner column tells the two apart. A job still queued or running is counted as
pending and left out of every other count. A commit with more than one run of
the same event, such as a push to two branches, is a pair only when each event
has one first attempt, and otherwise its jobs count as lone.

It reads through the user's `gh` login and changes nothing. It stops, rather
than print counts with runs missing, when `gh run list` returns as many runs
as the limit it asked for, or an attempt holds more jobs than one page of
GitHub's answer.
"""
import argparse
import json
import statistics
import subprocess
import sys
from datetime import datetime

LIMIT = 1000
PER_PAGE = 100
SUCCESS = 'success'


def gh(*args):
    done = subprocess.run(('gh', *args), capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"gh {' '.join(args)} failed: {done.stderr.strip()}")
    return json.loads(done.stdout)


def when(stamp):
    return datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ') if stamp else None


def list_runs(repo, workflow, date, before):
    runs = gh('run', 'list', '-R', repo, '--workflow', workflow, '--created', date, '--limit', str(LIMIT),
              '--json', 'databaseId,event,headSha,headBranch,createdAt,attempt')
    if len(runs) >= LIMIT:
        sys.exit(f'gh run list returned {len(runs)} runs, its limit, so some may be missing. Narrow the day with '
                 '--before')
    if before:
        cutoff = f'{date}T{before}:00Z'
        runs = [run for run in runs if run['createdAt'] < cutoff]
    return sorted(runs, key=lambda run: (run['createdAt'], run['databaseId']))


def attempt_jobs(repo, run_id, attempt):
    answer = gh('api', f'repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page={PER_PAGE}')
    jobs = answer.get('jobs', [])
    if answer.get('total_count', len(jobs)) > len(jobs):
        sys.exit(f'run {run_id} attempt {attempt} holds {answer["total_count"]} jobs, more than one page of '
                 f'{len(jobs)}')
    return jobs


def annotations(repo, job_id):
    return gh('api', f'repos/{repo}/check-runs/{job_id}/annotations')


def rows_of(runs, jobs_for):
    """Return one row per job of every attempt, from runs and a function (run id, attempt) -> jobs."""
    rows = []
    for run in runs:
        for attempt in range(1, run['attempt'] + 1):
            for job in jobs_for(run['databaseId'], attempt):
                queued, started, ended = when(job['created_at']), when(job['started_at']), when(job['completed_at'])
                runner = job.get('runner_name') or None
                pending = job['status'] != 'completed'
                if runner and started and queued:
                    wait = (started - queued).total_seconds()
                elif not pending and ended and queued:
                    wait = (ended - queued).total_seconds()
                else:
                    wait = None
                rows.append({
                    'created': run['createdAt'], 'run': run['databaseId'], 'attempt': attempt,
                    'event': run['event'], 'branch': run['headBranch'], 'sha': run['headSha'],
                    'job': job['name'], 'job_id': job['id'], 'conclusion': job['conclusion'] or job['status'],
                    'pending': pending, 'runner': runner, 'steps': len(job.get('steps') or []), 'wait': wait,
                })
    return rows


def groups(rows):
    """Split the finished rows into pairs, a list of (push row, pull_request row), and lone rows."""
    finished = [row for row in rows if not row['pending']]
    firsts = {}
    for row in finished:
        if row['attempt'] == 1:
            firsts.setdefault((row['sha'], row['job']), []).append(row)
    pairs, paired = [], set()
    for (sha, job), found in firsts.items():
        events = [row['event'] for row in found]
        if sorted(events) == ['pull_request', 'push']:
            push = next(row for row in found if row['event'] == 'push')
            pull = next(row for row in found if row['event'] == 'pull_request')
            pairs.append((push, pull))
            paired.update((id(push), id(pull)))
    lone = [row for row in finished if id(row) not in paired]
    return pairs, lone


def lost(row):
    return row['conclusion'] != SUCCESS


def summary(rows):
    pairs, lone = groups(rows)
    pending = sum(row['pending'] for row in rows)
    split = [0, 0, 0]
    by_event = {'push': 0, 'pull_request': 0}
    for push, pull in pairs:
        split[lost(push) + lost(pull)] += 1
        by_event['push'] += lost(push)
        by_event['pull_request'] += lost(pull)
    finished = [row for row in rows if not row['pending']]
    ran = sorted(row['wait'] for row in finished if row['runner'] and row['wait'] is not None)
    never = sorted(row['wait'] for row in finished if not row['runner'] and row['wait'] is not None)
    return {
        'jobs': len(rows), 'pending': pending,
        'no_runner': sum(1 for row in finished if not row['runner']),
        'pairs': len(pairs), 'pair_jobs_lost': sum(by_event.values()), 'split': split, 'by_event': by_event,
        'lone': len(lone), 'lone_reruns': sum(row['attempt'] > 1 for row in lone),
        'lone_lost': sum(lost(row) for row in lone),
        'lone_lost_reruns': sum(lost(row) and row['attempt'] > 1 for row in lone),
        'wait_ran': (ran[0], statistics.median(ran), ran[-1]) if ran else None,
        'wait_never': (never[0], never[-1]) if never else None,
    }


def seconds(value):
    return '-' if value is None else f'{value:.0f}'


def report(rows, notes=None):
    lines = ['created\trun\tattempt\tevent\tbranch\tsha\tjob\tconclusion\twait_s\trunner\tsteps']
    for row in rows:
        lines.append('\t'.join((row['created'], str(row['run']), str(row['attempt']), row['event'], row['branch'],
                                row['sha'][:7], row['job'], row['conclusion'], seconds(row['wait']),
                                row['runner'] or 'none', str(row['steps']))))
        for level, message in (notes or {}).get(row['job_id'], []):
            lines.append(f'\t{level}: {message}')
    s = summary(rows)
    lines += [
        '',
        f"{s['jobs']} jobs, {s['pending']} still pending, {s['no_runner']} of the finished ones never got a runner.",
        f"{s['pairs']} pairs, {2 * s['pairs']} jobs, {s['pair_jobs_lost']} did not succeed: "
        f"{s['by_event']['push']} push and {s['by_event']['pull_request']} pull_request.",
        f"Pairs that lost no job, one, both: {s['split'][0]}, {s['split'][1]}, {s['split'][2]}.",
        f"{s['lone']} lone jobs, {s['lone_reruns']} of them reruns, {s['lone_lost']} did not succeed, "
        f"{s['lone_lost_reruns']} of those reruns.",
    ]
    if s['wait_ran']:
        low, mid, high = s['wait_ran']
        lines.append(f'Wait for a runner, among jobs that got one: {low:.0f} s shortest, {mid:.0f} s median, '
                     f'{high:.0f} s longest.')
    if s['wait_never']:
        low, high = s['wait_never']
        lines.append(f'Queued to cancelled, among jobs that never got a runner: {low:.0f} s to {high:.0f} s.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('repo')
    parser.add_argument('--workflow', required=True)
    parser.add_argument('--date', required=True, help='a UTC day, YYYY-MM-DD')
    parser.add_argument('--before', help='keep runs created before this UTC time, HH:MM')
    parser.add_argument('--annotations', action='store_true')
    args = parser.parse_args(argv)
    try:
        datetime.strptime(args.date, '%Y-%m-%d')
        if args.before:
            datetime.strptime(args.before, '%H:%M')
    except ValueError as error:
        sys.exit(f'bad --date or --before: {error}')
    runs = list_runs(args.repo, args.workflow, args.date, args.before)
    rows = rows_of(runs, lambda run_id, attempt: attempt_jobs(args.repo, run_id, attempt))
    notes = {}
    if args.annotations:
        for row in rows:
            if not row['pending'] and not row['runner']:
                notes[row['job_id']] = [(note['annotation_level'], note['message'])
                                        for note in annotations(args.repo, row['job_id'])]
    print(report(rows, notes))


if __name__ == '__main__':
    main()
