#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1957 -- the deep link survives the sign-in, and ?next= cannot be turned into
 * an open redirect.
 */
const fs = require('fs');
const path = require('path');
const { URLSearchParams } = require('url');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(SRC, 'state', 'loginReturn.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { safeNext, loginPathFor } = box;

// ── the links this exists for ───────────────────────────────────────────────
const rec = '/pg_c0ac91/r/874/255/rl_default';
ok('a record link is honoured', safeNext(rec) === rec, safeNext(rec));
ok('the browser form with the basename is reduced to the in-router path',
   safeNext('/panel' + rec) === rec, safeNext('/panel' + rec));
ok('a query string survives', safeNext('/x_page?tab=2&q=a') === '/x_page?tab=2&q=a', '');
ok('a public form (T851) is still honoured', safeNext('/f/abc_123-X') === '/f/abc_123-X', '');
ok('a workspace page is honoured (its own guard decides access)',
   safeNext('/workspace/users') === '/workspace/users', '');
ok('a hash is dropped, the path kept', safeNext('/x_page#frag') === '/x_page', safeNext('/x_page#frag'));

// ── nothing that leaves the origin ──────────────────────────────────────────
for (const bad of ['//evil.com', '//evil.com/panel', '/\\evil.com', '/\t/evil.com', '/ /evil.com',
                   'https://evil.com', 'http:/evil.com', 'javascript:alert(1)', 'evil.com',
                   '/panel//evil.com', ' /x_page', '/x\npage', '%2F%2Fevil.com']) {
  ok(`rejected: ${JSON.stringify(bad)}`, safeNext(bad) === null, String(safeNext(bad)));
}

// ── nothing worth coming back to ────────────────────────────────────────────
for (const p of ['/', '/panel', '/panel/', '/login', '/login?next=/x', '/panel/login', '/invite/tok']) {
  ok(`no return to ${JSON.stringify(p)}`, safeNext(p) === null, String(safeNext(p)));
}
for (const junk of [null, undefined, '', 42, {}, '/' + 'a'.repeat(3000)]) {
  ok(`junk (${typeof junk}${typeof junk === 'string' ? ' len ' + junk.length : ''}) is null`,
     safeNext(junk) === null, '');
}

// ── the /login path that carries it ─────────────────────────────────────────
ok('loginPathFor encodes the target',
   loginPathFor(rec) === '/login?next=' + encodeURIComponent(rec), loginPathFor(rec));
ok('loginPathFor round-trips through URLSearchParams',
   safeNext(new URLSearchParams(loginPathFor('/x?a=1&b=2').split('?')[1]).get('next')) === '/x?a=1&b=2', '');
ok('loginPathFor without a useful target is plain /login', loginPathFor('/') === '/login', loginPathFor('/'));
ok('no nesting when already on /login', loginPathFor('/login?next=/x') === '/login', '');

// ── the callers really use it ───────────────────────────────────────────────
{
  const app = fs.readFileSync(path.join(SRC, 'App.jsx'), 'utf8');
  ok('App.jsx has no bare <Navigate to="/login"> left', !app.includes('Navigate to="/login"'),
     'a guard that redirects without ?next drops the deep link again');
  const login = fs.readFileSync(path.join(SRC, 'pages', 'Login.jsx'), 'utf8');
  ok('Login.jsx goes through safeNext', /safeNext\(/.test(login), '');
  for (const f of ['api/client.js', 'api/baserow.js', 'api/linkOptionsIndex.js',
                   'components/FieldDisplay.jsx', 'components/AttachmentEditorInline.jsx']) {
    const s = fs.readFileSync(path.join(SRC, f), 'utf8');
    ok(`${f}: no hard-coded 401 redirect to /panel/login`,
       !/location\.href\s*=\s*['"]\/panel\/login['"]/.test(s), 'use loginHref()');
  }
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
