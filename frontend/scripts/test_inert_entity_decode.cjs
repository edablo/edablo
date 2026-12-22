// SPDX-License-Identifier: AGPL-3.0-or-later
// T2299 (GlitchTip #342): decoding entity-encoded cell text must not parse stored
// user data inside the page's own document -- a raw `<img onerror=...>` next to the
// encoded part was compiled as an inline handler (blocked only by the CSP).
// Static pin: one decoder, parsing into an inert document, and the cell editor
// uses it instead of its own innerHTML copy. The behaviour itself needs a browser.
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const src = f => fs.readFileSync(path.join(__dirname, '..', 'src', 'components', f), 'utf8');
const rich = src('RichTextCell.jsx');
const cell = src(path.join('table', 'EditableCell.jsx'));

const fn = rich.match(/export function decodeHtmlEntities\(str\) \{[\s\S]*?\n\}/);
assert(fn, 'RichTextCell exports decodeHtmlEntities');
assert(fn[0].includes("document.implementation.createHTMLDocument('')"), 'decoder parses in an inert document');
assert(!/document\.createElement/.test(rich), 'no element of the live document in RichTextCell');
assert(/decodeHtmlEntities\(_editVal\)/.test(cell), 'EditableCell decodes through the shared helper');
assert(!/\.innerHTML\s*=/.test(cell), 'EditableCell assigns no innerHTML');
console.log('PASS test_inert_entity_decode (5 assertions)');
