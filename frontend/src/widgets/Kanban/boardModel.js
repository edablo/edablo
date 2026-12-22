// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/boardModel.js - the board a Kanban view renders (T1479, action 3).
//
// Lifted verbatim out of KanbanWidget's 104-line `board` useMemo. It was always
// a pure function of thirteen values and read nothing it was not given -- proved
// with freeNames() BEFORE the move rather than asserted after -- so the only
// thing that changed is where it lives and that it can now be CALLED. A memo
// body inside a 1095-line component can be reasoned about; it cannot be run.
//
// That is the point of this extraction and not the line count: the rules below
// (Uncategorized first, hideEmptyStacks evaluated globally so columns stay
// aligned across lanes, manual order before view order, a sort override beating
// both, single-select lanes in DEFINED option order, empties last in both
// directions) had no test at all, because reaching them meant mounting a widget.
// They have one now.
//
// The dependency object is a deliberate shape: computeBoard takes ONE object and
// destructures it, so a guard can compare what the call site passes with what
// the function reads and fail on either side of the difference -- the same trick
// the TableGrid context boundaries use. Thirteen positional parameters would
// have made a transposed pair silent.
import { UNCAT_KEY } from './columnLayout';
import { brHex } from '../../components/table/columnHelpers';
import { collatorCompare } from '../../utils/sortingFns';   // one collation for every label the user reads

// A row's id under either spelling. Defined here rather than in index.jsx so the
// model and its caller cannot drift on what "the id" means.
export const rid = (row) => row?.Id ?? row?.id;

// Board model (T16 S0): a shared column header set (Uncategorized first, then
// one per single-select option) and a list of lanes. Each lane buckets ITS
// rows into the SAME columns so cells line up vertically; a card lands at the
// (lane x column) intersection. Uncategorized first, then option/value lanes.
// No swimlane field -> ONE headerless lane carrying every row == the classic
// single-axis board (byte-identical: cell-order key stays the bare col key).
export function computeBoard({
  stackField, swimlaneField, sortedRows, stackValOf, laneKeyOf, colLayout,
  hideEmptyStacks, showEmptyLanes, orderMap, colSort, fieldVal, schema, allowSort,
}) {
  if (!stackField) return { lanes: [], columns: [] };
  const opts = Array.isArray(stackField.options) ? stackField.options : [];

  // Column header set. Order + explicit hides come from the designer layout
  // (T86, keyed by option ID -- see columnLayout.js); with no layout saved this
  // is the field's own option order == the pre-T86 board. hideEmptyStacks is
  // ORTHOGONAL to hiddenColumns and evaluated GLOBALLY (a column shows if ANY
  // lane has a card in it) so columns stay aligned across lanes.
  const gByOpt = new Map(opts.map((o) => [o.title, 0]));
  for (const row of sortedRows) { const v = stackValOf(row); if (v !== '' && gByOpt.has(v)) gByOpt.set(v, gByOpt.get(v) + 1); }
  const columns = [];
  for (const c of colLayout.visible) {
    if (c.uncategorized) { columns.push({ key: UNCAT_KEY, colId: c.id, title: c.title, hex: null }); continue; }
    if (hideEmptyStacks && (gByOpt.get(c.title) || 0) === 0) continue;
    columns.push({ key: c.key, colId: c.id, title: c.title, hex: brHex(c.color) });
  }

  // S4 manual order wins inside a (lane x column) cell; unlisted/new cards
  // keep their view.sort position after the manually placed block.
  const applyOrder = (ock, list) => {
    const seq = orderMap[ock];
    if (!Array.isArray(seq) || !seq.length || list.length < 2) return list;
    const pos = new Map(seq.map((id, i) => [String(id), i]));
    const manual = list.filter((r) => pos.has(String(rid(r)))).sort((a, b) => pos.get(String(rid(a))) - pos.get(String(rid(b))));
    const rest = list.filter((r) => !pos.has(String(rid(r))));
    return [...manual, ...rest];
  };
  // Per-session column sort override (right-click): orders the whole cell by a
  // chosen DISPLAYED field, asc/desc, taking precedence over the manual order.
  // Single-select sorts by the field's DEFINED option order (not alphabetical);
  // other types are numeric-aware else locale compare. Empties last both ways.
  const sortByField = (list, fid, dir) => {
    if (list.length < 2 || !fid) return list;
    const mul = dir === 'desc' ? -1 : 1;
    const f = schema.map[String(fid)];
    const rank = (f && f.uidt === 'SingleSelect' && Array.isArray(f.options))
      ? new Map(f.options.map((o, i) => [o.title, i])) : null;
    const arr = [...list];
    arr.sort((a, b) => {
      const va = fieldVal(a, fid); const vb = fieldVal(b, fid);
      const ea = (va == null || va === ''); const eb = (vb == null || vb === '');
      if (ea && eb) return 0;
      if (ea) return 1;
      if (eb) return -1;
      let cmp;
      if (rank) {
        // an option value no longer in the field falls after the ranked ones
        const ra = rank.has(va) ? rank.get(va) : Number.MAX_SAFE_INTEGER;
        const rb = rank.has(vb) ? rank.get(vb) : Number.MAX_SAFE_INTEGER;
        cmp = ra - rb || collatorCompare(va, vb);
      } else {
        const na = Number(va); const nb = Number(vb);
        if (va !== '' && vb !== '' && !Number.isNaN(na) && !Number.isNaN(nb)) cmp = na - nb;
        else cmp = collatorCompare(va, vb);
      }
      return mul * cmp;
    });
    return arr;
  };
  // Bucket one lane's rows into the shared columns. `single` (no swimlane)
  // keeps the cell-order key == bare column key, preserving 1-D persistence.
  // A column with an active sort override is sorted by the chosen field;
  // otherwise the manual drag order (if any) applies.
  const bucketCols = (laneKey, laneRows, single) => {
    const byKey = new Map(columns.map((c) => [c.key, []]));
    for (const row of laneRows) { const v = stackValOf(row); const ck = (v !== '' && byKey.has('opt:' + v)) ? 'opt:' + v : '__uncat__'; const bucket = byKey.get(ck) || byKey.get('__uncat__'); if (bucket) bucket.push(row); }
    return columns.map((c) => {
      const ock = single ? c.key : (laneKey + '##' + c.key);
      const list = byKey.get(c.key) || [];
      const cs = colSort[c.key];
      return { ...c, ock, laneKey, rows: (allowSort !== false && cs && cs.field && cs.dir) ? sortByField(list, cs.field, cs.dir) : applyOrder(ock, list) };
    });
  };

  // No swimlane -> one headerless lane == today's board.
  if (!swimlaneField) {
    const lane = { key: '__all__', title: null, hex: null, swimVal: null, headerless: true, count: sortedRows.length };
    lane.columns = bucketCols('__all__', sortedRows, true);
    return { lanes: [lane], columns };
  }

  // Group rows into lanes by swimlane key.
  const laneMap = new Map();
  for (const row of sortedRows) { const { ks, title, hex } = laneKeyOf(row); if (!laneMap.has(ks)) laneMap.set(ks, { ks, title, hex, rows: [] }); laneMap.get(ks).rows.push(row); }

  const lanes = [];
  const unc = laneMap.get('__empty__');
  if (unc && (unc.rows.length || showEmptyLanes)) lanes.push({ key: '__uncat__', title: 'Uncategorized', hex: null, swimVal: null, rows: unc.rows });
  if (swimlaneField.uidt === 'SingleSelect') {
    const sOpts = Array.isArray(swimlaneField.options) ? swimlaneField.options : [];
    for (const o of sOpts) { const lk = laneMap.get(o.title); const rows = lk ? lk.rows : []; if (rows.length || showEmptyLanes) lanes.push({ key: 'lane:' + o.title, title: o.title, hex: brHex(o.color), swimVal: o.title, rows }); }
  } else {
    const _BGN = new Set(['Number', 'Decimal', 'Currency', 'Percent', 'FormulaNumber', 'Rating', 'Duration', 'AutoNumber', 'Count']);
    const _BGD = new Set(['Date', 'DateTime', 'CreatedTime', 'LastModifiedTime']);
    const u = swimlaneField.uidt;
    const vals = [...laneMap.values()].filter((v) => v.ks !== '__empty__');
    vals.sort((a, b) => { let cmp; if (_BGD.has(u)) cmp = new Date(a.ks) - new Date(b.ks); else if (_BGN.has(u)) cmp = parseFloat(a.ks) - parseFloat(b.ks); else cmp = collatorCompare(a.ks, b.ks); return cmp; });
    // Non-single-select lanes are read-only (swimEditable=false) -> swimVal null.
    for (const v of vals) lanes.push({ key: 'lane:' + v.ks, title: v.title, hex: v.hex, swimVal: null, rows: v.rows });
  }
  for (const l of lanes) { l.columns = bucketCols(l.key, l.rows, false); l.count = l.rows.length; }
  return { lanes, columns };
}

// T2483: which gap a dragged card falls into. `heights` are the column's cards
// WITHOUT the dragged one, `y` is the dragged card's center in the body's own
// coordinates. `ghost` = { at, height } when the drop placeholder is in this
// column before card `at`: the midpoints are the ones on screen, so a card
// trades places when the dragged center crosses the middle the user can see.
// The swap moves that card away from the center, so it cannot flicker back.
export function insertSlot(heights, gap, y, ghost = null) {
  let top = 0;
  let k = 0;
  for (let i = 0; i < heights.length; i += 1) {
    if (ghost && ghost.at === i) top += ghost.height + gap;
    if (y > top + heights[i] / 2) k = i + 1;
    top += heights[i] + gap;
  }
  return k;
}
