// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/confirmMarkup.js -- T1927: the tiny markup a button's confirm message
// may carry, parsed into plain data (never HTML).
//
// the maintainer, 2026-10-19 (northwind invoice card, "Zsumuj z duplikatem"): the confirm text
// rendered as ONE bold run -- line breaks collapsed, nothing could be stressed.
// The designer writes the message in a plain textarea, so the rules have to be
// ones you can type there:
//   * a NEW LINE is kept; a BLANK line starts a new paragraph;
//   * **text** is bold -- the only inline mark. Anything else, including real
//     HTML like <b>x</b>, stays literal text: the output is React text nodes,
//     never innerHTML, so there is nothing to inject;
//   * a FIRST line that is entirely **...** becomes the dialog's headline.
// An unpaired `**` is left as typed, so a stray asterisk never swallows the rest
// of the message.
//
// Shape: { title: string|null, paragraphs: Array<Array<{ text, bold }>> }.
// A run's text may still contain single '\n' -- the renderer keeps them with
// white-space: pre-line.

const BOLD = /\*\*([\s\S]+?)\*\*/g;
const TITLE = /^\*\*([^*][\s\S]*?)\*\*$/;

/** Split one paragraph into bold / plain runs. Empty runs are dropped. */
export function parseInline(text) {
  const runs = [];
  let last = 0;
  for (const m of text.matchAll(BOLD)) {
    if (m.index > last) runs.push({ text: text.slice(last, m.index), bold: false });
    runs.push({ text: m[1], bold: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) runs.push({ text: text.slice(last), bold: false });
  return runs;
}

export function parseConfirmMessage(message) {
  const src = String(message ?? '').replace(/\r\n?/g, '\n').trim();
  if (!src) return { title: null, paragraphs: [] };
  let title = null;
  let body = src;
  const nl = src.indexOf('\n');
  const first = (nl === -1 ? src : src.slice(0, nl)).trim();
  const t = TITLE.exec(first);
  if (t && !t[1].includes('**')) {
    title = t[1].trim();
    body = nl === -1 ? '' : src.slice(nl + 1).trim();
  }
  const paragraphs = body
    ? body.split(/\n[ \t]*\n+/).map(p => p.trim()).filter(Boolean).map(parseInline)
    : [];
  return { title, paragraphs };
}
