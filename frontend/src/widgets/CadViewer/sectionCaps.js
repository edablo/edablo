// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/sectionCaps.js
// The section of the 3D viewer (T116-S4) and, since T2600, its filled cut faces.
//
// One plane, fixed to the model, cuts every mesh and edge material on the graphics card. The cut
// faces are worked out from the triangles (sectionCut.js) when the PLANE moves, not per frame:
// turning the model costs two draw calls, whatever the number of bodies. The other known way, stencil
// caps, needs three more draws per body in every frame, gives no outline and nothing to measure on,
// and paints across the picture when a mesh is not closed (figures: ticket T2600).
//
// LIMIT: when one build of the faces took longer than MOVE_BUDGET_MS, they are left out while the
// slider moves and come back REST_MS after it stops.

import * as THREE from 'three';
import { cutBody } from './sectionCut';

const MOVE_BUDGET_MS = 25;
const REST_MS = 150;
const LIGHTER = 0.22;                    // cut face = the body's colour, this far towards white
const LINE_COLOR = 0x1a2230;             // as the feature edges (stepScene.js)
const AXES = ['x', 'y', 'z'];
const farthest = (box) => Math.max(...box.min.toArray().map(Math.abs), ...box.max.toArray().map(Math.abs));

export function createSection({ scene, modelGroup, edgeGroup, engine, canvas, render }) {
  const plane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
  // pushed back a hair, so the outline (same depth) is drawn whole
  const face = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({
    vertexColors: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
  const line = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: LINE_COLOR }));
  const show = (on) => { face.visible = line.visible = on; };
  show(false);
  scene.add(face, line);

  let cost = 0, timer = null, at = { axis: 0, pos: 0, cut: 0 };

  // The bodies of the model: every mesh is one, except in a server model, where the pieces of a body
  // carry the same `userData.body` (glbWorker.js). Worked out at the first cut, not at opening.
  let known = null;
  const bodies = () => {
    if (known) return known;
    const byKey = new Map();
    for (const mesh of modelGroup.children) {
      const key = mesh.userData.body ?? mesh;
      if (!byKey.has(key)) byKey.set(key, { box: new THREE.Box3(), parts: [], color: mesh.material.color });
      const body = byKey.get(key), g = mesh.geometry;
      if (!g.boundingBox) g.computeBoundingBox();
      mesh.updateMatrixWorld(true);
      body.box.union(g.boundingBox.clone().applyMatrix4(mesh.matrixWorld));
      body.parts.push({ position: g.attributes.position.array, index: g.index?.array, matrix: mesh.matrixWorld.elements });
    }
    known = [...byKey.values()];
    return known;
  };

  const build = () => {
    const t0 = performance.now();
    const pos = [], col = [], seg = [];
    let filled = 0;
    const { axis } = at, ua = (axis + 1) % 3, va = (axis + 2) % 3;
    const put = (out, p) => { const i = out.length; out.push(0, 0, 0); out[i + axis] = at.pos; out[i + ua] = p[0]; out[i + va] = p[1]; };
    for (const { box, parts, color } of bodies()) {
      if (box.isEmpty() || at.cut <= box.min.getComponent(axis) || at.cut >= box.max.getComponent(axis)) continue;
      const tol = Math.max(box.min.distanceTo(box.max) * 5e-5, farthest(box) * 1e-6);
      const cut = cutBody(parts, axis, at.cut, tol);
      if (!cut) continue;
      filled++;
      const c = lighter(color);
      for (const p of cut.triangles) { put(pos, p); col.push(c.r, c.g, c.b); }
      for (const r of cut.rings) r.forEach((p, i) => { put(seg, p); put(seg, r[(i + 1) % r.length]); });
    }
    swap(face, { position: pos, color: col });
    swap(line, { position: seg });
    cost = performance.now() - t0;
    canvas.dataset.cutFaces = filled;    // readable by headless checks, with the time it took
    canvas.dataset.cutMs = cost.toFixed(1);
  };

  // Points and rays (measuring, zoom) see the cut faces as part of the model.
  const section = {
    on: false, plane,
    surfaces: () => (face.visible ? [...modelGroup.children, face] : modelGroup.children),
    edges: () => (line.visible ? [...edgeGroup.children, line] : edgeGroup.children),
    // what the section cuts away; a point ON the cut counts as visible
    hides: (v) => section.on && plane.distanceToPoint(v) < -engine.radius * 3e-5,
    apply(on) {
      const setMat = (o) => {
        const m = o.material; if (!m) return;
        (Array.isArray(m) ? m : [m]).forEach((x) => { if (x) { x.clippingPlanes = on ? [plane] : []; x.needsUpdate = true; } });
      };
      modelGroup.traverse(setMat); edgeGroup.traverse(setMat);
      clearTimeout(timer);
      this.on = on;
      if (on) { build(); cost = 0; }     // the first build runs cold; the first move of the slider measures
      show(on);
      render();
    },
    // keep axis<=pos (flip → axis>=pos)
    update(axis, flip, pos) {
      // A hair into the kept side: a face that lies exactly in the plane would otherwise be half cut
      // away, in speckles. At the far end of the slider a hair outwards: the whole model stays whole.
      const end = flip ? pos <= engine.box.min[axis] : pos >= engine.box.max[axis];
      const p = pos + engine.radius * 1e-5 * ((flip ? 1 : -1) * (end ? -1 : 1));
      plane.normal.set(0, 0, 0)[axis] = flip ? 1 : -1;
      plane.constant = flip ? -p : p;
      at = { axis: AXES.indexOf(axis), pos, cut: p };   // worked out at the hair, drawn (and measured) at the exact place
      clearTimeout(timer);
      if (this.on) {
        const now = cost <= MOVE_BUDGET_MS;
        if (now) build(); else timer = setTimeout(() => { build(); show(true); render(); }, REST_MS);
        show(now);
      }
      render();
    },
    dispose() { clearTimeout(timer); },
  };
  return section;
}

function lighter(color) {
  const c = color.getRGB({}, THREE.SRGBColorSpace);
  const up = (v) => v + (1 - v) * LIGHTER;
  return new THREE.Color().setRGB(up(c.r), up(c.g), up(c.b), THREE.SRGBColorSpace);
}

function swap(object, attributes) {
  object.geometry.dispose();
  object.geometry = new THREE.BufferGeometry();
  for (const [name, list] of Object.entries(attributes)) object.geometry.setAttribute(name, new THREE.Float32BufferAttribute(list, 3));
}
