// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DrawNear.jsx -- T2647: draws the widgets near the screen first and the others
// after them, in the browser's idle moments, or at once when the visitor does anything at all
// (see context/DrawNearContext.js).
// The grid gives the box its size, so nothing moves while the content is missing.
import { startTransition, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';

// Widgets are drawn ONE AT A TIME, the highest on the page first, each as a transition: the
// browser can paint and answer a touch between two of them. All in one pass kept a
// phone's page empty and dead for over a second.
const waiting = new Set();   // not drawn yet
const queue = [];        // { top(), draw(), any } -- any = also when it is far from the screen
let drawing = null;
const NEAR = 1.25;       // of the screen's height
const isNear = (job) => job.top() < window.innerHeight * NEAR;
// Nothing near is left: the others, one per idle moment, so the page has its full height
// and content without a touch. They start after a pause: drawn right away they took the
// processor of a phone for seconds (clinic: 4.7 s), just when its first screen was there to use.
const QUIET_MS = 4000;
let quiet = false;
const whenIdle = window.requestIdleCallback ? (fn) => window.requestIdleCallback(fn) : (fn) => setTimeout(fn, 200);
let idle = 0;
function next() {
  if (drawing) return;
  // Asked again at its turn: a widget above may have grown and pushed this one far down.
  // It is not lost -- the observer calls it when it comes back.
  const ready = queue.filter(job => job.any || isNear(job)).sort((a, b) => a.top() - b.top());
  queue.length = 0;
  drawing = ready.shift() || null;
  queue.push(...ready);
  if (drawing) startTransition(drawing.draw);
  else if (waiting.size && !idle) idle = setTimeout(() => whenIdle(drawFar), quiet ? 0 : QUIET_MS);
}
function drawFar() {
  idle = 0;
  quiet = true;
  const [job] = [...waiting].sort((a, b) => a.top() - b.top());
  if (!job || drawing) return;      // drawing: finished() asks again
  job.any = true;
  enqueue(job);
}
function finished(job) {
  const i = queue.indexOf(job);
  if (i >= 0) queue.splice(i, 1);
  if (drawing === job) { drawing = null; setTimeout(next, 0); }
}
function enqueue(job) {
  if (drawing === job || queue.includes(job)) return;
  queue.push(job);
  setTimeout(next, 0);     // after every widget of this pass has said where it is
}

// The first touch, key, wheel or print draws the rest: text search, a click that fills
// another widget and a print all find a complete page.
const WAKE = ['pointerdown', 'keydown', 'wheel', 'touchstart', 'beforeprint'];
const wake = (e) => {
  const all = [...waiting];
  if (e.type === 'beforeprint') flushSync(() => all.forEach(job => job.draw()));   // the print does not wait
  else all.forEach(job => { job.any = true; enqueue(job); });
};

function scrollerOf(el) {
  for (let p = el.parentElement; p; p = p.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(p).overflowY)) return p;
  }
  return null;
}

/** `grows` = the widget is as tall as its content and says so (`height`), several times while its
 *  rows arrive. What stands below waits until that number rests, or it would be drawn and
 *  then pushed off the screen. */
const REST_MS = 300, GROW_MS = 1500;
let growingIds = [];
const watchers = new Set();
const setGrowing = (ids) => { growingIds = ids; watchers.forEach(fn => fn()); };
const watch = (fn) => { watchers.add(fn); return () => watchers.delete(fn); };
/** Ids of the widgets that still have to say how tall they are; [] in the panel. */
export const useGrowingWidgets = () => useSyncExternalStore(watch, () => growingIds);

export default function DrawNear({ id, grows = false, height = null, children }) {
  const ref = useRef(null);
  const [near, setNear] = useState(false);
  const [job] = useState(() => ({
    any: false, draw: () => setNear(true), top: () => ref.current?.getBoundingClientRect().top ?? 0,
  }));
  useEffect(() => {
    if (near) return undefined;
    const el = ref.current;
    const io = new IntersectionObserver((entries) => {
      if (entries.some(e => e.isIntersecting)) enqueue(job);
    }, { root: scrollerOf(el), rootMargin: `${(NEAR - 1) * 100}% 0px` });
    io.observe(el);
    if (isNear(job)) enqueue(job);   // the first screen does not wait for the observer
    if (!waiting.size) WAKE.forEach(n => window.addEventListener(n, wake, { capture: true, passive: true }));
    if (!waiting.size) quiet = false;      // a new page: its first screen comes first again
    waiting.add(job);
    setTimeout(next, 0);     // also when nothing here is near
    return () => {
      io.disconnect();
      waiting.delete(job);
      if (!waiting.size) WAKE.forEach(n => window.removeEventListener(n, wake, { capture: true }));
    };
  }, [near, job]);
  const [rests, setRests] = useState(false);
  const wait = grows && !rests;
  useEffect(() => { if (near && !wait) finished(job); }, [near, wait, job]);
  useEffect(() => {
    if (!near || !wait) return undefined;
    const t = setTimeout(() => setRests(true), height == null ? GROW_MS : REST_MS);
    return () => clearTimeout(t);
  }, [near, wait, height]);
  useLayoutEffect(() => {      // before the first paint: SectionedCanvas holds the sections below
    if (!wait) return undefined;
    setGrowing([...growingIds, id]);
    return () => setGrowing(growingIds.filter(g => g !== id));
  }, [wait, id]);
  useEffect(() => () => finished(job), [job]);         // gone before its turn: the next one may go
  return near ? children : <div ref={ref} data-not-drawn="1" style={{ height: '100%' }} />;
}
