#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_rte_theme_ink.cjs -- T1955 (the maintainer 2026-10-21): rich text ALWAYS follows
// the theme. Inline colours carried by imported HTML (the northwind email history:
// wrapper color:#222, header boxes background:#f3f4f6) are overridden at display
// time in BOTH modes, for every rich-text surface; the stored HTML is untouched.
'use strict';
const path = require('path');
const fs = require('fs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

const css = fs.readFileSync(path.join(SRC, 'components', 'RichTextCell.css'), 'utf8');
const rule = (attr, decl) => new RegExp(
  '\\.rte-view \\[style\\*="' + attr + '"\\], \\.rte-edit \\[style\\*="' + attr + '"\\], \\.rt-content \\[style\\*="' + attr + '"\\] \\{ ' + decl.replace(/[()-]/g, (m) => '\\' + m) + ' !important; \\}');
ok(rule('color', 'color: inherit').test(css), 'imported ink -> the theme ink, on read view, editor and grid cell');
ok(rule('background', 'background: var(--surface-2)').test(css), 'imported backgrounds -> the theme surface (blocks still read as blocks)');
ok(rule('border', 'border-color: var(--line)').test(css), 'imported border colours -> the theme line');
ok(!/html\.dark/.test(css) && !/html:not\(\.dark\)/.test(css), 'no mode-specific branch: one rule, both themes');
ok(!/rte-paper/.test(css), 'the dark-only light "paper" (first T1955 attempt) is gone');

for (const f of ['FieldDisplay.jsx', 'RichTextCell.jsx', 'RichTextEditor.jsx']) {
  const src = fs.readFileSync(path.join(SRC, 'components', f), 'utf8');
  ok(!/paperCls|hasOwnInk/.test(src), f + ': no per-content class -- display-only CSS, the stored HTML is not rewritten');
}
const fd = fs.readFileSync(path.join(SRC, 'components', 'FieldDisplay.jsx'), 'utf8');
ok(/if \(uidt === 'LongText'\) return \(\n    <div className=\{`\$\{textCls\} text-fg-2 rte-view`\}/.test(fd), 'record view keeps its plain rte-view container (T1926 anchors intact)');

console.log('test_rte_theme_ink: ' + pass + ' passed, ' + fails.length + ' failed');
for (const f of fails) console.log('  FAIL: ' + f);
process.exit(fails.length ? 1 : 0);
