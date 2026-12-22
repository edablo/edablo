// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_commit_trace.cjs -- T2117
// Guards the React commit-chain recorder in public/prepaint.js (block 6) and its
// hand-off to observability/sentry.js. React #185 names the first update after the
// nested-update counter passed 50, i.e. a bystander; the recorder is the only thing
// that can name the component that kept scheduling work, so it must (a) report a
// changed useState hook, (b) skip a bailed-out subtree, (c) stay bounded, (d) step
// aside for a real DevTools hook, and (e) actually reach the #185 event.
// Runs the REAL block from the shipped file in a vm with a fake window.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const prepaint = fs.readFileSync(path.join(ROOT, 'public/prepaint.js'), 'utf8');
const start = prepaint.indexOf('// 6. React commit-chain recorder');
if (start < 0) { console.error('FAIL block 6 not found in public/prepaint.js'); process.exit(1); }
const block = prepaint.slice(start);

let fails = 0;
const ok = (cond, msg) => { if (cond) console.log('ok  ', msg); else { fails++; console.error('FAIL', msg); } };

function run(win, flag = '1') {
  const localStorage = { getItem: (k) => (k === 'edablo_commit_trace' ? flag : null) };
  const ctx = { window: win, localStorage, performance: { now: () => 1234.5 }, Map, String, Math, Object };
  vm.runInNewContext(block, ctx);
  return win;
}

// Minimal fibers. tag 0 = function component, 5 = host element.
const hooks = (...vals) => {
  let head = null;
  for (let i = vals.length - 1; i >= 0; i--) head = { memoizedState: vals[i], queue: {}, next: head };
  return head;
};
function Comp() {}
Comp.displayName = 'CellChurner';
function Quiet() {}

// 1. installs a hook React accepts
const w = run({});
const hook = w.__REACT_DEVTOOLS_GLOBAL_HOOK__;
ok(hook && hook.supportsFiber === true && typeof hook.inject === 'function' && hook.inject({}) != null, 'installs a fiber-capable DevTools hook');
ok(typeof w.__edabloCommitTrace === 'function', 'exposes __edabloCommitTrace');

// 2. a changed state hook is reported with its index and host element
const hostEl = { tagName: 'TD', className: 'px-2 cell extra more' };
const prevA = { tag: 0, type: Comp, memoizedState: hooks(1, 'x'), child: null, sibling: null };
const curA = { tag: 0, type: Comp, memoizedState: hooks(1, 'y'), alternate: prevA, sibling: null,
  child: { tag: 5, stateNode: hostEl, child: null, sibling: null } };
// 3. a bailed-out subtree: its child pointer is shared with the alternate, and the
// changed component inside it must NOT be walked into.
const hidden = { tag: 0, type: Quiet, memoizedState: hooks(2), alternate: { tag: 0, type: Quiet, memoizedState: hooks(1) }, child: null, sibling: null };
const sharedChild = hidden;
const prevB = { tag: 0, type: Quiet, memoizedState: null, child: sharedChild };
const curB = { tag: 0, type: Quiet, memoizedState: null, alternate: prevB, child: sharedChild, sibling: null };
curA.sibling = curB;
const rootCur = { tag: 3, child: curA, alternate: { child: null }, sibling: null };
hook.onCommitFiberRoot(1, { current: rootCur, pendingLanes: 32 });
hook.onPostCommitFiberRoot(1, { pendingLanes: 2 });
const t1 = w.__edabloCommitTrace();
const line = t1.lines[t1.lines.length - 1] || '';
ok(/u=CellChurner#1@td\.px-2\.cell\.extra\b/.test(line), 'reports CellChurner hook #1 with its host element: ' + line);
ok(/ pl=32 pp=2 /.test(line), 'records pending lanes at commit and after passive effects');
ok(!/Quiet/.test(line), 'does not walk into a bailed-out subtree');
ok(t1.src.length === 1 && /^CellChurner = function Comp/.test(t1.src[0]), 'source snippet only for components in the ring');
ok(t1.lines.every((l) => typeof l === 'string'), 'lines are flat strings (survive SDK normalizeDepth)');

// 4. bounded ring
for (let i = 0; i < 200; i++) hook.onCommitFiberRoot(1, { current: { tag: 3, child: null, sibling: null }, pendingLanes: 0 });
ok(w.__edabloCommitTrace().lines.length === 80, 'ring holds the last 80 commits');

// 5. a real DevTools hook is left alone
const real = { supportsFiber: true, mine: true };
const w2 = run({ __REACT_DEVTOOLS_GLOBAL_HOOK__: real });
ok(w2.__REACT_DEVTOOLS_GLOBAL_HOOK__ === real && !w2.__edabloCommitTrace, 'steps aside for an existing DevTools hook');

// 6. a throwing walk never escapes into React's commit
const w3 = run({});
let threw = false;
try { w3.__REACT_DEVTOOLS_GLOBAL_HOOK__.onCommitFiberRoot(1, null); } catch { threw = true; }
ok(!threw, 'onCommitFiberRoot swallows its own errors');

// 6b. T2149: without the flag an ordinary commit does not walk at all, even when one
// commit leaves work pending; a chain of pending commits arms it before React's 50.
const changedRoot = () => {
  const prev = { tag: 0, type: Comp, memoizedState: hooks(1), child: null, sibling: null };
  const cur = { tag: 0, type: Comp, memoizedState: hooks(2), alternate: prev, child: null, sibling: null };
  return { tag: 3, child: cur, alternate: { child: null }, sibling: null };
};
const w4 = run({}, null);
const h4 = w4.__REACT_DEVTOOLS_GLOBAL_HOOK__;
const lastLine = () => w4.__edabloCommitTrace().lines.slice(-1)[0];
for (let i = 0; i < 30; i++) h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 0 });
ok(/ n=0 /.test(lastLine()) && !/u=/.test(lastLine()), 'no flag, nothing pending: the commit is recorded and not walked: ' + lastLine());
for (let i = 0; i < 30; i++) h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: i % 2 ? 32 : 0 });
ok(/ n=0 /.test(lastLine()), 'no flag, pending work that clears between commits never arms');
for (let i = 0; i < 30; i++) h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 256 });
ok(/ n=0 /.test(lastLine()), 'a transition lane left pending (outside Sync/Continuous/Default) does not arm');
for (let i = 0; i < 8; i++) { h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 2 }); }
ok(/ n=0 /.test(lastLine()), 'still cheap below the arming length');
h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 2 });
ok(/u=CellChurner#0/.test(lastLine()), 'a chain of pending commits starts naming components: ' + lastLine());
h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 0 });
h4.onCommitFiberRoot(1, { current: changedRoot(), pendingLanes: 0 });
ok(/ n=0 /.test(lastLine()), 'the chain ending disarms it');
// a passive-effect loop: nothing pending at commit, work appears after passive effects
const w5 = run({}, null); const h5 = w5.__REACT_DEVTOOLS_GLOBAL_HOOK__;
for (let i = 0; i < 10; i++) { const r = { current: changedRoot(), pendingLanes: 0 }; h5.onCommitFiberRoot(1, r); h5.onPostCommitFiberRoot(1, { pendingLanes: 2 }); }
ok(/u=CellChurner#0/.test(w5.__edabloCommitTrace().lines.slice(-1)[0]), 'work pending only after passive effects arms too');
const rdc = path.join(ROOT, 'node_modules/react-dom/cjs/react-dom-client.production.js');
if (fs.existsSync(rdc)) ok(/0 !== \(remainingLanes & 42\)/.test(fs.readFileSync(rdc, 'utf8')), 'SYNC_LANES 42 is still the mask react-dom counts nested updates with');

// 7. the trace reaches the #185 event
const sentry = fs.readFileSync(path.join(ROOT, 'src/observability/sentry.js'), 'utf8');
ok(/error #185/.test(sentry) && /__edabloCommitTrace/.test(sentry) && /commit_trace/.test(sentry), 'sentry.js attaches the trace to a #185 event');

if (fails) { console.error(`\n${fails} failed`); process.exit(1); }
console.log('\nall passed');
