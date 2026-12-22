#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1530 S1 -- the code column's arithmetic, asserted without a browser.
 *
 * What this cannot see, said up front: paint, the endpoint itself, and whether
 * the renderer is wired to the config. It sees the batching, which is where the
 * sharp edges are.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(SRC, 'utils', 'codeColumn.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { codeKindOf, buildCodeRequest, indexCodeResponse, CODE_KINDS } = box;

// A Proxy from the loader would make every assertion below pass, including the
// ones meant to fail (T1655).
ok('an imported function returns a plain value, not a proxy that agrees',
   codeKindOf({}) === null, String(codeKindOf({})));

// ── which columns draw a code ───────────────────────────────────────────────
ok('a column asking for qr draws one', codeKindOf({ codeAs: 'qr' }) === 'qr', '');
ok('a column asking for nothing draws nothing', codeKindOf({}) === null, '');
ok('a 1-D symbology is drawn too, since T1530 added the dependency',
   codeKindOf({ codeAs: 'code128' }) === 'code128' && codeKindOf({ codeAs: 'ean13' }) === 'ean13', '');
ok('an UNKNOWN kind draws nothing rather than guessing',
   codeKindOf({ codeAs: 'pdf417' }) === null,
   'silently treating an unknown symbology as qr would print the WRONG symbol under a right-sounding name');
ok('the kind list is explicit and matches what the server accepts',
   Array.isArray(CODE_KINDS) && CODE_KINDS.join(',') === 'qr,code128,ean13', JSON.stringify(CODE_KINDS));
for (const junk of [null, undefined, 'qr', 42]) {
  ok(`junk column config (${JSON.stringify(junk)}) draws nothing`, codeKindOf(junk) === null, '');
}

// ── batching ────────────────────────────────────────────────────────────────
const rows = (...vals) => vals.map((v) => ({ v }));
const read = (r) => r.v;

{
  const req = buildCodeRequest(rows('A1', 'A2', 'A3'), read);
  ok('three distinct values make three items', req.items.length === 3, JSON.stringify(req));
  ok('and the id is the text, so answers pair back without a row index',
     req.items.every((i) => i.id === i.text), JSON.stringify(req.items));
}
{
  // The reason this is deduplicated at all: a warehouse column repeats the same
  // part number down a screen, and the endpoint is capped.
  const req = buildCodeRequest(rows('A1', 'A1', 'A1', 'B2'), read);
  ok('a repeated value is drawn ONCE, not once per row', req.items.length === 2, JSON.stringify(req.items));
}
{
  const req = buildCodeRequest(rows('', '   ', null, undefined, 'X'), read);
  ok('empty values are dropped rather than sent', req.items.length === 1, JSON.stringify(req.items));
  ok('an empty cell is not an error -- nothing is asked for it',
     req.items[0].text === 'X', 'the endpoint would answer an error entry, and a blank cell is not a failure');
}
{
  const req = buildCodeRequest(rows(0, 1), read);
  ok('the number zero is a value, not an absence',
     req.items.length === 2 && req.items.some((i) => i.text === '0'),
     JSON.stringify(req.items) + ' -- a falsy guard here would silently skip every zero');
}
{
  const many = Array.from({ length: 640 }, (_, i) => ({ v: 'P' + i }));
  const req = buildCodeRequest(many, read, 500);
  ok('over the cap it asks for exactly the cap', req.items.length === 500, String(req.items.length));
  ok('and REPORTS the remainder instead of hiding it',
     req.overflow === 140,
     'the server refuses over its cap rather than truncating; the front must not turn that into a silent short request');
}
{
  const req = buildCodeRequest([], read);
  ok('no rows makes no request body', req.items.length === 0 && req.overflow === 0, JSON.stringify(req));
}

// ── folding the answer ──────────────────────────────────────────────────────
{
  const idx = indexCodeResponse({ codes: [
    { id: 'A1', uri: 'data:image/svg+xml,ok' },
    { id: 'B2', error: 'text too long' },
  ] });
  ok('a drawn code is found by its text', idx.get('A1').uri.startsWith('data:'), '');
  ok('a FAILED code keeps its reason',
     idx.get('B2').error === 'text too long',
     'a blank cell would be indistinguishable from an empty value -- the row must say why');
  ok('one bad entry does not spoil the good one', idx.size === 2, String(idx.size));
}
{
  ok('a junk response folds to an empty index rather than throwing',
     indexCodeResponse(null).size === 0 && indexCodeResponse({}).size === 0, '');
  ok('an entry with neither uri nor error is skipped',
     indexCodeResponse({ codes: [{ id: 'X' }] }).size === 0, '');
}

// ── the two sides must agree about which symbologies exist ─────────────────
// The server refuses an unknown `kind` with a 422, so a front that offers one
// the backend does not know produces a column of failures with a puzzling
// message. Read the backend's tuple rather than trusting that both were edited.
{
  const fs4 = require('fs');
  const py = fs4.readFileSync(path.join(__dirname, '..', '..', 'backend', 'code_render.py'), 'utf8');
  const m = py.match(/SYMBOLOGIES\s*=\s*\(([^)]*)\)/);
  ok('the backend still declares SYMBOLOGIES where this test looks', !!m, 'backend/code_render.py');
  if (m) {
    const back = m[1].split(',').map(x => x.trim().replace(/['"]/g, '')).filter(Boolean);
    ok('front and back agree on the symbology list',
       back.join(',') === CODE_KINDS.join(','),
       `backend [${back}] vs front [${CODE_KINDS}]`);
  }
}

// ── where the option can be honoured, and the guard against drift ───────────
{
  const { codeColumnSupported, OWN_RENDERER_EDITOR_TYPES } = box;
  ok('a plain text column can draw a code', codeColumnSupported({ editorType: 'text' }) === true, '');
  for (const et of OWN_RENDERER_EDITOR_TYPES) {
    ok(`an editor type with its own cell (${et}) CANNOT`, codeColumnSupported({ editorType: et }) === false,
       'TableBody paints it with a dedicated component that never reads the column def');
  }
  ok('a Location column cannot either -- it is dispatched by a SCHEMA FLAG, not an editor type',
     codeColumnSupported({ editorType: 'text', schema: { location: true } }) === false,
     'this is the one that was measured inert on screen with no error at all');
  ok('an unknown column is assumed to work rather than silently refused',
     codeColumnSupported({}) === true, 'refusing by default would hide the option everywhere new');

  // The drift guard. The list above must not be written from memory: read the
  // DISPATCHER and compare. A fifth dedicated cell added later turns this red
  // instead of quietly producing another mute option.
  // Source-shape assertion, therefore a proxy -- said plainly.
  const fs2 = require('fs');
  const body = fs2.readFileSync(path.join(SRC, 'components', 'table', 'TableBody.jsx'), 'utf8');
  const dispatched = new Set();
  for (const m of body.matchAll(/editorType === '([A-Za-z]+)'[^\n]*\)\s*\{[\s\S]{0,400}?return <([A-Z][A-Za-z]*Cell)/g)) {
    dispatched.add(m[1]);
  }
  ok('the support list still matches what TableBody actually dispatches',
     [...dispatched].sort().join(',') === [...OWN_RENDERER_EDITOR_TYPES].sort().join(','),
     `TableBody dispatches [${[...dispatched].sort()}], the list says [${[...OWN_RENDERER_EDITOR_TYPES].sort()}]`);
  ok('a Checklist column cannot either, for the same reason (T701)',
     codeColumnSupported({ editorType: 'text', schema: { checklist: true } }) === false
       && /schemaMapRef\.current\[colId\]\?\.checklist \? ChecklistCell/.test(body));
  ok('and Location is still dispatched by its schema flag',
     /schemaMapRef\.current\[colId\]\?\.location/.test(body) && /\?\.location \? LocationCell/.test(body),
     'if that moved to an editor type, the predicate above needs to follow it');
}

// ── the config chapter must CALL the predicate, not restate it ──────────────
// Source-shape assertions, therefore proxies -- said plainly. They exist because
// a hand-copied list is correct on the day it is written and wrong by the next
// renderer, which is the whole reason the predicate was derived in the first place.
{
  const fs3 = require('fs');
  // The chapter lives in its own file since the popover hit its size ratchet.
  // The guard follows it rather than being deleted -- a guard that stops looking
  // is indistinguishable from one that passes.
  const pop = fs3.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'CodeColumnCfg.jsx'), 'utf8');
  const host = fs3.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'ColumnSettingsPopover.jsx'), 'utf8');
  ok('and the popover actually renders that chapter',
     /<CodeColumnCfg/.test(host), 'an extracted chapter nobody mounts is a chapter nobody sees');
  ok('the config chapter calls codeColumnSupported', /codeColumnSupported\(/.test(pop),
     'restating the condition here would be the second truth this ticket exists to avoid');
  ok('and it does not restate the type list', !/checkbox['"]\s*,\s*['"]linkedRecord/.test(pop),
     'the list lives in codeColumn.js and is guarded against drift');
  ok('the option is DISABLED rather than hidden where it cannot work',
     /disabled=\{!can\}/.test(pop),
     'T1123: a setup section the host cannot use is present and greyed WITH A REASON, never absent');
  // T1530: asserted by MEANING, not by spelling. This line used to require the
  // literal `title={can ? '' :`, so hoisting the same string into a `const why`
  // -- which changes nothing a reader sees -- turned it red. That is the anchor
  // fragility src_module.cjs was written about, in a harness. What must hold is
  // that the control carries a title AND that the reason is a sentence, so both
  // are checked, and the sentence is checked for length rather than for wording.
  const reason = pop.match(/'(This column type[^']+)'/);
  ok('and the greyed option carries that reason',
     /\btitle=\{/.test(pop) && !!reason && reason[1].length > 20,
     'a silent grey-out tells the reader nothing');
  ok('the chapter offers every symbology the server can draw',
     /CODE_KINDS\.map\(/.test(pop),
     'Code 128 and EAN-13 shipped in code_render and for two days nothing could ask for them');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
