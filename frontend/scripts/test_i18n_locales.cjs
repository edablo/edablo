#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_i18n_locales.cjs — i18n locale integrity guard (T34). Plain node, no deps.
// Deliberately does NOT block the extraction sweep: a missing *translation* is fine,
// because react-i18next falls back to EN at runtime. It enforces only the things
// that are real bugs:
//   - every locale JSON parses
//   - the EN source carries every namespace, with no empty string values
//   - every other language ships the SAME namespace files as EN (no missing ns)
//   - Polish carries the full CLDR plural set (_one/_few/_many/_other) for every
//     plural key it defines — a half-defined plural would mis-render counts.
//     T1447: `_other` is the one that looks redundant beside Polish's one/few/many
//     and is not. It is what a FRACTIONAL count renders as ("1,5 rekordu"), so a
//     set covering every case that comes to mind still has a hole in it. Measured:
//     a new plural key shipped with one/few/many only, and this check named it.
// Exit non-zero on any failure.

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', 'src', 'i18n', 'locales');
const SOURCE = 'en';

let passed = 0, failed = 0;
const pass = () => { passed++; };
const fail = (msg) => { failed++; console.log('FAIL: ' + msg); };
const check = (cond, msg) => (cond ? pass() : fail(msg));

const isDir = (p) => fs.statSync(p).isDirectory();
const langs = fs.readdirSync(ROOT).filter(d => isDir(path.join(ROOT, d)));
check(langs.includes(SOURCE), `source language '${SOURCE}' present`);

const nsOf = (lng) => fs.readdirSync(path.join(ROOT, lng))
  .filter(f => f.endsWith('.json')).map(f => f.replace(/\.json$/, '')).sort();

const sourceNs = langs.includes(SOURCE) ? nsOf(SOURCE) : [];
check(sourceNs.length > 0, 'source has at least one namespace');

// parse everything
const tree = {};
for (const lng of langs) {
  tree[lng] = {};
  for (const ns of nsOf(lng)) {
    try { tree[lng][ns] = JSON.parse(fs.readFileSync(path.join(ROOT, lng, ns + '.json'), 'utf8')); pass(); }
    catch (e) { fail(`parse ${lng}/${ns}.json: ${e.message}`); tree[lng][ns] = {}; }
  }
}

const flat = (obj, prefix = '', out = {}) => {
  for (const k of Object.keys(obj)) {
    const v = obj[k], key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === 'object' && !Array.isArray(v)) flat(v, key, out);
    else out[key] = v;
  }
  return out;
};

// EN completeness + namespace parity
for (const ns of sourceNs) {
  const en = flat(tree[SOURCE][ns] || {});
  for (const k of Object.keys(en)) {
    check(typeof en[k] === 'string' && en[k].length > 0, `en/${ns}: '${k}' non-empty string`);
  }
  for (const lng of langs) {
    if (lng === SOURCE) continue;
    check(nsOf(lng).includes(ns), `${lng}: ships namespace '${ns}'`);
  }
}

// Polish CLDR plural completeness (for every plural key PL defines)
const PLURAL = /_(zero|one|two|few|many|other)$/;
for (const ns of (tree.pl ? Object.keys(tree.pl) : [])) {
  const pl = flat(tree.pl[ns] || {});
  const bases = new Set(Object.keys(pl).filter(k => PLURAL.test(k)).map(k => k.replace(PLURAL, '')));
  for (const b of bases) {
    check(pl[`${b}_one`]   != null, `pl/${ns}: plural '${b}' has _one`);
    check(pl[`${b}_few`]   != null, `pl/${ns}: plural '${b}' has _few`);
    check(pl[`${b}_many`]  != null, `pl/${ns}: plural '${b}' has _many`);
    check(pl[`${b}_other`] != null, `pl/${ns}: plural '${b}' has _other`);
  }
}

// T1592: A KEY USED IN CODE MUST EXIST IN EN.
//
// Everything above compares the locale files with EACH OTHER, which is the right
// question for a translation and answers nothing about the code. `t('a.b')` with
// no entry anywhere renders the literal string "a.b" on screen -- for the user,
// in the field label, with no console error and every other check green. It is
// the same family this repo keeps finding: a control that looks alive.
//
// Only STATIC keys are checked: `t('recordField.required')`. A key built from a
// variable or a template literal cannot be resolved from source, so it is counted
// and reported rather than guessed at -- a number, not a silence.
{
  const SRC = path.join(__dirname, '..', 'src');
  const en = {};
  for (const ns of nsOf(SOURCE)) Object.assign(en, flat(tree[SOURCE][ns] || {}));
  let statik = 0, dynamic = 0;
  const missing = [];
  (function walk(dir) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) { walk(p); continue; }
      if (!/\.jsx?$/.test(e.name)) continue;
      // COMMENTS OUT FIRST. My first draft reported `account.*` and `tabs.<id>`
      // as missing keys; both are PROSE -- a header explaining that the real keys
      // are built at render time. A guard that reads documentation as code
      // produces findings that cannot be fixed, which is how a guard gets ignored.
      const src = fs.readFileSync(p, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
      for (const m of src.matchAll(/\bt\(\s*(['"`])([^'"`$]*?)\1/g)) {
        if (m[1] === '`') { dynamic++; continue; }
        const key = m[2];
        if (!key.includes('.')) continue;      // not a namespaced key
        // A key ending in '.' is a PREFIX being concatenated with a variable
        // (`t('history.action.' + a.type)`) -- dynamic, and my first draft
        // reported five of them as missing. Not checkable from source.
        if (key.endsWith('.')) { dynamic++; continue; }
        statik++;
        // A COUNTED key resolves through its plural variants and never exists
        // under the bare name: `t('calendar.eventCount', {count})` is served by
        // `calendar.eventCount_one` / `_other`. Six more of my first draft's
        // "missing" keys were these. The gate above already checks the plural
        // sets are complete; here it is enough that one variant exists.
        const resolved = typeof en[key] === 'string' ||
          Object.keys(en).some(k => k.startsWith(key + '_'));
        if (!resolved) {
          // A key that points at a GROUP is its own bug and gets its own words:
          // i18next returns the KEY for it, so the screen shows "timeline.zoom"
          // and a `|| 'Zoom'` fallback beside it never fires, because the key is
          // a truthy string.
          const isGroup = Object.keys(en).some(k => k.startsWith(key + '.'));
          missing.push(path.relative(SRC, p) + ': ' + key +
            (isGroup ? '  (points at a GROUP, not a string -- t() returns the key itself)' : ''));
        }
      }
      dynamic += (src.match(/\bt\(\s*[A-Za-z_$][\w$]*/g) || []).length;
    }
  })(SRC);
  check(statik > 50, `the used-key scan has a subject (found ${statik} static key(s))`);
  console.log(`  i18n usage: ${statik} static key(s) checked, ${dynamic} computed key(s) not checkable from source`);
  if (missing.length) fail('keys used in code with no EN entry (they render as the raw key):\n      - ' + missing.join('\n      - '));
  else pass();
}

console.log(`RESULT: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
