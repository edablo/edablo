// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_t2194_cell_cost.cjs -- T2194
// Guards three per-cell / per-commit costs measured on a 7 700-row table
// (backend/scripts/scenarios/table_scale_measure.cjs): wheel scrolling went from
// ~3.8 s to ~2.3 s of long tasks per 3 s once these were removed. Each one is a
// shape that is easy to put back without noticing, so the shape is what is checked.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');
let fails = 0;
const ok = (cond, msg) => { if (cond) console.log('ok  ', msg); else { fails++; console.error('FAIL', msg); } };

// 1. UserTabsBar must not measure the strip after every host commit: callers build
//    `tabs` fresh each render, so an effect keyed on the array is a forced layout per commit.
const tabs = read('components/UserTabsBar.jsx');
ok(!/useEffect\(\s*\(\)\s*=>\s*\{\s*checkScroll\(\);?\s*\}\s*,\s*\[\s*tabs\s*\]\s*\)/.test(tabs),
  'UserTabsBar: checkScroll is not keyed on the tabs array identity');
ok(/tabsSig/.test(tabs) && /ResizeObserver/.test(tabs), 'UserTabsBar: keyed on a tab signature + ResizeObserver for width');

// 2. AiFillOverlay: a cell of a column that is not ai_fill must not subscribe to the
//    fill-job store nor pay for the translation hook.
const ai = read('components/AiFillOverlay.jsx');
ok(/aiFill\s*\?\s*subscribe\(/.test(ai), 'AiFillOverlay: fill-job subscription only when aiFill');
const light = ai.slice(ai.indexOf('export default function AiFillOverlay'), ai.indexOf('function AiFillOverlayActive'));   // anchor-slice-ok: the check IS about which hooks sit in this text span
ok(light.length > 0 && !/useTranslation\(/.test(light) && !/useState\(/.test(light),
  'AiFillOverlay: the light (non-ai_fill) half has no translation hook and no state');

// 3. RichTextCell: markdown -> sanitized HTML is cached, bounded.
const rt = read('components/RichTextCell.jsx');
ok(/_HTML_CACHE\.get\(/.test(rt) && /_HTML_CACHE_MAX/.test(rt), 'RichTextCell: mdToHtml is memoised with a bound');

if (fails) { console.error(`\n${fails} failed`); process.exit(1); }
console.log('\nall ok');
