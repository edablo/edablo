// SPDX-License-Identifier: AGPL-3.0-or-later
// T2313 (GlitchTip #353/#354): HTML pasted into the rich-text editor (a supplier's
// product page) used to go through the browser's default paste, so its <img> tags
// were inserted into the LIVE editor, fetched from the third-party host and
// blocked by the CSP (img-src), then stored and silently dropped on display.
// Static pin: one helper parses the fragment in an inert document, turns http(s)
// images into links, drops the rest, ends in the display allow-list; the editor
// routes BOTH rich paste and HTML drop through it. Behaviour needs a browser
// (headless probe in the ticket).
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const src = f => fs.readFileSync(path.join(__dirname, '..', 'src', 'components', f), 'utf8');
const rich = src('RichTextCell.jsx');
const ed = src('RichTextEditor.jsx');

const fn = rich.match(/export function sanitizePastedHtml\(html\) \{[\s\S]*?\n\}/);
assert(fn, 'RichTextCell exports sanitizePastedHtml');
const body = fn[0];
assert(body.includes("document.implementation.createHTMLDocument('')"), 'paste parses in an inert document');
assert(!/document\.createElement/.test(rich), 'no element of the live document in RichTextCell');
assert(/querySelectorAll\('img'\)/.test(body), 'every <img> is visited');
assert(/\^https\?:/.test(body) && /createElement\('a'\)/.test(body), 'http(s) image becomes a link');
assert(/img\.remove\(\)/.test(body), 'any other image is removed');
assert(/return mdToHtml\(body\.innerHTML, 'html'\)/.test(body), 'result ends in the display allow-list');
assert(!/'img'/.test((rich.match(/const _DP = \{[\s\S]*?\};/) || [''])[0]), 'img stays off the display allow-list');

const paste = ed.match(/const handlePaste = useCallback\(\(e\) => \{[\s\S]*?\n {2}\}, \[/);
assert(paste, 'RichTextEditor has handlePaste');
assert(/if \(html\) \{\s*e\.preventDefault\(\);\s*document\.execCommand\('insertHTML', false, sanitizePastedHtml\(html\)\)/.test(paste[0]),
  'rich clipboard is sanitised, not left to the browser default');
const drop = ed.match(/const handleDrop = useCallback\(\(e\) => \{[\s\S]*?\n {2}\}, \[/);
assert(drop && /sanitizePastedHtml\(html\)/.test(drop[0]) && /e\.preventDefault\(\)/.test(drop[0]), 'HTML drop goes the same way');
assert(/onPaste=\{handlePaste\}/.test(ed) && /onDrop=\{handleDrop\}/.test(ed), 'both handlers are wired');
console.log('PASS test_paste_external_images (12 assertions)');
