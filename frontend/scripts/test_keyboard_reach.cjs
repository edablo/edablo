// SPDX-License-Identifier: AGPL-3.0-or-later
// test_keyboard_reach.cjs — T1469
//
// Half of the new widgets answered the keyboard and half did not. Timer's rows,
// AlertBoard, RouteMap's stop list and Tree have had Enter since they were
// written; Matrix cards and Scheduler blocks were plain <div>s with a pointer
// handler, so tabbing through the page skipped them entirely and the only way to
// a record was a click. That is not a missing feature, it is a widget disagreeing
// with its four peers -- and the user cannot tell which kind they are looking at.
//
// The wider shape, worth naming because it recurs: an interface that assumes ONE
// input device and says nothing about the rest. A control visible on hover but
// permanent under a finger (T1460) is the same mistake facing the other way.
//
// This sweeps the tree rather than asserting on two files. A gate that names the
// files it was written for passes on the day a third widget is added without a
// keyboard path -- the only day it would have mattered.
//
// Run: node frontend/scripts/test_keyboard_reach.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

function walk(d, out = []) {
  for (const n of fs.readdirSync(d)) {
    const p = path.join(d, n);
    if (fs.statSync(p).isDirectory()) { if (n !== 'node_modules') walk(p, out); }
    else if (n.endsWith('.jsx')) out.push(p);
  }
  return out;
}

// An opening tag ends at the `>` that is NOT inside {...}. A handler holds an
// arrow function, so `=>` contains a `>`: a plain non-greedy regex stops there
// and cuts the attribute list before the attributes this test came to read.
// (The first draft did exactly that and reported both fixed elements as broken.)
function openTag(s, at) {
  let depth = 0;
  for (let i = at; i < s.length && i < at + 4000; i++) {
    const c = s[i];
    if (c === '{') depth++;
    else if (c === '}') depth--;
    else if (c === '>' && depth === 0) return s.slice(at, i + 1);
  }
  return '';
}

// A record affordance is an element carrying a row-ish data marker AND a
// pointer/click handler: the thing a mouse can act on. Every one of them has to
// be reachable and operable without a mouse.
const MARKER = /data-[a-z-]*-(card|block|rule|row|stop)=/;
const files = walk(SRC);
ok(files.length > 100, `walked the source tree (${files.length} components)`);

const found = [];
for (const f of files) {
  const s = fs.readFileSync(f, 'utf8');
  for (const m of s.matchAll(/<([a-zA-Z][\w.]*)[\s\n]/g)) {
    const el = openTag(s, m.index);
    if (!el || !MARKER.test(el) || !/(onPointerDown|onClick)=/.test(el)) continue;
    const tag = m[1];
    // A real <button> answers Enter and Space by itself; anything else has to say
    // so out loud, and all three parts are needed: role without tabIndex is not
    // reachable, tabIndex without onKeyDown is a stop that answers nothing.
    const keyboard = tag === 'button'
      || (/role=(?:"button"|\{[^}]*'button')/.test(el) && /tabIndex/.test(el) && /onKeyDown/.test(el));
    found.push({ file: path.relative(SRC, f).split(path.sep).join('/'), tag, marker: (el.match(MARKER) || [])[0], keyboard });
  }
}
// The sweep has to actually find things -- an empty list would pass every
// assertion below while measuring nothing at all.
ok(found.length >= 3, `the sweep found record affordances to check (${found.length})`);
const mute = found.filter((h) => !h.keyboard);
ok(mute.length === 0,
   'every record affordance is operable without a mouse' +
   (mute.length ? ` — mouse-only: ${mute.map((h) => `${h.file} <${h.tag} ${h.marker}>`).join(', ')}` : ''));
// Named, so that a widget dropping out of the sweep is visible rather than quiet.
for (const want of ['widgets/Matrix/index.jsx', 'widgets/Scheduler/index.jsx']) {
  ok(found.some((h) => h.file === want), `${want} still exposes a record affordance the sweep can see`);
}

// ── Opening a record has ONE implementation per widget, so the pointer path and
// the keyboard path cannot drift apart.
for (const [f, fn] of [['widgets/Matrix/index.jsx', 'openCard'], ['widgets/Scheduler/index.jsx', 'openBlock']]) {
  const s = fs.readFileSync(path.join(SRC, f), 'utf8');
  ok(new RegExp(`const ${fn} = useCallback`).test(s), `${f}: one callback opens the record`);
  const direct = (s.match(/openRecord\(\{/g) || []).length;
  ok(direct === 1, `${f}: openRecord is called from that one place only (found ${direct})`);
  ok(new RegExp(`${fn}\\(`, 'g').test(s), `${f}: and the handlers go through it`);
}

// ── A live region must EXIST before the message lands in it. A region that
// appears together with its first toast is commonly not announced at all --
// which is the entire failure this fixes.
const toast = fs.readFileSync(path.join(SRC, 'components', 'Toast.jsx'), 'utf8');
ok(!/if \(!toasts\.length\) return null;/.test(toast), 'the toast container is rendered even when empty');
ok(/role="status"/.test(toast) && /aria-live="polite"/.test(toast), 'and it is a polite live region');

// ── A way past a sidebar of several dozen links.
const layout = fs.readFileSync(path.join(SRC, 'components', 'Layout.jsx'), 'utf8');
ok(/data-skip-link="1"/.test(layout), 'the layout carries a skip link');
ok(/href="#main-content"/.test(layout) && /<main id="main-content"/.test(layout), 'it points at a target that exists');
ok(/sr-only focus:not-sr-only/.test(layout), 'invisible until focused, so it costs a mouse user nothing');
// It has to come before the SIDEBAR, or it saves nobody any tabbing -- the links
// it exists to skip are mounted by <Sidebar>, not written in this file. Comparing
// against "the first focusable thing in Layout.jsx" was the first draft and it
// compared the skip link against ITSELF: the only <a> in the file is the skip link.
const skipEl = layout.lastIndexOf('<a ', layout.indexOf('data-skip-link'));
const sidebarAt = layout.indexOf('<Sidebar', layout.indexOf('  return ('));
ok(skipEl > 0 && sidebarAt > 0 && skipEl < sidebarAt,
   'and it comes before the sidebar it exists to skip past');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
