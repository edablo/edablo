// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/occtWorker.js
// T116-S2: OpenCASCADE (occt-import-js, WASM) runs OFF the main thread here so the
// UI never freezes while a STEP assembly is tessellated. Format-agnostic by design:
// the ext→reader map already lists IGES/BREP, so those formats come "for free" the
// day FilePreviewModal advertises them — the whole reason T116 picked occt.
//
// Vite bundles this file as a dedicated worker (?worker import in StepView) and emits
// the 7.6 MB .wasm as a hashed asset; we hand Emscripten its URL via locateFile.
// Meshes are flattened into transferable typed arrays → zero-copy postMessage.
//
// [T1288] CSP_CACHE_EPOCH below — bump it when the HEADERS served for this chunk
// change, even though the code does not.
//
// This file's URL is content-hashed and Caddy serves /panel/assets/* as
// `immutable, max-age=31536000`. A browser reuses a cached copy for a year
// WITHOUT asking the server -- and it reuses that response's HEADERS with it,
// CSP included. So when T1288 gave this one script its own looser policy (it
// needs 'unsafe-eval': occt is an Embind build and Embind assembles every
// binding with `new Function`), browsers that had already opened a STEP preview
// kept enforcing the OLD header and kept failing with the identical
// CompileError, while the server was serving the fix correctly. There is no
// server-side cure: the URL is the cache key and the browser never asks.
//
// ⚠ IT HAS TO BE A CONSTANT THAT REACHES THE OUTPUT, NOT A COMMENT. The hash is
// computed over the BUILT chunk, and minification strips comments -- measured:
// bumping a comment here rebuilt to the byte-identical occtWorker-DC1sJPH4.js,
// i.e. the same URL and the same stale cache entry. Sending the value in a
// message the UI already receives keeps it alive through minification and
// tree-shaking. StepView reads only `stage`, so the extra key is inert.
const CSP_CACHE_EPOCH = 2;

import occtimportjs from 'occt-import-js';
import wasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url';
import { BufferGeometry, BufferAttribute, EdgesGeometry } from 'three';
import { EDGE_ANGLE, collectEdgeSegments, detectCircleCenters } from './stepMeasure.js';

// occt's documented per-format readers (README v0.0.23), keyed by lowercase ext so
// STEP ships now and IGES/BREP are a one-line entry-point flip, not a rewrite.
const READER = {
  step: 'ReadStepFile', stp: 'ReadStepFile',
  iges: 'ReadIgesFile', igs: 'ReadIgesFile',
  brep: 'ReadBrepFile',
};

let occtPromise = null;
const getOcct = () => {
  // Cache the module across messages (wasm init is the expensive part).
  if (!occtPromise) occtPromise = occtimportjs({ locateFile: () => wasmUrl });
  return occtPromise;
};

// Flatten one occt mesh (plain JS number arrays) into three.js-ready typed arrays.
function packMesh(m) {
  const pos = m.attributes && m.attributes.position && m.attributes.position.array;
  if (!pos || !pos.length) return null;
  const position = Float32Array.from(pos);
  const normSrc = m.attributes && m.attributes.normal && m.attributes.normal.array;
  const normal = normSrc && normSrc.length ? Float32Array.from(normSrc) : null;
  const idxSrc = m.index && m.index.array;
  const index = idxSrc && idxSrc.length ? Uint32Array.from(idxSrc) : null;
  // occt colors are 0..1 rgb triplets; null → viewer applies its default material.
  const color = Array.isArray(m.color) && m.color.length === 3 ? m.color.slice() : null;
  return { name: m.name || '', position, normal, index, color };
}

// T2235: the feature-edge overlay and the snap index are built HERE, not in StepView.
// Both are pure geometry over every triangle of the model, and on the main thread they
// were one synchronous task after the worker answered: measured on a 5.5 MB / 168k
// triangle assembly, EdgesGeometry 1.2 s + edge flattening and circle detection 0.65 s
// -- the 3.4-3.6 s ui-longtask that GlitchTip #115 recorded on northwind when a user opened
// a .STEP thumbnail on a record page. The viewer now only wraps the finished arrays.
function featureEdges(packed) {
  const geom = new BufferGeometry();
  geom.setAttribute('position', new BufferAttribute(packed.position, 3));
  if (packed.index) geom.setIndex(new BufferAttribute(packed.index, 1));
  const edges = new EdgesGeometry(geom, EDGE_ANGLE);
  const arr = edges.attributes.position.array;
  return { edgeGeom: edges, edges: arr instanceof Float32Array ? arr : Float32Array.from(arr) };
}

self.onmessage = async (e) => {
  const { buffer, ext, linearDeflection } = e.data || {};
  try {
    const occt = await getOcct();
    // Engine ready — tell the UI before the (synchronous, blocking) parse begins.
    self.postMessage({ stage: 'parsing', epoch: CSP_CACHE_EPOCH });

    const readerName = READER[ext] || 'ReadStepFile';
    const reader = occt[readerName];
    if (typeof reader !== 'function') throw new Error(`Unsupported CAD format: ${ext}`);

    const params = {
      linearUnit: 'millimeter',
      linearDeflectionType: 'bounding_box_ratio',
      linearDeflection: linearDeflection ?? 0.001, // ratio of bbox; larger = coarser/faster
      angularDeflection: 0.5,
    };
    const result = reader(new Uint8Array(buffer), params);
    if (!result || !result.success) throw new Error('OpenCASCADE could not read this file');

    const meshes = [];
    const transfer = [];
    const edgeGeoms = [];
    for (const m of (result.meshes || [])) {
      const packed = packMesh(m);
      if (!packed) continue;
      const { edgeGeom, edges } = featureEdges(packed);
      packed.edges = edges;
      edgeGeoms.push({ geometry: edgeGeom });
      meshes.push(packed);
      transfer.push(packed.position.buffer, edges.buffer);
      if (packed.normal) transfer.push(packed.normal.buffer);
      if (packed.index) transfer.push(packed.index.buffer);
    }
    if (!meshes.length) throw new Error('This model contains no drawable geometry');
    // Snap centres as plain numbers -- a THREE.Vector3 does not survive structured clone
    // as a Vector3; StepView rebuilds them.
    const centers = detectCircleCenters(collectEdgeSegments(edgeGeoms))
      .map((c) => ({ x: c.point.x, y: c.point.y, z: c.point.z, radius: c.radius }));

    self.postMessage({ ok: true, meshes, centers }, transfer);
  } catch (err) {
    self.postMessage({ ok: false, error: (err && err.message) || String(err) });
  }
};
