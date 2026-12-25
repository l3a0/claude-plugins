#!/usr/bin/env python3
"""Turn a To Do export into a plan for Reminders, and check the finished copy against it.

Usage:
    python3 -I plan.py make <run folder> [--group NAME] [--account iCloud] [--completed keep|skip]
                                         [--leftover-steps keep|tick]
    python3 -I plan.py keys <run folder> <list name>
    python3 -I plan.py compare <run folder>

`make` reads export.json, which read_todo.js saved, and writes plan.json, which reminders.swift reads. To Do shows
dates and repeats as English text, so each one is parsed here. A text this script does not know stops it, with every
such text listed and no plan written, because a guess would put a wrong date in a list the owner relies on.

`keys` prints the key presses that nest a list's steps and paste its files, counted from the plan's own rows.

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


def read_items(items, read_on):
    """The due day, the reminder's day and time, and the repeat, from a task's date labels."""
    out = {'due': None, 'remind': None, 'repeat': None}
    for item in items:
        if m := re.fullmatch(r'Remind me at (.+?) \| (.+)', item):
            key, value = 'remind', (read_day(m[2], read_on), read_time(m[1]))
        elif m := re.fullmatch(r'(?:Due|Overdue)[ ,|]+(.+)', item):
            key, value = 'due', read_day(m[1], read_on)
        elif item.startswith('Repeat'):
            key, value = 'repeat', read_repeat(item)
        elif re.match(r'(Added to )?My Day', item):
            continue
        else:
            raise Unknown(f'label {item!r}')
        if out[key] is not None:
            raise Unknown(f'second {key} label {item!r}')
        out[key] = value
    return out


def plan_note(task, dropped):
    """The task's note, with what Reminders has no field for written under it so nothing is lost silently."""
    parts = [task['note'].strip()] if task['note'].strip() else []
    parts += [f'{link["text"] or "Link"}: {link["url"]}' for link in task['links'] if link['url'] not in task['note']]
    if task['categories']:
        parts.append('Categories in To Do: ' + task['categories'].replace(' | ', ', '))
    parts += [f'File kept outside Reminders: {name}' for name in dropped]
    return '\n\n'.join(parts)


def plan_task(task, read_on, leftover, warn):
    labels = read_items(task['items'], read_on)
    due, remind, repeat = labels['due'], labels['remind'], labels['repeat']
    # A file reads as "PNG | name | 3.2MB  Image", so the name is the part that follows the type.
    names = [f.split(' | ')[1] if ' | ' in f else f for f in task['files']]
    out = {'title': task['title'], 'priority': STARRED if task['important'] else 0, 'done': task['done'],
           'due': None, 'time': None, 'alarm': None, 'repeat': None, 'completed': None,
           'images': [n for n in names if IMAGE.search(n)],
           'note': plan_note(task, [n for n in names if not IMAGE.search(n)]),
           'steps': [{'title': s['title'], 'done': s['done'] or (task['done'] and leftover == 'tick')}
                     for s in task['steps']]}
    if remind and due in (None, remind[0]):
        out['due'], out['time'] = str(remind[0]), remind[1]
    elif due:
        out['due'] = str(due)
    if task['done']:
        m = re.fullmatch(r'Completed (?:by .+? )?(?:on )?(.+)', task['stamp'])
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


def make(folder, group, account, completed, leftover):
    export = json.loads((folder / 'export.json').read_text(encoding='utf-8'))
    read_on = dt.date.fromisoformat(export['readOn'])
    problems, notices, lists = [], [], []
    if not export['lists']:
        problems.append('the export holds no list')
    for source in export['lists']:
        tasks = []
        for n, task in enumerate(source['tasks'], 1):
            if task['done'] and completed == 'skip':
                continue
            where = f'{source["name"]}, task {n} ({task["title"][:50]})'
            try:
                tasks.append(plan_task(task, read_on, leftover, lambda text, where=where: notices.append(f'{where}: {text}')))
            except Unknown as e:
                problems.append(f'{where}: cannot read {e}')
        lists.append({'name': source['name'], 'tasks': tasks})
    if len({s['name'] for s in lists}) != len(lists):
        problems.append('two lists share a name')
    for line in notices:
        print('note:', line)
    if problems:
        for line in problems:
            print('stop:', line)
        print(f'{len(problems)} problems, so no plan was written.')
        return 1
    plan = {'account': account, 'group': group, 'lists': lists}
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding='utf-8')
    for s in lists:
        done = sum(t['done'] for t in s['tasks'])
        print(f'{s["name"]}: {len(s["tasks"]) - done} open and {done} completed tasks, '
              f'{sum(len(t["steps"]) for t in s["tasks"])} steps, {sum(len(t["images"]) for t in s["tasks"])} images, '
              f'{sum(t["repeat"] is not None for t in s["tasks"])} repeating')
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


def paste_rows(tasks):
    """Each image with the row its task sits on, counting tasks and steps from 1, all of them showing."""
    out, row = [], 1
    for n, task in enumerate(tasks, 1):
        out += [{'image': image, 'row': row, 'task': n, 'title': task['title']} for image in task['images']]
        row += 1 + len(task['steps'])
    return out


def keys(folder, name):
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    tasks = next((s['tasks'] for s in plan['lists'] if s['name'] == name), None)
    if tasks is None:
        print(f'stop: the plan has no list named {name!r}')
        return 1
    print('Nest, from the first row selected:')
    for k in nest_keys(tasks):
        extend = f', shift+Down x{k["extend"]}' if k['extend'] else ''
        print(f'  Down x{k["down"]}{extend}, cmd+]    # task {k["task"]}: {k["title"][:50]}')
    print('Paste, by row from the top:')
    for p in sorted(paste_rows(tasks), key=lambda p: p['image']):
        print(f'  {p["image"]} on row {p["row"]}    # task {p["task"]}: {p["title"][:50]}')
    return 0


def differences(plan, ids, back):
    """Every way the reminders read back differ from the plan, as one line each."""
    out = []
    for source in plan['lists']:
        name = source['name']
        if name not in ids or name not in back:
            out.append(f'{name}: the list is missing')
            continue
        if back[name]['account'] != plan['account']:
            out.append(f'{name}: sits in {back[name]["account"]}, not {plan["account"]}')
        found = {r['id']: r for r in back[name]['reminders']}
        seen = set()

        def check(entry, want, where, name=name, found=found, seen=seen):
            got = found.get(entry)
            seen.add(entry)
            if got is None:
                out.append(f'{name}, {where}: missing')
                return
            out.extend(f'{name}, {where}: {k} is {got[k]!r}, not {v!r}' for k, v in want.items() if got[k] != v)

        if len(ids[name]['tasks']) != len(source['tasks']):
            out.append(f'{name}: {len(ids[name]["tasks"])} tasks were created, not {len(source["tasks"])}')
        for n, (task, made) in enumerate(zip(source['tasks'], ids[name]['tasks']), 1):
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
    m.add_argument('--group', default='')
    m.add_argument('--account', default='iCloud')
    m.add_argument('--completed', choices=['keep', 'skip'], default='keep')
    m.add_argument('--leftover-steps', choices=['keep', 'tick'], default='keep')
    k = sub.add_parser('keys')
    k.add_argument('folder', type=pathlib.Path)
    k.add_argument('list')
    c = sub.add_parser('compare')
    c.add_argument('folder', type=pathlib.Path)
    a = p.parse_args()
    if a.command == 'make':
        return make(a.folder, a.group, a.account, a.completed, a.leftover_steps)
    return keys(a.folder, a.list) if a.command == 'keys' else compare(a.folder)


if __name__ == '__main__':
    sys.exit(main())
