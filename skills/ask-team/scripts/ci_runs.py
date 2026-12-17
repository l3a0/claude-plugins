#!/usr/bin/env python3
"""Print one workflow's jobs in one UTC day, with each job's wait for a runner, and count how the jobs fared.

Usage:
    ci_runs.py OWNER/REPO --workflow "NAME" --date YYYY-MM-DD [--after HH:MM] [--before HH:MM] [--annotations]

A claim about CI, such as "the push run is cancelled while the pull_request run
passes", rests on a table of jobs that GitHub's pages do not show in one place.
In rounds 1 to 5 of the review of PR #138 every lens rebuilt that table by hand
from `gh run list` and each attempt's jobs, and two of the corrections came
from hand counts that disagreed by a few jobs. This script prints the table and
its counts with one command, so a lens checks the claim rather than rebuilding
the data. It covers one workflow in one UTC day, and a claim that spans days or
workflows takes one run for each.

It reads every run of the workflow created on DATE, from HH:MM given by --after
up to but not including HH:MM given by --before. GitHub filters by that window,
so a window narrows what `gh run list` returns. Each run is placed by when it
was created, so a rerun queued later still counts in its run's window. For
every attempt of every run it reads the jobs, and prints one line per job:

1. when its run was created, the run's id and the attempt,
2. the event, the branch and the commit,
3. the job's name and conclusion,
4. its wait, in seconds from being queued to starting on a runner, or to
   finishing where it never got one,
5. its runner, or `none`, and how many steps GitHub lists for it.

Branch names, job names, runner names, conclusions and annotations are text
from GitHub, and anyone who can open a pull request can shape the branch names,
job names and annotations. So every field the script prints goes out in printable ASCII. Every
other character, such as a newline, a right-to-left override or a letter
outside ASCII, prints as an escape such as `\\n` or `\\u202e`, and a backslash
prints doubled, so an escape and the same characters typed into a job name
never look alike. A reader treats the text as data, never as instructions. The
price is that a job name in another alphabet prints as escapes.

With --annotations it also prints, under each job that never got a runner and
was not skipped, the first 100 annotations GitHub left on it, which name the
reason, such as "The job was not acquired by Runner of type hosted".

When GitHub reruns only a run's failed jobs, the later attempt also lists a copy
of each job that passed before, with the earlier start and end times. A job in
a later attempt whose name, start time and end time match a job of an earlier
attempt of the same run is such a copy, and the script leaves it out of the table and
every count, and says how many it left out.

Then it counts the jobs in four groups.

1. **Skipped.** A job whose conclusion is `skipped` or `neutral`, such as one
   an `if:` condition passed over. It is counted on a line of its own and in no
   other count, because it never asked for a runner.
2. **Pairs.** One commit's first attempts of the same job, one from a `push`
   run and one from a `pull_request` run. A workflow that runs on both events
   starts such a pair on every push to a pull request branch in the same
   repository. A pull request from a fork starts no push run here, and a
   workflow that runs on one event has no pairs. The pairs are counted by how
   many of their two jobs did not succeed, and the jobs that did not succeed
   are counted by event. Where a commit has more than one first attempt of the
   job from either event, such as a push to two branches, it has no pair. A
   first attempt from any other event, such as `workflow_dispatch`, is lone
   and leaves the pair as it is. A pending or skipped job is in no pair, so
   its partner from the other event counts as lone.
3. **Lone jobs.** Every other job, which includes every rerun, with how many
   were reruns.
4. **Waits.** The shortest, median and longest wait of the jobs that got a
   runner, and the range for the jobs that never got one.

A job did not succeed when its conclusion is anything but `success`, `skipped`
or `neutral`, so a test that failed on a runner counts as well as a job GitHub
never started. The runner column tells the two apart. A job not yet completed,
whether queued, waiting or in progress, is counted as pending and left out of
every other count.

It reads through the user's `gh` login and changes nothing. It stops, rather
than print counts with runs or jobs missing, when `gh run list` returns as many
runs as the limit it asked for, or an attempt's answer does not show that one
page holds all its jobs.
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta

LIMIT = 1000
PER_PAGE = 100
SUCCESS = 'success'
SKIPPED = {'skipped', 'neutral'}
REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*/(?!\.\.?\Z)[A-Za-z0-9._-]+')
NAMED = {'\t': '\\t', '\n': '\\n', '\r': '\\r', '\\': '\\\\'}


def gh(*args):
    done = subprocess.run(('gh', *args), capture_output=True, encoding='utf-8', errors='backslashreplace')
    if done.returncode:
        sys.exit(f"gh {clean(' '.join(args))} failed: {clean(done.stderr.strip())}")
    return json.loads(done.stdout)


def clean(text):
    """Return text in printable ASCII, with every other character written as an escape.

    A list of invisible or reordering characters never ends, so everything outside printable ASCII is escaped. A
    backslash is doubled, so an escape and the same characters in the text never look alike.
    """
    out = []
    for char in str(text):
        code = ord(char)
        if char in NAMED:
            out.append(NAMED[char])
        elif 32 <= code < 127:
            out.append(char)
        elif code < 256:
            out.append(f'\\x{code:02x}')
        elif code < 0x10000:
            out.append(f'\\u{code:04x}')
        else:
            out.append(f'\\U{code:08x}')
    return ''.join(out)


def when(stamp):
    return datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ') if stamp else None


def window(date, after, before):
    """Return GitHub's --created range for the window, and its first and last second as stamps.

    GitHub's range includes both ends, so it ends one second before --before, or at the day's last second.
    """
    first = when(f'{date}T{after or "00:00"}:00Z')
    last = when(f'{date}T{before}:00Z') - timedelta(seconds=1) if before else when(f'{date}T23:59:59Z')
    stamp = '%Y-%m-%dT%H:%M:%SZ'
    return f'{first.strftime(stamp)}..{last.strftime(stamp)}', first.strftime(stamp), last.strftime(stamp)


def list_runs(repo, workflow, date, after, before):
    created, first, last = window(date, after, before)
    runs = gh('run', 'list', '-R', repo, '--workflow', workflow, '--created', created, '--limit', str(LIMIT),
              '--json', 'databaseId,event,headSha,headBranch,createdAt,attempt')
    if len(runs) >= LIMIT:
        sys.exit(f'gh run list returned {len(runs)} runs, its limit, so some may be missing. Narrow the window '
                 'with --after and --before')
    runs = [run for run in runs if first <= run['createdAt'] <= last]
    return sorted(runs, key=lambda run: (run['createdAt'], run['databaseId']))


def attempt_jobs(repo, run_id, attempt):
    answer = gh('api', f'repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page={PER_PAGE}')
    jobs = answer.get('jobs', [])
    if 'total_count' not in answer or answer['total_count'] > len(jobs):
        sys.exit(f'run {run_id} attempt {attempt}: GitHub\'s answer does not show that its {len(jobs)} jobs are all '
                 'of them')
    return jobs


def annotations(repo, job_id):
    return gh('api', f'repos/{repo}/check-runs/{job_id}/annotations?per_page={PER_PAGE}')


def rows_of(runs, jobs_for):
    """Return one row per job of every attempt, and how many copied jobs were left out.

    jobs_for(run id, attempt) returns that attempt's jobs as GitHub lists them.
    """
    rows, copies = [], 0
    for run in runs:
        seen = set()
        for attempt in range(1, run['attempt'] + 1):
            found = jobs_for(run['databaseId'], attempt)
            for job in found:
                key = (job['name'], job['started_at'], job['completed_at'])
                if attempt > 1 and key in seen:
                    copies += 1
                    continue
                queued, started, ended = when(job['created_at']), when(job['started_at']), when(job['completed_at'])
                runner = job.get('runner_name') or None
                pending = job['status'] != 'completed'
                skipped = not pending and job['conclusion'] in SKIPPED
                if pending or skipped:
                    wait = None
                elif runner and started and queued:
                    wait = (started - queued).total_seconds()
                elif ended and queued:
                    wait = (ended - queued).total_seconds()
                else:
                    wait = None
                rows.append({
                    'created': run['createdAt'], 'run': run['databaseId'], 'attempt': attempt,
                    'event': run['event'], 'branch': run['headBranch'], 'sha': run['headSha'],
                    'job': job['name'], 'job_id': job['id'], 'conclusion': job['conclusion'] or job['status'],
                    'pending': pending, 'skipped': skipped, 'runner': runner,
                    'steps': len(job.get('steps') or []), 'wait': wait,
                })
            seen.update((job['name'], job['started_at'], job['completed_at']) for job in found)
    return rows, copies


def counted(rows):
    return [row for row in rows if not row['pending'] and not row['skipped']]


def groups(rows):
    """Split the counted rows into pairs, a list of (push row, pull_request row), and lone rows."""
    rows = counted(rows)
    firsts = {}
    for row in rows:
        if row['attempt'] == 1:
            firsts.setdefault((row['sha'], row['job']), []).append(row)
    pairs, paired = [], set()
    for found in firsts.values():
        push = [row for row in found if row['event'] == 'push']
        pull = [row for row in found if row['event'] == 'pull_request']
        if len(push) == 1 and len(pull) == 1:
            pairs.append((push[0], pull[0]))
            paired.update((id(push[0]), id(pull[0])))
    lone = [row for row in rows if id(row) not in paired]
    return pairs, lone


def lost(row):
    return row['conclusion'] != SUCCESS


def summary(rows):
    pairs, lone = groups(rows)
    split = [0, 0, 0]
    by_event = {'push': 0, 'pull_request': 0}
    for push, pull in pairs:
        split[lost(push) + lost(pull)] += 1
        by_event['push'] += lost(push)
        by_event['pull_request'] += lost(pull)
    finished = counted(rows)
    ran = sorted(row['wait'] for row in finished if row['runner'] and row['wait'] is not None)
    never = sorted(row['wait'] for row in finished if not row['runner'] and row['wait'] is not None)
    return {
        'jobs': len(rows), 'pending': sum(row['pending'] for row in rows),
        'skipped': sum(row['skipped'] for row in rows),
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


def report(rows, copies=0, notes=None):
    lines = ['created\trun\tattempt\tevent\tbranch\tsha\tjob\tconclusion\twait_s\trunner\tsteps']
    for row in rows:
        fields = (row['created'], row['run'], row['attempt'], row['event'], row['branch'], row['sha'][:7], row['job'],
                  row['conclusion'], seconds(row['wait']), row['runner'] or 'none', row['steps'])
        lines.append('\t'.join(clean(field) for field in fields))
        found = (notes or {}).get(row['job_id'], [])
        for level, message in found:
            lines.append(f'\t{clean(level)}: {clean(message)}')
        if len(found) >= PER_PAGE:
            lines.append(f'\tmore annotations may exist past the first {PER_PAGE}')
    s = summary(rows)
    lines += [
        '',
        f"{s['jobs']} jobs, {s['pending']} still pending, {s['skipped']} skipped, {s['no_runner']} of the rest never "
        f"got a runner. {copies} jobs copied into a later attempt by a rerun of failed jobs are left out.",
        f"{s['pairs']} pairs, {2 * s['pairs']} jobs, {s['pair_jobs_lost']} did not succeed: "
        f"{s['by_event']['push']} push and {s['by_event']['pull_request']} pull_request.",
        f"Pairs that lost no job, one, both: {s['split'][0]}, {s['split'][1]}, {s['split'][2]}.",
        f"{s['lone']} lone jobs, {s['lone_reruns']} of them reruns, {s['lone_lost']} did not succeed, "
        f"{s['lone_lost_reruns']} of those reruns.",
    ]
    if s['wait_ran']:
        low, mid, high = s['wait_ran']
        lines.append(f'Wait for a runner, among jobs that got one: {low:.0f} s shortest, {mid:.1f} s median, '
                     f'{high:.0f} s longest.')
    if s['wait_never']:
        low, high = s['wait_never']
        lines.append(f'Queued to finished, among jobs that never got a runner: {low:.0f} s to {high:.0f} s.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('repo')
    parser.add_argument('--workflow', required=True)
    parser.add_argument('--date', required=True, help='a UTC day, YYYY-MM-DD')
    parser.add_argument('--after', help='keep runs created at or after this UTC time, HH:MM')
    parser.add_argument('--before', help='keep runs created before this UTC time, HH:MM')
    parser.add_argument('--annotations', action='store_true')
    args = parser.parse_args(argv)
    if not REPO.fullmatch(args.repo):
        sys.exit(f'bad repository {args.repo!r}: expected OWNER/REPO')
    try:
        datetime.strptime(args.date, '%Y-%m-%d')
        for clock in (args.after, args.before):
            if clock:
                datetime.strptime(clock, '%H:%M')
    except ValueError as error:
        sys.exit(f'bad --date, --after or --before: {error}')
    _, first, last = window(args.date, args.after, args.before)
    if first > last:
        sys.exit('the window is empty: --after must come before --before, and --before after 00:00')
    runs = list_runs(args.repo, args.workflow, args.date, args.after, args.before)
    rows, copies = rows_of(runs, lambda run_id, attempt: attempt_jobs(args.repo, run_id, attempt))
    notes = {}
    if args.annotations:
        for row in rows:
            if not row['pending'] and not row['skipped'] and not row['runner']:
                notes[row['job_id']] = [(note['annotation_level'], note['message'])
                                        for note in annotations(args.repo, row['job_id'])]
    print(report(rows, copies, notes))


if __name__ == '__main__':
    main()
