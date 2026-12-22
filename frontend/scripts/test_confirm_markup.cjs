#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_confirm_markup.cjs -- T1927: a button's confirm message keeps paragraphs,
// renders at normal weight, and supports **bold** + a **headline** first line.
// Parser asserted on data; the component rendered to static markup to prove the
// DOM shape (headline, normal paragraph, <strong>, HTML stays text).
'use strict';
const path = require('path');
const fs = require('fs');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const parse = requireExport(path.join(SRC, 'utils', 'confirmMarkup.js'), 'parseConfirmMessage');
const ConfirmMessage = requireExport(path.join(SRC, 'components', 'ConfirmMessage.jsx'), 'default', { inject: { React } });

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

// --- parser ---
let p = parse('**Tytuł?**\nZwykły akapit.\n\n**Ważne** reszta');
ok(p.title === 'Tytuł?', 'first **line** becomes the headline', p);
ok(p.paragraphs.length === 2, 'blank line splits paragraphs', p.paragraphs);
ok(p.paragraphs[0].length === 1 && !p.paragraphs[0][0].bold && p.paragraphs[0][0].text === 'Zwykły akapit.', 'plain paragraph is one normal run', p.paragraphs[0]);
ok(p.paragraphs[1][0].bold && p.paragraphs[1][0].text === 'Ważne' && p.paragraphs[1][1].text === ' reszta', 'inline **bold** run', p.paragraphs[1]);
p = parse('Linia 1\nLinia 2');
ok(p.title === null && p.paragraphs.length === 1 && p.paragraphs[0][0].text === 'Linia 1\nLinia 2', 'single newline stays inside the paragraph', p);
p = parse('**a** i **b** w środku');
ok(p.title === null && p.paragraphs[0].filter(r => r.bold).length === 2, 'a first line with TWO bold runs is not a headline', p);
p = parse('3 ** 4 = 81');
ok(p.paragraphs[0].length === 1 && p.paragraphs[0][0].text === '3 ** 4 = 81', 'an unpaired ** is left as typed', p);
p = parse('a\r\n\r\nb');
ok(p.paragraphs.length === 2, 'CRLF blank line splits too', p);
ok(parse('').paragraphs.length === 0 && parse(null).title === null, 'empty/null -> nothing');
p = parse('**Only a title**');
ok(p.title === 'Only a title' && p.paragraphs.length === 0, 'title-only message');

// --- render ---
const html = (m) => renderToStaticMarkup(React.createElement(ConfirmMessage, { message: m, fallback: 'Are you sure?' }));
let h = html('**Tytuł?**\nZwykły akapit.\n\n**Ważne** reszta');
ok(/data-confirm-title="1"[^>]*>Tytuł\?</.test(h), 'headline element with "Tytuł?"', h);
ok(/<p [^>]*font-weight:400[^>]*>[\s\S]*Zwykły akapit\./.test(h), 'paragraph at normal weight', h);
ok(/<strong[^>]*>Ważne<\/strong>/.test(h), '<strong>Ważne</strong>', h);
ok(!h.includes('**'), 'no raw ** in the DOM', h);
ok(/white-space:pre-line/.test(h), 'paragraphs keep single newlines (pre-line)', h);
h = html('<b>x</b> & <img src=x onerror=alert(1)>');
ok(!/<b>|<img/.test(h) && h.includes('&lt;b&gt;x&lt;/b&gt;'), 'HTML in the message is rendered as text', h);
h = html('Aktualizuj strukturę projektu?');
ok(!/data-confirm-title/.test(h) && /font-weight:400/.test(h) && h.includes('Aktualizuj strukturę projektu?'), 'plain message: one normal paragraph, no global bold', h);
h = html('');
ok(/data-confirm-title="1"[^>]*>Are you sure\?</.test(h), 'empty message falls back to the bold "Are you sure?"', h);

// --- wiring ---
// T1963: the dialog moved out of ActionButton into its own file (shared with AI fill Recompute).
const ab = fs.readFileSync(path.join(SRC, 'components', 'ConfirmDialog.jsx'), 'utf8');
ok(/import ConfirmDialog from '\.\/ConfirmDialog'/.test(fs.readFileSync(path.join(SRC, 'components', 'ActionButton.jsx'), 'utf8')), 'ActionButton uses the shared ConfirmDialog');
ok(/<ConfirmMessage message=\{message\}/.test(ab) && !/dangerouslySetInnerHTML/.test(ab), 'ConfirmDialog renders ConfirmMessage, no innerHTML');
ok(/maxWidth: 'min\(520px/.test(ab) && /overflowY: 'auto'/.test(ab), 'dialog up to 520px, body scrolls');
const bt = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'ButtonsTab.jsx'), 'utf8');
ok(/hint="New line = new paragraph · \*\*text\*\* = bold/.test(bt), 'designer textarea carries the markup hint');

console.log('test_confirm_markup: ' + pass + ' passed, ' + fails.length + ' failed');
for (const f of fails) console.log('  FAIL: ' + f);
process.exit(fails.length ? 1 : 0);
