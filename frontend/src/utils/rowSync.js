// SPDX-License-Identifier: AGPL-3.0-or-later
// Reconciling a server row payload with what is already on screen.
//
// T1292: keep a background fill from replaying rows the user has since edited.
//
// The row background fill (useTableData.backgroundFill, T108) walks a big table
// in CHUNK_SIZE pages and commits after every page. Its accumulator starts as
// the rows that were on screen when the fill began and only ever GROWS by
// concatenation, so the head of that array keeps pointing at the ORIGINAL row
// objects. A cell edit replaces one of those objects (setBrRows(prev => map))
// but cannot reach into the accumulator -- so the next chunk commit put the
// pre-edit object back on screen, and the write's own refetch then removed it
// again a moment later. On a 4351-row table that fill restarts after every SSE
// echo, i.e. after every write, which is why the value did not merely flicker
// once but kept coming back (the maintainer, BOM, 2026-08-31: links cleared with the fill
// handle reappeared and vanished twice).
//
// The column fill next door (backgroundColFill, T109) already learned this --
// "a concurrent writer replaced brRows while we were yielding mid-merge" -- and
// re-merges against the fresh rows. This is the same guard for the row fill.
export function rebaseRowsOntoLive(snapshot, live) {
  if (!Array.isArray(snapshot) || !snapshot.length) return snapshot;
  if (!Array.isArray(live) || !live.length) return snapshot;
  const byId = new Map();
  for (const r of live) {
    if (!r) continue;
    const id = r.Id ?? r.id;
    if (id != null) byId.set(String(id), r);
  }
  let changed = false;
  const out = snapshot.map((r) => {
    if (!r) return r;
    const id = r.Id ?? r.id;
    if (id == null) return r;
    const cur = byId.get(String(id));
    // Identity, not deep equality: every writer in useTableData builds a NEW
    // object for a row it changes, so a different reference is exactly the
    // signal "this row moved on since the snapshot".
    if (cur && cur !== r) { changed = true; return cur; }
    return r;
  });
  // Same array back when nothing moved: a fresh array on every chunk would
  // churn every memo keyed off the rows for an unchanged set.
  return changed ? out : snapshot;
}

// T1292: the OTHER half of the same defect -- a full-table replace committing a
// response that was READ BEFORE the user's most recent write.
//
// The SSE path refetches the widget's whole scope on every event and commits the
// server's rows wholesale. On a big table that read takes seconds, so several
// are in flight at once (measured on BOM 2026-08-31: bursts of 3-4 completing
// inside the same second). Clear a linked cell while one of them is on the wire
// and the response -- correct, but older than the edit -- puts the chips back;
// the next refetch, issued after the write, takes them away again. The server is
// not at fault: every read after a 200 returns the cleared value.
//
// So the replace keeps the SERVER's version of everything EXCEPT the cells this
// client has just written and is still waiting on. ownPatchedRef already tracks
// exactly those (rowId:field_XXXX, ~5s) -- the SSE path used it only to suppress
// the change-flash, never to protect the value. If the write already landed the
// payload carries the same value and this is a no-op; if the write FAILED the
// caller has already rolled the row back, so the preserved value is the old one.
//
// T2596: `onHeld(key)` hears of every cell whose fresh value was another one -- it may be older than my write, or
// somebody else's newer one. Only a later read can tell, and the caller has to make it.
export function preserveOwnEdits(fresh, prev, ownPatchedKeys, dataKeyMap, onHeld = null) {
  if (!Array.isArray(fresh) || !fresh.length) return fresh;
  if (!Array.isArray(prev) || !prev.length) return fresh;
  if (!ownPatchedKeys || !ownPatchedKeys.size || !dataKeyMap) return fresh;
  const byId = new Map();
  for (const r of prev) {
    if (!r) continue;
    const id = r.Id ?? r.id;
    if (id != null) byId.set(String(id), r);
  }
  let changed = false;
  const out = fresh.map((r) => {
    if (!r) return r;
    const id = r.Id ?? r.id;
    if (id == null) return r;
    const old = byId.get(String(id));
    if (!old) return r;
    let row = r;
    for (const fid in dataKeyMap) {
      if (!ownPatchedKeys.has(String(id) + ':' + fid)) continue;
      const key = dataKeyMap[fid];
      // `key in old` matters: on a wide table the previous row may not carry
      // this column yet (phase-2 columns stream in). Copying an absent key would
      // blank a value the payload actually has.
      if (!key || !(key in old)) continue;
      if (onHeld && !sameValue(r[key], old[key])) onHeld(String(id) + ':' + fid);
      if (row === r) row = { ...r };
      row[key] = old[key];
      changed = true;
    }
    return row;
  });
  return changed ? out : fresh;
}

export function sameValue(a, b) {
  if (a === b) return true;
  try { return JSON.stringify(a) === JSON.stringify(b); } catch (_e) { return false; }   // cyclic: treat as changed
}

// Which cells CHANGED between what is on screen and a fresh payload -- the input
// to the change-flash (T53). Extracted from the SSE handler in useTableData with
// the T1292 fix: it is the same "compare a payload against the rows on screen"
// question the two functions above answer, and keeping it inline meant the hook
// carried a nested triple loop that nothing could test.
//
// Two exclusions, both deliberate and both older than this move: a row whose
// last modifier is ME never flashes anywhere on my screen, and a cell this
// client has just written is not somebody else's change.
export function changedCellKeys(fresh, prev, dataKeyMap, { myUserId, ownPatchedKeys } = {}) {
  if (!Array.isArray(fresh) || !Array.isArray(prev) || !prev.length || !dataKeyMap) return [];
  const byId = new Map();
  for (const r of prev) { if (r) byId.set(r.Id ?? r.id, r); }
  const keys = [];
  for (const nr of fresh) {
    if (!nr) continue;
    const rid = nr.Id ?? nr.id;
    const orow = byId.get(rid);
    if (!orow) continue;
    if (myUserId != null && nr._lmb?.id === myUserId) continue;
    for (const fid in dataKeyMap) {
      const kk = dataKeyMap[fid];
      if (sameValue(orow[kk], nr[kk])) continue;
      if (!ownPatchedKeys?.has(String(rid) + ':' + fid)) keys.push(rid + ':' + fid);
    }
  }
  return keys;
}

// T2596: the row a write reads back right after its answer. Another write of mine still in the air (`alone` false):
// this answer may be older than it, so my values stay. None: it is the truth of the server, and a value of
// somebody else in it is news (`news` = the cells to light up; without my account id nobody can tell whose it is).
export function landOwnRow(fresh, prev, own, dataKeyMap, { alone, myUserId }) {
  if (!alone) return { row: preserveOwnEdits([fresh], prev, own, dataKeyMap, own.hold)[0], news: [] };
  return { row: fresh, news: myUserId == null ? [] : changedCellKeys([fresh], prev, dataKeyMap, { myUserId }) };
}

// T2596: own-edit keys ("row:field") <-> the row event that reads or names them.
export function rowsOfKeys(keys) {
  return { changed: [...new Set(keys.map((k) => Number(k.split(':')[0])))], deleted: [] };
}
export function holdRowsOf(ev, own) {
  const ids = ev.changed && new Set(ev.changed.map(String));
  own.holdAll((k) => !ids || ids.has(k.split(':')[0]));
}
