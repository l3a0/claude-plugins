#!/usr/bin/env python3
"""Tests for skills/decompose-problem/scripts/push_body.py against a stand-in `gh`.

    python3 tests/test_push_body.py

The stand-in keeps the issue's body and comments in a JSON file, so the test needs no network and no GitHub login.
Each case sets how the stand-in behaves: whether a push or a post lands, what exit status it reports, and which reads
fail. The stand-in logs every call, so a case can check what the script ran, and it fails on a call to another issue
or repository.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'decompose-problem', 'scripts', 'push_body.py')

GH = '''#!%s
import json, os, sys
path = os.environ['STUB_STATE']
with open(path, encoding='utf-8') as f:
    s = json.load(f)
args = sys.argv[1:]
s['calls'].append(args)

def save():
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(s, f)

def opt(name):
    return args[args.index(name) + 1]

if args[2] != '7' or opt('--repo') != 'o/r':
    save()
    sys.exit('stand-in gh: wrong issue or repository: ' + ' '.join(args))
if args[:2] == ['issue', 'view']:
    s['views'] += 1
    save()
    if s['views'] in s['fail_views']:
        sys.exit('stand-in gh: view failed')
    field = opt('--json')
    if field == 'body':
        print(json.dumps({'body': s['body']}))
    elif field == 'comments':
        print(json.dumps({'comments': [{'author': {'login': 'x'}, 'body': c} for c in s['comments']]}))
    else:
        sys.exit('stand-in gh: unexpected field ' + field)
elif args[:2] == ['issue', 'edit']:
    with open(opt('--body-file'), encoding='utf-8', newline='') as f:
        text = f.read()
    s['pushed'].append(text)
    if s['edit_lands']:
        s['body'] = text + s['stored_suffix']
    elif s['edit_to'] is not None:
        s['body'] = s['edit_to']
    save()
    sys.exit(s['edit_exit'])
elif args[:2] == ['issue', 'comment']:
    with open(opt('--body-file'), encoding='utf-8', newline='') as f:
        text = f.read()
    s['posted'].append(text)
    if s['comment_lands']:
        s['comments'].append(text)
    save()
    sys.exit(s['comment_exit'])
else:
    save()
    sys.exit('stand-in gh: unexpected call: ' + ' '.join(args))
''' % sys.executable

BEFORE = '## Why\n\nThe job decides at close-20, per #390.\n'
AFTER = '## Why\n\nThe job decides at close-20 (#390).\n'
COMMENT = 'Cut the second telling of #390.\n'

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def run(live=BEFORE, before=BEFORE, after=AFTER, comment=None, comments=(), args=None, isolated=True, **stub):
    """Write the folder, run the script against the stand-in, and return (exit code, stdout, stderr, state)."""
    state = {'body': live, 'comments': list(comments), 'calls': [], 'views': 0, 'fail_views': [], 'pushed': [],
             'posted': [], 'edit_lands': True, 'edit_exit': 0, 'edit_to': None, 'stored_suffix': '',
             'comment_lands': True, 'comment_exit': 0}
    state.update(stub)
    with tempfile.TemporaryDirectory() as root:
        bin_dir, folder = os.path.join(root, 'bin'), os.path.join(root, 'o', 'r', '7')
        os.makedirs(bin_dir)
        os.makedirs(folder)
        gh = os.path.join(bin_dir, 'gh')
        with open(gh, 'w') as f:
            f.write(GH)
        os.chmod(gh, 0o755)
        for name, text in (('before.md', before), ('after.md', after), ('comment.md', comment)):
            if text is not None:
                with open(os.path.join(folder, name), 'w', encoding='utf-8', newline='') as f:
                    f.write(text)
        state_path = os.path.join(root, 'state.json')
        with open(state_path, 'w', encoding='utf-8') as f:
            json.dump(state, f)
        env = {**os.environ, 'PATH': bin_dir + os.pathsep + os.environ['PATH'], 'STUB_STATE': state_path}
        argv = [sys.executable, *(['-I'] if isolated else []), SCRIPT,
                *(args if args is not None else ['7', folder, '--repo', 'o/r'])]
        done = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=root)
        with open(state_path, encoding='utf-8') as f:
            state = json.load(f)
        state['canary'] = os.path.exists(os.path.join(root, 'PWNED'))
    return done.returncode, done.stdout, done.stderr, state


def kinds(state):
    """Return the calls the script made, as 'view body', 'edit', 'view comments' and 'comment'."""
    names = []
    for call in state['calls']:
        if call[1] == 'view':
            names.append('view ' + call[call.index('--json') + 1])
        else:
            names.append(call[1])
    return names


def one_line(out, word):
    lines = out.splitlines()
    return len(lines) == 1 and lines[0].startswith(word + ':')


# 1. Everything lands, with no comment to post.
code, out, err, st = run()
check('a push that lands with no comment.md exits 0', code == 0)
check('it prints one line naming the outcome', one_line(out, 'landed'))
check('it pushes after.md, reads the body back, and reads no comments', kinds(st) == ['view body', 'edit', 'view body'])
check('the live body is after.md', st['body'] == AFTER and st['pushed'] == [AFTER])

# 2. Everything lands, with a comment.
code, out, err, st = run(comment=COMMENT, comments=['an older comment'])
check('a push and a comment that land exit 0', code == 0 and one_line(out, 'landed'))
check('the comment is posted once, after the body is live',
      kinds(st) == ['view body', 'edit', 'view body', 'view comments', 'comment', 'view comments'])
check('the posted comment is comment.md', st['posted'] == [COMMENT] and st['comments'][-1] == COMMENT)

# 3. The body changed before the push.
code, out, err, st = run(live=BEFORE + '\nSomeone added a line.\n', comment=COMMENT)
check('a live body that matches neither file exits 3', code == 3)
check('it prints the changed line', one_line(out, 'changed'))
check('it writes nothing when the body changed', kinds(st) == ['view body'] and not st['pushed'] and not st['posted'])
code, out, err, st = run(live='## Why\n\nThe job decides at close-30, per #390.\n')
check('a body that differs by one digit is a change, not trailing whitespace', code == 3 and not st['pushed'])
code, out, err, st = run(live='## Why \n\nThe job decides at close-20, per #390.\n')
check('a space at the end of a line inside the body is a change', code == 3 and not st['pushed'])

# 4. The push did not land.
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_exit=1)
check('a push that does not land exits 4', code == 4 and one_line(out, 'not landed'))
check('no comment is posted for a push that did not land', 'comment' not in kinds(st) and not st['posted'])
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_exit=0)
check('a push gh reports as done that did not land exits 4', code == 4 and not st['posted'])
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_to='Someone else wrote this.\n')
check('a push overtaken by another edit exits 4', code == 4 and not st['posted'])
code, out, err, st = run(comment=COMMENT, fail_views=[2])
check('a read-back that fails exits 4', code == 4 and one_line(out, 'not landed') and 'could not be read back' in out)
check('no comment is posted when the read-back fails', not st['posted'])

# 5. A push gh reports as failed that landed.
code, out, err, st = run(comment=COMMENT, edit_exit=1)
check('a push gh reports as failed that landed counts as landed', code == 0 and one_line(out, 'landed'))
check('its comment is posted', st['posted'] == [COMMENT])

# 6. The push landed and the comment did not post.
code, out, err, st = run(comment=COMMENT, comment_lands=False, comment_exit=1)
check('a comment that does not post exits 5', code == 5 and one_line(out, 'comment not posted'))
code, out, err, st = run(comment=COMMENT, comment_lands=False, comment_exit=0)
check('a comment gh reports as posted that is not there exits 5', code == 5)
code, out, err, st = run(comment=COMMENT, comment_exit=1)
check('a comment gh reports as failed that posted counts as posted', code == 0 and st['comments'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, fail_views=[3])
check('comments that cannot be read before the post exit 5 and post nothing', code == 5 and not st['posted'])
code, out, err, st = run(comment=COMMENT, fail_views=[4])
check('comments that cannot be read after the post exit 5', code == 5 and st['posted'] == [COMMENT])

# 7. A comment already posted.
code, out, err, st = run(comment=COMMENT, comments=['first', COMMENT.rstrip('\n'), 'third'])
check('a comment already among the newest is not posted again', code == 0 and not st['posted'])
check('it says the comment was already there', one_line(out, 'landed') and 'already' in out)
code, out, err, st = run(comment=COMMENT, comments=[COMMENT] + ['later comment %d' % i for i in range(20)])
check('a comment older than the newest 20 is posted again', code == 0 and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, comments=[COMMENT] + ['later comment %d' % i for i in range(19)])
check('a comment that is the 20th newest is not posted again', code == 0 and not st['posted'])

# 8. A rerun after the push landed.
code, out, err, st = run(live=AFTER, comment=COMMENT)
check('a rerun whose body is already after.md does not push again', 'edit' not in kinds(st) and not st['pushed'])
check('a rerun whose body is already after.md posts the comment', code == 0 and st['posted'] == [COMMENT])
code, out, err, st = run(live=AFTER, comment=COMMENT, comments=[COMMENT])
check('a rerun after everything landed writes nothing', code == 0 and not st['pushed'] and not st['posted'])
code, out, err, st = run(live=BEFORE, after=BEFORE + '\n\n')
check('an after.md that only adds trailing whitespace is not pushed', code == 0 and not st['pushed'])

# 9. The extra trailing newline gh prints, and other line endings.
code, out, err, st = run(live=BEFORE.rstrip('\n'), before=BEFORE + '\n', stored_suffix='\n')
check('a before.md with the extra newline matches the live body', bool(st['pushed']))
check('a read-back that carries an extra trailing newline counts as landed', code == 0 and one_line(out, 'landed'))
code, out, err, st = run(live=BEFORE.replace('\n', '\r\n'), stored_suffix='\r\n \t')
check('Windows line endings and trailing spaces compare equal', code == 0 and st['pushed'] == [AFTER])
code, out, err, st = run(comment=COMMENT, comments=[COMMENT.replace('\n', '\r\n') + '\n\n'])
check('a posted comment that differs only in trailing whitespace counts as posted', code == 0 and not st['posted'])

# 10. Body text that would break a shell command.
NASTY = ("## Why\n\n$(touch PWNED) `touch PWNED` '; touch PWNED; '\nEOF\n'EOF'\n--body x\n"
         "\" && touch PWNED && \"\n> $HOME %s\n")
code, out, err, st = run(live=NASTY, before=NASTY, after=NASTY + '\nMore.\n', comment=NASTY + 'Comment tail.\n')
check('a body full of shell syntax is pushed and its comment posted', code == 0)
check('the pushed body is after.md byte for byte', st['pushed'] == [NASTY + '\nMore.\n'])
check('the posted comment is comment.md byte for byte', st['posted'] == [NASTY + 'Comment tail.\n'])
pieces = [line for line in (NASTY + 'Comment tail.\nMore.').splitlines() if line.strip()]
check('no line of a body or comment reaches a command line',
      not any(piece in arg for call in st['calls'] for arg in call for piece in pieces))
check('nothing in the body ran', not st['canary'])
check('the body and the comment go to gh by --body-file',
      all('--body-file' in call for call in st['calls'] if call[1] in ('edit', 'comment')))

# 11. Errors before anything is written.
code, out, err, st = run(before=None)
check('a missing before.md exits 2 and calls no gh', code == 2 and one_line(out, 'error') and not st['calls'])
code, out, err, st = run(after=None)
check('a missing after.md exits 2 and calls no gh', code == 2 and not st['calls'])
code, out, err, st = run(after=' \n\n')
check('a blank after.md exits 2 and calls no gh', code == 2 and not st['calls'])
code, out, err, st = run(comment='\n')
check('a blank comment.md exits 2 and calls no gh', code == 2 and not st['calls'])
code, out, err, st = run(fail_views=[1])
check('a first fetch that fails exits 2 and writes nothing', code == 2 and kinds(st) == ['view body'])
code, out, err, st = run(args=['7', '.', '--repo', '--body=x'])
check('a repository that is not OWNER/NAME exits 2 and calls no gh', code == 2 and not st['calls'])
code, out, err, st = run(args=['-7', '.', '--repo', 'o/r'])
check('an issue number that is not a positive integer exits 2', code == 2 and not st['calls'])
code, out, err, st = run(args=['0', '.', '--repo', 'o/r'])
check('issue number 0 exits 2', code == 2 and not st['calls'])

# 12. Run without -I too, and the stand-in refuses any other issue.
code, out, err, st = run(comment=COMMENT, isolated=False)
check('the script runs the same without -I', code == 0 and st['posted'] == [COMMENT])
check('every call names issue 7 of o/r', all(call[2] == '7' and call[call.index('--repo') + 1] == 'o/r'
                                             for call in st['calls']))

print(f'\n{failures} failure(s)')
sys.exit(1 if failures else 0)
