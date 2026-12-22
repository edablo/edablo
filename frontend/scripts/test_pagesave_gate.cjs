#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_pagesave_gate.cjs
 * Regression guard for the publish gate added in T834 S2.
 * Run: node frontend/scripts/test_pagesave_gate.cjs   (plain node, no framework)
 *
 * Why this exists. The gate stops a publish when the draft write that should
 * precede it FAILED -- otherwise publish copies a draft that is missing the edit
 * still visible on the designer's screen and reports success. That is a silent
 * data loss, and the only way it was ever caught was a 409 reaching GlitchTip.
 * Clicking through it by hand is awkward (you have to make a save fail on
 * purpose), so the contract is pinned here instead.
 *
 * Extracts the REAL source so it tracks the actual code:
 *   state/pendingPageSave.js              -> registerPageSaveFlush, flushPendingPageSave
 *   components/InterfacePublishControls.jsx -> saveFailureReason
 *
 * The asymmetry under test is the whole point: an EXPLICIT {ok:false} blocks the
 * publish, but a flush that throws, returns nothing, or was never registered
 * must NOT -- the pre-existing rule is that a flush failure never blocks the
 * publish the user explicitly asked for.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const PASS = [];
const FAIL = [];

function check(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g !== w) { FAIL.push(label); console.log(`FAIL  ${label}: got ${g}, want ${w}`); }
  else PASS.push(label);
}

// --- load the bridge (plain ESM, no imports, no React) ----------------------
const bridgeSrc = fs.readFileSync(path.join(SRC, 'state', 'pendingPageSave.js'), 'utf8');
const bridge = new Function(
  `${bridgeSrc.replace(/^export /gm, '')}
   return { registerPageSaveFlush, flushPendingPageSave };`
)();

// --- load the message builder out of the .jsx ------------------------------
const ctrlSrc = fs.readFileSync(path.join(SRC, 'components', 'InterfacePublishControls.jsx'), 'utf8');
const fnMatch = ctrlSrc.match(/function saveFailureReason\(status\) \{[\s\S]*?\n\}/);
if (!fnMatch) {
  console.log('FAIL  saveFailureReason not found in InterfacePublishControls.jsx (renamed? inlined?)');
  console.log('\n0 passed, 1 failed');
  process.exit(1);
}
const saveFailureReason = new Function(`${fnMatch[0]}; return saveFailureReason;`)();

(async () => {
  // --- the bridge contract -------------------------------------------------
  check('no editor registered -> ok (publish proceeds)',
        await bridge.flushPendingPageSave(), { ok: true });

  let unreg = bridge.registerPageSaveFlush(async () => ({ ok: false, status: 409 }));
  check('editor reports a failed write -> verdict forwarded verbatim',
        await bridge.flushPendingPageSave(), { ok: false, status: 409 });
  unreg();
  check('after unregister the stale editor is gone',
        await bridge.flushPendingPageSave(), { ok: true });

  // The pre-T834 editor resolved void. A mixed deploy (old tab, new bundle)
  // must not turn that into a blocked publish.
  unreg = bridge.registerPageSaveFlush(async () => undefined);
  check('editor resolving void (old contract) -> ok, never blocks',
        await bridge.flushPendingPageSave(), { ok: true });
  unreg();

  unreg = bridge.registerPageSaveFlush(async () => { throw new Error('boom'); });
  check('editor that throws -> ok, publish still allowed',
        await bridge.flushPendingPageSave(), { ok: true });
  unreg();

  unreg = bridge.registerPageSaveFlush(async () => ({ ok: true }));
  check('healthy editor -> ok', await bridge.flushPendingPageSave(), { ok: true });
  unreg();

  // The flush must be AWAITED: a publish that races the write it is waiting for
  // is the bug this bridge existed to fix in the first place.
  let settled = false;
  unreg = bridge.registerPageSaveFlush(() => new Promise(res => setTimeout(() => {
    settled = true; res({ ok: false, status: 500 });
  }, 20)));
  const verdict = await bridge.flushPendingPageSave();
  check('slow editor is awaited, not raced', settled, true);
  check('slow editor verdict survives the await', verdict, { ok: false, status: 500 });
  unreg();

  // --- what the designer is told ------------------------------------------
  const r409 = saveFailureReason(409);
  const r403 = saveFailureReason(403);
  const rNet = saveFailureReason('network');
  const r500 = saveFailureReason(500);
  const rUnk = saveFailureReason('unknown');

  for (const [label, msg] of [['409', r409], ['403', r403], ['network', rNet], ['500', r500], ['unknown', rUnk]]) {
    check(`${label}: says plainly that nothing was published`, msg.startsWith('Nothing published'), true);
  }
  // A 409 is a data-level conflict: retrying re-sends the same rejected body.
  check('409: points at a reload', /reload/i.test(r409), true);
  check('409: does NOT suggest retrying', /try again|retry/i.test(r409), false);
  check('403: names the permission problem', /cannot edit|permission/i.test(r403), true);
  // 'network'/'unknown' are internal sentinels, not HTTP codes -- never shown raw.
  check('network: no "(error network)" leak', /error network/.test(rNet), false);
  check('unknown: no "(error unknown)" leak', /error unknown/.test(rUnk), false);
  check('500: shows the actual status code', /\(error 500\)/.test(r500), true);

  console.log(`\n${PASS.length} passed, ${FAIL.length} failed`);
  process.exit(FAIL.length ? 1 : 0);
})();
