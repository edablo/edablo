#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_mail_parts.cjs -- T2677: the body of a mail in HTML mode travels in
 * parts (author's HTML, values as text, values the author inserts as HTML) and is read back.
 * Run: node frontend/scripts/test_mail_parts.cjs   Exit 0 = pass.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const DIR = path.join(__dirname, '..', 'src', 'components', 'automations');
const S = loadModule(path.join(DIR, 'editorSerde.js'));
const P = loadModule(path.join(DIR, 'mailParts.js'));

let fail = 0, pass = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};

// A small evaluator of the runtime functions the bodies below use.
const run = (formula, row) => Function('get', 'concat', 'to_json', 'IF', 'upper', 'join',
  'return ' + formula.replace(/\bif\(/g, 'IF('))(
  k => row[k], (...a) => a.map(x => (x === null || x === undefined ? '' : String(x))).join(''), x => JSON.stringify(x),
  (c, a, b) => (c ? a : b), x => String(x).toUpperCase(), (l, s) => l.join(s));

const ROW = { name: 'Tom & "Co" <b>x</b>', n: 5, note: '<b>bold</b>', none: null, to: 'a@example.com' };
const send = (body, asHtml) => JSON.parse(run(S.composeMail("get('to')", "'Hi'", body, true, asHtml), ROW));

const B1 = "concat('<p>', get('name'), '</p>')";
eq('author HTML, value as text, author HTML', send(B1),
  { to_parts: [{ value: 'a@example.com' }], subject: 'Hi', parts: [{ html: '<p>' }, { text: ROW.name }, { html: '</p>' }], html: true });
eq('a value chosen as HTML', send(B1.replace('name', 'note'), ["get('note')"]).parts[1], { rich: '<b>bold</b>' });
eq('a number and an empty value are text', send("concat(get('n'), get('none'))").parts, [{ text: '5' }, { text: '' }]);
eq('a body that is one value', send("get('name')").parts, [{ text: ROW.name }]);
eq('a body without values', send("'<h1>Hello</h1>'").parts, [{ html: '<h1>Hello</h1>' }]);
eq('nested concat and both answers of if()',
  send("concat('<p>', concat('a', get('n')), if(get('n') = 5, concat('<i>', get('name'), '</i>'), '-'), '</p>')".replace(' = 5', ' == 5')).parts,
  [{ html: '<p>' }, { html: 'a' }, { text: '5' }, { html: '<i>' }, { text: ROW.name }, { html: '</i>' }, { html: '</p>' }]);
eq('a function over a value is one value', send("upper(get('note'))").parts, [{ text: '<B>BOLD</B>' }]);
// T2740: the language of the line under the mail
const KEY = [{ key: 'X-Automation-Key', value: { formula: "'k'" } }];
const saved = S.draftToService({ type: 'http_request', service: { type: 'http_request', url: 'u', headers: KEY } },
  { kind: 'edablomail', to: { text: 'a' }, subject: { text: 'b' }, body: { text: 'c' } });
eq('a saved mail step keeps its key first', saved.headers[0], KEY[0]);
const pl = S.withMailLang(KEY, 'pl-PL');
eq('the language is added as a header', [pl.length, pl[1].key, pl[1].value.formula], [2, 'Accept-Language', "'pl'"]);
eq('a language already there stays', S.withMailLang(pl, 'de'), pl);
eq('no language, or no headers: nothing changes', [S.withMailLang(KEY, undefined), S.withMailLang(undefined, 'pl') ?? null], [KEY, null]);
eq('plain text mode is stored as before', S.composeMail("'a'", "'b'", B1, false), S.composeEmailBody("'a'", "'b'", B1, false));

const BODIES = [B1, "get('name')", "'<h1>It\\'s, \"ready\"</h1>'", "''", "concat('a')",
  "concat('<p>', if(get('n') = 5, concat('<i>', get('name'), '</i>'), '-'), concat('x', get('note')), \"y, z\")",
  "concat(get('name'), join(get('l'), '\n'))"];
for (const b of BODIES) {
  for (const rich of [[], P.mailValues(b).slice(0, 1)]) {
    eq('read back: ' + b, S.parseMail(S.composeMail("get('to')", "concat('S ', get('n'))", b, true, rich)),
      { to: "get('to')", subject: "concat('S ', get('n'))", html: true, older: false, body: b, asHtml: rich });
  }
}
eq('the values, each once', P.mailValues("concat(get('a'), 'x', upper(get('b')), get('a'))"), ["get('a')", "upper(get('b'))"]);

// T2740: the To field in parts
const toOf = (to, html, row = ROW) => JSON.parse(run(S.composeMail(to, "'Hi'", "'x'", html, []), row));
for (const html of [false, true]) {
  eq('To: typed text and values apart, html ' + html, toOf("concat('a@example.org, ', get('to'), ',b@example.org')", html).to_parts,
    [{ typed: 'a@example.org, ' }, { value: 'a@example.com' }, { typed: ',b@example.org' }]);
  eq('To: several addresses in one value stay one value', toOf("get('to')", html, { to: 'a@example.org, b@example.org' }).to_parts, [{ value: 'a@example.org, b@example.org' }]);
  eq('To: an empty value', toOf("get('none')", html).to_parts, [{ value: '' }]);
  eq('To: typed only is saved as before', toOf("'a@example.org, b@example.org'", html).to, 'a@example.org, b@example.org');
  for (const to of ["get('to')", "concat('a@example.org, ', get('to'), ', ', get('name'))", "if(get('n') = 5, 'a@example.org,b@example.org', get('to'))", "join(get('l'), ', ')", "'a@example.org'", "''"]) {
    const m = S.parseMail(S.composeMail(to, "concat('S ', get('n'))", B1, html, []));
    eq('To read back: ' + to, [m?.to, m?.subject, m?.body, m?.html, m?.asHtml, m?.older], [to, "concat('S ', get('n'))", B1, html, [], false]);
  }
}
eq('a To saved earlier opens as it was, and only the next save changes it',
  [S.parseMail(S.composeEmailBody("get('to')", "'b'", "'c'", false)).to, S.composeMail("get('to')", "'b'", "'c'", false).includes('to_parts')], ["get('to')", true]);
eq('a To somebody edited by hand is not ours',
  S.parseMail(S.composeMail("get('to')", "'b'", "'c'", false).replace("to_json(concat(get", "to_json(upper(get")), null);

const older = S.composeEmailBody("'a'", "'b'", B1, true);
eq('a step saved earlier opens and is marked', S.parseMail(older), { to: "'a'", subject: "'b'", body: B1, html: true, asHtml: [], older: true });
eq('...not when it has no values', S.parseMail(S.composeEmailBody("'a'", "'b'", "'<p>x</p>'", true)).older, false);
const whole = S.composeMail("'a'", "'b'", B1, true);
eq('a body somebody edited by hand is not ours', [S.parseMail(whole.slice(0, -3)), S.parseMail(whole.replace('to_json(concat(get', 'to_json(upper(get')), S.parseMail('')], [null, null, null]);

const F = (formula) => ({ formula, version: '0.1', mode: 'simple' });
const node = { type: 'http_request', service: { type: 'http_request', url: F("'https://x/api/automations/email'"), headers: [{ key: 'k' }], body_content: F(S.composeMail("'a'", "'b'", B1, true, ["get('name')"])) } };
const draft = S.serviceToDraft(node);
eq('the card gets the choice', [draft.kind, draft.html, draft.asHtml, draft.olderHtml], ['edablomail', true, ["get('name')"], false]);
eq('open and save changes nothing', S.draftToService(node, draft).body_content, node.service.body_content);

console.log(pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
