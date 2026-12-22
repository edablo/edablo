#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_open_record_layout.cjs (T1464)
 *
 * A widget may not offer "Open record" unless a record layout is picked.
 *
 * Six widgets did. The click then reached a modal addressed to the DESIGNER --
 * "No record layout selected. Pick one in the widget setup." -- in front of a
 * user with no way into the setup. Nothing failed: the affordance rendered, the
 * click was handled, and the answer was a sentence for somebody else.
 *
 * The audit named four of the six. Matrix and Scanner have the identical shape
 * and were counted here, which is why this guard checks the LIST rather than
 * four file names: the next widget to grow an open-record affordance is the one
 * this is really for.
 *
 * T1579 extends the same contract DOWN A TREE. ListView's Levels mode has a
 * second door: a node at depth > 0 belongs to a DIFFERENT table, so the widget's
 * own `recordLayoutId` cannot serve it and the widget-level `canOpen` is the
 * wrong question there. Until T1579 that door emitted `layoutId: null` and
 * landed on the same designer's modal this guard exists to prevent -- the one
 * case the original rule could not see, because the file passed every check it
 * made. The rule is now one sentence for the whole tree: a card opens only where
 * a layout is picked FOR ITS OWN LEVEL, and where none is, no affordance is
 * offered. Section 2 below checks both halves, in both files.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// Widgets in the SAME state, deliberately not changed here. T1410 settled the
// principle -- "explicit pick > widget asked > table pin", and a widget that asks
// without a layout is told so rather than shown something plausible -- but these
// five are long-standing production widgets on northwind, so applying it to them stops
// "open record" on existing pages where a designer never picked a layout. That is
// a scale decision, not a code one, and it is asked on T1464.
// The list may shrink and must never grow.
// T1464 second half (decyzja opiekuna projektu 2026-09-06): all five joined the contract.
// The list is EMPTY on purpose rather than deleted -- the mechanism that lets a
// widget be knowingly ungated stays, and the next one has to be written down
// here with a reason instead of slipping through unnoticed.
const OPEN = new Set([]);

// Every widget that hands a layoutId to the open-record event needs the gate.
//
// T1654: this asks about a WIDGET, so it reads the widget's DIRECTORY. It used
// to read `<name>/index.jsx` and nothing else, so the population it examined was
// smaller than the sentence above claims -- and smaller SILENTLY, which is the
// bad direction: a widget that falls out is indistinguishable from a widget that
// passed.
//
// Honest about today: NOTHING IS CURRENTLY MISSED. All twelve widgets that hand a
// layoutId to the open-record event keep both that call and their `const canOpen`
// in index.jsx, and all twelve gate correctly. Three of the 27 widget directories
// have no index.jsx at all (CadViewer, RecordDetail, recordWidgets) and were
// skipped whole, but none of them is a subject: recordWidgets' `layoutId:` is
// `layout?.…`, not `recordLayoutId`. I first wrote the opposite here, on the
// strength of a looser grep, and the reverse control below refuted it.
//
// So this is DEFENSIVE, and its value is measured rather than asserted. Move a
// widget's openRecord call into a sibling module -- which is what the function
// size ratchet pushes every growing widget to do -- and break its gate:
//     gate reading index.jsx only : rc=0, SILENTLY GREEN (widget left the population)
//     gate reading the directory  : rc=1, names the widget
// The mutation was asserted to have actually landed in both places before the
// verdicts were read; a mutation that did not happen reads exactly like a gate
// that did not notice.
//
// Nothing about the RULE changed -- same regexes, same OPEN escape hatch. Only
// the population is now the one the assertion always claimed. That distinction
// matters: a gate that starts catching MORE because somebody tightened it while
// migrating gets a baseline within the week.
const dir = path.join(SRC, 'widgets');
const widgetSrc = (name) => {                 // every .js/.jsx under the widget, joined
  const root = path.join(dir, name);
  const out = [];
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const full = path.join(d, e.name);
      if (e.isDirectory()) walk(full);
      else if (/\.(js|jsx)$/.test(e.name)) out.push(fs.readFileSync(full, 'utf8'));
    }
  };
  walk(root);
  return out.join(String.fromCharCode(10));
};
const offenders = [];
for (const name of fs.readdirSync(dir)) {
  if (!fs.statSync(path.join(dir, name)).isDirectory()) continue;
  const src = widgetSrc(name);
  if (!/layoutId:\s*(config\.)?recordLayoutId/.test(src)) continue;   // does not open records with a layout
  const decl = (src.match(/const canOpen[\s\S]{0,220}?;/) || [''])[0];
  if (/recordLayoutId/.test(decl)) continue;
  if (OPEN.has(name)) continue;
  offenders.push(name);
}
// Checked from the other side too: an entry that got its gate must leave the list.
for (const name of OPEN) {
  if (!fs.existsSync(path.join(dir, name))) continue;
  const decl = (widgetSrc(name).match(/const canOpen[\s\S]{0,220}?;/) || [''])[0];
  ok('"' + name + '" is still genuinely ungated (drop it from OPEN once it is not)',
     !/recordLayoutId/.test(decl), name + ' now gates on the layout -- remove it from OPEN');
}
ok('every widget that opens a record by layout gates its affordance on one',
   offenders.length === 0,
   offenders.join(', ') + ' -- canOpen does not require recordLayoutId, so the click lands on a modal meant for the designer');

// And the designer has to be told, or hiding the affordance hides the mistake too.
const panel = fs.readFileSync(path.join(SRC, 'components/WidgetConfigPanel.jsx'), 'utf8');
ok('the designer gets a rail issue when the switch is on with no layout',
   /OPEN_RECORD_WIDGETS/.test(panel) && /recordLayoutId/.test(panel),
   'no local setup issue -- a designer would see the switch on and nothing happening');

const refs = fs.readFileSync(path.join(SRC, 'utils/setupIssueRefs.js'), 'utf8');
ok('an issue may carry its own sentence', /i\.text/.test(refs) || /\.text\)/.test(refs),
   'chapterIssueText cannot express anything but a broken reference');

// ── 2. the same rule, one level down: ListView's Levels tree (T1579) ────────
{
  const lv   = fs.readFileSync(path.join(SRC, 'widgets/ListView/index.jsx'), 'utf8');
  const tree = fs.readFileSync(path.join(SRC, 'widgets/ListView/LevelsTree.jsx'), 'utf8');

  // The defect itself, in the shape it had: an open-record event announced with
  // no layout at all. Nothing else in this widget may emit one either.
  ok('ListView never opens a record with layoutId: null',
     !/layoutId:\s*null/.test(lv),
     'a deep node opens with no layout again -- that reaches RecordHostStack as declared-but-unresolved and shows the designer\'s modal to a user');

  // Where the deep layout comes from. `levelLayoutOf` is the single answer, and
  // it must be consulted rather than reimplemented: a second reading of
  // chain[depth-1] here would be the twin that drifts.
  const deep = (lv.match(/const openRecordAt[\s\S]{0,900}?\n  \}, \[/) || [''])[0];
  ok('the deep path resolves its layout through levelLayoutOf',
     /levelLayoutOf\(/.test(deep), deep.slice(0, 200));
  // The claim, not one spelling of it: the deep emit must sit behind a layoutId
  // condition. An early return and a guarded call say the same thing; an
  // UNGUARDED emit is the defect, and that is what this rejects.
  ok('and refuses to open when that level has no layout',
     /if\s*\(!layoutId\)\s*return/.test(deep) || /if\s*\(layoutId\)\s*emitOpenRecord/.test(deep),
     'the deep emit is not guarded by layoutId -- a level with no layout would fire an event with none');

  // The affordance half. A tree draws several tables at once, so one boolean for
  // the whole tree is the wrong shape: it either promises a click a deeper level
  // cannot honour or refuses one the root could.
  // The affordance half. A tree draws several tables at once, so ONE boolean for
  // the whole tree is the wrong shape: it either promises a click a deeper level
  // cannot honour or refuses one the root could. The question is answered inside
  // the tree, which already holds both inputs (the node's depth and the chain);
  // the owner supplies only the ROOT's answer, whose layout is the widget's own.
  ok('ListView hands the tree only the ROOT answer', /rootCanOpen=\{/.test(lv),
     'LevelsTree gets no rootCanOpen -- depth 0 would ignore this widget\'s own gate');
  ok('the tree decides PER NODE, from the chain it already has',
     /const opens = !!onOpenRecord && \(depth === 0 \? rootCanOpen/.test(tree) && /levelLayoutOf\(chain, depth\)/.test(tree),
     'the node still keys its click off one tree-wide value, which is the same answer at every depth');
  ok('a card that does not open is not a <button> either',
     /as=\{opens \? 'button' : 'div'\}/.test(tree),
     'the tag is still hard-coded -- a non-opening card keeps the affordance of one');
  // T1633: the FLAT list of the same widget, which had the rule's own defect --
  // the ACTION was gated (`if (!canOpen) return`) and the AFFORDANCE was not, so
  // the card promised a click and swallowed it. A guard that only looks for
  // `const canOpen ... recordLayoutId` reads that file as compliant, which is
  // exactly how this survived T1464; the affordance needs naming separately.
  const flat = (lv.match(/const clickable = [^;]+;/) || [''])[0];
  ok('the flat list gates its AFFORDANCE on canOpen too, not just its action',
     /canOpen/.test(flat), flat || 'no `const clickable` in ListView');
  ok('and master-detail selection stays OUTSIDE that gate (it needs no layout)',
     /^const clickable = !!onRecordSelect \|\|/.test(flat.trim()),
     flat + ' -- gating onRecordSelect would take the click away from the one client-tenant page that uses it');
  ok('a flat card that does not open is not a <button> either',
     /as=\{clickable \? 'button' : 'div'\}/.test(lv),
     'the flat card tag is still hard-coded');

  for (const bit of ['onClick={opens ?', "(opens ? 'cursor-pointer '"]) {
    ok('the node\'s ' + (bit.startsWith('onClick') ? 'click' : 'cursor') + ' follows `opens`',
       tree.includes(bit), bit);
  }
}

// ── 3. the same rule, seven more renderers (T1808) ───────────────────────────
//
// Section 1 asks whether the ACTION is gated. Every widget below passed it and
// was still broken, because the AFFORDANCE asked a different question: the card
// rendered as a <button> with a pointer on `allowEnlarge` / `allowOpenRecord`
// alone, and the click was then swallowed by the `!canOpen` guard. Nothing
// failed, nothing was logged; a user cannot tell that from "not loaded yet".
// T1633 named this for ListView's flat list; these four never got the fix.
//
// The check is deliberately literal: it forbids the exact idioms the defect was
// written in, rather than reasoning about expressions. A cleverer rule would
// have to understand indirection -- Calendar hands the already-gated value down
// through `chipCtx` under its old name, so `CalendarChip.jsx` still reads
// `allowOpenRecord` and is CORRECT. A regex smart enough to flag that is a
// regex that cries wolf; one this literal cannot, and it still catches the
// copy-paste that would bring the shape back.
{
  // The population is NOT "every widget": it is every widget whose ACTION is
  // gated, i.e. one that both derives `canOpen` from the layout and refuses on
  // it. That is what makes an ungated affordance a LIE -- the click is offered
  // and then dropped. Miniatures was left out of this population until the maintainer
  // decided (2026-09-26, T1808) that it joins the T1464 contract; it now gates
  // like Kanban and Gallery and is a subject like them.
  const widgets = fs.readdirSync(dir).filter(n => fs.statSync(path.join(dir, n)).isDirectory())
    .filter(n => { const src = widgetSrc(n);
                   return /const canOpen[\s\S]{0,220}?recordLayoutId/.test(src) && /if \(!canOpen\) return/.test(src); });
  const BROKEN = [
    ["onClick={allowEnlarge ?",            'the click is offered without asking for a layout'],
    ["className={(allowEnlarge ?",         'the pointer and hover are offered without asking for a layout'],
    ["allowOpen={allowOpenRecord !== false}", 'the chip is offered without asking for a layout'],
    ["canOpen={allowOpenRecord}",          'the panel is told the wrong question -- allowOpenRecord is not the gate'],
    // Scheduler and Matrix (T1808, 2026-09-26): the action and role=button were
    // gated, but with drag editing off the block/card still got a pointer (and in
    // Matrix a hover border) whether or not a layout was picked.
    ["(allowDragEdit ? 'cursor-grab ' : 'cursor-pointer ')", 'the pointer is offered without asking for a layout'],
  ];
  for (const [idiom, why] of BROKEN) {
    const hit = widgets.filter(n => widgetSrc(n).includes(idiom));
    ok('no widget offers "open" as `' + idiom + '`', hit.length === 0, hit.join(', ') + ' -- ' + why);
  }

  // And the positive side, per file: the gate has to be NAMED and REACHED. A
  // widget can satisfy the four rules above by deleting the affordance instead
  // of gating it, which would be a different bug with the same green run.
  const must = [
    ['Kanban/index.jsx',   [/clickable = !!allowEnlarge && canOpen[;,]/, /as=\{clickable \? 'button' : 'div'\}/, /onClick=\{clickable \?/]],
    ['Gallery/index.jsx',  [/clickable = !!allowEnlarge && canOpen[;,]/, /as=\{clickable \? 'button' : 'div'\}/, /onClick=\{clickable \?/]],
    ['Timeline/index.jsx', [/canOpen=\{canOpen\}/]],
    ['Miniatures/index.jsx', [/clickable = !!allowEnlarge && canOpen[;,]/, /as=\{clickable \? 'button' : 'div'\}/, /onClick=\{clickable \?/]],
    ['Scheduler/index.jsx', [/allowDragEdit \? 'cursor-grab ' : canOpen \? 'cursor-pointer ' : 'cursor-default '/]],
    ['Matrix/index.jsx',   [/allowDragEdit \? 'cursor-grab ' : canOpen \? 'cursor-pointer ' : 'cursor-default '/,
                            /\(allowDragEdit \|\| canOpen\) \? 'hover:border-accent\/60' : ''/]],
    ['Calendar/index.jsx', [/clickable = allowOpenRecord !== false && canOpen[;,]/, /allowOpenRecord: clickable/, /allowOpen=\{clickable\}/, /\{clickable && \(/]],
  ];
  for (const [rel, pats] of must) {
    const src = fs.readFileSync(path.join(dir, rel), 'utf8');
    for (const re of pats) {
      ok(rel + ' reaches its gate: ' + re.source.slice(0, 48),
         re.test(src), 'missing -- the affordance is no longer tied to the layout gate');
    }
  }
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
