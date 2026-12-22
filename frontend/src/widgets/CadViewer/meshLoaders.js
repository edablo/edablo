// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/meshLoaders.js — the plain-mesh formats of the 3D preview
// (T116-S12/S13): STL/OBJ/PLY/FBX/3MF/DAE/GLTF/GLB, parsed with three's own loaders on
// the main thread, no occt WASM worker involved.
//
// Moved out of StepView.jsx verbatim (T2222 follow-up, session t2223-ci): StepView had
// grown past its function-size cap, and this block is a clean seam -- it reads only the
// file extension and the bytes and returns plain triangle data. Every loader result is
// packed into the same {position,normal,index,color} shape occtWorker produces, so
// StepView's buildScene() stays format-agnostic.
//
// STL/PLY -> single BufferGeometry. OBJ/FBX/3MF/DAE -> a Group/scene with one Mesh per
// sub-object (meshesFromObject3D walks it). GLTF/GLB -> the only ASYNC loader here
// (GLTFLoader.parse is callback-based, can fetch external resources), wrapped in a
// Promise with its own 30s timeout so a missing external reference can't hang forever.
// Materials/textures/animations are ignored -- buildScene() always applies its own
// default material, same as an occt file with no color.

import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { PLYLoader } from 'three/examples/jsm/loaders/PLYLoader.js';
import { FBXLoader } from 'three/examples/jsm/loaders/FBXLoader.js';
import { ThreeMFLoader } from 'three/examples/jsm/loaders/3MFLoader.js';
import { ColladaLoader } from 'three/examples/jsm/loaders/ColladaLoader.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

// T116-S12/S13: main-thread three.js loaders, no occt WASM worker involved.
export const MESH_EXTS = new Set(['stl', 'obj', 'ply', 'fbx', '3mf', 'dae', 'gltf', 'glb']);
const GLTF_TIMEOUT_MS = 30000;           // T116-S13: GLTFLoader is the one async/callback loader here —
                                          // cap it so a missing external buffer/texture can't hang forever

// T116-S12: pack a three.js BufferGeometry (whatever STLLoader/PLYLoader/etc hand back)
// into the same plain {position,normal,index,color} shape occtWorker produces, so
// buildScene() stays format-agnostic. Materials are intentionally dropped — buildScene
// always applies its own default, same treatment an uncolored occt mesh gets.
function meshFromGeometry(geometry) {
  const posAttr = geometry.getAttribute('position');
  const normAttr = geometry.getAttribute('normal');
  const idxAttr = geometry.getIndex();
  return {
    name: '',
    position: posAttr ? posAttr.array : new Float32Array(),
    normal: normAttr ? normAttr.array : null,
    index: idxAttr ? idxAttr.array : null,
    color: null,
  };
}

// OBJ/FBX/3MF/glTF/COLLADA can all contain several sub-objects → their loaders return a
// Group/Scene with one Mesh per object, unlike STL/PLY's single BufferGeometry.
function meshesFromObject3D(root) {
  const out = [];
  root.traverse((child) => {
    if (child.isMesh && child.geometry) out.push(meshFromGeometry(child.geometry));
  });
  return out;
}

function withTimeout(promise, ms, message) {
  let t;
  const timeout = new Promise((_, reject) => { t = setTimeout(() => reject(new Error(message)), ms); });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(t));
}

// ext (lower-case, one of MESH_EXTS) + the file bytes -> array of plain meshes.
// Throws on a parse error; the caller decides what to show.
export async function parseMeshFile(ext, buffer) {
  if (ext === 'stl') return [meshFromGeometry(new STLLoader().parse(buffer))];
  if (ext === 'ply') return [meshFromGeometry(new PLYLoader().parse(buffer))];
  if (ext === 'obj') return meshesFromObject3D(new OBJLoader().parse(new TextDecoder('utf-8').decode(buffer)));
  if (ext === 'fbx') return meshesFromObject3D(new FBXLoader().parse(buffer, ''));
  if (ext === '3mf') return meshesFromObject3D(new ThreeMFLoader().parse(buffer));
  if (ext === 'dae') return meshesFromObject3D(new ColladaLoader().parse(new TextDecoder('utf-8').decode(buffer), '').scene);
  // gltf/glb — the one async/callback loader; can reach for external
  // resources (non-embedded .gltf), so it gets its own timeout guard.
  const gltf = await withTimeout(
    new Promise((resolve, reject) => { new GLTFLoader().parse(buffer, '', resolve, reject); }),
    GLTF_TIMEOUT_MS,
    'Timed out loading this glTF — it may reference external files this preview can’t reach.',
  );
  return meshesFromObject3D(gltf.scene);
}
