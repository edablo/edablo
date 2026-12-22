// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/stepMeasure.js
// T116-S10: framework-free snap/measure helpers for the STEP 3D viewer — mirrors
// measure.js (DXF) so the geometry logic stays testable in isolation. The viewer
// feeds occt feature-edge line objects in; this returns the snap index (edge
// segments + detected circle centres) and the measurement number formatting.

import * as THREE from 'three';

export const SNAP_TYPES = [
  { id: 'vertex', label: 'Vertex' },
  { id: 'midpoint', label: 'Midpoint' },
  { id: 'center', label: 'Centre' },
  { id: 'edge', label: 'Edge' },
];

// Marker/chip tint per snap type (visual feedback for the hit type).
export const SNAP_COLORS = {
  vertex: 0xffb020, midpoint: 0x34d399, center: 0x22d3ee, edge: 0xf59e0b, surface: 0x9ca3af,
};

// Crease/silhouette threshold of the feature-edge overlay, in degrees (edges between
// faces bent more than this are drawn; facets of a smooth surface are not). Shared by
// StepView (mesh formats, main thread) and occtWorker (STEP, off the main thread). [T2235]
export const EDGE_ANGLE = 20;

export const DEFAULT_SNAP = { vertex: true, midpoint: false, center: true, edge: true };

// mm number + full mm label. T2200: rounded to 0.001 at most, trailing zeros
// stripped, residue reads as 0 — same rule as the DXF label (measure.js).
export const fmtNum = (v) => {
  const r = Math.round(v * 1000) / 1000;
  return r === 0 ? '0' : r.toFixed(3).replace(/\.?0+$/, '');
};
export const fmtMm = (v) => `${fmtNum(v)} mm`;

// Flatten every LineSegments geometry into world-space segment pairs. occt output
// is absolute (the groups sit at the origin → local == world coordinates).
export function collectEdgeSegments(edgeObjects) {
  const segments = [];
  for (const obj of edgeObjects) {
    const pos = obj.geometry?.attributes?.position;
    if (!pos) continue;
    for (let i = 0; i + 1 < pos.count; i += 2) {
      segments.push([
        new THREE.Vector3().fromBufferAttribute(pos, i),
        new THREE.Vector3().fromBufferAttribute(pos, i + 1),
      ]);
    }
  }
  return segments;
}

// Detect circular feature-edge loops (holes / rims) → their centres. Walk only
// degree-2 chains: a clean hole ring is all degree-2, while a box corner (3+ edges
// meeting) is degree-3+ and is skipped → no false centres on straight geometry.
export function detectCircleCenters(segments) {
  const key = (v) => `${Math.round(v.x * 1e3)}_${Math.round(v.y * 1e3)}_${Math.round(v.z * 1e3)}`;
  const nodes = new Map();
  const node = (v) => {
    const k = key(v);
    let n = nodes.get(k);
    if (!n) { n = { point: v.clone(), nbrs: new Set() }; nodes.set(k, n); }
    return n;
  };
  for (const [a, b] of segments) {
    if (key(a) === key(b)) continue;
    node(a).nbrs.add(key(b));
    node(b).nbrs.add(key(a));
  }
  const visited = new Set();
  const centers = [];
  for (const [start, sNode] of nodes) {
    if (visited.has(start) || sNode.nbrs.size !== 2) continue;
    const loop = [];
    let cur = start, prev = null, closed = false;
    for (let i = 0; i < 100000; i++) {
      const n = nodes.get(cur);
      if (!n || n.nbrs.size !== 2) break;
      visited.add(cur);
      loop.push(n.point);
      const [x, y] = [...n.nbrs];
      const nxt = x === prev ? y : x;
      prev = cur; cur = nxt;
      if (cur === start) { closed = true; break; }
    }
    if (!closed || loop.length < 6) continue;
    const c = new THREE.Vector3();
    loop.forEach((p) => c.add(p));
    c.multiplyScalar(1 / loop.length);
    const rs = loop.map((p) => p.distanceTo(c));
    const rmean = rs.reduce((s, r) => s + r, 0) / rs.length;
    const maxDev = Math.max(...rs.map((r) => Math.abs(r - rmean)));
    // near-constant radius ⇒ a circle; loose 8% tolerance for coarse tessellation
    if (rmean > 1e-6 && maxDev / rmean < 0.08) centers.push({ point: c, radius: rmean });
  }
  return centers;
}
