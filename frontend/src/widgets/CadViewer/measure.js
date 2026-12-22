// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/measure.js
// Pure helpers for the T116 DXF distance-measure tool (see DxfView.jsx).
// Framework-free and side-effect-free so the geometry/formatting logic stays
// unit-testable and DxfView keeps only the Three.js wiring + pointer UX.
//
// T116-S8 multi-OSNAP: snap targets carry a TYPE (endpoint/midpoint/center/
// quadrant) so the user can pick what to snap to. Points are derived from the
// WORLD geometry (vertices transformed by matrixWorld — the same basis S1's
// endpoint snap already proved correct), NOT from entity coordinates, so we
// dodge any local-vs-world / block-transform ambiguity. The entity TYPE
// (userData.entity.type) only tells us WHICH points to compute. Circle/arc
// centre = circumcentre of three rim points → exact for full circles and arcs
// alike, with no dependence on how the lib bakes transforms.
//
// Why not three-dxf-viewer's SnapsHelper: it derives the mouse world-point from
// controls.target (OrbitControls/CADControls) and snaps within a fixed 5
// world-unit radius; this viewer uses a custom orthographic pan/zoom, so we
// snap ourselves with a PIXEL radius.
import * as THREE from 'three';

// $INSUNITS (DXF header) -> unit abbreviation. viewer.unit === header.insUnits.
// 0 = unitless -> no suffix. In practice only mm/cm/m/in/ft show up.
export const UNIT_ABBR = {
  0: '', 1: 'in', 2: 'ft', 3: 'mi', 4: 'mm', 5: 'cm', 6: 'm', 7: 'km',
  8: 'µin', 9: 'mil', 10: 'yd', 11: 'Å', 12: 'nm', 13: 'µm', 14: 'dm',
  15: 'dam', 16: 'hm', 17: 'Gm', 18: 'au', 19: 'ly', 20: 'pc',
};

// Snap types, ordered by pick priority (earlier wins ties within the aperture).
export const SNAP_TYPES = [
  { id: 'endpoint', label: 'Endpoint' },
  { id: 'midpoint', label: 'Midpoint' },
  { id: 'center', label: 'Centre' },
  { id: 'quadrant', label: 'Quadrant' },
];
const PRIORITY = { endpoint: 0, midpoint: 1, center: 2, quadrant: 3 };

// T2200: measure numbers are rounded to 0.001 at most (the maintainer 2026-11-12) —
// never scientific notation. Snap points carry float residue (circle centres
// come from a circumcentre: 1.5e-6, 2.84e-13), which must read as 0.
export function fmtMeasureNum(v) {
  const r = Math.round(v * 1000) / 1000;
  if (r === 0) return '0';
  return r.toFixed(3).replace(/\.?0+$/, '');
}

// Format a world-space distance with the drawing's unit suffix.
export function formatDistance(dist, unitCode = 0) {
  const abbr = UNIT_ABBR[unitCode] ?? '';
  const s = fmtMeasureNum(dist);
  return abbr ? `${s} ${abbr}` : s;
}

// T2200: axis components of a measured segment, "X 184 · Y 442.5" — absolute
// deltas, same rounding as formatDistance, no unit (the unit is on the
// distance line above). Mirrors the STEP label's X · Y · Z line (T116-S10).
export function formatComponents(dx, dy) {
  return `X ${fmtMeasureNum(Math.abs(dx))} · Y ${fmtMeasureNum(Math.abs(dy))}`;
}

// DxfView's on-screen label for segment a→b (world points), centred at screen
// (sx,sy): distance with unit, then the X/Y line. k = drawing-scale factor.
// Builds a detached DOM node only; the caller appends it to the label layer.
export function measureLabelEl(a, b, k, unitCode, live, sx, sy) {
  const el = document.createElement('div');
  const main = document.createElement('div');
  main.textContent = formatDistance(Math.hypot(a.x - b.x, a.y - b.y) * k, unitCode);
  const comp = document.createElement('div');
  comp.textContent = formatComponents((b.x - a.x) * k, (b.y - a.y) * k);
  comp.style.cssText = 'font-size:10px;font-weight:500;color:#c9a24a;margin-top:1px';
  el.append(main, comp);
  el.style.cssText = 'position:absolute;transform:translate(-50%,-50%);padding:1px 6px;border-radius:6px;'
    + 'text-align:center;font-size:11px;font-weight:600;white-space:nowrap;pointer-events:none;'
    + 'background:rgba(13,17,23,0.85);border:1px solid ' + (live ? 'rgba(255,176,32,0.5)' : '#f0a020')
    + ';color:#ffcf70;left:' + sx + 'px;top:' + sy + 'px';
  return el;
}

// T2200: hover-zoom for measure labels (DXF + STEP). The label layer stays
// pointer-events:none so clicks keep reaching the canvas (snap points under a
// label stay clickable); the viewers call this from their canvas pointermove
// instead. The label under (cx,cy) is scaled up and raised; the rest reset.
// No CSS transition: DxfView rebuilds its labels on every move, and an
// animation restarting from 1x each time made the zoom jump. The hit test uses
// the label's UNSCALED footprint, so zoomed and fresh labels behave the same.
const LABEL_BASE = 'translate(-50%,-50%)';
const LABEL_ZOOM = 2;
export function zoomLabelUnder(layer, cx, cy) {
  if (!layer || cx == null) return;
  for (const el of layer.children) {
    const r = el.getBoundingClientRect();
    const s = el.dataset.zoomed ? LABEL_ZOOM : 1;
    const hit = Math.abs(cx - (r.left + r.right) / 2) <= r.width / 2 / s
      && Math.abs(cy - (r.top + r.bottom) / 2) <= r.height / 2 / s;
    if (hit === !!el.dataset.zoomed) continue;
    el.style.transform = hit ? `${LABEL_BASE} scale(${LABEL_ZOOM})` : LABEL_BASE;
    el.style.zIndex = hit ? '2' : '';
    if (hit) el.dataset.zoomed = '1'; else delete el.dataset.zoomed;
  }
}

// ── T116-S15: drawing-scale auto-detection ────────────────────────────────
// Exported DXFs carry no header var for the print scale (Podzialka). We derive
// a factor (real = measured x factor) from, in priority order:
//   1. a title-block cell whose text is a bare ratio "N:M" (MTEXT/TEXT),
//   2. the same, scanned from the raw file text (fallback if the parsed entity
//      list is unavailable),
//   3. DIMLFAC (DXF group code 144) — the linear factor CAD applies to turn a
//      measured length into the displayed dimension. dxf-parser (bundled in
//      three-dxf-viewer) does NOT parse group 144, so we scan the raw text.
// All return a factor (>0) or null; factor 1 means "no scaling", also null.

const RATIO_RE = /^(\d{1,3})\s*:\s*(\d{1,3})$/;

// strip MTEXT inline formatting so "\A1;1:30" / "{\fArial;1:30}" -> "1:30"
function cleanMText(s) {
  return String(s ?? '')
    .replace(/\\[A-Za-z][^;]*;/g, '')
    .replace(/[{}]/g, '')
    .replace(/\\P/g, ' ')
    .trim();
}

// "1:30" -> 30, "2:1" -> 0.5 (factor = denominator / numerator). null if invalid.
export function ratioToFactor(text) {
  const m = RATIO_RE.exec(String(text ?? '').trim());
  if (!m) return null;
  const a = parseInt(m[1], 10), b = parseInt(m[2], 10);
  return a > 0 && b > 0 ? b / a : null;
}

// factor -> canonical ratio for the Scale field. 30 -> "1:30", 0.5 -> "2:1".
export function factorToRatio(factor) {
  if (!(factor > 0)) return '1:1';
  const trim = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/\.?0+$/, ''));
  return factor >= 1 ? `1:${trim(factor)}` : `${trim(1 / factor)}:1`;
}

// pick the single distinct ratio from a set of "N:M" strings -> {factor, ratio}.
// Requires exactly one (multi-scale sheets stay manual) and factor !== 1.
function uniqueRatio(found) {
  if (found.size !== 1) return null;
  const ratio = [...found][0];
  const factor = ratioToFactor(ratio);
  return factor && factor !== 1 ? { factor, ratio } : null;
}

// (1) Title-block ratio cell from the PARSED entity list (viewer.lastDXF.entities).
export function titleBlockScale(entities) {
  if (!Array.isArray(entities)) return null;
  const found = new Set();
  for (const e of entities) {
    if (e?.type !== 'MTEXT' && e?.type !== 'TEXT') continue;
    const txt = cleanMText(e.text);
    if (RATIO_RE.test(txt)) found.add(txt.replace(/\s+/g, ''));
  }
  return uniqueRatio(found);
}

// (2)+(3) Raw-text scans. Proper (code,value) pair walk from the top so a value
// line ("144", "1:30") is never mistaken for a code.
function pairWalk(rawText, onPair) {
  const lines = String(rawText).split(/\r?\n/);
  for (let i = 0; i + 1 < lines.length; i += 2) onPair(lines[i].trim(), lines[i + 1]);
}

// (2) Title-block ratio from raw DXF text (MTEXT/TEXT code 1/3).
export function titleRatioFromText(rawText) {
  if (!rawText) return null;
  let cur = null;
  const found = new Set();
  pairWalk(rawText, (code, val) => {
    if (code === '0') cur = val.trim();
    else if ((code === '1' || code === '3') && (cur === 'MTEXT' || cur === 'TEXT')) {
      const txt = cleanMText(val);
      if (RATIO_RE.test(txt)) found.add(txt.replace(/\s+/g, ''));
    }
  });
  return uniqueRatio(found);
}

// (3) DIMLFAC (group code 144). Returns the dominant non-1 positive value or null.
export function dimlfacScale(rawText) {
  if (!rawText) return null;
  const counts = new Map();
  pairWalk(rawText, (code, val) => {
    if (code !== '144') return;
    const v = parseFloat(val);
    if (Number.isFinite(v) && v > 0 && v !== 1) counts.set(v, (counts.get(v) || 0) + 1);
  });
  let best = null, bestN = 0;
  for (const [v, n] of counts) if (n > bestN) { best = v; bestN = n; }
  return best ? { factor: best, ratio: factorToRatio(best) } : null;
}

// Circumcentre of the triangle (a,b,c) in 2D, or null if (near-)collinear.
function circumcentre(ax, ay, bx, by, cx, cy) {
  const d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
  if (Math.abs(d) < 1e-9) return null;
  const a2 = ax * ax + ay * ay, b2 = bx * bx + by * by, c2 = cx * cx + cy * cy;
  return {
    x: (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d,
    y: (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d,
  };
}

// Collect typed snap targets from a parsed DXF object tree. Returns
// [{x,y,type}] in world space. Dedupes on rounded-lg (type,x,y).
export function collectSnapTargets(root) {
  const targets = [];
  const seen = new Set();
  const v = new THREE.Vector3();
  root.updateMatrixWorld(true);

  const push = (type, x, y) => {
    const key = type + ':' + Math.round(x * 1e4) + ':' + Math.round(y * 1e4);
    if (seen.has(key)) return;
    seen.add(key);
    targets.push({ x, y, type });
  };

  root.traverse((o) => {
    const pos = o.geometry?.attributes?.position;
    if (!pos || pos.count === 0) return;
    const etype = (o.userData?.entity?.type || '').toUpperCase();
    const mw = o.matrixWorld;

    // world vertices of this object as a flat [x0,y0,x1,y1,...]
    const verts = new Array(pos.count * 2);
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(mw);
      verts[2 * i] = v.x; verts[2 * i + 1] = v.y;
    }
    const n = pos.count;

    // ENDPOINT: every vertex (kept from S1 — proven, useful vertex snap)
    for (let i = 0; i < n; i++) push('endpoint', verts[2 * i], verts[2 * i + 1]);

    // MIDPOINT: segment midpoints of straight-edge entities only (skip the
    // tessellated rims of curves, which would spam useless midpoints)
    if (etype === 'LINE' || etype === 'LWPOLYLINE' || etype === 'POLYLINE') {
      const step = o.isLineSegments ? 2 : 1;
      for (let i = 0; i + 1 < n; i += step) {
        push('midpoint', (verts[2 * i] + verts[2 * (i + 1)]) / 2, (verts[2 * i + 1] + verts[2 * (i + 1) + 1]) / 2);
      }
    }

    // CENTER (+ QUADRANT for circles): from three rim points, transform-agnostic
    if ((etype === 'CIRCLE' || etype === 'ARC' || etype === 'ELLIPSE') && n >= 3) {
      const i1 = (n / 3) | 0, i2 = ((2 * n) / 3) | 0;
      const c = circumcentre(verts[0], verts[1], verts[2 * i1], verts[2 * i1 + 1], verts[2 * i2], verts[2 * i2 + 1]);
      if (c) {
        push('center', c.x, c.y);
        if (etype === 'CIRCLE') {
          const r = Math.hypot(verts[0] - c.x, verts[1] - c.y);
          push('quadrant', c.x + r, c.y); push('quadrant', c.x - r, c.y);
          push('quadrant', c.x, c.y + r); push('quadrant', c.x, c.y - r);
        }
      }
    }
  });
  return targets;
}

// Nearest ENABLED snap target to (wx,wy) within maxWorldDist. Two-pass: find the
// nearest, then within 15% of that distance prefer the higher-priority type
// (AutoCAD-style aperture priority). `enabled` = { endpoint:bool, ... }. Returns
// {x,y,type,dist} or null.
export function nearestSnapTarget(targets, wx, wy, maxWorldDist, enabled) {
  let nd = maxWorldDist, nearest = null;
  for (const t of targets) {
    if (enabled && !enabled[t.type]) continue;
    const d = Math.hypot(t.x - wx, t.y - wy);
    if (d < nd) { nd = d; nearest = t; }
  }
  if (!nearest) return null;
  const tol = nd + maxWorldDist * 0.15;
  let best = nearest, bp = PRIORITY[nearest.type] ?? 9, bd = nd;
  for (const t of targets) {
    if (enabled && !enabled[t.type]) continue;
    const d = Math.hypot(t.x - wx, t.y - wy);
    if (d > tol) continue;
    const p = PRIORITY[t.type] ?? 9;
    if (p < bp || (p === bp && d < bd)) { best = t; bp = p; bd = d; }
  }
  return { x: best.x, y: best.y, type: best.type, dist: bd };
}
