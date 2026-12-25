// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/stepScene.js
// The three.js scene of the 3D viewer: plain triangle data -> shaded meshes + feature-edge
// overlay. Moved out of StepView.jsx (T2321) when instancing for server-side derivatives
// pushed that file over its size cap; StepView still owns the renderer, camera and tools.

import * as THREE from 'three';
import { EDGE_ANGLE } from './stepMeasure';

const DEFAULT_COLOR = 0x9fb4c8;          // muted steel-blue when occt gives no color
const EDGE_COLOR = 0x1a2230;             // dark feature edges over the shaded faces

// Rebuild occt meshes into shaded three.js meshes + a feature-edge overlay, and record
// the combined bounding box (center + radius) for fit-to-view.
// T2321: a mesh may carry `share` (one BufferGeometry + material reused by every instance of
// the same part — a whole machine is ~5000 nodes over ~500 distinct geometries) and `matrix`
// (where that instance sits). Meshes without them behave exactly as before.
export function buildScene(meshes, engine, render) {
  const box = new THREE.Box3();
  const shared = new Map();
  for (const m of meshes) {
    let part = m.share != null ? shared.get(m.share) : null;
    if (!part) {
      part = buildPart(m);
      if (m.share != null) shared.set(m.share, part);
    }
    const mesh = new THREE.Mesh(part.geom, part.mat);
    const lines = new THREE.LineSegments(part.edges, part.edgeMat);
    if (m.share != null) lines.userData.share = m.share;
    if (m.body != null) mesh.userData.body = m.body;   // T2600: pieces of one body, cut together
    const partBox = part.geom.boundingBox ? part.geom.boundingBox.clone() : null;
    if (m.matrix) {
      const mx = new THREE.Matrix4().fromArray(m.matrix);
      mesh.applyMatrix4(mx); lines.applyMatrix4(mx);
      mesh.updateMatrixWorld(true); lines.updateMatrixWorld(true);
      partBox?.applyMatrix4(mx);
    }
    if (partBox) box.union(partBox);
    engine.modelGroup.add(mesh);
    engine.edgeGroup.add(lines);
  }
  const center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 1e-3);
  engine.center = center;
  engine.radius = radius;
  engine.box = box.clone();
  render();
}

// Geometry, material and feature-edge overlay of one mesh (or of one shared part).
function buildPart(m) {
  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(m.position, 3));
  if (m.normal) geom.setAttribute('normal', new THREE.BufferAttribute(m.normal, 3));
  if (m.index) geom.setIndex(new THREE.BufferAttribute(m.index, 1));
  // T2598: some STL writers leave every normal 0 0 0, which shades the whole model black.
  if (!m.normal?.some((v) => v !== 0)) geom.computeVertexNormals();
  geom.computeBoundingBox();

  const color = m.color
    ? new THREE.Color(m.color[0], m.color[1], m.color[2])
    : new THREE.Color(DEFAULT_COLOR);
  const mat = new THREE.MeshStandardMaterial({ color, metalness: 0.15, roughness: 0.65, side: THREE.DoubleSide });

  // STEP meshes arrive with their feature edges already built in occtWorker (T2235);
  // the mesh formats (STL/OBJ/...) are parsed here and still compute them here. A server
  // derivative arrives with an EMPTY array first — its edges follow (attachEdges).
  let edges;
  if (m.edges) {
    edges = new THREE.BufferGeometry();
    edges.setAttribute('position', new THREE.BufferAttribute(m.edges, 3));
  } else {
    edges = new THREE.EdgesGeometry(geom, EDGE_ANGLE);
  }
  return { geom, mat, edges, edgeMat: new THREE.LineBasicMaterial({ color: EDGE_COLOR }) };
}

// T2321: second answer of glbWorker — the feature edges of every distinct geometry, indexed
// like `share`. Each instance's LineSegments already sits at its own matrix; only the
// (shared) geometry is swapped in. Clipping state lives on the materials, so it is kept.
export function attachEdges(engine, edgesByShare, render) {
  const built = new Map();
  for (const lines of engine.edgeGroup.children) {
    const k = lines.userData.share;
    if (k == null || !edgesByShare[k]) continue;
    let g = built.get(k);
    if (!g) {
      g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(edgesByShare[k], 3));
      built.set(k, g);
      lines.geometry.dispose();
    }
    lines.geometry = g;
  }
  render();
}
