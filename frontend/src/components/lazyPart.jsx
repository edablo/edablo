// SPDX-License-Identifier: AGPL-3.0-or-later
// components/lazyPart.jsx -- T2647: parts of the app that are not in its first load.
//
// Three shapes, one per way a part is used:
//   lazyPart    drawn as soon as its place on the page is (a table, a record view)
//   lazyDialog  drawn when somebody opens it; nothing stands in for it meanwhile
//   lazyHost    draws nothing by itself and LISTENS (the record and form windows); what
//               is said before it is here is kept and repeated to it
//
// The panel does not let anyone wait for them: main.jsx calls warmParts() right after
// the first drawing, so by the time a page is known its parts are usually here, and a part that
// is here is drawn at once, without a "loading" frame. The dialogs follow when the browser
// is idle. The public demos do not call it: a visitor there loads what they reach.
import { Suspense, useEffect, useRef, useState } from 'react';
import lazyWithReload from '../utils/lazyWithReload';

const parts = [], dialogs = [];

// The component to draw: the module itself when it has arrived, else React.lazy over it.
function remember(factory, label, list) {
  let mod = null;
  const load = () => factory().then((m) => { mod = m ?? null; return m; });
  list.push(load);
  const Lazy = lazyWithReload(load, label);
  return { here: () => !!mod?.default, pick: () => mod?.default ?? Lazy };
}

export function lazyPart(factory, label, fallback = <div className="h-full" aria-hidden="true" />) {
  const part = remember(factory, label, parts);
  return function LazyPart(props) {
    const [Inner] = useState(part.pick);      // one answer per mount: a swap would remount it
    return <Suspense fallback={fallback}><Inner {...props} /></Suspense>;
  };
}

export function lazyDialog(factory, label) {
  const part = remember(factory, label, dialogs);
  return function LazyDialog(props) {
    const [Inner] = useState(part.pick);
    return <Suspense fallback={null}><Inner {...props} /></Suspense>;
  };
}

function Mounted({ then }) {
  useEffect(() => { then(); }, [then]);
  return null;
}

const SIGNS = ['pointerdown', 'pointermove', 'touchstart', 'keydown'];

/** `events` = the window events the host opens on. `wait` = do not load it with the page,
 *  only at the visitor's first sign of life or at one of its events. */
export function lazyHost(factory, label, events) {
  const part = remember(factory, label, parts);
  return function LazyHost({ wait = false, ...props }) {
    const [on, setOn] = useState(() => !wait || part.here());
    const [Inner] = useState(part.pick);
    const early = useRef({ kept: [], stop: null });
    // The effects of siblings run in order, so the host already listens when this does.
    const [arrived] = useState(() => () => {
      const { kept, stop } = early.current;
      early.current.done = true;      // may come before the effect below, when the part was here
      stop?.();
      kept.splice(0).forEach(([type, detail]) => window.dispatchEvent(new CustomEvent(type, { detail })));
    });
    useEffect(() => {
      const e0 = early.current;
      const start = () => setOn(true);
      const keep = (e) => { e0.kept.push([e.type, e.detail]); start(); };
      const opts = { capture: true, passive: true };
      events.forEach(n => window.addEventListener(n, keep));
      if (wait) SIGNS.forEach(n => window.addEventListener(n, start, opts));
      const stop = () => {
        events.forEach(n => window.removeEventListener(n, keep));
        SIGNS.forEach(n => window.removeEventListener(n, start, opts));
        e0.stop = null;
      };
      if (e0.done) stop(); else e0.stop = stop;
      return stop;
    }, [wait]);
    return on ? <Suspense fallback={null}><Inner {...props} /><Mounted then={arrived} /></Suspense> : null;
  };
}

/** Bring the page's parts now, and the dialogs one by one in idle moments later. */
export function warmParts(dialogDelayMs = 6000) {
  // A failed warm-up is no error: the real drawing asks again and reports it.
  parts.forEach(load => load().catch(() => {}));
  if (navigator.connection?.saveData) return;
  const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 200));
  const next = (i) => { if (i < dialogs.length) idle(() => { dialogs[i]().catch(() => {}).then(() => next(i + 1)); }); };
  setTimeout(() => next(0), dialogDelayMs);
}
