#!/usr/bin/env python3
"""Turn a To Do export into a plan for Reminders, and check the finished copy against it.

Usage:
    python3 -I plan.py make <run folder> [--account iCloud] [--completed keep|skip] [--leftover-steps keep|tick]
    python3 -I plan.py keys <run folder> <list number>
    python3 -I plan.py compare <run folder>

`make` reads export.json, which read_todo.js saved, and writes plan.json, which reminders.swift reads. It reads the last
plan.json first, so each file keeps its number. To Do shows
dates and repeats as English text, so each one is parsed here. A text this script does not know stops it, with the first
such text of each task listed and no plan written, because a guess would put a wrong date in a list the owner relies on.
It also names a file under `files/` for each attachment, so no name from To Do reaches a command or a path.

`keys` prints the key presses that nest a list's steps and paste its images, counted from the plan's own rows. A PDF is
pasted as the page images `reminders.swift pages` made from it. It takes the list's number, which `make` prints, for the
same reason as the file names. Text from To Do prints in quotes with line breaks escaped,
so a title cannot pass for a line of output.

`compare` reads back.json, which `reminders.swift dump` wrote, and lists every way it differs from the plan. It exits 1
if there is one. Reminders gives a script no way to read which task a step sits under or what images it carries, so
those two are checked by eye.
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import sys

MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
          'november', 'december']
DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
UNITS = {'daily': 'day', 'weekly': 'week', 'monthly': 'month', 'yearly': 'year'}
NEAR = {'today': 0, 'later today': 0, 'tomorrow': 1, 'yesterday': -1}
IMAGE = re.compile(r'\.(png|jpe?g|heic|gif|tiff?)$', re.I)
PAGE = re.compile(r'-page-(\d+)\.png$')  # The page images reminders.swift makes, such as 7-page-1.png
STARRED = 1  # The priority Reminders shows as !!!


class Unknown(Exception):
    """A text from To Do that this script does not know how to read."""


def read_day(text, read_on):
    """The date a To Do label names. To Do leaves the year out for the current year, so the day the export was read
    fills it in, and the weekday in the label has to agree."""
    text = text.strip().strip(',').strip()
    if text.lower() in NEAR:
        return read_on + dt.timedelta(days=NEAR[text.lower()])
    m = re.fullmatch(r'(?:([A-Za-z]{3,9}),? )?([A-Za-z]+) (\d{1,2})(?:, (\d{4}))?', text)
    if not m or m[2].lower() not in MONTHS:
        raise Unknown(f'date {text!r}')
    try:
        day = dt.date(int(m[4] or read_on.year), MONTHS.index(m[2].lower()) + 1, int(m[3]))
    except ValueError:
        raise Unknown(f'date {text!r}') from None
    if m[1] and not DAYS[day.weekday()].startswith(m[1].lower()):
        raise Unknown(f'date {text!r}, because {day} is a {DAYS[day.weekday()].title()}')
    return day


def read_time(text):
    m = re.fullmatch(r'(\d{1,2}):(\d{2})(?:\s*([AP])M)?', text.strip(), re.I)
    if not m:
        raise Unknown(f'time {text!r}')
    hour, minute = int(m[1]), int(m[2])
    if m[3]:
        if not 1 <= hour <= 12:
            raise Unknown(f'time {text!r}')
        hour = hour % 12 + (12 if m[3].upper() == 'P' else 0)
    if hour > 23 or minute > 59:
        raise Unknown(f'time {text!r}')
    return f'{hour:02d}:{minute:02d}'


def read_repeat(text):
    """A repeat label as a unit, an interval and the weekdays it names. To Do's own code writes `Daily`, `Weekdays`,
    `Weekly, Monday, Friday`, `Monthly`, `Yearly` or `Every 2 weeks, Monday`, and a bare `Repeat` for a pattern it
    has no words for."""
    parts = [p.strip() for p in text.split('|')]
    parts = [p for p in parts if p and p != 'Repeat' and not p.startswith('This task is repeating')]
    words = [w.strip() for w in ','.join(parts).split(',') if w.strip()]
    if not words:
        raise Unknown('repeat with no pattern shown')
    head, days = words[0].lower(), [w.lower() for w in words[1:]]
    if head == 'weekdays' and not days:
        return {'unit': 'week', 'interval': 1, 'days': DAYS[:5]}
    m = re.fullmatch(r'every (\d+) (day|week|month|year)s', head)
    if head in UNITS:
        unit, interval = UNITS[head], 1
    elif m and int(m[1]) > 1:
        unit, interval = m[2], int(m[1])
    else:
        raise Unknown(f'repeat {", ".join(words)!r}')
    if any(d not in DAYS for d in days) or (days and unit != 'week') or len(set(days)) != len(days):
        raise Unknown(f'repeat {", ".join(words)!r}')
    return {'unit': unit, 'interval': interval, 'days': sorted(days, key=DAYS.index)}


def read_items(items, read_on, done=False):
    """The due day, the reminder's day and time, the repeat and the assignee, from a task's labels. A completed task's
    repeat is not read, because the copy does not carry it."""
    out = {'due': None, 'remind': None, 'repeat': None, 'assigned': None}
    for item in items:
        if m := re.fullmatch(r'Remind me at (.+?) \| (.+)', item):
            key, value = 'remind', (read_day(m[2], read_on), read_time(m[1]))
        elif m := re.fullmatch(r'(?:Due|Overdue)[ ,|]+(.+)', item):
            key, value = 'due', read_day(m[1], read_on)
        elif item.startswith('Repeat'):
            if done:
                continue
            key, value = 'repeat', read_repeat(item)
        elif re.match(r'Assigned to .', item):
            key, value = 'assigned', item
        elif re.match(r'(Added to )?My Day', item):
            continue
        else:
            raise Unknown(f'label {item!r}')
        if out[key] is not None:
            raise Unknown(f'second {key} label {item!r}')
        out[key] = value
    return out


def plan_note(task, assigned, kept):
    """The task's note, with what Reminders has no field for written under it."""
    shown = re.findall(r'https?://\S+', task['note'])
    parts = [task['note'].strip()] if task['note'].strip() else []
    parts += [f'{link["text"] or "Link"}: {link["url"]}' for link in task['links'] if link['url'] not in shown]
    if task['categories']:
        parts.append('Categories in To Do: ' + task['categories'].replace(' | ', ', '))
    parts += [f'{assigned} in To Do'] if assigned else []
    parts += [f'File kept outside Reminders: {f["name"]}, saved as {f["save"]}' for f in kept]
    return '\n\n'.join(parts)


def read_file(label):
    """One attachment's name and size. A label reads as `PNG | name.png | 3.2MB  Image`."""
    name, size = label, ''
    before, _, after = label.rpartition(' | ')
    if before and (found := re.match(r'[0-9.,]+ ?(?:[KMG]?B|bytes)(?:  |$)', after)):
        name, size = before, found[0].strip()
    return name.partition(' | ')[2] or name, size


def plan_file(name, size, files, nth=0):
    """One attachment and the file to save it as. The same name and size on two tasks is one file, and `files` holds those
    named so far. Twice on one task is two files, because To Do gives photos a name made from the minute, so `nth` counts
    the ones with this name and size earlier on the task."""
    if (name, size, nth) not in files:
        ending = re.search(r'\.[A-Za-z0-9]{1,5}$', name)
        files[name, size, nth] = {'name': name, 'size': size, 'save': f'{len(files) + 1}{ending[0].lower() if ending else ""}'}
    return files[name, size, nth]


def plan_task(task, read_on, leftover, warn, files):
    labels = read_items(task['items'], read_on, task['done'])
    due, remind, repeat = labels['due'], labels['remind'], labels['repeat']
    if remind and not due and remind[0] < read_on and not task['done']:
        # With nothing left to alert, the alert's day would only make the task look overdue.
        warn(f'its only date is an alert set for {remind[0]}, which has passed, so it gets no date')
        remind = None
    names = [read_file(f) for f in task['files']]
    attached = [plan_file(*f, files, names[:n].count(f)) for n, f in enumerate(names)]
    pdfs = [f for f in attached if f['save'].endswith('.pdf')]
    out = {'title': task['title'], 'priority': STARRED if task['important'] else 0, 'done': task['done'],
           'due': None, 'time': None, 'alarm': None, 'repeat': None, 'completed': None,
           'images': [f for f in attached if IMAGE.search(f['name'])],
           'pdfs': pdfs, 'others': [f for f in attached if f not in pdfs and not IMAGE.search(f['name'])],
           'note': plan_note(task, labels['assigned'], [f for f in attached if not IMAGE.search(f['name'])]),
           'steps': [{'title': s['title'], 'done': s['done'] or (task['done'] and leftover == 'tick')}
                     for s in task['steps']]}
    if remind and due in (None, remind[0]):
        out['due'], out['time'] = str(remind[0]), remind[1]
    elif due:
        out['due'] = str(due)
    if task['done']:
        m = re.fullmatch(r'Completed (?:by .+ on |by .+ (?=(?i:today|yesterday)$)|on )?(.+?)(?: by .+)?', task['stamp'])
        if not m:
            raise Unknown(f'completion date {task["stamp"]!r}')
        out['completed'] = str(read_day(m[1], read_on))
        return out
    if remind and remind[0] < read_on:
        warn(f'the alert set for {remind[0]} has passed, so it is left off')
    elif remind and out['time']:
        out['alarm'] = f'{remind[0]} {remind[1]}'
    elif remind:
        # Reminders shows the alert's day in place of the due day when the two differ, so the alert goes in the note.
        out['note'] = '\n\n'.join(filter(None, [out['note'], f'Alert in To Do: {remind[0]} at {remind[1]}']))
        warn(f'the alert on {remind[0]} is not on the due day, so it is left off and written in the note')
    if repeat:
        if not due:
            raise Unknown('repeat on a task with no due date')
        out['repeat'] = repeat
        if repeat['days'] == DAYS[:5]:
            warn('To Do shows "Weekdays" whatever the interval, so check that this one repeats every week')
    return out


def file_uses(lists):
    """Where each saved file goes: the list, the task, and which copy it is where the task holds several files with its
    name and size."""
    uses = {}
    for number, source in enumerate(lists, 1):
        for n, task in enumerate(source['tasks'], 1):
            held = task['images'] + task['pdfs'] + task['others']
            for f in held:
                twins = [t['save'] for t in held if (t['name'], t['size']) == (f['name'], f['size'])]
                copy = f', copy {twins.index(f["save"]) + 1} of {len(twins)}' if len(twins) > 1 else ''
                uses.setdefault(f['save'], []).append(f'list {number}, task {n} ({task["title"][:50]!r}){copy}')
    return uses


def make(folder, account, completed, leftover):
    export = json.loads((folder / 'export.json').read_text(encoding='utf-8'))
    read_on = dt.date.fromisoformat(export['readOn'])
    problems, notices, lists, files = [], [], [], {}
    if (folder / 'plan.json').exists():
        # A file already saved keeps its number, and the number of one no longer listed is not used again.
        last = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
        for name, size, nth, save in last.get('files', []):
            files[name, size, nth] = {'name': name, 'size': size, 'save': save}
        if 'files' not in last:
            notices.append('an older version of this script made the last plan, so a number may now mean another file. Check each file in '
                           'files/ against its save line, then run pages again')
    if not export['lists']:
        problems.append('the export holds no list')
    for source in export['lists']:
        tasks = []
        for n, task in enumerate(source['tasks'], 1):
            if task['done'] and completed == 'skip':
                continue
            where = f'{source["name"]!r}, task {n} ({task["title"][:50]!r})'
            try:
                tasks.append(plan_task(task, read_on, leftover,
                                       lambda text, where=where: notices.append(f'{where}: {text}'), files))
            except Unknown as e:
                problems.append(f'{where}: cannot read {e}')
        lists.append({'name': source['name'], 'tasks': tasks})
    if len({s['name'] for s in lists}) != len(lists):
        problems.append('two lists share a name')
    for line in notices:
        print('note:', line)
    uses = file_uses(lists)
    for save, at in uses.items():
        if len(at) > 1:
            print(f'note: {len(at)} tasks share files/{save}, because they show one name and size, so compare them in To Do: {"; ".join(at)}')
    if problems:
        for line in problems:
            print('stop:', line)
        print(f'{len(problems)} problems, so no plan was written.')
        return 1
    plan = {'account': account, 'lists': lists, 'files': [[*key, f['save']] for key, f in files.items()]}
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding='utf-8')
    for n, s in enumerate(lists, 1):
        done = sum(t['done'] for t in s['tasks'])
        print(f'list {n}, {s["name"]!r}: {len(s["tasks"]) - done} open and {done} completed tasks, '
              f'{sum(len(t["steps"]) for t in s["tasks"])} steps, {sum(len(t["images"]) for t in s["tasks"])} images, '
              f'{sum(len(t["pdfs"]) for t in s["tasks"])} PDFs, '
              f'{sum(t["repeat"] is not None for t in s["tasks"])} repeating')
    for f in files.values():
        if not (at := uses.get(f['save'])):
            continue
        more = f', and {len(at) - 1} more' if len(at) > 1 else ''
        print(f'save {f["name"]!r}, {f["size"] or "no size shown"}, as files/{f["save"]}    # {at[0]}{more}')
    return 0


def nest_keys(tasks):
    """Key presses that nest every step, starting with the list's first row selected. Down from a selected run of rows
    lands on the row after its last one."""
    keys, downs = [], 0
    for n, task in enumerate(tasks, 1):
        if n > 1:
            downs += 1
        if not task['steps']:
            continue
        keys.append({'task': n, 'title': task['title'], 'down': downs + 1, 'extend': len(task['steps']) - 1})
        downs = 0
    return keys


def page_images(saved, names):
    """The page images made from one PDF, in page order, out of the names in `files/`."""
    stem = saved.removesuffix('.pdf')
    pages = [(int(m[1]), name) for name in names if (m := PAGE.search(name)) and name[:m.start()] == stem]
    return [name for _, name in sorted(pages)]


def paste_rows(tasks, names=()):
    """Each image with the row its task sits on, counting tasks and steps from 1, all of them showing. A PDF gives its
    page images, or itself with no image where it has none yet."""
    out, row = [], 1
    for n, task in enumerate(tasks, 1):
        images = [(image['save'], None) for image in task['images']]
        for pdf in task['pdfs']:
            images += [(page, None) for page in page_images(pdf['save'], names)] or [(None, pdf['save'])]
        out += [{'image': image, 'pdf': pdf, 'row': row, 'task': n, 'title': task['title']} for image, pdf in images]
        row += 1 + len(task['steps'])
    return out


def keys(folder, number):
    lists = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))['lists']
    if not 1 <= number <= len(lists):
        print(f'stop: the plan has lists 1 to {len(lists)}')
        return 1
    tasks = lists[number - 1]['tasks']
    if any('pdfs' not in task for task in tasks):
        print('stop: an older version of this script made the plan, so run make again')
        return 1
    print(f'List {number}, {lists[number - 1]["name"]!r}')
    print('Nest, from the first row selected:')
    for k in nest_keys(tasks):
        extend = f', shift+Down x{k["extend"]}' if k['extend'] else ''
        print(f'  Down x{k["down"]}{extend}, cmd+]    # task {k["task"]}: {k["title"][:50]!r}')
    print('Paste, by row from the top:')
    rows = paste_rows(tasks, [f.name for f in (folder / 'files').glob('*.png')])
    order = {}  # One file at a time, because the clipboard holds one, and a PDF's pages in order.
    for p in rows:
        order.setdefault(p['image'], len(order))
    for p in sorted(rows, key=lambda p: (order[p['image']], p['row'])):
        what = f'files/{p["image"]} on' if p['image'] else f'no page images of files/{p["pdf"]} yet, for'
        print(f'  {what} row {p["row"]}    # task {p["task"]}: {p["title"][:50]!r}')
    print(f'{sum(p["image"] is not None for p in rows)} images to paste.')
    return 0


def differences(plan, ids, back):
    """Every way the reminders read back differ from the plan, as one line each."""
    out = []
    for source in plan['lists']:
        key, name = source['name'], repr(source['name'])
        if key not in ids or key not in back:
            out.append(f'{name}: the list is missing')
            continue
        if back[key]['account'] != plan['account']:
            out.append(f'{name}: sits in {back[key]["account"]}, not {plan["account"]}')
        found = {r['id']: r for r in back[key]['reminders']}
        seen = set()

        def check(entry, want, where, name=name, found=found, seen=seen):
            got = found.get(entry)
            seen.add(entry)
            if got is None:
                out.append(f'{name}, {where}: missing')
                return
            out.extend(f'{name}, {where}: {k} is {got[k]!r}, not {v!r}' for k, v in want.items() if got[k] != v)

        if len(ids[key]['tasks']) != len(source['tasks']):
            out.append(f'{name}: {len(ids[key]["tasks"])} tasks were created, not {len(source["tasks"])}')
        for n, (task, made) in enumerate(zip(source['tasks'], ids[key]['tasks']), 1):
            want = {k: task[k] for k in ('title', 'note', 'priority', 'done', 'due', 'time', 'alarm', 'repeat', 'completed')}
            check(made['id'], want, f'task {n}')
            if len(made['steps']) != len(task['steps']):
                out.append(f'{name}, task {n}: {len(made["steps"])} steps were created, not {len(task["steps"])}')
            for k, (step, entry) in enumerate(zip(task['steps'], made['steps']), 1):
                check(entry, {'title': step['title'], 'done': step['done']}, f'task {n}, step {k}')
        extra = len(set(found) - seen)
        if extra:
            out.append(f'{name}: {extra} reminders are not in the plan')
    return out


def compare(folder):
    plan, ids, back = (json.loads((folder / f).read_text(encoding='utf-8')) for f in ('plan.json', 'ids.json', 'back.json'))
    out = differences(plan, ids, back)
    for line in out:
        print('differs:', line)
    entries = sum(1 + len(t['steps']) for s in plan['lists'] for t in s['tasks'])
    print(f'{len(out)} differences over {entries} tasks and steps.')
    return 1 if out else 0


def main():
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    m = sub.add_parser('make')
    m.add_argument('folder', type=pathlib.Path)
    m.add_argument('--account', default='iCloud')
    m.add_argument('--completed', choices=['keep', 'skip'], default='keep')
    m.add_argument('--leftover-steps', choices=['keep', 'tick'], default='keep')
    k = sub.add_parser('keys')
    k.add_argument('folder', type=pathlib.Path)
    k.add_argument('list', type=int)
    c = sub.add_parser('compare')
    c.add_argument('folder', type=pathlib.Path)
    a = p.parse_args()
    if a.command == 'make':
        return make(a.folder, a.account, a.completed, a.leftover_steps)
    return keys(a.folder, a.list) if a.command == 'keys' else compare(a.folder)


if __name__ == '__main__':
    sys.exit(main())
