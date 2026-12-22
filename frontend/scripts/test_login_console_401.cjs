// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_login_console_401.cjs (T1783)
 *
 * Every sign-in used to leave exactly one `401 GET /api/auth/me` in the console,
 * before any click: the shell asks who the user is the moment it mounts, and on
 * the LOGIN page nobody is signed in yet. The 401 is correct; the line is written
 * by the browser for the RESPONSE, so no try/catch can take it back. The only fix
 * is not to make the request -- which is safe on /login exactly when this browser
 * has never had a session.
 *
 * Why it is worth a guard rather than a one-line fix left to memory: a permanent
 * harmless error trains everybody to read the console with indulgence, and the
 * bill arrives at the NEXT error. INSTRUKCJA's "runtime bug -> ask for F12 first"
 * and the smoke gate's clean-console check both stand on that console meaning
 * something.
 *
 * The dangerous direction is the OPPOSITE one, and most of the checks below aim
 * at it: skip the call where the answer matters and a signed-in person silently
 * becomes anonymous. So -- only /login, only when the memory is absent, and the
 * memory must survive a network failure ("I could not ask" is not "nobody").
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');
const code = (rel) => read(rel).split(NL).filter((l) => !l.trim().startsWith('//')).join(NL);

// utils/storage reads the `localStorage` GLOBAL inside a try/catch, so a stub
// here exercises the real read/write path instead of a mock of it.
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

const box = loadModule(path.join(SRC, 'state', 'sessionHint.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { isLoginRoute, hadSession, rememberSession, forgetSession } = box;

// ---- which route, and ONLY which route -------------------------------------
ok('the login page is recognised', isLoginRoute('/panel/login') === true, '');
ok('...with a trailing slash too', isLoginRoute('/panel/login/') === true, '');
ok('...and without the basename (a caller may already have stripped it)',
   isLoginRoute('/login') === true, '');
for (const p of ['/panel/', '/panel/loginx', '/panel/x_login', '/panel/workspace/users',
                 '/panel/f/abc', '/panel/invite/tok', '/panel/login/extra']) {
  ok(`"${p}" is NOT the login route, so the identity call still happens`,
     isLoginRoute(p) === false, 'skipping the call here turns a signed-in user anonymous');
}
for (const junk of [null, undefined, '', 42, {}]) {
  ok(`junk input (${JSON.stringify(junk)}) is not the login route`, isLoginRoute(junk) === false, '');
}

// ---- the memory ------------------------------------------------------------
ok('a browser that never signed in remembers nothing', hadSession() === false, [...store.keys()]);
rememberSession({ name: 'someone' });
ok('a logged-in answer is remembered', hadSession() === true, [...store.entries()]);
rememberSession(null);
ok('...and a 401 ERASES it, so an ended session stops being asked about',
   hadSession() === false, [...store.entries()]);
rememberSession({ name: 'someone' });
forgetSession();
ok('...and an explicit logout erases it too', hadSession() === false, [...store.entries()]);
ok('the memory is a boolean and nothing else -- no name, no token, no tenant',
   (() => { store.clear(); rememberSession({ name: 'ada', tenant_id: 'northwind', roles: ['owner'] });
            return [...store.values()].join('|') === '1'; })(), [...store.entries()]);

// ---- the wiring ------------------------------------------------------------
const ctx = code('context/AuthContext.jsx');
ok('AuthProvider consults the memory before calling getMe',
   /isLoginRoute\([^)]*\)\s*&&\s*!hadSession\(\)/.test(ctx), 'the mount effect does not check it');
ok('...and settles the user as NULL, never leaving the shell in "still checking"',
   /!hadSession\(\)\)\s*\{\s*setUser\(null\);\s*return;\s*\}/.test(ctx), 'user left undefined');
ok('...and logout forgets it', /forgetSession\(\)/.test(ctx), 'logout does not clear the memory');

const api = code('api/auth.js');
ok('the answer is recorded in getMe -- ONE place, so a fresh sign-in records it too',
   /rememberSession\(me\)/.test(api) && /rememberSession\(null\)/.test(api),
   'getMe does not write the memory');
// The login page calls getMe WITHOUT remounting AuthProvider, so recording at the
// provider instead would have missed every first sign-in on a browser.
ok('CONTROL: the login page really does take its user from getMe, not from a remount',
   /getMe\(\)/.test(code('pages/Login.jsx')), 'finishLogin no longer calls getMe');
const catchBlock = (api.match(/\}\s*catch\s*\{[\s\S]{0,120}?\}/) || [''])[0];
ok('a NETWORK failure does not erase the memory ("could not ask" is not "nobody")',
   !/rememberSession/.test(catchBlock), catchBlock);

// /login must stay OFF the T1651 list: that list means "the answer changes
// nothing here", and on /login it changes everything.
const anon = code('state/anonymousRoutes.js');
ok('/login is still NOT an anonymous route -- two different mechanisms, on purpose',
   !/'\/login'/.test(anon), anon.match(/ANONYMOUS_ROUTES\s*=\s*\[[^\]]*\]/)?.[0]);

console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
