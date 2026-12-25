// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/attachmentThumb.js
// Server thumbnail URL for a NON-image attachment, or null when none applies.
//   PDF -> page-1 raster (jpeg)   DXF -> vector SVG (T116)
// Plain images use imageProxyUrl() below (inline /api/file proxy), size-aware.
// Baserow internal `name` often lacks an extension, so DXF is detected from
// visible_name / mime and the backend receives an explicit mime hint.
import { useState, useEffect } from 'react';
import { freshLink } from '../state/fileLinks';   // T2615
import { useFileLinks } from '../hooks/useFileLinks';

const q = encodeURIComponent;

// T137: signed file-token suffix. Row payloads (and upload echoes) arrive with
// per-tenant sig/exp stamped on every attachment object by the backend; every
// /api/file + /api/thumbnail URL must carry them or the proxy will reject the
// request once enforcement goes hard (grace-window logs WARN until then).
// T2615: a link lives at most an hour, so the newest one of this file is used, not
// necessarily the one the caller's (older) row carries.
export function fileTokenQS(file) {
  if (!file || !file.sig || !file.exp) return '';
  const l = freshLink(file);
  return `&sig=${q(l.sig)}&exp=${q(l.exp)}`;
}

export function isDxfAttachment(file) {
  if (!file) return false;
  const label = (file.visible_name || file.name || '').toLowerCase();
  return label.endsWith('.dxf') || (file.mime_type || '').toLowerCase() === 'image/vnd.dxf';
}

// STEP (3D). Thumbnails are warmed server-side by thumbnail_prewarm.py (T1294) and
// served from cache; a file the warm job hasn't reached yet is still captured
// client-side by StepView after the first render (T116-S7), and the URL 404s until
// one of the two lands.
export function isStepAttachment(file) {
  if (!file) return false;
  const label = (file.visible_name || file.name || '').toLowerCase();
  const mime = (file.mime_type || '').toLowerCase();
  return label.endsWith('.step') || label.endsWith('.stp')
    || mime === 'application/step' || mime === 'model/step';
}

// Office documents (docx/xlsx/xlsm/pptx/odf/rtf): thumbnail = page-1 JPEG, preview =
// server-converted PDF (see /api/preview). Baserow internal `name` is often
// extension-less, so the canonical office mime is derived here and sent as a hint;
// the backend classifies by mime OR extension. [T163]
const OFFICE_MIME_BY_EXT = {
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  doc:  'application/msword',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  xlsm: 'application/vnd.ms-excel.sheet.macroenabled.12',
  xls:  'application/vnd.ms-excel',
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  ppt:  'application/vnd.ms-powerpoint',
  odt:  'application/vnd.oasis.opendocument.text',
  ods:  'application/vnd.oasis.opendocument.spreadsheet',
  odp:  'application/vnd.oasis.opendocument.presentation',
  rtf:  'application/rtf',
};
const OFFICE_MIMES = new Set(Object.values(OFFICE_MIME_BY_EXT).concat(['text/rtf']));

// Canonical office mime for a file, or null if it isn't an office document.
export function officeMimeFor(file) {
  if (!file) return null;
  const label = (file.visible_name || file.name || '').toLowerCase();
  const ext = label.includes('.') ? label.split('.').pop() : '';
  if (OFFICE_MIME_BY_EXT[ext]) return OFFICE_MIME_BY_EXT[ext];
  const mime = (file.mime_type || '').toLowerCase();
  if (OFFICE_MIMES.has(mime)) return mime === 'text/rtf' ? 'application/rtf' : mime;
  return null;
}


// T2531: previews a self-hosted installation has not switched on: "office" (Office files)
// and "cad" (STEP over STEP_MAX_BYTES). From /api/auth/me; empty on our servers. Kept here,
// not in React state, because every surface that shows a file asks through this module.
let _previewsOff = [];
export function setPreviewsOff(list) { _previewsOff = Array.isArray(list) ? list : []; }
export const isPreviewOff = (kind) => _previewsOff.includes(kind);

// Converted-PDF preview URL for an office document (rendered by iframe), or null.
export function officePreviewUrl(file) {
  const m = officeMimeFor(file);
  if (!file || !file.name || !m) return null;
  return `/api/preview?name=${q(file.name)}&mime_type=${q(m)}${fileTokenQS(file)}`;
}

// Proxy URL for a plain image attachment. Baserow's `thumb=true` param always
// serves its fixed small preset (router_files.py -> /media/thumbnails/small/),
// which is fine for compact grid thumbnails but looks blocky when stretched into
// a large single-file preview (Designer "L"/"XL" widget sizes). Above the
// threshold, skip `thumb=true` and request the full original so the browser
// downscales it instead of Baserow's tiny preset scaling up.
const IMAGE_THUMB_MAX_PX = 64;

export function imageProxyUrl(file, sizePx) {
  if (!file || !file.name) return null;
  const tok = fileTokenQS(file);
  const base = `/api/file?name=${q(file.name)}&inline=true&mime_type=${q(file.mime_type || '')}${tok}`;
  // Above the threshold: full original (browser downscales) for large previews.
  if (sizePx != null && sizePx > IMAGE_THUMB_MAX_PX) return base;
  // Small (grid) thumbnails: ratio-preserving server downscale, NOT Baserow's
  // `small` preset -- that one is a 48x48 CROP (square) and defeats natural-ratio
  // display. mime hint defaults to image/jpeg so the endpoint classifies it as an
  // image even when Baserow left the mime blank (Airtable-synced files).
  return `/api/thumbnail?name=${q(file.name)}&mime_type=${q(file.mime_type || 'image/jpeg')}${tok}`;
}

// Source size cap per thumbnail kind. MIRRORS the backend: router_thumbnail._THUMB_SPEC
// and thumbnail_prewarm.SOURCE_CAPS. Above the cap the server refuses to render (413 for
// the kinds it renders on demand, no warm pass for STEP), so asking is a guaranteed
// blank tile -- which is exactly what users saw: an <img> that fails just DISAPPEARS,
// and a row of missing thumbnails gives no hint whether the file is too big, still
// warming, or broken.
//
// The STEP number is also the viewer's own refusal point (StepView BLOCK_BYTES): over
// it there is no 3D view either, so the cell is telling the truth about the file, not
// about our cache. [T1294]
export const STEP_MAX_BYTES = 20 * 1024 * 1024;
// T2321: a STEP over STEP_MAX_BYTES is no longer without a picture -- the server converts
// it into a GLB derivative (backend/cad_derivative.py) and renders its thumbnail from
// that. So the "too big" tile for STEP now starts where the SERVER stops: the default of
// CAD_DERIVATIVE_MAX_MB. Between the two numbers the tile is an ordinary thumbnail that
// 404s until the derivative exists (first view, or the hourly prewarm pass).
const STEP_DERIVATIVE_MAX_BYTES = 600 * 1024 * 1024;
const THUMB_MAX_BYTES = {
  // 128MB = what Caddy lets a user upload in one request, so "if it went in, it gets a
  // thumbnail". Measured: a 122.5MB PDF renders page 1 in 0.3s. The old 30MB was
  // inherited, and the largest live PDF is already 23.3MB. [T1294]
  pdf: 128 * 1024 * 1024,
  office: 60 * 1024 * 1024,
  dxf: 64 * 1024 * 1024,
  step: STEP_DERIVATIVE_MAX_BYTES,
};

function thumbKindOf(file) {
  if (!file) return null;
  const label = (file.visible_name || file.name || '').toLowerCase();
  if (file.mime_type === 'application/pdf' || label.endsWith('.pdf')) return 'pdf';
  if (isDxfAttachment(file)) return 'dxf';
  if (isStepAttachment(file)) return 'step';
  if (officeMimeFor(file)) return 'office';
  return null;
}

// The cap this file blows, in MB, or null. Null also covers "we do not know": an
// attachment whose payload carries no `size` is NOT called too big -- absence of a
// number is not evidence of a big file, and a placeholder that states a reason has to
// have been TOLD that reason. Everything else (renderer crashed, not warmed yet, source
// gone) stays an ordinary empty tile, because those are not distinguishable from here.
export function thumbTooBigMb(file) {
  const cap = THUMB_MAX_BYTES[thumbKindOf(file)];
  if (!cap || !file || typeof file.size !== 'number' || !(file.size > cap)) return null;
  return Math.round(cap / (1024 * 1024));
}

// /api/thumbnail URL for PDF and DXF attachments; null for everything else.
export function attachmentThumbUrl(file) {
  if (!file || !file.name) return null;
  // Over the cap the answer is knowable here, so don't spend a request to be told it:
  // the caller renders the "too big" tile instead. [T1294]
  if (thumbTooBigMb(file)) return null;
  // T2531: no service that could make the picture, so the cell shows the file's icon.
  if (isPreviewOff('office') && officeMimeFor(file)) return null;
  if (isPreviewOff('cad') && isStepAttachment(file) && file.size > STEP_MAX_BYTES) return null;
  const tok = fileTokenQS(file);
  const label = (file.visible_name || file.name || '').toLowerCase();
  const isPdf = file.mime_type === 'application/pdf' || label.endsWith('.pdf');
  if (isPdf) {
    return `/api/thumbnail?name=${q(file.name)}&mime_type=${q(file.mime_type || 'application/pdf')}${tok}`;
  }
  if (isDxfAttachment(file)) {
    return `/api/thumbnail?name=${q(file.name)}&mime_type=image/vnd.dxf${tok}`;
  }
  if (isStepAttachment(file)) {
    return `/api/thumbnail?name=${q(file.name)}&mime_type=application/step${tok}`;
  }
  const officeMime = officeMimeFor(file);
  if (officeMime) {
    return `/api/thumbnail?name=${q(file.name)}&mime_type=${q(officeMime)}${tok}`;
  }
  return null;
}

// Best-effort POST of a client-captured STEP thumbnail (JPEG data URL) into the
// cache, keyed by the Baserow internal file name. Fire-and-forget: a failure must
// never disturb the viewer. [T116-S7]
// T137: the capture endpoint is HARD-gated by the signed file token (a rogue
// capture would poison the global thumbnail cache for every tenant), so the
// caller must pass the token (sig/exp) from the file object it was served.
export function postStepThumbnail(fileName, dataUrl, tok) {
  if (!fileName || !dataUrl) return;
  const link = tok && tok.sig ? freshLink({ name: fileName, ...tok }) : null;   // T2615
  fetch('/api/thumbnail/capture', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({
      name: fileName,
      image: dataUrl,
      sig: link?.sig || '',
      exp: link?.exp != null ? String(link.exp) : '',
    }),
  })
    .then((r) => {
      // Tell any mounted thumbnail cell for this file to reload it from cache
      // (its <img> already 404'd and won't retry on its own). [T116-S7]
      if (r && r.ok) window.dispatchEvent(new CustomEvent('edablo-thumb-captured', { detail: { name: fileName } }));
    })
    .catch(() => {});
}

// Reactive thumbnail URL: same as attachmentThumbUrl, but bumps a cache-busting
// `&v=N` when a capture for THIS file lands, so a cell whose <img> already failed
// (STEP before its client-capture) reloads once the thumbnail exists. Callers pass
// the returned url as both the img `src` and `key` so it remounts on the bump.
export function useAttachmentThumb(file) {
  useFileLinks();   // T2615
  const base = attachmentThumbUrl(file);
  const name = file && file.name;
  const [v, setV] = useState(0);
  useEffect(() => {
    if (!name) return undefined;
    const onCap = (e) => { if (e.detail && e.detail.name === name) setV((x) => x + 1); };
    window.addEventListener('edablo-thumb-captured', onCap);
    return () => window.removeEventListener('edablo-thumb-captured', onCap);
  }, [name]);
  if (!base) return base;
  return v > 0 ? `${base}&v=${v}` : base;
}
