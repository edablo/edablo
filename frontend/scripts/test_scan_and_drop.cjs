#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_scan_and_drop.cjs (T1569)
 *
 * The two pieces of an INSTRUMENT that change data and had no test: the Scanner's
 * lookup + append, and the Matrix's two-axis drop. Both were expressions inside a
 * component until this ticket; both are now modules, and this pulls the REAL
 * functions out of source the way test_timer_model.cjs does, so a rewrite that
 * keeps the name and loses a rule fails here instead of on somebody's shelf.
 *
 * The ticket REFUSED the cheaper option -- asserting on the shape of the source,
 * the way test_beta_widgets.cjs does -- and `appendValue` is why: a shape
 * assertion passes whenever the coercion is PRESENT, including when it is wrong,
 * which is the only case worth catching.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const NL = String.fromCharCode(10);

const load = (rel, names, args = [], vals = []) => {
  let src = fs.readFileSync(path.join(SRC, rel), 'utf8')
    .replace(/^import[^;]+;$/gm, '')            // the imports arrive as parameters
    .replace(/export function/g, 'function');
  return new Function(...args, src + NL + 'return {' + names.join(',') + '};')(...vals);
};

// ── Scanner ─────────────────────────────────────────────────────────────────
// toWhereString / andWhereStrings are handed in as RECORDERS: what this module
// owns is the condition it builds and the fact that the developer's filter is
// still ANDed onto it. The two helpers have their own life elsewhere.
const seen = {};
const scan = load('widgets/Scanner/scanMatch.js', ['scanWhere', 'appendValue', 'codeFitsField'],
  ['toWhereString', 'andWhereStrings'],
  [ (tree) => { seen.tree = tree; return 'WHERE(scan)'; },
    (parts) => { seen.parts = parts; return parts.filter(Boolean).join(' AND '); } ]);

{
  const field = { id: 42, uidt: 'SingleLineText', title: 'Barcode' };
  const where = scan.scanWhere(field, 'ABC-1', 'dev>1');
  ok('the scan builds ONE equality condition on the code field',
     seen.tree && seen.tree.conditions.length === 1 &&
     seen.tree.conditions[0].field === 42 &&
     seen.tree.conditions[0].operator === 'equal' &&
     seen.tree.conditions[0].value === 'ABC-1', JSON.stringify(seen.tree));
  ok('...carrying the field TYPE, which the where-builder needs to quote correctly',
     seen.tree.conditions[0].fieldUidt === 'SingleLineText', seen.tree.conditions[0].fieldUidt);
  ok("...and the developer's own filter is still ANDed on, not replaced",
     where.includes('dev>1') && where.includes('WHERE(scan)'), where);
  ok('a scan with no developer filter drops the empty half rather than ANDing it',
     scan.scanWhere(field, 'X', null) === 'WHERE(scan)', scan.scanWhere(field, 'X', null));
}

// The append. Pinning behaviour, and pinning the CONSEQUENCE with it.
{
  const text = { uidt: 'SingleLineText' };
  ok('a text code field stores the code exactly as scanned',
     scan.appendValue(text, '007') === '007', scan.appendValue(text, '007'));
  ok('...including one that is all digits, which is the common barcode',
     scan.appendValue(text, '0123456789') === '0123456789');
  for (const uidt of ['Number', 'Decimal']) {
    ok(`a ${uidt} code field is coerced, because the column cannot hold a string`,
       scan.appendValue({ uidt }, '42') === 42, scan.appendValue({ uidt }, '42'));
    // ⚠ The sharp edge, asserted so that it is a DECISION and not a discovery:
    // "007" becomes 7, so the row created by the append will not be found by the
    // next scan of the same label. The line is right; the data model is what is
    // wrong when a barcode lives in a numeric column.
    ok(`⚠ ${uidt}: a leading-zero code is stored as a DIFFERENT value (007 -> 7)`,
       scan.appendValue({ uidt }, '007') === 7, scan.appendValue({ uidt }, '007'));
  }
}

// T2308: a text code against a NUMBER code field is named, not queried. Tester MA #52
// had "Price" as the code field; the QR held text and the scan "matched" 8 of 9 rows.
{
  const price = { uidt: 'Number', title: 'Price' };
  ok('T2308: a text code does not fit a Number code field', scan.codeFitsField(price, 'SKU-123') === false);
  ok('T2308: ...nor a URL from a QR code', scan.codeFitsField(price, 'https://shop.example/p/7') === false);
  ok('T2308: a number fits it, comma decimal included', scan.codeFitsField(price, '12.99') && scan.codeFitsField(price, '12,99') && scan.codeFitsField(price, ' 7 '));
  ok('T2308: Decimal behaves like Number', scan.codeFitsField({ uidt: 'Decimal' }, 'abc') === false);
  ok('T2308: any code fits a text code field', scan.codeFitsField({ uidt: 'SingleLineText' }, 'https://x/y?z=1') === true);
  ok('T2308: no code field = nothing to refuse here (setup issue is shown elsewhere)', scan.codeFitsField(null, 'x') === true);
}

// ── Matrix ──────────────────────────────────────────────────────────────────
const { dropPayload } = load('widgets/Matrix/dropPayload.js', ['dropPayload']);
const NONE = '__none__';
const rowF = { title: 'Owner' }, colF = { title: 'Stage' };
const card = { id: 7, rowKey: '3', colKey: 'todo', raw: { Owner: [{ id: 3 }], Stage: 'todo' } };

{
  const same = dropPayload({ card, cellKey: '3|todo', rowF, colF, rowIsLink: true, tableId: 1, none: NONE });
  ok('a drop into the SAME cell writes nothing at all', same.moved === false &&
     Object.keys(same.payload).length === 0 && same.items.length === 0, JSON.stringify(same));
}
{
  const one = dropPayload({ card, cellKey: '3|doing', rowF, colF, rowIsLink: true, tableId: 1, none: NONE });
  ok('a move along ONE axis writes only that axis',
     one.moved && Object.keys(one.payload).join() === 'Stage' && one.payload.Stage === 'doing',
     JSON.stringify(one.payload));
  ok('...and records exactly one undo item, with the old value from the ROW',
     one.items.length === 1 && one.items[0].ft === 'Stage' && one.items[0].oldVal === 'todo',
     JSON.stringify(one.items));
}
{
  const both = dropPayload({ card, cellKey: '9|doing', rowF, colF, rowIsLink: true, tableId: 1, none: NONE });
  ok('a two-axis drop writes BOTH fields in one payload',
     both.moved && both.payload.Owner && both.payload.Stage === 'doing', JSON.stringify(both.payload));
  ok('...the link axis is written as an ARRAY OF IDS, numbers not strings',
     Array.isArray(both.payload.Owner) && both.payload.Owner.length === 1 &&
     both.payload.Owner[0] === 9, JSON.stringify(both.payload.Owner));
  ok('...and its undo item carries the old ids, not the old objects',
     both.items[0].ft === 'Owner' && Array.isArray(both.items[0].oldVal) &&
     both.items[0].oldVal[0] === 3, JSON.stringify(both.items[0].oldVal));
  ok('...two axes, two undo items', both.items.length === 2, both.items.length);
}
{
  const off = dropPayload({ card, cellKey: NONE + '|' + NONE, rowF, colF, rowIsLink: true, tableId: 1, none: NONE });
  ok('dropping into the unassigned lane CLEARS both axes',
     Array.isArray(off.payload.Owner) && off.payload.Owner.length === 0 &&
     off.payload.Stage === null, JSON.stringify(off.payload));
  const plain = dropPayload({ card: { ...card, rowKey: 'a' }, cellKey: NONE + '|doing',
                              rowF, colF, rowIsLink: false, tableId: 1, none: NONE });
  ok('...and on a NON-link row axis the cleared value is null, not an empty array',
     plain.payload.Owner === null, JSON.stringify(plain.payload));
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
