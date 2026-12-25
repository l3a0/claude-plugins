// Reads the list that is open in Microsoft To Do on the web, and changes no task in it.
//
// Run this whole file once in the To Do tab, then for each list: open it, run todoRead.start(), and run
// todoRead.status() every few seconds until it says "read" or "stopped". todoRead.save() then downloads every list
// read so far as one JSON file, which plan.py reads.
//
// To Do shows a task's steps, notes and dates only in the pane beside the list, so the reader opens each task in turn.
// It works in the background because a list of 40 tasks takes about a minute, longer than one browser call may run.
// It stops when something To Do shows in the list was not read: the number of open tasks, completed tasks or steps, or
// the mark of a file, a note or a due date. It also stops when it meets one task twice, because a row that moved would
// hide another, when the pane never settles on the task that was clicked, when the day changes between lists, because
// To Do writes some dates as "Today", or when the importance button is not in English.
window.todoRead = (() => {
  const lists = [];
  let state = 'idle';
  let day;
  const today = () => {
    const d = new Date();
    return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-');
  };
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
    const labels = [...(header?.querySelectorAll('[aria-label]') ?? [])].map(e => e.getAttribute('aria-label'));
    const starred = labels.some(l => l.startsWith('Remove importance'));
    if (!starred && !labels.some(l => l.startsWith('Mark task as important')))
      throw new Error('no importance button in English. Set To Do to English first');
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
      // The stamp is the last line of the pane, and a title or a note above it may start with the same word.
      stamp: (document.querySelector('.rightColumn')?.innerText.match(/^(Created|Completed)\b.*$/gm) ?? ['']).at(-1),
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

  // To Do draws the top of a list and adds rows as it scrolls, and the Completed heading comes after the open tasks. So
  // look for each row in turn, unfold the heading when it appears, and scroll to the end before deciding there is none.
  async function rowAt(i) {
    for (let n = 0; n < 12; n++) {
      const folded = document.querySelector('.taskCard.collapsed .taskCard-header');
      if (folded) { folded.click(); await wait(2500); }
      if (rows()[i]) return rows()[i];
      const box = document.querySelector('.chunkedScrollContainer');
      if (box) box.scrollTop = box.scrollHeight;
      await wait(250);
    }
    return null;
  }

  async function read() {
    const name = document.querySelector('.listTitle')?.innerText.trim();
    if (!name) throw new Error('no list is open');
    if (lists.some(l => l.name === name)) throw new Error('this list was already read');
    day ??= today();
    const tasks = [];
    const met = new Set();
    let top;
    for (let i = 0, row; (row = await rowAt(i)); i++) {
      state = `reading task ${i + 1}`;
      top ??= lines(row);
      if (lines(rows()[0]) !== top) throw new Error('the top of the list moved while it was read');
      row.scrollIntoView({block: 'center'});
      await wait(150);
      const before = location.pathname;
      const moved = !row.classList.contains('active');
      if (moved) (row.querySelector('.taskItem-titleWrapper') ?? row).click();
      let task;
      try { task = await settled(row, before, moved); } catch (e) { throw new Error(`task ${i + 1}: ${e.message}`); }
      if (met.has(location.pathname)) throw new Error(`task ${i + 1} was already read, so a row moved while the list was read`);
      met.add(location.pathname);
      const beside = lines(row).slice(task.title.trim().replace(/\s*\n\s*/g, ' | ').length);
      const shown = beside.match(/(?:^|\| )(\d+) of (\d+)(?: \||$)/);
      const ticks = task.steps.filter(s => s.done).length;
      if (shown ? Number(shown[1]) !== ticks || Number(shown[2]) !== task.steps.length : task.steps.length > 0)
        throw new Error(`task ${i + 1}: read ${ticks} of ${task.steps.length} steps, and the list shows ${shown?.[0] ?? 'none'}`);
      // The list shows a task's categories too, and one of them may read like a mark.
      const marks = beside.split(' | ').filter(m => !task.categories.split(' | ').includes(m));
      for (const [mark, read] of [[/^Files attached$/, task.files.length],
        [/^Note$/, task.note],
        [/^(Due|Overdue)\b/, task.items.some(x => /^(Due|Overdue)\b/.test(x))]])
        if (marks.some(m => mark.test(m)) && !read) throw new Error(`task ${i + 1}: the list marks it ${mark}, and none was read`);
      tasks.push(task);
    }
    const open = tasks.filter(t => !t.done).length;
    const badge = number(document.querySelector('.listItem-container.active .listItem-count'));
    if (badge !== open) throw new Error(`read ${open} open tasks, and the sidebar shows ${badge}`);
    const card = [...document.querySelectorAll('.taskCard-header')].find(e => /Completed/.test(e.innerText));
    if (!card && tasks.length > open) throw new Error('read completed tasks, and the list shows no Completed heading');
    if (card && number(card) !== tasks.length - open)
      throw new Error(`read ${tasks.length - open} completed tasks, and the list shows ${number(card)}`);
    if (today() !== day) throw new Error('the day changed since the first list was read. Reload the page and read every list again');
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
    save(file = 'todo-export.json') {
      const blob = new Blob([JSON.stringify({readOn: day, lists})], {type: 'application/json'});
      const a = Object.assign(document.createElement('a'), {href: URL.createObjectURL(blob), download: file});
      document.body.append(a); a.click(); a.remove();
      return `${lists.length} lists, ${blob.size} bytes, in ${file}`;
    },
  };
})();
'ready';
