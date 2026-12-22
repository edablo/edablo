// SPDX-License-Identifier: AGPL-3.0-or-later
// context/DbHealthContext.jsx
// Global DB health state.
// - Polls /api/health every 15s (normal) or every 10s (offline, with countdown)
// - reportError(status) lets API clients signal 502/503/504 or "network" immediately
// - retryNow() forces an immediate re-check

import { createContext, useContext, useState, useEffect, useRef, useCallback } from 'react';
import { setDbErrorReporter } from '../api/client';
import { versionStatus } from '../state/versionStatus';
import { isReadDraft } from '../state/interfaceView';

const DbHealthCtx = createContext(null);

const HEALTHY_MS = 15_000;   // poll interval when DB is up
const OFFLINE_S  = 10;       // retry interval (seconds) when DB is down

export function DbHealthProvider({ children }) {
  const [dbOnline, setDbOnline] = useState(true);
  const [retryIn,  setRetryIn]  = useState(OFFLINE_S);
  const [offlineSince, setOfflineSince] = useState(null);  // ms timestamp of the offline transition; null when online
  const offlineAtRef = useRef(null);  // T986: telemetry-only clock for the recovery beacon (NOT the grace clock -- onResume resets that one on purpose)
  const failStreakRef = useRef(0);    // T986 S2: consecutive failed probes; flipping offline needs 2

  const onlineRef = useRef(true);  // avoid stale closure in async check
  const timerRef  = useRef(null);
  const countRef  = useRef(null);
  const buildRef  = useRef(null);  // build version captured at load; reload when the server's changes
  const ifaceRef  = useRef(null);  // per-tenant interface-publish epoch captured at load (T58 forced refresh)
  const [buildVersion, setBuildVersion] = useState(null); // exposed in context for About / version display
  const commitRef = useRef(null);  // serving-tree commit SHA captured at load (display only)
  const [commit, setCommit] = useState(null); // exposed in context for About — the support nav key
  const [appVersion, setAppVersion] = useState(null); // T2341: released semver, shown in About
  const channelRef = useRef(null); // release channel (beta/live) captured at load (T84)
  const [channel, setChannel] = useState(null); // exposed in context for the beta-channel indicator
  // T1993: planned maintenance ({on,msg,since} | null) and Baserow reachability, both
  // from /api/health (signed-in tier). They drive MaintenanceBanner -- read-only, NOT
  // offline: reads keep working, so this must never flip dbOnline.
  const [maintenance, setMaintenance] = useState(null);
  const [baserowDown, setBaserowDown] = useState(false);

  function clearAll() {
    clearTimeout(timerRef.current);
    clearInterval(countRef.current);
  }

  function startCountdown() {
    clearAll();
    setRetryIn(OFFLINE_S);
    countRef.current = setInterval(() => {
      setRetryIn(p => {
        if (p <= 1) { clearInterval(countRef.current); return 0; }
        return p - 1;
      });
    }, 1000);
    timerRef.current = setTimeout(check, OFFLINE_S * 1000);
  }

  // Release channel (T84): static per process (PANEL_ENV), so the first answer that
  // names it wins -- healthy or not.
  function captureChannel(chan) {
    if (chan && channelRef.current == null) { channelRef.current = chan; setChannel(chan); }
  }

  async function check() {
    clearAll();
    // 5s timeout so a hung health-fetch can never freeze the whole health loop.
    let ok = false;
    let failReason = 'network';   // T986: why the probe failed (timeout / network / http_NNN)
    let build = null;
    let commitSha = null;
    let chan = null;
    let forceFlag = false;
    let ifaceEpoch = null;
    let ifaceForce = false;
    let maint = null;        // T1993
    let brState = null;      // T1993: 'ok' | 'down' | null (not visible / not probed)
    const ac = new AbortController();
    const t = setTimeout(() => ac.abort(), 5000);
    try {
      const r = await fetch('/api/health', { cache: 'no-store', signal: ac.signal });
      // T2442: 429 = the per-IP limiter answered, so the server (and its database) is
      // UP -- an office behind one address must not get the "offline" overlay for it.
      ok = r.ok || r.status === 429;
      if (!ok) {
        failReason = 'http_' + r.status;
        // T1008: a 503 names the channel too, so an outage at load does not turn a
        // beta tab into one that looks like LIVE.
        try { chan = (await r.json())?.channel ?? null; } catch { /* not json: a proxy error page */ }
      }
      if (ok) { try { const j = await r.json(); if (j?.version) setAppVersion(j.version); build = j?.build ?? null; commitSha = j?.commit ?? null; chan = j?.channel ?? null; forceFlag = !!j?.force; ifaceEpoch = j?.iface_epoch ?? null; ifaceForce = !!j?.iface_force;
        maint = j?.maintenance ?? null; brState = j?.baserow ?? null;   // T1993
      } catch { /* not json */ } }
    } catch { failReason = ac.signal.aborted ? 'timeout' : 'network'; /* treat as offline */ }
    finally { clearTimeout(t); }
    captureChannel(chan);
    if (ok) {
      failStreakRef.current = 0;   // T986 S2: any success resets the miss streak
      // T1993: keep the previous object when nothing changed, so the 15 s poll does
      // not re-render every consumer of this context for an identical answer.
      setMaintenance(prev => (JSON.stringify(prev) === JSON.stringify(maint) ? prev : maint));
      setBaserowDown(brState === 'down');
      if (!onlineRef.current) {
        try { console.info('[edablo-publish] health back online; build =', build); } catch { /* noop */ }
        // T986: close the breadcrumb pair. offline_ms is wall-clock from the
        // FIRST offline transition (tab suspension counts -- acceptable for
        // telemetry; the user-facing grace clock in onResume stays separate).
        try {
          const ms = offlineAtRef.current ? (Date.now() - offlineAtRef.current) : null;
          navigator.sendBeacon('/api/health/miss', new Blob([JSON.stringify({ reason: 'recovered', offline_ms: ms })], { type: 'application/json' }));
        } catch { /* noop */ }
        offlineAtRef.current = null;
      }
      // When the served build changed (a publish/deploy landed), don't yank the user:
      // flag a new version available so a non-blocking banner offers "Refresh now" and
      // auto-reloads after a grace period (state/versionStatus). Only on a real version
      // change — a transient blip keeps the same build.
      if (build) {
        if (buildRef.current == null) { buildRef.current = build; setBuildVersion(build); if (commitSha && commitRef.current == null) { commitRef.current = commitSha; setCommit(commitSha); } try { console.info('[edablo-publish] build captured at load:', build); } catch { /* noop */ } }
        else if (build !== buildRef.current) { try { console.info('[edablo-publish] build changed', buildRef.current, '→', build, forceFlag ? '→ FORCED reload' : '→ pill'); } catch { /* noop */ } if (forceFlag) versionStatus.markForced(); else versionStatus.markAvailable(); }
      }
      // Per-tenant interface republish (/api/interface/publish): the epoch bumps when
      // this tenant's draft is promoted to live. Forced -> hard reload now; otherwise
      // (T59-S4) the gentle Topbar pill offers "refresh now" so this tenant's users are
      // told a new interface is live (and it lands on their next navigation anyway).
      // T769: only tabs reading the LIVE namespace are affected by a draft->live
      // promotion. Designer and View-As read the DRAFT (state/interfaceView.js), which
      // publish never touches -- for them the pill is a false positive that offers a
      // reload onto the very config they are already editing, and the forced variant
      // blur-reloads the publisher mid-work off their own click. The epoch ref still
      // advances so a later bump is measured against the current value; switching mode
      // reloads the tab anyway and re-captures it. The build branch above is deliberately
      // NOT gated -- a code deploy does change the bundle under the Designer too.
      if (ifaceEpoch != null) {
        if (ifaceRef.current == null) ifaceRef.current = ifaceEpoch;
        else if (ifaceEpoch !== ifaceRef.current) {
          ifaceRef.current = ifaceEpoch;
          if (!isReadDraft()) { if (ifaceForce) versionStatus.markForced(); else versionStatus.markAvailable(); }
        }
      }
      onlineRef.current = true;
      setDbOnline(true);
      setOfflineSince(null);
      timerRef.current = setTimeout(check, HEALTHY_MS);
    } else {
      // DB unreachable
      // T986 S2: ONE failed probe is not an outage. Case 21:19:26: the maintainer's
      // health fetch starved past the 5s abort while the SAME page's link/
      // aggregate requests were getting 200s and the beacon sent moments later
      // sailed through -- a single starved connection between browser and server
      // (h1 slot exhaustion under SSE streams + link pickers, or one lossy TCP
      // stream), server clean throughout. Flipping the overlay on the first
      // miss turns every such blip into a scare; retry once on a fresh fetch
      // after 1.2s and flip only on the SECOND consecutive miss. A real outage
      // still surfaces in ~6.5s, well inside the calm "Reconnecting" tier.
      if (onlineRef.current && failStreakRef.current === 0) {
        failStreakRef.current = 1;
        timerRef.current = setTimeout(check, 1200);
        return;
      }
      failStreakRef.current = 0;
      if (onlineRef.current) {
        try { console.info('[edablo-publish] health offline'); } catch { /* noop */ }
        onlineRef.current = false;
        setDbOnline(false);
        setOfflineSince(Date.now());
        offlineAtRef.current = Date.now();
        // T986: server-side breadcrumb for every overlay occurrence. The
        // journal line ([health-miss]) turns "Reconnecting shows very often"
        // into hard timestamps + reasons, separating a client-link blip
        // (nothing else reaches the server in that window) from a server fault.
        // sendBeacon: fire-and-forget, survives the flaky moment better than
        // fetch, cannot set headers -> the endpoint is authless by design.
        // S2 adds the negotiated protocol of the last /api/health resource
        // entry (h2 vs http/1.1 decides whether browser connection-slot
        // starvation is even possible) and the Network Information hint.
        let proto = '';
        try { const pe = performance.getEntriesByType('resource').filter(x => (x.name || '').indexOf('/api/health') !== -1).pop(); proto = (pe && pe.nextHopProtocol) || ''; } catch { /* noop */ }
        let conn = '';
        try { conn = (navigator.connection && navigator.connection.effectiveType) || ''; } catch { /* noop */ }
        try { navigator.sendBeacon('/api/health/miss', new Blob([JSON.stringify({ reason: failReason, attempts: 2, proto, conn })], { type: 'application/json' })); } catch { /* noop */ }
      }
      startCountdown();   // always reschedules — loop never freezes
    }
  }

  // Called by API clients on 502/503/504
  const reportError = useCallback((status) => {
    // "network" = client-side fetch reject / request timeout (see api/client.js)
    if ((status === "network" || [502, 503, 504].includes(status)) && onlineRef.current) {
      // Probe-first: a single transient signal (one slow/aborted read while the backend
      // flushes a burst of writes) must NOT blank the screen. check() probes /api/health
      // and flips offline ONLY if the probe itself fails (~5s timeout) — a real outage
      // still surfaces within one probe, a transient blip never shows the overlay.
      check();
    }
  }, []);

  const retryNow = useCallback(() => { clearAll(); check(); }, []);

  // Resume handling (T221). A backgrounded tab -- especially mobile Chrome, which
  // freezes background tabs -- suspends every setTimeout/setInterval in the health
  // loop, so on return the loop is mid-sleep and, worse, DbOfflineOverlay's
  // wall-clock "elapsed since offline" (its GRACE_MS) counts the whole suspended
  // stretch as downtime. Result: switching away and back flashed the alarming
  // "Connection lost / read-only" tier even though the server was fine and the
  // connection recovers in well under a second.
  //
  // On becoming visible again (or the network coming back, or a bfcache restore):
  // when we were offline, restart the grace clock from the resume instant -- so the
  // worst a routine resume can show is the calm "Reconnecting..." tier -- and force
  // an immediate re-probe. A genuine outage still escalates: the probe fails and 25s
  // of ACTUAL downtime while the user is looking flips it to the serious tier.
  useEffect(() => {
    function onResume() {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
      if (!onlineRef.current) setOfflineSince(Date.now()); // don't count suspended time as downtime
      retryNow();                                          // clearAll() + immediate check()
    }
    function onPageShow(e) { if (e && e.persisted) onResume(); } // bfcache restore of a frozen tab
    document.addEventListener('visibilitychange', onResume);
    window.addEventListener('online', onResume);
    window.addEventListener('pageshow', onPageShow);
    return () => {
      document.removeEventListener('visibilitychange', onResume);
      window.removeEventListener('online', onResume);
      window.removeEventListener('pageshow', onPageShow);
    };
  }, [retryNow]);

  useEffect(() => {
    setDbErrorReporter(reportError);
    // Capture the running build version at load so a later change (publish/deploy)
    // is detected and triggers a one-time reload (see check()).
    (async () => {
      try {
        const r = await fetch('/api/health', { cache: 'no-store' });
        if (r.ok) { const j = await r.json(); if (j?.version) setAppVersion(j.version); if (j?.build && buildRef.current == null) { buildRef.current = j.build; setBuildVersion(j.build); if (j?.commit && commitRef.current == null) { commitRef.current = j.commit; setCommit(j.commit); } } captureChannel(j?.channel); if (j?.iface_epoch != null && ifaceRef.current == null) { ifaceRef.current = j.iface_epoch; }
          setMaintenance(j?.maintenance ?? null); setBaserowDown(j?.baserow === 'down');   // T1993
        } else if (r.status === 503) captureChannel((await r.json())?.channel);   // T1008
      } catch { /* offline at boot — check() will capture it on first success */ }
    })();
    timerRef.current = setTimeout(check, HEALTHY_MS);
    return () => { setDbErrorReporter(null); clearAll(); };
  }, []);

  return (
    <DbHealthCtx.Provider value={{ dbOnline, retryIn, offlineSince, reportError, retryNow, buildVersion, commit, appVersion, channel, maintenance, baserowDown }}>
      {children}
    </DbHealthCtx.Provider>
  );
}

export const useDbHealth = () => useContext(DbHealthCtx);
