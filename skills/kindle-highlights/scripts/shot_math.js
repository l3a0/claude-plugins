#!/usr/bin/env node
// Compile the formulas of the screenshot route with KaTeX, and draw each display equation under its source image.
//
// Run from the run directory, after `npm install --ignore-scripts katex@0.19.5` there and `python3 shot_blocks.py report`:
//
//   node shot_math.js check [formulas.json]    # names every formula KaTeX cannot compile, and exits 1 if there is one
//   node shot_math.js sheets [formulas.json]   # writes sheets/sheet0.html and on, and a .png of each where Chrome is found
//
// A formula that compiles can still be wrong, such as a missing hat or a wrong index. So look at every sheet and compare
// each equation with the crop above it. shot_notes.py writes notes-formulas.json, the formulas as they stand in the
// finished notes, and check takes that file too. Both files name what they were made from, and the script stops when a
// batch file or the notes have changed since. Set CHROME to the browser's path where it is not the usual one.
'use strict';
const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const { createHash } = require('crypto');
const { createRequire } = require('module');
const { pathToFileURL } = require('url');

const WIDTH = 1600;
const HEIGHT = 1900; // a taller picture is shrunk before Claude reads it, which hides small subscripts

let katex;
try {
  katex = createRequire(path.join(process.cwd(), 'x.js'))('katex');
} catch {
  console.error('katex is missing: run `npm install --ignore-scripts katex@0.19.5` in the run directory');
  process.exit(1);
}

function readFormulas(name) {
  if (!fs.existsSync(name)) {
    console.error(`no ${name} here: run ${name === 'formulas.json' ? 'shot_blocks.py report' : 'shot_notes.py write'} first, from the run directory`);
    process.exit(1);
  }
  const { batches, notes, formulas } = JSON.parse(fs.readFileSync(name, 'utf8'));
  const hash = createHash('sha256');
  const files = fs.existsSync('batches') ? fs.readdirSync('batches').filter((f) => f.endsWith('.md') && !f.startsWith('.')).sort() : [];
  for (const f of files) hash.update(fs.readFileSync(path.join('batches', f)));
  if (hash.digest('hex') !== batches) {
    console.error(`a batch file changed after ${name} was written: run the script that wrote it again, which is shot_blocks.py report for `
      + 'formulas.json and shot_notes.py write for notes-formulas.json');
    process.exit(1);
  }
  if (notes && (!fs.existsSync(notes[0]) || createHash('sha256').update(fs.readFileSync(notes[0])).digest('hex') !== notes[1])) {
    console.error(`${notes[0]} changed after ${name} was written: run shot_notes.py check on it first`);
    process.exit(1);
  }
  return formulas;
}

function check(list) {
  let bad = 0;
  for (const f of list) {
    const where = `${f.id || 'in the text'} on strip ${f.strip}`;
    const strict = (code, message) => {
      console.log(`WARN ${where}: ${message}: ${f.tex.slice(0, 80)}`);
      return 'ignore';
    };
    try {
      katex.renderToString(f.tex, { displayMode: f.display, throwOnError: true, strict });
    } catch (e) {
      bad += 1;
      console.log(`ERROR ${where}: ${e.message.slice(0, 200)}`);
    }
  }
  console.log(`${list.length} formulas, ${list.filter((f) => f.display).length} of them display equations, ${bad} do not compile`);
  return bad ? 1 : 0;
}

function imageSize(file) {
  const head = fs.readFileSync(file).subarray(16, 24); // a PNG states its width and height there
  return [head.readUInt32BE(0), head.readUInt32BE(4)];
}

const STYLE = `body{margin:8px;font:14px sans-serif;columns:2;column-gap:16px;background:#fff;color:#000}
section{break-inside:avoid;border-bottom:3px solid #c33;padding:4px 0}
img{display:block;max-width:100%;margin:2px 0}
b{color:#c00}
.katex-display{margin:6px 0;text-align:left;width:max-content;transform-origin:0 0}
.katex-display>.katex{text-align:left}`;
// An equation wider than its column is shrunk to fit, and so is a page longer than the picture, so nothing is cut off.
const FIT = `document.fonts.ready.then(() => {
  for (const e of document.querySelectorAll('.katex-display')) {
    const room = e.parentElement.clientWidth / e.offsetWidth;
    if (room < 1) e.style.zoom = room;
  }
  const page = document.documentElement;
  const room = Math.min(innerHeight / page.scrollHeight, innerWidth / page.scrollWidth);
  if (room < 1) document.body.style.zoom = room;
});`;

function picture(chrome, html) {
  const png = html.replace(/html$/, 'png');
  const args = ['--headless', '--disable-gpu', '--disable-background-networking', '--hide-scrollbars', '--allow-file-access-from-files', '--virtual-time-budget=4000',
    `--window-size=${WIDTH},${HEIGHT}`, `--screenshot=${png}`, pathToFileURL(html).href];
  return new Promise((done) => {
    execFile(chrome, args, { timeout: 60000 }, (error, out, err) => {
      if (!fs.existsSync(png)) console.log(`no picture of ${path.basename(html)}: ${(err || String(error)).slice(0, 200)}`);
      done();
    });
  });
}

async function sheets(list) {
  const css = createRequire(path.join(process.cwd(), 'x.js')).resolve('katex/dist/katex.min.css');
  const pages = [];
  let used = Infinity;
  for (const f of list.filter((x) => x.display && x.id)) {
    const [w, h] = imageSize(`crops/${f.id}.png`);
    const shown = Math.min(1, 380 / h, 770 / w); // the size the crop is drawn at
    const tall = h * shown * 2 + 60; // the crop, about as much again for the rendering, and the label
    if (used + tall > 2 * HEIGHT * 0.9) {
      pages.push([]);
      used = 0;
    }
    used += tall;
    let drawn;
    try {
      drawn = katex.renderToString(f.tex, { displayMode: true, throwOnError: true, strict: 'ignore' });
    } catch (e) {
      drawn = `<b>does not compile</b> ${e.message.replace(/[&<>]/g, ' ')}`;
    }
    pages[pages.length - 1].push(`<section><b>${f.id}</b><img src="../crops/${f.id}.png" width="${Math.round(w * shown)}">${drawn}</section>`);
  }
  fs.mkdirSync('sheets', { recursive: true });
  for (const old of fs.readdirSync('sheets')) if (/^sheet\d+\.(html|png)$/.test(old)) fs.unlinkSync(path.join('sheets', old));
  const chrome = [process.env.CHROME, '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium']
    .find((p) => p && fs.existsSync(p));
  const files = pages.map((page, i) => {
    const html = path.resolve('sheets', `sheet${i}.html`);
    fs.writeFileSync(html, `<!doctype html><meta charset="utf-8">\n<link rel="stylesheet" href="${pathToFileURL(css).href}"><style>${STYLE}</style>
${page.join('\n')}
<script>${FIT}</script>\n`);
    return html;
  });
  while (chrome && files.length) await Promise.all(files.splice(0, 4).map((html) => picture(chrome, html)));
  console.log(`${pages.length} sheets, ${pages.flat().length} equations -> sheets/`);
  const bare = list.filter((x) => x.display && !x.id).map((x) => x.strip);
  if (bare.length) console.log(`${bare.length} display equations have no crop, so compare each with its strip: ${bare.join(', ')}`);
  if (!chrome) console.log('Chrome was not found, so open the .html files instead, or set CHROME to its path');
  return 0;
}

const [step, file = 'formulas.json'] = process.argv.slice(2);
const steps = { check, sheets };
if (!Object.hasOwn(steps, step || '')) {
  console.error('usage: node shot_math.js check|sheets [formulas.json]');
  process.exit(2);
}
Promise.resolve(steps[step](readFormulas(file))).then((code) => process.exit(code));
