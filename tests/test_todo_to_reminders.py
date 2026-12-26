#!/usr/bin/env python3
"""Check the todo-to-reminders skill's page reader and planner, on made-up tasks.

    python3 tests/test_todo_to_reminders.py

The reader runs under node on a stand-in page. On a Mac, the Swift tool's
`pages` command runs on made-up PDFs, and CI skips that part because it runs on Linux. The tool's other commands need a
Reminders account, so no test here runs them, and a few checks read their source instead.
"""
import importlib.util
import json
import os
import pathlib
import re
import shutil
import struct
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
    return plan.plan_task(task(**more), DAY, leftover, notices.append, {}), notices


# --- dates and times -----------------------------------------------------------------------------------------------
for text, want in [('Mon, January 11, 2027', '2027-01-11'), ('Sat, June 6', '2026-06-06'), ('today', '2026-12-25'),
                   ('Tomorrow', '2026-12-26'), ('Later today', '2026-12-25'), ('Yesterday', '2026-12-24'), ('March 8, 2025', '2025-03-08')]:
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
check('an unknown label is refused', refused(plan.read_items, ['Shared with Sam'], DAY), 'refused')
check('a My Day label is passed over', plan.read_items(['Added to My Day'], DAY)['due'], None)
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
got, notices = planned(items=['Remind me at 8:00 AM | Thu, July 17, 2025'])
check('a passed alert with no due date gives no date', (got['due'], got['time'], got['alarm'], len(notices)), (None, None, None, 1))
got, notices = planned(items=['Due today', 'Remind me at 8:00 AM | Today'])
check('an alert today is set', (got['alarm'], notices), ('2026-12-25 08:00', []))
got, _ = planned(items=['Remind me at 8:00 AM | Today'])
check('an alert today with no due date sets one', (got['due'], got['alarm']), ('2026-12-25', '2026-12-25 08:00'))
got, _ = planned(items=['Remind me at 7:30 AM | Tomorrow'])
check('an alert with no due date sets one', (got['due'], got['time'], got['alarm']), ('2026-12-26', '07:30', '2026-12-26 07:30'))
check('Weekdays asks for a look', len(planned(items=[DUE, 'Repeat | Weekdays'])[1]), 1)
check('a repeat with no due date is refused', refused(lambda: planned(items=['Repeat | Daily'])), 'refused')
got, _ = planned(files=['PNG | A.PNG | 3.2MB  Image', 'PDF | b.pdf | 1MB  File', 'DOCX | c.docx | 1MB  File'], categories='Blue category',
                 links=[{'text': 'Open', 'url': 'https://example.com/'}, {'text': 'x', 'url': 'https://example.com/n'}],
                 note='See https://example.com/n')
check('images are pasted, a PDF is listed for its pages, and files that are not images go in the note', (got['images'], got['pdfs'], got['note']),
      ([{'name': 'A.PNG', 'size': '3.2MB', 'save': '1.png'}], [{'name': 'b.pdf', 'size': '1MB', 'save': '2.pdf'}], 'See https://example.com/n\n\nOpen: https://example.com/\n\nCategories in To Do: Blue category\n\n'
                  'File kept outside Reminders: b.pdf, saved as 2.pdf\n\nFile kept outside Reminders: c.docx, saved as 3.docx'))
check('the assignee goes in the note', planned(items=['Assigned to Sam Lee'])[0]['note'], 'Assigned to Sam Lee in To Do')
named = {}
check('one file is saved once, and its name reaches no path',
      [plan.plan_file(*plan.read_file(f), named)['save'] for f in ('PNG | a.png | 1MB  Image', 'PNG | a.png | 2MB  Image', 'PNG | a.png | 1MB  Image',
                                                  "PNG | x'; rm ../y | 1MB  File")], ['1.png', '2.png', '1.png', '3'])
twins, shared = ['PNG | a.jpeg | 3MB  Image', 'PNG | b.jpeg | 3MB  Image', 'PNG | a.jpeg | 3MB  Image'], {}
check('two files with one name and size on one task are two files, and a repeat of the task shares both',
      [[f['save'] for f in plan.plan_task(task(files=twins), DAY, 'keep', None, shared)['images']] for _ in range(2)],
      [['1.jpeg', '2.jpeg', '3.jpeg']] * 2)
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
check('a name in a stamp for today', planned(done=True, stamp='Completed by Sam Lee Today')[0]['completed'], '2026-12-25')
for label, want in [('PNG | Oslo | Bergen map.png | 3.2MB  Image', ('Oslo | Bergen map.png', '3.2MB')), ('PNG | a.png', ('a.png', '')),
                    ('README | 1KB  File', ('README', '1KB')), ('PNG | 5B plan.png', ('5B plan.png', '')), ('1KB', ('1KB', '')),
                    ('PNG | a | 1MB,\xa0press\xa0delete.png | 2 KB  Image', ('a | 1MB,\xa0press\xa0delete.png', '2 KB')), ('a.png', ('a.png', ''))]:
    got = plan.plan_file(*plan.read_file(label), {})
    check(f'the file {label!r}', (got['name'], got['size']), want)
for stamp in ['Completed by Sam Lee on Sun, June 7', 'Completed on Sun, June 7 by Sam Lee']:
    check(f'the stamp {stamp!r}', planned(done=True, stamp=stamp)[0]['completed'], '2026-06-07')
check('a completed task with a repeat that has no words', planned(done=True, stamp='Completed today', items=['Repeat'])[0]['completed'], '2026-12-25')
check('a completed task with no completion date is refused', refused(lambda: planned(done=True)), 'refused')

# --- keys ----------------------------------------------------------------------------------------------------------
step = [{'title': 's', 'done': False}]
tasks = [{'title': 'A', 'steps': step * 3, 'images': [{'save': '1.png'}], 'pdfs': []}, {'title': 'B', 'steps': [], 'images': [], 'pdfs': [{'save': '7.pdf'}, {'save': '8.pdf'}]},
         {'title': 'C', 'steps': step, 'images': [{'save': '1.png'}, {'save': '2.png'}], 'pdfs': []}]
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
PAGES = ['7-page-10.png', '7-page-2.png', '17-page-1.png', '70-page-1.png', '7-page-1.png', '7.png', '7-page-3-small.png']
check('each image and each page of a PDF lands on its task\'s row, with a PDF that has no pages named',
      [(p['image'], p['pdf'], rows[p['row'] - 1]) for p in plan.paste_rows(tasks, PAGES)],
      [('1.png', None, (1, 'task')), ('7-page-1.png', None, (2, 'task')), ('7-page-2.png', None, (2, 'task')),
       ('7-page-10.png', None, (2, 'task')), (None, '8.pdf', (2, 'task')), ('1.png', None, (3, 'task')), ('2.png', None, (3, 'task'))])

# --- the comparison ------------------------------------------------------------------------------------------------
FIELDS = ('title', 'note', 'priority', 'done', 'due', 'time', 'alarm', 'repeat', 'completed')
the_plan = {'account': 'iCloud', 'lists': [{'name': 'L', 'tasks': [planned(steps=step, items=[DUE])[0]]}]}
ids = {'L': {'list': 'l', 'tasks': [{'id': 't', 'steps': ['s']}]}}


def back(**change):
    entry = {k: the_plan['lists'][0]['tasks'][0][k] for k in FIELDS}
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
check('a missing step shows', plan.differences(the_plan, ids, gone), ["'L', task 1, step 1: missing"])
step_back = back()
step_back['L']['reminders'][1]['title'] = 'x'
check('a changed step title shows', len(plan.differences(the_plan, ids, step_back)), 1)
step_back['L']['reminders'][1].update(title='s', done=True)
check('a changed step tick shows', len(plan.differences(the_plan, ids, step_back)), 1)
short = {'L': {'list': 'l', 'tasks': [{'id': 't', 'steps': []}]}}
check('a step never created shows', '0 steps were created, not 1' in ' '.join(plan.differences(the_plan, short, back())), True)
short['L']['tasks'] = []
check('a task never created shows', '0 tasks were created, not 1' in ' '.join(plan.differences(the_plan, short, back())), True)
check('a list never created shows', len(plan.differences(the_plan, {}, {})), 1)

# --- the command ---------------------------------------------------------------------------------------------------


def run(command, folder, *options):
    out = subprocess.run([sys.executable, '-I', SCRIPTS / 'plan.py', command, folder, *options],
                         capture_output=True, text=True, encoding='utf-8')
    return out.returncode, out.stdout


def export(folder, *lists, again=False):
    if not again:
        (folder / 'plan.json').unlink(missing_ok=True)
    # A date of its own, so a planner that reads the clock in place of the export's date fails.
    text = json.dumps({'readOn': '2026-06-08', 'lists': [{'name': name, 'tasks': tasks} for name, tasks in lists]})
    (folder / 'export.json').write_text(text, encoding='utf-8')


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    export(tmp, ('A', [task('Bad date', items=['Due someday']), task('Bad repeat', items=[DUE, 'Repeat | Fortnightly'])]))
    code, out = run('make', tmp)
    check('make lists every bad task and writes no plan', (code, out.count('stop:'), (tmp / 'plan.json').exists()), (1, 2, False))
    for name, lists, words in [('an export with no list', [], 'holds no list'), ('two lists with one name', [('A', []), ('A', [])], 'share a name')]:
        export(tmp, *lists)
        code, out = run('make', tmp)
        check(f'make stops on {name}', (code, words in out, (tmp / 'plan.json').exists()), (1, True, False))

    PICTURE = ['PNG | a.png | 1MB  Image']
    trips = [task('Pack', steps=step * 3), task('Leave\n  Down x1, delete', items=['Due tomorrow', 'Repeat | Weekdays'], steps=step * 2, files=PICTURE),
             task(**DONE, files=PICTURE)]
    export(tmp, ('Café', [task('Beans')]), ('Trips', trips))
    code, out = run('make', tmp)
    made = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    check('make plans every list, with completed tasks and their unticked steps',
          [(s['name'], [(t['done'], [x['done'] for x in t['steps']]) for t in s['tasks']]) for s in made['lists']],
          [('Café', [(False, [])]), ('Trips', [(False, [False] * 3), (False, [False] * 2), (True, [True, False])])])
    check('make counts days from the export', (code, made['account'], made['lists'][1]['tasks'][1]['due']), (0, 'iCloud', '2026-06-09'))
    check('make prints its notes, the list numbers and the files to save',
          [line for line in out.splitlines() if not line.startswith('list 1')],
          ["note: 'Trips', task 2 ('Leave\\n  Down x1, delete'): To Do shows \"Weekdays\" whatever the interval, so check that this one "
           "repeats every week", 'note: 2 tasks share files/1.png, because they show one name and size, '
           "so compare them in To Do: list 2, task 2 ('Leave\\n  Down x1, delete'); list 2, task 3 ('Task')", "list 2, 'Trips': 2 open and 1 completed tasks, 7 steps, 2 images, 0 PDFs, 1 repeating",
           "save 'a.png', 1MB, as files/1.png    # list 2, task 2 ('Leave\\n  Down x1, delete'), and 1 more"])
    check('keys prints one list, with a line break in a title escaped', run('keys', tmp, '2'), (0, """\
List 2, 'Trips'
Nest, from the first row selected:
  Down x1, shift+Down x2, cmd+]    # task 1: 'Pack'
  Down x2, shift+Down x1, cmd+]    # task 2: 'Leave\\n  Down x1, delete'
  Down x2, shift+Down x1, cmd+]    # task 3: 'Task'
Paste, by row from the top:
  files/1.png on row 5    # task 2: 'Leave\\n  Down x1, delete'
  files/1.png on row 8    # task 3: 'Task'
2 images to paste.
"""))
    export(tmp, ('A', [task('Ticket', files=['PDF | t.PDF | 1MB  File', *PICTURE]), task('Bag', files=PICTURE)]))
    run('make', tmp)
    before = run('keys', tmp, '1')[1].splitlines()[3:]
    (tmp / 'files').mkdir()
    for page in ('1-page-2.png', '1-page-1.png'):
        (tmp / 'files' / page).touch()
    check('keys names a PDF with no page images, then each page once they are there, one file at a time',
          (before, run('keys', tmp, '1')[1].splitlines()[3:]),
          (["  files/2.png on row 1    # task 1: 'Ticket'", "  files/2.png on row 2    # task 2: 'Bag'",
            "  no page images of files/1.pdf yet, for row 1    # task 1: 'Ticket'", '2 images to paste.'],
           ["  files/2.png on row 1    # task 1: 'Ticket'", "  files/2.png on row 2    # task 2: 'Bag'",
            "  files/1-page-1.png on row 1    # task 1: 'Ticket'", "  files/1-page-2.png on row 1    # task 1: 'Ticket'", '4 images to paste.']))
    old = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    del old['lists'][0]['tasks'][0]['pdfs']
    (tmp / 'plan.json').write_text(json.dumps(old), encoding='utf-8')
    check('keys stops on a plan an older version made', run('keys', tmp, '1'),
          (1, 'stop: an older version of this script made the plan, so run make again\n'))
    export(tmp, ('A', [task('Passport', files=PICTURE), task('Car', files=['PDF | b.pdf | 2MB  File', *PICTURE, 'a.png | 1MB  Image', 'DOC | c.docx | 1MB  File'])]),
           ('B', [task('Car', files=PICTURE), *[task('Wash', files=['PNG | w.png | 1MB  Image'])] * 2]))
    check('make says where each file goes, which copy it is, and every task that shares one',
          [line for line in run('make', tmp)[1].splitlines() if not line.startswith('list')],
          ["note: 3 tasks share files/1.png, because they show one name and size, so compare them in To Do: list 1, task 1 ('Passport'); "
           "list 1, task 2 ('Car'), copy 1 of 2; list 2, task 1 ('Car')",
           "note: 2 tasks share files/5.png, because they show one name and size, so compare them in To Do: list 2, task 2 ('Wash'); "
           "list 2, task 3 ('Wash')",
           "save 'a.png', 1MB, as files/1.png    # list 1, task 1 ('Passport'), and 2 more",
           "save 'b.pdf', 2MB, as files/2.pdf    # list 1, task 2 ('Car')",
           "save 'a.png', 1MB, as files/3.png    # list 1, task 2 ('Car'), copy 2 of 2",
           "save 'c.docx', 1MB, as files/4.docx    # list 1, task 2 ('Car')",
           "save 'w.png', 1MB, as files/5.png    # list 2, task 2 ('Wash'), and 1 more"])

    def saves():
        return [line for line in run('make', tmp)[1].splitlines() if line.startswith(('save', 'note'))]

    lease, visa, large = (f'{kind} | {name} | {size}  File' for kind, name, size in (('PDF', 'lease.pdf', '1KB'), ('PDF', 'visa.pdf', '1KB'), ('PNG', 'a.png', '2MB')))
    twins = [('A', [task('Trip', files=PICTURE * 2), task('Lease', files=[lease])])]
    export(tmp, *twins)
    once = saves()
    export(tmp, *twins, again=True)
    check('copies on one task keep their numbers too', (once, saves()), ([
        "save 'a.png', 1MB, as files/1.png    # list 1, task 1 ('Trip'), copy 1 of 2", "save 'a.png', 1MB, as files/2.png    # list 1, task 1 ('Trip'), copy 2 of 2",
        "save 'lease.pdf', 1KB, as files/3.pdf    # list 1, task 2 ('Lease')"],) * 2)
    export(tmp, ('A', [task('One', files=PICTURE), task('Two', files=[*PICTURE, large]), task('Lease', files=[lease]), task('Visa', files=[visa])]))
    first = saves()
    export(tmp, ('A', [task('One', files=PICTURE), task('Two', files=['PNG | b.png | 1MB  Image', large]), task('Visa', files=[visa])]), again=True)
    second = saves()
    export(tmp, ('A', [task('New', files=['PNG | c.png | 1MB  Image']), task('Lease', files=[lease])]), again=True)
    check('a file keeps its number when make runs again, and no number is used twice', (first[1:], second, saves()), (
        ["save 'a.png', 1MB, as files/1.png    # list 1, task 1 ('One'), and 1 more", "save 'a.png', 2MB, as files/2.png    # list 1, task 2 ('Two')",
         "save 'lease.pdf', 1KB, as files/3.pdf    # list 1, task 3 ('Lease')", "save 'visa.pdf', 1KB, as files/4.pdf    # list 1, task 4 ('Visa')"],
        ["save 'a.png', 1MB, as files/1.png    # list 1, task 1 ('One')", "save 'a.png', 2MB, as files/2.png    # list 1, task 2 ('Two')",
         "save 'visa.pdf', 1KB, as files/4.pdf    # list 1, task 3 ('Visa')", "save 'b.png', 1MB, as files/5.png    # list 1, task 2 ('Two')"],
        ["save 'lease.pdf', 1KB, as files/3.pdf    # list 1, task 2 ('Lease')", "save 'c.png', 1MB, as files/6.png    # list 1, task 1 ('New')"]))
    old = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    del old['files']
    (tmp / 'plan.json').write_text(json.dumps(old), encoding='utf-8')
    check('make says when the last plan recorded no numbers', saves()[0],
          'note: an older version of this script made the last plan, so a number may now mean another file. Check each file in files/ against '
          'its save line, then run pages again')
    export(tmp, ('Café', [task('Beans')]), ('Trips', trips))
    run('make', tmp)
    check('keys stops on a list that is not there', [run('keys', tmp, n)[0] for n in ('0', '3')], [1, 1])

    made_ids, made_back = {}, {}
    for s in made['lists']:
        entries, tasks_made = [], []
        for n, t in enumerate(s['tasks']):
            entries.append({**{k: t[k] for k in FIELDS}, 'id': f'{n}'})
            entries += [{**x, 'id': f'{n}.{k}'} for k, x in enumerate(t['steps'])]
            tasks_made.append({'id': f'{n}', 'steps': [f'{n}.{k}' for k in range(len(t['steps']))]})
        made_ids[s['name']], made_back[s['name']] = {'list': 'x', 'tasks': tasks_made}, {'account': 'iCloud', 'reminders': entries}
    (tmp / 'ids.json').write_text(json.dumps(made_ids), encoding='utf-8')
    (tmp / 'back.json').write_text(json.dumps(made_back), encoding='utf-8')
    check('compare passes a true copy', run('compare', tmp), (0, '0 differences over 11 tasks and steps.\n'))
    made_back['Trips']['reminders'][0]['title'] = 'x'
    (tmp / 'back.json').write_text(json.dumps(made_back), encoding='utf-8')
    code, out = run('compare', tmp)
    check('compare fails a change in the second list', (code, out.splitlines()[-1]), (1, '1 differences over 11 tasks and steps.'))

    run('make', tmp, '--leftover-steps', 'tick')
    made = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    check('make can tick leftover steps', [x['done'] for x in made['lists'][1]['tasks'][2]['steps']], [True, True])
    run('make', tmp, '--completed', 'skip', '--account', 'Work')
    made = json.loads((tmp / 'plan.json').read_text(encoding='utf-8'))
    check('make can leave completed tasks behind, and name an account',
          (made['account'], [t['title'] for t in made['lists'][1]['tasks']]), ('Work', ['Pack', 'Leave\n  Down x1, delete']))
    swift = (SCRIPTS / 'reminders.swift').read_text(encoding='utf-8')
    declared = swift[swift.index('struct Task'):swift.index('struct List')]
    check('the Swift tool declares every field but the attachments',
          {f for f in set(made['lists'][0]['tasks'][0]) - {'images', 'pdfs', 'others'} if not re.search(rf'\b{f}`?:', declared)}, set())
    check('the Swift tool names a page image the way the planner looks for it',
          ('"\\(stem)-page-\\($0).png"' in swift, plan.page_images('7.pdf', ['7-page-1.png'])), (True, ['7-page-1.png']))
    # finish and dump read one table each way, so a wrong order would agree with itself. EventKit counts Sunday as 1.
    check('the Swift tool counts weekdays from Sunday',
          'let days = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]' in swift, True)
    check('the Swift tool names each repeat unit', '["day": .daily, "week": .weekly, "month": .monthly, "year": .yearly]' in swift, True)

# --- the page maker ------------------------------------------------------------------------------------------------
BAR = '1 0 0 rg 10 10 50 20 re f'


def made_pdf(*pages):
    """A PDF with one page for each (width, height, extra keys, drawing), and None for a page the file leaves out."""
    objects = {1: '<</Type/Catalog/Pages 2 0 R>>',
               2: f'<</Type/Pages/Count {len(pages)}/Kids[{" ".join(f"{2 * n + 3} 0 R" for n in range(len(pages)))}]>>'}
    for n, page in enumerate(pages):
        if page:
            wide, high, extra, drawing = page
            objects[2 * n + 3] = f'<</Type/Page/Parent 2 0 R/MediaBox[0 0 {wide} {high}]{extra}/Contents {2 * n + 4} 0 R>>'
            objects[2 * n + 4] = f'<</Length {len(drawing)}>>stream\n{drawing}\nendstream'
    text, at = '%PDF-1.4\n', {}
    for n, body in objects.items():
        at[n] = len(text)
        text += f'{n} 0 obj\n{body}\nendobj\n'
    count = 2 * len(pages) + 3
    rows = ''.join(f'{at[n]:010d} 00000 n \n' if n in at else '0000000000 00001 f \n' for n in range(1, count))
    return f'{text}xref\n0 {count}\n0000000000 65535 f \n{rows}trailer\n<</Size {count}/Root 1 0 R>>\nstartxref\n{len(text)}\n%%EOF\n'


swiftc = shutil.which('swiftc') if sys.platform == 'darwin' else None
if not swiftc:
    print('skip the page maker, because it needs a Mac with swiftc')
else:
    with tempfile.TemporaryDirectory() as tmp:
        tmp, files = pathlib.Path(tmp), pathlib.Path(tmp) / 'files'
        files.mkdir()
        built = subprocess.run([swiftc, SCRIPTS / 'reminders.swift', '-o', tmp / 'reminders'], capture_output=True, text=True)
        check('the Swift tool compiles', (built.returncode, built.stderr), (0, ''))

        def pages():
            """No plan.json is there, so a `pages` that went on to the Reminders commands would fail."""
            out = subprocess.run([tmp / 'reminders', 'pages', tmp], capture_output=True, text=True, timeout=60)
            return out.returncode, out.stdout.splitlines()

        def images():
            return {f.name: f.read_bytes() for f in files.glob('*.png')}

        letter, blank = (72, 144, '', BAR), (72, 144, '', '')
        (files / '1.pdf').write_text(made_pdf(letter, blank, (72, 144, '/Rotate 90', '1 0 0 rg 0 20 72 30 re f'), (144, 144, '/CropBox[0 72 144 144]', '1 0 0 rg 10 82 50 20 re f'), letter))
        (files / '2.pdf').write_text(made_pdf((14400, 14400, '', '')))
        check('pages makes an image of every page and says when one is shrunk', pages(),
              (0, ['"1.pdf": page 2 came out blank, so compare it with the PDF', '"1.pdf": 5 pages',
                  '"2.pdf": page 1 is so large that its image has 25 dots an inch, so check that it reads',
                  '"2.pdf": page 1 came out blank, so compare it with the PDF', '"2.pdf": 1 pages']))
        made = images()
        check('at 200 dots an inch, turned and cropped as the page is, and a huge one capped',
              {name: struct.unpack('>II', data[16:24]) for name, data in made.items()},
              {'1-page-1.png': (200, 400), '1-page-2.png': (200, 400), '1-page-3.png': (400, 200), '1-page-4.png': (400, 200),
               '1-page-5.png': (200, 400), '2-page-1.png': (5000, 5000)})
        check('each image shows its own page', (made['1-page-1.png'] == made['1-page-5.png'], made['1-page-1.png'] == made['1-page-2.png']), (True, False))
        def dot(name, x, y):
            """The colour of one dot, counted from the bottom left as a PDF does, read from an uncompressed copy."""
            subprocess.run(['sips', '-s', 'format', 'bmp', files / name, '--out', tmp / 'copy.bmp'], capture_output=True, check=True)
            data = (tmp / 'copy.bmp').read_bytes()
            (tmp / 'copy.bmp').unlink()
            start, wide, high, bits = (*struct.unpack_from('<I', data, 10), *struct.unpack_from('<ii', data, 18), *struct.unpack_from('<H', data, 28))
            at = start + (y if high > 0 else -high - 1 - y) * ((wide * bits + 31) // 32 * 4) + x * bits // 8
            blue, green, red = data[at:at + 3]
            return 'white' if min(red, green, blue) > 250 else 'red' if red > 200 and max(green, blue) < 90 else (red, green, blue)

        check('a page is drawn in place and to scale, on white', [[dot(f'1-page-{n}.png', *at) for at in ((5, 5), (30, 30), (160, 80), (175, 90))] for n in (1, 4)],
              [['white', 'red', 'red', 'white']] * 2)
        check('the names are the ones the planner looks for', len(plan.page_images('1.pdf', made)), 5)

        (files / '1.pdf').write_text(made_pdf(blank))
        (files / '2.pdf').write_text(made_pdf(letter, None, letter))
        (files / '3.pdf').write_text('not a PDF')
        (files / '4.pdf').write_text(made_pdf(*[letter] * 201))
        (files / '5.pdf').write_text(made_pdf(letter, (0, 0, '', '')))
        (files / '3-page-1.png').write_text('made by hand')
        (files / '12-page-1.png').write_text('kept')
        (files / '30.pdf').write_text(made_pdf(letter))
        code, lines = pages()
        aside = next(tmp.glob('old-pages-*'), tmp)
        check('pages names each PDF it cannot make whole, goes on to the rest, and exits 1', (code, lines), (1, [
            f'"1.pdf": moved 5 older images to {aside.name}', '"1.pdf": page 1 came out blank, so compare it with the PDF', '"1.pdf": 1 pages',
            f'"2.pdf": moved 1 older images to {aside.name}', '"2.pdf": no images, because one of its 3 pages is missing or empty',
            f'"3.pdf": moved 1 older images to {aside.name}', '"3.pdf": no images, because it needs a password or is damaged',
            '"4.pdf": no images, because it has 201 pages, and 200 is the most this makes',
            '"5.pdf": no images, because one of its 2 pages is missing or empty', '"30.pdf": 1 pages', 'stop: 4 of 6 PDFs gave no images']))
        check('and leaves no image from an earlier run or a PDF it stopped on',
              (sorted(images()), sorted(f.name for f in tmp.iterdir())),
              (['1-page-1.png', '12-page-1.png', '30-page-1.png'], ['files', aside.name, 'reminders']))
        pages()
        check('a third run moves what the second made into a folder of its own',
              (len(list(tmp.glob('old-pages-*'))), sorted(images())), (2, ['1-page-1.png', '12-page-1.png', '30-page-1.png']))
        check('but keeps the older ones', {f.name: f.read_bytes() for f in aside.iterdir()},
              {**{name: data for name, data in made.items()}, '3-page-1.png': b'made by hand'})

# --- the page reader -----------------------------------------------------------------------------------------------
node = shutil.which('node')
if not node:
    print('skip the page reader, because node is not installed')
    check('CI has node', bool(os.environ.get('CI')), False)
else:
    PAGE = {'name': 'Trips', 'badge': 1, 'folded': True, 'tasks': [
        {'title': 'Pack', 'done': False, 'steps': [['Tent', True], ['Stove', False]], 'items': ['Due today'], 'note': 'Two nights',
         'files': ['PDF | map.pdf | 1MB  File'], 'links': [['Site', 'https://example.com/?a=1']], 'category': 'Blue category',
         'marks': '\nDue Today\nNote\nFiles attached'},
        {'title': 'Book', 'done': True, 'steps': [], 'star': 'Remove importance', 'stamp': 'Completed on Sun, June 7'}]}

    def read(**change):
        tasks = [{**t, **change.pop(f'task{n}', {})} for n, t in enumerate(PAGE['tasks'], 1)]
        run = subprocess.run([node, ROOT / 'tests/todo_page.js', SCRIPTS / 'read_todo.js', json.dumps({**PAGE, 'tasks': tasks, **change})],
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        return json.loads(run.stdout) if run.returncode == 0 else {'status': run.stderr, 'saved': {'lists': []}}

    out = read()
    check('the reader takes the whole list', out['status'], 'read: 1 open and 1 completed tasks, 2 steps, 1 files')
    first, second = out['saved']['lists'][0]['tasks'] if out['saved']['lists'] else ({}, {})
    check('with steps, labels, note, star and stamp',
          (first.get('steps'), first.get('items'), first.get('note'), first.get('important'), second.get('important'), second.get('stamp')),
          ([{'title': 'Tent', 'done': True}, {'title': 'Stove', 'done': False}], ['Due today'], 'Two nights', False, True, 'Completed on Sun, June 7'))
    check('with files, links and categories, and no category where none is set',
          (first.get('files'), first.get('links'), first.get('categories'), second.get('categories')),
          (['PDF | map.pdf | 1MB  File'], [{'text': 'Site', 'url': 'https://example.com/?a=1'}], 'Blue category', ''))
    check('the reader names the list and dates the export', (out['saved'].get('readOn'), [s['name'] for s in out['saved']['lists']]),
          ('2026-01-05', ['Trips']))
    check('the reader scrolls for rows and a Completed heading not drawn yet', read(drawn=0)['status'], out['status'])
    named = read(task1={'title': 'Part\n1 of 9', 'note': 'Created on Mon, June 1'}, task2={'title': 'Completed forms', 'note': 'Completed on Mon, June 1'})
    check('the reader is not misled by a title or a note that reads like a count or a stamp',
          (named['status'], [t['stamp'] for s in named['saved']['lists'] for t in s['tasks']]),
          (out['status'], ['Created on Fri, December 25', 'Completed on Sun, June 7']))
    for name in ['Note', 'Due diligence', 'Files attached']:
        plain = read(task1={'note': '', 'items': [], 'files': [], 'category': name, 'marks': f'\n{name}'})
        check(f'a category called {name} is not a mark', plain['status'], 'read: 1 open and 1 completed tasks, 2 steps, 0 files')
    two = read(twice=True, next='Food', midnight=2)
    check('the reader stops when the day changes between lists, and keeps the day it read the first',
          ('the day changed' in two['status'], two['saved'].get('readOn'), [s['name'] for s in two['saved']['lists']]), (True, '2026-01-05', ['Trips']))
    late = read(task1={'late': 1})
    check('the reader waits for steps that load late', len(late['saved']['lists'][0]['tasks'][0]['steps']) if late['saved']['lists'] else late['status'], 2)
    check('the reader keeps one copy of a list read twice', (lambda o: (o['status'], len(o['saved']['lists'])))(read(twice=True)),
          ('stopped: this list was already read', 1))
    for name, change, words in [
        ('a step count that differs', {'task1': {'row': '\n1 of 3'}}, 'the list shows'),
        ('a tick count that differs', {'task1': {'row': '\n2 of 2'}}, 'the list shows'),
        ('a completed count that differs', {'completed': 5}, 'the list shows 5'),
        ('completed tasks with no heading', {'noCard': True}, 'no Completed heading'),
        ('a list that grows while it is read', {'grows': True}, 'already read, so a row moved'),
        ('a day that changes', {'midnight': 1}, 'the day changed'),
        ('a list whose top rows go', {'drops': True}, 'the top of the list moved'),
        ('a checkbox that says nothing', {'noTicks': True}, 'does not say whether'),
        ('a file that never loads', {'task1': {'files': []}}, 'Files attached'),
        ('a note that never loads', {'task1': {'note': ''}}, 'Note'),
        ('a due date that never loads', {'task1': {'items': []}}, 'Due'),
        ('two tasks with one title and a stuck pane', {'task2': {'title': 'Pack', 'stuck': True}}, 'never settled'),
        ('a site in French', {'task1': {'star': 'Marquer la tâche comme importante'}}, 'Set To Do to English'),
        ('steps the list does not count', {'task1': {'row': ''}}, 'the list shows none'),
        ('an open count that differs', {'badge': 2}, 'the sidebar shows 2'),
        ('a site not in English', {'task1': {'star': 'Als wichtig markieren'}}, 'Set To Do to English'),
        ('a pane that never shows the task', {'task2': {'stuck': True}}, 'never settled'),
    ]:
        out = read(**change)
        check(f'the reader stops on {name}, and saves no list', (words in out['status'] and out['status'].startswith('stopped'), out['saved']['lists']), (True, []))

sys.exit(1 if failures else 0)
