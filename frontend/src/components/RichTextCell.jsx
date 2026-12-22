// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RichTextCell.jsx
// Full markdown rendering via marked (CommonMark + GFM) + DOMPurify sanitizer.
import { useMemo } from 'react';
import { marked } from 'marked';
import DOMPurify from 'dompurify';
import { safeStyle } from '../utils/safeCss';
import './RichTextCell.css';

marked.use({ gfm: true, breaks: true });

function _isHtml(str) {
  return /<[a-z][\s\S]*>/i.test(str);
}

// Decode HTML entities (&lt; → <, &gt; → >, &amp; → &) using a temporary DOM element.
// T2299: the element lives in an INERT document (no browsing context). The value is
// stored user data and may carry real tags next to the encoded ones; innerHTML on
// an element of the page's own document -- detached or not -- compiles
// `<img onerror=...>` and fetches the image (only the CSP stopped it). Here nothing
// runs and nothing loads, and the parsing is the same.
export function decodeHtmlEntities(str) {
  try {
    const el = document.implementation.createHTMLDocument('').createElement('div');
    el.innerHTML = str;
    return el.textContent ?? str;
  } catch { return str; }
}

const _DP = {
  ALLOWED_TAGS: ['h1','h2','h3','h4','h5','h6','p','br','ul','ol','li',
                 'strong','b','em','i','u','s','del','a','code','pre',
                 'blockquote','table','thead','tbody','tr','th','td',
                 'hr','span','div','input'],
  // data-mention: T36 comment @mentions (<span data-mention="login">@Name</span>)
  // — a plain data attribute, needed so the mention marker survives sanitize.
  ALLOWED_ATTR: ['href','target','rel','style','class','type','checked','readonly','data-mention'],
};

// T2477: own DOMPurify instance, so the hook below touches rich text only (SvgIcon and
// inlineMd sanitise with the shared one and have their own narrow lists). The value is
// written by any user who may edit the field or comment, and everybody else sees it:
//   style  -> only what safeStyle keeps: text cannot leave its place and cover the panel;
//   class  -> only the mention chip: the app's own utility classes (`fixed inset-0`) would
//             do the same as style;
//   input  -> only a checklist's checkbox, and disabled: no field that takes typed text.
const _purify = DOMPurify(window);
const MENTION_CLASS = 'edablo-mention';
_purify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'INPUT') {
    if ((node.getAttribute('type') || '').toLowerCase() !== 'checkbox') { node.remove(); return; }
    node.setAttribute('disabled', '');
  }
  if (node.hasAttribute?.('style')) {
    const css = safeStyle(node.getAttribute('style'));
    if (css) node.setAttribute('style', css); else node.removeAttribute('style');
  }
  if (node.hasAttribute?.('class')) {
    if (node.classList.contains(MENTION_CLASS)) node.setAttribute('class', MENTION_CLASS);
    else node.removeAttribute('class');
  }
  // Audit 2026-07-17 S-12: links that open a new tab get an explicit noopener/noreferrer
  // (defense-in-depth; modern browsers already imply noopener for target=_blank).
  if (node.tagName === 'A' && node.getAttribute('target')) {
    node.setAttribute('rel', 'noopener noreferrer');
  }
});

// T2194: a grid mounts and re-renders the same long-text cells over and over
// (every scroll step of a windowed table), and marked + DOMPurify per value cost
// 0.77 s in 3 s of scrolling a 7 700-row table. The output depends only on the
// text, the mode and the fixed allow-list above, so the last few hundred answers
// are kept. Bounded: oldest entry out first.
const _HTML_CACHE = new Map();
const _HTML_CACHE_MAX = 600;

export function mdToHtml(md, mode = 'auto') {
  if (!md) return '';
  const key = mode + '\u0000' + String(md);
  const hit = _HTML_CACHE.get(key);
  if (hit !== undefined) return hit;
  const html = _mdToHtmlUncached(md, mode);
  if (key.length > 20000) return html;   // a whole document is not a cell value; do not pin it
  if (_HTML_CACHE.size >= _HTML_CACHE_MAX) _HTML_CACHE.delete(_HTML_CACHE.keys().next().value);
  _HTML_CACHE.set(key, html);
  return html;
}

function _mdToHtmlUncached(md, mode) {
  let s = String(md);
  // T159: an explicit per-field render mode overrides the auto heuristic.
  //   'markdown' -> always parse as Markdown (marked); markdown syntax always honored.
  //   'html'     -> always treat the value as HTML (decode entity-encoded HTML first);
  //                 markdown syntax like **x** is shown literally.
  //   'auto' (default) -> legacy detection: HTML when it looks like HTML, else Markdown.
  // Every path still goes through DOMPurify (_DP allow-list) -- no raw-HTML escape hatch.
  if (mode === 'markdown') {
    const raw = marked.parse(s);
    return _purify.sanitize(typeof raw === 'string' ? raw : String(s), _DP);
  }
  if (mode === 'html') {
    // T159 fix: hand-authored HTML can arrive as a WYSIWYG HYBRID -- real wrapper
    // tags around an entity-encoded document (contentEditable escaped a pasted
    // source and wrapped each line in <div>), sometimes double-encoded. The old
    // decode only ran when the whole string had NO real tags, so the hybrid
    // sanitized as-is and the encoded source rendered as literal text. In explicit
    // html mode the user declared "this value IS HTML": decode encoded DOCUMENT
    // markup (up to 3 passes for double/triple encoding) before sanitizing.
    // Trigger only on encoded document-level tags (!doctype/html/head/body) so
    // prose ABOUT html (a lone &lt;div&gt; in a sentence) is left alone.
    // decodeHtmlEntities goes through textContent, which also strips the real
    // wrapper tags -- exactly what the hybrid needs. DOMPurify still runs last.
    for (let i = 0; i < 3 && /&(?:amp;)*lt;\s*\/?(?:!doctype|html|head|body)\b/i.test(s); i++) {
      const dec = decodeHtmlEntities(s);
      if (!dec || dec === s) break;
      s = dec;
    }
    if (!_isHtml(s) && /&lt;[a-z]/i.test(s)) {
      const decoded = decodeHtmlEntities(s);
      if (_isHtml(decoded)) s = decoded;
    }
    return _purify.sanitize(s, _DP);
  }
  // Detect entity-encoded HTML (e.g. from Baserow native rich text editor):
  // stored as &lt;h1 style=...&gt; instead of <h1 style=...>
  if (!_isHtml(s) && /&lt;[a-z]/i.test(s)) {
    const decoded = decodeHtmlEntities(s);
    if (_isHtml(decoded)) s = decoded;
  }
  const raw = _isHtml(s) ? s : marked.parse(s);
  if (typeof raw !== 'string') return _purify.sanitize(String(s), _DP);
  return _purify.sanitize(raw, _DP);
}

// T2313: HTML from the clipboard (or a drop) -- e.g. a fragment of a supplier's
// product page. Left to the browser's default paste, the markup lands in the LIVE
// contentEditable, so every <img> is fetched from the third-party host; the CSP
// (img-src) blocks it, the user sees broken images while editing, and the raw
// <img> is then stored and silently dropped on display (img is not in _DP).
// Here the fragment is parsed in an INERT document (nothing loads, see
// decodeHtmlEntities), each http(s) image becomes a plain link the user can open,
// any other image (data:, blob:, relative) is removed, and the result goes
// through the same mdToHtml/_DP allow-list as display -- so what is pasted is
// exactly what will be stored and shown.
export const EXTERNAL_IMAGE_LABEL = 'External image — open';
export function sanitizePastedHtml(html) {
  if (!html) return '';
  let body;
  try {
    const doc = document.implementation.createHTMLDocument('');
    doc.body.innerHTML = String(html);
    body = doc.body;
  } catch { return mdToHtml(String(html), 'html'); }
  body.querySelectorAll('img').forEach((img) => {
    const src = (img.getAttribute('src') || '').trim();
    if (/^https?:\/\//i.test(src)) {
      const a = body.ownerDocument.createElement('a');
      a.setAttribute('href', src);
      a.setAttribute('target', '_blank');
      a.textContent = EXTERNAL_IMAGE_LABEL;
      img.replaceWith(a);
    } else {
      img.remove();
    }
  });
  return mdToHtml(body.innerHTML, 'html');
}

// Compact cell display — formatted HTML clipped to row height
// (uses height+overflow:hidden — webkit-line-clamp fails with block-level elements like ul/ol/h1)
// T980: NO size class here. The grid speaks one size (TableGrid's `text-xs` on the
// <table>) and every other cell type just inherits it; a `text-sm` literal in this
// file made every long-text/rich-text column render 14 px against its 12 px
// neighbours. Per T971 the ladder is semantic — sm = content/dialogs, xs = the
// app's default voice — so a data cell's size belongs to the surface, not here.
export default function RichTextCell({ value, maxHeight = 52, mode = "auto" }) {
  const rawVal = value && typeof value === 'object' && 'value' in value ? value.value : value;
  const html = rawVal ? mdToHtml(String(rawVal), mode) : '';
  // T2320: ONE {__html} object per html string. React 19 compares this prop by
  // identity, so a fresh object on every render (hover, the cell cursor on
  // mousedown) re-wrote innerHTML and replaced the <a> between mousedown and
  // mouseup -- the browser then delivers no click at all and the link is dead.
  const inner = useMemo(() => ({ __html: html }), [html]);
  if (!rawVal) return null;
  // T2320: the wrapper stays pointer-events:none (a click on the text belongs to
  // the cell: edit / open record), but links inside it re-enable pointer events
  // (.rt-cell a in RichTextCell.css) so EditableCell can see a click on <a>.
  return (
    <div
      className="rt-content rt-cell"
      style={{
        height: (Math.max(1, Math.floor(maxHeight / 22)) * 22) + 'px',
        overflow: 'hidden',
        lineHeight: '22px',
        wordBreak: 'break-word',
        width: '100%',
        pointerEvents: 'none',
      }}
      dangerouslySetInnerHTML={inner}
    />
  );
}

// Full expanded view for drawers / modals
// T980: ONE className. The two attributes this used to carry meant JSX kept the
// last, so `rt-content` was never applied (markdown lists/headings/tables/code
// rendered unstyled) and the caller's className was silently dropped. Default
// stays text-sm — a dialog surface IS content per T971 — but a caller that names
// its own size must actually win, and merely appending both classes would NOT do
// that: with two size utilities present the winner is CSS source order (Tailwind
// emits the scale in config order), not attribute order. So the default is only
// added when the caller named no size at all.
export function RichTextPreview({ value, className = '', mode = 'auto' }) {
  const rawVal = value && typeof value === 'object' && 'value' in value ? value.value : value;
  if (!rawVal) return null;
  const sized = /(?:^|\s)text-(?:2xs|xs|sm|base|lg|xl|\[)/.test(className);
  const html = mdToHtml(String(rawVal), mode);
  return (
    <div
      className={'rt-content ' + (sized ? '' : 'text-sm ') + className}
      style={{ lineHeight: '1.6', wordBreak: 'break-word' }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
