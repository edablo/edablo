// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timer/timerModel.js -- T1304: pure helpers for the Timer widget.
// DEPENDENCY-FREE (no React, no imports) so frontend/scripts/test_timer_model.cjs
// can extract the source text and run it headless (the levelsChain trick).

// Seconds -> "h:mm:ss" (or "m:ss" under an hour) for the running clock.
export function fmtElapsed(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const mm = String(m).padStart(2, '0'), ss = String(r).padStart(2, '0');
  return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
}

// Seconds -> "2 h 05 min" / "45 min" / "< 1 min" for the entry list and totals.
export function fmtSpan(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const min = Math.round(s / 60);
  if (min < 1) return '< 1 min';
  if (min < 60) return min + ' min';
  const h = Math.floor(min / 60), rest = min % 60;
  return h + ' h' + (rest ? ' ' + String(rest).padStart(2, '0') + ' min' : '');
}

// Whole seconds between two ISO timestamps; null when either is missing or
// unreadable, so an open entry never counts as zero-length.
export function spanSeconds(startIso, endIso) {
  if (!startIso || !endIso) return null;
  const a = Date.parse(startIso), b = Date.parse(endIso);
  if (!isFinite(a) || !isFinite(b) || b < a) return null;
  return Math.round((b - a) / 1000);
}

// The value written into the duration field: a Duration column takes seconds,
// a Number column takes the unit the designer chose.
export function durationValue(seconds, uidt, unit) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  if (uidt === 'Duration') return s;
  if (unit === 'hours') return Math.round((s / 3600) * 100) / 100;
  return Math.round(s / 60);   // minutes
}

// The INVERSE of durationValue: what a stored duration means in seconds. Kept
// immediately beside it and read by the Scheduler's workload bar (T1539), because
// a second reader inventing its own unit rule is how two widgets come to disagree
// about the same column. They are a pair: change one and the other is wrong.
// An EMPTY column returns null, never 0 -- "nobody entered the hours" and "this
// block takes no time" are different answers, and the maintainer's decision of 2026-09-11
// turns on that difference: a block with no hours does not count at all.
export function durationSeconds(value, uidt, unit) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  if (!isFinite(n) || n < 0) return null;
  if (uidt === 'Duration') return n;             // Duration columns are seconds
  if (unit === 'hours') return n * 3600;
  return n * 60;                                 // minutes
}

// Total of the finished entries plus the running one (if any), in seconds.
export function totalSeconds(entries, runningSince, now) {
  let t = 0;
  for (const e of entries || []) t += Number(e.seconds) || 0;
  if (runningSince) {
    const a = Date.parse(runningSince);
    if (isFinite(a) && now > a) t += Math.round((now - a) / 1000);
  }
  return t;
}

// T1377: several stretches of the SAME task collapse into one row -- the shape
// TimeCamp's day list has. Identity is (note + linked record), because that is
// what the user typed and picked: two stretches of "czyszczenie" on the same car
// are the same task, "czyszczenie" on another car is not. Grouping is a VIEW --
// every stretch stays its own row in the table, so anything else reading the
// data still sees the individual spans.
//
// T2628: and the PERSON, where the timer names one (`personKey`): "sanding" by two
// people is two lines with two sums. Without the setting the key is empty for all.
//
// Order follows FIRST appearance, i.e. the caller's order (newest start first).
// A group's span is the SUM of its members, never last-minus-first: the gap
// between two stretches of one task is not worked time.
export function groupEntries(entries) {
  const out = [], byKey = new Map();
  for (const e of entries || []) {
    // A nameless entry has nothing to be "the same task" as, so it keeps its
    // own row instead of pooling every blank one into a single fake task.
    const named = (e.note || '') || (e.link || '');
    // U+0000 as the joiner, written as an ESCAPE: a plain space would let
    // ("a b", "") and ("a", "b") collide into one task, and a literal NUL in
    // the source makes git treat this file as binary.
    const key = named ? (e.note || '') + '\u0000' + (e.link || '') + (e.personKey ? '\u0000' + e.personKey : '') : '\u0000#' + String(e.id);
    let g = byKey.get(key);
    if (!g) {
      g = { key, label: e.label, link: e.link, note: e.note, who: e.who, items: [], seconds: 0, open: false };
      byKey.set(key, g); out.push(g);
    }
    g.items.push(e);
    if (e.seconds != null) g.seconds += e.seconds;
    if (e.end == null) g.open = true;
  }
  return out;
}

// T2628: who made an entry, from the cell of the person field (a link or a user
// field: [{id, value|name}]). `personKey` tells people apart, `who` is shown.
export function personOf(cell) {
  const list = (Array.isArray(cell) ? cell : []).filter(x => x && typeof x === 'object');
  return { personKey: list.map(x => String(x.id)).sort().join(','), who: list.map(x => x.value || x.name || '').filter(Boolean).join(', ') };
}

// "HH:MM" in the viewer's own clock, for the inline time editors: a person
// corrects an entry in the timezone they are reading it in. The stored value
// stays an instant.
export function hhmmLocal(iso) {
  const d = new Date(iso);
  if (!isFinite(d)) return '';
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}

// "HH:MM" typed against the DAY of `sameDayAsIso` -> a full ISO instant.
// Seconds are dropped on purpose: someone correcting a start to 09:15 means
// 09:15:00, not 09:15 plus whatever seconds the original happened to carry.
export function isoFromHhmm(hhmm, sameDayAsIso) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || '').trim());
  if (!m) return null;
  const h = Number(m[1]), min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  const base = new Date(sameDayAsIso);
  if (!isFinite(base)) return null;
  base.setHours(h, min, 0, 0);
  return base.toISOString();
}
