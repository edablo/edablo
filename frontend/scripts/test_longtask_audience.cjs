// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_longtask_audience.cjs -- T2194
// Guards the identity gate in observability/sentry.js: a `ui-longtask` report is SENT
// only for a signed-in person (or on a public form route), HELD before sign-in and
// released when AuthContext learns the user. A datacenter scanner booting /panel/ never
// signs in, so it must never send -- that is what kept GlitchTip #115 renewing after
// the real cause was fixed. Drives the REAL gate (longtaskAudience.js) with a fake transport.
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const ROOT = path.join(__dirname, '..');
const src = fs.readFileSync(path.join(ROOT, 'src/observability/sentry.js'), 'utf8');
const auth = fs.readFileSync(path.join(ROOT, 'src/context/AuthContext.jsx'), 'utf8');
const createAudienceGate = requireExport(path.join(ROOT, 'src/observability/longtaskAudience.js'), 'createAudienceGate');
let fails = 0;
const ok = (cond, msg) => { if (cond) console.log('ok  ', msg); else { fails++; console.error('FAIL', msg); } };

ok(/captureForPerson\("ui-longtask"/.test(src), 'ui-longtask goes through captureForPerson');
ok(!/Sentry\.captureMessage\("ui-longtask"/.test(src), 'no direct Sentry.captureMessage("ui-longtask") left');
ok(/setTelemetryUser\(!!user\)/.test(auth), 'AuthContext feeds setTelemetryUser from user state');

function load(pathname) {
  const sent = [];
  const gate = createAudienceGate((m, o) => sent.push([m, o]), () => /^\/panel\/f\/[^/]+\/?$/.test(pathname));
  return { api: { setTelemetryUser: gate.setUser, captureForPerson: gate.capture }, sent };
}

// 1. scanner: boots /panel/, never signs in -> nothing sent
{
  const { api, sent } = load('/panel/');
  api.captureForPerson('ui-longtask', { n: 1 });
  api.setTelemetryUser(false);
  ok(sent.length === 0, 'no user ever -> nothing sent');
}
// 2. person: stall on the login page, then signs in -> held report is released once
{
  const { api, sent } = load('/panel/login');
  api.captureForPerson('ui-longtask', { n: 1 });
  ok(sent.length === 0, 'before sign-in -> held');
  api.setTelemetryUser(true);
  ok(sent.length === 1 && sent[0][1].n === 1, 'sign-in releases the held report');
  api.setTelemetryUser(true);
  ok(sent.length === 1, 'released only once');
  api.captureForPerson('ui-longtask', { n: 2 });
  ok(sent.length === 2, 'signed in -> sent immediately');
}
// 3. public form visitor (no identity by design) -> sent immediately
{
  const { api, sent } = load('/panel/f/abc123');
  api.captureForPerson('ui-longtask', { n: 1 });
  ok(sent.length === 1, 'anonymous form route -> sent');
}

if (fails) { console.error(`${fails} failure(s)`); process.exit(1); }
console.log('test_longtask_audience: all ok');
