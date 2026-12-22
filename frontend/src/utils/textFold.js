// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/textFold.js
// Diacritic-folding text match: the ONE answer to "does this typed fragment
// appear in that label", shared by every type-a-few-letters-and-find-it control.
//
// T1248 lifted `fold` + `matches` out of components/SearchableSelect.jsx (T1192),
// where they were private, because the Users panel needed exactly the same
// question answered. A second copy is how two screens end up disagreeing about
// whether "sliwinska" finds "Śliwińska".
//
// The hole the move closes: NFD splits a letter into base + COMBINING mark, so
// 'ś' -> 's' falls out for free -- but a letter whose diacritic is a STROKE
// THROUGH the glyph has no combining form and survives every normalisation
// form there is. 'ł' is the one that matters on a Polish tenant (the backend
// hit the same trap and documents it in router_ai_article._norm: "l-stroke
// survives NFKD"), and it has company across the alphabets this platform is
// translated into. Ligatures are folded the way a reader types them: someone
// looking for "Straße" types "strasse".
const FOLD_MAP = {
  'ł': 'l', 'đ': 'd', 'ð': 'd', 'ø': 'o', 'ħ': 'h', 'ŧ': 't',
  'ı': 'i', 'ß': 'ss', 'æ': 'ae', 'œ': 'oe',
};
const FOLD_RE = new RegExp('[' + Object.keys(FOLD_MAP).join('') + ']', 'g');

// The whole-string pipeline, applied to ONE character at a time below.
const foldSlow = (s) => s
  .replace(FOLD_RE, (c) => FOLD_MAP[c])
  .normalize('NFD')
  .replace(/\p{Diacritic}/gu, '');

// T2421: same answer, ~3x cheaper on long text. Every step of foldSlow acts per
// code point (a map lookup, a canonical decomposition, a mark removal), so it can
// be run on the non-ASCII code points alone and memoised per character: ASCII --
// most of any text -- is never touched again, and a Polish letter is decomposed
// once per session instead of once per occurrence. It matters for the link
// picker, whose index can carry megabytes of text (northwind table 875: mail history,
// ~16 MB); folding that whole was the bulk of a ~160 ms keystroke there.
// No `u` flag, on purpose: in Chromium a unicode-mode scan of 15 MB costs more
// than the folding it saves (measured 498 vs 312 ms). A surrogate PAIR is still
// matched as one unit by the first alternative, so an astral character (which
// may decompose, e.g. U+2F800) reaches foldChar whole.
const NON_ASCII_ALL = /[\ud800-\udbff][\udc00-\udfff]|[^\x00-\x7f]/g;
const CHAR_MEMO = new Map();
const foldChar = (c) => {
  let r = CHAR_MEMO.get(c);
  if (r === undefined) { r = foldSlow(c); if (CHAR_MEMO.size < 20000) CHAR_MEMO.set(c, r); }
  return r;
};

/** Lowercase, stroke letters mapped, combining marks dropped.
 *  Input is coerced with String(): the contract is a STRING label. */
export const fold = (s) => {
  return String(s ?? '').toLowerCase().replace(NON_ASCII_ALL, foldChar);
};

/** Every token must appear somewhere in the haystack, in any order: "proj baza"
 *  finds "Baza projektow" the same way "baza proj" does. Empty query matches
 *  everything, so a cleared search box is not a filter. */
export function matches(haystack, query) {
  const toks = fold(query).split(/\s+/).filter(Boolean);
  if (!toks.length) return true;
  const hay = fold(haystack);
  return toks.every((t) => hay.includes(t));
}
