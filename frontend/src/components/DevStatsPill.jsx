// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DevStatsPill.jsx — live server telemetry in the Topbar (T989).
// Activity pill in the code-lab cluster (canDev || betaDevTools — gate lives in
// Topbar.jsx, same as its neighbours) that opens a MOVABLE, DOCKABLE window
// (SetupWindow shell, T309): float / dock-left / dock-right, geometry per user
// in localStorage, closes only via X or Esc.
//
// It is deliberately NOT a popover: the point is to click around the panel and
// watch the numbers move (the maintainer, 2026-08-10), and a popover both dies on the
// first outside click and covers the thing under test. Same reasoning as T987's
// Display parameters window — a surface for OBSERVING the app cannot be modal
// about it. It also opts out of the one-setup-window registry (exclusive=false)
// so opening a widget config does not evict the meter you are watching.
//
// The pill shows pool in-use/max, RSS and p95 latency at a glance, coloured by
// the worst signal; the window breaks it down: HTTP, DB pool, process (RSS vs
// cgroup MemoryHigh/Max, CPU, event-loop lag), host, SSE streams, PER-TENANT
// table, slow endpoints and recent errors. The ? button explains every line in
// plain language.
//
// Data: GET /panel/dev-stats — a RAM-only snapshot (backend/dev_stats.py), so
// polling is deliberately cheap: 10s while closed, 2s while open, paused
// entirely on a hidden tab, and the poll itself is excluded from the counters
// server-side. Latency percentiles arrive already scoped to a moving window
// (T999): the verdict is about the last few minutes, not about everything since
// the restart — which is why the "Worth a look" strip can now actually go out.
// "Copy diagnostics" copies the raw JSON snapshot — made for
// pasting into a debugging chat with Claude.
import { useState, useRef, useEffect, useCallback, createContext, useContext } from 'react';
import { Activity, Copy, Check, ExternalLink, HelpCircle } from 'lucide-react';
import { getDevStats } from '../api/system';
import useEscapeKey from '../hooks/useEscapeKey';
import SetupWindow from './SetupWindow';

// ── formatters ───────────────────────────────────────────────────────────────
function fmtBytes(b) {
  if (b == null) return '—';
  if (b >= 1024 ** 3) return (b / 1024 ** 3).toFixed(1) + 'G';
  if (b >= 1024 ** 2) return Math.round(b / 1024 ** 2) + 'M';
  return Math.round(b / 1024) + 'K';
}
function fmtMs(ms) {
  if (ms == null) return '—';
  if (ms >= 10000) return Math.round(ms / 1000) + 's';
  if (ms >= 1000) return (ms / 1000).toFixed(1) + 's';
  return Math.round(ms) + 'ms';
}
function fmtAgo(s) {
  if (s == null) return '—';
  if (s < 60) return s + 's';
  if (s < 3600) return Math.round(s / 60) + 'm';
  if (s < 86400) return Math.round(s / 3600) + 'h';
  return Math.round(s / 86400) + 'd';
}
function fmtClock(epoch) {
  try { return new Date(epoch * 1000).toLocaleTimeString(); } catch { return '—'; }
}

// ── severity: worst signal wins, reasons feed the pill tooltip ───────────────
// ── thresholds ───────────────────────────────────────────────────────────────
// ONE place decides what "close to the limit" means, and both the pill colour
// and every individual row read from it (T989 S7). Two threshold sets would
// drift, and the day they disagree is the day you stop trusting the widget: a
// grey pill over an amber row teaches you to ignore both.
const worst = (a, b) => (a === 'bad' || b === 'bad' ? 'bad' : a === 'warn' || b === 'warn' ? 'warn' : 'ok');
const grade = (v, warnAt, badAt) => (v == null ? 'ok' : v >= badAt ? 'bad' : v >= warnAt ? 'warn' : 'ok');

// A percentile computed from a handful of samples is noise wearing a number's
// clothes — three requests must never raise an alarm (T999). The WINDOW those
// samples come from is the backend's business (http.latency.window_s); this
// side only decides how many of them it takes before the number gets a verdict.
const LAT_MIN_N = 20;
// The tail has an owner, and naming it is the difference between "the panel is
// slow" and "thumbnails are slow": an alarm without an address sends the reader
// hunting through Slow endpoints for something the snapshot already knows.
//
// It also carries the QUEUE the tail met and what the same traffic costs when
// nothing is queueing (T1003). Measured on this backend: identical work reports
// 13ms alone and 549ms with 150 in flight — so a p95 of 925ms next to a quiet
// p50 of 7ms is a burst, not a slow endpoint, and the strip should say which
// one it is instead of leaving the reader to convict the busiest route.
const latTail = (lat) => {
  if (!lat.tail) return '';
  const bits = [`${lat.tail.count} of ${lat.tail.of} slowest`];
  if (lat.tail.conc >= 2) bits.push(`${lat.tail.conc} in flight`);
  if (lat.quiet_p50 != null) bits.push(`${fmtMs(lat.quiet_p50)} idle`);
  return ` (${lat.tail.path}, ${bits.join(', ')})`;
};

// T1510: the swallowed-fallback counters. dev-stats has carried them since
// T1343 ("counters ride along at zero cost"), and nothing rendered them -- so
// the only way to see one was curl, which is the same as not having them. Each
// entry is a place where the backend caught an error and handed back a
// plausible substitute: a filter condition dropped (the tile then answers for
// MORE rows than the saved filter allows), a config that would not parse, a
// cache that was not invalidated. None of those show up as an error anywhere.
//
// What is graded is the DELTA, not the total. A count that has stood still
// since the restart is history; a count that moved between two polls is
// happening now, to somebody, while you are looking at the pill.
let _prevFallbacks = null;   // module-level on purpose: one pill per page, and
                             // analyze() is called once per 2 s poll
function fallbackDelta(now) {
  const prev = _prevFallbacks;
  _prevFallbacks = now;
  if (!prev) return { grew: [], total: 0 };
  const grew = [];
  for (const [k, v] of Object.entries(now)) {
    const d = v - (prev[k] || 0);
    if (d > 0) grew.push([k, d]);
  }
  grew.sort((a, b) => b[1] - a[1]);
  return { grew, total: grew.reduce((n, [, d]) => n + d, 0) };
}

function analyze(s, staleS) {
  const rows = {};
  const reasons = [];
  const put = (label, level, reason) => {
    rows[label] = level;
    if (level !== 'ok' && reason) reasons.push(reason);
  };
  const stale = (lvl) => {
    if (staleS == null) return lvl;
    if (staleS > 25) { reasons.unshift(`no answer from the server for ${Math.round(staleS)}s`); return 'bad'; }
    if (staleS > 12) { reasons.unshift(`last update ${Math.round(staleS)}s ago`); return worst(lvl, 'warn'); }
    return lvl;
  };
  if (!s) return { level: stale('ok'), reasons, rows };

  const http = s.http || {}, lat = http.latency || {}, pool = s.pool || {};
  put('In flight', grade(http.in_flight, 8, 20), `${http.in_flight} requests in flight`);
  put('Latency', (lat.n ?? 0) >= LAT_MIN_N ? grade(lat.p95, 800, 2500) : 'ok',
    `p95 ${fmtMs(lat.p95)}${latTail(lat)}`);
  put('Responses', http.s5xx > 5 ? 'bad' : http.s5xx > 0 ? 'warn' : 'ok', `${http.s5xx} server errors`);

  put('In use', grade(pool.max ? (pool.in_use || 0) / pool.max : 0, 0.8, 0.95), `pool ${pool.in_use}/${pool.max}`);
  put('Waited for slot', pool.wait_ms_max > 1000 ? 'bad' : pool.waited > 0 ? 'warn' : 'ok',
    `${pool.waited} requests queued for a connection`);
  const exhaustedFresh = pool.last_exhausted && s.ts - pool.last_exhausted < 600;
  put('Exhausted', exhaustedFresh ? 'bad' : pool.exhausted > 0 ? 'warn' : 'ok',
    exhaustedFresh ? 'the pool ran dry in the last 10 min' : 'the pool has run dry since the restart');

  const pg = s.pg || {};   // T1008: graded server-side (pg_headroom.py), the same level that raises the alarm
  const refusedFresh = pg.last_refused && s.ts - pg.last_refused < 600;
  put('Server connections', refusedFresh ? 'bad' : pg.level || 'ok',
    refusedFresh ? 'the database refused a connection in the last 10 min'
      : `${pg.used} of ${pg.max} database connections taken by all programs`);

  const rss = s.proc?.rss, high = s.proc?.cgroup?.high;
  put('RSS', rss && high ? grade(rss / high, 0.8, 0.95) : 'ok',
    `memory at ${rss && high ? Math.round((rss / high) * 100) : 0}% of its limit`);
  put('CPU', grade(s.proc?.cpu_pct, 70, 90), `CPU ${s.proc?.cpu_pct}%`);
  put('Event-loop lag', worst(grade(s.loop?.lag_ms, 150, 500), grade(s.loop?.lag_max_ms, 1000, 3000)),
    `event-loop lag ${fmtMs(s.loop?.lag_ms)} (max ${fmtMs(s.loop?.lag_max_ms)})`);

  const cores = s.host?.cores || 4;
  put('Load 1/5/15', grade(s.host?.load?.[0], cores * 0.8, cores * 1.5),
    `host load ${(s.host?.load?.[0] ?? 0).toFixed(2)} on ${cores} cores`);
  const avail = s.host?.mem?.available;
  put('RAM available', avail == null ? 'ok' : avail < 400 * 1024 ** 2 ? 'bad' : avail < 1024 ** 3 ? 'warn' : 'ok',
    `only ${fmtBytes(avail)} RAM left on the host`);

  // T1010: the job runs hourly, so three missed runs mean it stopped — and nothing
  // else says so, new drawings just have no picture.
  put('Thumbnails', s.prewarm?.age_s > 3 * 3600 ? 'warn' : 'ok',
    `thumbnails were last prepared ${fmtAgo(s.prewarm?.age_s)} ago, normally every hour`);

  const fb = s.fallbacks || {};
  const fbTotal = Object.values(fb).reduce((n, v) => n + (v || 0), 0);
  const { grew, total: fbNew } = fallbackDelta(fb);
  put('Swallowed fallbacks',
    fbNew > 0 ? 'warn' : 'ok',
    grew.length
      ? `${fbNew} error(s) swallowed since the last poll: ${grew.slice(0, 3).map(([k, d]) => `${k} +${d}`).join(', ')}`
      : `${fbTotal} since the restart`);

  const recent5xx = (s.errors || []).filter(e => e.status >= 500 && s.ts - e.ts < 300).length;
  if (recent5xx > 0) reasons.push(`${recent5xx} server errors in the last 5 min`);

  let level = Object.values(rows).reduce(worst, 'ok');
  if (recent5xx > 0) level = worst(level, 'warn');
  // The browser's own view. When the backend wedges, no snapshot arrives at
  // all: the numbers go quietly stale while still looking perfectly healthy.
  // Only the client can see that, and during a freeze it is the ONLY live
  // signal there is — so it outranks everything else.
  return { level: stale(level), reasons, rows };
}
const SEV_TEXT = { ok: 'text-fg-muted', warn: 'text-amber-500', bad: 'text-red-500' };
const SEV_VALUE = { ok: 'text-fg', warn: 'text-amber-500', bad: 'text-red-500' };
const SEV_BAR  = { ok: 'bg-accent', warn: 'bg-amber-500', bad: 'bg-red-500' };

// ── plain-language help ──────────────────────────────────────────────────────
// Toggled by the ? button in the header and remembered in localStorage. Keyed
// by the exact section title / row label, so a Row never has to be told its own
// explanation — no prop drilling, and a renamed label loudly loses its help
// instead of quietly showing the wrong one. Written for someone who is NOT a
// backend engineer: what the number means, and what a bad value looks like.
// Link to the error tracker the operator runs; unset = no link.
const ERROR_TRACKER_URL = import.meta.env?.VITE_ERROR_TRACKER_URL || '';
const HELP_KEY = 'edablo.devstats.help';
const HelpCtx = createContext(false);

const HELP = {
  // sections
  'HTTP': 'Every click in the panel sends a request to the server. This is the traffic.',
  'DB pool': 'A fixed set of ready-made connections to the database, lent out and returned. Everything waits when they run out.',
  'Process': 'The backend program itself (uvicorn) — its memory, its CPU, its responsiveness.',
  'Host': 'The whole VPS, not just the panel: the database, n8n and everything else share it.',
  'Tenants': 'The same traffic split by client. "system" = internal requests that arrived without a client subdomain.',
  'Tenants columns': 'Per client: requests since the restart, their own slow tail (p95), open live connections, failed requests, and how long ago they were last active.',
  'Slow endpoints (by total time)': 'Ranked by count \u00d7 duration, so this is where the server actually spends its time — not merely what feels slow once. "in flight" is the average queue an endpoint met on arrival: a high average there means the row is slow because it kept turning up in crowds, not because the handler is expensive.',
  'Recent errors': 'Failed requests since the restart, newest first. Red (5xx) means the server broke and should be empty. Amber (4xx) means the request was rejected or not found — usually harmless, and this is where a tenant\u2019s "4xx" count comes from. GlitchTip holds the full stack traces.',
  // rows
  'In flight': 'Requests being handled this instant. "peak" is the busiest moment since the restart.',
  'Requests / s': 'How fast requests are arriving: the last full second, and the average over the last minute.',
  'Latency': 'How long requests take, counted over the last few minutes only \u2014 the window is named in the section header, so this row goes quiet by itself once a slow burst is over. p50 = the typical one (half are faster). p95 = the slow tail, 1 in 20. Judge the panel by p95 \u2014 the average hides exactly what annoys people. "idle" is the p50 of requests that arrived with nothing else in flight: that is what the work really costs, so p95 far above it means the requests were queueing, not that the code got slower. "peak" is the slowest single request since the restart, kept because a one-off freeze is worth remembering.',
  'Responses': 'Answers sent since the restart. 4xx = the request was wrong or not allowed (often normal). 5xx = the server broke, and should stay 0.',
  'In use': 'Connections busy right now out of the ceiling. When "peak" creeps toward the ceiling, the pool is your next bottleneck.',
  'Checkouts': 'How many times a connection has been borrowed — a rough odometer of database work done.',
  'Waited for slot': 'How often a request had to queue because every connection was busy. Regularly above 0 means the pool is too small, or something holds connections too long.',
  'Exhausted': 'The pool ran completely dry and requests were blocked. Should stay 0 — this is the first number to check when the panel "hangs".',
  'Server connections': 'Connections open on the database server from every program together: this panel, Baserow, automations, backups. When they reach the limit nobody new can connect. Many idle ones that keep growing mean that some program does not close its connections.',
  'RSS': 'Memory the backend holds. The bar is against its limit: the system slows it down at "high" and kills it at "max". Slowly climbing over hours = a leak.',
  'CPU': 'Share of one processor core. Short spikes while working are fine; a permanently high value is not.',
  'Event-loop lag': 'How late the server is to its own alarm clock. Near 0 is healthy. Hundreds of milliseconds means something is blocking everything at once, and the whole panel stutters.',
  'Load 1/5/15': 'Average number of tasks waiting for the processor over 1, 5 and 15 minutes. Below the core count is comfortable.',
  'RAM available': 'Free memory on the machine. As this approaches zero the system starts killing programs to survive.',
  'Thumbnails': 'Once an hour the server prepares small pictures of new PDF, DXF, Office and STEP files. "no picture" are files that could not be drawn: over the size limit, or damaged. They are tried again after a week.',
  'SSE streams': 'Open live connections pushing updates into browsers — that is how tables refresh without a reload. Roughly the number of open panel tabs.',
};

// ── tiny layout atoms ────────────────────────────────────────────────────────
function HelpLine({ k }) {
  const on = useContext(HelpCtx);
  if (!on || !HELP[k]) return null;
  return <div className="text-2xs text-fg-muted leading-snug mt-0.5 mb-1 pr-6">{HELP[k]}</div>;
}

function Section({ title, extra, children }) {
  return (
    <div className="px-3 py-2 border-b border-line last:border-b-0">
      <div className="flex items-center gap-2 mb-1.5">
        <span className="text-2xs font-semibold uppercase tracking-wide text-fg-muted">{title}</span>
        {extra}
      </div>
      <HelpLine k={title} />
      {children}
    </div>
  );
}
function Row({ label, level = 'ok', children }) {
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 py-0.5">
        <span className={'text-xs ' + SEV_TEXT[level]}>
          {level !== 'ok' && <span aria-hidden="true">{level === 'bad' ? '\u25cf ' : '\u25b2 '}</span>}
          {label}
        </span>
        <span className={'text-xs font-mono tabular-nums text-right ' + SEV_VALUE[level]}>{children}</span>
      </div>
      <HelpLine k={label} />
    </div>
  );
}
function Bar({ ratio, level }) {
  const pct = Math.min(100, Math.max(0, Math.round((ratio || 0) * 100)));
  return (
    <div className="h-1 rounded-full bg-surface-2 overflow-hidden mt-1">
      <div className={'h-full rounded-full ' + SEV_BAR[level]} style={{ width: pct + '%' }} />
    </div>
  );
}

// ═════════════════════════════════════════════════════════════════════════════
export default function DevStatsPill() {
  const [open, setOpen]     = useState(false);
  const [snap, setSnap]     = useState(null);
  const [fail, setFail]     = useState(false);
  const [lastOk, setLastOk] = useState(null);
  const [now, setNow]       = useState(Date.now());
  const [copied, setCopied] = useState(false);
  const [help, setHelp] = useState(() => {
    try { return localStorage.getItem(HELP_KEY) === '1'; } catch { return false; }
  });
  const snapRef = useRef(null);

  const load = useCallback(async () => {
    if (document.hidden) return;
    try {
      const r = await getDevStats();
      snapRef.current = r;
      setSnap(r);
      setFail(false);
      setLastOk(Date.now());
    } catch {
      setFail(true);
    }
  }, []);

  // A clock independent of the poll. Without it, a wedged backend simply stops
  // re-rendering this component and the last healthy snapshot sits there
  // looking current forever — the one failure mode a monitor must not have.
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, open ? 2000 : 10000);
    return () => clearInterval(id);
  }, [open, load]);

  useEscapeKey(() => setOpen(false), open);

  const toggleHelp = () => {
    setHelp(v => {
      const next = !v;
      try { localStorage.setItem(HELP_KEY, next ? '1' : '0'); } catch { /* private mode — session-only is fine */ }
      return next;
    });
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(snapRef.current, null, 2));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable — nothing to do */ }
  };

  const staleS = lastOk ? (now - lastOk) / 1000 : null;
  const { level, reasons, rows: lv } = analyze(snap, staleS);
  const pool = snap?.pool || {};
  const http = snap?.http || {};
  const lat  = http.latency || {};
  const rss  = snap?.proc?.rss;
  const cg   = snap?.proc?.cgroup;

  const pillText = staleS != null && staleS > 25
    ? `no answer ${Math.round(staleS)}s`
    : snap
      ? `${pool.in_use ?? '?'}/${pool.max ?? '?'} · ${fmtBytes(rss)} · ${fmtMs(lat.p95)}`
      : fail ? 'stats?' : '…';
  const pillTitle = 'Server stats — pool in-use/max · RSS · p95' +
    (reasons.length ? '\n- ' + reasons.join('\n- ') : '');

  return (
    <div className="flex-shrink-0">
      <button
        onClick={() => setOpen(o => !o)}
        title={pillTitle}
        className={'p-1.5 rounded-lg hidden sm:flex items-center justify-center gap-1 transition-colors ' +
          (open ? 'bg-accent-bg text-accent' : SEV_TEXT[level] + ' hover:text-fg hover:bg-surface-2')}
      >
        <Activity size={16} />
        <span className="text-2xs font-mono tabular-nums leading-none hidden sm:block">{pillText}</span>
      </button>

      {open && (
        <SetupWindow
          storageKey="edablo.devstats.window"
          title={<span className="text-sm font-semibold text-fg">Server stats <span className={'text-2xs font-normal ' + (staleS > 12 ? SEV_TEXT[level] : 'text-fg-muted')} title="Time since the backend last restarted — every counter below resets then.">up {fmtAgo(snap?.uptime_s)}{staleS > 12 ? ` · no update for ${Math.round(staleS)}s` : ''}</span></span>}
          icon={<Activity size={16} className={level === 'ok' ? 'text-accent' : SEV_TEXT[level]} />}
          onClose={() => setOpen(false)}
          exclusive={false}
          zIndex={10410}
          defaultRect={{ w: 480, h: 620 }}
          actions={
            <>
              <button onClick={toggleHelp} title="Explain these numbers in plain language" aria-pressed={help}
                className={'inline-flex items-center justify-center w-6 h-6 rounded-lg transition-colors ' +
                  (help ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-muted')}>
                <HelpCircle size={14} />
              </button>
              <button onClick={copy} title="Copy the full JSON snapshot (paste it into a debugging chat)"
                className="inline-flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-muted transition-colors">
                {copied ? <Check size={14} className="text-accent" /> : <Copy size={14} />}
              </button>
            </>
          }
        >
            <div className="overflow-y-auto">
              <HelpCtx.Provider value={help}>
              {fail && !snap && (
                <div className="px-3 py-4 text-xs text-fg-muted">Could not load /panel/dev-stats.</div>
              )}

              {(reasons.length > 0) && (
                <div className={'px-3 py-2 border-b border-line text-xs leading-snug ' + SEV_TEXT[level]}>
                  <span className="font-semibold">{level === 'bad' ? 'Needs attention: ' : 'Worth a look: '}</span>
                  {reasons.join(' \u00b7 ')}
                </div>
              )}

              {snap && (
                <>
                  <Section
                    title="HTTP"
                    extra={lat.window_s ? (
                      <span className="text-2xs text-fg-muted ml-auto" title="Totals and error counts run since the restart; the latency row does not.">
                        latency: last {Math.round(lat.window_s / 60)} min
                      </span>
                    ) : null}
                  >
                    <Row label="In flight" level={lv['In flight']}>{http.in_flight} <span className="text-fg-muted">(peak {http.in_flight_hw})</span></Row>
                    <Row label="Requests / s">{http.rps_now} <span className="text-fg-muted">now · {http.rps_60} avg 60s</span></Row>
                    <Row label="Latency" level={lv['Latency']}>
                      {fmtMs(lat.p50)} p50 · {fmtMs(lat.p95)} p95 · {fmtMs(lat.max)} max
                      {lat.quiet_p50 != null ? <span className="text-fg-muted"> · {fmtMs(lat.quiet_p50)} idle</span> : null}
                      {lat.max_all > (lat.max ?? 0) ? <span className="text-fg-muted"> (peak {fmtMs(lat.max_all)})</span> : null}
                    </Row>
                    <Row label="Responses" level={lv['Responses']}>{http.total} <span className="text-fg-muted">total · {http.s4xx} 4xx ·</span> <span className={http.s5xx > 0 ? 'text-red-500' : 'text-fg-muted'}>{http.s5xx} 5xx</span></Row>
                  </Section>

                  <Section title="DB pool" extra={pool.since ? <span className="text-2xs text-fg-muted ml-auto">counters since restart</span> : null}>
                    <Row label="In use" level={lv['In use']}>{pool.in_use}/{pool.max} <span className="text-fg-muted">(peak {pool.high_water})</span></Row>
                    <Bar ratio={pool.max ? (pool.in_use || 0) / pool.max : 0} level={lv['In use']} />
                    <Row label="Checkouts">{pool.checkouts ?? '—'}</Row>
                    <Row label="Waited for slot" level={lv['Waited for slot']}>{pool.waited ?? 0} <span className="text-fg-muted">(max wait {fmtMs(pool.wait_ms_max)})</span></Row>
                    <Row label="Exhausted" level={lv['Exhausted']}>
                      <span className={pool.exhausted > 0 ? 'text-amber-500' : ''}>{pool.exhausted ?? 0}</span>
                      {pool.last_exhausted ? <span className="text-fg-muted"> · last {fmtAgo(Math.round(snap.ts - pool.last_exhausted))} ago</span> : null}
                    </Row>
                    <Row label="Server connections" level={lv['Server connections']}>
                      {snap.pg?.used != null ? `${snap.pg.used}/${snap.pg.max}` : '\u2014'}
                      {snap.pg?.used != null ? <span className="text-fg-muted"> ({snap.pg.idle} idle, peak {snap.pg.high_water}{snap.pg.age_s > 120 ? `, ${fmtAgo(snap.pg.age_s)} old` : ''})</span> : null}
                    </Row>
                  </Section>

                  <Section title="Process">
                    <Row label="RSS" level={lv['RSS']}>
                      {fmtBytes(rss)}
                      {cg?.high ? <span className="text-fg-muted"> / high {fmtBytes(cg.high)} · max {fmtBytes(cg.max)}</span> : null}
                    </Row>
                    {cg?.high ? <Bar ratio={rss ? rss / cg.high : 0} level={lv['RSS']} /> : null}
                    <Row label="CPU" level={lv['CPU']}>{snap.proc?.cpu_pct != null ? snap.proc.cpu_pct + '%' : '—'}</Row>
                    <Row label="Event-loop lag" level={lv['Event-loop lag']}>
                      <span className={(snap.loop?.lag_ms ?? 0) > 150 ? 'text-amber-500' : ''}>{fmtMs(snap.loop?.lag_ms)}</span>
                      <span className="text-fg-muted"> · max {fmtMs(snap.loop?.lag_max_ms)}</span>
                    </Row>
                    {(snap.loop?.spikes || []).length > 0 && (
                      <div className="text-2xs text-amber-500 font-mono tabular-nums pt-1">
                        freezes: {snap.loop.spikes.slice(0, 3).map(sp => `${fmtMs(sp.ms)} ${fmtAgo(Math.round(snap.ts - sp.ts))} ago`).join('   ')}
                      </div>
                    )}
                  </Section>

                  <Section title="Host">
                    <Row label="Load 1/5/15" level={lv['Load 1/5/15']}>{(snap.host?.load || []).map(v => v.toFixed(2)).join(' · ') || '—'}</Row>
                    <Row label="RAM available" level={lv['RAM available']}>{fmtBytes(snap.host?.mem?.available)} <span className="text-fg-muted">of {fmtBytes(snap.host?.mem?.total)}</span></Row>
                    <Row label="Thumbnails" level={lv['Thumbnails']}>
                      {snap.prewarm ? `${snap.prewarm.rendered} new, ${snap.prewarm.waiting} waiting` : '\u2014'}
                      {snap.prewarm ? <span className="text-fg-muted"> · {snap.prewarm.too_large + snap.prewarm.broken} no picture ({snap.prewarm.too_large} too large) · {fmtAgo(snap.prewarm.age_s)} ago</span> : null}
                    </Row>
                    <Row label="SSE streams">{snap.sse ? `${snap.sse.page_streams} page (${snap.sse.pages} pages) · ${snap.sse.global_streams} global` : snap.streams_open}</Row>
                  </Section>

                  <Section title="Tenants">
                    <HelpLine k="Tenants columns" />
                    {(snap.tenants || []).length === 0 && <div className="text-xs text-fg-muted">No traffic recorded yet.</div>}
                    {(snap.tenants || []).map(t => (
                      <div key={t.tenant} className="flex items-baseline gap-2 py-0.5 text-2xs font-mono tabular-nums">
                        <span className="text-fg w-20 truncate flex-shrink-0" title={t.tenant === '-' ? 'system / no tenant host' : t.tenant}>
                          {t.tenant === '-' ? 'system' : t.tenant}
                        </span>
                        <span className="text-fg-muted">{t.total} req</span>
                        <span className="text-fg-muted">p95 {fmtMs(t.p95_ms)}</span>
                        {t.sse > 0 && <span className="text-fg-muted">{t.sse} sse</span>}
                        {t.e5 > 0 && <span className="text-red-500">{t.e5} failed</span>}
                        {t.e4 > 0 && (
                          <span className="text-fg-faint" title="Rejected or not-found requests. Usually harmless: a probe without a token, a stale link. See Recent errors below.">{t.e4} 4xx</span>
                        )}
                        <span className="text-fg-faint ml-auto">{fmtAgo(t.last_ago_s)} ago</span>
                      </div>
                    ))}
                  </Section>

                  <Section title="Slow endpoints (by total time)">
                    {(snap.slow_endpoints || []).slice(0, 6).map(e => (
                      <div key={e.path} className="flex items-baseline gap-2 py-0.5 text-2xs font-mono tabular-nums">
                        <span className="text-fg truncate" title={e.path}>{e.path}</span>
                        <span className="text-fg-muted flex-shrink-0 ml-auto">{e.count}× · {fmtMs(e.avg_ms)} avg · {fmtMs(e.max_ms)} max{e.avg_conc >= 2 ? ` · ${e.avg_conc} in flight` : ''}</span>
                      </div>
                    ))}
                    {(snap.slow_endpoints || []).length === 0 && <div className="text-xs text-fg-muted">Nothing yet.</div>}
                  </Section>

                  <Section
                    title="Recent errors"
                    extra={ERROR_TRACKER_URL &&
                      <a href={ERROR_TRACKER_URL} target="_blank" rel="noreferrer"
                         className="ml-auto inline-flex items-center gap-1 text-2xs text-fg-muted hover:text-accent">
                        GlitchTip <ExternalLink size={12} />
                      </a>
                    }
                  >
                    {(snap.errors || []).length === 0 && <div className="text-xs text-fg-muted">Nothing failed since the restart.</div>}
                    {(snap.errors || []).slice(0, 8).map((e, i) => (
                      <div key={i} className="py-0.5 text-2xs font-mono tabular-nums" title={e.note || undefined}>
                        <span className="text-fg-faint">{fmtClock(e.ts)}</span>{' '}
                        <span className={e.status >= 500 ? 'text-red-500' : 'text-amber-500'}>{e.status}</span>{' '}
                        <span className="text-fg-muted">{e.tenant !== '-' ? e.tenant + ' ' : ''}</span>
                        <span className="text-fg">{e.method} {e.path}</span>{' '}
                        <span className="text-fg-muted">{fmtMs(e.ms)}</span>
                      </div>
                    ))}
                  </Section>
                </>
              )}
              </HelpCtx.Provider>
            </div>
        </SetupWindow>
      )}
    </div>
  );
}
