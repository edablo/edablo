// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/graphLayout.js — T21 S8 (read-only graph canvas).
//
// Pure structure + layout: project a workflow (Baserow nodes[] + `graph`
// adjacency) onto React Flow inputs. NO React, NO presentation — the component
// (GraphView.jsx) attaches labels/icons/colours afterwards, which keeps this
// unit-testable with plain node (frontend/scripts/test_graph_layout.cjs).
//
// Shape of the tree is constrained by the editor's own model: one trigger and
// a linear spine of unconditional actions. A router is TERMINAL FOR ITS OWN
// CONTAINER and its branches never rejoin — but a container is the spine OR
// any loop body (T1056 S2), so a workflow holds one router per container, not
// one router. That still makes a deterministic columnar layout enough — no
// dagre/elk. A sequence runs top-down in its own column; each router branch
// (edges in service order, then the default/else lane) fans into its own
// column below that router; branches with no actions get a GHOST placeholder
// node so an empty branch is still visible structure, like n8n's stub slots.
//
// Edge ids are ALWAYS `${parentId}->${childId}` — the exact key format of
// runTrace.takenEdges — so the run overlay can test membership directly.
import { nodeKind, chainFrom, iterChildren } from './editorSerde';

// Grid metrics (exported so the node component renders at the width the
// layout reserved, and the test can assert column maths against them).
export const NODE_W = 200;
export const GAP_X = 44;
export const ROW_H = 118;
export const COL_W = NODE_W + GAP_X;
// T144 S7 — how far a loop's body is indented from its iterator's column.
// Small enough to keep clear of the next branch lane (COL_W apart), big
// enough to read as "inside the loop".
export const ITER_INDENT = GAP_X + 24;

function edge(source, target, label, isElse) {
  return {
    id: String(source) + '->' + String(target),
    source: String(source),
    target: String(target),
    label: label || '',
    isElse: !!isElse,
  };
}

// A lane's edge label: the branch name if given, 'Otherwise' for an unnamed
// default lane (mirrors the list editor's wording).
function laneLabel(lane) {
  return lane.label || (lane.isElse ? 'Otherwise' : '');
}

// buildFlow(nodes, graph) -> { rfNodes, rfEdges }
//   rfNodes: [{ id, position:{x,y}, ghost?, elseGhost? }]  (ids are strings;
//            ghost ids are 'ghost-<edgeUid>' / 'ghost-else', never in `nodes`)
//   rfEdges: [{ id:'p->c', source, target, label, isElse }]
export function buildFlow(nodes, graph) {
  const g = graph || {};
  const list = Array.isArray(nodes) ? nodes : [];
  const byId = Object.fromEntries(list.map(n => [String(n.id), n]));
  const rfNodes = [];
  const rfEdges = [];
  let maxX = 0;
  const rootId = g['0'];
  if (rootId == null || !byId[String(rootId)]) return { rfNodes, rfEdges };

  // T144 S7 — place one SEQUENCE (a spine or a router lane) at column x
  // starting at row-y `y`. Iterators inside the sequence indent their loop
  // body one sub-column right and CONSUME rows, pushing the rest of the
  // sequence down — so nothing ever overlaps. Returns the y AFTER the
  // sequence. `firstEdge` labels the entry edge (router lanes).
  function placeSeq(ids, x, y, prevId, firstEdge, depth) {
    for (let j = 0; j < ids.length; j++) {
      const id = ids[j];
      const at = { id: String(id), position: { x, y } };
      rfNodes.push(at);
      if (prevId != null) {
        const f = j === 0 ? firstEdge : null;
        rfEdges.push(edge(prevId, id, f ? f.label : '', f ? f.isElse : false));
      }
      prevId = id;
      y += ROW_H;
      const n = byId[String(id)];
      // T1056 S2 — a router CLOSES its container: fan its lanes here and stop.
      // Stopping matters twice. The lanes are drawn wherever the router sits
      // (spine or loop body), and the caller's `ids` may run PAST the router:
      // chainFrom(…, '') walks straight through it into its own else lane, so
      // continuing would draw those nodes a second time in the wrong column.
      if (nodeKind(n && n.type) === 'router' && depth < 4) {
        return placeRouterLanes(id, x, y, depth + 1);
      }
      if (nodeKind(n && n.type) === 'iter' && depth < 4) {
        const kids = iterChildren(g, id);
        const ix = x + ITER_INDENT;
        if (kids.length === 0) {
          const gid = 'ghost-iter-' + String(id);
          rfNodes.push({ id: gid, position: { x: ix, y }, ghost: true, iterGhost: true });
          rfEdges.push({ ...edge(id, gid, 'for each', false), isIter: true });
          y += ROW_H;
        } else {
          const before = y;
          y = placeSeq(kids, ix, y, null, null, depth + 1);
          rfEdges.push({ ...edge(id, kids[0], 'for each', false), isIter: true });
          if (y === before) y = before + ROW_H;   // paranoia: never stall
        }
        at.after = y;   // T2494: where the next step of this column goes: below the whole body
      }
    }
    return y;
  }

  // T1056 S2 — one router's branch lanes, at COL_W steps either side of the
  // column the router sits in. Extracted from the old spine-only block so a
  // router inside a loop body draws exactly like one on the spine; returns the
  // y after the deepest lane.
  function placeRouterLanes(routerId, x, y, depth) {
    const svc = (byId[String(routerId)] && byId[String(routerId)].service) || {};
    const svcEdges = Array.isArray(svc.edges) ? svc.edges : [];
    const lanes = svcEdges.map(e => ({
      key: String(e.uid), label: e.label || '', isElse: false,
      chain: chainFrom(g, routerId, e.uid),
    }));
    lanes.push({
      key: '', label: svc.default_edge_label || '', isElse: true,
      chain: chainFrom(g, routerId, ''),
    });
    const B = lanes.length;
    let endY = y;
    lanes.forEach((lane, i) => {
      const lx = x + (i - (B - 1) / 2) * COL_W;
      if (Math.abs(lx) > maxX) maxX = Math.abs(lx);
      if (lane.chain.length === 0) {
        // Ghost ids stay keyed by the ROUTER as well as the lane: two routers
        // in one workflow would otherwise collide on 'ghost-else'.
        const gid = 'ghost-' + (lane.isElse ? 'else-' + String(routerId) : lane.key);
        rfNodes.push({ id: gid, position: { x: lx, y }, ghost: true, elseGhost: lane.isElse });
        rfEdges.push(edge(routerId, gid, laneLabel(lane), lane.isElse));
        if (y + ROW_H > endY) endY = y + ROW_H;
        return;
      }
      const laneEnd = placeSeq(lane.chain, lx, y, routerId, { label: laneLabel(lane), isElse: lane.isElse }, depth);
      if (laneEnd > endY) endY = laneEnd;
    });
    return endY;
  }

  // The whole tree is one sequence walked from the trigger: placeSeq stops at a
  // router and hands over to placeRouterLanes, which is why the spine no longer
  // needs its own cut-and-fan block (T1056 S2 — that block could only ever see
  // the spine's router). chainFrom walks THROUGH a router into its else lane;
  // placeSeq discards that tail rather than drawing it twice.
  placeSeq([rootId, ...chainFrom(g, rootId, '')], 0, 0, null, null, 0);

  // Defensive: nodes the walk never reached (shouldn't happen — the engine
  // keeps the graph connected — but an orphan must not silently vanish from a
  // read-only surface). Stack them in an extra column on the far right.
  const placed = new Set(rfNodes.map(n => n.id));
  let oy = 0;
  for (const n of list) {
    const id = String(n.id);
    if (placed.has(id)) continue;
    rfNodes.push({ id, position: { x: maxX + COL_W, y: oy }, orphan: true });
    oy += ROW_H;
  }

  return { rfNodes, rfEdges };
}
