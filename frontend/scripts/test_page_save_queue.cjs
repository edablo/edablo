#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2494: a page saved at once (drag/resize) is never overwritten by an older, waiting save.
 * Run: node frontend/scripts/test_page_save_queue.cjs. Uses the REAL state/pageSaveQueue.js. */
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const createPageSaveQueue = requireExport(path.join(__dirname, '..', 'src', 'state', 'pageSaveQueue.js'), 'createPageSaveQueue');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let bad = 0;
const check = (label, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) bad++;
  console.log(`${ok ? 'ok  ' : 'FAIL'}  ${label}${ok ? '' : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`}`);
};
/** An editor as usePageEditor wires it: every write marks itself sent and is tracked. */
const editor = (took = 0) => {
  const q = createPageSaveQueue(20);
  const sent = [], stored = [];
  // the server side: a write names the revision it is based on, an old one is refused
  let rev = 0, known = 0;
  const write = async (cfg) => { const base = known; sent.push(cfg); await sleep(took); if (base !== rev) { stored.push(`409 ${cfg}`); return false; } known = ++rev; stored.push(cfg); return true; };
  const save = (cfg) => q.save(cfg, write);
  return { q, sent, stored, save };
};

(async () => {
  let e = editor();
  e.q.later('title', e.save); await sleep(40); e.save('title+size'); await e.q.flush(e.save);
  check('setting saved, then a resize, then Publish: the resize stays', e.stored, ['title', 'title+size']);

  e = editor();
  e.q.later('title', e.save); e.save('title+size'); await sleep(50);
  check('a resize while the setting waits: the older page is not sent after it', e.sent, ['title+size']);

  e = editor();
  e.q.later('a', e.save); e.q.later('b', e.save); await e.q.flush(e.save); await sleep(40);
  check('Publish sends a waiting setting once, the newest one', e.stored, ['b']);

  e = editor(30);
  e.save('size'); await e.q.flush(e.save);
  check('Publish waits for a write on its way', e.stored, ['size']);

  e = editor();
  await e.q.flush(e.save);
  check('nothing pending: nothing sent', e.sent, []);

  e = editor();
  e.q.later('page A', e.save); e.q.drop(); await sleep(40); await e.q.flush(e.save);
  check('another page opened: nothing of the old one is sent', [e.sent, e.q.latest()], [[], null]);

  e = editor(20);
  const first = e.save('a'), second = e.save('b'), third = e.save('c');
  check('three quick saves: none refused, the middle one is skipped', [await first, await second, await third, e.stored], [true, true, true, ['a', 'c']]);

  e = editor(20);
  e.save('a'); e.save('b'); await e.q.flush(e.save);
  check('Publish waits for the write that waits', e.stored, ['a', 'b']);

  e = editor(20);
  e.save('a'); e.q.later('b', e.save); await sleep(70);
  check('a setting changed while a save runs goes after it', e.stored, ['a', 'b']);

  e = editor(20);
  const old = editor(5);
  e.save('A1'); e.save('A2'); e.q.drop(); e.q.save('B1', async (c) => { old.stored.push(c); return true; }); await sleep(70);
  check('another page opened: both last changes arrive', [e.stored, old.stored], [['A1', 'A2'], ['B1']]);

  console.log(bad ? `\n${bad} failed` : '\nall passed');
  process.exit(bad ? 1 : 0);
})();
