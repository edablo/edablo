#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_sentry_integrations.cjs
 * T1452: we decline the SDK's session integration, and we can still SEE it to decline.
 * Run: node frontend/scripts/test_sentry_integrations.cjs
 *
 * The point of running this against the REAL @sentry/browser rather than reading
 * our own source: a filter that matches nothing is indistinguishable from a filter
 * that works. If a future SDK renames or drops BrowserSession, our filter keeps
 * passing every source assertion while quietly protecting nothing -- and session
 * envelopes come back with an SDK upgrade that touched none of our files. So the
 * SDK's default list is asserted here as a FACT ABOUT THE DEPENDENCY, and the
 * upgrade that changes it has to come past this gate.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'observability', 'sentryIntegrations.js');
const INIT = path.join(__dirname, '..', 'src', 'observability', 'sentry.js');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// our module has no imports on purpose -- strip `export` and it runs as-is
const mod = new Function(
  fs.readFileSync(SRC, 'utf8').replace(/^export /gm, '') +
  '\nreturn { SESSION_INTEGRATION, withoutSessionTracking };')();

(async () => {
  const sdk = await import('@sentry/browser');

  // 1. the dependency still looks the way our filter assumes
  ok('the SDK exposes its default integration list',
    typeof sdk.getDefaultIntegrations === 'function', typeof sdk.getDefaultIntegrations);
  const defaults = sdk.getDefaultIntegrations({});
  ok('the SDK ships session tracking ON by default (the whole reason for this filter)',
    defaults.some(i => i.name === mod.SESSION_INTEGRATION),
    'names: ' + defaults.map(i => i.name).join(','));
  ok('the name we filter on is the name the integration actually carries',
    sdk.browserSessionIntegration().name === mod.SESSION_INTEGRATION,
    sdk.browserSessionIntegration().name);

  // 2. our filter, run for real against that list
  const kept = mod.withoutSessionTracking(defaults);
  ok('the session integration is gone after filtering',
    !kept.some(i => i.name === mod.SESSION_INTEGRATION),
    kept.map(i => i.name).join(','));
  ok('exactly one integration was dropped -- nothing else went with it',
    kept.length === defaults.length - 1, `${defaults.length} -> ${kept.length}`);
  ok('the integrations we DO rely on survived',
    ['Breadcrumbs', 'GlobalHandlers', 'LinkedErrors', 'Dedupe', 'InboundFilters']
      .every(n => kept.some(i => i.name === n)),
    kept.map(i => i.name).join(','));

  // 3. an SDK that hands us nothing must not throw during init
  ok('an empty default list is survivable', mod.withoutSessionTracking([]).length === 0);
  ok('a missing default list is survivable', mod.withoutSessionTracking(undefined).length === 0);

  // 4. init actually wires the filter in, and the retracted claim is gone
  const init = fs.readFileSync(INIT, 'utf8');
  ok('Sentry.init passes the filter as its integrations',
    /integrations:\s*withoutSessionTracking/.test(init), 'not wired into Sentry.init');
  ok('the comment no longer claims sessions are off for a reason that was never true',
    !/no session integration\s*\n?\s*\/\/\s*is enabled|Session tracking is off because/.test(init),
    'the retracted T1196 sentence is still there');

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
