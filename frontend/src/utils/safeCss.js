// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/safeCss.js
// T2477: which inline CSS stored rich text may bring. DOMPurify does not look inside
// `style`, so `position:fixed;inset:0` in a long-text value covered the whole panel with
// whatever its author wrote -- a fake login form, on the panel's own address.
//
// Kept: what imported mail and pasted documents use to look like themselves (colours, type,
// spacing, borders, table and column widths). Dropped: everything that takes a box out of the
// text flow or over its neighbours (position, inset, z-index, transform, float, height,
// opacity, negative margins, viewport units, ...) and everything that can load something (url()).
//
// The result is REBUILT from the accepted declarations, never an edited copy of the input:
// a declaration this parser reads differently from the browser (a comment, an escape, an odd
// quote) fails the value check and is gone.
const PROPS = new Set([
  'color', 'background', 'background-color',
  'font', 'font-family', 'font-size', 'font-style', 'font-weight', 'font-variant',
  'line-height', 'letter-spacing', 'text-align', 'text-decoration', 'text-decoration-line', 'text-transform',
  'white-space', 'word-break', 'word-wrap', 'overflow-wrap', 'vertical-align',
  'padding', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left',
  'margin', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
  'border', 'border-top', 'border-right', 'border-bottom', 'border-left',
  'border-width', 'border-style', 'border-color', 'border-radius', 'border-collapse', 'border-spacing',
  'width', 'min-width', 'max-width', 'table-layout', 'list-style', 'list-style-type',
  'display', 'gap', 'align-items', 'justify-content', 'flex-direction', 'flex-wrap', 'grid-template-columns',
  'overflow', 'overflow-x', 'box-sizing',
]);

const CHARS = /^[\w\s#%.,()'"/!+\u00a0-\uffff-]{1,300}$/;
const FUNC = /([\w-]*)\(/g;
const COLOR_FUNC = /^(?:rgb|rgba|hsl|hsla)$/i;
const NEGATIVE = /(?:^|[\s,(/])-\s*[.\d]/;
const VIEWPORT = /\d[dsl]?v(?:w|h|i|b|min|max)\b/i;

function valueOk(v) {
  if (!CHARS.test(v) || NEGATIVE.test(v) || VIEWPORT.test(v)) return false;
  if ((v.match(/"/g) || []).length % 2 || (v.match(/'/g) || []).length % 2) return false;
  if ((v.match(/\(/g) || []).length !== (v.match(/\)/g) || []).length) return false;
  for (const m of v.matchAll(FUNC)) if (!COLOR_FUNC.test(m[1])) return false;
  return true;
}

/** The part of an inline `style` that stored rich text may keep; '' when nothing is left. */
export function safeStyle(text) {
  const out = [];
  for (const decl of String(text || '').split(';')) {
    const i = decl.indexOf(':');
    if (i < 1) continue;
    const prop = decl.slice(0, i).trim().toLowerCase();
    const value = decl.slice(i + 1).trim();
    if (PROPS.has(prop) && valueOk(value)) out.push(prop + ': ' + value);
  }
  return out.join('; ');
}
