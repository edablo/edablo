// SPDX-License-Identifier: AGPL-3.0-or-later
// T2477: stored rich text (long text, comments) and an assistant's answer cannot draw a
// screen over the panel. The CSS filter runs here for real; the allow-lists are pinned as
// text (DOMPurify needs a browser: backend/scripts/smoke/verify_t2477_rich_text.cjs).
// Run: node frontend/scripts/test_rich_text_allow_list.cjs
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const src = (f) => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8');

const safeStyle = new Function(src('utils/safeCss.js').replace(/export function/g, 'function') + '\nreturn safeStyle;')();

// taken out of the flow, over the neighbours, or loading something -> gone
for (const bad of [
  'position:fixed', 'POSITION : absolute', 'inset:0', 'top:0', 'z-index:99999', 'transform:scale(50)', 'float:left',
  'height:100vh', 'opacity:0', 'box-shadow:0 0 0 9999px #fff', 'outline:9999px solid #fff', 'content:"x"',
  'width:100vw', 'min-width:100dvw', 'margin-top:-500px', 'margin:0 -20px', 'margin:-.5em', 'padding:calc(1px*9999)',
  'margin-top:calc(0px - 500px)', 'background:url(https://e.test/x)', 'background-color:URL("//e.test")',
  'background:image-set("a" 1x)', 'color:var(--x)', 'color:expression(alert(1))', 'list-style:url(x)',
  'posi\\74 ion:fixed', 'position/**/:fixed', 'color:red/**/', 'color:red}body{display:none', 'font-family:"a',
  '--x:1', 'cursor:wait', 'pointer-events:auto', 'animation:x 1s',
]) assert.strictEqual(safeStyle(bad), '', 'dropped: ' + bad);
assert.strictEqual(safeStyle('color:red;position:fixed;inset:0;font-weight:700'), 'color: red; font-weight: 700');
assert.strictEqual(safeStyle(null), '');
// the mix in which a quoted `;` hides a declaration from a naive split: nothing unsafe comes out
assert(!/position/.test(safeStyle('font-family:"a;position:fixed;b"')));

// what imported mail and documents are made of -> kept as written
for (const ok of [
  'color: #1f2937', 'color: rgb(31, 41, 55)', 'background: rgba(0,0,0,.05)', 'font-size: 13px', 'line-height: 1.5',
  'padding: 8px 12px', 'margin: 0 auto', 'border: 1px solid #e5e7eb', 'border-radius: 6px', 'overflow: hidden',
  'font-family: "Segoe UI", -apple-system, sans-serif', 'font: 12px/1.4 Arial', 'width: 100%', 'display: flex',
  'text-align: center', 'white-space: pre-wrap', 'color: red !important', 'vertical-align: top',
]) assert.strictEqual(safeStyle(ok), ok, 'kept: ' + ok);

const rich = src('components/RichTextCell.jsx');
assert(/const _purify = DOMPurify\(window\);/.test(rich) && !/DOMPurify\.(?:sanitize|addHook)\(/.test(rich),
  'rich text has its own sanitiser; its hook does not touch the others');
const hook = (rich.match(/_purify\.addHook\('afterSanitizeAttributes'[\s\S]*?\n\}\);/) || [''])[0];
assert(/'checkbox'\) \{ node\.remove\(\)/.test(hook) && /setAttribute\('disabled'/.test(hook), 'input = a disabled checkbox');
assert(/safeStyle\(node\.getAttribute\('style'\)\)/.test(hook), 'style goes through safeStyle');
assert(/removeAttribute\('class'\)/.test(hook), 'class: only the mention chip');
const css = src('components/RichTextCell.css');
assert(/:where\(\.rt-content\)\s*\{ overflow: clip;/.test(css) && /\.rte-view, \.rte-edit\s*\{ overflow: clip;/.test(css),
  'text paints in its own box');

const help = src('help/helpMarkdown.js');
const answer = (help.match(/const _ANSWER_DP = \{[\s\S]*?\n\};/) || [''])[0];
assert(answer && !/'(?:img|src|id|class|style)'/.test(answer), 'an answer has no <img>, id, class or style');
assert(/mdToHtml = \(s\) => _render\(s, _ANSWER_DP\)/.test(help), 'the narrow list is the default');
const users = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const f = path.join(d, e.name);
    if (e.isDirectory()) walk(f);
    else if (/\.jsx?$/.test(e.name) && /\bmanualToHtml\b/.test(fs.readFileSync(f, 'utf8'))) users.push(e.name);
  }
})(path.join(__dirname, '..', 'src'));
assert.deepStrictEqual(users.sort(), ['HelpArticleModal.jsx', 'helpMarkdown.js'], 'only the manual uses the wide list');
console.log('PASS test_rich_text_allow_list');
