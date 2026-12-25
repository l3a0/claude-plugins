// Runs read_todo.js on a stand-in To Do page, for test_todo_to_reminders.py. Prints the reader's last status and lists.
//
//     node tests/todo_page.js <read_todo.js> '<page as JSON>'
//
// The stand-in answers only the selectors the reader uses, so it tests the reader's checks and not To Do's own markup.
const fs = require('fs');
const [, , script, json] = process.argv;
const page = JSON.parse(json);
const el = (text = '', found = {}, attrs = {}, more = {}) => ({
  innerText: text, textContent: text, className: '', click() {}, scrollIntoView() {},
  querySelector: s => (found[s] ?? [])[0] ?? null, querySelectorAll: s => found[s] ?? [],
  getAttribute: n => attrs[n] ?? null, classList: {contains: () => false}, ...more,
});
const box = done => el('', {}, page.noTicks ? {} : {'aria-checked': String(done)});
let open = null;
let shown = page.tasks.filter(t => !t.done || !page.folded);
let reads = 0;
// To Do draws the first rows of a long list, and scrolling to the end adds more. `drawn` is how many are drawn so far.
let drawn = page.drawn ?? Infinity;
const scroller = {set scrollTop(_) { drawn += 1; }, scrollHeight: 100};
const rows = page.tasks.map((t, i) => {
  const ticks = t.steps.filter(s => s[1]).length;
  const count = t.row ?? (t.steps.length ? `\n${ticks} of ${t.steps.length}` : '');
  return el(t.title + count + (t.marks ?? ''), {}, {}, {click() {
    if (!t.stuck) { open = t; reads = 0; location.pathname = `/tasks/id/${i}`; }
    if (page.grows) { shown = [...shown, page.tasks[0]]; page.grows = false; }
    if (page.drops) { shown = [...shown.slice(1), shown[0]]; page.drops = false; }
  }});
});
const pane = t => el('', {
  '.detailHeader': [el('', {'[aria-label]': [el('', {}, {'aria-label': `${t.star ?? 'Mark task as important'}. ${t.title}`})]})],
  '.detailHeader-title .editableContent-display': [el(t.title)],
  '.detailHeader-checkbox[aria-checked]': [box(t.done)],
  '.step-container .step': (t.late && reads++ < t.late ? [] : t.steps).map(([title, done]) => el('', {textarea: [{value: title}], '[role=checkbox]': [box(done)]})),
  '.section-item.isSet': (t.items ?? []).map(x => el(x)),
  '.detailCategories-section': [el(t.category ?? 'Pick a category')],
  '.file-item': (t.files ?? []).map(x => el(x)),
  'a[href]:not(.file-item)': (t.links ?? []).map(([text, href]) => el(text, {}, {}, {href})),
  '.ql-editor': [el(t.note ?? '')],
});
const card = el(`Completed\n${page.completed ?? page.tasks.filter(t => t.done).length}`, {}, {}, {click() { shown = page.tasks; page.folded = false; }});
global.window = global;
global.location = {pathname: '/tasks/list'};
global.document = {
  querySelector: s => s === '.details-body' ? open && pane(open) : s === '.listTitle' ? el(page.name)
    : s === '.rightColumn' ? el(`${open.title}\n${open.note ?? ''}\n${open.stamp ?? 'Created on Fri, December 25'}\n`)
    : s === '.taskCard.collapsed .taskCard-header' ? (page.folded && drawn > shown.length ? card : null)
    : s === '.chunkedScrollContainer' ? scroller
    : s === '.listItem-container.active .listItem-count' ? el(String(page.badge)) : null,
  querySelectorAll: s => s === '.taskItem' ? shown.slice(0, drawn).map(t => rows[page.tasks.indexOf(t)])
    : s === '.taskCard-header' && page.tasks.some(t => t.done) && !page.noCard ? [card] : [],
};
const later = setImmediate;
const RealDate = Date;
let clock = 0;
global.Date = class extends RealDate { constructor() { super(2026, 0, clock++ >= (page.midnight ?? Infinity) ? 6 : 5, 23, 30); } };
global.setTimeout = f => later(f);
let saved;
global.Blob = class { constructor(parts) { saved = parts[0]; this.size = saved.length; } };
(0, eval)(fs.readFileSync(script, 'utf8'));
let runs = page.twice ? 2 : 1;
todoRead.start();
const poll = () => {
  if (todoRead.status().startsWith('reading')) return later(poll);
  if (--runs > 0) { page.name = page.next ?? page.name; todoRead.start(); return later(poll); }
  global.document.createElement = () => ({click() {}, remove() {}});
  global.document.body = {append() {}};
  URL.createObjectURL = () => 'blob:test';
  todoRead.save();
  console.log(JSON.stringify({status: todoRead.status(), saved: JSON.parse(saved)}));
};
poll();
