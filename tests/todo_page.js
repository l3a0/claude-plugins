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
const box = done => el('', {}, {'aria-checked': String(done)});
let open = null;
let shown = page.tasks.filter(t => !t.done || !page.folded);
const rows = page.tasks.map((t, i) => {
  const ticks = t.steps.filter(s => s[1]).length;
  const count = t.row ?? (t.steps.length ? `\n${ticks} of ${t.steps.length}` : '');
  return el(t.title + count, {}, {}, {click() { if (!t.stuck) { open = t; location.pathname = `/tasks/id/${i}`; } }});
});
const pane = t => el('', {
  '.detailHeader': [el(t.star ?? 'Mark task as important')],
  '.detailHeader-title .editableContent-display': [el(t.title)],
  '.detailHeader-checkbox[aria-checked]': [box(t.done)],
  '.step-container .step': t.steps.map(([title, done]) => el('', {textarea: [{value: title}], '[role=checkbox]': [box(done)]})),
  '.section-item.isSet': (t.items ?? []).map(x => el(x)),
  '.detailCategories-section': [el('Pick a category')],
  '.ql-editor': [el(t.note ?? '')],
});
const card = el(`Completed\n${page.tasks.filter(t => t.done).length}`, {}, {}, {click() { shown = page.tasks; page.folded = false; }});
global.window = global;
global.location = {pathname: '/tasks/list'};
global.document = {
  querySelector: s => s === '.details-body' ? open && pane(open) : s === '.listTitle' ? el(page.name)
    : s === '.rightColumn' ? el(`note\n${open.stamp ?? 'Created on Fri, December 25'}\n`)
    : s === '.taskCard.collapsed .taskCard-header' ? (page.folded ? card : null)
    : s === '.listItem-container.active .listItem-count' ? el(String(page.badge)) : null,
  querySelectorAll: s => s === '.taskItem' ? shown.map(t => rows[page.tasks.indexOf(t)])
    : s === '.taskCard-header' && page.tasks.some(t => t.done) ? [card] : [],
};
const later = setImmediate;
global.setTimeout = f => later(f);
let saved;
global.Blob = class { constructor(parts) { saved = parts[0]; this.size = saved.length; } };
(0, eval)(fs.readFileSync(script, 'utf8'));
todoRead.start();
const poll = () => {
  if (todoRead.status().startsWith('reading')) return later(poll);
  global.document.createElement = () => ({click() {}, remove() {}});
  global.document.body = {append() {}};
  URL.createObjectURL = () => 'blob:test';
  todoRead.save();
  console.log(JSON.stringify({status: todoRead.status(), saved: JSON.parse(saved)}));
};
poll();
