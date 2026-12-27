#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2369 -- every SETTING is in the manual, not only every widget type (that one is
 * test_manual_coverage.cjs). settings_inventory.cjs reads the words of every control and
 * option from the source; this test wants each of them in docs/manual/en/.
 *
 * A chapter says which source files it describes, near its top:
 *     <!-- settings: components/widgetConfig/ButtonsTab.jsx, components/X.jsx -->
 * and then names each label of those files as a heading, in **bold** or in `code`, on a line
 * that also says something about it. Labels everybody knows (Cancel, Save) are described
 * once, in the chapter that claims "*".
 *
 * In a push it runs for: frontend/src/, docs/manual/en/
 *
 *   node frontend/scripts/test_manual_settings.cjs            the gate (CI)
 *   ... --chapter designer/buttons.md                         only what that chapter claims
 *   ... --table                                               the audit table (TSV)
 */
const fs = require('fs');
const path = require('path');
const { inventory, NOT_A_SETTING, HINT } = require('./settings_inventory.cjs');

const ROOT = path.resolve(__dirname, '../..');
const MANUAL = path.join(ROOT, 'docs/manual/en');
const arg = (n) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] || true : null; };

const norm = (s) => s.replace(/\\([|*_`<>\\[\]#])/g, '$1').replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
  .replace(/[‒-―]|--/g, '-').replace(/\s+/g, ' ').trim().replace(/[:.,;…]+$/, '').trim().toLowerCase();

function chapters(dir = MANUAL) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? chapters(p) : e.name.endsWith('.md') ? [{ rel: path.relative(MANUAL, p), md: fs.readFileSync(p, 'utf8') }] : [];
  });
}

/** label -> heading it stands under; only lines that say something besides the labels. */
function described(md) {
  const out = new Map();
  let heading = '';
  const put = (s) => { const k = norm(s); if (k && !out.has(k)) out.set(k, heading); };
  for (const line of md.replace(/<!--[\s\S]*?-->/g, '').split('\n')) {
    const h = line.match(/^#{1,6} (.+)$/);
    if (h) { heading = h[1].replace(/[*`]/g, '').trim(); put(heading); continue; }
    const marked = [...line.matchAll(/\*\*(.+?)\*\*|`([^`]+)`/g)].map((m) => m[1] || m[2]);
    if (!marked.length) continue;
    const rest = line.replace(/\*\*(.+?)\*\*|`([^`]+)`/g, '').replace(/[^\p{L}]/gu, '');
    if (rest.length >= 12) marked.forEach(put);
  }
  return out;
}

const claimsOf = (md) => [...md.matchAll(/<!-- settings: ([^>]*?) -->/g)].flatMap((m) => m[1].split(',').map((s) => s.trim()).filter(Boolean));

/** The picture a reader of `heading` sees: under that heading, else the closest one above it, else the first of the chapter. */
function pictureFor(md, heading) {
  let here = '', last = null, first = null, own = null, above = null;
  for (const line of md.split('\n')) {
    const h = line.match(/^#{1,6} (.+)$/);
    if (h) { here = h[1].replace(/[*`]/g, '').trim(); if (here === heading && above === null) above = last; }
    const m = line.match(/!\[[^\]]*\]\([^)]*?([\w-]+\.(?:png|svg))\)/);
    if (m) { last = m[1]; first = first || last; if (here === heading) own = own || last; }
  }
  return own ? { file: own, where: 'under the heading' } : { file: above || first, where: 'same chapter' };
}

/** -> {rows: [{...entry, chapter, heading}], problems: []} */
function check(inv, pages) {
  const problems = [], rows = [];
  const byFile = new Map(), common = [];
  const files = new Set(inv.map((i) => i.file));
  for (const p of pages) {
    p.words = described(p.md);
    for (const c of claimsOf(p.md)) {
      if (c === '*') { common.push(p); continue; }
      if (!files.has(c)) { problems.push(`${p.rel}: claims ${c}, which has no setting (moved or renamed?)`); continue; }
      byFile.set(c, [...(byFile.get(c) || []), p]);
    }
  }
  for (const f of files) if (!byFile.has(f)) problems.push(`no chapter claims ${f}`);
  for (const i of inv) {
    const k = norm(i.label);
    const home = [...(byFile.get(i.file) || []), ...common].find((p) => p.words.has(k));
    const skip = NOT_A_SETTING.get(i.label) || (i.label.length > HINT ? 'explanation shown on hover' : null);
    if (!home && !skip && byFile.has(i.file)) problems.push(`${byFile.get(i.file).map((p) => p.rel).join(' / ')}: not described: "${i.label}"  (src/${i.file}:${i.line})`);
    rows.push({ ...i, chapter: home?.rel || null, heading: home?.words.get(k) || null, skip: home ? null : skip });
  }
  return { rows, problems };
}

if (require.main === module) {
  const inv = inventory();
  const pages = chapters();
  const { rows, problems } = check(inv, pages);
  if (arg('--table')) {
    console.log(['area', 'source', 'setting', 'manual', 'picture', 'note'].join('\t'));
    const md = new Map(pages.map((p) => [p.rel, p.md]));
    const pic = (r) => { const x = r.chapter && pictureFor(md.get(r.chapter), r.heading); return x && x.file ? `${x.file} (${x.where})` : ''; };
    rows.forEach((r) => console.log([r.area, `${r.file}:${r.line}`, r.label, r.chapter ? `${r.chapter}#${r.heading}` : '', pic(r), r.skip || ''].join('\t')));
    process.exit(0);
  }
  const only = arg('--chapter');
  const shown = only ? problems.filter((p) => p.split(': ')[0].split(' / ').includes(only)) : problems;
  let failed = 0;
  const ok = (what, cond, detail) => { console.log(`${cond ? 'PASS' : 'FAIL'}  ${what}${cond ? '' : '\n      ' + detail}`); if (!cond) failed += 1; };
  ok(`${inv.length} settings of ${new Set(inv.map((i) => i.file)).size} source files are in the manual`, !shown.length,
    shown.join('\n      ') + `\n      (${shown.length}) fix: describe it in the named chapter, or claim the file with <!-- settings: ... -->`);
  if (!only) {
    // the test itself has to be able to fail
    const some = inv.find((i) => i.file === 'components/fieldEditor/optionsPanels.jsx' && i.label === 'Location field');
    const fails = (what, i, p, text) => ok(`catches ${what}`, check(i, p).problems.some((x) => x.includes(text)), 'nothing reported');
    const cut = (re) => pages.map((p) => ({ rel: p.rel, md: p.md.split('\n').filter((l) => !re.test(l)).join('\n') }));
    fails('a new setting', [...inv, { ...some, label: 'Brand new switch' }], pages, 'not described: "Brand new switch"');
    fails('a new panel', [...inv, { ...some, file: 'components/widgetConfig/NewCfg.jsx' }], pages, 'no chapter claims components/widgetConfig/NewCfg.jsx');
    fails('a removed description', inv, cut(/\*\*Location field\*\*/), 'not described: "Location field"');
    fails('a bare list of names without a word about them', [...inv, { ...some, label: 'Bare name' }],
      pages.map((p) => ({ rel: p.rel, md: claimsOf(p.md).includes(some.file) ? p.md + '\n- **Bare name**\n' : p.md })), 'not described: "Bare name"');
  }
  process.exit(failed ? 1 : 0);
}
module.exports = { check, chapters, claimsOf };
