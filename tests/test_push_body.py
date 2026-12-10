#!/usr/bin/env python3
"""Tests for skills/decompose-problem/scripts/push_body.py against a stand-in `gh`.

    python3 tests/test_push_body.py

The stand-in keeps the issue's body and comments in a JSON file, so the test needs no network and no GitHub login.
Each case sets how the stand-in behaves: whether a push or a post lands, what exit status it reports, which reads
fail or print something that is not the JSON gh prints, and whether a write hangs past the script's time limit. The
stand-in logs every call before it reads any option, so a case can check what the script ran, and it fails on a call
to another issue or repository.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'skills', 'decompose-problem', 'scripts', 'push_body.py')

GH = '''#!%s
import json, os, sys, time
path = os.environ['STUB_STATE']

def load():
    with open(path, encoding='utf-8') as f:
        return json.load(f)

def save(s):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(s, f)

s = load()
args = sys.argv[1:]
s['calls'].append(args)
save(s)

def opt(name):
    return args[args.index(name) + 1] if name in args else None

def text_of():
    # The real gh takes the text by --body too, so the stand-in records that as a push or a post.
    if opt('--body') is not None:
        return opt('--body')
    if opt('--body-file') == '-':
        return sys.stdin.buffer.read().decode('utf-8')
    with open(opt('--body-file'), encoding='utf-8', newline='') as f:
        return f.read()

if args[2] != '7' or opt('--repo') != 'o/r':
    sys.exit('stand-in gh: wrong issue or repository: ' + ' '.join(args))
if args[:2] == ['issue', 'view']:
    s['views'] += 1
    save(s)
    if s['views'] in s['fail_views']:
        sys.exit('stand-in gh: view failed')
    if str(s['views']) in s['raw_views']:
        print(s['raw_views'][str(s['views'])])
        sys.exit(0)
    field = opt('--json')
    if field == 'body':
        print(json.dumps({'body': s['body']}))
    elif field == 'comments':
        print(json.dumps({'comments': [{'author': {'login': a}, 'body': c, 'viewerDidAuthor': a == s['me']}
                                       for a, c in s['comments']]}))
    else:
        sys.exit('stand-in gh: unexpected field ' + field)
elif args[:2] in (['issue', 'edit'], ['issue', 'comment']):
    edit = args[1] == 'edit'
    text = text_of()

    def land(s):
        if edit and s['edit_lands']:
            s['body'] = text + s['stored_suffix']
        elif edit and s['edit_to'] is not None:
            s['body'] = s['edit_to']
        elif not edit and s['comment_lands']:
            s['comments'].append([s['me'], text + s['stored_suffix']])

    s['pushed' if edit else 'posted'].append(text)
    hang = s['edit_hangs' if edit else 'comment_hangs']
    if hang:
        # The write lands only after the script stopped waiting and killed this process, as a request that got no
        # answer can still land on the server. A detached child with no hold on the script's pipes lands it. With
        # answer_first, this process answers with its exit status at once instead, as gh does when GitHub's answer to
        # a write it still makes is an error such as a 502.
        if s['land_first']:
            land(s)
        save(s)
        if os.fork():
            if s['answer_first']:
                sys.exit(s['edit_exit' if edit else 'comment_exit'])
            time.sleep(60)
            sys.exit(1)
        os.setsid()
        null = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        time.sleep(hang)
        s = load()
    if not (hang and s['land_first']):
        land(s)
    save(s)
    sys.exit(s['edit_exit' if edit else 'comment_exit'])
else:
    sys.exit('stand-in gh: unexpected call: ' + ' '.join(args))
''' % sys.executable

BEFORE = '## Why\n\nThe job decides at close-20, per #390.\n'
AFTER = '## Why\n\nThe job decides at close-20 (#390).\n'
COMMENT = 'Cut the second telling of #390.\n'
ME = 'pass-login'

failures = 0


def check(name, cond):
    global failures
    print(('ok   ' if cond else 'FAIL ') + name)
    failures += not cond


def run(live=BEFORE, before=BEFORE, after=AFTER, comment=None, comments=(), args=None, isolated=True, links=(),
        hardlinks=(), pipes=(), folder_link=False, folder_name='7', wait=0, **stub):
    """Write the folder, run the script against the stand-in, and return (exit code, stdout, stderr, state).

    `comments` holds bare texts, which count as the running login's, or [login, text] pairs. `links` names files of the
    folder to write as symbolic links to a file outside it, `hardlinks` files to write as a second name of a file
    outside it, and `pipes` files to make as named pipes. With `folder_link` the folder itself is a link to a folder
    holding the files. With `wait`, the state is read again that many seconds after the script ends, so a write that
    lands late shows.
    """
    state = {'body': live, 'comments': [c if isinstance(c, list) else [ME, c] for c in comments], 'calls': [],
             'views': 0, 'fail_views': [], 'raw_views': {}, 'pushed': [], 'posted': [], 'edit_lands': True,
             'edit_exit': 0, 'edit_to': None, 'stored_suffix': '', 'comment_lands': True, 'comment_exit': 0,
             'edit_hangs': 0, 'comment_hangs': 0, 'answer_first': False, 'land_first': False, 'me': ME}
    state.update(stub)
    with tempfile.TemporaryDirectory() as root:
        bin_dir, folder = os.path.join(root, 'bin'), os.path.join(root, 'o', 'r', folder_name)
        os.makedirs(bin_dir)
        if folder_link:
            real = os.path.join(root, 'real-folder')
            os.makedirs(real)
            os.makedirs(os.path.dirname(folder))
            os.symlink(real, folder)
        else:
            os.makedirs(folder)
        gh = os.path.join(bin_dir, 'gh')
        with open(gh, 'w') as f:
            f.write(GH)
        os.chmod(gh, 0o755)
        for name, text in (('before.md', before), ('after.md', after), ('comment.md', comment)):
            if text is None:
                continue
            target = os.path.join(folder, name)
            if name in pipes:
                os.mkfifo(target)
                continue
            if name in links or name in hardlinks:
                target = os.path.join(root, 'elsewhere-' + name)
            with open(target, 'w', encoding='utf-8', newline='') as f:
                f.write(text)
            if name in links:
                os.symlink(target, os.path.join(folder, name))
            elif name in hardlinks:
                os.link(target, os.path.join(folder, name))
        state_path = os.path.join(root, 'state.json')
        with open(state_path, 'w', encoding='utf-8') as f:
            json.dump(state, f)
        env = {**os.environ, 'PATH': bin_dir + os.pathsep + os.environ['PATH'], 'STUB_STATE': state_path}
        argv = [sys.executable, *(['-I'] if isolated else []), SCRIPT,
                *(args(folder) if callable(args) else args if args is not None else ['7', folder, '--repo', 'o/r'])]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=root, timeout=120)
        except subprocess.TimeoutExpired:
            # A run that hangs fails its own case and lets the rest run.
            done = subprocess.CompletedProcess(argv, -1, 'hung: the run did not end within 120 seconds\n', '')
        if wait:
            subprocess.run([sys.executable, '-c', 'import time; time.sleep(%r)' % wait])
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


def texts(state):
    return [text for _, text in state['comments']]


# 1. Everything lands, with no comment to post.
code, out, err, st = run()
check('a push that lands with no comment.md exits 0', code == 0)
check('it prints one line naming the outcome', one_line(out, 'landed'))
check('it pushes after.md, reads the body back, and reads no comments',
      kinds(st) == ['view body', 'edit', 'view body'])
check('the live body is after.md', st['body'] == AFTER and st['pushed'] == [AFTER])

# 2. Everything lands, with a comment.
code, out, err, st = run(comment=COMMENT, comments=['an older comment'])
check('a push and a comment that land exit 0', code == 0 and one_line(out, 'landed'))
check('the comment is posted once, after the body is live',
      kinds(st) == ['view body', 'edit', 'view body', 'view comments', 'comment', 'view comments'])
check('the posted comment is comment.md', st['posted'] == [COMMENT] and texts(st)[-1] == COMMENT)

# 3. The body changed before the push.
code, out, err, st = run(live=BEFORE + '\nSomeone added a line.\n', comment=COMMENT)
check('a live body that matches neither file exits 3', code == 3)
check('it prints the changed line', one_line(out, 'changed'))
check('it writes nothing when the body changed', not st['pushed'] and not st['posted'] and 'edit' not in kinds(st))
code, out, err, st = run(live='## Why\n\nThe job decides at close-30, per #390.\n')
check('a body that differs by one digit is a change', code == 3 and one_line(out, 'changed') and not st['pushed'])
code, out, err, st = run(live='## Why \n\nThe job decides at close-20, per #390.\n')
check('a space at the end of a line inside the body is a change', code == 3 and not st['pushed'])
code, out, err, st = run(live='    ' + BEFORE)
check('an indent at the start of the body is a change', code == 3 and not st['pushed'])
code, out, err, st = run(live='\n' + BEFORE)
check('a blank line at the start of the body is a change', code == 3 and not st['pushed'])
code, out, err, st = run(live=BEFORE.rstrip('\n') + ' \n')
check('a no-break space at the end of the body is a change', code == 3 and not st['pushed'])

# 4. The push did not land.
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_exit=1)
check('a push gh reports as failed that has not landed exits 6, since it may still land',
      code == 6 and one_line(out, 'unknown') and 'the push got an error or no answer' in out)
check('no comment is posted for a push that did not land', 'comment' not in kinds(st) and not st['posted'])
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_exit=0)
check('a push gh reports as done whose body still reads as before.md exits 6, as GitHub can show it late',
      code == 6 and one_line(out, 'unknown'))
check('no comment is posted for it', not st['posted'])
code, out, err, st = run(comment=COMMENT, edit_exit=1, edit_hangs=3, answer_first=True, wait=5)
check('a push gh answers with an error that GitHub makes later exits 6', code == 6 and one_line(out, 'unknown')
      and not st['posted'])
check('that push landed after the run', st['body'] == AFTER)
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_to='Someone else wrote this.\n')
check('a push overtaken by another edit exits 4', code == 4 and one_line(out, 'not landed') and not st['posted'])
code, out, err, st = run(comment=COMMENT, edit_lands=False, edit_exit=1, edit_to='Someone else wrote this.\n')
check('a push gh reports as failed whose body reads back as a third text exits 6, as it may still land',
      code == 6 and one_line(out, 'unknown') and 'the push got an error' in out and not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'2': json.dumps({'body': 'Someone else wrote this.\n'})})
check('a push gh reports as done whose read-back lags behind another edit exits 4 and says it may not be shown yet',
      code == 4 and one_line(out, 'not landed') and 'has not shown the push yet' in out and not st['posted']
      and st['body'] == AFTER)
code, out, err, st = run(comment=COMMENT, fail_views=[2])
check('a read-back that fails exits 6, since the push may have landed',
      code == 6 and one_line(out, 'unknown') and 'could not be read back' in out and 'the push was sent' in out)
check('no comment is posted when the read-back fails', not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'2': '{"body": null}'})
check('a read-back with no body text exits 6 and posts nothing', code == 6 and one_line(out, 'unknown')
      and not st['posted'])
# The write hangs 8 seconds against a limit of 3, so each read before it has 3 seconds and each read after it about 5,
# which a busy runner still meets. The state is read again after the write has landed.
SLOW = dict(args=lambda f: ['7', f, '--repo', 'o/r', '--timeout', '3'], wait=9)
code, out, err, st = run(comment=COMMENT, edit_hangs=8, **SLOW)
check('a push that gets no answer exits 6, not 4, because it may still land', code == 6 and one_line(out, 'unknown'))
check('no comment is posted for a push that got no answer', not st['posted'])
check('the push that got no answer landed later', st['body'] == AFTER)
code, out, err, st = run(comment=COMMENT, edit_hangs=8, land_first=True, **SLOW)
check('a push that gets no answer but reads back as after.md counts as landed', code == 0 and one_line(out, 'landed')
      and st['posted'] == [COMMENT])

# 5. A push gh reports as failed that landed.
code, out, err, st = run(comment=COMMENT, edit_exit=1)
check('a push gh reports as failed that landed counts as landed', code == 0 and one_line(out, 'landed'))
check('its comment is posted', st['posted'] == [COMMENT])

# 6. The comment could not be checked, or was sent and is not seen.
code, out, err, st = run(comment=COMMENT, fail_views=[3])
check('comments that cannot be read before the post exit 5', code == 5 and one_line(out, 'comment not posted'))
check('nothing is posted when the comments cannot be read first', not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'3': 'not json'})
check('comments gh prints as something other than JSON exit 5 and post nothing',
      code == 5 and one_line(out, 'comment not posted') and not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'3': json.dumps({'comments': [{'author': {'login': ME}, 'viewerDidAuthor': True}]})})
check('a comment by the login with no text exits 5 and posts nothing',
      code == 5 and one_line(out, 'comment not posted') and not st['posted'])
code, out, err, st = run(comment=COMMENT, comment_lands=False, comment_exit=1)
check('a post that does not land exits 6', code == 6 and one_line(out, 'unknown'))
code, out, err, st = run(comment=COMMENT, comment_lands=False, comment_exit=0)
check('a post gh reports as done that is not seen exits 6 and names comment.md', code == 6
      and one_line(out, 'unknown') and 'comment.md was sent' in out)
code, out, err, st = run(comment=COMMENT, fail_views=[4])
check('comments that cannot be read after the post exit 6 and name comment.md', code == 6
      and one_line(out, 'unknown') and 'comment.md was sent' in out and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, comment_exit=1)
check('a post gh reports as failed that landed counts as posted', code == 0 and one_line(out, 'landed')
      and texts(st) == [COMMENT])

# 7. A post that gets no answer and lands late is never posted twice by a rerun.
code, out, err, st = run(comment=COMMENT, comment_hangs=8, **SLOW)
check('a post that gets no answer exits 6, not 5', code == 6 and one_line(out, 'unknown'))
check('the post that got no answer landed later', texts(st) == [COMMENT])
code, out, err, st = run(live=AFTER, comments=[COMMENT], comment=COMMENT)
check('a rerun once that post has landed posts nothing', code == 0 and not st['posted'])

# 8. A comment already posted.
code, out, err, st = run(comment=COMMENT, comments=['first', COMMENT.rstrip('\n'), 'third'])
check('a comment already among the newest is not posted again', code == 0 and not st['posted'])
check('it says the comment was already there', one_line(out, 'landed') and 'already' in out)
code, out, err, st = run(comment=COMMENT, comments=[COMMENT] + ['later comment %d' % i for i in range(20)])
check('a comment older than the newest 20 is posted again', code == 0 and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, comments=[COMMENT] + ['later comment %d' % i for i in range(19)])
check('a comment that is the 20th newest is not posted again', code == 0 and not st['posted'])
code, out, err, st = run(comment=COMMENT, comments=[COMMENT] + [['someone', 'x %d' % i] for i in range(30)])
check("other logins' comments do not push the pass's own out of the newest 20", code == 0 and not st['posted'])
code, out, err, st = run(comment=COMMENT, comments=[['someone-else', COMMENT]])
check('the same text by another login does not stop the post', code == 0 and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, comments=[['someone-else', COMMENT]], comment_lands=False)
check("another login's copy does not count as the post landing", code == 6 and one_line(out, 'unknown'))
code, out, err, st = run(comment=COMMENT, comments=['Before. ' + COMMENT])
check('a longer comment that holds the text does not count as posted', code == 0 and st['posted'] == [COMMENT])
unmarked = json.dumps({'comments': [{'author': {'login': ME}, 'body': COMMENT}]})
code, out, err, st = run(comment=COMMENT, raw_views={'3': unmarked})
check('a comment gh gives with no viewerDidAuthor mark exits 5 and posts nothing',
      code == 5 and one_line(out, 'comment not posted') and not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'4': unmarked})
check('a comment with no viewerDidAuthor mark after the post exits 6', code == 6 and one_line(out, 'unknown')
      and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, raw_views={'3': json.dumps({'comments': [
    {'author': {'login': 'someone'}, 'body': COMMENT, 'viewerDidAuthor': False}]})})
check('a comment gh marks as not written by this login is skipped', code == 0 and st['posted'] == [COMMENT])

# 9. A rerun after the push landed.
code, out, err, st = run(live=AFTER, comment=COMMENT)
check('a rerun whose body is already after.md does not push again', 'edit' not in kinds(st) and not st['pushed'])
check('a rerun whose body is already after.md posts the comment', code == 0 and st['posted'] == [COMMENT])
code, out, err, st = run(live=AFTER + '\n \n', comment=COMMENT)
check('a rerun whose body is after.md with whitespace at the end posts without pushing',
      code == 0 and not st['pushed'] and st['posted'] == [COMMENT])
code, out, err, st = run(live=AFTER, comment=COMMENT, comments=[COMMENT])
check('a rerun after everything landed writes nothing', code == 0 and not st['pushed'] and not st['posted'])
code, out, err, st = run(live=BEFORE, after=BEFORE + '\n\n')
check('an after.md that only adds trailing whitespace is not pushed', code == 0 and not st['pushed'])

# 10. The extra trailing newline gh prints, and other line endings.
code, out, err, st = run(live=BEFORE.rstrip('\n'), before=BEFORE + '\n', stored_suffix='\n')
check('a before.md with the extra newline matches the live body', bool(st['pushed']))
check('a read-back that carries an extra trailing newline counts as landed', code == 0 and one_line(out, 'landed'))
code, out, err, st = run(live=BEFORE.replace('\n', '\r\n'), stored_suffix='\r\n \t')
check('Windows line endings and trailing spaces compare equal', code == 0 and st['pushed'] == [AFTER])
code, out, err, st = run(live=BEFORE.replace('\n', '\r'))
check('a lone carriage return compares equal to a line break', code == 0 and st['pushed'] == [AFTER])
code, out, err, st = run(comment=COMMENT, comments=[COMMENT.replace('\n', '\r\n') + '\n\n'])
check('a comment that differs only in trailing whitespace counts as already posted', code == 0 and not st['posted'])
code, out, err, st = run(comment=COMMENT, stored_suffix='\n')
check('a posted comment read back with trailing whitespace counts as posted', code == 0 and one_line(out, 'landed'))

# 11. Text that would break a shell command, in a body, a comment and the folder's path.
NASTY = ("## Why\n\n$(touch PWNED) `touch PWNED` '; touch PWNED; '\nEOF\n'EOF'\n--body x\n"
         "\" && touch PWNED && \"\n> $HOME %s\n")
code, out, err, st = run(live=NASTY, before=NASTY, after=NASTY + '\nMore.\n', comment=NASTY + 'Comment tail.\n',
                         folder_name='7 $(touch PWNED); touch PWNED')
check('a body full of shell syntax is pushed and its comment posted', code == 0)
check('the pushed body is after.md byte for byte', st['pushed'] == [NASTY + '\nMore.\n'])
check('the posted comment is comment.md byte for byte', st['posted'] == [NASTY + 'Comment tail.\n'])
pieces = [line for line in (NASTY + 'Comment tail.\nMore.').splitlines() if line.strip()]
check('no line of a body or comment reaches a command line',
      not any(piece in arg for call in st['calls'] for arg in call for piece in pieces))
check('nothing in the body, the comment or the path ran', not st['canary'])
check('the body and the comment go to gh on standard input by --body-file - and never --body',
      all(call[call.index('--body-file') + 1] == '-' and '--body' not in call
          for call in st['calls'] if call[1] in ('edit', 'comment')))

# 12. Errors before anything is written.
code, out, err, st = run(before=None)
check('a missing before.md exits 2 and calls no gh', code == 2 and one_line(out, 'error') and not st['calls'])
code, out, err, st = run(after=None)
check('a missing after.md exits 2 and calls no gh', code == 2 and one_line(out, 'error') and not st['calls'])
code, out, err, st = run(after=' \n\n')
check('a blank after.md exits 2 and calls no gh', code == 2 and one_line(out, 'error') and not st['calls'])
code, out, err, st = run(comment='\n')
check('a blank comment.md exits 2 and calls no gh', code == 2 and one_line(out, 'error') and not st['calls'])
for name in ('before.md', 'after.md', 'comment.md'):
    code, out, err, st = run(comment=COMMENT, links=(name,))
    check('a %s that is a link exits 2 and calls no gh' % name, code == 2 and one_line(out, 'error')
          and not st['calls'])
    code, out, err, st = run(comment=COMMENT, hardlinks=(name,))
    check('a %s with a second hard link exits 2 and calls no gh' % name, code == 2 and one_line(out, 'error')
          and not st['calls'])
    code, out, err, st = run(comment=COMMENT, pipes=(name,))
    check('a %s that is a named pipe exits 2 at once, as not a plain file, and calls no gh' % name,
          code == 2 and one_line(out, 'error') and 'not a plain file' in err and not st['calls'])
code, out, err, st = run(after=None, args=lambda f: (os.mkdir(os.path.join(f, 'after.md')), ['7', f, '--repo', 'o/r'])[1])
check('an after.md that is a folder exits 2, as not a plain file, and calls no gh',
      code == 2 and one_line(out, 'error') and 'not a plain file' in err and not st['calls'])
code, out, err, st = run(comment=COMMENT, folder_link=True)
check("an issue's folder that is a link exits 2 and calls no gh", code == 2 and one_line(out, 'error')
      and not st['calls'])
code, out, err, st = run(args=lambda f: ['7', f, '--repo', 'o/r', '--timeout', '0'])
check('a timeout of 0 is refused as an argument, with exit 2 and no gh call',
      code == 2 and one_line(out, 'error') and 'positive number of seconds' in out and not st['calls'])
code, out, err, st = run(args=['--help'])
check('the help says a gh call may run 60 seconds by default', code == 0 and '60 by default' in out)
probe = subprocess.run([sys.executable, '-I', '-c', 'import importlib.util, sys\n'
                        'spec = importlib.util.spec_from_file_location("push_body", sys.argv[1])\n'
                        'module = importlib.util.module_from_spec(spec)\n'
                        'spec.loader.exec_module(module)\n'
                        'print(module.arguments().parse_args(["7", "folder", "--repo", "o/r"]).timeout)', SCRIPT],
                       capture_output=True, text=True)
check('a run with no --timeout gives each gh call 60 seconds', probe.stdout.strip() == '60')
code, out, err, st = run(fail_views=[1])
check('a first fetch that fails exits 2 and writes nothing', code == 2 and one_line(out, 'error')
      and kinds(st) == ['view body'])
code, out, err, st = run(raw_views={'1': '[[['})
check('a first fetch that is not JSON exits 2 and writes nothing', code == 2 and one_line(out, 'error')
      and kinds(st) == ['view body'])
for label, bad in (('an option', '-o/r'), ('a URL', 'https://github.com/o/r'), ('a trailing newline', 'o/r\n'),
                   ('a name with a leading dash', 'o/-r'), ('no slash', 'or')):
    code, out, err, st = run(args=lambda f, bad=bad: ['7', f, '--repo=' + bad])
    check('a repository with %s exits 2 with an error line and calls no gh' % label,
          code == 2 and one_line(out, 'error') and not st['calls'])
for label, bad in (('0', '0'), ('-7', '-7'), ('7a', '7a')):
    code, out, err, st = run(args=lambda f, bad=bad: ['--repo', 'o/r', '--', bad, f])
    check('issue number %s exits 2 with an error line and calls no gh' % label,
          code == 2 and one_line(out, 'error') and not st['calls'])

# 13. A failure inside the script says whether a write was sent.
deep = '[' * 200000
code, out, err, st = run(comment=COMMENT, raw_views={'2': deep})
check('a failure inside the script after the push exits 6, not 2', code == 6 and one_line(out, 'unknown'))
check('it names the push as the write that may still land', 'after the push was sent' in out
      and st['pushed'] == [AFTER])
code, out, err, st = run(comment=COMMENT, raw_views={'3': deep})
check('a failure inside the script once the push read back as after.md exits 5, as only the comment is left',
      code == 5 and one_line(out, 'comment not posted') and 'failed before the post' in out and not st['posted'])
code, out, err, st = run(live=AFTER, comment=COMMENT, raw_views={'2': deep})
check('a failure inside a rerun whose body already read as after.md exits 5 and writes nothing',
      code == 5 and one_line(out, 'comment not posted') and not st['pushed'] and not st['posted'])
code, out, err, st = run(comment=COMMENT, raw_views={'4': deep})
check('a failure inside the script after the post exits 6 and names comment.md',
      code == 6 and one_line(out, 'unknown') and 'after comment.md was sent' in out and st['posted'] == [COMMENT])
code, out, err, st = run(comment=COMMENT, raw_views={'1': deep})
check('a failure inside the script before any write exits 2', code == 2 and one_line(out, 'error')
      and not st['pushed'])

# 14. Run without -I too, and the stand-in refuses any other issue.
code, out, err, st = run(comment=COMMENT, isolated=False)
check('the script runs the same without -I', code == 0 and st['posted'] == [COMMENT])
check('every issue call names issue 7 of o/r', all(call[2] == '7' and call[call.index('--repo') + 1] == 'o/r'
                                                   for call in st['calls']))

print(f'\n{failures} failure(s)')
sys.exit(1 if failures else 0)
