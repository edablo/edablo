// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/DxfView.jsx
// T116-S0: in-panel DXF (2D) preview via three-dxf-viewer — orthographic
// pan/zoom/fit + layer on/off. File stays on tenant infra (/api/file proxy).
// T116-S1: distance-measure tool (Ruler) — click two points → distance in the
// drawing's units ($INSUNITS via viewer.unit), snapping to geometry.
// T116-S8: multi-OSNAP — choose what to snap to (Endpoint / Midpoint / Center /
// Quadrant) via chips on the measure bar; the marker's shape shows the hit type.
// Snap is our own (pixel radius) over SnapsHelper (which needs OrbitControls'
// target + a fixed world-unit radius); typed targets come from measure.js.
//
// 2D nav is a plain orthographic camera (drag = pan, wheel = zoom-to-cursor via
// an asymmetric frustum) — intentionally NOT OrbitControls. three is pinned to
// 0.171.0 (three-dxf-viewer's exact dep) → one hoisted instance. Rendering is
// on-demand: render() after load and on every pan/zoom/resize/layer/measure.
// T116-S14: drawing-scale factor for measurement. Exported DXFs are often laid
// out in SHEET units (coords ~ A3/A2 mm), so $INSUNITS ("mm") is the sheet unit,
// not the real one; true size = measured x scale (Podzialka, e.g. 1:30 -> x30).
// Scale is typed on the measure bar (parseScale accepts "1:30", "2:1" or a bare
// multiplier) and applied to the label; auto-detected on load where possible.
// T116-S15: auto-detect that scale from the title-block ratio cell or DIMLFAC
// (group 144, scanned from raw text since dxf-parser drops it) and prefill the
// Scale field (flagged "auto"); a manual edit clears the auto flag.

import { useEffect, useRef, useState, useCallback } from 'react';
import { collatorCompare } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import * as THREE from 'three';
import { DXFViewer } from 'three-dxf-viewer';

// T1350: three-dxf-viewer's WMF decoder loads its own copy of WMFJS by appending
// `<script src="data:text/javascript;base64,...">` to the head, from a constructor
// that neither awaits nor catches it. Our CSP (T1230) forbids `data:` scripts, so on
// EVERY DXF open that script was blocked, the onerror rejected an unhandled promise,
// and a CSP report went out -- 159 of them by the 2026-09-02 audit, on a real northwind
// record page. The preview itself was never broken; it was pure noise.
// `window.WMFJS ||` is the library's own short-circuit: give it the module and the
// injection never happens. rtf.js is three-dxf-viewer's OWN pinned dependency
// (3.0.9), hoisted to node_modules/rtf.js and present after `npm ci`, so the path
// resolves without a new install; it is imported dynamically so the 55 kB bundle
// stays inside the already-lazy CAD chunk. If that library ever drops rtf.js the
// import fails, we swallow it, and we are back to today's noise -- never to a broken
// viewer. Promoting rtf.js to a direct dependency is the follow-up if that happens.
let _wmfjsReady = null;
function ensureWmfjs() {
  if (_wmfjsReady) return _wmfjsReady;
  _wmfjsReady = (async () => {
    if (typeof window === 'undefined' || window.WMFJS) return;
    try {
      const mod = await import('rtf.js/dist/WMFJS.bundle.min.js');
      window.WMFJS = window.WMFJS || mod?.default || mod?.WMFJS || mod;
    } catch { /* leave it to the library's own loader (blocked by CSP, but harmless) */ }
  })();
  return _wmfjsReady;
}

import { Layers, Maximize2, AlertTriangle, Loader2, Eye, EyeOff, Ruler } from 'lucide-react';
import { measureLabelEl, zoomLabelUnder, collectSnapTargets, nearestSnapTarget, SNAP_TYPES, titleBlockScale, titleRatioFromText, dimlfacScale } from './measure';
// Font goes through Vite's asset pipeline (?url) → emitted into /panel/assets/
// (which the backend serves) with a hash. NOT public/fonts/: the SPA fallback
// returns index.html there and the FontLoader hung forever.
import fontUrl from './helvetiker_regular.typeface.json?url';
import { attachPinch } from '../../utils/pinchZoom.js';   // T1337
import { decodeDxfBytes } from './dxfEncoding';   // T1971: honour $DWGCODEPAGE (Polish text read as ?)
import { acadSigns } from './dxfSigns';   // T2597: %%c %%d %%p in texts

const FONT_URL = fontUrl;
const BG = 0x0d1117;
const MEASURE_COLOR = 0xffb020;  // amber — visible on the dark canvas
const SNAP_PX = 12;              // snap radius in screen pixels (zoom-independent)
const CLICK_PX = 5;              // pointerup within this of pointerdown = click, not pan
const MZ = 1;                    // z of measure geometry (above the drawing at z≈0)
const DEFAULT_SNAP = { endpoint: true, midpoint: true, center: true, quadrant: false };

// Parse a drawing scale ("1:30", "2:1", or a bare multiplier "30") into the
// factor that turns a measured (sheet-unit) distance into the real dimension.
// Returns null for invalid/empty input so callers can keep the last good value.
function parseScale(text) {
  const s = String(text ?? '').trim();
  if (!s) return null;
  const ratio = s.match(/^(\d*\.?\d+)\s*:\s*(\d*\.?\d+)$/);
  if (ratio) {
    const a = parseFloat(ratio[1]), b = parseFloat(ratio[2]);
    return a > 0 && b > 0 ? b / a : null;
  }
  const n = parseFloat(s);
  return Number.isFinite(n) && n > 0 ? n : null;
}

// Marker outline per snap type (unit shapes around origin; scaled to px each frame)
const MARKER_SHAPES = {
  endpoint: [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]],
  midpoint: [[0, 0.6], [-0.55, -0.4], [0.55, -0.4]],
  center: Array.from({ length: 18 }, (_, i) => { const a = (i / 18) * Math.PI * 2; return [Math.cos(a) * 0.55, Math.sin(a) * 0.55]; }),
  quadrant: [[0, 0.65], [0.65, 0], [0, -0.65], [-0.65, 0]],
};

export default function DxfView({ url, name }) {
  const mountRef = useRef(null);
  const labelLayerRef = useRef(null);        // absolute DOM layer for distance labels
  const engineRef = useRef(null);            // imperative Three.js handles (survive renders)
  const snapEnabledRef = useRef(DEFAULT_SNAP);
  const [status, setStatus] = useState('loading'); // loading | ready | error
  const [error, setError] = useState('');
  const [layers, setLayers] = useState([]);  // [{ name, color, visible }]
  const [showLayers, setShowLayers] = useState(false);
  const [measuring, setMeasuring] = useState(false);
  const [snapEnabled, setSnapEnabled] = useState(() => ({ ...DEFAULT_SNAP }));
  const [scaleText, setScaleText] = useState('1:1');  // drawing scale (Podzialka), e.g. "1:30"
  const [scaleAuto, setScaleAuto] = useState(false);  // true when scaleText came from auto-detect

  // ── build the scene once per source ──────────────────────────────────────
  useEffect(() => {
    let cancelled = false;
    const mount = mountRef.current;
    if (!mount) return;
    const labelLayer = labelLayerRef.current;

    setStatus('loading'); setError(''); setLayers([]); setShowLayers(false); setMeasuring(false);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(BG);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    const canvas = renderer.domElement;
    canvas.style.display = 'block';
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.touchAction = 'none';
    mount.appendChild(canvas);

    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
    camera.position.set(0, 0, 1000);

    const engine = { scene, renderer, camera, dxfObject: null, view: { cx: 0, cy: 0, halfH: 1 }, fit: null, unit: 0, scale: 1, measure: null };
    engineRef.current = engine;

    const render = () => renderer.render(scene, camera);
    const worldPerPixel = () => (2 * engine.view.halfH) / (mount.clientHeight || 1);

    // ── measure layer (T116-S1/S8) ────────────────────────────────────────────
    const measureGroup = new THREE.Group();
    scene.add(measureGroup);
    const lineMat = new THREE.LineBasicMaterial({ color: MEASURE_COLOR });
    // one marker outline per snap type; shown per hit type, scaled to pixels
    const markers = {};
    for (const [type, shape] of Object.entries(MARKER_SHAPES)) {
      const loop = new THREE.LineLoop(
        new THREE.BufferGeometry().setFromPoints(shape.map((p) => new THREE.Vector3(p[0], p[1], MZ))),
        new THREE.LineBasicMaterial({ color: MEASURE_COLOR }),
      );
      loop.visible = false;
      measureGroup.add(loop);
      markers[type] = loop;
    }
    const liveLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(), new THREE.Vector3(),
    ]), lineMat);
    liveLine.visible = false;
    measureGroup.add(liveLine);

    const measure = { on: false, targets: null, enabled: { ...snapEnabledRef.current }, current: null, live: null, segs: [], group: measureGroup, markers, liveLine };
    engine.measure = measure;

    const setLinePts = (line, a, b) => {
      const p = line.geometry.attributes.position;
      p.setXYZ(0, a.x, a.y, MZ); p.setXYZ(1, b.x, b.y, MZ);
      p.needsUpdate = true;
      line.geometry.computeBoundingSphere();
    };
    const mkSegLine = (a, b) => {
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(a.x, a.y, MZ), new THREE.Vector3(b.x, b.y, MZ),
      ]), lineMat);
      measureGroup.add(line);
      return line;
    };
    const projectToScreen = (x, y) => {
      const v = new THREE.Vector3(x, y, 0).project(camera);
      return { sx: (v.x * 0.5 + 0.5) * (mount.clientWidth || 1), sy: (-v.y * 0.5 + 0.5) * (mount.clientHeight || 1) };
    };
    let hoverXY = [null, null];   // last cursor (client px) over the canvas in measure mode
    const renderLabels = () => {
      const layer = labelLayer;
      if (!layer) return;
      layer.textContent = '';
      const add = (a, b, live) => {
        const { sx, sy } = projectToScreen((a.x + b.x) / 2, (a.y + b.y) / 2);
        layer.appendChild(measureLabelEl(a, b, engine.scale || 1, engine.unit, live, sx, sy));
      };
      measure.segs.forEach((s) => add(s.a, s.b, false));
      if (measure.current && measure.live) add(measure.current, measure.live, true);
      zoomLabelUnder(layer, hoverXY[0], hoverXY[1]);   // rebuilt labels keep the hover zoom
    };
    const hideMarkers = () => { for (const k in markers) markers[k].visible = false; };
    const updateMarker = (pt, type) => {
      hideMarkers();
      if (!pt) return;
      const m = markers[type] || markers.endpoint;
      const s = worldPerPixel() * SNAP_PX;
      m.position.set(pt.x, pt.y, 0);
      m.scale.set(s, s, 1);
      m.visible = true;
    };

    const applyView = () => {
      const w = mount.clientWidth || 1, h = mount.clientHeight || 1;
      const aspect = w / h;
      const { cx, cy, halfH } = engine.view;
      const halfW = halfH * aspect;
      camera.left = cx - halfW; camera.right = cx + halfW;
      camera.top = cy + halfH;  camera.bottom = cy - halfH;
      camera.updateProjectionMatrix();
      if (measure.on) {
        const s = worldPerPixel() * SNAP_PX;
        for (const k in markers) if (markers[k].visible) markers[k].scale.set(s, s, 1);
      }
      render();
      if (measure.on) renderLabels();
    };

    const setSize = () => {
      const w = mount.clientWidth || 1, h = mount.clientHeight || 1;
      renderer.setSize(w, h, false);
      applyView();
    };

    const ro = new ResizeObserver(setSize);
    ro.observe(mount);

    // client px → world XY (mirrors the wheel-zoom math; measure-only)
    const clientToWorld = (clientX, clientY) => {
      const rect = canvas.getBoundingClientRect();
      const w = rect.width || 1, h = rect.height || 1;
      const nx = (clientX - rect.left) / w, ny = (clientY - rect.top) / h;
      const aspect = w / h;
      const halfH = engine.view.halfH, halfW = halfH * aspect;
      return { x: (engine.view.cx - halfW) + nx * 2 * halfW, y: (engine.view.cy + halfH) - ny * 2 * halfH };
    };
    const snapAt = (clientX, clientY) => {
      const w = clientToWorld(clientX, clientY);
      const snap = measure.targets ? nearestSnapTarget(measure.targets, w.x, w.y, worldPerPixel() * SNAP_PX, measure.enabled) : null;
      return snap ? { x: snap.x, y: snap.y, type: snap.type } : { x: w.x, y: w.y, type: null };
    };
    const measureHover = (clientX, clientY) => {
      const pt = snapAt(clientX, clientY);
      updateMarker(pt.type ? pt : null, pt.type);
      if (measure.current) { measure.live = pt; setLinePts(liveLine, measure.current, pt); liveLine.visible = true; }
      render(); renderLabels();
    };
    const measureCommit = (clientX, clientY) => {
      const pt = snapAt(clientX, clientY);
      if (!measure.current) {
        measure.current = pt; measure.live = pt;
        setLinePts(liveLine, pt, pt); liveLine.visible = true;
      } else {
        measure.segs.push({ a: measure.current, b: pt });
        mkSegLine(measure.current, pt);
        measure.current = null; measure.live = null; liveLine.visible = false;
      }
      render(); renderLabels();
    };
    const cancelCurrent = () => {
      measure.current = null; measure.live = null; liveLine.visible = false;
      hideMarkers(); render(); renderLabels();
    };
    const clearMeasure = () => {
      [...measureGroup.children].forEach((c) => {
        if (c !== liveLine && !Object.values(markers).includes(c) && c.isLine) { measureGroup.remove(c); c.geometry.dispose(); }
      });
      measure.segs = []; measure.current = null; measure.live = null;
      liveLine.visible = false; hideMarkers(); render(); renderLabels();
    };
    measure.enable = () => {
      if (!measure.targets && engine.dxfObject) measure.targets = collectSnapTargets(engine.dxfObject);
      measure.enabled = { ...snapEnabledRef.current };
      measure.on = true;
    };
    measure.disable = () => { measure.on = false; clearMeasure(); };
    measure.clearAll = clearMeasure;
    measure.escape = () => { if (measure.current) cancelCurrent(); else clearMeasure(); };
    measure.setEnabled = (next) => { measure.enabled = next; render(); };
    measure.setScale = (m) => { engine.scale = (m > 0 ? m : 1); render(); renderLabels(); };

    // ── pan / zoom (2D) ──
    let dragging = false, lastX = 0, lastY = 0, downX = 0, downY = 0;

    const onPointerDown = (e) => {
      if (e.pointerType === 'touch' && pinch.count() >= 2) { dragging = false; return; }   // T1337: two fingers = pinch
      dragging = true; lastX = e.clientX; lastY = e.clientY; downX = e.clientX; downY = e.clientY;
      canvas.setPointerCapture?.(e.pointerId);
    };
    const onPointerMove = (e) => {
      if (dragging) {
        const k = worldPerPixel();
        engine.view.cx -= (e.clientX - lastX) * k;
        engine.view.cy += (e.clientY - lastY) * k;
        lastX = e.clientX; lastY = e.clientY;
        applyView();
      } else if (measure.on) {
        hoverXY = [e.clientX, e.clientY];
        measureHover(e.clientX, e.clientY);
        zoomLabelUnder(labelLayer, e.clientX, e.clientY);
      }
    };
    const onPointerUp = (e) => {
      const wasDragging = dragging;
      dragging = false;
      canvas.releasePointerCapture?.(e.pointerId);
      if (measure.on && wasDragging && Math.hypot(e.clientX - downX, e.clientY - downY) < CLICK_PX) {
        measureCommit(e.clientX, e.clientY);
      }
    };
    // Zoom about a client-space anchor: the world point under it stays put.
    // Shared by the wheel (factor from deltaY) and the pinch (T1337: inverse of
    // the finger-distance ratio -- spreading fingers shrinks halfH = zooms in).
    const zoomAt = (clientX, clientY, factor) => {
      const rect = canvas.getBoundingClientRect();
      const w = rect.width || 1, h = rect.height || 1;
      const nx = (clientX - rect.left) / w;
      const ny = (clientY - rect.top) / h;
      const aspect = w / h;
      const halfH = engine.view.halfH, halfW = halfH * aspect;
      const worldX = (engine.view.cx - halfW) + nx * 2 * halfW;
      const worldY = (engine.view.cy + halfH) - ny * 2 * halfH;
      engine.view.halfH = Math.min(Math.max(halfH * factor, 1e-4), 1e9);
      const nHalfH = engine.view.halfH, nHalfW = nHalfH * aspect;
      engine.view.cx = worldX - (nx * 2 - 1) * nHalfW;
      engine.view.cy = worldY - (1 - ny * 2) * nHalfH;
      applyView();
    };
    const onWheel = (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, Math.exp((e.deltaY || 0) * 0.0015)); };
    const pinch = attachPinch(canvas, {
      onStart: () => { dragging = false; },
      onPinch: ({ factor, cx, cy, dx, dy }) => {
        zoomAt(cx, cy, 1 / factor);
        const k = worldPerPixel();
        engine.view.cx -= dx * k; engine.view.cy += dy * k;
        applyView();
      },
    });
    const onKeyDown = (e) => { if (e.key === 'Escape' && measure.on) { e.stopPropagation(); measure.escape(); } };

    canvas.addEventListener('pointercancel', onPointerUp);   // T1337: the browser took the gesture -- stop panning
    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointermove', onPointerMove);
    canvas.addEventListener('pointerup', onPointerUp);
    canvas.addEventListener('pointerleave', onPointerUp);
    canvas.addEventListener('wheel', onWheel, { passive: false });
    window.addEventListener('keydown', onKeyDown, true);

    // ── load + parse DXF ──
    (async () => {
      try {
        const resp = await fetch(url, { credentials: 'same-origin' });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const bytes = new Uint8Array(await resp.arrayBuffer());
        if (cancelled) return;
        const { text: rawText } = decodeDxfBytes(bytes);   // T1971: UTF-8 copy decoded by the drawing's $DWGCODEPAGE
        const file = new File([rawText], name || 'drawing.dxf', { type: 'image/vnd.dxf' });

        // Before the constructor: the WMF loader fires from inside it (see ensureWmfjs).
        await ensureWmfjs();
        if (cancelled) return;
        const viewer = new DXFViewer();
        viewer.onBeforeTextDraw = (t) => { t.text = acadSigns(t.text); };   // TEXT, MTEXT, dimensions
        let timeoutId;
        const dxf = await Promise.race([
          viewer.getFromFile(file, FONT_URL),
          new Promise((_, reject) => {
            timeoutId = setTimeout(() => reject(new Error('Timed out rendering this drawing (30s)')), 30000);
          }),
        ]).finally(() => clearTimeout(timeoutId));
        if (cancelled) return;
        if (!dxf) throw new Error('Could not parse this DXF file');

        scene.add(dxf);
        engine.dxfObject = dxf;
        engine.unit = viewer.unit ?? 0;   // $INSUNITS code (0 = unitless); drives measure labels

        // T116-S15: auto-detect drawing scale (Podzialka) to prefill the Scale field.
        // Title-block ratio cell first (parsed entities, then raw text), else DIMLFAC.
        let detected = titleBlockScale(viewer.lastDXF?.entities);
        if (!detected) {
          detected = titleRatioFromText(rawText) || dimlfacScale(rawText);
        }
        engine.scale = detected ? detected.factor : 1;
        if (!cancelled) { setScaleText(detected ? detected.ratio : '1:1'); setScaleAuto(!!detected); }

        const box = new THREE.Box3().setFromObject(dxf);
        if (box.isEmpty()) throw new Error('DXF contains no drawable geometry');
        const center = box.getCenter(new THREE.Vector3());
        const size = box.getSize(new THREE.Vector3());
        const aspect = (mount.clientWidth || 1) / (mount.clientHeight || 1);
        const halfH = Math.max(size.y / 2, (size.x / 2) / aspect, 1e-3) * 1.1;
        engine.view = { cx: center.x, cy: center.y, halfH };
        engine.fit = { ...engine.view };
        setSize();

        const map = new Map();
        dxf.traverse((o) => {
          const lname = o.userData?.entity?.layer;
          if (lname && !map.has(lname)) {
            let color;
            const c = o.material?.color;
            if (c && typeof c.getHexString === 'function') color = '#' + c.getHexString();
            map.set(lname, { name: lname, color, visible: true });
          }
        });
        if (!cancelled) {
          setLayers(Array.from(map.values()).sort((a, b) => collatorCompare(a.name, b.name)));
          setStatus('ready');
          render();
        }
      } catch (e) {
        if (!cancelled) { setError(e?.message || String(e)); setStatus('error'); }
      }
    })();

    // ── teardown ──
    return () => {
      cancelled = true;
      ro.disconnect();
      canvas.removeEventListener('pointerdown', onPointerDown);
      canvas.removeEventListener('pointermove', onPointerMove);
      canvas.removeEventListener('pointerup', onPointerUp);
      canvas.removeEventListener('pointerleave', onPointerUp);
      canvas.removeEventListener('wheel', onWheel);
      canvas.removeEventListener('pointercancel', onPointerUp);
      pinch.detach();
      window.removeEventListener('keydown', onKeyDown, true);
      if (labelLayer) labelLayer.textContent = '';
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
  }, [url, name]);

  // ── controls ──
  const fitToView = useCallback(() => {
    const engine = engineRef.current;
    if (!engine?.fit) return;
    engine.view = { ...engine.fit };
    const w = engine.renderer.domElement.clientWidth || 1;
    const h = engine.renderer.domElement.clientHeight || 1;
    const aspect = w / h;
    const { cx, cy, halfH } = engine.view;
    const halfW = halfH * aspect;
    engine.camera.left = cx - halfW; engine.camera.right = cx + halfW;
    engine.camera.top = cy + halfH;  engine.camera.bottom = cy - halfH;
    engine.camera.updateProjectionMatrix();
    engine.renderer.render(engine.scene, engine.camera);
  }, []);

  const toggleLayer = useCallback((lname) => {
    const cur = layers.find((l) => l.name === lname);
    const nextVisible = !(cur?.visible ?? true);
    setLayers((prev) => prev.map((l) => (l.name === lname ? { ...l, visible: nextVisible } : l)));
    const engine = engineRef.current;
    if (engine?.dxfObject) {
      engine.dxfObject.traverse((o) => {
        if (o.userData?.entity?.layer === lname) o.visible = nextVisible;
      });
      engine.renderer.render(engine.scene, engine.camera);
    }
  }, [layers]);

  const toggleMeasure = useCallback(() => {
    const engine = engineRef.current;
    if (!engine?.measure) return;
    const next = !engine.measure.on;
    if (next) {
      engine.measure.enable();
      engine.measure.setScale?.(parseScale(scaleText) || 1);
    } else {
      engine.measure.disable();
    }
    setMeasuring(next);
  }, [scaleText]);

  const applyScale = useCallback((text) => {
    setScaleText(text);
    setScaleAuto(false);
    const m = parseScale(text);
    if (m && m > 0) engineRef.current?.measure?.setScale?.(m);
  }, []);

  const clearMeasurements = useCallback(() => {
    engineRef.current?.measure?.clearAll?.();
  }, []);

  const toggleSnapType = useCallback((id) => {
    setSnapEnabled((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      snapEnabledRef.current = next;
      engineRef.current?.measure?.setEnabled?.(next);
      return next;
    });
  }, []);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', background: '#0d1117', borderRadius: 'calc(8px * var(--radius-factor, 1))', overflow: 'hidden' }}>
      <div ref={mountRef} style={{ position: 'absolute', inset: 0 }} />
      <div ref={labelLayerRef} style={{ position: 'absolute', inset: 0, zIndex: 1, pointerEvents: 'none' }} />

      {/* toolbar (top-right) */}
      {status === 'ready' && (
        <div data-toolbar style={{ position: 'absolute', top: 10, right: 10, display: 'flex', gap: 6, zIndex: 2 }}>
          <ToolBtn title="Measure distance" active={measuring} onClick={toggleMeasure}><Ruler size={14} /></ToolBtn>
          <ToolBtn title="Fit to view" onClick={fitToView}><Maximize2 size={14} /></ToolBtn>
          {layers.length > 0 && (
            <ToolBtn title="Layers" active={showLayers} onClick={() => setShowLayers((s) => !s)}>
              <Layers size={14} />
            </ToolBtn>
          )}
        </div>
      )}

      {/* measure bar (bottom-left, only while measuring): snap-type chips + hint + clear */}
      {status === 'ready' && measuring && (
        <div style={{
          position: 'absolute', left: 10, bottom: 10, zIndex: 2, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', maxWidth: 'calc(100% - 20px)',
          background: 'rgba(17,24,39,0.92)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '6px 8px',
        }}>
          <span style={{ fontSize: 10, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.4 }}>Snap</span>
          {SNAP_TYPES.map((t) => {
            const on = !!snapEnabled[t.id];
            return (
              <button key={t.id} onClick={() => toggleSnapType(t.id)} title={t.label}
                style={{
                  display: 'flex', alignItems: 'center', gap: 5, padding: '2px 8px', borderRadius: 999, cursor: 'pointer', fontSize: 11, fontWeight: 600,
                  background: on ? 'rgba(255,176,32,0.16)' : 'transparent',
                  border: '1px solid ' + (on ? '#f0a020' : '#374151'),
                  color: on ? '#ffcf70' : '#9ca3af',
                }}>
                <SnapGlyph type={t.id} on={on} />{t.label}
              </button>
            );
          })}
          <span style={{ width: 1, height: 16, background: '#374151' }} />
          <span style={{ fontSize: 11, color: '#9ca3af' }}>Click two points · <span style={{ color: '#d1d5db' }}>Esc</span></span>
          <span style={{ width: 1, height: 16, background: '#374151' }} />
          <label title="Drawing scale (Podzialka) - type it as printed, e.g. 1:30. Applies to measured distances."
            style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, fontWeight: 600, color: '#9ca3af' }}>
            Scale
            <input type="text" value={scaleText} spellCheck={false}
              onChange={(e) => applyScale(e.target.value)}
              style={{
                width: 56, padding: '2px 6px', borderRadius: 'calc(8px * var(--radius-factor, 1))', textAlign: 'center',
                background: '#0d1117', color: '#e5e7eb', fontSize: 11, fontWeight: 600,
                border: '1px solid ' + (parseScale(scaleText) ? '#374151' : '#b45309'),
              }} />
            {scaleAuto && (
              <span title="Scale auto-detected from the drawing (title block / DIMLFAC)"
                style={{ fontSize: 9, fontWeight: 700, letterSpacing: 0.4, textTransform: 'uppercase', color: '#7dd3a8', border: '1px solid #2f6f4e', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '0 4px' }}>
                auto
              </span>
            )}
          </label>
          <button onClick={clearMeasurements}
            style={{ background: 'none', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', color: '#d1d5db', cursor: 'pointer', fontSize: 11, padding: '2px 8px' }}>
            Clear
          </button>
        </div>
      )}

      {/* layers panel */}
      {status === 'ready' && showLayers && layers.length > 0 && (
        <div style={{
          position: 'absolute', top: 48, right: 10, zIndex: 2, width: 220, maxHeight: '70%', overflowY: 'auto',
          background: 'rgba(17,24,39,0.96)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 6,
          boxShadow: 'var(--shadow-menu)',
        }}>
          <div style={{ fontSize: 11, fontWeight: 600, color: '#9ca3af', padding: '4px 6px 6px' }}>
            Layers ({layers.length})
          </div>
          {layers.map((l) => (
            <button key={l.name} onClick={() => toggleLayer(l.name)}
              style={{
                width: '100%', display: 'flex', alignItems: 'center', gap: 8, padding: '6px 6px',
                background: 'none', border: 'none', cursor: 'pointer', borderRadius: 'calc(8px * var(--radius-factor, 1))', textAlign: 'left',
                color: l.visible ? '#e5e7eb' : '#6b7280',
              }}>
              <span style={{ width: 10, height: 10, borderRadius: 'calc(2px * var(--radius-factor, 1))', flexShrink: 0, background: l.color || '#9ca3af', opacity: l.visible ? 1 : 0.35 }} /> {/* edablo-lint-allow-radius (micro element below the control step) */}
              <span style={{ flex: 1, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{l.name}</span>
              {l.visible ? <Eye size={14} style={{ flexShrink: 0 }} /> : <EyeOff size={14} style={{ flexShrink: 0, opacity: 0.6 }} />}
            </button>
          ))}
        </div>
      )}

      {/* loading */}
      {status === 'loading' && (
        <div style={overlayStyle}>
          <Loader2 size={26} style={{ color: '#9ca3af', animation: 'spin 1s linear infinite' }} />
          <p style={{ fontSize: 13, color: '#9ca3af' }}>Loading drawing…</p>
          <style>{'@keyframes spin{to{transform:rotate(360deg)}}'}</style>
        </div>
      )}

      {/* error */}
      {status === 'error' && (
        <div style={overlayStyle}>
          <AlertTriangle size={30} strokeWidth={1.4} style={{ color: '#f59e0b' }} />
          <p style={{ fontSize: 13, color: '#f3f4f6', fontWeight: 500 }}>Can’t preview this DXF</p>
          <p style={{ fontSize: 12, color: '#9ca3af', textAlign: 'center', padding: '0 24px', wordBreak: 'break-word' }}>{error}</p>
        </div>
      )}
    </div>
  );
}

// tiny SVG glyph mirroring the 3D marker shape, for the snap-type chips
function SnapGlyph({ type, on }) {
  const stroke = on ? '#ffcf70' : '#9ca3af';
  const common = { width: 11, height: 11, viewBox: '0 0 12 12', fill: 'none', stroke, strokeWidth: 1.4 };
  if (type === 'midpoint') return <svg {...common}><polygon points="6,1.5 10.5,10.5 1.5,10.5" /></svg>;
  if (type === 'center') return <svg {...common}><circle cx="6" cy="6" r="4.3" /></svg>;
  if (type === 'quadrant') return <svg {...common}><polygon points="6,1 11,6 6,11 1,6" /></svg>;
  return <svg {...common}><rect x="1.7" y="1.7" width="8.6" height="8.6" /></svg>; // endpoint
}

const overlayStyle = {
  position: 'absolute', inset: 0, zIndex: 1,
  display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12,
  pointerEvents: 'none',
};

function ToolBtn({ children, title, onClick, active }) {
  return (
    <button title={title} onClick={onClick}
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
