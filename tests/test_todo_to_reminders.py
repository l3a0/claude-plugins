#!/usr/bin/env python3
"""Check the todo-to-reminders skill's page reader and planner, on made-up tasks.

    python3 tests/test_todo_to_reminders.py

The reader runs under node on a stand-in page. The Swift tool needs a Mac and a Reminders account, so no test here
runs it, and one check holds only that it names every field the planner writes.
"""
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'skills/todo-to-reminders/scripts'
spec = importlib.util.spec_from_file_location('plan', SCRIPTS / 'plan.py')
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)
DAY = plan.dt.date(2026, 12, 25)
failures = 0


def check(name, got, want):
    global failures
    print(('ok   ' if got == want else 'FAIL ') + name + ('' if got == want else f'\n     got  {got!r}\n     want {want!r}'))
    failures += got != want


def refused(read, *args):
    try:
        return f'read as {read(*args)!r}'
    except plan.Unknown:
        return 'refused'


def task(title='Task', **more):
    return {'title': title, 'done': False, 'important': False, 'steps': [], 'items': [], 'categories': '', 'files': [],
            'links': [], 'note': '', 'stamp': 'Created on Fri, December 25', **more}


def planned(leftover='keep', **more):
    notices = []
    return plan.plan_task(task(**more), DAY, leftover, notices.append), notices


# --- dates and times -----------------------------------------------------------------------------------------------
for text, want in [('Mon, January 11, 2027', '2027-01-11'), ('Sat, June 6', '2026-06-06'), ('today', '2026-12-25'),
                   ('Tomorrow', '2026-12-26'), ('Yesterday', '2026-12-24'), ('March 8, 2025', '2025-03-08')]:
    check(f'the date {text!r}', str(plan.read_day(text, DAY)), want)
for text in ['Mon, June 6', 'February 30, 2027', 'lun., 11 janvier 2027', 'Soon', '']:
    check(f'the date {text!r} is refused', refused(plan.read_day, text, DAY), 'refused')
for text, want in [('8:00 AM', '08:00'), ('12:05 AM', '00:05'), ('12:30 PM', '12:30'), ('9:15 PM', '21:15'), ('21:15', '21:15')]:
    check(f'the time {text!r}', plan.read_time(text), want)
for text in ['13:00 PM', '0:30 AM', '24:00', '8 AM']:
    check(f'the time {text!r} is refused', refused(plan.read_time, text), 'refused')

# --- repeats, in the words To Do's own code writes -----------------------------------------------------------------
WORK = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday']
for text, want in [
    ('Daily', ('day', 1, [])), ('Weekdays', ('week', 1, WORK)), ('Weekly', ('week', 1, [])),
    ('Weekly, Monday', ('week', 1, ['monday'])), ('Monthly', ('month', 1, [])), ('Yearly', ('year', 1, [])),
    ('Every 3 days', ('day', 3, [])), ('Every 2 weeks, Thursday, Monday', ('week', 2, ['monday', 'thursday'])),
    ('Every 6 months', ('month', 6, [])), ('Every 2 years', ('year', 2, [])),
]:
    got = plan.read_repeat(f'Repeat | This task is repeating{text} | {text}')
    check(f'the repeat {text!r}', (got['unit'], got['interval'], got['days']), want)
check('a repeat whose days sit on their own line', plan.read_repeat('Repeat | Weekly | , Monday, Friday')['days'], ['monday', 'friday'])
for text in ['Repeat', 'Repeat | Every week', 'Repeat | Every 0 days', 'Repeat | Fortnightly', 'Repeat | Monthly, Monday',
             'Repeat | Weekly, Someday', 'Repeat | Weekly, Monday, Monday', 'Repeat | First Monday of the month']:
    check(f'the repeat {text!r} is refused', refused(plan.read_repeat, text), 'refused')
check('an unknown label is refused', refused(plan.read_items, ['Assigned to Sam'], DAY), 'refused')
check('a second due label is refused', refused(plan.read_items, ['Due today', 'Due tomorrow'], DAY), 'refused')

# --- a task --------------------------------------------------------------------------------------------------------
DUE = 'Due Mon, January 11, 2027'
got, notices = planned(items=[DUE, 'Remind me at 8:00 AM | Mon, January 11, 2027'], important=True)
check('an alert on the due day sets the time and the alert', (got['due'], got['time'], got['alarm'], got['priority'], notices),
      ('2027-01-11', '08:00', '2027-01-11 08:00', 1, []))
got, notices = planned(items=[DUE, 'Remind me at 9:15 PM | Wed, January 6, 2027'], note='Bring keys')
check('an alert on another day goes in the note', (got['due'], got['time'], got['alarm'], got['note'], len(notices)),
      ('2027-01-11', None, None, 'Bring keys\n\nAlert in To Do: 2027-01-06 at 21:15', 1))
got, notices = planned(items=[DUE, 'Remind me at 8:00 AM | Thu, July 17, 2025'])
check('an alert that has passed is left off', (got['due'], got['time'], got['alarm'], len(notices)), ('2027-01-11', None, None, 1))
got, _ = planned(items=['Remind me at 7:30 AM | Tomorrow'])
check('an alert with no due date sets one', (got['due'], got['time'], got['alarm']), ('2026-12-26', '07:30', '2026-12-26 07:30'))
check('Weekdays asks for a look', len(planned(items=[DUE, 'Repeat | Weekdays'])[1]), 1)
check('a repeat with no due date is refused', refused(lambda: planned(items=['Repeat | Daily'])), 'refused')
got, _ = planned(files=['PNG | a.png | 3.2MB  Image', 'PDF | b.pdf | 1MB  File'], categories='Blue category',
                 links=[{'text': 'Open', 'url': 'https://example.com/?a=1&b=2'}, {'text': 'x', 'url': 'https://example.com/n'}],
                 note='See https://example.com/n')
check('images are pasted and the rest goes in the note', (got['images'], got['note']),
      (['a.png'], 'See https://example.com/n\n\nOpen: https://example.com/?a=1&b=2\n\nCategories in To Do: Blue category\n\n'
                  'File kept outside Reminders: b.pdf'))
DONE = dict(done=True, stamp='Completed on Sun, June 7', items=['Overdue, Sat, June 6', 'Repeat | Yearly'],
            steps=[{'title': 'a', 'done': True}, {'title': 'b', 'done': False}])
got, _ = planned(**DONE)
check('a completed task keeps its dates and does not repeat', (got['due'], got['completed'], got['repeat'], got['alarm']),
      ('2026-06-06', '2026-06-07', None, None))
check('its unticked step stays unticked', [s['done'] for s in got['steps']], [True, False])
check('or is ticked when asked', [s['done'] for s in planned('tick', **DONE)[0]['steps']], [True, True])
check('an open task keeps an unticked step either way',
      [s['done'] for s in planned('tick', steps=[{'title': 'b', 'done': False}])[0]['steps']], [False])
check('a name in the completion line', planned(done=True, stamp='Completed by Sam on Sun, June 7')[0]['completed'], '2026-06-07')
check('a completed task with no completion date is refused', refused(lambda: planned(done=True)), 'refused')

# --- keys ----------------------------------------------------------------------------------------------------------
step = [{'title': 's', 'done': False}]
tasks = [{'title': 'A', 'steps': step * 3, 'images': ['x.png']}, {'title': 'B', 'steps': [], 'images': []},
         {'title': 'C', 'steps': step, 'images': ['x.png', 'y.png']}]
rows = [(n, k) for n, t in enumerate(tasks, 1) for k in ['task'] + ['step'] * len(t['steps'])]


def walk(tasks):
    """Follow the key presses over the rows and return the rows each indent takes."""
    at, out = 0, []
    for k in plan.nest_keys(tasks):
        first = at + k['down']
        at = first + k['extend']
        out.append(rows[first:at + 1])
    return out


check('the keys select each task\'s steps and nothing else', walk(tasks), [[(1, 'step')] * 3, [(3, 'step')]])
check('each image lands on its task\'s row', [(p['image'], rows[p['row'] - 1]) for p in plan.paste_rows(tasks)],
      [('x.png', (1, 'task')), ('x.png', (3, 'task')), ('y.png', (3, 'task'))])

# --- the comparison ------------------------------------------------------------------------------------------------
the_plan = {'account': 'iCloud', 'lists': [{'name': 'L', 'tasks': [planned(steps=step, items=[DUE])[0]]}]}
ids = {'L': {'list': 'l', 'tasks': [{'id': 't', 'steps': ['s']}]}}


def back(**change):
    entry = {k: the_plan['lists'][0]['tasks'][0][k] for k in ('title', 'note', 'priority', 'done', 'due', 'time', 'alarm', 'repeat', 'completed')}
    return {'L': {'account': change.pop('account', 'iCloud'), 'reminders': change.pop('extra', []) + [
        {**entry, 'id': 't', **change}, {**entry, 'id': 's', 'title': 's', 'due': None}]}}


check('a true copy has no differences', plan.differences(the_plan, ids, back()), [])
for field, value in [('title', 'x'), ('note', 'x'), ('priority', 1), ('done', True), ('due', '2027-01-12'), ('time', '08:00'),
                     ('alarm', '2027-01-11 08:00'), ('completed', '2027-01-11'), ('repeat', {'unit': 'day', 'interval': 1, 'days': []})]:
    check(f'a changed {field} shows', len(plan.differences(the_plan, ids, back(**{field: value}))), 1)
check('the wrong account shows', len(plan.differences(the_plan, ids, back(account='Exchange'))), 1)
check('an extra reminder shows', len(plan.differences(the_plan, ids, back(extra=[{'id': 'z'}]))), 1)
gone = back()
gone['L']['reminders'].pop()
check('a missing step shows', plan.differences(the_plan, ids, gone), ['L, task 1, step 1: missing'])
check('a list never created shows', len(plan.differences(the_plan, {}, {})), 1)

# --- the command ---------------------------------------------------------------------------------------------------


def make(folder, tasks, *options):
    (folder / 'export.json').write_text(json.dumps({'readOn': '2026-12-25', 'lists': [{'name': 'Café', 'tasks': tasks}]}), encoding='utf-8')
    return subprocess.run([sys.executable, '-I', SCRIPTS / 'plan.py', 'make', folder, *options], capture_output=True, text=True, encoding='utf-8')


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    run = make(tmp, [task('Bad date', items=['Due someday']), task('Bad repeat', items=[DUE, 'Repeat | Fortnightly'])])
    check('make lists every problem and writes no plan', (run.returncode, run.stdout.count('stop:'), (tmp / 'plan.json').exists()), (1, 2, False))
    run = make(tmp, [task('Open'), task(**DONE)], '--completed', 'skip', '--group', 'Trips')
    made = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    check('make can leave completed tasks behind', (run.returncode, [t['title'] for t in made['lists'][0]['tasks']], made['account'], made['group']),
          (0, ['Open'], 'iCloud', 'Trips'))
    swift = (SCRIPTS / 'reminders.swift').read_text(encoding='utf-8')
    fields = set(made['lists'][0]['tasks'][0]) - {'images'}
    declared = swift[swift.index('struct Task'):swift.index('struct List')]
    check('the Swift tool declares every field but the images', {f for f in fields if not re.search(rf'\b{f}`?:', declared)}, set())

# --- the page reader -----------------------------------------------------------------------------------------------
node = shutil.which('node')
if not node:
    print('skip the page reader, because node is not installed')
    check('CI has node', bool(os.environ.get('CI')), False)
else:
    PAGE = {'name': 'Trips', 'badge': 1, 'folded': True, 'tasks': [
        {'title': 'Pack', 'done': False, 'steps': [['Tent', True], ['Stove', False]], 'items': ['Due today'], 'note': 'Two nights'},
        {'title': 'Book', 'done': True, 'steps': [], 'star': 'Remove importance', 'stamp': 'Completed on Sun, June 7'}]}

    def read(**change):
        tasks = [{**t, **change.pop(f'task{n}', {})} for n, t in enumerate(PAGE['tasks'], 1)]
        run = subprocess.run([node, ROOT / 'tests/todo_page.js', SCRIPTS / 'read_todo.js', json.dumps({**PAGE, 'tasks': tasks, **change})],
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        return json.loads(run.stdout) if run.returncode == 0 else {'status': run.stderr, 'saved': {'lists': []}}

    out = read()
    check('the reader takes the whole list', out['status'], 'read: 1 open and 1 completed tasks, 2 steps, 0 files')
    first, second = out['saved']['lists'][0]['tasks'] if out['saved']['lists'] else ({}, {})
    check('with steps, labels, note, star and stamp',
          (first.get('steps'), first.get('items'), first.get('note'), first.get('important'), second.get('important'), second.get('stamp')),
          ([{'title': 'Tent', 'done': True}, {'title': 'Stove', 'done': False}], ['Due today'], 'Two nights', False, True, 'Completed on Sun, June 7'))
    check('the reader dates the export', bool(re.fullmatch(r'\d{4}-\d\d-\d\d', out['saved'].get('readOn', ''))), True)
    for name, change, words in [
        ('a step count that differs', {'task1': {'row': '\n1 of 3'}}, 'the list shows'),
        ('steps the list does not count', {'task1': {'row': ''}}, 'the list shows none'),
        ('an open count that differs', {'badge': 2}, 'the sidebar shows 2'),
        ('a site not in English', {'task1': {'star': 'Als wichtig markieren'}}, 'Set To Do to English'),
        ('a pane that never shows the task', {'task2': {'stuck': True}}, 'never settled'),
    ]:
        out = read(**change)
        check(f'the reader stops on {name}, and saves no list', (words in out['status'] and out['status'].startswith('stopped'), out['saved']['lists']), (True, []))

sys.exit(1 if failures else 0)
