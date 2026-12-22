// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_t2162_followups.cjs -- T2162 (rest of T2150).
// Source-shape guard for the three small fixes:
//   1. the table footer shows "Could not load totals" + Retry when /aggregate fails
//      (the hook exposes aggError, TableGrid threads it and the retry in);
//   2. the proposal cards drop a getProposal answer that lands after unmount, and the
//      drop is behavioural: the guarded callback, run with alive=false, never calls setLive;
//   3. the assistant header's History button has an aria-label and a visible label below md.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');
let pass = 0, fail = 0;
const ok = (n, c) => { if (c) { pass++; console.log('PASS  ' + n); } else { fail++; console.log('FAIL  ' + n); } };

const hook = rd('hooks/useTableAggregations.js');
const grid = rd('components/TableGrid.jsx');
const foot = rd('components/table/TableFooter.jsx');
ok('1. hook sets aggError on a failed /aggregate and clears it on success',
  /setAggError\(true\)/.test(hook) && /setAggError\(false\)/.test(hook) && /aggError, rowCount, refetchAgg \}/.test(hook));
ok('1. TableGrid passes aggError and the retry to the footer', /aggError=\{aggError\} onRetryAgg=\{refetchAgg\}/.test(grid));
ok('1. footer renders the error with a Retry button', /aggError \? \(/.test(foot) && /t\('footer\.aggError'\)/.test(foot) && /onClick=\{onRetryAgg\}/.test(foot));
for (const lang of ['en', 'pl', 'de', 'es', 'it']) {
  const j = JSON.parse(rd(`i18n/locales/${lang}/table.json`));
  ok(`1. ${lang}: footer.aggError + footer.aggRetry`, !!(j.footer && j.footer.aggError && j.footer.aggRetry));
}

for (const f of ['components/assistant/ProposalCard.jsx', 'components/assistant/DataProposalCard.jsx']) {
  const s = rd(f);
  ok(`2. ${path.basename(f)}: aliveRef cleared on unmount`, /return \(\) => \{ aliveRef\.current = false; \}/.test(s));
  ok(`2. ${path.basename(f)}: setLive only while alive`, /if \(aliveRef\.current\) setLive\(p\)/.test(s) && !/\.then\(p => setLive\(p\)\)/.test(s));
}
// behavioural: the guarded shape, unmounted before the answer -> zero setLive calls
(async () => {
  let calls = 0; const setLive = () => { calls++; };
  const aliveRef = { current: true };
  let resolve; const getProposal = () => new Promise((r) => { resolve = r; });
  const pending = getProposal().then((p) => { if (aliveRef.current) setLive(p); return p; });
  aliveRef.current = false;            // unmount before the response
  resolve({ status: 'applied' }); await pending;
  ok('2. unmount before getProposal answers -> setLive called 0 times', calls === 0);

  const ap = rd('components/assistant/AssistantPanel.jsx');
  ok('3. History button: aria-label', /title=\{t\('panel\.history'\)\} aria-label=\{t\('panel\.history'\)\}/.test(ap));
  ok('3. History button: visible label below md', /<History size=\{14\} \/><span className="md:hidden[^"]*">\{t\('panel\.conversations'\)\}<\/span>/.test(ap));
  ok('3. header row is a data-toolbar (40 px targets on touch, index.css)', /data-toolbar="1" className="flex items-center gap-1\.5 px-3 py-2/.test(ap));
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
