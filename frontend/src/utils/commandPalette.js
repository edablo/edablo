// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/commandPalette.js
// T1535 S1 -- what the Ctrl+K palette OFFERS, as pure functions.
//
// Deliberately DEPENDENCY-FREE (no React, no imports, no browser globals) so
// frontend/scripts/test_command_palette.cjs can extract the source and run it
// headless -- the same trick levelsChain.js and tableHelpers use. The palette's
// hard parts are all decidable without a DOM: what matches, in what order, which
// groups survive, and where the arrow keys go next.
//
// WHAT IS NOT HERE, on purpose:
//   * fetching. The page list is the ROLE-FILTERED menu the server already
//     returns (/api/config/menu drops every section and subsection the caller
//     may not see), so the palette inherits that gate instead of re-deriving it.
//     Nothing here may add an entry the menu did not carry.
//   * storage. The recent list is read and written by the component through
//     utils/storage; this module only decides what a list BECOMES after a visit.
//   * actions ("New record in X"). That section needs a widget the caller may
//     add in -- the permission is per WIDGET, not per table, and a write with no
//     widget context is refused outright (T1269). It is T1535 S2 and it needs a
//     server sweep; guessing it client-side would be the promise this ticket
//     explicitly forbids.

export const RECENT_KEY = 'edablo_palette_recent';
export const RECENT_MAX = 8;

const isWordChar = (c) => /[a-z0-9]/.test(c);
function norm(v) {
  // NFD splits a letter from its accent so the accent can be dropped -- which
  // covers a c e n o s z z, i.e. seven of the eight Polish diacritics. It does
  // NOT cover l: U+0142 is its own letter with no decomposition, so it survives
  // the strip and "zolw" would miss "zolw" spelled with it. Mapped by hand,
  // because a fold that silently handles seven of eight is the kind of almost
  // that sends someone hunting through the ranking code.
  return String(v == null ? '' : v).toLowerCase().replace(/\u0142/g, 'l')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();
}

// How well `text` answers `q`, or null for "it does not". Three tiers, because
// a palette that ranks "Zlecenia" below "Rozliczenia zlecen" for the query "zle"
// is technically matching and practically useless: a prefix of the whole label
// beats a prefix of a WORD inside it, which beats an appearance anywhere.
// Case- and diacritic-insensitive (see norm); an empty query matches everything
// at the lowest tier, which is what makes the palette useful before typing.
export function matchScore(text, q) {
  const s = norm(text);
  const n = norm(q);
  if (!n) return 0;
  if (!s) return null;
  if (s.startsWith(n)) return 3;
  // \b would not fire between a letter and a Polish diacritic once normalised,
  // so word starts are found by hand rather than by a regex that looks right.
  for (let i = 1; i < s.length; i++)
    if (!isWordChar(s[i - 1]) && s.startsWith(n, i)) return 2;
  return s.includes(n) ? 1 : null;
}
// Menu payload -> page entries. Subsections are the PAGES (a section is a
// grouping and carries no url of its own); the section label rides along as
// context, because two sections may hold a page of the same name and the label
// is the only thing that tells them apart.
export function pageItems(menu) {
  const out = [];
  for (const sec of Array.isArray(menu) ? menu : []) {
    if (!sec || typeof sec !== 'object') continue;
    for (const sub of Array.isArray(sec.subsections) ? sec.subsections : []) {
      if (!sub || !sub.id) continue;
      const url = sub.url || ('/' + sub.id);
      out.push({ key: 'page:' + sub.id, kind: 'page', label: sub.label || String(sub.id),
                 context: sec.label || '', url, icon: sub.icon || '' });
    }
  }
  return out;
}

// Stored recent entries -> palette entries, newest first, dead shapes dropped.
export function recentEntries(list) {
  return (Array.isArray(list) ? list : [])
    .filter((r) => r && typeof r === 'object' && r.url && r.label)
    .map((r) => ({ key: 'recent:' + r.url, kind: 'recent', label: String(r.label),
                   context: String(r.context || ''), url: String(r.url), icon: '' }));
}

// What the recent list BECOMES after visiting `entry`. Newest first, one row per
// url (a revisit MOVES the entry rather than adding a twin -- otherwise the list
// fills with one record opened eight times), capped.
export function pushRecent(list, entry, max = RECENT_MAX) {
  if (!entry || !entry.url || !entry.label) return Array.isArray(list) ? list : [];
  const kept = (Array.isArray(list) ? list : [])
    .filter((r) => r && r.url && String(r.url) !== String(entry.url));
  return [{ url: String(entry.url), label: String(entry.label),
            context: String(entry.context || '') }, ...kept].slice(0, Math.max(1, max));
}

// The palette's groups, in a fixed order, EMPTY ONES DROPPED. Order is not a
// preference: RECENT first only while the query is empty (that is when "take me
// back" is the likely intent), and once the user types, what they typed wins and
// pages come first. Records stay where GlobalSearch already puts them -- this
// module never reorders them, it only says what sits above.
// `compare` is INJECTED, not imported, and that is what keeps this module
// dependency-free enough for the headless gate to eval it. Production passes
// utils/sortingFns.collatorCompare -- the one shared Intl.Collator, because a
// bare comparison files l-with-stroke and o-with-stroke after Z and an
// alphabetical list then looks broken in half of Europe (check_collation).
// The DEFAULT is not a home-made comparison but NO tiebreak at all: equal-score
// items keep the order the menu gave them. An honest "unsorted" beats a wrong
// alphabet, and it means a caller who forgets to inject gets a list that is
// merely unordered rather than one that is confidently ordered wrong.
export function buildSections({ menu = [], recent = [], actions = [], query = '', limit = 6, compare = null } = {}) {
  const q = String(query || '');
  const tie = typeof compare === 'function' ? compare : () => 0;
  const rank = (items) => items
    .map((it, i) => ({ it, i, s: matchScore(it.label + ' ' + (it.context || ''), q) }))
    .filter((x) => x.s !== null)
    // `|| (a.i - b.i)` keeps the sort STABLE under the no-tiebreak default --
    // Array#sort is stable in every engine we ship to, but saying it here means
    // the guarantee does not rest on that.
    .sort((a, b) => (b.s - a.s) || tie(a.it.label, b.it.label) || (a.i - b.i))
    .slice(0, Math.max(0, limit))
    .map((x) => x.it);
  const pages = rank(pageItems(menu));
  // A recent entry is NOT re-ranked when the query is empty: the list is already
  // in the order the user created, and sorting it alphabetically would throw
  // away the only information it carries.
  const recents = q.trim() ? rank(recentEntries(recent)) : recentEntries(recent).slice(0, limit);
  // Actions are ranked like everything else, but they are NEVER shown on an
  // empty query. Two reasons, and the second is the one that matters: a list of
  // every table you may add to is long and says nothing about what you came to
  // do; and an action is a WRITE-shaped offer, so it should answer a request
  // rather than sit there inviting one. Type "zle" and "New record in Zlecenia"
  // is exactly what you meant; type nothing and it is noise with consequences.
  const acts = q.trim() ? rank(actions) : [];
  const out = [];
  if (!q.trim() && recents.length) out.push({ key: 'recent', items: recents });
  if (pages.length) out.push({ key: 'pages', items: pages });
  if (acts.length) out.push({ key: 'actions', items: acts });
  if (q.trim() && recents.length) out.push({ key: 'recent', items: recents });
  return out;
}

// One flat list in RENDER order -- what the arrow keys walk. Sections exist for
// the eye; the keyboard sees a single sequence, which is also what the ARIA
// listbox contract wants (one activedescendant, not one per group).
export function flatten(sections) {
  const out = [];
  for (const sec of Array.isArray(sections) ? sections : [])
    for (const it of (sec.items || [])) out.push({ ...it, section: sec.key });
  return out;
}

// Next active index for an arrow press. WRAPS on purpose: a palette is a short
// cycle, and stopping at the end makes the user look at the keyboard to find out
// why nothing moved. Returns -1 for an empty list (nothing to make active) --
// never 0, which would claim a selection that does not exist.
export function moveActive(count, active, delta) {
  const n = Math.max(0, count | 0);
  if (!n) return -1;
  const cur = Number.isInteger(active) && active >= 0 && active < n ? active : (delta > 0 ? -1 : 0);
  return ((cur + delta) % n + n) % n;
}
