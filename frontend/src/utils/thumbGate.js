// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/thumbGate.js
// T1004: a scrolled-past row must not cost a request, and a settled screen must
// not open 183 of them at once.
//
// WHY THIS EXISTS AT ALL. The grid is already row-virtualised (TableBody,
// overscan 12, ~40-80 rows mounted), so "only fetch what is visible" was already
// true and was NOT the problem. The problem is that every row which merely
// PASSED THROUGH the window fired a request that nothing withdrew: opening a
// 4351-row BOM grid produced 446 GET /api/thumbnail in a minute, peak 183 in
// flight, CPU 100% and a 913ms event-loop freeze. T1003 had already proved the
// handler is innocent -- a warm thumbnail costs 7 microseconds and the panel
// reported 21ms idle throughout -- so the fix belongs here, on the asking side.
//
// The house already solved this class twice, and thumbnails escaped both fixes
// because a thumbnail is not our fetch: <img src> is issued by the BROWSER the
// moment the element mounts with a src, so there was no timer to clear, no
// promise to abort and no queue we owned. Native loading="lazy" gates on
// PROXIMITY to the viewport, never on dwell. Hence: hold the src.
//
// HOW LONG IS "TOO FAST"? Do not measure velocity -- measure survival. A cell's
// own lifetime IS the measurement: during a fling a row lives ~20ms and dies
// before its timer, while a row you stop on lives seconds and loads. No px/s
// threshold for anyone to tune, and it degrades correctly at every speed in
// between. isScrolling() (T991) answers the other half -- whether this mount
// came from scrolling at all -- so opening a table pays no delay.
import { useState, useEffect, useCallback, useRef } from 'react';
import { isScrolling } from '../state/scrollActivity';

// Same figure as T992's window settle: long enough that a fling costs nothing,
// short enough that a deliberate stop still feels immediate. Deliberately NOT a
// second tunable -- if one of them is wrong, both are.
const SETTLE_MS = 150;

// What the browser used to enforce by itself. Beta is served over HTTP/2, which
// removed the ~6-connections-per-host ceiling: one connection now carries as
// many streams as the browser feels like opening, which is how a single screen
// reached 183 in flight. Under HTTP/1.1 this number was the browser's; now it
// has to be ours.
const MAX_CONCURRENT = 6;

// URLs that already arrived in this session. Scrolling BACK over rows fetched
// earlier must repaint instantly, never wait out a timer or a queue slot -- the
// same concern T992 records for cached miniature windows.
//
// This is read DURING RENDER, not out of state, and that is the point (the maintainer,
// 2026-08-11: "migają puste kafelki, ale bardzo krótko"). Holding readiness in
// useState costs one blank paint before the effect can set it, because effects
// run after the browser has already drawn -- and the virtualiser reuses cell
// instances as rows recycle, so a scrolled-back row hit that blank frame on
// every single tile. One frame is ~16ms, invisible on one element and an
// obvious flicker across a screenful. A known url must therefore be ready in
// the FIRST render, which only a derived value can be.
//
// Reading a mutable module Set during render is not React-pure. It is safe here
// because the set only ever grows and every insertion happens inside the load
// handler of a component that re-renders anyway; a cell that misses someone
// else's insertion was already showing a placeholder and gets its own turn.
const _loaded = new Set();

const _active = new Set();   // jobs holding a slot
let _waiting = [];           // stack; newest first (see _pump)

function _pump() {
  while (_active.size < MAX_CONCURRENT && _waiting.length) {
    const job = _waiting.pop();          // LIFO: what you are looking at NOW
    if (job.cancelled) continue;         // wins over what you scrolled past
    _active.add(job);
    job.run();
  }
  // Cancelled jobs deeper in the stack are only discovered when popped, so a
  // long scrolling session could hoard them. Compact rarely, not per pop.
  if (_waiting.length > 200) _waiting = _waiting.filter((j) => !j.cancelled);
}

function _release(job) {
  if (!job) return;
  job.cancelled = true;
  _active.delete(job);
  _pump();
}

/**
 * Gate for one thumbnail URL.
 *
 * -> [ready, onSettled]. Render the <img> only when `ready`; wire `onSettled`
 * to BOTH onLoad and onError, since a slot held by a 404 is a slot nobody ever
 * gets back.
 *
 * Keep the surrounding box mounted while !ready: the layout must not jump when
 * the image finally arrives, and a cell that briefly shows its icon fallback
 * mid-scroll reads as a flicker.
 *
 * NOTE for whoever tunes this later: releasing the slot does NOT cancel work on
 * the server. /api/thumbnail is a sync handler that runs to completion and
 * writes its cache file, so an abandoned cold render is not waste -- it is a
 * prewarm for the next viewer. Do not "fix" that.
 */
export default function useThumbGate(url) {
  const [admitted, setAdmitted] = useState(false);
  const jobRef = useRef(null);
  // Derived, never stored: a url we have already loaded is ready in this very
  // render, with no blank frame in between (see _loaded above).
  const known = !!url && _loaded.has(url);

  useEffect(() => {
    if (!url || _loaded.has(url)) return undefined;
    setAdmitted(false);

    let timer = null;
    const admit = () => {
      timer = null;
      const job = { cancelled: false, run: () => setAdmitted(true) };
      jobRef.current = job;
      _waiting.push(job);
      _pump();
    };
    // A mount that is part of a scroll has to prove it survives; anything else
    // (opening a table, a modal, a record card) goes straight to the queue.
    if (isScrolling()) timer = setTimeout(admit, SETTLE_MS);
    else admit();

    return () => {
      if (timer) clearTimeout(timer);
      _release(jobRef.current);
      jobRef.current = null;
    };
  }, [url]);

  const onSettled = useCallback(() => {
    if (url) _loaded.add(url);
    _release(jobRef.current);
    jobRef.current = null;
  }, [url]);

  return [known || admitted, onSettled];
}
