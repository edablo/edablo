// SPDX-License-Identifier: AGPL-3.0-or-later
// observability/sentryIntegrations.js
// T1452: which of the SDK's DEFAULT integrations we decline, and why.
//
// Kept in its own module, with no imports, for one reason: a gate can then RUN
// it against the SDK's real default list instead of asserting on the shape of a
// callback inside Sentry.init. That matters more than usual here, because the
// failure mode is silent in BOTH directions -- a filter that matches nothing
// looks exactly like a filter that works.
//
// What it declines: browserSessionIntegration is ON by default from SDK v9
// (dropping the old `autoSessionTracking` option was not the same as turning it
// off -- see the comment it replaced in sentry.js). Its default `lifecycle` is
// "route", so it starts AND captures a session on every history change, on top
// of the initial one. That is why one page load put 3-5 'session' envelopes on
// the wire, not one: measured 5 on `/` (initial + 4 boot navigations) and 3 on a
// widget page, in each of 30 runs, with no error anywhere in the console.
//
// Why we do not want them: GlitchTip has no release health, so it rejects every
// session envelope at ingest -- and it runs on THIS SERVER, so each one costs a
// request from the browser and CPU from the machine already sitting in swap, to
// produce nothing at either end.
export const SESSION_INTEGRATION = "BrowserSession";

// For Sentry.init({ integrations }): the SDK hands us its defaults, we hand back
// the ones we keep. Written to survive an SDK that hands us nothing.
export function withoutSessionTracking(defaults) {
  return (defaults || []).filter(i => i && i.name !== SESSION_INTEGRATION);
}
