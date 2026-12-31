// SPDX-License-Identifier: AGPL-3.0-or-later
// T2591: the device preview keeps its own sessionStorage and history, answers media
// queries as a touch screen, and its sizes are sane. Runs the real sources.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { requireExport } = require('./src_module.cjs');
const ROOT = path.join(__dirname, '..');
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : ' => ' + JSON.stringify(got))); };

global.window = { frameElement: null };
const pick = (file, names) => Object.fromEntries(names.map(n => [n, requireExport(path.join(ROOT, file), n)]));
const { touchQuery, FRAME_PREFIX, FRAME_PARAM, FRAME_ATTR, FRAME_STEP } = pick('src/state/deviceFrame.js', ['touchQuery', 'FRAME_PREFIX', 'FRAME_PARAM', 'FRAME_ATTR', 'FRAME_STEP']);

const src = fs.readFileSync(path.join(ROOT, 'public/prepaint.js'), 'utf8');
const block = src.slice(src.indexOf('// 0. Device preview'), src.indexOf('// 1. Viewport'));

function storage(init) {
  const m = new Map(Object.entries(init));
  return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k),
    key: i => [...m.keys()][i] ?? null, get length() { return m.size; }, dump: () => Object.fromEntries(m) };
}
function run(isFrame, init) {
  const real = storage(init);
  const attrs = {};
  const calls = { push: 0, pop: [], step: [] };
  const location = { href: 'https://x.test/panel/p1?view=a&device_frame=1' };
  const history = { state: { idx: 0 },
    replaceState(s, t, u) { this.state = s; if (u) location.href = new URL(u, location.href).href; },
    pushState() { calls.push++; }, go() {} };
  const window = { sessionStorage: real, history, dispatchEvent: e => calls.pop.push(e.state),
    frameElement: isFrame ? { hasAttribute: n => n === 'data-device-frame', dispatchEvent: e => calls.step.push([e.type, e.detail]) } : null };
  vm.runInNewContext(block, { window, location, URL, Object, Math, setTimeout: f => f(),
    document: { documentElement: { setAttribute: (k, v) => { attrs[k] = v; } } },
    PopStateEvent: class { constructor(t, i) { this.state = i.state; } }, CustomEvent: class { constructor(t, i) { this.type = t; this.detail = i.detail; } } });
  return { window, real, attrs, calls, location, history };
}

const OUTER = { _preview: '0', edablo_iface_mode: 'design', edablo_read_draft: '1' };
{
  const f = run(true, { ...OUTER, 'edablo_frame:_preview': '1' });
  const s = f.window.sessionStorage;
  check('frame does not read the mode of the window', s.getItem('edablo_iface_mode') === null);
  check('frame reads its own key', s.getItem('_preview') === '1');
  s.setItem('edablo_iface_mode', 'live'); s.removeItem('_preview'); s.setItem('x', '1');
  check('length and key() list only the frame', s.length === 2 && [s.key(0), s.key(1)].sort().join() === 'edablo_iface_mode,x' && s.key(2) === null, s.length);
  s.clear();
  check('writes, remove and clear leave the window as it was', JSON.stringify(f.real.dump()) === JSON.stringify(OUTER), f.real.dump());
  check('touch variant is set before paint', f.attrs['data-pointer'] === 'touch');
  check('helper parameter is gone, the rest stays', f.location.href === 'https://x.test/panel/p1?view=a', f.location.href);
  f.history.pushState({ idx: 1 }, '', '/panel/p2');
  f.history.pushState({ idx: 2 }, '', '/panel/p3');
  check('pushState adds no step to the browser', f.calls.push === 0 && f.location.href.endsWith('/p3'));
  f.history.back();
  check('back goes one page back and tells the router', f.location.href.endsWith('/p2') && f.calls.pop[0].idx === 1, f.calls.pop);
  f.history.forward();
  check('forward returns', f.location.href.endsWith('/p3'));
  f.history.go(-9); f.history.back();
  check('back stops at the first page', f.location.href.endsWith('/p1?view=a') && f.calls.pop.length === 3, f.calls.pop);
  // start, push, push, back to p2, forward to p3, go(-9) to p1; the last back moves nothing
  check('every move tells the window whether a step back exists', f.calls.step.map(s => s[1]).join() === 'false,true,true,true,true,false'
    && f.calls.step.every(s => s[0] === FRAME_STEP), f.calls.step);
}
{
  const w = run(false, OUTER);
  check('an ordinary window is untouched', w.window.sessionStorage === w.real && !Object.keys(w.attrs).length);
  w.history.pushState({}, '', '/x');
  check('an ordinary window keeps the native pushState', w.calls.push === 1);
}

const T = '(min-width: 0px)', F = '(max-width: 0px)';
check('hover none + pointer coarse', touchQuery('(hover: none), (pointer: coarse)') === `${T}, ${T}`);
check('hover hover + pointer fine', touchQuery('(hover:hover) and (pointer: fine)') === `${F} and ${F}`);
check('pointer none is not a touch screen', touchQuery('(pointer: none)') === F);
check('width is left alone', touchQuery('(max-width: 767px) and (pointer: coarse)') === `(max-width: 767px) and ${T}`);
check('names in prepaint.js and deviceFrame.js agree', [FRAME_PREFIX, FRAME_PARAM, FRAME_ATTR, FRAME_STEP].every(n => block.includes(`'${n}'`)));

const { frameSize, frameScale, readChoice, clampSize, screenRadius } = pick('src/utils/deviceSizes.js', ['frameSize', 'frameScale', 'readChoice', 'clampSize', 'screenRadius']);
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
check('phone and tablet', eq(frameSize(readChoice(null)), { w: 390, h: 844 }) && eq(frameSize(readChoice({ id: 'tablet', landscape: true })), { w: 1180, h: 820 }));
check('custom turns too', eq(frameSize(readChoice({ id: 'custom', landscape: true, w: 500, h: 900 })), { w: 900, h: 500 }));
check('broken stored choice falls back', eq(readChoice({ id: 'x', w: 'abc', h: -1 }), { id: 'phone', landscape: false, w: 412, h: 915 }));
check('size limits', clampSize('10', 1) === 240 && clampSize('99999', 1) === 2560 && clampSize('', 300) === 300);
check('scale only goes down', frameScale({ w: 390, h: 844 }, { w: 2000, h: 2000 }) === 1 && frameScale({ w: 390, h: 844 }, { w: 1000, h: 422 }) === 0.5);

check('round screen: phones more than the tablet, none for a custom size', screenRadius({ id: 'phone' }, 1) === 34 && screenRadius({ id: 'small' }, 0.5) === 17
  && screenRadius({ id: 'tablet' }, 1) === 18 && screenRadius({ id: 'custom' }, 1) === null);

console.log(failed ? `${failed} FAILED` : 'ALL PASS');
process.exit(failed ? 1 : 0);
