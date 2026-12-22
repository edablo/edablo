// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/dependencyGraph.js -- T1319: the dependency ladder, pure.
// Zero React/DOM so frontend/scripts/test_timeline_deps.cjs can run it in node.
// A "Depends on" cell is the panel's link shape [{id, value}]; each record lists
// its PREDECESSORS. Everything here is keyed by String(rowId).

const idOf = (r) => { const v = r?.Id ?? r?.id; return v == null ? null : String(v); };
const linkIds = (cell) => (Array.isArray(cell) ? cell : []).map((x) => (x && typeof x === 'object' ? x.id : x)).filter((v) => v != null).map(String);

// {predecessorId -> [successorId]}  (who waits on whom)
export function buildSuccessors(rows, dependsTitle) {
  const succ = new Map();
  if (!dependsTitle) return succ;
  for (const r of rows || []) {
    const rid = idOf(r); if (rid == null) continue;
    for (const pid of linkIds(r[dependsTitle])) {
      if (!succ.has(pid)) succ.set(pid, []);
      succ.get(pid).push(rid);
    }
  }
  return succ;
}

// {successorId -> [predecessorId]}  (the arrows to draw INTO each bar)
export function buildPredecessors(rows, dependsTitle) {
  const pred = new Map();
  if (!dependsTitle) return pred;
  for (const r of rows || []) {
    const rid = idOf(r); if (rid == null) continue;
    const ids = linkIds(r[dependsTitle]);
    if (ids.length) pred.set(rid, ids);
  }
  return pred;
}

// Breadth-first closure from rootId over an adjacency map, root excluded, each
// node once -- a cycle is simply not re-entered. `cap` bounds a runaway graph.
export function chainFrom(adj, rootId, cap = 500) {
  const root = String(rootId);
  const out = [], seen = new Set([root]), queue = [root];
  while (queue.length) {
    const cur = queue.shift();
    for (const n of adj.get(cur) || []) {
      if (seen.has(n)) continue;
      seen.add(n); out.push(n); queue.push(n);
      if (out.length >= cap) return out;
    }
  }
  return out;
}

// Which dependents move with a root shifted by `days`, per cascade mode.
// Mirrors backend/router_timeline.plan_shift: 'push' moves them only when the
// root moved LATER (gaps kept, never pulled earlier); 'rigid' both ways.
export function dependentsToShift(succ, rootId, days, mode) {
  if (mode !== 'push' && mode !== 'rigid') return [];
  if (!days || (mode === 'push' && days < 0)) return [];
  return chainFrom(succ, rootId);
}

// Right-angle connector from a predecessor's right edge (x1,y1) to a
// successor's left edge (x2,y2): out `stub` px, down/up, in. When the successor
// starts LEFT of the predecessor's end (overlap / bad data) the elbow routes
// around below the rows instead of cutting back through the bars.
export function connectorPath(x1, y1, x2, y2, stub = 8, rowH = 36) {
  const r = (n) => Math.round(n * 10) / 10;
  if (x2 - x1 >= stub) {
    const mx = r(x1 + Math.max(stub, (x2 - x1) / 2));
    return `M${r(x1)},${r(y1)} H${mx} V${r(y2)} H${r(x2)}`;
  }
  const dy = y2 >= y1 ? rowH / 2 : -rowH / 2;
  return `M${r(x1)},${r(y1)} H${r(x1 + stub)} V${r(y1 + dy)} H${r(x2 - stub)} V${r(y2)} H${r(x2)}`;
}

// T1585: the arrow layout moved here from index.jsx -- it is dependency work, its two
// helpers already live in this file, and index.jsx was at its size cap with no room for
// the User Filters chapter every other view type already honours. Pure: seven values in,
// a list of {key, d, hot} out, no state and no React.
export function buildArrows({ dependsTitle, plotW, preds, succ, renderRows, rowPx, hoverId }) {
    if (!dependsTitle || !plotW || !preds.size) return [];
    const pos = new Map();
    for (const r of renderRows) {
      if (r.kind !== 'bar') continue;
      const id = String(r.b.row.Id ?? r.b.row.id);
      pos.set(id, { x1: (r.b.g.leftPct / 100) * plotW, x2: ((r.b.g.leftPct + r.b.g.widthPct) / 100) * plotW, y: r.top + rowPx / 2 });
    }
    const hot = new Set();
    if (hoverId) { hot.add(hoverId); for (const id of chainFrom(succ, hoverId)) hot.add(id); for (const id of chainFrom(preds, hoverId)) hot.add(id); }
    const out = [];
    for (const [sid, pids] of preds) {
      const sp = pos.get(sid); if (!sp) continue;
      for (const pid of pids) {
        const pp = pos.get(pid); if (!pp) continue;   // predecessor outside the window / collapsed: no arrow
        out.push({ key: pid + '>' + sid, d: connectorPath(pp.x2, pp.y, sp.x1, sp.y, 8, rowPx), hot: hot.has(sid) && hot.has(pid) });
      }
    }
    return out;
}
