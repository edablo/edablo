// SPDX-License-Identifier: AGPL-3.0-or-later
// observability/loafAttribution.js -- T2281
// WHAT blocked the main thread, for a `ui-longtask` report. The longtask entry carries
// only a start and a duration, so GlitchTip #115 says WHERE the person stood and never
// what ran: two events on 2026-11-23 (Panel Pracownika, table 859, single tasks of
// 1131 and 1752 ms) could not be attributed, and a sandbox replica of that page never
// reproduced them -- so the next event has to name the work itself.
// The Long Animation Frames API (Chrome 123+; the reporting browsers were Chrome 158)
// lists, per slow frame, the scripts that ran in it: who invoked them (a click
// handler, a timer, a fetch's .then), the bundle URL + character position of the
// function (de-minifiable with the release's sourcemaps), its duration, and how much
// of it was forced style/layout. This ring keeps the recent frames; the reporter asks
// it for the ones overlapping the stall.
//
// Dependency-free on purpose: frontend/scripts/test_loaf_attribution.cjs drives the
// real module with fake entries.

const MAX_FRAMES = 30;
const MAX_SCRIPTS = 4;

const tail = (url) => {
  const s = String(url || '');
  const i = s.lastIndexOf('/');
  return i >= 0 ? s.slice(i + 1) : s;
};

/** Reduce one PerformanceLongAnimationFrameTiming to a small, JSON-safe record. */
export function summarizeFrame(e) {
  const scripts = Array.from(e?.scripts || [])
    .map((s) => ({
      dur: Math.round(s.duration || 0),
      invoker: String(s.invoker || '').slice(0, 120),
      type: s.invokerType || '',
      src: tail(s.sourceURL) + (s.sourceCharPosition >= 0 ? ':' + s.sourceCharPosition : ''),
      fn: String(s.sourceFunctionName || '').slice(0, 60),
      layout: Math.round(s.forcedStyleAndLayoutDuration || 0),
    }))
    .sort((a, b) => b.dur - a.dur)
    .slice(0, MAX_SCRIPTS);
  return {
    t: Math.round(e?.startTime || 0),
    dur: Math.round(e?.duration || 0),
    block: Math.round(e?.blockingDuration || 0),
    // T2327: renderStart 0 means the frame never reached rendering (hidden tab, or nothing
    // to paint). Counting from startTime instead reported the WHOLE frame as render time,
    // so a 1386 ms stall with no rendering at all was filed as a 1386 ms render.
    rendered: !!e?.renderStart,
    render: e?.renderStart ? Math.round(Math.max(0, e.startTime + e.duration - e.renderStart)) : 0,
    style: Math.round(e?.styleAndLayoutStart ? (e.startTime + e.duration - e.styleAndLayoutStart) : 0),
    scripts,
  };
}

/** One frame as one line: `t=.. dur=.. block=.. render=.. style=.. | <script>; <script>`;
 *  `no-render` stands in for render/style when the frame painted nothing (T2327). */
export function frameLine(f) {
  const sc = (f.scripts || []).map((x) =>
    `${x.dur}ms ${x.invoker}${x.type ? ' (' + x.type + ')' : ''} ${x.src}${x.fn ? ' ' + x.fn : ''}${x.layout ? ' layout=' + x.layout : ''}`);
  return `t=${f.t} dur=${f.dur} block=${f.block} ${f.rendered ? `render=${f.render} style=${f.style}` : 'no-render'} | ${sc.join('; ') || '(no script)'}`;
}

export function createLoafRing(max = MAX_FRAMES) {
  const ring = [];
  return {
    push(entry) {
      ring.push(summarizeFrame(entry));
      if (ring.length > max) ring.shift();
    },
    /** Frames overlapping [t0, t1], longest first, at most `limit`, each FLATTENED to
     *  one line -- the SDK's normalizeDepth (3) would fold a nested scripts[] array
     *  into "[Object]" (the same reason T2117 flattens its commit trace). */
    around(t0, t1, limit = 5) {
      return ring
        .filter((f) => f.t <= t1 && f.t + f.dur >= t0)
        .sort((a, b) => b.dur - a.dur)
        .slice(0, limit)
        .map(frameLine);
    },
    /** The same frames as records (tests, local debugging). */
    framesAround(t0, t1, limit = 5) {
      return ring.filter((f) => f.t <= t1 && f.t + f.dur >= t0).sort((a, b) => b.dur - a.dur).slice(0, limit);
    },
    size() { return ring.length; },
  };
}
