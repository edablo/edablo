#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2741: the text for a 3D model that has no place in the queue yet, and the list of
// computers that is read again after the program of the daily copy was made.
//   node frontend/scripts/test_t2741_messages.cjs
const fs = require('fs');
const path = require('path');
const read = (f) => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8');
let failed = 0;
const check = (name, ok, detail = '') => { console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : ` -- ${detail}`)); if (!ok) failed += 1; };

const code = read('widgets/CadViewer/stepDerivative.js').replace(/^import .*$/gm, '').replace(/^export\s+/gm, '');
const text = new Function('STEP_MAX_BYTES', code + '\nreturn preparingText;')(20 * 1024 * 1024);
const size = 40 * 1024 * 1024;
const full = text({ status: 'queued', position: null, full: true }, size);
check('a full queue says so and asks to keep the window open', /waiting already/.test(full) && /keep this window open/.test(full), full);
check('a model in the queue keeps its place', /Waiting for 2 other models/.test(text({ status: 'queued', position: 3 }, size)));
check('the next one starts', /Starting/.test(text({ status: 'queued', position: 1 }, size)));

// The real download step of the panel, with stand-ins for the server and the browser.
const src = read('components/CopyDailyPanel.jsx');
const from = src.indexOf('const program = ');
const step = src.slice(from, src.indexOf('.catch(() => {});', from) + '.catch(() => {});'.length);
const run = async (answer) => {
  const log = [];
  const program = new Function('prove', 't', 'apiPost', 'programText', 'window', 'tenant', 'daily', 'saveBlob', 'setMade', 'act', step + '\nreturn program;')(
    async (_a, _b, go) => go({}), k => k, async () => { if (answer instanceof Error) throw answer; return answer; }, () => 'text', { location: { origin: 'x' } }, 't', { hour: 1 },
    () => log.push('saved'), () => log.push('made'), async (fn) => { await fn(); log.push('list read again'); });
  await program();
  return log.join(', ');
};
(async () => {
  const made = await run({ token: 'k' });
  check('the list is read again after the program is saved', made === 'saved, made, list read again', made);
  const cancelled = await run(new Error('cancelled'));
  check('nothing is read again when it was cancelled', cancelled === '', cancelled);
  process.exit(failed ? 1 : 0);
})();
