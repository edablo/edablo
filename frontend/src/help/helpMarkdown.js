// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/helpMarkdown.js
// T1884: ONE markdown pipeline and ONE stylesheet for everything Help renders --
// the assistant's answers (HelpPanel) and the KB article (HelpArticleModal).
// Both used to carry their own copy of mdToHtml, and only the panel carried the
// CSS: Tailwind's preflight strips list bullets, heading sizes and paragraph
// spacing, so the article came out as one flat run of text (tester #7).
//
// marked, then DOMPurify. The manual is in-repo and trusted, but it is still markdown
// rendered into innerHTML, and a sanitiser that only runs on untrusted input is a
// sanitiser nobody maintains.
import { marked } from 'marked';
import DOMPurify from 'dompurify';

marked.use({ gfm: true, breaks: true });

// T2413: an explicit allow-list (the defaults let through <svg>, <form>, <style>,
// <math>, ... that Help never needs) and links that leave the panel carry
// rel="noopener noreferrer". Own DOMPurify instance, so the hook below cannot
// touch the other sanitiser call sites (RichTextCell, inlineMd keep theirs).
//
// T2477: TWO lists. The text of an assistant is written by a model that has read records and
// files, so it is somebody else's text: no <img> (its address can carry data out), no id, no
// class (the app's own `fixed inset-0` would cover the panel). That list is the DEFAULT; the
// manual, which is in the repo and has pictures, asks for the wider one by name.
const _purify = DOMPurify(window);
const _ANSWER_DP = {
  ALLOWED_TAGS: ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'br', 'hr', 'ul', 'ol', 'li',
                 'strong', 'b', 'em', 'i', 'del', 's', 'code', 'pre', 'blockquote',
                 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a', 'span', 'div',
                 'input', 'sup', 'sub'],
  ALLOWED_ATTR: ['href', 'title', 'type', 'checked', 'align', 'colspan', 'rowspan', 'start'],
  ALLOW_DATA_ATTR: false,
};
const _MANUAL_DP = {
  ..._ANSWER_DP,
  ALLOWED_TAGS: [..._ANSWER_DP.ALLOWED_TAGS, 'img'],
  ALLOWED_ATTR: [..._ANSWER_DP.ALLOWED_ATTR, 'src', 'alt', 'width', 'height', 'id'],
};
_purify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'INPUT') {   // a checklist's checkbox, never a field to type into
    if ((node.getAttribute('type') || '').toLowerCase() !== 'checkbox') { node.remove(); return; }
    node.setAttribute('disabled', '');
  }
  // `//host` and `/\host` leave the panel too.
  if (node.tagName === 'A' && /^\s*(?:https?:|[\\/]{2})/i.test(node.getAttribute('href') || '')) {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  }
});

function _render(s, list) {
  const raw = marked.parse(s || '');
  return _purify.sanitize(typeof raw === 'string' ? raw : String(s || ''), list);
}

/** Markdown of an assistant's answer, or of anything else not written in this repo. */
export const mdToHtml = (s) => _render(s, _ANSWER_DP);

/** Markdown of the manual: the same, plus pictures and heading ids. */
export const manualToHtml = (s) => _render(s, _MANUAL_DP);

/** The article's own H1 is the title, which the header already shows -- drop it
 *  from the body so the reader does not get the same line twice. */
export function stripLeadingH1(s) {
  return (s || '').replace(/^\s*#\s+[^\n]*\n?/, '');
}

/** GitHub's heading anchor; backend/manual.py `anchor` makes the same one. */
export function headingAnchor(text) {
  return (text || '').trim().toLowerCase().replace(/[^\p{L}\p{N}_\s-]/gu, '').replace(/ /g, '-');
}

/** `.help-md` = compact (chat bubbles), `.help-article` = the long form. */
export const HELP_MD_CSS = `
.help-md p,.help-article p{margin:0 0 6px}
.help-article p{margin-bottom:10px}
.help-md p:last-child,.help-article p:last-child{margin-bottom:0}
.help-md ul,.help-article ul{list-style:disc;padding-left:1.15em;margin:4px 0}
.help-md ol,.help-article ol{list-style:decimal;padding-left:1.3em;margin:4px 0}
.help-article ul,.help-article ol{margin:6px 0 10px}
.help-md li,.help-article li{margin:2px 0}
.help-md strong,.help-article strong{font-weight:600;color:var(--fg)}
.help-md em,.help-article em{font-style:italic}
.help-md code,.help-article code{background:var(--surface-2);padding:1px 4px;border-radius:4px;font-size:.85em}
.help-md blockquote,.help-article blockquote{border-left:3px solid var(--line);padding-left:8px;margin:4px 0;color:var(--fg-muted)}
.help-md h1,.help-md h2,.help-md h3{font-weight:600;margin:6px 0 3px;font-size:1em}
.help-article h1{font-weight:600;font-size:1.15em;margin:4px 0 8px;color:var(--fg)}
.help-article h2{font-weight:600;font-size:1.05em;margin:14px 0 6px;color:var(--fg)}
.help-article h3{font-weight:600;font-size:1em;margin:10px 0 4px;color:var(--fg)}
.help-md table,.help-article table{border-collapse:collapse;margin:6px 0 10px;font-size:.95em}
.help-md table{display:block;max-width:100%;overflow-x:auto}
.help-md th,.help-md td,.help-article th,.help-article td{border:1px solid var(--line);padding:3px 6px;text-align:left}
.help-md a,.help-article a{color:var(--accent);text-decoration:underline}
`;
