// SPDX-License-Identifier: AGPL-3.0-or-later
// api/codes.js -- T1530 S1: the batching client for the code renderer.
//
// The server draws (router_codes.py, assumption Z2): one implementation of the
// symbol, so paper and screen match by construction. The endpoint is BATCH-ONLY
// on purpose -- the display case is a COLUMN, and a per-cell route would turn a
// scroll into a burst of requests.
//
// That leaves the front with a problem the endpoint cannot solve for it: cells
// render one at a time and know nothing about each other. So they queue here,
// and the queue flushes ONCE per frame with everything that asked in between.
// Only MOUNTED cells queue, and a virtualised table mounts what is on screen --
// so "one request per screenful" falls out of the rendering, with no cell ever
// needing a reference to the table.
//
// The cache is keyed by TEXT, not by row: scrolling back over rows already drawn
// costs nothing, and two rows sharing a part number share one drawing.
import { apiFetch } from './client';
import { buildCodeRequest, indexCodeResponse } from '../utils/codeColumn';

const MAX_ITEMS = 500;        // mirrors router_codes.MAX_ITEMS

// T1530: the symbology is part of the IDENTITY of a drawing, not a detail of the
// request. The same part number drawn as QR and as Code 128 is two different
// images, so a cache keyed by text alone would hand a column of barcodes the
// squares another column already fetched -- silently, and only on the second
// column. Hence a composite key, and one request per symbology per frame: the
// endpoint takes a single `kind` for the whole batch.
const SEP = '\u0000';        // not a character any field value carries
const keyOf = (kind, text) => `${kind}${SEP}${text}`;

const cache = new Map();      // kind\0text -> { uri } | { error }
const waiting = new Map();    // kind\0text -> [resolve, ...]
let scheduled = false;

function schedule() {
  if (scheduled) return;
  scheduled = true;
  // A frame, not a microtask: a microtask would fire between two cells of the
  // same row and send a request per row. requestAnimationFrame coalesces the
  // whole paint, which is exactly the screenful we want.
  const tick = typeof requestAnimationFrame === 'function'
    ? requestAnimationFrame : (fn) => setTimeout(fn, 0);
  tick(() => { scheduled = false; flush(); });
}

async function flush() {
  const keys = [...waiting.keys()];
  if (!keys.length) return;
  // Group by symbology first: `kind` applies to the whole request body, so two
  // columns drawing different symbols on the same screen are two requests -- not
  // one request that quietly draws both as whatever came first.
  const byKind = new Map();
  for (const k of keys) {
    const cut = k.indexOf(SEP);
    const kind = k.slice(0, cut);
    if (!byKind.has(kind)) byKind.set(kind, []);
    byKind.get(kind).push(k.slice(cut + 1));
  }
  await Promise.all([...byKind].map(([kind, texts]) => flushKind(kind, texts)));
}

async function flushKind(kind, texts) {
  const { items, overflow } = buildCodeRequest(texts.map((t) => ({ t })), (r) => r.t, MAX_ITEMS);
  // Over the cap the SERVER refuses rather than truncating, so we never send more
  // than it accepts. The remainder stays queued and goes out on the next frame --
  // chunking, not dropping. A dropped remainder would be a column of blank cells
  // with nothing saying why.
  if (overflow > 0) schedule();

  const asked = items.map((i) => i.text);
  let index;
  try {
    const res = await apiFetch('/api/codes/qr', {
      method: 'POST',
      body: JSON.stringify({ kind, items }),
      headers: { 'Content-Type': 'application/json' },
    });
    index = res.ok ? indexCodeResponse(await res.json()) : new Map();
    if (!res.ok) {
      // A transport failure is not a per-code failure, and the difference matters
      // on screen: one says "this value cannot be drawn", the other says "the
      // panel could not reach the server". Never a silent blank.
      const why = `code service unavailable (HTTP ${res.status})`;
      for (const t of asked) index.set(t, { error: why });
    }
  } catch (e) {
    const why = 'code service unreachable';
    index = new Map(asked.map((t) => [t, { error: why }]));
  }

  for (const t of asked) {
    const answer = index.get(t) || { error: 'no answer for this value' };
    cache.set(keyOf(kind, t), answer);
    const queue = waiting.get(keyOf(kind, t)) || [];
    waiting.delete(keyOf(kind, t));
    for (const resolve of queue) resolve(answer);
  }
}

/**
 * Ask for one code. Returns a promise that resolves to `{uri}` or `{error}` --
 * never rejects, because a cell that cannot draw still has to render something,
 * and a thrown error inside a table cell takes the whole row's boundary with it.
 */
export function getCode(text, kind = 'qr') {
  const value = String(text == null ? '' : text);
  if (!value.trim()) return Promise.resolve({ error: '' });   // empty cell: nothing to draw, not a failure
  const key = keyOf(kind, value);
  if (cache.has(key)) return Promise.resolve(cache.get(key));
  return new Promise((resolve) => {
    const queue = waiting.get(key);
    if (queue) queue.push(resolve);
    else waiting.set(key, [resolve]);
    schedule();
  });
}

/** Test seam: drop everything remembered. Not used by the app. */
export function _resetCodeCache() { cache.clear(); waiting.clear(); }
