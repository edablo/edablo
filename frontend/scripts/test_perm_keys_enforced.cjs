// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_perm_keys_enforced.cjs (T1645)
 *
 * A per-role gate the designer can AUTHOR must be READ by something.
 *
 * T1536 shipped `allowSavedFiltersPerms`: the designer could restrict "Save own
 * filters" to chosen roles, the setting saved, the chips echoed it back -- and
 * it had ONE occurrence in the whole repo, at the write site. Nothing read it.
 * A viewer of an excluded role saw the control exactly like everyone else, and
 * screenshots of the two accounts were indistinguishable. That is T861's shape
 * ("authored, saved, echoed back by the chips, and gated exactly nothing") and
 * it is invisible by construction: the designer's screen shows the setting
 * working, because the setting IS saved. Only a second account shows the truth.
 *
 * THE RULE: every `permKey` authored in InteractionsTab must appear somewhere
 * OUTSIDE it. Where is deliberately not this gate's business -- there are two
 * legitimate homes and both are in use:
 *   OP_PERM_KEYS in utils/roles  driven by ViewRouter for a VIEW TYPE and by
 *                            InterfaceCanvas for a standalone widget (T1751), and
 *   the widget itself        for a standalone widget that never routes through
 *                            ViewRouter (StatTile does this for onClickPerms /
 *                            statJumpPerms with a written reason; the Timer now
 *                            does it for allowSavedFiltersPerms).
 * Pinning the HOME would fight legitimate code and teach people to edit the
 * gate. Pinning that SOMEBODY READS IT cannot be satisfied by accident.
 *
 * Measured when this landed: of twenty authored keys, nineteen had a reader and
 * exactly one did not. So the baseline is empty and this is a hard rule -- the
 * cheapest moment to put a ratchet in, and the only task left for it is to
 * refuse the twenty-first key that gates nothing.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const AUTHOR = 'components/widgetConfig/InteractionsTab.jsx';

// A key may be enforced under a DIFFERENT NAME. That is legal, and it has to be
// NAMED here with where the reading happens -- an exception nobody wrote down is
// indistinguishable from the bug this gate exists to catch.
//
// Found by this gate on its first run, which is the point: `pdfPerms` has no
// reader anywhere, front or back. It is a ROW LABEL. The values it collects are
// written into the `pdf` object as {visibleTo, ownerOnly}, and the server reads
// THOSE in router_pdf._pdf_export_allowed (T838/T839/T824). So the gate is real
// and it is server-side -- only the name does not travel.
const ENFORCED_ELSEWHERE = {
  pdfPerms: 'row label only: values land in pdf.{visibleTo,ownerOnly}, read by '
          + 'router_pdf._pdf_export_allowed (server-side, T838/T839)',
};

function walk(dir, out = []) {
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name);
    const st = fs.statSync(p);
    if (st.isDirectory()) { if (name !== 'node_modules') walk(p, out); }
    else if (/\.(js|jsx)$/.test(name)) out.push(p);
  }
  return out;
}

const authorSrc = fs.readFileSync(path.join(SRC, AUTHOR), 'utf8');
const keys = [...new Set([...authorSrc.matchAll(/permKey\s*:\s*'([A-Za-z]+)'/g)].map(m => m[1]))].sort();
ok('the author file declares perm keys at all (otherwise this gate reads nothing)',
   keys.length > 5, keys.length + ' key(s)');

const files = walk(SRC).filter(p => path.relative(SRC, p).split(path.sep).join('/') !== AUTHOR);
const texts = files.map(p => ({ rel: path.relative(SRC, p).split(path.sep).join('/'), body: fs.readFileSync(p, 'utf8') }));

const orphans = [];
for (const k of keys) {
  // Comments count as a reader ONLY if code does too -- a key named solely in
  // prose is exactly the case this gate exists to catch, and two of today's
  // findings were comments asserting a property the code did not have.
  const readers = texts.filter(t => t.body.split(NL)
    .filter(l => !l.trim().startsWith('//') && !l.trim().startsWith('*'))
    .join(NL).includes(k)).map(t => t.rel);
  if (!readers.length && !ENFORCED_ELSEWHERE[k]) orphans.push(k);
}
ok('every perm key the designer can author is READ by something outside the author file',
   orphans.length === 0,
   orphans.map(k => k + '  -- authored, saved, echoed back, and gating nothing').join(NL));

// Coverage, printed every run: a gate that does not say how much it looked at is
// indistinguishable from one that looked at nothing (T1637).
const exempt = keys.filter(k => ENFORCED_ELSEWHERE[k]);
console.log(`      coverage: ${keys.length} authored key(s) checked against ${files.length} file(s); `
          + `${exempt.length} named exception(s): ${exempt.join(', ') || 'none'}`);
// The exception list must not rot into a hiding place: an entry for a key the
// author file no longer declares is dead, and dead entries are how an allow-list
// turns back into a deny-list nobody reads.
const stale = Object.keys(ENFORCED_ELSEWHERE).filter(k => !keys.includes(k));
ok('no named exception outlives the key it excuses', stale.length === 0, stale.join(', '));

console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
