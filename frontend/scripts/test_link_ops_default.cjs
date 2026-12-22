#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T1242 — the link/unlink flags mean the SAME thing everywhere.
//
// Guards two things a code review cannot see at a glance:
//   1. the reading itself: absent == ALLOWED, only an explicit false forbids;
//   2. that both widgets that render a link go through that ONE reader. Before
//      this ticket they each had their own expression and the two disagreed in
//      OPPOSITE directions (`config.allowLink !== false` on the field widget,
//      `!!typeConfig.allowLink` on the linked one), which is invisible in a diff
//      that touches only one of the files.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let fails = 0;
const check = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) { fails++; console.log(`FAIL ${name}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`); }
  else console.log(`ok   ${name}`);
};

// --- 1. the reader, pulled from the real source (no re-implementation here) ---
const mod = fs.readFileSync(path.join(SRC, 'utils', 'linkOps.js'), 'utf8');
const body = mod.replace(/^export default .*$/m, '').replace(/\bexport\s+/g, '');
const linkOpAllowed = new Function(`${body}; return linkOpAllowed;`)();

check('absent -> allowed',        linkOpAllowed({}, 'allowLink'), true);
check('undefined cfg -> allowed', linkOpAllowed(undefined, 'allowLink'), true);
check('true -> allowed',          linkOpAllowed({ allowLink: true }, 'allowLink'), true);
check('false -> FORBIDDEN',       linkOpAllowed({ allowLink: false }, 'allowLink'), false);
// the twin: a false on one key must not leak onto the other
check('unlink false, link absent', linkOpAllowed({ allowUnlink: false }, 'allowLink'), true);
check('unlink false reads false',  linkOpAllowed({ allowUnlink: false }, 'allowUnlink'), false);
// deliberately NOT truthiness: 0 / '' are not how "off" is stored
check('0 -> allowed (not falsy-tested)', linkOpAllowed({ allowLink: 0 }, 'allowLink'), true);

// --- 2. both call sites go through it, and neither re-invents the expression ---
for (const rel of ['widgets/recordWidgets/FieldWidget.jsx',
                   'widgets/recordWidgets/LinkedViewWidget.jsx']) {
  const src = fs.readFileSync(path.join(SRC, rel), 'utf8');
  check(`${rel} imports the shared reader`, /linkOpAllowed/.test(src), true);
  const homegrown = /!!\s*[A-Za-z_$][\w$.]*\.allow(Link|Unlink)\b/.test(src)
                 || /\.allow(Link|Unlink)\s*!==\s*false/.test(src);
  check(`${rel} has no home-grown reading`, homegrown, false);
}

console.log(fails ? `FAILED (${fails})` : 'test_link_ops_default: OK');
process.exit(fails ? 1 : 0);
