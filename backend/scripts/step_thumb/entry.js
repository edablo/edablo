// SPDX-License-Identifier: AGPL-3.0-or-later
// backend/scripts/step_thumb/entry.js
// Browser half of the server-side STEP thumbnail renderer. [T1294]
//
// This runs INSIDE headless Chromium (see ../step_thumb_render.cjs) because occt
// (the STEP kernel) is a wasm build with no Python/CLI equivalent on this server, and
// because three.js needs a real WebGL context. Measured 2026-08-31: this server has
// WebGL 2.0 through SwiftShader and genuinely rasterises -- `readPixels` after a
// draw returns the drawn colour, not zeros. No GPU is involved.
//
// COST (measured on three live client files): occt-init ~150ms, PARSE 6-14s, render
// 50-160ms. The parse is 97% of the wall clock and scales with file SIZE, not mesh
// count -- a 7.1MB single-solid file costs more than a 2.2MB 86-mesh assembly. That
// is why the cap upstream is on bytes.
//
// The scene deliberately mirrors widgets/CadViewer/StepView.jsx (background, material,
// three lights, 45deg fov, the same 1.15 fit margin), so a warmed thumbnail and one
// captured client-side after a 3D view look like the same picture. Keep them in step:
// if the viewer's look changes, this changes with it.
// three arrives through the page's import map and occt through a classic <script>
// (see index.html): both are served straight out of frontend/node_modules, so this
// renderer is always on the SAME versions as the viewer -- no bundle to go stale, and
// no build step in a job that has to survive a server rebuild untouched.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
const occtimportjs = window.occtimportjs;

const BG = 0x0d1117;              // StepView BG
const DEFAULT_COLOR = 0x9fb4c8;   // StepView DEFAULT_COLOR (occt often gives no colour)

let occtPromise = null;           // wasm is compiled once per page, then reused

window.renderStep = async (bytes, px) => {
  const t0 = performance.now();
  if (!occtPromise) occtPromise = occtimportjs({ locateFile: () => './occt-import-js.wasm' });
  const occt = await occtPromise;
  const tInit = performance.now();

  // Same parameters as occtWorker.js -- deflection is a ratio of the bounding box, so
  // it is resolution-independent and a thumbnail gets the same tessellation the viewer
  // shows. Coarsening it here would make warmed and captured thumbnails disagree, and
  // it buys nothing anyway -- measured on a 15.2MB / 373-mesh part, 0.001 -> 0.004 ->
  // 0.01 moved the wall clock 43.1s -> 42.8s -> 41.2s and peak RSS 1451MB -> 1438MB ->
  // 1391MB. The cost is occt READING the solids, not tessellating them. Don't re-try.
  const r = occt.ReadStepFile(new Uint8Array(bytes), {
    linearUnit: 'millimeter',
    linearDeflectionType: 'bounding_box_ratio',
    linearDeflection: 0.001,
    angularDeflection: 0.5,
  });
  const tParse = performance.now();
  if (!r || !r.success) throw new Error('occt could not read this STEP file');
  if (!r.meshes || !r.meshes.length) throw new Error('STEP parsed but contains no meshes');

  const group = new THREE.Group();
  for (const m of r.meshes) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(m.attributes.position.array, 3));
    if (m.attributes.normal) g.setAttribute('normal', new THREE.Float32BufferAttribute(m.attributes.normal.array, 3));
    if (m.index) g.setIndex(m.index.array);
    if (!m.attributes.normal) g.computeVertexNormals();
    const color = m.color ? new THREE.Color(m.color[0], m.color[1], m.color[2]) : new THREE.Color(DEFAULT_COLOR);
    group.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial({
      color, metalness: 0.15, roughness: 0.65, side: THREE.DoubleSide,
    })));
  }
  const shot = shoot(group, px);
  return {
    init: Math.round(tInit - t0), parse: Math.round(tParse - tInit),
    render: Math.round(shot.tRender - tParse), meshes: r.meshes.length, dataUrl: shot.dataUrl,
  };
};

// T2321: the thumbnail of a STEP over the viewer's cap is a picture of its GLB derivative
// (cad_convert_worker.py). No occt here -- the tessellation was done natively on the
// server; this only decodes meshopt and draws. Materials from the file are replaced by
// the viewer's default, exactly as StepView does for every mesh format, so the picture
// matches what opens on click. Node transforms are honoured by adding the loaded scene
// itself (an assembly's instances live in those transforms).
window.renderGlb = async (bytes, px) => {
  const t0 = performance.now();
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf = await new Promise((resolve, reject) => loader.parse(bytes, '', resolve, reject));
  const tParse = performance.now();
  const mat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(DEFAULT_COLOR), metalness: 0.15, roughness: 0.65, side: THREE.DoubleSide,
  });
  let meshes = 0;
  gltf.scene.traverse((o) => { if (o.isMesh) { o.material = mat; meshes += 1; } });
  if (!meshes) throw new Error('GLB contains no meshes');
  const group = new THREE.Group();
  group.add(gltf.scene);
  group.updateMatrixWorld(true);
  const shot = shoot(group, px);
  return { init: 0, parse: Math.round(tParse - t0), render: Math.round(shot.tRender - tParse), meshes, dataUrl: shot.dataUrl };
};

// Frame `group` like StepView's fit() and return the JPEG. Shared by both entry points
// so a STEP thumbnail and a derivative thumbnail are the same picture of the same model.
function shoot(group, px) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BG);
  scene.add(group);

  const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 1e6);
  const headlight = new THREE.DirectionalLight(0xffffff, 2.4);
  camera.add(headlight);                                   // light rides the camera, as in the viewer
  scene.add(camera);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x2a2f3a, 1.1));
  scene.add(new THREE.AmbientLight(0xffffff, 0.35));

  // Fit exactly like StepView's fit(): bounding-sphere radius, distance from the fov,
  // 1.15 margin, isometric-ish (1,1,1) direction.
  const box = new THREE.Box3().setFromObject(group);
  const center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 1e-3);
  const dist = (radius / Math.sin(THREE.MathUtils.degToRad(camera.fov) / 2)) * 1.15;
  camera.position.copy(center).add(new THREE.Vector3(1, 1, 1).normalize().multiplyScalar(dist));
  camera.lookAt(center);
  camera.near = Math.max(radius / 1000, 0.001);
  camera.far = dist + radius * 4;
  camera.updateProjectionMatrix();

  const canvas = document.getElementById('c');
  canvas.width = px; canvas.height = px;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(px, px, false);
  renderer.render(scene, camera);
  const tRender = performance.now();

  const dataUrl = canvas.toDataURL('image/jpeg', 0.82);   // same quality as the client capture
  // Free the GPU-side buffers explicitly: this page renders many files in a row and
  // three.js does not drop them on its own.
  renderer.dispose();
  group.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
  return { tRender, dataUrl };
}
