// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_widget_key_identity.cjs (T1646)
 *
 * Every consumer of useWidgetUserFilters must pass `actionWidgetId || widgetId`
 * as the widgetKey -- never the bare `widgetId`.
 *
 * WHY THE CODE SHAPE *IS* THE PROPERTY HERE, unlike almost everywhere else we
 * check: `widgetKey` is the identity a viewer's own state is filed under -- the
 * active tab, the dropdown values, and (T1536) their saved filter sets. Inside a
 * linked or enveloped host the renderer receives the HOST's id as
 * `actionWidgetId`, and `widgetId` is null. Eight of the nine call sites compute
 * `const wid = actionWidgetId || widgetId` and pass `wid`; Timeline passed the
 * bare `widgetId` on one line while using the fallback on eight other lines of
 * the same file.
 *
 * WHAT THAT COST, measured 2026-09-11 on a real page, owner account:
 *   GET /api/ui-prefs            never fired -- the read side refuses a null key
 *   PUT /api/ui-prefs/savedFilters%3A   <- the key ENDS at the colon
 *   the tab appears in the bar, and is gone after F5
 * Two bugs, one hiding the other: the read refusal meant nobody ever read back
 * the degenerate key every keyless widget was sharing. Zero console errors at
 * any point. The feature looked like it worked, right up to the reload.
 *
 * A behaviour test would not have caught it either, unless it reloaded the page
 * -- which is why this one is deliberately textual: the mistake is a missing
 * fallback at a call site, it is invisible at runtime until state must SURVIVE,
 * and it is trivially greppable. Nine call sites, one rule.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

function walk(dir, out = []) {
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name);
    const st = fs.statSync(p);
    if (st.isDirectory()) { if (name !== 'node_modules') walk(p, out); }
    else if (/\.(js|jsx)$/.test(name)) out.push(p);
  }
  return out;
}

const callers = walk(SRC)
  .map((p) => ({ rel: path.relative(SRC, p).split(path.sep).join('/'), body: fs.readFileSync(p, 'utf8') }))
  .filter((f) => /useWidgetUserFilters\s*\(/.test(f.body) && !f.rel.startsWith('hooks/'));

ok('the hook has call sites to check (an empty sweep must not read as a pass)',
   callers.length >= 5, callers.length + ' caller(s)');

const bad = [];
for (const f of callers) {
  // Comments are stripped: several of these files EXPLAIN the fallback in prose,
  // and a check that reads its own explanation as a violation is the mistake in
  // miniature (four occurrences in this repo in two days).
  const code = f.body.split(NL).filter((l) => !l.trim().startsWith('//') && !l.trim().startsWith('*')).join(NL);
  const m = /widgetKey\s*:\s*([A-Za-z_$][\w$]*)/.exec(code);
  if (!m) { bad.push(`${f.rel}  -- no widgetKey passed at all`); continue; }
  const name = m[1];
  // Either the call site inlines the fallback, or it passes a local computed
  // from it. Both are in use and both are correct; naming ONE would fight code.
  const inlined = /widgetKey\s*:\s*actionWidgetId\s*\|\|\s*widgetId/.test(code);
  const viaLocal = new RegExp(`(const|let)\\s+${name}\\s*=\\s*actionWidgetId\\s*\\|\\|\\s*widgetId`).test(code);
  if (!inlined && !viaLocal) bad.push(`${f.rel}  -- widgetKey: ${name}  (no actionWidgetId fallback)`);
}
ok('every caller files viewer state under actionWidgetId || widgetId',
   bad.length === 0, bad.join(NL));

// The write side must refuse a missing key rather than write to a degenerate one.
const hook = fs.readFileSync(path.join(SRC, 'hooks/useSavedFilterSets.js'), 'utf8')
  .split(NL).filter((l) => !l.trim().startsWith('//') && !l.trim().startsWith('*')).join(NL);
ok('the write side refuses a missing widgetKey (the read side always did)',
   /const persist[\s\S]{0,400}?if \(!widgetKey\) return;/.test(hook),
   'persist would write to `savedFilters:` -- one key shared by every keyless widget');

console.log(`      coverage: ${callers.length} caller(s) of useWidgetUserFilters checked`);
console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
