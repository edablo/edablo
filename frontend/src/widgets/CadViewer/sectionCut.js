// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/sectionCut.js
// T2600: the cut face of ONE body, worked out from its triangles. No scene, no camera: arrays in,
// arrays out, so it is tested in plain node (frontend/scripts/test_section_cut.cjs).
//
//   crossings()  every triangle the plane passes through -> one segment, in plane coordinates
//   loops()      segments -> closed outlines, or null when they do not close
//   fill()       outlines -> triangles, holes left open
//
// A body whose outline does not close (a hole in the mesh) gives null: nothing is drawn, the cut
// stays open as before. The same when the triangles do not add up to the area of the outline.

import { ShapeUtils, Vector2 } from 'three';

const min = (a) => a.reduce((x, y) => (y < x ? y : x), Infinity);
const max = (a) => a.reduce((x, y) => (y > x ? y : x), -Infinity);

let sideBuf = new Uint8Array(0);

/** Segments of the cut, [u1,v1,u2,v2, ...], in the two axes other than `axis`. `matrix` (16
 *  numbers, column by column) places the body; null = already in place. The direction of a
 *  segment follows the direction of its triangle, so a hole runs the other way than an outside.
 *  Added to `out`, which is returned. */
export function crossings({ position, index, matrix }, axis, pos, out = []) {
  const nv = position.length / 3;
  if (sideBuf.length < nv) sideBuf = new Uint8Array(nv);
  const side = sideBuf;
  const m = matrix;
  // distance to the plane, straight from the body's own coordinates
  const [A, B, C, D] = m ? [m[axis], m[axis + 4], m[axis + 8], m[axis + 12] - pos]
    : [axis === 0 ? 1 : 0, axis === 1 ? 1 : 0, axis === 2 ? 1 : 0, -pos];
  const dist = (i) => A * position[i * 3] + B * position[i * 3 + 1] + C * position[i * 3 + 2] + D;
  for (let i = 0; i < nv; i++) side[i] = dist(i) > 0 ? 1 : 0;

  const ua = (axis + 1) % 3, va = (axis + 2) % 3;
  const point = (i, j) => {
    // always from the same end, so two triangles that share the edge get the same point to the bit
    let a = i * 3, b = j * 3;
    const d = position[a] - position[b] || position[a + 1] - position[b + 1] || position[a + 2] - position[b + 2];
    if (d > 0) { const t = a; a = b; b = t; }
    const da = dist(a / 3), t = da / (da - dist(b / 3));
    const x = position[a] + (position[b] - position[a]) * t;
    const y = position[a + 1] + (position[b + 1] - position[a + 1]) * t;
    const z = position[a + 2] + (position[b + 2] - position[a + 2]) * t;
    if (m) out.push(m[ua] * x + m[ua + 4] * y + m[ua + 8] * z + m[ua + 12], m[va] * x + m[va + 4] * y + m[va + 8] * z + m[va + 12]);
    else { const p = [x, y, z]; out.push(p[ua], p[va]); }
  };
  const n = index ? index.length : nv;
  for (let k = 0; k + 2 < n; k += 3) {
    const a = index ? index[k] : k, b = index ? index[k + 1] : k + 1, c = index ? index[k + 2] : k + 2;
    const s = side[a] + side[b] + side[c];
    if (s === 0 || s === 3) continue;
    // the corner alone on its side, then the other two in the order of the triangle
    const lone = s === 1 ? 1 : 0;
    const [p, q, r] = side[a] === lone ? [a, b, c] : side[b] === lone ? [b, c, a] : [c, a, b];
    if (lone) { point(p, q); point(p, r); } else { point(p, r); point(p, q); }
  }
  return out;
}

/** Closed outlines [[u,v], ...] (first point not repeated) or null when an end is left over.
 *  `tol`: points nearer than this are one point (faces of a STEP body are meshed one by one). */
export function loops(segs, tol) {
  const pts = [];
  const byKey = new Map();
  const cell = tol / 64;
  const node = (u, v) => {
    const k = `${Math.round(u / cell)},${Math.round(v / cell)}`;
    let i = byKey.get(k);
    if (i === undefined) { i = pts.length; pts.push([u, v]); byKey.set(k, i); }
    return i;
  };
  const ends = [];
  const degree = [];
  for (let i = 0; i < segs.length; i += 4) {
    const a = node(segs[i], segs[i + 1]), b = node(segs[i + 2], segs[i + 3]);
    if (a === b) continue;
    ends.push(a, b);
    degree[a] = (degree[a] || 0) + 1; degree[b] = (degree[b] || 0) + 1;
  }
  const join = joinLooseEnds(pts, degree, tol);
  if (!join) return null;

  // walk: each segment once; a point met again closes a loop of its own (two outlines that touch)
  const at = new Map();
  const used = new Uint8Array(ends.length / 2);
  const add = (p, s) => { const l = at.get(p); if (l) l.push(s); else at.set(p, [s]); };
  for (let s = 0; s < used.length; s++) {
    const a = join[ends[s * 2]] ?? ends[s * 2], b = join[ends[s * 2 + 1]] ?? ends[s * 2 + 1];
    ends[s * 2] = a; ends[s * 2 + 1] = b;
    if (a === b) { used[s] = 1; continue; }
    add(a, s); add(b, s);
  }
  const take = (p) => {
    const l = at.get(p);
    let back = -1;
    for (let i = l.length - 1; i >= 0; i--) {
      if (used[l[i]]) { l.splice(i, 1); continue; }
      if (ends[l[i] * 2] === p) { used[l[i]] = 1; return [ends[l[i] * 2 + 1], 1]; }
      back = l[i];
    }
    if (back < 0) return null;
    used[back] = 1;
    return [ends[back * 2], -1];
  };
  const out = [];
  for (let s = 0; s < used.length; s++) {
    if (used[s]) continue;
    const start = ends[s * 2];
    const path = [start], turns = [0], where = new Map([[start, 0]]);
    for (let p = start; ;) {
      const step = take(p);
      if (!step) { if (path.length > 1) return null; break; }
      const [next, dir] = step;
      const i = where.get(next);
      if (i === undefined) { where.set(next, path.length); path.push(next); turns.push(dir); p = next; continue; }
      let along = dir;
      for (let k = i + 1; k < path.length; k++) along += turns[k];
      const ring = path.slice(i).map((k) => pts[k]);
      for (let k = i + 1; k < path.length; k++) where.delete(path[k]);
      // `along`: how many of its segments run the way the loop was walked (all, or none, in a sound mesh)
      if (ring.length > 2) out.push({ ring, dir: Math.sign(along), sound: Math.abs(along) === ring.length });
      path.length = i + 1; turns.length = i + 1;
      p = next;
    }
  }
  return out;
}

/** Ends that meet nothing are joined to the nearest other such end within `tol`: {point: point},
 *  or null when one is left over. */
function joinLooseEnds(pts, degree, tol) {
  const join = {};
  const grid = new Map();
  let open = 0;
  const cellOf = (p) => [Math.floor(p[0] / tol), Math.floor(p[1] / tol)];
  for (let i = 0; i < pts.length; i++) {
    if (!(degree[i] % 2)) continue;
    const [cu, cv] = cellOf(pts[i]);
    let best = -1, bd = tol;
    for (let x = cu - 1; x <= cu + 1; x++) for (let y = cv - 1; y <= cv + 1; y++) {
      for (const j of grid.get(`${x},${y}`) || []) {
        if (join[j] !== undefined) continue;
        const d = Math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]);
        if (d <= bd) { bd = d; best = j; }
      }
    }
    if (best >= 0) { join[best] = i; join[i] = i; open--; continue; }
    const k = `${cu},${cv}`;
    if (grid.has(k)) grid.get(k).push(i); else grid.set(k, [i]);
    open++;
  }
  return open ? null : join;
}

const area = (r) => {
  let s = 0;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) s += r[j][0] * r[i][1] - r[i][0] * r[j][1];
  return s / 2;
};

function inside(p, r) {
  let c = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    if ((r[i][1] > p[1]) !== (r[j][1] > p[1]) && p[0] < ((r[j][0] - r[i][0]) * (p[1] - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) c = !c;
  }
  return c;
}

/** Points in the middle of a straight run (the diagonals of a flat face) are dropped: fewer
 *  triangles, and nothing for the measuring to catch where there is no corner. */
function straighten(r, tol) {
  const out = [];
  for (let i = 0; i < r.length; i++) {
    const a = out.length ? out[out.length - 1] : r[r.length - 1], p = r[i], b = r[(i + 1) % r.length];
    const ux = b[0] - a[0], uy = b[1] - a[1], len = Math.hypot(ux, uy);
    const off = len ? Math.abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) / len : Infinity;
    const between = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy;
    if (off > tol || between <= 0 || between >= len * len) out.push(p);
  }
  return out.length > 2 ? out : r;
}

/** {rings, triangles: [[u,v] x3, ...]} of the filled outlines, or null when they make no sense. */
export function fill(found, tol) {
  // sound: every outline runs one way, so walls and hollows are told apart by direction (a body
  // that overlaps another in the same file stays filled). Otherwise by counting: in, out, in.
  const sound = found.every((l) => l.sound);
  const all = found.map((l) => {
    const ring = straighten(l.ring, tol / 64);
    const a = area(ring);
    const us = ring.map((p) => p[0]), vs = ring.map((p) => p[1]);
    return { ring, size: Math.abs(a), turn: sound ? Math.sign(a) * l.dir : 1, a, holes: [],
      box: [min(us), min(vs), max(us), max(vs)] };
  }).filter((l) => l.size > tol * tol).sort((x, y) => y.size - x.size);

  const outer = [];
  all.forEach((l, i) => {
    const mid = [(l.ring[0][0] + l.ring[1][0]) / 2, (l.ring[0][1] + l.ring[1][1]) / 2];
    let wind = 0, parent = null;
    for (let k = 0; k < i; k++) {
      const o = all[k], b = o.box;
      if (mid[0] < b[0] || mid[0] > b[2] || mid[1] < b[1] || mid[1] > b[3] || !inside(mid, o.ring)) continue;
      wind += o.turn;
      if (o.solid) parent = o; else if (o.solid === false) parent = null;
    }
    const was = sound ? wind !== 0 : wind % 2 !== 0;
    const is = sound ? wind + l.turn !== 0 : (wind + 1) % 2 !== 0;
    if (was === is) return;             // an outline inside solid material: a line, no other face
    l.solid = is;
    if (is) outer.push(l); else parent?.holes.push(l);
  });

  const triangles = [];
  for (const o of outer) {
    const ccw = (r, up) => ((area(r) > 0) === up ? r : r.slice().reverse()).map(([x, y]) => new Vector2(x, y));
    const contour = ccw(o.ring, true), holes = o.holes.map((h) => ccw(h.ring, false));
    const flat = contour.concat(...holes);
    let got = 0;
    for (const [a, b, c] of ShapeUtils.triangulateShape(contour, holes)) {
      const [p, q, r] = [flat[a], flat[b], flat[c]];
      got += Math.abs((q.x - p.x) * (r.y - p.y) - (r.x - p.x) * (q.y - p.y)) / 2;
      triangles.push([p.x, p.y], [q.x, q.y], [r.x, r.y]);
    }
    const want = o.size - o.holes.reduce((s, h) => s + h.size, 0);
    if (Math.abs(got - want) > Math.max(o.size * 0.01, tol * tol)) return null;
  }
  return { rings: all.map((l) => l.ring), triangles };
}

/** The whole way for one body: {rings, triangles}, null = nothing to draw (not cut, or not closed).
 *  `parts` [{position, index, matrix}]: a server model stores one body in several pieces, which
 *  close only together (faces that repeat between the copies of a part are stored once). */
export function cutBody(parts, axis, pos, tol) {
  const segs = [];
  for (const part of parts) crossings(part, axis, pos, segs);
  if (!segs.length) return null;
  const found = loops(segs, tol);
  return found && found.length ? fill(found, tol) : null;
}
