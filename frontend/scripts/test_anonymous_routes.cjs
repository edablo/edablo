#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1651 -- which routes skip the identity call, and the guard that the list does
 * not drift away from the route table it claims to mirror.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(SRC, 'state', 'anonymousRoutes.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { isAnonymousRoute, ANONYMOUS_ROUTES } = box;

ok('it returns a real boolean, not a proxy that agrees with everything',
   typeof isAnonymousRoute('/panel/f/abc') === 'boolean', typeof isAnonymousRoute('/panel/f/abc'));

// ── the route this exists for ───────────────────────────────────────────────
ok('the public form link is anonymous', isAnonymousRoute('/panel/f/abc123') === true, '');
ok('with a trailing slash too', isAnonymousRoute('/panel/f/abc123/') === true, '');
ok('and without the basename (defensive -- a caller may strip it)',
   isAnonymousRoute('/f/abc123') === true, '');

// ── everything else must still ASK ──────────────────────────────────────────
// This half matters more than the half above: a route wrongly listed here stops
// asking who the user is, and a logged-in person silently becomes anonymous.
for (const p of ['/panel/', '/panel/login', '/panel/invite/tok', '/panel/workspace/databases',
                 '/panel/x_somepage', '/panel/f', '/panel/f/a/b', '/panel/fx/abc']) {
  ok(`"${p}" still asks for an identity`, isAnonymousRoute(p) === false,
     'a route that skips the check hands the shell a null user');
}
ok('/login is deliberately NOT anonymous', isAnonymousRoute('/panel/login') === false,
   'it renders without a user but NEEDS the answer -- it redirects away when a session exists');

// ── junk in, false out ──────────────────────────────────────────────────────
for (const junk of [null, undefined, '', 42, {}]) {
  ok(`junk input (${JSON.stringify(junk)}) is not anonymous`, isAnonymousRoute(junk) === false, '');
}

// ── the list must mirror App.jsx, or say so ─────────────────────────────────
{
  const app = fs.readFileSync(path.join(SRC, 'App.jsx'), 'utf8');
  for (const pattern of ANONYMOUS_ROUTES) {
    ok(`App.jsx really declares a route "${pattern}"`,
       app.includes(`path="${pattern}"`),
       'this list claims to mirror the route table; a pattern that is not there mirrors nothing');
  }
  // The reverse direction cannot be automated -- only a human knows whether a NEW
  // route needs an identity. What can be checked is that the one route we know is
  // public has not quietly moved or been renamed.
  ok('the public form route still exists under the name this list uses',
     /path="\/f\/:token"/.test(app),
     'if it was renamed, isAnonymousRoute stops matching and the 401 comes back silently');
}

// ── AuthContext must actually USE it ────────────────────────────────────────
// The predicate being right is worth nothing if nobody calls it. This is a
// source-shape assertion and therefore a proxy, said plainly.
{
  const ctx = fs.readFileSync(path.join(SRC, 'context', 'AuthContext.jsx'), 'utf8');
  ok('AuthContext consults it before calling getMe',
     ctx.indexOf('isAnonymousRoute') < ctx.indexOf('getMe()'),
     'the check must come BEFORE the call it is meant to avoid');
  ok('and it settles the user as null, never leaving it undefined',
     /isAnonymousRoute\(window\.location\.pathname\)\)\s*\{\s*setUser\(null\)/.test(ctx),
     'undefined means "still checking" -- the shell would wait forever');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
