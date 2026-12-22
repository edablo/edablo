#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_card_longtext_single_line.cjs -- T1926.
 *
 * A fixed-height card (MiniatureCard, 64px, content centred, overflow hidden)
 * asks every value for ONE line by passing wrap=false. The LongText branch of
 * FieldValue ignored that and rendered block HTML, so a line break in the value
 * became a second line and pushed the card's first line -- the record's number --
 * out of view (the maintainer 2026-10-19, "Powiazane zamowienia wychodzace").
 *
 * Guarded here: (1) wrap=false LongText takes its own single-line branch BEFORE
 * the block-HTML one; (2) that branch really yields one line for multi-line and
 * markdown input; (3) wrap=true (Kanban/Gallery, record detail) keeps the
 * formatted block render; (4) MiniatureCard still passes wrap=false for its
 * fixed-height layouts.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const fd = fs.readFileSync(path.join(SRC, 'components/FieldDisplay.jsx'), 'utf8');
const card = fs.readFileSync(path.join(SRC, 'components/MiniatureCard.jsx'), 'utf8');

console.log('== the branch exists and comes first ==');
const iSingle = fd.indexOf("if (uidt === 'LongText' && !wrap)");
const iBlock = fd.indexOf("if (uidt === 'LongText') return (");
ok('wrap=false LongText has its own branch', iSingle > 0, 'missing');
ok('...placed BEFORE the block-HTML branch', iSingle > 0 && iBlock > iSingle, `${iSingle} vs ${iBlock}`);
const single = fd.slice(iSingle, iBlock);
ok('...renders an inline span, not dangerouslySetInnerHTML', /<span/.test(single) && !/dangerouslySetInnerHTML/.test(single));
ok('...without a whitespace override that would beat the caller\'s nowrap', !/whitespace-pre/.test(single));
ok('the block branch still renders formatted HTML for wrap=true', /mdToHtml\(String\(value\), field\?\.render_mode\)/.test(fd.slice(iBlock, iBlock + 400)));
ok('MiniatureCard still asks for one line in fixed-height layouts', /const singleLine = photoSide !== 'top';/.test(card) && (card.match(/wrap=\{!singleLine\}/g) || []).length >= 3);

console.log('\n== behaviour of the real single-line text ==');
const m = fd.match(/export const stripMarkdown = s => String\(s\)[\s\S]*?\.trim\(\);/);
ok('stripMarkdown found in the source', !!m, 'not found');
const stripMarkdown = new Function('return ' + m[0].replace('export const stripMarkdown = ', '').replace(/;$/, ''))();
const expr = single.match(/\{(stripMarkdown\([^}]*)\}/);
ok('the branch text expression found', !!expr, single.slice(0, 200));
const show = v => new Function('stripMarkdown', 'value', 'return ' + expr[1])(stripMarkdown, v);
const cases = [
  ['Złącza pneumatyczne:\nMC2-TMF 1 szt. (GZ)', 'Złącza pneumatyczne: MC2-TMF 1 szt. (GZ)'],
  ['**Bold** line\n\n- item one\n- item two', 'Bold line item one item two'],
  ['<p>html <b>mode</b></p><p>second</p>', 'html mode second'],
  ['plain', 'plain'],
];
for (const [inp, want] of cases) {
  const got = show(inp);
  ok(`${JSON.stringify(inp)} -> one line`, got === want && !/\n/.test(got), JSON.stringify(got));
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
