// Reads the list that is open in Microsoft To Do on the web, and changes no task in it.
//
// Run this whole file once in the To Do tab, then for each list: open it, run todoRead.start(), and run
// todoRead.status() every few seconds until it says "read" or "stopped". todoRead.save() then downloads every list
// read so far as one JSON file, which plan.py reads.
//
// To Do shows a task's steps, notes and dates only in the pane beside the list, so the reader opens each task in turn.
// It works in the background because a list of 40 tasks takes about a minute, longer than one browser call may run.
// It stops rather than return a list with something missing: when a count To Do shows differs from what was read, when
// the pane never settles on the task that was clicked, or when the site is not in English.
window.todoRead = (() => {
  const lists = [];
  let state = 'idle';
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const lines = e => (e?.innerText ?? '').trim().replace(/\s*\n\s*/g, ' | ');
  const rows = () => [...document.querySelectorAll('.taskItem')];
  const number = e => { const m = (e?.innerText ?? '').match(/\d+/); return m ? Number(m[0]) : 0; };
  const ticked = box => {
    const v = box?.getAttribute('aria-checked');
    if (v !== 'true' && v !== 'false') throw new Error('a checkbox does not say whether it is ticked');
    return v === 'true';
  };

  function pane() {
    const b = document.querySelector('.details-body');
    if (!b) return null;
    const one = s => b.querySelector(s);
    const header = one('.detailHeader');
    const star = [...(header?.querySelectorAll('[aria-label], button') ?? [])]
      .map(e => `${e.getAttribute('aria-label') ?? ''} ${e.textContent}`).join(' ') + ' ' + (header?.textContent ?? '');
    const starred = /Remove importance/i.test(star);
    if (!starred && !/importan/i.test(star)) throw new Error('no importance button in English. Set To Do to English first');
    const category = lines(one('.detailCategories-section'));
    return {
      title: one('.detailHeader-title .editableContent-display')?.innerText ?? '',
      done: ticked(one('.detailHeader-checkbox[aria-checked]') ?? one('.detailHeader [role=checkbox]')),
      important: starred,
      steps: [...b.querySelectorAll('.step-container .step')].map(s => ({
        title: s.querySelector('textarea')?.value ?? '', done: ticked(s.querySelector('[role=checkbox]')),
      })),
      items: [...b.querySelectorAll('.section-item.isSet')].map(lines),
      categories: category === 'Pick a category' ? '' : category,
      files: [...b.querySelectorAll('.file-item')].map(lines),
      links: [...b.querySelectorAll('a[href]:not(.file-item)')].map(a => ({text: lines(a), url: a.href})),
      note: (one('.ql-editor')?.innerText ?? '').trim(),
      stamp: (document.querySelector('.rightColumn')?.innerText.match(/^(Created|Completed)\b.*$/m) ?? [''])[0],
    };
  }

  // The pane fills in pieces, so take it only once it shows the clicked task and two reads in a row agree.
  async function settled(row, before, moved) {
    let last = '';
    for (let i = 0; i < 40; i++) {
      await wait(i ? 250 : 900);
      if (moved && location.pathname === before) continue;
      const now = pane();
      const text = JSON.stringify(now);
      if (now?.title && row.innerText.includes(now.title.split('\n')[0].trim()) && text === last) return now;
      last = text;
    }
    throw new Error('the pane beside the list never settled on this task');
  }

  async function read() {
    const name = document.querySelector('.listTitle')?.innerText.trim();
    if (!name) throw new Error('no list is open');
    if (lists.some(l => l.name === name)) throw new Error('this list was already read');
    const folded = document.querySelector('.taskCard.collapsed .taskCard-header');
    if (folded) { folded.click(); await wait(2500); }
    const count = rows().length;
    const tasks = [];
    for (let i = 0; i < count; i++) {
      state = `reading task ${i + 1} of ${count}`;
      const row = rows()[i];
      row.scrollIntoView({block: 'center'});
      await wait(150);
      const before = location.pathname;
      const moved = !row.classList.contains('active');
      if (moved) (row.querySelector('.taskItem-titleWrapper') ?? row).click();
      let task;
      try { task = await settled(row, before, moved); } catch (e) { throw new Error(`task ${i + 1}: ${e.message}`); }
      const shown = lines(row).match(/(?:^|\| )(\d+) of (\d+)(?: \||$)/);
      const ticks = task.steps.filter(s => s.done).length;
      if (shown ? Number(shown[1]) !== ticks || Number(shown[2]) !== task.steps.length : task.steps.length > 0)
        throw new Error(`task ${i + 1}: read ${ticks} of ${task.steps.length} steps, and the list shows ${shown?.[0] ?? 'none'}`);
      tasks.push(task);
      if (rows().length !== count) throw new Error('the number of tasks in the list changed while it was read');
    }
    const open = tasks.filter(t => !t.done).length;
    const badge = number(document.querySelector('.listItem-container.active .listItem-count'));
    if (badge !== open) throw new Error(`read ${open} open tasks, and the sidebar shows ${badge}`);
    const card = [...document.querySelectorAll('.taskCard-header')].find(e => /Completed/.test(e.innerText));
    if (!card && tasks.length > open) throw new Error('read completed tasks, and the list shows no Completed heading');
    if (card && number(card) !== tasks.length - open)
      throw new Error(`read ${tasks.length - open} completed tasks, and the list shows ${number(card)}`);
    lists.push({name, tasks});
    const sum = f => tasks.reduce((n, t) => n + f(t), 0);
    state = `read: ${open} open and ${tasks.length - open} completed tasks, ${sum(t => t.steps.length)} steps, ` +
            `${sum(t => t.files.length)} files`;
  }

  return {
    start() {
      if (state.startsWith('reading')) return state;
      state = 'reading';
      read().catch(e => { state = `stopped: ${e.message}`; });
      return state;
    },
    status: () => state,
    lists: () => lists.map(l => `${l.name}: ${l.tasks.length} tasks`),
    save(file = 'todo-export.json') {
      const d = new Date();
      const day = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-');
      const blob = new Blob([JSON.stringify({readOn: day, lists})], {type: 'application/json'});
      const a = Object.assign(document.createElement('a'), {href: URL.createObjectURL(blob), download: file});
      document.body.append(a); a.click(); a.remove();
      return `${lists.length} lists, ${blob.size} bytes, in ${file}`;
    },
  };
})();
'ready';
