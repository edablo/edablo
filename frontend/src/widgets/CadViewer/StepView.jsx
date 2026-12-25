// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/StepView.jsx
// T116-S2: in-panel STEP (3D) preview. occt-import-js (WASM) tessellates the model in
// a Web Worker (occtWorker.js) so the main thread never freezes; the result is rebuilt
// into a three.js scene with a perspective camera + OrbitControls (rotate/pan/zoom), a
// feature-edge overlay (EdgesGeometry), and fit-to-view. File stays on tenant infra
// (/api/file proxy).
// T116-S11: files over BLOCK_BYTES are refused up front (no fetch, no worker) instead of
// attempting a degraded render — measured on a real 148 MB assembly, occt tessellation
// took ~20 min and pushed the tab past 2.3 GB JS heap even in the old "coarse" mode, so a
// longer timeout only delays the same crash. Below the threshold nothing changed (still
// the fine linearDeflection=0.001 + the 90s hang guard for pathological single files).
// T116-S12/S13: STL/OBJ/PLY/FBX/3MF/DAE/GLTF/GLB join the same viewer for free. buildScene()
// already only cares about plain {position,normal,index} triangle data (that's all occt
// hands it too), so these mesh formats reuse rotate/measure/section/edges/thumbnail
// unchanged. All parsed with three's own loaders (already a dependency, zero new
// packages) on the MAIN THREAD, not the occt Worker — no WASM involved, and parsing a
// ≤20 MB mesh is a sub-second-to-low-seconds operation, unlike BREP tessellation.
// Same BLOCK_BYTES(20 MB) cutoff applies uniformly for now; worth tuning per-format later
// since these all parse far cheaper than STEP.
// STL/PLY → single BufferGeometry. OBJ/FBX/3MF/DAE → a Group/scene with one Mesh per
// sub-object (meshesFromObject3D walks it). GLTF/GLB → the only ASYNC loader here
// (GLTFLoader.parse is callback-based, can fetch external resources), wrapped in a
// Promise with its own 30s timeout so a missing external reference can't hang forever.
// Materials/textures/animations from any of these formats are ignored — buildScene()
// always applies its own default material, same as an occt file with no color. Known
// gaps, not chased for a "low cost" pass: Draco/meshopt-compressed glTF (needs its own
// WASM decoder — defeats the point), and non-embedded .gltf whose buffers/textures live
// in separate files we have no path to resolve (use .glb instead, which is self-contained).
// T116-S9: preview-background switcher (dark parts vanish on the dark default).
// T116-S3: point-to-point distance measure (Ruler) — click two points → distance in mm.
// T116-S10: snap-type picker (Vertex/Midpoint/Center/Edge chips, DXF-parity) + a ΔX/ΔY/ΔZ
// breakdown alongside the total distance. Left-click places a point; drag still orbits
// (click vs drag by pixel threshold), so you can rotate between the two clicks.
// T2220: standard-view chips (SolidWorks orientation) — see stdViews.jsx.
// T2222: side views end orthographic, rotate returns to perspective — see cadCamera.js.
// T2321: a STEP over BLOCK_BYTES is no longer refused. The server converts it once into a
// meshopt GLB (backend/cad_derivative.py) and this viewer loads THAT through glbWorker —
// see stepDerivative.js. While the conversion runs the viewer says so and keeps asking;
// the model then opens with every tool, measuring included, because buildScene() gets the
// same plain triangle data it gets from occt. Only a file above the server's own limit,
// or one whose conversion failed, still ends on the "too large" panel. Small STEPs and
// the other mesh formats are untouched (the 20 MB cutoff still applies to an uploaded GLB).
//
// three is pinned to 0.171.0 (shared vendor-cad chunk with DxfView). occt + its wasm
// live only in the worker bundle → nothing here reaches the main app bundle.
// Rendering is on-demand: render() after load and on every controls-change / resize.

import { useEffect, useRef, useState, useCallback } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Maximize2, AlertTriangle, Loader2, Box, Palette, Ruler, Scissors, Download, Axis3d } from 'lucide-react';
import OcctWorker from './occtWorker.js?worker';
import {
  SNAP_TYPES, SNAP_COLORS, DEFAULT_SNAP, fmtNum, fmtMm,
  collectEdgeSegments, detectCircleCenters,
} from './stepMeasure';
import { zoomLabelUnder } from './measure';
import { createViewTween, StdViewBar } from './stdViews';
import { createCameraRig, attachZoomToCursor } from './cadCamera';
import { MESH_EXTS, parseMeshFile } from './meshLoaders';   // T116-S12/S13 mesh formats (moved out, T2222 follow-up)
import { createSection } from './sectionCaps';
import { buildScene, attachEdges } from './stepScene';   // scene building (moved out, T2321)
import { needsDerivative, loadDerivative, preparingText } from './stepDerivative';   // T2321 large STEP via server GLB
import { postStepThumbnail, attachmentThumbUrl, STEP_MAX_BYTES } from '../../utils/attachmentThumb';
import { isTouchUI } from '../../utils/touchUI';   // T1337: the hint names the gesture the pointer has

const BG = 0x0d1117;
// Preview background presets (T116-S9) — dark parts of a model vanish against the
// dark default, so the viewer lets the user switch to a lighter backdrop.
const BG_PRESETS = [
  { name: 'Dark', value: 0x0d1117 },
  { name: 'Graphite', value: 0x2b3138 },
  { name: 'Light', value: 0xd7dbe0 },
  { name: 'White', value: 0xffffff },
];
// >20 MB → refuse to parse (T116-S11), offer download instead. The number now lives in
// utils/attachmentThumb (STEP_MAX_BYTES) because the thumbnail path needs the SAME
// limit: a file this viewer will not open must not be promised a picture either. [T1294]
const BLOCK_BYTES = STEP_MAX_BYTES;
const PARSE_TIMEOUT_MS = 90000;          // terminate the occt worker if it hangs on a pathological STEP
const MEASURE_COLOR = 0xffb020;          // amber — visible on any background
const SNAP_PX = 12;                      // snap radius in screen pixels (zoom-independent)
const SIGHT_TRIES = 4;                   // T2598: each sight check reads every triangle, so ask few
const CLICK_PX = 5;                      // pointerup within this of pointerdown = click, not orbit
const MARKER_PX = 3.5;                   // T2236: measure marker radius in screen pixels (zoom-independent)
const SNAP_RANK = { vertex: 0, midpoint: 1, center: 2, edge: 3, surface: 4 };
// Full-canvas state panel (loading / preparing / blocked / error). Declared up here so
// every component below reads it after its definition.
const overlayStyle = {
  position: 'absolute', inset: 0, zIndex: 1,
  display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12,
  pointerEvents: 'none',
};

// T116-S7: grab the framed render as a JPEG (downscaled) and POST it as this file's
// thumbnail. Reads the WebGL buffer straight after a synchronous render so no
// preserveDrawingBuffer is needed. Best-effort — any failure is swallowed.
// T137: capture is hard-gated server-side by the signed file token, so the
// token (sig/exp from the served file object) rides along.
function captureThumbnail(renderer, scene, camera, canvas, bgHex, fileName, tok) {
  try {
    renderer.render(scene, camera);
    const maxDim = 512;
    const scale = Math.min(1, maxDim / Math.max(canvas.width, canvas.height));
    const w = Math.max(1, Math.round(canvas.width * scale));
    const h = Math.max(1, Math.round(canvas.height * scale));
    const off = document.createElement('canvas');
    off.width = w; off.height = h;
    const ctx = off.getContext('2d');
    if (!ctx) return;
    ctx.fillStyle = '#' + ((bgHex >>> 0) & 0xffffff).toString(16).padStart(6, '0');
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(canvas, 0, 0, w, h);
    postStepThumbnail(fileName, off.toDataURL('image/jpeg', 0.82), tok);
  } catch { /* best-effort; never disturb the viewer */ }
}

// T2235: the capture is a synchronous render + JPEG encode of the whole frame. It used
// to run on EVERY open, in the same task that built the scene, and re-post a thumbnail
// the cache already held (the cell the user clicked was showing it). Measured on a
// 168k-triangle model on beta: toDataURL alone 1.17 s of a 1.3 s task. Now the cache is
// asked first and the capture runs only on its 404 ("not captured yet"), always in a
// later task than the build. A format with no thumbnail kind (url null) keeps capturing,
// one task later. `alive` guards a viewer closed while the answer was on its way.
function captureThumbnailIfMissing(alive, renderer, scene, camera, canvas, bgHex, fileName, label, tok) {
  const go = () => { if (alive()) captureThumbnail(renderer, scene, camera, canvas, bgHex(), fileName, tok); };
  const url = attachmentThumbUrl({ name: fileName, visible_name: label, sig: tok.sig, exp: tok.exp, size: tok.size });
  if (!url) { setTimeout(go, 0); return; }
  fetch(url, { credentials: 'same-origin' })
    .then((r) => { if (r.status === 404) go(); })
    .catch(() => { /* best-effort, like the capture itself */ });
}

// Measure layer + controller (T116-S3/S10, extracted T2221): marker, live line, snap picking and
// the on-canvas distance labels. Reads only what StepView built above it (scene/camera/canvas/
// groups/engine/render), so it lives at module level and returns the controller.
// T2222: getCamera()/unitsPerPx() instead of a fixed camera — the active one can be ortho.
function createMeasureController({ scene, getCamera, unitsPerPx, canvas, engine, snapRef, labelLayer, render }) {
  // ── measure layer (T116-S3/S10) ───────────────────────────────────────────
  const measureGroup = new THREE.Group();
  scene.add(measureGroup);
  const marker = new THREE.Mesh(
    new THREE.SphereGeometry(1, 16, 12),
    new THREE.MeshBasicMaterial({ color: MEASURE_COLOR, depthTest: false }),
  );
  marker.visible = false;
  marker.renderOrder = 999;
  measureGroup.add(marker);
  const mkLine = () => {
    const l = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
      new THREE.LineBasicMaterial({ color: MEASURE_COLOR }),
    );
    l.renderOrder = 998;
    return l;
  };
  const setLinePts = (line, a, b) => {
    const p = line.geometry.attributes.position;
    p.setXYZ(0, a.x, a.y, a.z); p.setXYZ(1, b.x, b.y, b.z);
    p.needsUpdate = true;
    line.geometry.computeBoundingSphere();
  };
  const liveLine = mkLine();
  liveLine.visible = false;
  measureGroup.add(liveLine);

  // ── measure controller ────────────────────────────────────────────────────
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const projectPx = (v, rect) => {
    const p = v.clone().project(getCamera());
    return { x: (p.x * 0.5 + 0.5) * rect.width, y: (-p.y * 0.5 + 0.5) * rect.height, behind: p.z > 1 };
  };
  // Nearest ENABLED snap under the pointer (priority vertex>midpoint>center>edge),
  // else the raw surface hit. Candidates limited to SNAP_PX screen radius.
  // T2597: the raycaster does not know the section -- what it cuts away is not there to catch.
  // T2600: its filled faces and their outlines are there, like any other surface and edge.
  const hidden = (v) => engine.clip.hides(v);
  const surfaceAt = () => raycaster.intersectObjects(engine.clip.surfaces(), false).find((h) => !hidden(h.point));
  // T2598: in sight = no surface between the camera and the point (a hole on the far side is not).
  const inSight = (v) => {
    const s = v.clone().project(getCamera());
    raycaster.setFromCamera(ndc.set(s.x, s.y), getCamera());
    const front = surfaceAt();
    return !front || front.distance > v.clone().sub(raycaster.ray.origin).dot(raycaster.ray.direction) - engine.radius * 1e-4;
  };
  const pick = (e) => {
    const rect = canvas.getBoundingClientRect();
    const px = e.clientX - rect.left, py = e.clientY - rect.top;
    ndc.set((px / rect.width) * 2 - 1, -(py / rect.height) * 2 + 1);
    raycaster.setFromCamera(ndc, getCamera());
    const hit = surfaceAt();
    if (!hit) return null;
    const en = snapRef.current;
    const cands = [{ point: hit.point.clone(), type: 'surface', dpx: 0 }];
    const consider = (v, type) => {
      if (hidden(v)) return;
      const s = projectPx(v, rect);
      const d = Math.hypot(s.x - px, s.y - py);
      if (d < SNAP_PX) cands.push({ point: v.clone(), type, dpx: d });
    };
    // vertex — corners of the hit triangle
    if (en.vertex && hit.face && hit.object.geometry?.attributes?.position) {
      const pos = hit.object.geometry.attributes.position;
      for (const idx of [hit.face.a, hit.face.b, hit.face.c]) {
        consider(new THREE.Vector3().fromBufferAttribute(pos, idx).applyMatrix4(hit.object.matrixWorld), 'vertex');
      }
    }
    // edge / midpoint — nearest feature edge
    if (en.edge || en.midpoint) {
      raycaster.params.Line.threshold = unitsPerPx(hit.distance, rect.height) * SNAP_PX;
      const eh = raycaster.intersectObjects(engine.clip.edges(), false).filter((h) => !hidden(h.point)).slice(0, SIGHT_TRIES).find((h) => inSight(h.point));
      if (eh) {
        if (en.edge) consider(eh.point.clone(), 'edge');
        if (en.midpoint && eh.index != null && eh.object.geometry?.attributes?.position) {
          const p = eh.object.geometry.attributes.position;
          const a = new THREE.Vector3().fromBufferAttribute(p, eh.index);
          const b = new THREE.Vector3().fromBufferAttribute(p, eh.index + 1);
          // local -> world: identity for occt/mesh files, the instance matrix for a derivative (T2321)
          consider(a.add(b).multiplyScalar(0.5).applyMatrix4(eh.object.matrixWorld), 'midpoint');
        }
      }
    }
    // center — precomputed circular-edge centres
    if (en.center) for (const c of engine.centers) consider(c.point, 'center');

    cands.sort((x, y) => (SNAP_RANK[x.type] - SNAP_RANK[y.type]) || (x.dpx - y.dpx));
    // T2598: asked in order; none of the first few in sight -> the surface point itself.
    return cands.slice(0, SIGHT_TRIES).find((c) => c.type === 'surface' || inSight(c.point)) || cands.find((c) => c.type === 'surface');
  };

  const measure = {
    on: false, first: null, segs: [],
    enable() { this.on = true; },
    disable() { this.on = false; this.first = null; marker.visible = false; liveLine.visible = false; render(); },
    hover(e) {
      if (!this.on) return;
      const p = pick(e);
      if (!p) { marker.visible = false; if (this.first) liveLine.visible = false; render(); return; }
      marker.visible = true;
      marker.position.copy(p.point);
      marker.material.color.setHex(SNAP_COLORS[p.type] ?? MEASURE_COLOR);
      if (this.first) { liveLine.visible = true; setLinePts(liveLine, this.first, p.point); }
      render();
    },
    place(e) {
      if (!this.on) return;
      const p = pick(e);
      if (!p) return;
      if (!this.first) {
        this.first = p.point.clone();
        liveLine.visible = true;
        setLinePts(liveLine, this.first, p.point);
      } else {
        const a = this.first, b = p.point.clone();
        const line = mkLine();
        setLinePts(line, a, b);
        measureGroup.add(line);
        const dx = Math.abs(b.x - a.x), dy = Math.abs(b.y - a.y), dz = Math.abs(b.z - a.z);
        const el = document.createElement('div');
        el.innerHTML =
          `<div style="font-weight:600;color:#ffcf70">${fmtMm(a.distanceTo(b))}</div>` +
          `<div style="font-size:10px;color:#c9a24a;margin-top:1px">X ${fmtNum(dx)} · Y ${fmtNum(dy)} · Z ${fmtNum(dz)}</div>`;
        Object.assign(el.style, {
          position: 'absolute', transform: 'translate(-50%,-50%)', pointerEvents: 'none', textAlign: 'center',
          font: '11px system-ui, sans-serif', whiteSpace: 'nowrap',
          background: 'rgba(17,24,39,0.85)', border: '1px solid #78561b', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '2px 6px',
        });
        labelLayer?.appendChild(el);
        this.segs.push({ line, a: a.clone(), b, el });
        this.first = null;
        liveLine.visible = false;
      }
      render();
    },
    escape() { if (this.first) { this.first = null; liveLine.visible = false; render(); } },
    clearAll() {
      for (const s of this.segs) { measureGroup.remove(s.line); s.line.geometry.dispose(); s.el.remove(); }
      this.segs = [];
      this.first = null; marker.visible = false; liveLine.visible = false;
      render();
    },
    // T2236: the marker keeps a constant size ON SCREEN — rescaled from world units per pixel at
    // its depth before every frame (it used to be 1.2% of the model radius, so it grew with zoom).
    // The lines are 1px THREE.Line and the labels are DOM, so they are screen-sized already.
    scaleMarker() {
      if (!marker.visible) return;
      const cam = getCamera();
      const h = canvas.clientHeight || canvas.getBoundingClientRect().height || 1;
      const depth = marker.position.clone().sub(cam.position).dot(cam.getWorldDirection(new THREE.Vector3()));
      marker.scale.setScalar(Math.max(unitsPerPx(Math.abs(depth), h) * MARKER_PX, 1e-9));
    },
    reposition() {
      if (!this.segs.length) return;
      const rect = canvas.getBoundingClientRect();
      for (const s of this.segs) {
        const mid = s.a.clone().add(s.b).multiplyScalar(0.5);
        const sc = projectPx(mid, rect);
        if (sc.behind) { s.el.style.display = 'none'; }
        else { s.el.style.display = 'block'; s.el.style.left = `${sc.x}px`; s.el.style.top = `${sc.y}px`; }
      }
    },
  };
  return measure;
}

export default function StepView({ url, name, fileName, size, downloadUrl, fileSig, fileExp }) {
  const mountRef = useRef(null);
  const labelLayerRef = useRef(null);
  const engineRef = useRef(null);
  const workerRef = useRef(null);
  const snapRef = useRef({ ...DEFAULT_SNAP });   // imperative mirror for pointer handlers
  const [status, setStatus] = useState('loading');   // loading | preparing | parsing | ready | error | blocked
  const [error, setError] = useState('');
  const [prepText, setPrepText] = useState('');        // T2321: what the server is doing while we wait
  const [blockInfo, setBlockInfo] = useState(null);    // T2321: {title, detail} when the SERVER refuses
  const [showEdges, setShowEdges] = useState(true);
  const [bgColor, setBgColor] = useState(BG);
  const [showBg, setShowBg] = useState(false);
  const [measuring, setMeasuring] = useState(false);
  const [snapEnabled, setSnapEnabled] = useState(() => ({ ...DEFAULT_SNAP }));
  const [section, setSection] = useState({ on: false, axis: 'x', flip: false, pos: 0 });
  const [orthoOn, setOrthoOn] = useState(false);       // T2222: active camera is ortho (toggle state)
  const bgColorRef = useRef(BG);

  // ── build the scene + parse the model once per source ──────────────────────
  useEffect(() => {
    let cancelled = false;
    const mount = mountRef.current;
    if (!mount) return;

    // T116-S11: refuse up front — known size (from Baserow attachment metadata, no
    // network round-trip needed) beats BLOCK_BYTES → skip fetch/WASM/renderer entirely.
    // T2321: a STEP over the limit goes through the server-side derivative instead.
    const viaDerivative = needsDerivative(name, size);
    if (size > BLOCK_BYTES && !viaDerivative) {
      setBlockInfo(null);
      setStatus('blocked');
      return () => {};
    }

    const labelLayer = labelLayerRef.current;

    setStatus('loading'); setError(''); setShowEdges(true); setShowBg(false); setMeasuring(false); setSection({ on: false, axis: 'x', flip: false, pos: 0 });
    setOrthoOn(false);   // T2222: every new model opens in perspective

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(bgColorRef.current);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.localClippingEnabled = true;   // T116-S4: per-material clipping planes
    const canvas = renderer.domElement;
    canvas.style.display = 'block';
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.touchAction = 'none';
    mount.appendChild(canvas);

    const perspCam = new THREE.PerspectiveCamera(45, 1, 0.01, 1e6);
    perspCam.position.set(1, 1, 1);
    let camera = perspCam;   // T2222: the ACTIVE camera — the rig swaps it to ortho and back

    const headlight = new THREE.DirectionalLight(0xffffff, 2.4);
    camera.add(headlight);
    scene.add(camera);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x2a2f3a, 1.1));
    scene.add(new THREE.AmbientLight(0xffffff, 0.35));

    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = false;
    controls.rotateSpeed = 0.9;

    const modelGroup = new THREE.Group();
    const edgeGroup = new THREE.Group();
    scene.add(modelGroup);
    scene.add(edgeGroup);


    const engine = {
      scene, renderer, camera, controls, modelGroup, edgeGroup,
      center: new THREE.Vector3(), radius: 1, fit: null, measure: null, centers: [], box: null, clip: null,
    };
    engineRef.current = engine;

    const render = () => { engine.measure?.scaleMarker?.(); renderer.render(scene, camera); engine.measure?.reposition?.(); };

    // T2222: perspective/ortho rig (cadCamera.js); onChange re-points every renderer of `camera`.
    const rig = createCameraRig({
      persp: perspCam, controls, light: headlight, scene,
      onChange: (cam) => { camera = cam; engine.camera = cam; canvas.dataset.camera = cam.type; setOrthoOn(!!cam.isOrthographicCamera); },   // PerspectiveCamera has no isOrthographicCamera (undefined)
    });
    canvas.dataset.camera = perspCam.type;   // the active camera, readable by headless checks
    engine.rig = rig;

    const setSize = () => {
      const w = mount.clientWidth || 1, h = mount.clientHeight || 1;
      renderer.setSize(w, h, false);
      rig.setAspect(w / h);
      render();
    };
    const ro = new ResizeObserver(setSize);
    ro.observe(mount);
    setSize();

    controls.addEventListener('change', render);

    const fitDist = () => (engine.radius / Math.sin(THREE.MathUtils.degToRad(perspCam.fov) / 2)) * 1.15;
    const placeCamera = (dir) => {   // dir: unit vector target → camera
      const { center, radius } = engine;
      const dist = fitDist();
      camera.position.copy(center).add(dir.clone().multiplyScalar(dist));
      if (camera.isOrthographicCamera) rig.frameOrtho(dist, radius);
      else { camera.near = Math.max(radius / 1000, 0.001); camera.far = dist + radius * 4; camera.updateProjectionMatrix(); }
      controls.target.copy(center);
      controls.update();
      render();
    };
    const tween = createViewTween(() => camera, controls, placeCamera);   // T2220
    const stopAnim = tween.stop;
    const fit = () => { stopAnim(); placeCamera(new THREE.Vector3(1, 0.7, 1).normalize()); };
    engine.fit = fit;
    Object.assign(engine, rig.viewModes({ tween, getRadius: () => engine.radius, render }));   // T2222: setView/toggleOrtho
    controls.addEventListener('start', stopAnim);   // user grabs the model → stop the tween

    const measure = createMeasureController({
      scene, getCamera: () => camera, unitsPerPx: rig.unitsPerPx, canvas, engine, snapRef, labelLayer, render,
    });
    engine.measure = measure;

    // ── section (T116-S4) with filled cut faces (T2600) ── sectionCaps.js
    const clip = createSection({ scene, modelGroup, edgeGroup, engine, canvas, render });
    engine.clip = clip;

    let downXY = null;
    const onPointerDown = (e) => { downXY = { x: e.clientX, y: e.clientY }; };
    const onPointerMove = (e) => {
      // T2222: a rotate DRAG (past the click threshold, so a measure click never flips it) out of
      // an ortho view returns to perspective; pan/zoom stay ortho.
      if (downXY && Math.hypot(e.clientX - downXY.x, e.clientY - downXY.y) >= CLICK_PX && rig.followGesture(engine.radius)) render();
      if (measure.on) measure.hover(e);
      zoomLabelUnder(labelLayer, e.clientX, e.clientY);
    };
    const onPointerUp = (e) => {
      if (measure.on && downXY && Math.hypot(e.clientX - downXY.x, e.clientY - downXY.y) < CLICK_PX) measure.place(e);
      downXY = null;
    };
    const onKeyDown = (e) => { if (e.key === 'Escape' && measure.on && measure.first) { e.stopPropagation(); measure.escape(); } };
    const disposeZoomToCursor = attachZoomToCursor({ mount, canvas, controls, getCamera: () => camera, surfaces: clip.surfaces, isClipped: clip.hides });   // T2236
    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointermove', onPointerMove);
    canvas.addEventListener('pointerup', onPointerUp);
    window.addEventListener('keydown', onKeyDown, true);

    // T2321: large STEP — wait for / fetch the server GLB, decode in glbWorker (stepDerivative.js).
    const disposeDerivative = viaDerivative ? openDerivative({
      file: { name: fileName, label: name, size, sig: fileSig, exp: fileExp }, isCancelled: () => cancelled,
      engine, render, canvas, setStatus, setError, setPrepText, setBlockInfo,
      onDrawn: () => captureThumbnailIfMissing(() => !cancelled, renderer, scene, camera, canvas, () => bgColorRef.current, fileName, name, { sig: fileSig, exp: fileExp, size }),
    }) : null;

    // ── fetch → parse (occt worker OR a direct three.js loader) → rebuild scene ──
    if (!viaDerivative) (async () => {
      try {
        const resp = await fetch(url, { credentials: 'same-origin' });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        if (cancelled) return;

        const buffer = await blob.arrayBuffer();
        if (cancelled) return;

        const ext = (name || '').split('.').pop().toLowerCase();

        // T116-S12/S13: plain mesh formats — three.js loaders, main thread, no WASM worker.
        if (MESH_EXTS.has(ext)) {
          setStatus('parsing');
          // yield one tick so "Building 3D model…" actually paints before the parse
          await new Promise((r) => setTimeout(r, 0));
          if (cancelled) return;
          try {
            const meshes = await parseMeshFile(ext, buffer);   // meshLoaders.js
            if (!meshes.some((m) => m.position.length)) throw new Error('This model contains no drawable geometry');
            if (cancelled) return;
            buildScene(meshes, engine, render);
            engine.centers = detectCircleCenters(collectEdgeSegments(engine.edgeGroup.children));
            engine.fit();
            setStatus('ready');
            if (fileName) captureThumbnailIfMissing(() => !cancelled, renderer, scene, camera, canvas, () => bgColorRef.current, fileName, name, { sig: fileSig, exp: fileExp });
          } catch (pe) {
            if (!cancelled) { setError((pe && pe.message) || 'Could not read this model'); setStatus('error'); }
          }
          return;
        }

        // STEP/STP (occt-import-js WASM, off the main thread)
        const worker = new OcctWorker();
        workerRef.current = worker;

        const timeout = setTimeout(() => {
          if (cancelled) return;
          worker.terminate(); workerRef.current = null;
          setError('Timed out reading this model (90s) — it may be too large to preview in the browser.');
          setStatus('error');
        }, PARSE_TIMEOUT_MS);

        worker.onmessage = (ev) => {
          const d = ev.data || {};
          if (d.stage === 'parsing') { if (!cancelled) setStatus('parsing'); return; }
          clearTimeout(timeout);
          if (cancelled) { worker.terminate(); workerRef.current = null; return; }
          if (!d.ok) {
            setError(d.error || 'Could not read this model'); setStatus('error');
            worker.terminate(); workerRef.current = null; return;
          }
          try {
            buildScene(d.meshes, engine, render);
            // snap index (edge segments → circle centres) comes precomputed from the worker (T2235)
            engine.centers = Array.isArray(d.centers)
              ? d.centers.map((c) => ({ point: new THREE.Vector3(c.x, c.y, c.z), radius: c.radius }))
              : detectCircleCenters(collectEdgeSegments(engine.edgeGroup.children));
            engine.fit();
            setStatus('ready');
            if (fileName) captureThumbnailIfMissing(() => !cancelled, renderer, scene, camera, canvas, () => bgColorRef.current, fileName, name, { sig: fileSig, exp: fileExp });
          } catch (be) {
            setError((be && be.message) || String(be)); setStatus('error');
          }
          worker.terminate(); workerRef.current = null;
        };
        worker.onerror = (ev) => {
          clearTimeout(timeout);
          if (cancelled) return;
          setError((ev && ev.message) || 'CAD worker failed'); setStatus('error');
          worker.terminate(); workerRef.current = null;
        };

        worker.postMessage({ buffer, ext, linearDeflection: 0.001 }, [buffer]);
      } catch (e) {
        if (!cancelled) { setError((e && e.message) || String(e)); setStatus('error'); }
      }
    })();

    // ── teardown ──
    return () => {
      cancelled = true;
      disposeDerivative?.();
      clip.dispose();
      stopAnim();
      ro.disconnect();
      controls.removeEventListener('change', render);
      controls.removeEventListener('start', stopAnim);
      controls.dispose();
      canvas.removeEventListener('pointerdown', onPointerDown);
      canvas.removeEventListener('pointermove', onPointerMove);
      canvas.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('keydown', onKeyDown, true);
      disposeZoomToCursor();
      if (labelLayer) labelLayer.textContent = '';
      if (workerRef.current) { workerRef.current.terminate(); workerRef.current = null; }
      scene.traverse((o) => {
        o.geometry?.dispose?.();
        const m = o.material;
        if (Array.isArray(m)) m.forEach((x) => x?.dispose?.());
        else m?.dispose?.();
      });
      renderer.dispose();
      if (canvas.parentNode === mount) mount.removeChild(canvas);
      engineRef.current = null;
    };
  }, [url, name, fileName, size]);

  // ── controls ──
  const toggleEdges = useCallback(() => {
    setShowEdges((prev) => {
      const next = !prev;
      const engine = engineRef.current;
      if (engine) { engine.edgeGroup.visible = next; engine.renderer.render(engine.scene, engine.camera); }
      return next;
    });
  }, []);

  const applyBg = useCallback((color) => {
    setBgColor(color);
    bgColorRef.current = color;
    setShowBg(false);
    const engine = engineRef.current;
    if (engine?.scene) {
      engine.scene.background = new THREE.Color(color);
      engine.renderer.render(engine.scene, engine.camera);
    }
  }, []);

  const fitToView = useCallback(() => { engineRef.current?.fit?.(); }, []);
  const setStdView = useCallback((v) => { engineRef.current?.setView?.(v); }, []);
  const toggleOrtho = useCallback(() => { engineRef.current?.toggleOrtho?.(); }, []);   // state follows rig onChange

  const toggleMeasure = useCallback(() => {
    const engine = engineRef.current;
    if (!engine?.measure) return;
    const next = !engine.measure.on;
    if (next) engine.measure.enable(); else engine.measure.disable();
    setMeasuring(next);
  }, []);

  const clearMeasure = useCallback(() => { engineRef.current?.measure?.clearAll?.(); }, []);

  // ── section / clipping plane controls (T116-S4) ──
  const toggleSection = useCallback(() => {
    setSection((s) => {
      const on = !s.on;
      const b = engineRef.current?.box;
      const pos = on && b ? (b.min[s.axis] + b.max[s.axis]) / 2 : s.pos;
      const engine = engineRef.current;
      if (engine?.clip) { if (on) engine.clip.update(s.axis, s.flip, pos); engine.clip.apply(on); }
      return { ...s, on, pos };
    });
  }, []);
  const setSectionAxis = useCallback((axis) => {
    setSection((s) => {
      const b = engineRef.current?.box;
      const pos = b ? (b.min[axis] + b.max[axis]) / 2 : s.pos;
      engineRef.current?.clip?.update(axis, s.flip, pos);
      return { ...s, axis, pos };
    });
  }, []);
  const setSectionPos = useCallback((pos) => {
    setSection((s) => { engineRef.current?.clip?.update(s.axis, s.flip, pos); return { ...s, pos }; });
  }, []);
  const toggleSectionFlip = useCallback(() => {
    setSection((s) => { const flip = !s.flip; engineRef.current?.clip?.update(s.axis, flip, s.pos); return { ...s, flip }; });
  }, []);

  const toggleSnapType = useCallback((id) => {
    setSnapEnabled((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      snapRef.current = next;
      return next;
    });
  }, []);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', background: '#0d1117', borderRadius: 'calc(8px * var(--radius-factor, 1))', overflow: 'hidden' }}>
      <div ref={mountRef} style={{ position: 'absolute', inset: 0 }} />
      <div ref={labelLayerRef} style={{ position: 'absolute', inset: 0, zIndex: 1, pointerEvents: 'none' }} />

      {status === 'ready' && (
        <>
          {/* toolbar (top-right) */}
          <div style={{ position: 'absolute', top: 10, right: 10, display: 'flex', gap: 6, zIndex: 2 }}>
            <ToolBtn title="Measure distance" active={measuring} onClick={toggleMeasure}><Ruler size={14} /></ToolBtn>
            <ToolBtn title="Section" active={section.on} onClick={toggleSection}><Scissors size={14} /></ToolBtn>
            <ToolBtn title="Background" active={showBg} onClick={() => setShowBg((s) => !s)}><Palette size={14} /></ToolBtn>
            <ToolBtn title="Show edges" active={showEdges} onClick={toggleEdges}><Box size={14} /></ToolBtn>
            <ToolBtn title={orthoOn ? 'Orthographic projection (click for perspective)' : 'Perspective projection (click for orthographic)'}
              active={orthoOn} onClick={toggleOrtho}><Axis3d size={14} /></ToolBtn>
            <ToolBtn title="Fit to view" onClick={fitToView}><Maximize2 size={14} /></ToolBtn>
          </div>

          <StdViewBar onView={setStdView} />{/* T2220: standard views, top-left */}

          {/* background swatch popover (click-away closes) */}
          {showBg && (
            <>
              <div onClick={() => setShowBg(false)} style={{ position: 'absolute', inset: 0, zIndex: 2 }} />
              <div style={{
                position: 'absolute', top: 48, right: 10, zIndex: 3, display: 'flex', gap: 8,
                background: 'rgba(17,24,39,0.96)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 8,
                boxShadow: 'var(--shadow-menu)',
              }}>
                {BG_PRESETS.map((b) => {
                  const active = bgColor === b.value;
                  return (
                    <button key={b.name} title={b.name} onClick={() => applyBg(b.value)}
                      style={{
                        width: 26, height: 26, borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer', padding: 0,
                        background: '#' + b.value.toString(16).padStart(6, '0'),
                        border: active ? '2px solid #f47c20' : '1px solid #4b5563',
                        boxShadow: active ? '0 0 0 2px rgba(244,124,32,0.25)' : 'none',
                      }} />
                  );
                })}
              </div>
            </>
          )}

          {/* bottom bar: measure/hint on the LEFT, section on the RIGHT, one flex row.
              Both used to be anchored on their own (measure left, section centred) and overlapped
              as soon as the snap chips ran past the middle. Wrapping is wrap-reverse so a cramped
              viewport stacks section ABOVE the measure bar instead of on top of it. The container
              spans the full width, so it must not eat pointer events meant for the canvas. */}
          <div style={{
            position: 'absolute', left: 10, right: 10, bottom: 10, zIndex: 2,
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            gap: 8, flexWrap: 'wrap-reverse', pointerEvents: 'none',
          }}>
          {measuring ? (
            <div style={{
              pointerEvents: 'auto', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0,
              background: 'rgba(17,24,39,0.92)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '6px 8px',
            }}>
              <span style={{ fontSize: 10, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.4 }}>Snap</span>
              {SNAP_TYPES.map((t) => {
                const on = !!snapEnabled[t.id];
                const dot = '#' + (SNAP_COLORS[t.id] ?? 0xffb020).toString(16).padStart(6, '0');
                return (
                  <button key={t.id} onClick={() => toggleSnapType(t.id)} title={t.label}
                    style={{
                      display: 'flex', alignItems: 'center', gap: 5, padding: '2px 8px', borderRadius: 999, cursor: 'pointer', fontSize: 11, fontWeight: 600,
                      background: on ? 'rgba(255,176,32,0.16)' : 'transparent',
                      border: '1px solid ' + (on ? '#f0a020' : '#374151'),
                      color: on ? '#ffcf70' : '#9ca3af',
                    }}>
                    <span style={{ width: 8, height: 8, borderRadius: '50%', background: dot, opacity: on ? 1 : 0.4 }} />{t.label}
                  </button>
                );
              })}
              <span style={{ width: 1, height: 16, background: '#374151' }} />
              <span style={{ fontSize: 11, color: '#9ca3af' }}>Click two points · <span style={{ color: '#d1d5db' }}>Esc</span></span>
              <button onClick={clearMeasure}
                style={{ background: 'none', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', color: '#d1d5db', cursor: 'pointer', fontSize: 11, padding: '2px 8px' }}>
                Clear
              </button>
            </div>
          ) : (
            <div style={{
              fontSize: 11, color: '#9ca3af',
              background: 'rgba(17,24,39,0.7)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 8px', pointerEvents: 'none',
            }}>
              {isTouchUI() ? 'Drag to rotate · pinch to zoom · two fingers to pan' : 'Drag to rotate · scroll to zoom · right-drag to pan'}
            </div>
          )}

          {/* section / clipping plane panel (bottom-right of the shared row) */}
          {section.on && engineRef.current?.box && (
            <div style={{
              pointerEvents: 'auto', marginLeft: 'auto',
              display: 'flex', alignItems: 'center', gap: 10,
              background: 'rgba(17,24,39,0.92)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '6px 10px',
            }}>
              <span style={{ fontSize: 10, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.4 }}>Section</span>
              <div style={{ display: 'flex', gap: 4 }}>
                {['x', 'y', 'z'].map((a) => (
                  <button key={a} onClick={() => setSectionAxis(a)}
                    style={{
                      width: 24, height: 24, borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer', fontSize: 11, fontWeight: 700, textTransform: 'uppercase',
                      background: section.axis === a ? 'rgba(244,124,32,0.16)' : 'transparent',
                      border: '1px solid ' + (section.axis === a ? '#f47c20' : '#374151'),
                      color: section.axis === a ? '#f47c20' : '#9ca3af',
                    }}>{a}</button>
                ))}
              </div>
              <input type="range"
                min={engineRef.current.box.min[section.axis]}
                max={engineRef.current.box.max[section.axis]}
                step={Math.max((engineRef.current.box.max[section.axis] - engineRef.current.box.min[section.axis]) / 200, 1e-4)}
                value={section.pos}
                onChange={(e) => setSectionPos(parseFloat(e.target.value))}
                style={{ width: 160, accentColor: '#f47c20' }} />
              <button onClick={toggleSectionFlip} title="Flip side"
                style={{ background: 'none', border: '1px solid ' + (section.flip ? '#f47c20' : '#374151'), borderRadius: 'calc(8px * var(--radius-factor, 1))', color: section.flip ? '#f47c20' : '#d1d5db', cursor: 'pointer', fontSize: 11, padding: '3px 8px' }}>
                Flip
              </button>
            </div>
          )}
          </div>
        </>
      )}

      {/* loading / parsing */}
      {status === 'preparing' && <PreparingOverlay text={prepText} />}

      {(status === 'loading' || status === 'parsing') && (
        <div style={overlayStyle}>
          <Loader2 size={26} style={{ color: '#9ca3af', animation: 'spin 1s linear infinite' }} />
          <p style={{ fontSize: 13, color: '#9ca3af' }}>
            {status === 'parsing' ? 'Building 3D model…' : 'Loading 3D engine…'}
          </p>
          <style>{'@keyframes spin{to{transform:rotate(360deg)}}'}</style>
        </div>
      )}

      {/* blocked — file over BLOCK_BYTES, never fetched/parsed (T116-S11) */}
      {status === 'blocked' && <BlockedOverlay info={blockInfo} size={size} downloadUrl={downloadUrl} />}

      {/* error */}
      {status === 'error' && (
        <div style={overlayStyle}>
          <AlertTriangle size={30} strokeWidth={1.4} style={{ color: '#f59e0b' }} />
          <p style={{ fontSize: 13, color: '#f3f4f6', fontWeight: 500 }}>Can’t preview this model</p>
          <p style={{ fontSize: 12, color: '#9ca3af', textAlign: 'center', padding: '0 24px', wordBreak: 'break-word' }}>{error}</p>
        </div>
      )}
    </div>
  );
}

// T2321: StepView's wiring of a server-side derivative (stepDerivative.js): which state each
// answer sets, and how the two worker answers land in the scene. Outside the component
// only because it reads nothing but what it is handed.
function openDerivative({ file, isCancelled, engine, render, canvas, setStatus, setError, setPrepText, setBlockInfo, onDrawn }) {
  return loadDerivative(file, isCancelled, {
    onWaiting: (st) => { setPrepText(preparingText(st, file.size)); setStatus('preparing'); },
    onBlocked: (info) => { setBlockInfo(info); setStatus('blocked'); },
    onStage: (s) => setStatus(s),
    onError: (msg) => { setError(msg); setStatus('error'); },
    onMeshes: (meshes) => {
      buildScene(meshes, engine, render);
      engine.fit();
      setStatus('ready');
      canvas.dataset.edges = 'pending';   // readable by headless checks
      onDrawn();
    },
    onEdges: (edgesByShare, centers) => {
      attachEdges(engine, edgesByShare, render);
      engine.centers = centers.map((c) => ({ point: new THREE.Vector3(c.x, c.y, c.z), radius: c.radius }));
      canvas.dataset.edges = 'ready';
    },
  });
}

// T2321: the server is still converting a large STEP — the viewer keeps asking.
function PreparingOverlay({ text }) {
  return (
    <div style={overlayStyle} data-cad-state="preparing">
      <Loader2 size={26} style={{ color: '#9ca3af', animation: 'spin 1s linear infinite' }} />
      <p style={{ fontSize: 13, color: '#f3f4f6', fontWeight: 500 }}>Preparing 3D preview…</p>
      <p style={{ fontSize: 12, color: '#9ca3af', textAlign: 'center', padding: '0 24px', maxWidth: 460 }}>{text}</p>
      <p style={{ fontSize: 12, color: '#6b7280', textAlign: 'center', padding: '0 24px' }}>
        It opens here by itself when ready — you can also close this and come back later.
      </p>
      <style>{'@keyframes spin{to{transform:rotate(360deg)}}'}</style>
    </div>
  );
}

// No preview: the file is over BLOCK_BYTES and never fetched (T116-S11), or — for a large
// STEP — the SERVER said why there will be none (`info`, T2321).
function BlockedOverlay({ info, size, downloadUrl }) {
  return (
    <div style={overlayStyle} data-cad-state="blocked">
      <AlertTriangle size={30} strokeWidth={1.4} style={{ color: '#f59e0b' }} />
      <p style={{ fontSize: 13, color: '#f3f4f6', fontWeight: 500 }}>{info?.title || 'File too large to preview'}</p>
      <p style={{ fontSize: 12, color: '#9ca3af', textAlign: 'center', padding: '0 24px', wordBreak: 'break-word' }}>
        {info?.detail || `${(size / (1024 * 1024)).toFixed(1)} MB — in-browser 3D preview is limited to ${BLOCK_BYTES / (1024 * 1024)} MB.`}
      </p>
      {downloadUrl && (
        <a href={downloadUrl} download
          style={{
            pointerEvents: 'auto', textDecoration: 'none', marginTop: 2,
            display: 'inline-flex', alignItems: 'center', gap: 6,
            padding: '7px 14px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontSize: 12, fontWeight: 600,
            background: 'rgba(244,124,32,0.14)', border: '1px solid #f47c20', color: '#f47c20',
          }}>
          <Download size={14} /> Download file instead
        </a>
      )}
    </div>
  );
}

function ToolBtn({ children, title, onClick, active }) {
  return (
    // active undefined = not a toggle (no aria-pressed); true/false = pressed state.
    <button title={title} onClick={onClick} aria-pressed={active === undefined ? undefined : (active ? 'true' : 'false')}
      style={{
        width: 32, height: 32, display: 'flex', alignItems: 'center', justifyContent: 'center',
        borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer',
        background: active ? 'rgba(244,124,32,0.16)' : 'rgba(17,24,39,0.85)',
        border: active ? '1px solid #f47c20' : '1px solid #374151',
        color: active ? '#f47c20' : '#d1d5db',
      }}>
      {children}
    </button>
  );
}
