// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/prodTreeModel.js -- T2243: the production tree's arithmetic.
// DEPENDENCY-FREE (no React, no imports) so frontend/scripts/test_prod_tree_model.cjs
// extracts the source text and runs the REAL functions headless (the treeModel trick).
//
// WHAT IT BUILDS. Rows of one self-linked table (a BOM) carry OPERATIONS: an
// operation is PRESENT on a row when its field is non-empty and DONE when its
// status field says so. The rows are folded into
//   GROUPS -- one per assembly row; a part (a non-assembly row) is not a group of
//             its own, it is counted inside the group of its nearest assembly
//             ancestor. Parts with no assembly above them land in the loose group ''.
//   NODES  -- (group x operation), "done of total" rows. An operation nobody in the
//             group carries makes no node.
//   EDGES  -- what has to be finished before what:
//             1. inside a row, its operations follow the global order (operations
//                sharing a stage are parallel);
//             2. a part's last operation feeds the first operation of its assembly;
//             3. the last nodes of a child group feed the first operation of the
//                nearest assembly above that has one (the MERGE).
//             Edges inside a group only ever go from a lower stage to a higher one,
//             and between groups only upward, so the result is a DAG by construction.
//   STATUS -- done | ready | progress | waiting. Round 7 (the maintainer's Q11 = b): `ready` =
//             AT LEAST ONE ELEMENT of the node can start now (rowBlockers finds nothing
//             before it) -- the chip the widget frames. `progress` = some done, none of
//             the rest can start; `waiting` = nothing done, nothing can start.
//             A node of an ORDER operation (ops[].order: buying a part / material, not
//             shop work) carries `order: true` and is NEVER `ready` (the maintainer, round 7
//             correction 2): it keeps its done/total and nothing else -- orders used
//             to produce most of the marks on the screen and hid the hall's work.

// The default order agreed with the maintainer 2026-11-20 (750 BOM rows of history): names are
// matched case-insensitively against field titles by detectOperations. `parallel`
// = same stage as the entry above. `hue` = index into utils/categoricalColors'
// palette (the pallet colour on the shop floor), resolved by the widget.
// T2250 round 4: `icon` = a lucide icon name, the operation's DEFAULT marker (the maintainer: there
// are no coloured pallets on the hall yet). Searched first: neither the panel nor northwind's
// config had an icon for any operation (sidebar, buttons, layouts -- 2026-11-21), so these
// are picked here; a designer can change each one in Operations setup (ops[].icon).
export const PT_DEFAULT_OPERATIONS = [
  { name: 'Part order', icon: 'ShoppingCart', hue: 18, order: true },
  { name: 'Material order', icon: 'Package', hue: 17, parallel: true, order: true },
  { name: 'Laser cutting', icon: 'Zap', hue: 7 },
  { name: 'Bending', icon: 'CornerDownRight', hue: 8, parallel: true },
  { name: 'Cut to size', icon: 'Scissors', hue: 6 },
  { name: 'Turning', icon: 'RotateCw', hue: 3 },
  { name: 'Welding', icon: 'Flame', hue: 10 },
  { name: 'Milling', icon: 'Cog', hue: 1 },
  { name: 'Drilling and tapping', icon: 'Drill', hue: 0 },
  { name: '3D printing', icon: 'Box', hue: 15 },
  { name: 'Galvanizing', icon: 'ShieldCheck', hue: 2 },
  { name: 'Painting', icon: 'PaintRoller', hue: 13 },
  { name: 'Assembly', icon: 'Wrench', hue: 5 },
];
const PT_FALLBACK_HUES = [9, 11, 12, 14, 16, 4, 19];
export const PT_FALLBACK_ICON = 'CircleDot';
// The marker an operation is drawn with (typeConfig.opMarker): 'icon' (default, also for a
// config saved before round 4), 'color' (the coloured stripe of T2243), 'iconColor'.
export const PT_MARKERS = ['icon', 'color', 'iconColor'];
export function markerOf(v) { return PT_MARKERS.includes(v) ? v : 'icon'; }
// ops[].icon when the designer picked one, else the default for a known name, else a dot.
export function operationIcon(op) {
  if (op && typeof op.icon === 'string' && op.icon) return op.icon;
  const name = String((op && (op.label || op.name)) || '').trim().toLowerCase();
  const def = PT_DEFAULT_OPERATIONS.find(o => o.name.toLowerCase() === name);
  return def ? def.icon : PT_FALLBACK_ICON;
}

const _norm = s => String(s == null ? '' : s).trim().toLowerCase();

/**
 * Operations a table offers, read from its schema: a field X plus a field
 * titled "X status" is one operation. Known names come first in the default
 * order with their default colour; the rest follow in schema order.
 * `fields` = [{id, title}]. Returns [{id, label, fieldId, statusFieldId, parallel, hue}].
 */
export function detectOperations(fields) {
  const list = Array.isArray(fields) ? fields : [];
  const byTitle = new Map(list.map(f => [_norm(f.title), f]));
  const found = [];
  for (const f of list) {
    const st = byTitle.get(_norm(f.title) + ' status');
    if (st && st.id !== f.id) found.push({ f, st });
  }
  const rank = name => { const i = PT_DEFAULT_OPERATIONS.findIndex(o => _norm(o.name) === _norm(name)); return i < 0 ? Infinity : i; };
  const sorted = found.map((x, i) => ({ ...x, i, r: rank(x.f.title) })).sort((a, b) => (a.r - b.r) || (a.i - b.i));
  let extra = 0;
  return sorted.map(({ f, st, r }) => {
    const def = Number.isFinite(r) ? PT_DEFAULT_OPERATIONS[r] : null;
    return {
      id: 'op_' + String(f.id).replace(/[^0-9a-zA-Z]/g, ''), label: f.title, fieldId: f.id, statusFieldId: st.id,
      parallel: !!(def && def.parallel), order: !!(def && def.order),
      hue: def ? def.hue : PT_FALLBACK_HUES[(extra++) % PT_FALLBACK_HUES.length], icon: def ? def.icon : PT_FALLBACK_ICON,
    };
  });
}

/**
 * Round 7: is this operation an ORDER (a purchase, not work on the shop floor)?
 * The setup's own answer wins (`order` true / false); a config saved before the flag
 * existed is read by name against the default list, so nothing has to be re-saved.
 */
export function isOrderOperation(op, name) {
  if (op && typeof op.order === 'boolean') return op.order;
  const def = PT_DEFAULT_OPERATIONS.find(o => _norm(o.name) === _norm(name != null ? name : (op && op.label)));
  return !!(def && def.order);
}

// Round 7, correction 3: the state of an ORDER comes from fields the BOM already has.
//   delivered   = the operation's status says done (the done count, as before);
//   everything else comes from the outgoing order's status (round 8, see orderStateOf
//   below); the "sent" field ("<operation> wyslane") is only the fallback for a table
//   that has no such status: filled = ordered.
// The fields are found BY NAME next to the operation's own field when the setup names
// none, so a config saved before this existed needs no edit. Names are compared with
// case and Polish diacritics folded ("Zamówienie elementu wysłane" = "zamowienie
// elementu wyslane"). Returns { sentId, statusId } (null where there is no such field).
// T2385: the words that build the names of the fields next to an order operation. A setting
// (typeConfig.orderWords: { sent, status, number }), English by default; a table in another
// language names them there. sent = a SUFFIX ("<operation> sent"), status and number = PREFIXES.
export const PT_ORDER_WORDS = { sent: ' sent', status: 'Order status ', number: 'Order number ' };
export const PT_ORDER_WORD_KEYS = ['sent', 'status', 'number'];
const _word = (words, k) => (words && typeof words[k] === 'string' && words[k]) ? words[k] : PT_ORDER_WORDS[k];
const _fold = s => _norm(s).replace(/ł/g, 'l').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[\u2012-\u2015]/g, '-').replace(/\s+/g, ' ');
export function orderFieldsByName(fields, opTitle, words) {
  const list = Array.isArray(fields) ? fields : []; const t = _fold(opTitle);
  if (!t) return { sentId: null, statusId: null };
  const by = name => { const f = list.find(x => _fold(x.title) === name); return f ? f.id : null; };
  return { sentId: by(_fold(t + _word(words, 'sent'))), statusId: by(_fold(_word(words, 'status') + t)) };
}

// Round 8 (the maintainer 2026-11-20): where an order STANDS is read from the status of the
// OUTGOING ORDER the row is attached to, not from "the row is on an order" -- on a real
// BOM every row is attached long before anything is sent. The row itself stays the
// truth for DELIVERED (its own status ticked done, the only thing that unblocks the next
// operation); the order gives the context for everything that is not delivered yet:
//   problem    -- a complaint / "attention": the red warning (red is for real problems)
//   check      -- delivered to be checked
//   completed  -- the order is closed but this row was never ticked done ("tick it")
//   ordered    -- sent to the supplier
//   none       -- no order, or one that is still being prepared / offered / cancelled
// WHICH status value means which state is CONFIGURATION (typeConfig.orderStates); the
// values below are English defaults and stand in for every bucket the config leaves out
// (T2385, the maintainer 2026-12-15: northwind keeps its Polish words in its own config -- migrate_prodtree_words.py).
// A value that is in no bucket counts as `none` and is reported as unmapped, so a new
// status on the customer's side shows up on screen instead of silently reading "ordered".
export const PT_DEFAULT_ORDER_STATES = {
  notOrdered: ['In preparation', 'New order', 'Quoting', 'Cancelled'],
  ordered: ['Ordered'],
  toCheck: ['Delivered for checking'],
  completed: ['Completed'],
  problem: ['Complaint', 'Attention - update'],
};
const PT_ORDER_BUCKETS = [['problem', 'problem'], ['toCheck', 'check'], ['ordered', 'ordered'], ['completed', 'completed'], ['notOrdered', 'none']];
/** The five buckets with the defaults filled in for every one the config does not list. */
export function orderStateMap(cfg) {
  const out = {};
  for (const [key] of PT_ORDER_BUCKETS) out[key] = (cfg && Array.isArray(cfg[key])) ? cfg[key] : PT_DEFAULT_ORDER_STATES[key];
  return out;
}
/**
 * values -- the status text(s) of the outgoing order(s) of one row (a row on two orders
 * has two). The most pressing one wins: problem > check > ordered > completed > none.
 * Returns { state, unmapped: [value] }.
 */
export function orderStateOf(values, cfg) {
  const map = orderStateMap(cfg);
  const list = (Array.isArray(values) ? values : [values]).map(v => String(v == null ? '' : v).trim()).filter(Boolean);
  const found = new Set(); const unmapped = [];
  for (const v of list) {
    const hit = PT_ORDER_BUCKETS.find(([key]) => map[key].some(x => _fold(x) === _fold(v)));
    if (hit) found.add(hit[1]); else if (!unmapped.includes(v)) unmapped.push(v);
  }
  const state = ['problem', 'check', 'ordered', 'completed'].find(s => found.has(s)) || 'none';
  return { state, unmapped };
}
/**
 * T2250 round 6 (the maintainer: counts inflated by orders that are closed or cancelled): two
 * GENERIC setup lists over the outgoing order's status, both empty by default (= the
 * behaviour before). values = the status text(s) of the row's order(s).
 *   ignoreStates -- an order in such a state does not count; a row whose EVERY order is in
 *                   one is left out of the order operation altogether ('ignore')
 *   doneStates   -- the order operation counts as done when every order still counted is
 *                   in such a state ('done'), even if the row itself was never ticked
 * null = the row's own status decides, as before. A row with no order status says nothing.
 */
export function orderGate(values, doneStates, ignoreStates) {
  const list = (Array.isArray(values) ? values : [values]).map(v => String(v == null ? '' : v).trim()).filter(Boolean);
  if (!list.length) return null;
  const has = (set, v) => Array.isArray(set) && set.some(x => _fold(x) === _fold(v));
  const live = list.filter(v => !has(ignoreStates, v));
  if (!live.length) return 'ignore';
  if (Array.isArray(doneStates) && doneStates.length && live.every(v => has(doneStates, v))) return 'done';
  return null;
}

/** What an order node says about itself, most pressing first, as CODES: [{ kind, count }],
 *  kind = problem | check | ordered | notOrdered. T2323: the words are the caller's (i18n). */
export function orderParts(n, withNotOrdered) {
  const left = n.total - n.done - (n.ordered || 0) - (n.check || 0) - (n.problem || 0);
  return [['problem', n.problem || 0], ['check', n.check || 0], ['ordered', n.ordered || 0], ['notOrdered', withNotOrdered ? left : 0]]
    .filter(([, c]) => c > 0).map(([kind, count]) => ({ kind, count }));
}
// The English words, the default of orderWords (and what the headless test reads).
const PT_ORDER_WORDS_EN = { problem: c => c + ' problem' + (c === 1 ? '' : 's'), check: c => c + ' to check', ordered: c => c + ' ordered', notOrdered: c => c + ' not ordered' };
/** The same in words: ["1 problem", "3 to check", "12 ordered", "7 not ordered"]. say(kind, count) -> text (default English). */
export function orderWords(n, withNotOrdered, say = null) {
  return orderParts(n, withNotOrdered).map(p => (say ? say(p.kind, p.count) : PT_ORDER_WORDS_EN[p.kind](p.count)));
}

/** Stage number per operation: an entry marked `parallel` shares the stage above it. */
export function operationStages(ops) {
  const out = []; let stage = -1;
  (ops || []).forEach((o, i) => { if (i === 0 || !o.parallel) stage += 1; out.push(stage); });
  return out;
}

/** A cell holds something: a non-empty link list, a select, a non-blank text, a number, true. */
export function cellPresent(v) {
  if (v == null || v === false) return false;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === 'object') return v.value != null ? String(v.value).trim() !== '' : Object.keys(v).length > 0;
  return String(v).trim() !== '';
}

/** The text a status cell reads as (a select option's name, or the value itself). */
// T2250 round 6: a LOOKUP of a single select (northwind "Status zamówienia <op>") arrives as
// [{id, value: {id, value, color}}] -- the value is itself an option, so it is unwrapped
// once more; before this the order status read "[object Object]" and fell in no bucket.
export function cellName(v) {
  if (v == null || v === false) return '';
  if (Array.isArray(v)) return v.map(cellName).filter(Boolean).join(', ');
  if (typeof v === 'object') { const o = v.value && typeof v.value === 'object' ? v.value : v; return o.value != null ? String(o.value) : (o.name != null ? String(o.name) : ''); }
  return v === true ? 'true' : String(v);
}

/** Done: the status reads as `doneValue` (case-insensitive); a blank doneValue = any non-empty status. */
export function cellDone(v, doneValue) {
  const name = _norm(cellName(v));
  if (!name) return false;
  const want = _norm(doneValue);
  return want ? name === want : true;
}

const NODE_SEP = '|';
export const ptNodeId = (groupId, opKey) => String(groupId) + NODE_SEP + String(opKey);

/**
 * rows  -- the table rows in scope.
 * opt   -- { idOf(row), parentsOf(row) -> [id], isAssembly(row) | null, labelOf(row),
 *            ops: [{ key, stage, order?, orderState?(row), sent?(row), present(row), done(row) }] }   (ops in display
 *            order; orderState -> { state, unmapped } from the outgoing order's status, see orderStateOf; sent = the
 *            fallback where a table has no such status: the row is on an order. Both only read on order operations)
 * opt.skipRow(row) (round 6, optional): true = the row carries no operation (see below).
 * opt.skipHide (T2272, optional): a skipped ASSEMBLY is not a group -- its children move up a level.
 * isAssembly null = "a row that has children is an assembly"; with isAssembly given, a row
 * that has children STILL counts (the type field only adds the childless assemblies).
 */
export function buildProdTree(rows, opt) {
  const { idOf, parentsOf, labelOf, ops } = opt;
  const list = Array.isArray(rows) ? rows : [];
  const byId = new Map(list.map(r => [String(idOf(r)), r]));
  const parentOf = new Map();
  const hasKids = new Set();
  for (const r of list) {
    const id = String(idOf(r));
    const p = (parentsOf(r) || []).map(String).find(x => x !== id && byId.has(x));
    if (p != null) { parentOf.set(id, p); hasKids.add(p); }
  }
  // A row that HAS children is an assembly whatever its type says: on a real BOM some
  // parents carry no type at all, and their parts would otherwise be counted one level up.
  const isAsmRow = id => hasKids.has(id) || (opt.isAssembly ? !!opt.isAssembly(byId.get(id)) : false);
  // T2272 follow-up 2: opt.skipHide = a SKIPPED ASSEMBLY is no group at all -- its row is not
  // drawn as a card and its children hang one level up (the machine under a hall becomes the
  // top of its branch; parts directly under a top-level hall go to the loose group). The row
  // stays a member of the group above, carrying no operation like any skipped row, so nothing
  // is counted differently from the greyed mode: only the container disappears.
  const hidden = new Set();
  if (opt.skipHide && opt.skipRow) for (const id of byId.keys()) if (isAsmRow(id) && opt.skipRow(byId.get(id))) hidden.add(id);
  const isAsm = id => !hidden.has(id) && isAsmRow(id);

  // Nearest assembly strictly above `id` ('' = none). A cycle ends the walk.
  const asmAbove = (id) => {
    const seen = new Set([id]); let cur = parentOf.get(id);
    while (cur != null && !seen.has(cur)) { if (isAsm(cur)) return cur; seen.add(cur); cur = parentOf.get(cur); }
    return '';
  };

  const groups = new Map();
  const group = (gid) => {
    if (!groups.has(gid)) groups.set(gid, { id: gid, rowId: gid || null, label: gid ? labelOf(byId.get(gid)) : '', parent: null, children: [], depth: 0, nodes: [], members: 0 });
    return groups.get(gid);
  };
  const groupOfRow = new Map();
  const membersOf = new Map();   // T2250: gid -> row ids, so "what is below this assembly" does not walk the whole table
  for (const r of list) {
    const id = String(idOf(r));
    const gid = isAsm(id) ? id : asmAbove(id);
    groupOfRow.set(id, gid); group(gid).members += 1;
    if (!membersOf.has(gid)) membersOf.set(gid, []); membersOf.get(gid).push(id);
  }
  for (const g of groups.values()) {
    if (!g.id) continue;
    const up = asmAbove(g.id);
    if (up && groups.has(up)) { g.parent = up; groups.get(up).children.push(g.id); }
  }
  // Depth, and a guard: a group whose ancestor chain loops is promoted to a root.
  const roots = [];
  for (const g of groups.values()) {
    if (!g.id) continue;
    const seen = new Set([g.id]); let d = 0; let cur = g.parent; let loop = false;
    while (cur) { if (seen.has(cur)) { loop = true; break; } seen.add(cur); d += 1; cur = groups.get(cur).parent; }
    if (loop) { const p = groups.get(g.parent); if (p) p.children = p.children.filter(x => x !== g.id); g.parent = null; d = 0; }
    g.depth = d;
    if (!g.parent) roots.push(g.id);
  }

  // Nodes + per-row layers (operations present on the row, grouped by stage).
  const nodes = new Map();
  const edgeSet = new Set(); const edges = [];
  const addEdge = (a, b) => { if (a === b) return; const k = a + '>' + b; if (edgeSet.has(k)) return; edgeSet.add(k); edges.push([a, b]); nodes.get(b).preds.push(a); nodes.get(a).succs.push(b); };
  const layersOf = new Map();
  const rowOps = new Map();    // round 6: row id -> [{op, stage, done}] -- what THIS element carries
  for (const r of list) {
    const id = String(idOf(r)); const gid = groupOfRow.get(id);
    const layers = []; const mine = [];
    rowOps.set(id, mine);
    // Round 6: a row the setup skips ("Skip rows where", e.g. a standard part from own stock)
    // keeps its place in the hierarchy (its children still hang under it) but carries no
    // operation -- it is counted nowhere and nothing waits for it.
    const skipped = !!(opt.skipRow && opt.skipRow(r));
    ops.forEach((o, oi) => {
      if (skipped || !o.present(r)) return;
      mine.push({ op: o.key, stage: o.stage, done: !!o.done(r) });
      const nid = ptNodeId(gid, o.key);
      if (!nodes.has(nid)) nodes.set(nid, { id: nid, group: gid, op: o.key, opIndex: oi, stage: o.stage, order: !!o.order, total: 0, done: 0, ordered: 0, completed: 0, check: 0, problem: 0, rowState: {}, unmapped: [], rowIds: [], doneIds: [], preds: [], succs: [], status: 'waiting' });
      const n = nodes.get(nid); n.total += 1; n.rowIds.push(id);
      if (o.done(r)) { n.done += 1; n.doneIds.push(id); }
      else if (o.order) {
        // Not delivered: where the order stands. `completed` reads "ordered" on the chip
        // (it IS ordered) and is counted on its own for the "tick it" hint.
        const st = o.orderState ? o.orderState(r) : { state: o.sent && o.sent(r) ? 'ordered' : 'none', unmapped: [] };
        n.rowState[id] = st.state;
        if (st.state === 'ordered' || st.state === 'completed') n.ordered += 1;
        if (st.state === 'completed') n.completed += 1;
        if (st.state === 'check') n.check += 1;
        if (st.state === 'problem') n.problem += 1;
        for (const u of st.unmapped || []) if (!n.unmapped.includes(u)) n.unmapped.push(u);
      }
      const last = layers[layers.length - 1];
      if (last && last.stage === o.stage) last.ids.push(nid); else layers.push({ stage: o.stage, ids: [nid] });
    });
    layersOf.set(id, layers);
  }
  // T2272: an ASSEMBLY whose own row is skipped (e.g. "Technologia niewymagana": the hall the
  // machine stands in) is drawn as an empty, greyed container -- `skipped` says why it has no
  // operation, so the widget does not read it as "operations still to be assigned". Its
  // children are untouched: they are groups / members of their own.
  for (const g of groups.values()) g.skipped = !!(g.id && opt.skipRow && byId.has(g.id) && opt.skipRow(byId.get(g.id)));
  for (const n of nodes.values()) groups.get(n.group).nodes.push(n.id);
  for (const g of groups.values()) g.nodes.sort((a, b) => nodes.get(a).opIndex - nodes.get(b).opIndex);

  // 1. inside a row
  for (const layers of layersOf.values()) {
    for (let i = 0; i + 1 < layers.length; i++) for (const a of layers[i].ids) for (const b of layers[i + 1].ids) addEdge(a, b);
  }
  // 2. a part's last operation -> its assembly's first (only forward in stage)
  const entryOf = new Map();   // gid -> first-layer node ids of the head row
  for (const g of groups.values()) {
    const first = g.id ? (layersOf.get(g.id) || [])[0] : null;
    entryOf.set(g.id, first ? first.ids : []);
  }
  for (const [id, layers] of layersOf) {
    const gid = groupOfRow.get(id);
    if (!gid || id === gid || !layers.length) continue;
    const last = layers[layers.length - 1];
    for (const f of entryOf.get(gid)) if (last.stage < nodes.get(f).stage) for (const l of last.ids) addEdge(l, f);
  }
  // 3. merge: a group's sinks -> the first operation of the nearest assembly above that has one
  const sinks = new Map();
  for (const g of groups.values()) { g.sinks = g.nodes.filter(nid => nodes.get(nid).succs.length === 0); g.feeds = null; sinks.set(g.id, g.sinks); }
  for (const g of groups.values()) {
    let up = g.parent;
    while (up && !entryOf.get(up).length) up = groups.get(up).parent;
    if (!up) continue;
    g.feeds = up;
    for (const s of sinks.get(g.id)) for (const f of entryOf.get(up)) addEdge(s, f);
  }

  // Status. `done` first (rowBlockers asks the sinks of sub-assemblies for it), then
  // who can start: the rows of the node that nothing blocks (round 7).
  for (const n of nodes.values()) if (n.total > 0 && n.done >= n.total) n.status = 'done';
  const tree = { groups, nodes, rowOps, groupOfRow, membersOf };
  for (const n of nodes.values()) {
    n.startIds = [];
    if (n.status === 'done') continue;
    const fin = new Set(n.doneIds);
    if (!n.order) for (const id of n.rowIds) if (!fin.has(id) && rowBlockers(tree, id, n.op).length === 0) n.startIds.push(id);
    n.status = n.startIds.length ? 'ready' : n.done > 0 ? 'progress' : 'waiting';
  }

  // Roll-up per group over itself and everything below (what a collapsed card says).
  // ready = nodes that can start (never an order node); parts = the DISTINCT rows
  // behind them (what "8 parts can start" counts).
  const rollOf = (gid, seen) => {
    const g = groups.get(gid); const acc = { nodes: 0, done: 0, ready: 0, progress: 0, groups: 0, partIds: new Set() };
    for (const nid of g.nodes) {
      const n = nodes.get(nid); acc.nodes += 1;
      if (n.status === 'done') acc.done += 1;
      if (n.status === 'progress') acc.progress += 1;
      if (n.status === 'ready') { acc.ready += 1; for (const id of n.startIds) acc.partIds.add(id); }
    }
    for (const c of g.children) {
      if (seen.has(c)) continue; seen.add(c);
      const r = rollOf(c, seen); acc.nodes += r.nodes; acc.done += r.done; acc.ready += r.ready; acc.progress += r.progress; acc.groups += 1 + r.groups;
      for (const id of r.partIds) acc.partIds.add(id);
    }
    acc.parts = acc.partIds.size;
    g.roll = acc; return acc;
  };
  for (const r of roots) rollOf(r, new Set([r]));
  const loose = groups.get('');
  if (loose) { rollOf('', new Set([''])); if (loose.nodes.length) roots.push(''); }

  let ready = 0, done = 0;
  for (const n of nodes.values()) { if (n.status === 'ready') ready += 1; if (n.status === 'done') done += 1; }
  return { groups, roots, nodes, edges, rowOps, groupOfRow, membersOf, summary: { nodes: nodes.size, done, ready } };
}

/** Which groups start open: `depth` levels from the top (0 = roots only shown, closed). */
export function openToDepth(tree, depth) {
  const open = new Set();
  for (const g of tree.groups.values()) if (g.id && g.depth < depth && g.children.length) open.add(g.id);
  return open;
}

// --- T2243 round 2: the SIMPLE view -------------------------------------------
// One row per OPERATION, summed over every assembly that carries it, in the order
// of `opKeys` (the operation list). An operation nobody carries makes no row.
//   status: done (all rows done) | ready (at least one element of at least one
//           assembly can start it now) | progress | waiting
//   nodes:  the (assembly x operation) nodes behind the row, the ones that need
//           attention first: ready, in progress, waiting, done.
const PT_STATUS_RANK = { ready: 0, progress: 1, waiting: 2, done: 3 };
export function operationRows(tree, opKeys) {
  const by = new Map();
  for (const n of tree.nodes.values()) {
    if (!by.has(n.op)) by.set(n.op, { op: n.op, order: !!n.order, total: 0, done: 0, ordered: 0, check: 0, problem: 0, ready: 0, nodes: [] });
    const r = by.get(n.op);
    r.total += n.total; r.done += n.done; r.ordered += n.ordered || 0; r.check += n.check || 0; r.problem += n.problem || 0; r.nodes.push(n.id); if (n.status === 'ready') r.ready += 1;
  }
  const out = [];
  for (const k of opKeys) {
    const r = by.get(k);
    if (!r) continue;
    r.status = r.done >= r.total ? 'done' : r.ready > 0 ? 'ready' : r.done > 0 ? 'progress' : 'waiting';
    r.nodes.sort((a, b) => PT_STATUS_RANK[tree.nodes.get(a).status] - PT_STATUS_RANK[tree.nodes.get(b).status]);
    out.push(r);
  }
  return out;
}

/** What a node is still waiting for: its unfinished predecessors, as [{id, op, group}]. */
export function waitsFor(tree, nodeId) {
  const n = tree.nodes.get(nodeId);
  if (!n || n.status === 'done') return [];
  return n.preds.map(p => tree.nodes.get(p)).filter(p => p && p.status !== 'done').map(p => ({ id: p.id, op: p.op, group: p.group }));
}

// --- T2243 round 6: what ONE ELEMENT waits for ------------------------------------
// the maintainer: "I still don't know what an element waits for". The node-level answer above
// names every unfinished feeder of the (assembly x operation) node, which is true of
// the node and wrong for most of its rows: of five parts waiting for paint one waits
// for milling and another for drilling. So the reason is computed PER ROW, from what
// that row itself carries -- an operation the element does not have can never be named:
//   1. its own nearest earlier stage that is not finished (parallel ones together);
//   2. only for the head row of an assembly at its FIRST operation: the parts of the
//      assembly whose last operation (an earlier stage) is not finished, and the last
//      operations of the sub-assemblies that feed it (the merge) -- each with the row
//      or the group it belongs to, so the text can say "Spawanie (1.2.1)".
// [] = nothing blocks this element (it is done, or it can start).
// Returns [{ op, group, row, own }]: own = the element's own operation; row = the
// blocking row's id (null when the blocker is a whole sub-assembly's node).
export function rowBlockers(tree, rowId, opKey) {
  const id = String(rowId);
  const mine = (tree.rowOps && tree.rowOps.get(id)) || [];
  const me = mine.find(x => x.op === opKey);
  if (!me || me.done) return [];
  const gid = tree.groupOfRow.get(id);
  const before = mine.filter(x => x.stage < me.stage);
  const open = before.filter(x => !x.done);
  if (open.length) {
    const near = Math.max(...open.map(x => x.stage));
    return open.filter(x => x.stage === near).map(x => ({ op: x.op, group: gid, row: id, own: true }));
  }
  if (before.length || !gid || id !== gid) return [];
  return childBlockers(tree, gid, me.stage);
}

// T2250: what is still unfinished BELOW an assembly, for an operation of its own at
// `stage`: its parts whose last operation (an earlier stage) is not done, and the last
// operations of the sub-assemblies that feed it (the merge). Split out of rowBlockers so
// the data-quality hint (doneTooEarly) asks the same question in the same words.
function childBlockers(tree, gid, stage) {
  const out = [];
  const members = tree.membersOf ? (tree.membersOf.get(gid) || []) : [...tree.groupOfRow].filter(([, g]) => g === gid).map(([pid]) => pid);
  for (const pid of members) {
    if (pid === gid) continue;
    const ops = tree.rowOps.get(pid) || [];
    if (!ops.length) continue;
    const last = Math.max(...ops.map(x => x.stage));
    if (last >= stage) continue;
    for (const x of ops) if (x.stage === last && !x.done) out.push({ op: x.op, group: gid, row: pid, own: false });
  }
  for (const g of tree.groups.values()) {
    if (!g.id || g.feeds !== gid) continue;
    for (const nid of g.sinks) { const n = tree.nodes.get(nid); if (n.status !== 'done') out.push({ op: n.op, group: g.id, row: null, own: false }); }
  }
  return out;
}

/**
 * The same for a whole node (what a chip's tooltip and a Simple-view line say): its
 * unfinished rows, how many of them can start now, and the reasons of the rest merged
 * by operation + group. { open, canStart, waits: [{ op, group, own, rows: [id] }] }.
 */
export function nodeBlockers(tree, nodeId) {
  const n = tree.nodes.get(nodeId);
  const res = { open: 0, canStart: 0, waits: [] };
  if (!n) return res;
  const done = new Set(n.doneIds); const by = new Map();
  for (const id of n.rowIds) {
    if (done.has(id)) continue;
    res.open += 1;
    const b = rowBlockers(tree, id, n.op);
    if (!b.length) { res.canStart += 1; continue; }
    for (const x of b) {
      const k = x.op + '>' + x.group + (x.own ? '>own' : '');
      if (!by.has(k)) { by.set(k, { op: x.op, group: x.group, own: x.own, rows: [] }); res.waits.push(by.get(k)); }
      if (x.row != null && !by.get(k).rows.includes(x.row)) by.get(k).rows.push(x.row);
    }
  }
  return res;
}

// --- T2243 round 3: what an assembly is called -------------------------------------
// "<name> · <second>"; when the second part is empty the FALLBACK takes its place (a
// drawing number where the part name was never filled in), so a bare "1.4" never stands
// alone when the row has anything better to say.
export function assemblyLabel(first, second, fallback, lead = '') {   // T2250 round 2: `lead` = a field in front (Projekt -> "B02 · 1.3.1 · HEB")
  const t = v => String(v == null ? '' : v).replace(/\s+/g, ' ').trim();
  return [t(lead), t(first), t(second) || t(fallback)].filter(Boolean).join(' · ');
}

// --- T2250 round 6: a Simple-view line that stands for a GROUP -----------------------
// the maintainer read "1.1 · 24/24 delivered" under Zamówienie elementu as "assembly 1.1 is ordered",
// while 1.1 has no order -- the line sums its 24 elements. So such a line says it is a
// group, in words the setup owns (nothing fixed in code, only defaults):
//   template "in {name} · {count} {elements}" -> "in 1.1 · 24 elements".
// {name} = the assembly's name (the part that opens its record), {count} = the elements of
// the line, {elements} = the one / many word by count. Split around {name} so the name
// stays its own button. -> { before, after } (plain text on either side, trimmed).
export const PT_GROUP_TEXT = 'in {name} · {count} {elements}';
export const PT_ELEMENT_WORDS = ['element', 'elements'];
export const PT_SIMPLE_ROWS = ['group', 'elements'];
export function simpleRowsOf(v) { return PT_SIMPLE_ROWS.includes(v) ? v : 'group'; }
export function groupRowText(template, count, one, many) {
  const t = typeof template === 'string' && template.trim() ? template : PT_GROUP_TEXT;
  const word = count === 1 ? (String(one || '').trim() || PT_ELEMENT_WORDS[0]) : (String(many || '').trim() || PT_ELEMENT_WORDS[1]);
  const fill = s => s.replace(/\{count\}/g, String(count)).replace(/\{elements\}/g, word).replace(/\s+/g, ' ');
  const i = t.indexOf('{name}');
  if (i < 0) return { before: fill(t).trim(), after: '' };   // no {name}: the name follows the text
  return { before: fill(t.slice(0, i)).trim(), after: fill(t.slice(i + 6)).trim() };
}

/** The first file of an attachment cell that has a stored name, or null. */
export function firstAttachment(v) {
  const arr = Array.isArray(v) ? v : (v && typeof v === 'object' ? [v] : []);
  return arr.find(f => f && typeof f === 'object' && f.name) || null;
}

// --- T2250: "what can I do" across ALL projects --------------------------------------
// A worker who does ONE operation today ("I am milling") picks it and sees, for every
// project in scope, each element that still needs it: can it start NOW, or what does it
// wait for. Built on the same tree, the same rowBlockers, the same global order -- the
// rows of every project are simply folded into one tree (a BOM's parent links never
// cross projects, so the assemblies stay apart) and the top level is the PROJECT.
//
// Decision (T2250, taken without waiting -- Q1 in the ticket): with an operation picked,
// the list holds every element that CARRIES it and has it NOT DONE, not only those whose
// very next step it is. The maintainer's own example needs that: under "Frezowanie" he lists
// 1.1.1 "waiting for Spawanie" -- an element whose next step is welding. An element that
// waits says for what, one step deep: "Spawanie" and, when that step cannot start
// either, what IT waits for ("Spawanie -> 4 parts").
// With no operation picked the list is "what can start now" over every shop operation
// (orders are never "can start", round 7), one entry per element x operation.

/**
 * Where one element stands for one of its operations.
 * { state: 'done' | 'start' | 'order' | 'waiting', blockers: [rowBlockers], then: [rowBlockers of
 *   the first own blocker] }. `order` = an order operation not delivered yet (the widget
 *   says where the order stands; it never "can start").
 */
export function elementStep(tree, rowId, opKey) {
  const id = String(rowId);
  const mine = (tree.rowOps && tree.rowOps.get(id)) || [];
  const me = mine.find(x => x.op === opKey);
  if (!me) return null;
  if (me.done) return { state: 'done', blockers: [], then: [] };
  const n = tree.nodes.get(ptNodeId(tree.groupOfRow.get(id), opKey));
  const blockers = rowBlockers(tree, id, opKey);
  if (!blockers.length) return { state: n && n.order ? 'order' : 'start', blockers, then: [] };
  const own = blockers.find(b => b.own);
  const then = own ? rowBlockers(tree, id, own.op) : [];
  return { state: 'waiting', blockers, then };
}

/**
 * The data-quality hint: an assembly whose FIRST operation is ticked done while what is
 * below it is not (B02 1.2.1: Spawanie Gotowe, parts 92 %). A marker only -- nothing is
 * blocked by it and the tree keeps reading the tick as the truth.
 * Returns [{ op, blockers }] (empty for a part, or when everything below is done).
 */
export function doneTooEarly(tree, rowId) {
  const id = String(rowId);
  if (tree.groupOfRow.get(id) !== id) return [];
  const mine = (tree.rowOps && tree.rowOps.get(id)) || [];
  if (!mine.length) return [];
  const first = Math.min(...mine.map(x => x.stage));
  const done = mine.filter(x => x.stage === first && x.done);
  if (!done.length) return [];
  const below = childBlockers(tree, id, first);
  return below.length ? done.map(x => ({ op: x.op, blockers: below })) : [];
}

/**
 * The work list. opt = { op: key | '' (blank = everything that can start now),
 *   projectOf(rowId) -> text, sortOf(rowId) -> text (the element's number: sorted with
 *   numeric collation, so 1.10 comes after 1.9), shopOps: [keys] (the operations a blank
 *   filter may list -- orders left out by the caller), projectOrder: [project] (optional) }.
 * Returns { projects: [{ project, items: [{ rowId, op, state, blockers, then, warn }], start, waiting }],
 *   start, waiting } -- `start` first inside a project, then by number. A project with
 *   nothing to list is left out.
 */
export function workList(tree, opt) {
  // T2271: `status` (a PT_STATUS_TABS key) + `keep(rowId, opKey)` (the person filter) switch the
  // list to "every element x operation in that state" -- done ones included where the tab asks
  // for them. Without `status` the list is the T2250 one (open work, blank op = can start).
  const { op = '', projectOf = () => '', sortOf = id => id, shopOps = null, status = null, keep = null } = opt || {};
  const cmp = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
  const by = new Map();
  const push = (id, key, st) => {
    const p = String(projectOf(id) == null ? '' : projectOf(id));
    if (!by.has(p)) by.set(p, { project: p, items: [], start: 0, waiting: 0 });
    const g = by.get(p);
    g.items.push({ rowId: id, op: key, state: st.state, blockers: st.blockers, then: st.then, warn: doneTooEarly(tree, id) });
    if (st.state === 'start') g.start += 1; else if (st.state !== 'done') g.waiting += 1;
  };
  const allowed = shopOps ? new Set(shopOps) : null;
  for (const [id, mine] of tree.rowOps) {
    for (const x of mine) {
      if (status) {
        if ((op && x.op !== op) || (keep && !keep(id, x.op))) continue;
        if (!statusMatches(itemState(tree, id, x.op), status)) continue;
        push(id, x.op, elementStep(tree, id, x.op));
        continue;
      }
      if (op ? x.op !== op : (allowed && !allowed.has(x.op))) continue;
      const st = elementStep(tree, id, x.op);
      if (!st || st.state === 'done') continue;
      if (!op && st.state !== 'start') continue;
      push(id, x.op, st);
    }
  }
  const RANK = { start: 0, order: 1, waiting: 2, done: 3 };
  const projects = [...by.values()];
  for (const g of projects) g.items.sort((a, b) => (RANK[a.state] - RANK[b.state]) || cmp.compare(String(sortOf(a.rowId)), String(sortOf(b.rowId))) || cmp.compare(a.op, b.op));
  projects.sort((a, b) => (a.project === '') - (b.project === '') || cmp.compare(a.project, b.project));
  return { projects, start: projects.reduce((s, g) => s + g.start, 0), waiting: projects.reduce((s, g) => s + g.waiting, 0), items: projects.reduce((s, g) => s + g.items.length, 0) };
}

/** "<operation> wysłane"-style companions found BY NAME (T2250): the outgoing order's number. */
export function orderNoFieldByName(fields, opTitle, words) {
  const list = Array.isArray(fields) ? fields : []; const t = _fold(opTitle);
  const f = t ? list.find(x => _fold(x.title) === _fold(_word(words, 'number') + t)) : null;
  return f ? f.id : null;
}

// --- T2250 round 2: counters per operation -----------------------------------
// the maintainer (2026-11-21): "how much is waiting for me" at a glance -- per operation, counted
// in ELEMENTS (BOM rows), not in assembly x operation nodes. The counters are facts that
// may overlap (an element can start AND be on an outgoing order), not a partition --
// except start + waiting = not done. One list in the setup (typeConfig.counters, order =
// the order shown), the same for the page and for the record card.
//   start    -- nothing before it is unfinished, the operation is not (never an order:
//               an order operation is not shop work, round 7 / Q4)
//   waiting  -- not done and not "start" (an order not delivered is waiting)
//   done     -- done / total
//   pct      -- done of total, rounded
//   inOrder  -- not done and on an outgoing order: an order operation's own order state
//               (ordered / completed / to check / problem), for shop work the caller's
//               inOrder(rowId, opKey) (the "Numer / Status zamowienia <op>" fields)
//   check    -- ticked too early: the assembly's first operation is done while what is
//               below it is not (doneTooEarly, the data-quality hint)
// Written as [key, label, on, icon] tuples: a `key: '...'` literal would read to the builder
// mirror gate (test_builder_panel_mirror) as a setup key of every chapter importing this.
// T2250 round 5: the list drives the operation BAR's second line (every view). Defaults =
// what the maintainer's variant A shows: can start, waiting, ticked too early (only when > 0).
// Done / total moved off the bar by default -- the Simple rows always carry it. Each counter
// may carry its OWN label and icon (saved {key, on, label?, icon?}; the maintainer's addendum: the
// view is for any company, so no wording is fixed in code -- these are only defaults).
// T2323: `label` here is the ENGLISH default, read by the setup panel; the widget shows the
// i18n word (common prodTree.counter.<key>) unless the designer wrote one (counterList `custom`).
export const PT_COUNTERS = [
  ['start', 'Can start', true, 'Play'],
  ['waiting', 'Waiting', true, 'Hourglass'],
  ['done', 'Done / total', false, 'CheckCheck'],
  ['pct', 'Percent', false, 'Percent'],
  ['inOrder', 'In order', false, 'Truck'],
  ['check', 'Ticked too early', true, 'TriangleAlert'],
].map(([key, label, on, icon]) => ({ key, label, on, icon, defaultLabel: label, defaultIcon: icon }));
const PT_COUNTER_KEYS = new Set(PT_COUNTERS.map(c => c.key));

/** The setup's counter list, normalised: saved ones first in their order, unknown keys
 *  dropped, a counter never saved appended with its default. A saved label / icon wins
 *  over the default. [{ key, label, on, icon, defaultLabel, defaultIcon, custom? }] */
export function counterList(saved) {
  const out = []; const seen = new Set();
  for (const s of Array.isArray(saved) ? saved : []) {
    const k = s && s.key;
    if (!PT_COUNTER_KEYS.has(k) || seen.has(k)) continue;
    const label = typeof s.label === 'string' && s.label.trim() ? s.label.trim() : null;
    const icon = typeof s.icon === 'string' && s.icon ? s.icon : null;
    seen.add(k); out.push({ ...PT_COUNTERS.find(c => c.key === k), on: !!s.on, ...(label ? { label, custom: true } : {}), ...(icon ? { icon } : {}) });   // T2323: custom = the designer's own words (never translated)
  }
  for (const c of PT_COUNTERS) if (!seen.has(c.key)) out.push({ ...c });
  return out;
}

const PT_IN_ORDER_STATES = new Set(['ordered', 'completed', 'check', 'problem']);
/** Map opKey -> { start, waiting, done, total, pct, inOrder, check }. opt = { inOrder(rowId, opKey) } */
export function operationCounts(tree, opt) {
  const inOrderOf = (opt && opt.inOrder) || null;
  const keep = (opt && opt.keep) || null;   // T2271: only the pairs the person filter admits
  const out = new Map();
  const of = k => { if (!out.has(k)) out.set(k, { start: 0, waiting: 0, done: 0, total: 0, pct: 0, inOrder: 0, check: 0 }); return out.get(k); };
  for (const [id, mine] of tree.rowOps) {
    for (const x of mine) {
      if (keep && !keep(id, x.op)) continue;
      const c = of(x.op); c.total += 1;
      if (x.done) { c.done += 1; continue; }
      const st = elementStep(tree, id, x.op);
      if (st && st.state === 'start') c.start += 1; else c.waiting += 1;
      const n = tree.nodes.get(ptNodeId(tree.groupOfRow.get(id), x.op));
      if (n && n.order ? PT_IN_ORDER_STATES.has(n.rowState[id]) : !!(inOrderOf && inOrderOf(id, x.op))) c.inOrder += 1;
    }
    for (const w of doneTooEarly(tree, id)) if (!keep || keep(id, w.op)) of(w.op).check += 1;
  }
  for (const c of out.values()) c.pct = c.total ? Math.round((c.done / c.total) * 100) : 0;
  return out;
}


// --- T2271: who does an operation, and where ONE element x operation stands ----------
// the maintainer 2026-11-23: an in-house operation gets a PERSON column next to it in the BOM (a link
// to the people table, several allowed). The tree reads it BY NAME like the order fields --
// "<prefix><operation>", prefix "Person - " by default and a setting (typeConfig.personPrefix);
// the setup's own pick (operations[].personFieldId) wins. An operation without such a field
// has nobody to filter on (bought-in work) and drops out while a person is chosen.
// T2271 round 2: the person filter's words (setup personLabels overrides each).
export const PT_PERSON_WORDS = { filter: 'Person', me: 'Me', none: 'Unassigned' };
export const PT_PERSON_WORD_KEYS = ['filter', 'me', 'none'];
export const PT_PERSON_PREFIX = 'Person - ';
export function personFieldByName(fields, opTitle, prefix) {
  const list = Array.isArray(fields) ? fields : [];
  const t = _fold((typeof prefix === 'string' && prefix ? prefix : PT_PERSON_PREFIX) + String(opTitle == null ? '' : opTitle));
  const f = list.find(x => _fold(x.title) === t);
  return f ? f.id : null;
}
/** The row ids a link cell points at, as strings ([] for empty). */
export function linkIds(v) {
  const arr = Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
  return arr.map(x => (x && typeof x === 'object' ? x.id : x)).filter(x => x != null && x !== '').map(String);
}
/**
 * The person filter. who: '' (everyone) | 'none' (nobody assigned) | a people-table row id.
 * ids = linkIds of the operation's person cell; hasField = the operation HAS a person field.
 */
export function personMatches(who, ids, hasField) {
  if (!who) return true;
  if (!hasField) return false;
  if (who === 'none') return !ids.length;
  return ids.includes(String(who));
}

// The status tabs that replace the passive legend (and "Only what can start"): one state per
// element x operation, the SAME words the legend used. [key, label, icon]; `all` = no filter.
// `problem` = a problem with the order OR a step ticked done too early (the warning triangle
// on an operation tab) -- both are "something is wrong here", and the second is what the maintainer
// could not find: a ticked element is done, so no other tab ever listed it.
// T2323: `label` = the English default (setup panel); on screen prodTree.tab.<key>, statusLabels winning.
export const PT_STATUS_TABS = [
  ['all', 'All', 'LayoutList'],
  ['start', 'Can start', 'Play'],
  ['waiting', 'Waiting', 'Hourglass'],
  ['ordered', 'Ordered', 'Truck'],
  ['check', 'Delivered, to check', 'PackageCheck'],
  ['problem', 'Problem', 'TriangleAlert'],
  ['done', 'Done', 'CheckCheck'],
].map(([key, label, icon]) => ({ key, label, icon }));
export const PT_STATUS_KEYS = new Set(PT_STATUS_TABS.map(t => t.key));
export const PT_DEFAULT_STATUS = 'start';
export function statusTabOf(v, fallback) { return PT_STATUS_KEYS.has(v) ? v : (PT_STATUS_KEYS.has(fallback) ? fallback : PT_DEFAULT_STATUS); }

/**
 * One element x operation: { status: start | waiting | ordered | check | problem | done, warn }
 * (null when the row does not carry the operation). An ORDER not delivered reads its order
 * state (not ordered = waiting); `warn` = ticked done while what is below is not (doneTooEarly).
 */
export function itemState(tree, rowId, opKey) {
  const id = String(rowId);
  const mine = (tree.rowOps && tree.rowOps.get(id)) || [];
  const me = mine.find(x => x.op === opKey);
  if (!me) return null;
  if (me.done) return { status: 'done', warn: doneTooEarly(tree, id).some(w => w.op === opKey) };
  const n = tree.nodes.get(ptNodeId(tree.groupOfRow.get(id), opKey));
  if (n && n.order) {
    const s = n.rowState[id];
    return { status: s === 'problem' ? 'problem' : s === 'check' ? 'check' : (s === 'ordered' || s === 'completed') ? 'ordered' : 'waiting', warn: false };
  }
  return { status: rowBlockers(tree, id, opKey).length ? 'waiting' : 'start', warn: false };
}
export function statusMatches(st, tab) {
  if (!st) return false;
  if (!tab || tab === 'all') return true;
  if (tab === 'problem') return st.status === 'problem' || !!st.warn;
  return st.status === tab;
}
/** Elements x operations per status tab, over the pairs `keep(rowId, opKey)` admits. */
export function statusCounts(tree, keep) {
  const out = Object.fromEntries(PT_STATUS_TABS.map(t => [t.key, 0]));
  for (const [id, mine] of tree.rowOps) {
    for (const x of mine) {
      if (keep && !keep(id, x.op)) continue;
      const st = itemState(tree, id, x.op);
      out.all += 1;
      for (const t of PT_STATUS_TABS) if (t.key !== 'all' && statusMatches(st, t.key)) out[t.key] += 1;
    }
  }
  return out;
}
/** Does a node hold at least one element x operation `pass(rowId, opKey)` admits? */
export function nodePasses(n, pass) { return !pass || n.rowIds.some(id => pass(id, n.op)); }
/** The groups that hold a passing node, and every group above one (the path down to it). */
export function groupsWhere(tree, pass) {
  if (!tree || !pass) return null;
  const out = new Set();
  for (const n of tree.nodes.values()) {
    if (!nodePasses(n, pass)) continue;
    let g = n.group;
    while (g != null && !out.has(g)) { out.add(g); g = tree.groups.get(g)?.parent ?? null; }
  }
  return out;
}

/** T2250 round 5: the groups an operation reaches -- every group holding a node of `op`, and
 *  every group above one (so the tree keeps its path down to it). null for no operation. */
export function groupsWithOp(tree, op) {
  if (!tree || !op) return null;
  const out = new Set();
  for (const n of tree.nodes.values()) {
    if (n.op !== op) continue;
    let g = n.group;
    while (g != null && !out.has(g)) { out.add(g); g = tree.groups.get(g)?.parent ?? null; }
  }
  return out;
}
