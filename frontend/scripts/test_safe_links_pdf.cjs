#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_safe_links_pdf.cjs -- T2491 (security re-audit R2-47..R2-53).
 * Addresses the viewer, Help and the editors may use, the PDF search marks, and the
 * bounds on text that comes from records. The same things in a browser:
 * backend/scripts/scenarios/safe_links_pdf.cjs.
 * Run: node frontend/scripts/test_safe_links_pdf.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const read = (f) => fs.readFileSync(path.join(SRC, f), 'utf8');
const load = (f) => {
  const m = loadModule(path.join(SRC, f));
  if (m.__error) { console.error('could not load ' + f + ':\n' + m.__error); process.exit(2); }
  return m;
};
let pass = 0; let fail = 0;
const eq = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (ok) pass += 1; else fail += 1;
  console.log((ok ? '  ok   ' : '  FAIL ') + name + (ok ? '' : ' -- ' + JSON.stringify(got) + ' != ' + JSON.stringify(want)));
};

console.log('== R2-48: what the PDF viewer prints and saves ==');
const { safePdfSrc } = load('utils/safeUrl.js');
const O = 'https://panel.example.com';
for (const good of ['blob:https://panel.example.com/0f-1', '/api/file?name=a.pdf&inline=true', O + '/api/file?x=1']) eq('kept: ' + good, safePdfSrc(good, O), good);
for (const bad of ['javascript:alert(1)', 'data:application/pdf;base64,AA', 'https://evil.pl/api/a.pdf', '//evil.pl/api/a',
  'blob:https://evil.pl/0f-1', '/panel/x', '/api/../panel/x', '', null]) eq('refused: ' + bad, safePdfSrc(bad, O), '');
const viewer = read('components/PdfViewer.jsx');
eq('no window.open without noopener', /window\.open\((?![^)]*noopener,noreferrer)/.test(viewer + read('utils/pdfOutput.js')), false);
// T2615: freshFileUrl only changes sig/exp of our own /api address (test_file_links.cjs)
eq('Print and Save get the checked address', /const src = safePdfSrc\(givenSrc\)/.test(viewer) && /printPdf\(freshFileUrl\(src\)\)/.test(viewer) && /downloadPdf\(freshFileUrl\(src\), /.test(viewer), true);
eq('PDF links open in a new tab', /externalLinkTarget="_blank" externalLinkRel="noopener noreferrer"/.test(viewer), true);

console.log('\n== R2-53: search marks ==');
const { markMatches, findInPages } = load('utils/pdfText.js');
const M = (s) => '<mark class="pdfhl">' + s + '</mark>';
eq('"amp" does not cut an entity', markMatches('R&D <b>', 'amp'), 'R&amp;D &lt;b&gt;');
eq('"&" is found', markMatches('R&D', '&'), 'R' + M('&amp;') + 'D');
eq('markup in the text stays text', markMatches('<img src=x>', 'img'), '&lt;' + M('img') + ' src=x&gt;');
eq('case and special characters', markMatches('A.B a.b axb', 'a.b'), M('A.B') + ' ' + M('a.b') + ' axb');
eq('no query', markMatches('a<b', ''), 'a&lt;b');
eq('pages with matches', findInPages({ 2: 'x Foo foo', 1: 'foo', 3: 'bar' }, 'foo').map((r) => [r.page, r.count]), [[1, 1], [2, 2]]);

console.log('\n== R2-50: links in a help chapter ==');
const { helpLink, docsHref } = load('help/helpLink.js');
eq('chapter with an anchor', helpLink('views/table.md#freeze'), { path: 'views/table.md', anchor: 'freeze' });
eq('anchor alone', helpLink('#freeze'), { path: '', anchor: 'freeze' });
eq('website', helpLink('https://a.pl/x'), { url: 'https://a.pl/x' });
for (const bad of ['../../x.md', '/etc/x.md', 'a/../x.md', '//evil.pl/x.md', 'https:evil.md', 'javascript:x.md', 'a\\x.md']) eq('refused: ' + bad, helpLink(bad), null);
eq('documentation address', docsHref('https://d.pl/a', 'x y"'), 'https://d.pl/a#x%20y%22');
eq('documentation address refused', docsHref('javascript:alert(1)', 'a'), '');

console.log('\n== R2-51: the result window ==');
const { normalizeActionDialog } = load('utils/actionResult.js');
eq('lines and tables that are not lists', normalizeActionDialog({ title: 'T', lines: 'x', tables: { a: 1 }, link: { url: 'javascript:1' } }), { title: 'T', lines: [], tables: [], link: null });
const once = normalizeActionDialog({ title: 'T', lines: ['a'], tables: [{ title: 'X', columns: ['c'], rows: [['1']] }], link: { url: 'https://a.pl', label: 'Go' } });
eq('checking twice changes nothing', normalizeActionDialog(once), once);
eq('the window checks the event itself', /normalizeActionDialog\(e\.detail\)/.test(read('components/ActionResultDialog.jsx')), true);

console.log('\n== R2-52: record text is bounded ==');
const m = read('components/FieldDisplay.jsx').match(/export const stripMarkdown = s => String\(s\)[\s\S]*?\.trim\(\);/);
const strip = new Function('return ' + m[0].replace('export const stripMarkdown = ', '').replace(/;$/, ''))();
eq('a link keeps its label', strip('see [the offer](https://a.pl/x) ![pic](b.png)!'), 'see the offer !');
for (const s of ['[', '![', '[a](']) {
  const t = Date.now(); strip(s.repeat(200000 / s.length)); const ms = Date.now() - t;
  eq(`200 000 characters of "${s}" under 3 s (${ms} ms)`, ms < 3000, true);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
