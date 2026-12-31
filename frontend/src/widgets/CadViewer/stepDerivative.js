// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/stepDerivative.js
// T2321: the viewer's side of the server-side 3D derivative.
//
// A STEP over STEP_MAX_BYTES (20 MB) cannot be tessellated in the browser, so the server
// converts it once into a meshopt GLB (backend/cad_derivative.py + cad_convert_worker.py).
// This module does the three things StepView needs for such a file, and keeps them out
// of StepView's already long effect:
//   1. ask the server for the derivative -- the question itself queues the conversion --
//      and keep asking until there is a verdict (the first one takes minutes);
//   2. download the GLB;
//   3. decode it in glbWorker and hand back plain meshes, then (later) edges + centres.
//
// Small STEPs never come here: they are opened by occtWorker exactly as before.

import GlbWorker from './glbWorker.js?worker';
import { STEP_MAX_BYTES, fileTokenQS } from '../../utils/attachmentThumb';

const q = encodeURIComponent;
// The first poll answers at once (ready / too large / queued). After that a conversion
// is minutes, not seconds, so there is nothing to gain from asking faster than this.
const POLL_MS = 4000;

const isStepName = (label) => /\.(step|stp)$/i.test(label || '');

// True for a file this module handles: a STEP too large for the in-browser kernel.
export function needsDerivative(label, size) {
  return isStepName(label) && typeof size === 'number' && size > STEP_MAX_BYTES;
}

const mb = (bytes) => (bytes / (1024 * 1024)).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0);

const STAGE_LABEL = {
  downloading: 'reading the file',
  reading: 'reading the model',
  transferring: 'building the geometry',
  meshing: 'meshing',
  writing: 'writing the preview',
  compressing: 'compressing',
  thumbnail: 'finishing',
};

// Text for the waiting overlay, from one status answer.
export function preparingText(st, size) {
  const head = `This model is ${mb(size)} MB, so the server prepares a lighter copy of it once.`;
  if (st.status === 'running') {
    const mins = st.started_at ? Math.max(0, Math.round((Date.now() / 1000 - st.started_at) / 60)) : 0;
    const step = STAGE_LABEL[st.stage] || 'working';
    return `${head} Now: ${step}${mins >= 1 ? ` · ${mins} min so far` : ''}. Large assemblies take several minutes.`;
  }
  if (st.full) return `${head} Too many models of your company are waiting already. This one joins them as soon as one is done, so keep this window open.`;
  if (st.position > 1) return `${head} Waiting for ${st.position - 1} other model${st.position > 2 ? 's' : ''} ahead of it.`;
  return `${head} Starting…`;
}

// A verdict that is not "ready": why there is no preview, in words for the blocked overlay.
function refusal(st, size) {
  if (st.status === 'too_large') {
    return { title: 'File too large to preview', detail: `${mb(size)} MB — 3D preview is limited to ${st.max_mb} MB.` };
  }
  if (st.status === 'failed') {
    return { title: 'The preview of this model could not be prepared', detail: `${st.error || 'Conversion failed'}. It will be tried again tomorrow.` };
  }
  // T2531: self-hosted, where the converter is an optional service.
  if (st.status === 'disabled') {
    return { title: 'Large 3D models are switched off in this installation',
      detail: `${mb(size)} MB. Models up to ${STEP_MAX_BYTES / (1024 * 1024)} MB open here; download this one. For the person who runs the server: add cad to COMPOSE_PROFILES in .env. See Workspace, Integrations.` };
  }
  if (st.status === 'down') {
    return { title: 'The converter of large 3D models does not answer',
      detail: `${mb(size)} MB. Try again in a few minutes, or download the file.` };
  }
  // unavailable (converter not installed on this server), unknown_size, anything new
  return { title: 'File too large to preview', detail: `${mb(size)} MB — in-browser 3D preview is limited to ${STEP_MAX_BYTES / (1024 * 1024)} MB.` };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Poll until the derivative is ready -> its URL; a refusal -> { blocked: {title, detail} }.
// `onWaiting(statusAnswer)` fires on every queued/running answer so the overlay can show
// the current step. Resolves null when the viewer was closed meanwhile.
async function waitForDerivative(file, isCancelled, onWaiting) {
  for (;;) {
    const tok = fileTokenQS(file);   // T2615: per question, a conversion can outlive a link
    const statusUrl = `/api/cad/derivative/status?name=${q(file.name)}&label=${q(file.label || '')}&size=${file.size}${tok}`;
    const resp = await fetch(statusUrl, { credentials: 'same-origin' });
    if (isCancelled()) return null;
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const st = await resp.json();
    if (isCancelled()) return null;
    if (st.status === 'ready') return { url: `/api/cad/derivative?name=${q(file.name)}${tok}` };
    if (st.status !== 'queued' && st.status !== 'running') return { blocked: refusal(st, file.size) };
    onWaiting(st);
    await sleep(POLL_MS);
    if (isCancelled()) return null;
  }
}

// One instance of a distinct geometry, in the shape StepView.buildScene() takes:
// `share` lets it reuse one BufferGeometry for every instance, `matrix` places it.
const EMPTY = new Float32Array(0);   // edges arrive in the second answer
const toMeshes = (geoms, instances) => instances.map((i) => ({ ...geoms[i.g], share: i.g, matrix: i.matrix, body: i.body, edges: EMPTY }));

// Whole flow for one file. Callbacks:
//   onWaiting(st)            still converting -- show the overlay text
//   onBlocked({title,detail}) no preview will come (too large / failed / unavailable)
//   onStage('loading'|'parsing')
//   onMeshes(meshes)         model can be drawn now (no edges yet)
//   onEdges(edgesByShare, centers)   feature edges per distinct geometry + snap centres
//   onError(message)
// Returns a dispose() that terminates the worker.
export function loadDerivative(file, isCancelled, cb) {
  let worker = null;
  (async () => {
    try {
      const res = await waitForDerivative(file, isCancelled, cb.onWaiting);
      if (!res) return;
      if (res.blocked) { cb.onBlocked(res.blocked); return; }
      // The conversion also rendered this file's thumbnail; a cell whose <img> 404'd
      // while it was running reloads on this event (same one the client capture fires).
      window.dispatchEvent(new CustomEvent('edablo-thumb-captured', { detail: { name: file.name } }));
      cb.onStage('loading');
      const resp = await fetch(res.url, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const buffer = await resp.arrayBuffer();
      if (isCancelled()) return;
      cb.onStage('parsing');
      worker = new GlbWorker();
      worker.onmessage = (ev) => {
        const d = ev.data || {};
        if (isCancelled()) return;
        if (d.stage === 'meshes') cb.onMeshes(toMeshes(d.geoms, d.instances));
        else if (d.stage === 'edges') { cb.onEdges(d.edges, d.centers); worker.terminate(); worker = null; }
        else if (d.stage === 'error') { cb.onError(d.error || 'Could not read this model'); worker.terminate(); worker = null; }
      };
      worker.onerror = (ev) => { if (!isCancelled()) cb.onError((ev && ev.message) || 'CAD worker failed'); };
      worker.postMessage({ buffer }, [buffer]);
    } catch (e) {
      if (!isCancelled()) cb.onError((e && e.message) || String(e));
    }
  })();
  return () => { if (worker) { worker.terminate(); worker = null; } };
}
