// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/inlineMd.js
// Inline-only Markdown for SHORT copy (widget / section / field descriptions).
//
// Deliberately NOT the RichTextCell path: `mdToHtml` runs marked's BLOCK lexer
// (`marked.parse`), which wraps its output in <p>. A description already lives
// inside a <p> (WidgetHeader, FieldWidget) or a <span> (SectionHeader), so
// block output nests a paragraph inside a paragraph and breaks the header
// rhythm. `parseInline` emits only the inline subset, which drops straight
// into the tag the caller already had.
//
// STORAGE STAYS MARKDOWN (`**bold**`), never HTML. Descriptions are searched
// (RecordFieldPicker), measured for presence (`sectionHeaderState` in
// crossSectionDrag.jsx) and shown raw in `title=` tooltips; a config value full
// of <strong> tags would quietly break all three. The WYSIWYG editor
// (components/InlineMdInput.jsx) therefore serialises back to markdown on
// every keystroke instead of storing innerHTML like RichTextEditor does.
//
// Own Marked instance on purpose: RichTextCell configures the GLOBAL singleton
// with `breaks:true`, and that flag flipping under us would emit <br> ON TOP OF
// the `whitespace-pre-wrap` the description spans already carry -- every
// newline would render twice. With `breaks:false` a newline stays a literal \n
// in the text node and CSS remains the single mechanism for line breaks.
import { Marked } from 'marked';
import DOMPurify from 'dompurify';

const _md = new Marked({ gfm: true, breaks: false });

// Narrower than RichTextCell's _DP: a description is a caption, not a
// document -- headings, lists, tables and block wrappers cannot appear here.
const _DP_INLINE = {
  ALLOWED_TAGS: ['strong', 'b', 'em', 'i', 'code', 'del', 's', 'a'],
  ALLOWED_ATTR: ['href', 'target', 'rel'],
};

// T1991: a link in a description leaves the panel -- new tab, no opener. T2514: set on
// the NODE, inside the sanitiser. It used to be a text replace of `<a ` in the finished
// HTML, and a browser that leaves `<` unescaped in an attribute (`href="x<a y"`) had its
// attribute cut open by that replace. Own instance: the hook touches descriptions only.
const _purify = DOMPurify(typeof window === 'undefined' ? undefined : window);
_purify.addHook?.('afterSanitizeAttributes', (node) => {
  if (node.tagName !== 'A') return;
  node.setAttribute('target', '_blank');
  node.setAttribute('rel', 'noopener noreferrer');
});

const _BLOCK = new Set(['div', 'p', 'li', 'ul', 'ol', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'tr']);

// Only the characters that can silently turn typed text into formatting on the
// way back in. `_` and `[` are left alone on purpose: CommonMark does not
// emphasise intraword `_` (so `field_name_here` survives), and a lone `[`
// cannot open a link -- escaping them would pollute the stored value and the
// raw-text `title=` tooltips that read it.
const _ESC = /([\\`*~])/g;

// T1317: a field VALUE substituted into a description (composeText) must be
// escaped with the same set the editor uses for typed text, or `R12*06` in a
// drawing number turns into italics on screen. Same rule, one regex.
export function escapeInlineMd(s) {
  return String(s ?? '').replace(_ESC, '\\$1');
}

export function inlineMdToHtml(md) {
  if (!md) return '';
  const raw = _md.parseInline(String(md));
  return _purify.sanitize(typeof raw === 'string' ? raw : String(md), _DP_INLINE);   // the string is final: no edits after this
}

// Emphasis markers must hug the text: `** bold **` is NOT emphasis in
// CommonMark, so any leading/trailing whitespace moves outside the marks.
function _wrap(inner, mark) {
  const m = inner.match(/^(\s*)([\s\S]*?)(\s*)$/);
  if (!m || !m[2]) return inner;
  return m[1] + mark + m[2] + mark + m[3];
}

function _walk(node) {
  let out = '';
  node.childNodes.forEach((child) => {
    if (child.nodeType === 3) { out += (child.nodeValue || '').replace(_ESC, '\\$1'); return; }
    if (child.nodeType !== 1) return;
    const tag = child.tagName.toLowerCase();
    if (tag === 'br') { out += '\n'; return; }
    const inner = _walk(child);
    if (tag === 'strong' || tag === 'b')      out += _wrap(inner, '**');
    else if (tag === 'em' || tag === 'i')     out += _wrap(inner, '*');
    else if (tag === 'code')                  out += _wrap(inner, '`');
    else if (tag === 'del' || tag === 's' || tag === 'strike') out += _wrap(inner, '~~');
    else if (tag === 'a') {
      const href = child.getAttribute('href') || '';
      out += href ? `[${inner}](${href})` : inner;
    } else if (_BLOCK.has(tag)) {
      out += (out && !out.endsWith('\n') ? '\n' : '') + inner;
    } else out += inner;
  });
  return out;
}

// contentEditable -> markdown. Walks the LIVE editor DOM rather than a
// sanitised copy on purpose: DOMPurify keeps text content but strips the
// <div>/<p> wrappers contentEditable uses for line breaks (KEEP_CONTENT), so
// sanitising first would flatten every newline before we could read it. Safe
// because the input is our own editor (paste is forced to plain text) and the
// output is markdown TEXT, never injected as HTML anywhere.
export function htmlToInlineMd(html) {
  if (!html) return '';
  // T2413: DOMParser builds an INERT document -- a detached <div>.innerHTML
  // still fires <img src=x onerror=...> because the image loads even though
  // the node is never attached. The walk only reads childNodes, so a parsed
  // body gives the same markdown.
  const root = new DOMParser().parseFromString(String(html), 'text/html').body;
  return _walk(root)
    .replace(/\u00a0/g, ' ')   // contentEditable pads with &nbsp;
    .replace(/\n{3,}/g, '\n\n')
    .replace(/[ \t]+$/gm, '')
    .trim();
}

// Markdown -> plain text, for surfaces that cannot render HTML: `title=`
// tooltips, search haystacks, export columns. Renders through the same
// allow-list and reads the text back, so `**a**` becomes `a` (not `a` with
// stray asterisks) and an escaped `\*` collapses to `*`.
export function stripInlineMd(md) {
  if (!md) return '';
  return new DOMParser().parseFromString(inlineMdToHtml(md), 'text/html').body.textContent || '';
}
