// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_loaf_attribution.cjs -- T2281
// Guards the attribution a `ui-longtask` report carries (observability/loafAttribution.js):
// the longtask entry says WHEN the main thread stalled, the long-animation-frame ring says
// WHAT ran -- invoker, bundle position, forced layout. Drives the REAL module with fake
// PerformanceLongAnimationFrameTiming entries and checks the wiring in sentry.js.
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const ROOT = path.join(__dirname, '..');
const M = path.join(ROOT, 'src/observability/loafAttribution.js');
const createLoafRing = requireExport(M, 'createLoafRing');
const summarizeFrame = requireExport(M, 'summarizeFrame');
const src = fs.readFileSync(path.join(ROOT, 'src/observability/sentry.js'), 'utf8');
let fails = 0;
const ok = (cond, msg) => { if (cond) console.log('ok  ', msg); else { fails++; console.error('FAIL', msg); } };

const frame = (t, dur, scripts = []) => ({
  startTime: t, duration: dur, blockingDuration: Math.max(0, dur - 50), renderStart: t + dur - 20,
  styleAndLayoutStart: t + dur - 10, scripts,
});
const script = (dur, invoker, url, pos, fn, layout = 0) => ({
  duration: dur, invoker, invokerType: 'event-listener', sourceURL: url, sourceCharPosition: pos,
  sourceFunctionName: fn, forcedStyleAndLayoutDuration: layout,
});

// 1. a frame is summarised: longest scripts first, URL reduced to the chunk name
{
  const s = summarizeFrame(frame(1000, 900, [
    script(100, 'TimerHandler:setTimeout', 'https://x/panel/assets/a-1.js', 10, 'a'),
    script(700, 'BUTTON.onclick', 'https://x/panel/assets/index-Abc.js', 12345, 'Mx', 120),
  ]));
  ok(s.dur === 900 && s.block === 850, 'duration and blocking duration kept');
  ok(s.scripts[0].invoker === 'BUTTON.onclick' && s.scripts[0].dur === 700, 'longest script first');
  ok(s.scripts[0].src === 'index-Abc.js:12345', 'source = chunk name + char position');
  ok(s.scripts[0].layout === 120, 'forced style/layout of the script kept');
  ok(s.style === 10 && s.render === 20, 'render and style/layout share of the frame kept');
}

// 2. the ring answers only frames overlapping the stall, and as flat strings
{
  const r = createLoafRing(5);
  r.push(frame(0, 60));
  r.push(frame(5000, 1200, [script(1100, 'DIV.onclick', 'https://x/panel/assets/index-A.js', 99, 'f', 300)]));
  r.push(frame(9000, 80));
  const got = r.around(5100, 6000);
  ok(got.length === 1, 'only the overlapping frame is attached');
  ok(typeof got[0] === 'string', 'each frame is ONE string (normalizeDepth would fold nested arrays)');
  ok(/dur=1200/.test(got[0]) && /1100ms DIV\.onclick \(event-listener\) index-A\.js:99 f layout=300/.test(got[0]), 'the string names the script, invoker and forced layout');
  for (let i = 0; i < 10; i++) r.push(frame(20000 + i * 100, 55));
  ok(r.size() === 5, 'the ring is bounded');
}

// 3. a frame without scripts (pure rendering) still says so
{
  const r = createLoafRing();
  r.push(frame(100, 300));
  ok(/\(no script\)/.test(r.around(0, 1000)[0]), 'a rendering-only frame reads "(no script)"');
}

// 3b. T2327: a frame that never rendered (renderStart 0) is not reported as render time.
// The numbers are GlitchTip #115, 2026-12-08: it read "render=1386 style=0 | (no script)".
{
  const r = createLoafRing();
  r.push({ startTime: 2875982, duration: 1386, blockingDuration: 1336, renderStart: 0, styleAndLayoutStart: 0, scripts: [] });
  const line = r.around(2875982, 2877368)[0];
  ok(line === 't=2875982 dur=1386 block=1336 no-render | (no script)', 'a frame without rendering reads "no-render": ' + line);
  ok(r.framesAround(2875982, 2877368)[0].render === 0, 'its render share is 0, not the whole frame');
  r.push(frame(100, 300));
  ok(/ render=20 style=10 /.test(r.around(0, 1000)[0]), 'a frame that did render keeps render= and style=');
}

// 4. sentry.js wiring
ok(/visibility: document\.visibilityState/.test(src), 'the report says whether the tab was visible (T2327)');
ok(/createLoafRing\(\)/.test(src) && /type: "long-animation-frame"/.test(src), 'sentry.js observes long-animation-frame into the ring');
ok(/extra\.loaf = loaf\.around\(/.test(src), 'the report attaches loaf frames');
ok(/captureForPerson\("ui-longtask"/.test(src), 'the report still goes through the audience gate (T2194)');
ok(/fingerprint: \["ui-longtask"\]/.test(src), 'the pinned fingerprint is unchanged (T1133)');

if (fails) { console.error(`FAIL: ${fails}`); process.exit(1); }
console.log('PASS -- loaf attribution');
