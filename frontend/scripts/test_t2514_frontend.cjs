#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_t2514_frontend.cjs -- T2514 (security audit R3, packs 13 and 14).
 * Every block fails on the code before the ticket. The two saves of R3-14-02 in a browser:
 * backend/scripts/scenarios/multiselect_two_cells.cjs.
 * Run: node frontend/scripts/test_t2514_frontend.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const read = (f) => fs.readFileSync(path.join(SRC, f), 'utf8');
const exists = (f) => fs.existsSync(path.join(SRC, f));
const load = (f, opts) => {
  const m = loadModule(path.join(SRC, f), opts);
  if (m.__error) { console.error('could not load ' + f + ':\n' + m.__error); process.exit(2); }
  return m;
};
let pass = 0; let fail = 0;
const eq = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (ok) pass += 1; else fail += 1;
  console.log((ok ? '  ok   ' : '  FAIL ') + name + (ok ? '' : ' -- ' + JSON.stringify(got) + ' != ' + JSON.stringify(want)));
};
const block = async (name, fn) => {
  console.log('\n== ' + name + ' ==');
  try { await fn(); } catch (e) { eq('runs (' + e.message + ')', false, true); }
};
const wait = (ms) => new Promise((r) => { setTimeout(r, ms); });

(async () => {
  await block('R3-14-01: the sanitised description is final', () => {
    // A sanitiser whose serializer leaves "<" alone inside an attribute, as older browsers do.
    const hooks = [];
    const inst = { sanitize: (s) => s, addHook: (n, f) => hooks.push([n, f]) };
    const DP = Object.assign(() => inst, inst);
    const Marked = class { parseInline(s) { return s; } };
    const { inlineMdToHtml } = load('utils/inlineMd.js', { inject: { Marked, DOMPurify: DP } });
    const html = '<a href="https://a.pl/<a onfocus=alert(1) x">t</a>';
    eq('an attribute that holds "<a " is left whole', inlineMdToHtml(html), html);
    const hook = (hooks.find(([n]) => n === 'afterSanitizeAttributes') || [])[1];
    const set = {};
    if (hook) hook({ tagName: 'A', setAttribute: (k, v) => { set[k] = v; } });
    eq('a link opens a new tab without an opener', set, { target: '_blank', rel: 'noopener noreferrer' });
  });

  await block('R3-14-02: one delayed save per cell', async () => {
    if (!exists('hooks/useKeyedSaves.js')) { eq('hooks/useKeyedSaves.js exists', false, true); return; }
    const { createKeyedSaves } = load('hooks/useKeyedSaves.js');
    const sent = []; const s = createKeyedSaves(20);
    s.schedule('1:a', () => sent.push('1:a old'));
    s.schedule('1:a', () => sent.push('1:a'));
    s.schedule('2:a', () => sent.push('2:a'));
    s.schedule('1:b', () => sent.push('1:b'));
    await wait(60);
    eq('three cells, three saves, the last value of each', sent.sort(), ['1:a', '1:b', '2:a']);
    sent.length = 0;
    s.schedule('1:a', () => sent.push('x')); s.flush(); eq('flush saves now', sent, ['x']);
    await wait(40); eq('and only once', sent, ['x']);
    const cell = read('components/table/EditableCell.jsx');
    eq('the cell passes its row and column', /multiSelectSaves\.schedule\(`\$\{rowId\}:\$\{colId\}`/.test(cell), true);
    eq('unmount flushes', /useEffect\(\(\) => \(\) => saves\.flush\(\)/.test(read('hooks/useKeyedSaves.js')), true);
  });

  await block('R3-14-03: an entity outside Unicode', () => {
    const { safeHref } = load('utils/safeUrl.js');
    for (const v of ['https://a.pl/&#x110000;', 'https://a.pl/&#99999999999;', '&#xffffffffffffffffffff;']) {
      let r; try { safeHref(v); r = 'no throw'; } catch (e) { r = e.name; }
      eq('does not throw: ' + v, r, 'no throw');
    }
    eq('a split scheme is still refused', safeHref('java&#115;cript:alert(1)'), '');
  });

  await block('R3-14-06: sizes and !important in stored CSS', () => {
    const { safeStyle } = load('utils/safeCss.js');
    for (const bad of ['font-size: 90000px', 'padding: 5000px', 'font: 9000px Arial', 'font: 12px/900 Arial', 'line-height: 400',
      'width: 1e9px', 'border: 9999px solid red', 'letter-spacing: 500em', 'padding: 50cqw', 'font-size:9e+9px']) eq('dropped: ' + bad, safeStyle(bad), '');
    for (const ok of ['font: 700 12px/1.4 Arial', 'font-weight: 700', 'color: #99999999', 'color: rgb(255, 255, 255)', 'width: 100%',
      'border: 1px solid #e5e7eb', 'grid-template-columns: 1fr 2fr', 'font-family: "Foo 5000px"']) eq('kept: ' + ok, safeStyle(ok), ok);
    eq('!important goes, the colour stays', safeStyle('color: red !important; margin: 4px ! IMPORTANT'), 'color: red; margin: 4px');
  });

  await block('R3-13-02: the head of a text file', async () => {
    if (!exists('utils/readTextHead.js')) { eq('utils/readTextHead.js exists', false, true); return; }
    const { readTextHead } = load('utils/readTextHead.js');
    const enc = new TextEncoder();
    let served = 0; let cancelled = false;
    const answer = (chunks) => new Response(new globalThis.ReadableStream({
      pull(c) { if (served < chunks.length) c.enqueue(chunks[served++]); else c.close(); },
      cancel() { cancelled = true; },
    }, { highWaterMark: 0 }));
    const real = global.fetch;
    try {
      global.fetch = async () => answer(Array.from({ length: 1000 }, () => enc.encode('0123456789')));
      const r = await readTextHead('/x', { limit: 25 });
      eq('stops at the limit and says so', r, { text: '0123456789012345678901234', cut: true });
      eq('the rest is not downloaded', [served < 10, cancelled], [true, true]);
      served = 0; global.fetch = async () => answer([enc.encode('ab\u0142').subarray(0, 3), enc.encode('ab\u0142').subarray(3)]);
      eq('a short file is whole, letters split between chunks too', await readTextHead('/x', { limit: 25 }), { text: 'ab\u0142', cut: false });
      served = 0; global.fetch = async () => answer([enc.encode('ab\u0142')]);
      eq('no broken letter at the cut', await readTextHead('/x', { limit: 3 }), { text: 'ab', cut: true });
    } finally { global.fetch = real; }
    const modal = read('components/FilePreviewModal.jsx');
    eq('the preview uses it and cancels on the next file', /readTextHead\(url, \{ signal: ctrl\.signal \}\)/.test(modal) && /return \(\) => ctrl\.abort\(\);/.test(modal), true);
  });

  await block('R3-13-03: an icon is a drawing', () => {
    const icon = read('components/IconPicker/SvgIcon.jsx');
    const cfg = new Function('return ' + ((icon.match(/const SVG_ONLY = (\{[\s\S]*?\n\});/) || [])[1] || '{}'))();
    eq('no filter profile', cfg.USE_PROFILES, { svg: true });
    for (const t of ['image', 'feImage', 'use', 'animate', 'set', 'style']) eq('forbidden: ' + t, (cfg.FORBID_TAGS || []).includes(t), true);
    eq('and it is what the icon is cleaned with', /DOMPurify\.sanitize\(id, SVG_ONLY\)/.test(icon), true);
  });

  await block('R3-13-06: the upload request', async () => {
    const src = read('api/client.js').match(/function _xhrFetch[\s\S]*?\n\}\n/)[0];
    class XHR {
      constructor() { this.upload = {}; this.status = 204; this.statusText = ''; this.response = new Blob([]); }
      open() {} setRequestHeader() {} abort() {} getAllResponseHeaders() { return ''; }
      send() { setTimeout(() => { try { this.onload(); } catch (e) { XHR.thrown = e.name; } }, 0); }
    }
    const send = new Function('XMLHttpRequest', src + '\nreturn _xhrFetch(() => {});')(XHR);
    const race = (p) => Promise.race([p.then((r) => r.status, (e) => e.name), wait(50).then(() => 'never answered')]);
    const c = new AbortController(); c.abort();
    eq('already aborted', await race(send('/x', { signal: c.signal })), 'AbortError');
    eq('204 has no body', await race(send('/x', {})), 204);
  });

  await block('R3-13-05, R3-13-07, R3-14-05, R3-14-07', () => {
    const prefetch = read('state/pageConfigPrefetch.js');
    eq('page id encoded (prefetch)', /page-config\/\$\{encodeURIComponent\(pageId\)\}/.test(prefetch), true);
    eq('page id encoded (save)', /page-config\/\$\{encodeURIComponent\(pageId\)\}/.test(read('hooks/usePageEditor.js')), true);
    const sys = read('api/system.js');
    eq('page id and kind encoded (system)', /page-config\/\$\{encodeURIComponent\(to\)\}/.test(sys) && /kind=\$\{encodeURIComponent\(kind\)\}/.test(sys), true);
    eq('comment stream encoded', /table_id=\$\{encodeURIComponent\(tableId\)\}&row_id=\$\{encodeURIComponent\(rowId\)\}/.test(read('widgets/recordWidgets/CommentsWidget.jsx')), true);
    const idx = read('api/linkOptionsIndex.js');
    eq('link candidates go through apiFetch', /await apiFetch\(url/.test(idx) && !/[^i]fetch\(url/.test(idx.replace(/apiFetch/g, 'API')), true);
    const clear = (read('state/interfaceView.js').match(/export function clearInterfaceMode[\s\S]*?\n\}/) || [''])[0];
    eq('sign-out drops the snapshot', /removeSessionKey\(SNAPSHOT_KEY\)/.test(clear), true);
    eq('sign-out drops the copied widgets', /const logout[\s\S]*clearClipboardWidgets\(\)[\s\S]*?\n {2}\};/.test(read('context/AuthContext.jsx')), true);
  });

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
