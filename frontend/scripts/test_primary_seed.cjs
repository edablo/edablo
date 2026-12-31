#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_primary_seed.cjs
 * T2077: utils/primarySeed.withPrimarySeed -- the link picker's "+ Add "<typed>""
 * puts the typed text into the new record's PRIMARY field, as the weakest seed.
 * Also pins the wiring: picker -> host -> modal carry `primarySeed`, and the
 * picker's empty state renders AddTypedRow behind the same allowAddLinked gate.
 * Run: node frontend/scripts/test_primary_seed.cjs
 */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

const SRC = path.join(__dirname, '..', 'src');
const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');

(async () => {
  const { withPrimarySeed } = await import(pathToFileURL(path.join(SRC, 'utils', 'primarySeed.js')).href);
  const schema = {
    field_1: { title: 'Nazwa skrócona', primary: true },
    field_2: { title: 'Język obsługi', primary: false },
  };

  let r = withPrimarySeed(null, 'Węże i złączki', schema);
  ok('typed text lands in the primary field', r && r['Nazwa skrócona'] === 'Węże i złączki', r);
  r = withPrimarySeed(null, '  DM TRADE  ', schema);
  ok('typed text is trimmed', r && r['Nazwa skrócona'] === 'DM TRADE', r);
  ok('no text -> initialValues returned unchanged (null)', withPrimarySeed(null, '   ', schema) === null);
  const iv = { 'Język obsługi': 'Polski' };
  ok('no text -> the SAME initialValues object', withPrimarySeed(iv, null, schema) === iv);
  r = withPrimarySeed({ 'Nazwa skrócona': 'from filter' }, 'typed', schema);
  ok('an explicit initialValue for the primary wins over the typed text',
     r['Nazwa skrócona'] === 'from filter', r);
  r = withPrimarySeed(iv, 'X', schema);
  ok('other initialValues are kept alongside the seed',
     r['Język obsługi'] === 'Polski' && r['Nazwa skrócona'] === 'X', r);
  ok('no primary in the schema -> unchanged',
     withPrimarySeed(iv, 'X', { field_2: { title: 'A', primary: false } }) === iv);
  ok('empty schema -> unchanged', withPrimarySeed(null, 'X', {}) === null);
  ok('non-string seed -> unchanged', withPrimarySeed(null, 42, schema) === null);

  const picker = read('components/LinkedRecordPicker.jsx');
  ok('picker sends primarySeed with the open-record-form event',
     /primarySeed:\s*typedSeed\(typed\)/.test(picker));
  ok('toolbar "+" opens WITHOUT a seed (no click event passed as text)',
     picker.includes('onClick={() => openNewForm()} title={t(\'controls.newRecord\')}'));
  ok('the row sits under the search box behind allowAddLinked + a target table, hidden while loading',
     picker.includes('<AddTypedRow show={allowAddLinked && !!linkTableId && !loading} text={search} '
                     + 'labels={[...results, ...currentLinks].map(o => o.label)} onAdd={openNewForm} /></div>'));
  ok('the empty state no longer carries the row (no duplicate)',
     !/<AddTypedRow show=\{canAdd/.test(picker));
  ok('an exact name on screen hides the row (case + whitespace blind)',
     picker.includes("const sameName = (s) => String(s ?? '').toLowerCase().replace(/\\s+/g, '');")
     && picker.includes('if (labels.some(l => sameName(l) === sameName(t))) return null;'));
  ok('the empty state: all linked only without a search, found but linked, nothing found, nothing there (T2747)',
     picker.includes("t('controls.allLinked')")
     && picker.includes("const allLinked = multi && linked > 0 && results > 0 && !String(search || '').trim();")
     && picker.includes("'controls.foundLinked' : 'controls.noResults') : t('controls.noOptions'))"));
  const host = read('components/RecordFormHost.jsx');
  ok('host carries primarySeed into the modal',
     host.includes("primarySeed: typeof d.primarySeed === 'string'") && host.includes('primarySeed={req.primarySeed}'));
  const modal = read('components/RecordFormModal.jsx');
  ok('modal seeds through withPrimarySeed in the inferred layer',
     modal.includes('withPrimarySeed(initialValues, primarySeed, schemaMap)'));
  ok('modal re-seeds when primarySeed changes (effect deps)',
     /authUser, primarySeed\]\);/.test(modal));

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
