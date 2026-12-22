// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/manualOrderPlan.js
// T2028: "put these rows into THIS order" as the smallest set of writes, one plan
// per place a manual order can live. Pure, so the three rules are testable:
//   field  -> renumberOrder    (a number on each row; also the Route map's drag)
//   list   -> mergeIntoList    (one csv of row ids on the parent record)
//   native -> planNativeMoves  (Baserow's own row order, one move per row)
// Every plan touches only the rows it is given: rows a filter hides keep their
// place, so re-sorting one customer's lines never reshuffles the others.

const num = (v) => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

/** The field writes that put `nextIds` in order. The rows' OWN existing numbers
 *  are re-dealt in the new order when they are complete and distinct, so a row's
 *  position relative to rows outside this set (another driver's zone under a
 *  filter) is kept; otherwise the set is renumbered 1..N. Only rows whose number
 *  actually changes are returned. (Moved from RouteMap/useRoutePlan, T2027.) */
export function renumberOrder(nextIds, rawOf) {
  const old = nextIds.map((id) => rawOf(id));
  const pool = old.map(num).filter((v) => v != null).sort((a, b) => a - b);
  const distinct = pool.length === nextIds.length && pool.every((v, i) => i === 0 || v > pool[i - 1]);
  const vals = distinct ? pool : nextIds.map((_, i) => i + 1);
  return nextIds
    .map((id, i) => ({ id, oldVal: old[i] ?? null, newVal: vals[i] }))
    .filter((c) => num(c.oldVal) !== c.newVal);
}

/** The csv that puts `nextIds` in order: they take over the slots they already
 *  hold in the list, in the new order; ids not on screen keep theirs; ids the
 *  list never held are appended. */
export function mergeIntoList(prevCsv, nextIds) {
  const next = nextIds.map(String);
  const mine = new Set(next);
  let i = 0;
  const out = String(prevCsv ?? '').split(',').map((x) => x.trim()).filter(Boolean)
    .map((id) => (mine.has(id) ? next[i++] : id));
  return [...out, ...next.slice(i)].join(',');
}

/** The Baserow row moves that turn `curIds` into `nextIds` (same ids): rows of the
 *  longest run already in the right relative order stay put, each other row is
 *  moved in front of its new follower. Built from the end, so the follower is
 *  always in its final place; beforeId null = to the end. */
export function planNativeMoves(curIds, nextIds) {
  const posOf = new Map(curIds.map((id, i) => [String(id), i]));
  const seq = nextIds.map((id) => posOf.get(String(id)));
  const tails = [], prev = new Array(seq.length).fill(-1);   // longest increasing subsequence
  seq.forEach((v, i) => {
    let lo = 0, hi = tails.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (seq[tails[m]] < v) lo = m + 1; else hi = m; }
    if (lo > 0) prev[i] = tails[lo - 1];
    tails[lo] = i;
  });
  const stay = new Set();
  for (let k = tails.length ? tails[tails.length - 1] : -1; k !== -1; k = prev[k]) stay.add(k);
  const moves = [];
  for (let i = nextIds.length - 1; i >= 0; i--) {
    if (!stay.has(i)) moves.push({ id: nextIds[i], beforeId: nextIds[i + 1] ?? null });
  }
  return moves;
}

/** The order `curIds` is in after `moves` -- all of a plan, or the part that got through. */
export function applyMoves(curIds, moves) {
  const out = [...curIds];
  const at = (id) => out.findIndex((x) => String(x) === String(id));
  for (const m of moves) {
    out.splice(at(m.id), 1);
    out.splice(m.beforeId == null ? out.length : at(m.beforeId), 0, m.id);
  }
  return out;
}
