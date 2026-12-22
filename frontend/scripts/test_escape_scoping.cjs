#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_escape_scoping.cjs
 * Regression guard for "Escape did two things at once" -- T925.
 * Run: node frontend/scripts/test_escape_scoping.cjs   (plain node, no framework)
 *
 * The class: hooks/useEscapeKey registers its handler on a DOCUMENT keydown
 * listener, so a field with its OWN Escape handler inside a component that also
 * calls useEscapeKey fires BOTH unless the field stops propagation. In the
 * record-layouts manager that meant typing a name for a new layout and pressing
 * Escape dropped the name AND closed the whole manager, while Cancel -- one
 * button away -- only dropped the name. Measured before the fix: the modal host
 * closed outright; the Raw Data host (same panel WITHOUT variant="modal", so
 * useEscapeKey inactive) behaved like Cancel, which is why the inconsistency
 * depended on where the manager was opened.
 *
 * Asserts, on files that both own an Escape-handling input and call
 * useEscapeKey: every `key === 'Escape'` branch calls stopPropagation. Scoped to
 * a named list rather than the whole tree -- a component with no document-level
 * Escape handler has nothing to stop, and flagging it would be noise.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// Files that call useEscapeKey AND handle Escape on an inner field.
const FILES = ['components/RecordLayoutsPanel.jsx'];

let pass = 0, fail = 0;
const check = (name, ok, detail) => {
  if (ok) { pass++; console.log('  ok   ' + name); }
  else { fail++; console.log('  FAIL ' + name + (detail ? '\n         ' + detail : '')); }
};

for (const rel of FILES) {
  const src = fs.readFileSync(path.join(SRC, rel), 'utf8');
  check(rel + ' still registers useEscapeKey', /useEscapeKey\s*\(/.test(src),
    'if this component no longer has a document-level Escape handler, drop it from FILES');

  // Every inline Escape branch in the file must neutralise the key for the
  // document listener above it.
  const branches = [...src.matchAll(/key\s*===\s*'Escape'\s*\)\s*\{?([^\n]*)/g)].map(m => m[1]);
  check(rel + ' has at least one inline Escape branch', branches.length > 0);
  branches.forEach((body, i) => {
    check(rel + ' Escape branch #' + (i + 1) + ' stops propagation',
      /stopPropagation\s*\(\s*\)/.test(body),
      'Escape would ALSO reach useEscapeKey on document and close the surface: ' + body.trim().slice(0, 80));
  });
}

console.log('\n' + (fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
