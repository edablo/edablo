#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_richtext_view_edit_parity.cjs
 * Guard for "a rich-text value must not move when you click into it" — T1222.
 * Run: node frontend/scripts/test_richtext_view_edit_parity.cjs   (plain node, no framework)
 *
 * Read mode (.rte-view, FieldDisplay) and write mode (.rte-edit, RichTextEditor)
 * are the same surface in two states. Before T1222 their geometry lived in two
 * places -- this stylesheet and a <style> block inside RichTextEditor.jsx -- kept
 * in step by hand and by a comment. They drifted on one rule (`li` margin), which
 * a person sees as the list jumping 6.3px the moment the field is clicked.
 *
 * So this asserts the SHAPE that makes drift impossible, not a pixel value:
 *   - every geometry rule names BOTH selectors in one declaration (adding a rule
 *     for one state only is the exact mistake being prevented);
 *   - the editor injects no <style> of its own, and no bare [contenteditable]
 *     selector survives anywhere (that one leaked onto InlineMdInput and
 *     RichTextSourceEditor whenever an editor happened to be mounted);
 *   - the editor element actually carries the .rte-edit class, or the shared
 *     block would apply to nothing.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
const ok = (cond, msg) => { if (cond) pass++; else { fail++; console.error('FAIL: ' + msg); } };

const css = fs.readFileSync(path.join(SRC, 'components/RichTextCell.css'), 'utf8');
const jsx = fs.readFileSync(path.join(SRC, 'components/RichTextEditor.jsx'), 'utf8');

// Strip comments so prose about the rules is never mistaken for a rule.
const cssBody = css.replace(/\/\*[\s\S]*?\*\//g, '');

// Every declaration whose selector list mentions one of the two states.
const decls = [...cssBody.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(m => ({ sel: m[1].replace(/\s+/g, ' ').trim(), body: m[2].trim() }))
  .filter(d => /\.rte-(view|edit)\b/.test(d.sel));
ok(decls.length >= 8, 'expected the shared rich-text block to still be here (found ' + decls.length + ' declarations)');

// The pairing rule. Two exemptions, both genuinely one-sided:
//   :empty::before  -- a placeholder exists only while editing;
//   .rt-content     -- the table-cell/preview surface, a different surface entirely.
for (const d of decls) {
  if (/:empty::before/.test(d.sel)) {
    ok(/\.rte-edit\b/.test(d.sel) && !/\.rte-view\b/.test(d.sel),
       'the placeholder rule belongs to the editor alone: ' + d.sel);
    continue;
  }
  const parts = d.sel.split(',').map(s => s.trim()).filter(Boolean);
  const view = parts.filter(s => /\.rte-view\b/.test(s)).map(s => s.replace(/\.rte-view\b/, '').trim()).sort();
  const edit = parts.filter(s => /\.rte-edit\b/.test(s)).map(s => s.replace(/\.rte-edit\b/, '').trim()).sort();
  ok(view.length > 0 && edit.length > 0 && JSON.stringify(view) === JSON.stringify(edit),
     'rich-text geometry must name BOTH states in one declaration, so read and write cannot drift: `'
     + d.sel + '` covers view=' + JSON.stringify(view) + ' edit=' + JSON.stringify(edit));
}

// The editor must not grow a second home for these rules.
ok(!/<style>/.test(jsx),
   'RichTextEditor.jsx injects a <style> block again -- geometry belongs in RichTextCell.css, shared with .rte-view');
ok(/className=\{'rte-edit'/.test(jsx),
   'the editable element must carry .rte-edit, or the shared block styles nothing');

// A bare [contenteditable] selector styles every OTHER contenteditable on the page.
for (const rel of ['components/RichTextCell.css', 'components/RichTextEditor.jsx']) {
  const txt = fs.readFileSync(path.join(SRC, rel), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const bare = [...txt.matchAll(/(^|[\s,{>])\[contenteditable\]/g)];
  ok(bare.length === 0,
     rel + ' uses an unscoped [contenteditable] selector (' + bare.length + 'x) -- it leaks onto InlineMdInput '
     + 'and RichTextSourceEditor for as long as any editor is mounted; scope it to .rte-edit');
}

console.log((fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
