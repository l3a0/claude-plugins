#!/usr/bin/env python3
"""Finalize the export: completions.json -> per-location fixes -> build_notes.py -> approximate tags -> QA checks.

Run from the RUN DIRECTORY:

    python3 finalize.py <out.md> [--highlights pages/<asin>_highlights.json] [--edition "2nd ed."] [--publisher Wiley] [--year 2013] [--strict] [--force]

Optional run-directory files:
  loc_fixes.json   {"<loc>": [["<regex>", "<repl>"], ...]}   corrections for ONE highlight, verified against its crop
  approx.json      [<loc>, ...]                               spans crossing a table, figure or display equation: tagged "≈ approximate"

A WARN line means a loc_fixes.json pattern no longer matches the assembler's current output. Treat it as a stop:
re-key the pattern or drop it. --strict turns those warnings into a non-zero exit before anything is written.

It needs --force to replace earlier notes, because anything typed into them is lost. Even with --force it refuses to
write over a file that does not open with the heading of a notes file, such as one it reads. The notes are built and
tagged in a temporary folder and replace <out.md> once, so a run that stops before then leaves the earlier notes.
Every run rebuilds completions_final.json, so a correction goes in loc_fixes.json.
"""
import argparse, json, os, re, subprocess, sys, tempfile
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
from build_notes import check_output  # noqa: E402
from safe_output import same_file, write_text  # noqa: E402
RUN_DIR = os.getcwd()
ap = argparse.ArgumentParser()
ap.add_argument('out')
ap.add_argument('--highlights', default=None, help='scrape JSON from extract_highlights.js (default pages/<asin>_highlights.json)')
ap.add_argument('--edition', default=''); ap.add_argument('--publisher', default=''); ap.add_argument('--year', default='')
ap.add_argument('--strict', action='store_true', help='exit non-zero when a loc_fixes.json pattern matched nothing')
ap.add_argument('--force', action='store_true', help='replace earlier notes, and lose anything typed into them')
opts = ap.parse_args()
C = json.load(open(os.path.join(RUN_DIR, 'completions.json'), encoding='utf-8'))
LOCFIX = json.load(open(os.path.join(RUN_DIR, 'loc_fixes.json'), encoding='utf-8')) if os.path.exists(os.path.join(RUN_DIR, 'loc_fixes.json')) else {}
APPROX = json.load(open(os.path.join(RUN_DIR, 'approx.json'), encoding='utf-8')) if os.path.exists(os.path.join(RUN_DIR, 'approx.json')) else []
A = json.load(open(os.path.join(RUN_DIR, 'aligned.json'), encoding='utf-8'))
H = {str(h['loc']): h for h in A['highlights']}
HL_JSON = opts.highlights or os.path.join(RUN_DIR, 'pages', f"{A['book']['asin']}_highlights.json")
FINAL = os.path.join(RUN_DIR, 'completions_final.json')
INPUTS = [os.path.join(RUN_DIR, n) for n in ('completions.json', 'loc_fixes.json', 'approx.json', 'aligned.json')] + [HL_JSON]
check_output(opts.out, opts.force)
if os.path.realpath(opts.out).casefold() == os.path.realpath(FINAL).casefold():  # macOS ignores case in a name
    sys.exit(f'refusing to write {opts.out}, where the final completions go')
if os.path.islink(FINAL):  # a link could lead to a file typed by hand, such as overrides.json
    sys.exit(f'refusing to write through {FINAL}, which is a link')
for path in INPUTS:
    if same_file(FINAL, path):
        sys.exit(f'refusing to write {FINAL} over {path}, which this script reads')

final = {}
MISSED = 0
for loc, t in C.items():
    for pat, rep in LOCFIX.get(loc, []):
        t2 = re.sub(pat, rep, t)
        if t2 == t:
            MISSED += 1
            print(f"WARN loc {loc}: fix {pat!r} matched nothing")
        t = t2
    final[loc] = t
if MISSED:
    print(f'loc fixes that matched nothing: {MISSED} (stale patterns — re-key them against the current assemble output, or drop the ones the recut path made redundant)')
    if opts.strict:
        sys.exit('stale loc_fixes.json: re-key the patterns, or drop --strict to accept')
write_text(FINAL, json.dumps(final, indent=1, ensure_ascii=False))

out = opts.out
with tempfile.TemporaryDirectory() as tmp:
    draft = os.path.join(tmp, 'draft.md')
    cmd = [sys.executable, os.path.join(SCRIPTS, 'build_notes.py'), HL_JSON, draft, FINAL]
    for k in ('edition', 'publisher', 'year'):
        if getattr(opts, k):
            cmd += [f'--{k}', getattr(opts, k)]
    # PYTHONIOENCODING makes build_notes print UTF-8 whatever the machine's encoding is. -X utf8 would also change how
    # it reads its arguments, which can garble an accented publisher.
    r = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='backslashreplace',
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    if r.returncode:
        sys.exit(f'{r.stderr.strip()}\nbuild_notes.py failed, so {out} was not updated')
    print(r.stdout.strip().replace(draft, 'a draft'))
    md = open(draft, encoding='utf-8').read()
for loc in APPROX:
    m = re.search(rf"^### Location {loc} · \w+ · ↻ recovered$", md, re.M)  # the colour is whatever build_notes wrote
    if not m:
        sys.exit(f"approx.json lists loc {loc}, which is not a recovered section, so {out} was not updated")
    md = md.replace(m.group(0), m.group(0) + " · ≈ approximate")
if APPROX:
    md = md.replace("and is marked with a `↻` tag.", "and is marked with a `↻` tag. A few spans that cross a table, a figure or a display equation are tagged `≈`. Their text is faithful. The exact boundaries are best-effort.")
md = md.rstrip('\n') + '\n'
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
write_text(out, md)
print(f'wrote {out}')

# ---- QA ----
print('--- QA')
secs = re.findall(r'^### Location (\d+)', md, re.M)
print('sections', len(secs), 'unique', len(set(secs)))
print('pending markers', md.count('full_text_pending'), '| stray «', md.count('«'), '| ellipsis in body', sum(1 for l in md.splitlines() if l.startswith('> ') and '…' in l))
bad = []
for loc, t in final.items():
    h = H[loc]
    full = t if h['hidden'] else ((h['text'][:-1].rstrip() if h['text'].endswith('…') else h['text'].rstrip()) + ('' if t[:1] in '.,;:!?)»”’-' else ' ') + t)
    if '  ' in full: bad.append((loc, 'double space'))
    m = re.search(r'\b(\w+) \1\b', full)
    if m and m.group(1).lower() not in ('that', 'had', 'is'): bad.append((loc, 'doubled word ' + m.group(0)))
    if re.search(r'\w-\s', full) and not re.search(r'\w- ', h['text'] or ''): pass
    if re.search(r'[a-z]-[A-Z]', full): bad.append((loc, 'hyphen-case seam'))
    if full.endswith(('-', '(', ',')): bad.append((loc, 'odd ending ' + full[-12:]))
    ex = h['end'] - h['start'] + 1
    if abs(ex - len(full)) > 3: bad.append((loc, f'residual {ex - len(full)}'))
for b in bad: print('  QA', b)
print('trailing newline ok', md.endswith('\n') and not md.endswith('\n\n'))
