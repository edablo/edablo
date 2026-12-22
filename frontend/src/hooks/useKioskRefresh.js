// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useKioskRefresh.js -- the timer, the hold and the screen lock (T1534 S3).
//
// The RULE lives in utils/kioskRefresh.js and is unit-tested there. This file is
// the part that cannot be: a clock, a reload and a Wake Lock. It deliberately
// decides nothing -- every branch below asks `refreshDecision` and executes the
// answer, so the behaviour can be changed and asserted without a browser.
//
// the maintainer's decision 2026-09-12: a kiosk HOLDS its refresh while a form is dirty
// AND SAYS SO. The rejected alternatives settle something the question did not
// ask, and it governs this file too: A KIOSK IS EDITABLE. If it were read-only
// there would be no dirty state to wait for and no banner to show.
import { useEffect, useRef, useState } from 'react';
import { refreshDecision, HELD_DIRTY } from '../utils/kioskRefresh';
import { getKiosk, isDirty, subscribeKiosk } from '../state/kioskMode';

// One second, not one interval: the TICK is not the refresh period. A minute-long
// interval checked once a minute would show the "held" banner up to a minute after
// someone started typing, and the whole point of announcing the hold is to
// reassure the person standing there BEFORE they wonder why the screen froze.
const TICK_MS = 1000;

export default function useKioskRefresh() {
  const [state, setState] = useState(() => ({ enabled: getKiosk().enabled, held: null, announce: false }));
  // The last refresh is a ref, not state: it changes on every reload and nothing
  // renders from it. As state it would re-run the effect and restart the clock.
  const lastRef = useRef(Date.now());

  useEffect(() => {
    let alive = true;
    let lock = null;

    // Wake Lock is best-effort BY DESIGN and its absence must not be an error:
    // it needs a secure context and is missing in several browsers, while a
    // wallboard that dims is a degraded kiosk, not a broken one. The screen also
    // drops the lock whenever the tab is hidden, so it is re-requested on
    // visibility rather than held once at mount -- a lock taken at 08:00 is gone
    // by the first screensaver and never comes back on its own.
    const wake = async () => {
      const k = getKiosk();
      if (!k.enabled || !k.keepAwake || document.hidden) return;
      if (!navigator.wakeLock || lock) return;
      try {
        lock = await navigator.wakeLock.request('screen');
        lock.addEventListener('release', () => { lock = null; });
      } catch { lock = null; }   // silent-ok: unsupported or refused; the kiosk still works
    };
    const dropLock = () => { if (lock) { try { lock.release(); } catch { /* already gone */ } lock = null; } };

    const tick = () => {
      if (!alive) return;
      const k = getKiosk();
      const d = refreshDecision({
        enabled: k.enabled,
        dirty: isDirty(),
        hidden: typeof document !== 'undefined' && document.hidden,
        lastMs: lastRef.current,
        nowMs: Date.now(),
        intervalMs: k.intervalS * 1000,
      });
      setState(prev => (prev.enabled === k.enabled && prev.held === d.held && prev.announce === d.announce
        ? prev : { enabled: k.enabled, held: d.held, announce: d.announce }));
      if (d.refresh) {
        lastRef.current = Date.now();
        // reload(), not a router navigation: the point of a kiosk refresh is the
        // DATA, and a client-side route change to the page you are already on
        // re-renders from the same caches and can show yesterday's numbers for
        // another day. The heavier reload is the behaviour being asked for.
        window.location.reload();
      }
    };

    const onVisible = () => { if (!document.hidden) wake(); else dropLock(); };
    const unsub = subscribeKiosk(() => { tick(); wake(); });
    document.addEventListener('visibilitychange', onVisible);
    wake();
    const id = setInterval(tick, TICK_MS);
    return () => {
      alive = false;
      clearInterval(id);
      document.removeEventListener('visibilitychange', onVisible);
      unsub();
      dropLock();
    };
  }, []);

  // Only the dirty hold is worth showing. `announce` already encodes that (a
  // background tab has nobody to read it, "not due yet" is not a hold), and it is
  // returned rather than recomputed so this file keeps deciding nothing.
  return { enabled: state.enabled, announce: state.announce, heldByDirty: state.held === HELD_DIRTY };
}
