// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/glbWorker.js
// T2321: decodes the server-side GLB derivative of a large STEP OFF the main thread.
//
// A STEP over 20 MB is not tessellated in the browser (StepView BLOCK_BYTES); the server
// converts it once into a meshopt-compressed GLB (backend/cad_derivative.py) and the viewer
// loads that instead. This worker is the derivative's counterpart of occtWorker.js: it
// hands StepView the same plain {position,normal,index,edges} arrays, so rotate / measure /
// section / edges work on it unchanged.
//
// TWO THINGS A WHOLE MACHINE FORCES, measured on a 330 MB assembly (4909 part nodes,
// 6.6M triangles, but only 518 DISTINCT geometries -- the rest are instances: bolts,
// profiles, repeated modules):
//
//   1. INSTANCES STAY INSTANCES. Each distinct geometry is sent once; every node that
//      uses it is sent as {g, matrix}. Baking the transform into a copy per node would
//      triple the vertex data on the wire and on the GPU.
//
//   2. TWO ANSWERS, NOT ONE. Decoding takes well under a second; the feature-edge overlay
//      and the hole-centre index (what the measure tool snaps to) took 14 s for the same
//      model even computed once per distinct geometry. So the model is posted FIRST
//      ({stage:'meshes'}) and can be rotated at once; edges and centres follow
//      ({stage:'edges'}). Until then measuring snaps to vertices and surface points only.
//
// No occt and no Embind here: three's MeshoptDecoder is a small wasm that needs only
// 'wasm-unsafe-eval', which the panel's CSP already grants every script -- so this file
// needs NO special Caddy rule (unlike occtWorker-*.js, T1288).

import { Matrix4, Vector3, EdgesGeometry } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { EDGE_ANGLE, collectEdgeSegments, detectCircleCenters } from './stepMeasure.js';

const asFloat32 = (arr) => (arr instanceof Float32Array ? arr : Float32Array.from(arr));

// gltfpack stores normals as normalised bytes. three reads those through the attribute's
// `normalized` flag; the raw array handed to another thread would be integers in
// -127..127. getX/Y/Z apply the flag, so this is the float copy the viewer expects.
function floatNormals(attr) {
  if (!attr) return null;
  if (attr.array instanceof Float32Array && !attr.normalized) return attr.array;
  const out = new Float32Array(attr.count * 3);
  for (let i = 0; i < attr.count; i++) {
    out[i * 3] = attr.getX(i); out[i * 3 + 1] = attr.getY(i); out[i * 3 + 2] = attr.getZ(i);
  }
  return out;
}

// T2600: gltfpack stores a face that repeats between the copies of a part once, so one body arrives
// as a named node plus unnamed children, and only together do they close. The key of a node: its own
// id when the file names it, else that of the nearest named node above. GLTFLoader puts a node's own
// name in userData; parser.associations is no use, copies of one mesh share a record there.
function bodyKey(o) {
  let n = o;
  while (n.parent && n.userData.name === undefined) n = n.parent;
  return n.id;
}

function parseGlb(buffer) {
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  return new Promise((resolve, reject) => { loader.parse(buffer, '', resolve, reject); });
}

self.onmessage = async (e) => {
  const { buffer } = e.data || {};
  try {
    const gltf = await parseGlb(buffer);
    gltf.scene.updateMatrixWorld(true);

    // distinct geometries, in first-seen order, + one {g, matrix} per mesh node
    const geomIndex = new Map();
    const geoms = [];
    const sources = [];
    const instances = [];
    gltf.scene.traverse((o) => {
      if (!o.isMesh || !o.geometry) return;
      const pos = o.geometry.getAttribute('position');
      if (!pos || !pos.count) return;
      let g = geomIndex.get(o.geometry.uuid);
      if (g === undefined) {
        g = geoms.length;
        geomIndex.set(o.geometry.uuid, g);
        const norm = o.geometry.getAttribute('normal');
        const idx = o.geometry.getIndex();
        geoms.push({
          position: asFloat32(pos.array),
          normal: floatNormals(norm),
          index: idx ? idx.array : null,
        });
        sources.push(o.geometry);
      }
      instances.push({ g, matrix: Float32Array.from(o.matrixWorld.elements), name: o.userData?.name || o.name || '', body: bodyKey(o) });
    });
    if (!geoms.length) throw new Error('This model contains no drawable geometry');

    // Typed arrays are COPIED by postMessage unless transferred, and the sources are
    // still needed below for the edges -- so the first answer is a plain structured clone.
    self.postMessage({ stage: 'meshes', geoms, instances });

    // feature edges + circle centres, once per DISTINCT geometry, then placed per instance
    const edges = [];
    const localCenters = [];
    const transfer = [];
    for (const src of sources) {
      const eg = new EdgesGeometry(src, EDGE_ANGLE);
      const arr = asFloat32(eg.attributes.position.array);
      edges.push(arr);
      transfer.push(arr.buffer);
      localCenters.push(detectCircleCenters(collectEdgeSegments([{ geometry: eg }])));
      eg.dispose();
    }
    const centers = [];
    const m = new Matrix4();
    const v = new Vector3();
    for (const inst of instances) {
      const lc = localCenters[inst.g];
      if (!lc.length) continue;
      m.fromArray(inst.matrix);
      for (const c of lc) {
        v.copy(c.point).applyMatrix4(m);
        centers.push({ x: v.x, y: v.y, z: v.z, radius: c.radius });
      }
    }
    self.postMessage({ stage: 'edges', edges, centers }, transfer);
  } catch (err) {
    self.postMessage({ stage: 'error', error: (err && err.message) || String(err) });
  }
};
