#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_field_link_seam.cjs (T1592)
 *
 * FieldWidget stood at EXACTLY 900 lines against a 900-line cap, which is why it
 * was the one file in T1447's scope that never got `useTranslation`: i18n costs
 * two lines and the file had one. The gate was right; the answer was to make
 * room. T1592 made it by moving the link half's HOOKS into useFieldLink.
 *
 * WHAT THIS GUARDS is not the line count -- check_file_size owns that -- but the
 * property the move could have quietly destroyed, and which the file used to
 * defend with three separate comment blocks apologising for where the code sat:
 *
 *   THESE HOOKS MUST RUN ON EVERY RENDER, BEFORE THE EARLY RETURNS.
 *
 * A field can flip to restricted or not-found between renders. If the hook call
 * sits after the `return null` that handles that, React sees a different number
 * of hooks on the next render and throws #310 -- taking down the whole record
 * layout, not just this field. It is the kind of thing a later tidy-up
 * ("why is this computed so far from where it is used?") undoes in one move,
 * with the reason nowhere near the code being moved. It is near it now, and this
 * file makes the position enforceable rather than merely explained.
 *
 * The seam is also checked for closure: the hook's parameter list was computed as
 * the block's free-variable set (frontend/scripts/lib/freeVars.cjs), because a
 * forgotten parameter here does not crash -- it quietly makes a link picker
 * unfilterable or a card list empty.
 */
'use strict';
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const { freeNames } = require('./lib/freeVars.cjs');
const R = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;

const widget = read('widgets/recordWidgets/FieldWidget.jsx');
const hook   = read('widgets/recordWidgets/useFieldLink.js');

// ── 1. the seam is closed ───────────────────────────────────────────────────
{
  const free = freeNames(hook);
  ok('useFieldLink reads nothing it is not given', free.length === 0,
     'free names: ' + free.join(', '));
}

// ── 2. the hook is called, once, and BEFORE the first early return ──────────
{
  const calls = [...widget.matchAll(/useFieldLink\s*\(/g)];
  ok('FieldWidget calls useFieldLink exactly once', calls.length === 1, calls.length + ' call site(s)');
  // FROM THE AST, not from indentation. My first version looked for `\n  return`
  // at the component's own indent -- and every early exit in this file sits
  // INSIDE an `if`, at four spaces, so the only thing it ever found was the
  // final return at the bottom. The assertion passed, and the mutation that
  // moved the hook below a real early return passed with it: a check that cannot
  // fail is not a check. The exits are read as statements now.
  const espree = require('espree');
  const ast = espree.parse(widget, { ecmaVersion: 2022, sourceType: 'module', ecmaFeatures: { jsx: true } });
  let fn = null;
  (function find(n) {
    if (!n || typeof n.type !== 'string' || fn) return;
    if (n.type === 'FunctionDeclaration' && n.id && n.id.name === 'FieldWidget') { fn = n; return; }
    for (const k of Object.keys(n)) { const v = n[k];
      if (Array.isArray(v)) v.forEach(find); else if (v && typeof v.type === 'string') find(v); }
  })(ast);
  ok('FieldWidget parses and was found', !!fn, 'the component is no longer a named function declaration');
  const body = fn ? fn.body.body : [];
  // An early exit = a `return` reached from the component body itself: directly,
  // or through an `if` that sits in that body. A `return` inside a callback is
  // not one, which is why the file is full of `return () => ro.disconnect()`.
  let firstExit = Infinity;
  for (const st of body) {
    if (st.type === 'ReturnStatement') { firstExit = Math.min(firstExit, st.start); break; }
    if (st.type === 'IfStatement') {
      const scan = (node) => { if (!node) return;
        if (node.type === 'ReturnStatement') firstExit = Math.min(firstExit, node.start);
        if (node.type === 'BlockStatement') node.body.forEach(scan);
        if (node.type === 'IfStatement') { scan(node.consequent); scan(node.alternate); } };
      scan(st.consequent); scan(st.alternate);
      if (firstExit < Infinity) break;
    }
  }
  ok('FieldWidget has an early return to be in front of', firstExit < Infinity,
     'no early exit found in the component body -- this check lost its subject');
  if (calls.length && firstExit < Infinity) {
    ok('...and useFieldLink is called before it (React #310)',
       calls[0].index < firstExit,
       'the hook call moved below an early return: a field flipping to restricted ' +
       'will change the hook count and take down the record layout');
  }
}

// ── 3. the hooks really are hooks ───────────────────────────────────────────
{
  const n = (hook.match(/\buse(Memo|Callback|Effect|State|Ref|LinkedMiniatures)\s*\(/g) || []).length;
  ok('useFieldLink actually contains hooks (otherwise rule 2 guards nothing)', n >= 3, n + ' hook call(s)');
  ok('none of them is conditional inside the hook',
     !/if\s*\([^)]*\)\s*(?:return[^;]*;\s*)?const\s+\w+\s*=\s*use[A-Z]/.test(hook),
     'a hook behind a condition moves the problem instead of solving it');
}

// ── 4. what the split was FOR: the file can carry its i18n ──────────────────
{
  ok('FieldWidget now speaks the worker\'s language (T1447, landed here by T1592)',
     /useTranslation\(/.test(widget) && /t\('recordField\./.test(widget),
     'the translation hook or the recordField keys are gone -- the reason for the split');
  const raw = ["'Field not found'", "'No field selected'", "'Link records'",
               '"Required"', '"AI computed"', '"Copy to clipboard"', "'Field label'"];
  const back = raw.filter(r => widget.includes(r));
  ok('...and none of the seven strings is hard-coded again', back.length === 0, back.join(', '));
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
