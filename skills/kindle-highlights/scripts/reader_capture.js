/* Cloud Reader capture helper — install ONCE per page load via Control_Chrome.execute_javascript on the
 * read.amazon.com/?asin=<ASIN> tab (the whole file is one IIFE; it returns 'installed'). A reload wipes it:
 * re-run this file after every location.reload().
 *
 * Then drive it with small follow-up calls (each is one execute_javascript):
 *   __kh.snapshot                               // display settings as of THIS install. Copy the string out at the FIRST
 *                                               // install, before applySettings, and pass it back explicitly at the end:
 *                                               // __kh.restoreSettings('<the string you saved>'). A helper installed after
 *                                               // a reload snapshots the ALREADY-APPLIED settings, so the bare call restores
 *                                               // the wrong thing.
 *   __kh.applySettings(4, 2)                    // font index 4 + two columns via localStorage, then reload (re-install after)
 *   __kh.jump(299484)                           // annotations panel: open → click #notebook-grouped-item-<pos> → close
 *   __kh.capture('s000')                        // capture the current screen; poll __kh.last, null until it is done
 *   __kh.sweep(1, 25, 's')                      // 25 × (next page → wait for the new render → capture 's001'..'s025')
 *                                               // The next batch is __kh.sweep(26, 25, 's'): a name is never reused
 *   JSON.stringify(__kh.sweepLog.slice(-5))     // poll progress: [i, changed, label, tokens] per screen
 *   JSON.stringify(__kh.sweepEnd)               // null while sweeping; then {why: 'end'|'hidden'|'stopped'|'count', failed: [], ...}
 *   __kh.stopSweep()                            // ask a running sweep to stop after the screen it is on
 *
 * Each capture POSTs two files to the localhost receiver (scripts/receiver.py), which keeps an existing file and answers
 * 409. A refused or failed post comes back as `err`, from capture() and in the sweepLog entry:
 *   pages/<name>.png   the page render(s) drawn into a canvas with a 64 px white border (Vision clips glyphs at the
 *                      image edge without it), at the render's native resolution (≤ 2048 px wide),
 *   pages/<name>.json  every .kg-client-highlight WORD rect, normalized to that PNG: {tok: "<start>/<end>", x, y, w, h,
 *                      hcss}, plus the footer label, settings and viewport. cutter.py matches OCR words to these rects.
 *
 * Requirements that bit in practice: the tab must stay document.visibilityState === 'visible' (renders freeze when
 * hidden — a macOS full-screen Chrome window goes hidden the moment the user switches Space); the annotations panel
 * must be CLOSED before flipping (jump() closes it); two-column mode (applySettings(_, 2)) keeps lines short enough
 * that Vision does not drop the last character of every line.
 */
(() => {
  const K = window.__kh = {};
  K.RX = 'http://127.0.0.1:8931';
  K.PAD = 64;
  K.snapshot = localStorage.getItem('KWR_Display_Settings');
  K.pageImgs = () => [...document.querySelectorAll('img')].filter(i => i.src.startsWith('blob:') && i.complete && i.naturalWidth > 200 && i.getBoundingClientRect().width > 100);
  K.label = () => (document.querySelector('.footer-label.position')?.innerText || '').trim();
  K.imgSrc = () => K.pageImgs().map(i => i.src).join(',');
  K.sleep = ms => new Promise(r => setTimeout(r, ms));
  K.rects = () => {
    const out = [];
    for (const d of document.querySelectorAll('.kg-client-highlight')) {
      const tok = [...d.classList].find(c => /^\d+\/\d+$/.test(c));
      if (!tok) continue;
      const r = d.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) continue;
      out.push({ tok, x: r.left, y: r.top, w: r.width, h: r.height });
    }
    return out;
  };
  // POST to the receiver and return its reply. Any answer but 2xx throws, since fetch() itself resolves on a 409 or a 500.
  K.post = async (path, name, body) => {
    const r = await fetch(K.RX + path + '?name=' + name, { method: 'POST', body });
    const text = await r.text();
    if (!r.ok) throw new Error(r.status + ' ' + text);
    return text;
  };
  K.shoot = async (name) => {
    const imgs = K.pageImgs();
    if (!imgs.length) return { err: 'no page img' };
    const rs = imgs.map(i => i.getBoundingClientRect());
    const ux = Math.min(...rs.map(r => r.left)), uy = Math.min(...rs.map(r => r.top));
    const ux2 = Math.max(...rs.map(r => r.right)), uy2 = Math.max(...rs.map(r => r.bottom));
    const scale = imgs[0].naturalWidth / rs[0].width, P = K.PAD;
    const W = Math.round((ux2 - ux) * scale), H = Math.round((uy2 - uy) * scale);
    const c = document.createElement('canvas');
    c.width = W + 2 * P; c.height = H + 2 * P;
    const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
    imgs.forEach((im, i) => { const r = rs[i]; g.drawImage(im, P + Math.round((r.left - ux) * scale), P + Math.round((r.top - uy) * scale), Math.round(r.width * scale), Math.round(r.height * scale)); });
    // rects normalized to the PADDED canvas, so OCR coordinates (normalized to the PNG) line up directly
    const rects = K.rects().map(r => ({ tok: r.tok, x: (P + (r.x - ux) * scale) / c.width, y: (P + (r.y - uy) * scale) / c.height, w: r.w * scale / c.width, h: r.h * scale / c.height, hcss: r.h }));
    const meta = { name, label: K.label(), union: { x: ux, y: uy, w: ux2 - ux, h: uy2 - uy }, pad: P, scale, nImgs: imgs.length, natural: imgs.map(i => [i.naturalWidth, i.naturalHeight]), canvas: [c.width, c.height], dpr: devicePixelRatio, inner: [innerWidth, innerHeight], rects, vis: document.visibilityState, settings: localStorage.getItem('KWR_Display_Settings') };
    const blob = await new Promise(res => c.toBlob(res, 'image/png'));
    const seen = { nRects: rects.length, toks: [...new Set(rects.map(r => r.tok))], label: meta.label };
    try {
      const r1 = await K.post('/page', name + '.png', blob);
      const r2 = await K.post('/json', name + '.json', JSON.stringify(meta));
      return { r1, r2, ...seen };
    } catch (e) { return { err: String(e), ...seen }; }
  };
  // K.last is null while a capture runs and then holds its result, so a poll never reads an earlier capture's reply.
  K.capture = async (name) => {
    K.last = null;
    let r; try { r = await K.shoot(name); } catch (e) { r = { err: String(e) }; }
    return K.last = r;
  };
  // Page flip: mousedown + mouseup at the centre of the chevron — exactly one viewport per pair. (.click() is inert,
  // synthetic ArrowRight dies after any Aa-panel interaction, and the full 5-event pointer sequence double-fires.)
  K.press = (sel) => {
    const b = document.querySelector(sel);
    if (!b) return false;
    const r = b.getBoundingClientRect();
    const o = { bubbles: true, cancelable: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0 };
    b.dispatchEvent(new MouseEvent('mousedown', o)); b.dispatchEvent(new MouseEvent('mouseup', o));
    return true;
  };
  K.next = () => K.press('[aria-label="Next page"]');
  K.prev = () => K.press('[aria-label="Previous page"]');
  // Jump to a highlight by its DB start position via the annotations panel (items exist only after the panel opens;
  // the OPEN panel swallows page flips, so close it before sweeping).
  K.jump = async (pos) => {
    const open = [...document.querySelectorAll('[aria-label]')].find(e => e.getAttribute('aria-label') === 'Annotations');
    if (open) open.click();
    let it = null;
    for (let i = 0; i < 40 && !(it = document.querySelector('#notebook-grouped-item-' + pos)); i++) await K.sleep(250);
    if (!it) return { err: 'no panel item for ' + pos + ' (panel lists at most ~500 highlights)' };
    // The panel is a virtual list: an item far outside the viewport takes the click without navigating, so
    // scroll it into view first. Without this the reader silently stays on the page it was already showing.
    it.scrollIntoView({ block: 'center' });
    await K.sleep(800);
    const tgt = it.querySelector('[data-testid=notebook-item-label]') || it;
    const b = tgt.getBoundingClientRect();
    const ev = { bubbles: true, cancelable: true, clientX: b.left + b.width / 2, clientY: b.top + b.height / 2, button: 0 };
    tgt.dispatchEvent(new MouseEvent('mousedown', ev));
    tgt.dispatchEvent(new MouseEvent('mouseup', ev));
    tgt.click();
    await K.sleep(1200);
    const close = document.querySelector('[aria-label="Close Annotations"]');
    if (close) close.click();
    await K.sleep(1500);
    return { jumped: pos, label: K.label() };
  };
  // Flip → wait until the page <img> blob URL changes (new render) → settle → capture. The loop ends on its own in
  // four cases, and K.sweepEnd.why names which: 'end' after K.END_AFTER flips in a row leave the page unchanged,
  // which is the end of the book; 'hidden' when the tab goes hidden; 'stopped' after __kh.stopSweep(); and
  // 'count' after n screens. Whichever it is, the loop posts K.sweepLog to the receiver before it
  // returns, so nothing needs a reload to stop it or to keep the log. The file is <first capture>-sweeplog.json, such as
  // s026-sweeplog.json for sweep(26, 25, 's'), so each batch's log has a name of its own.
  K.END_AFTER = 3;
  K.FLIP_WAIT_MS = 6000;
  K.stopSweep = () => { K.stopRequested = true; return 'stopping after the current screen'; };
  K.capName = (prefix, i) => (prefix || 's') + String(i).padStart(3, '0');
  K.sweep = async (from, n, prefix) => {
    K.sweeping = true; K.stopRequested = false; K.sweepEnd = null; K.sweepLog = K.sweepLog || [];
    let still = 0, why = 'count';
    const failed = [];
    for (let i = from; i < from + n; i++) {
      if (K.stopRequested) { why = 'stopped'; break; }
      const before = K.imgSrc(), lb = K.label();
      K.next();
      const t0 = Date.now();
      while (K.imgSrc() === before && Date.now() - t0 < K.FLIP_WAIT_MS) await K.sleep(150);
      await K.sleep(1300);
      const name = K.capName(prefix, i);
      let r; try { r = await K.capture(name); } catch (e) { r = { err: String(e) }; }
      if (r.err) failed.push(name);
      const changed = K.imgSrc() !== before;
      K.sweepLog.push({ i, name, changed, waited: Date.now() - t0, fromLabel: lb, label: r.label, toks: r.toks, nRects: r.nRects, err: r.err, vis: document.visibilityState });
      if (document.visibilityState !== 'visible') { why = 'hidden'; break; }
      still = changed ? 0 : still + 1;
      if (still >= K.END_AFTER) { why = 'end'; break; }
    }
    // Build the result first and publish it only once the log's post has settled, so a session that acts on a
    // non-null sweepEnd, such as by reloading, cannot lose the log.
    const last = K.sweepLog[K.sweepLog.length - 1];
    const end = { why, last: last ? last.name : null, label: last ? last.label : null, failed };
    try {
      end.saved = await K.post('/json', K.capName(prefix, from) + '-sweeplog.json', JSON.stringify(K.sweepLog));
    } catch (e) { end.saveErr = String(e); }
    K.sweepEnd = end;
    K.sweeping = false;
    return end;
  };
  // Display settings: write localStorage and reload (the transient Aa panel did not persist slider changes on one run).
  // fontSizeIndex 4 (17.6 px) + two columns is the verified OCR-friendly layout; restore from K.snapshot afterwards.
  K.applySettings = (fontIdx, cols) => {
    const s = JSON.parse(localStorage.getItem('KWR_Display_Settings') || '{}');
    if (fontIdx !== undefined) { s.fontSizeIndex = fontIdx; s.fontSize = { 0: 11, 2: 13.9, 4: 17.6, 6: 21 }[fontIdx] || s.fontSize; }
    if (cols !== undefined) s.maxNumberColumns = cols;
    localStorage.setItem('KWR_Display_Settings', JSON.stringify(s));
    setTimeout(() => location.reload(), 300);
    return JSON.stringify({ applied: s.fontSizeIndex, cols: s.maxNumberColumns, reloading: true });
  };
  // Pass the string saved at the FIRST install; the bare call falls back to this install's snapshot, which is
  // the applied settings when the helper was re-installed after applySettings reloaded the page.
  K.restoreSettings = (snapshot) => {
    const snap = snapshot || K.snapshot;
    if (!snap) return 'no snapshot recorded: pass the string you saved from __kh.snapshot';
    localStorage.setItem('KWR_Display_Settings', snap);
    setTimeout(() => location.reload(), 300);
    return 'restored ' + snap.slice(0, 60) + '…';
  };
  K.last = null; K.sweepLog = [];
  return 'installed';
})()
