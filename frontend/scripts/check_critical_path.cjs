#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/check_critical_path.cjs — T1448
 *
 * The main chunk grew 2 784 kB -> 2 839 kB in ONE morning while widgets were being
 * added, so this is not a debt that sits still: it accrues at the speed of our own
 * work, and a number written into a ticket is stale by the next feature.
 *
 * What this refuses is not a size but a KIND: a module that only a designer, an
 * importer or a document reader ever needs must not be preloaded on the page a
 * READER opens. Sizes belong in the ticket; this asks whether the heavy thing is
 * on the critical path at all, which is the property that keeps being lost.
 *
 * Run after a build:  node frontend/scripts/check_critical_path.cjs [dist-dir]
 * Exit 0 = clean, 1 = something heavy came back, 2 = no build to look at.
 */
const fs = require('fs');
const path = require('path');

const dist = process.argv[2] || path.join(__dirname, '..', 'dist');
const indexHtml = path.join(dist, 'index.html');
if (!fs.existsSync(indexHtml)) {
  console.log('check_critical_path: no build at ' + dist + ' -- nothing checked (run vite build first)');
  process.exit(2);          // "could not answer" is not "passed" (T1575)
}

// Markers, not file names: chunk names come from whichever module the bundler
// happened to name the group after, so they say nothing about the contents. The
// audit chased `FieldDisplay-*` for pdfjs; by the time it was fixed the same bytes
// were in `FormulaEditor-*`.
const FORBIDDEN = [
  // The marker has to belong to the LIBRARY, not to the words around it. `XLSX`
  // was the first draft and it fired on `Excel (XLSX)` and `Import (CSV / XLSX /
  // XLS)` -- UI labels in a chunk that carries none of the library. A gate that
  // reports a module which is not there teaches the next reader to skip its output.
  { marker: 'GlobalWorkerOptions', what: 'the PDF reader (pdfjs-dist)', opens: 'when a PDF attachment is opened' },
  { marker: 'aoa_to_sheet',        what: 'the spreadsheet library',     opens: 'when the import dialog is opened' },
  { marker: 'data-scheduler',     what: "the scheduler widget's body",  opens: 'when a page holds a scheduler' },
  { marker: 'data-matrix-card',   what: "the matrix widget's body",     opens: 'when a page holds a matrix' },
  { marker: 'Scan with camera',   what: "the scanner widget's body",    opens: 'when a page holds a scanner' },
  // T1591: the designer/admin surface -- widget config panel, widget picker,
  // record-layout designer and the nine Workspace routes. A reader never opens
  // any of it, and it was 1.2 MB of the 877 kB gz that index.html preloaded.
  //
  // WHY THIS STRING AND NOT AN IDENTIFIER: the build minifies names, so
  // `DISPLAY_CFG_BY_VIEW`, `NAV_VIEW_ITEMS` and `guardPanel` are all absent from
  // every chunk -- a marker on any of them would be permanently, silently green.
  // Measured before choosing: `This view:` (the panel's own scope heading,
  // WidgetConfigPanel.jsx) appears in three async chunks and zero preloaded ones,
  // while `Delete view` also lands in a preloaded locale file, which would make
  // the gate cry wolf on a translation.
  { marker: 'This view:',         what: 'the widget config panel (the Designer)', opens: 'when a designer opens a widget\'s settings' },
];

const html = fs.readFileSync(indexHtml, 'utf8');
const preloaded = [...new Set((html.match(/assets\/[A-Za-z0-9_-]+\.js/g) || []))];
if (preloaded.length < 3) {
  console.log('check_critical_path: index.html lists ' + preloaded.length + ' script(s) -- that is not a real build, refusing to call it clean');
  process.exit(2);
}

let bytes = 0;
let iconFiles = 0;   // T2525: preloaded files that hold ONE lucide icon and nothing else
const MAX_ICON_FILES = 10;
const found = [];
for (const rel of preloaded) {
  const p = path.join(dist, rel);
  if (!fs.existsSync(p)) continue;
  const src = fs.readFileSync(p, 'utf8');
  bytes += fs.statSync(p).size;
  if (src.length < 2048 && /\[\[\s*[`"'](path|circle|rect|line|polyline|polygon|ellipse)[`"']/.test(src)) iconFiles++;
  for (const f of FORBIDDEN) if (src.includes(f.marker)) found.push({ ...f, file: rel });
}

console.log('check_critical_path: ' + preloaded.length + ' preloaded script(s), ' + Math.round(bytes / 1024) + ' kB raw, ' + iconFiles + ' single-icon file(s)');
if (iconFiles > MAX_ICON_FILES) {
  console.log('check_critical_path: ' + iconFiles + ' single-icon files at startup (limit ' + MAX_ICON_FILES
    + ') -- the `icons-shared` group in vite.config.js stopped collecting them (T2525)');
  process.exit(1);
}
if (!found.length) {
  console.log('check_critical_path: OK (nothing a reader never opens is preloaded)');
  process.exit(0);
}
for (const f of found) {
  console.log('  ' + f.file + ' carries ' + f.what);
  console.log('      it is needed ' + f.opens + ' -- so it belongs in its own chunk, behind lazyWithReload.');
}
console.log('check_critical_path: ' + found.length + ' heavy module(s) back on the critical path');
process.exit(1);
