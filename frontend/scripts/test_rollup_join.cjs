#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T709: the "Join text" rollup in the field editor -- which fields can be joined or
 * sorted by, what a direction is called, and that settings survive save and reopen. */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const os = require('os');
const R = require('./gate_report.cjs').makeReport();
const SRC = path.join(__dirname, '..', 'src');

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 't709-'));
  const icons = fs.readFileSync(path.join(SRC, 'utils/fieldTypeIcon.js'), 'utf8');
  const map = icons.match(/ {2}textfield: 'SingleLineText'[\s\S]*?\n\s*\}/);
  R.ok('the model -> type map is found in fieldTypeIcon.js', !!map);
  fs.writeFileSync(path.join(dir, 'icon.mjs'), `const M = {${map[0]};\nexport const modelTypeToUidt = t => M[t];`);
  fs.copyFileSync(path.join(SRC, 'utils/sortDirLabels.js'), path.join(dir, 'labels.mjs'));
  fs.writeFileSync(path.join(dir, 'join.mjs'), fs.readFileSync(path.join(SRC, 'components/fieldEditor/rollupJoin.js'), 'utf8')
    .replace("'../../utils/fieldTypeIcon'", "'./icon.mjs'").replace("'../../utils/sortDirLabels'", "'./labels.mjs'"));
  const J = await import(pathToFileURL(path.join(dir, 'join.mjs')));
  fs.rmSync(dir, { recursive: true });

  const can = (type, result_type = null, result_is_array = false) => J.canJoin({ type, result_type, result_is_array });
  for (const t of ['textfield', 'numberfield', 'datefield', 'singleselectfield', 'booleanfield', 'countfield']) R.ok(`${t} can be used`, can(t));
  for (const t of ['multipleselectfield', 'linkrowfield', 'filefield', 'multiplecollaboratorsfield', 'passwordfield']) R.ok(`${t} cannot`, !can(t));
  R.ok('a formula with one value can', can('formulafield', 'date'));
  R.ok('a formula with a list cannot', !can('formulafield', 'text', true));
  R.ok('a lookup cannot, whatever it holds', !can('lookupfield', 'text', true) && !can('lookupfield', 'text'));

  R.ok('a date reads as a date', J.keyDirLabel({ type: 'datefield' }, 'desc') === 'latest→earliest', J.keyDirLabel({ type: 'datefield' }, 'desc'));
  R.ok('a number formula reads as a number', J.keyDirLabel({ type: 'formulafield', result_type: 'number' }, 'asc') === '1→9');
  R.ok('a single select is sorted by label', J.keyDirLabel({ type: 'singleselectfield' }, 'asc') === 'A→Z');
  R.ok('a field that is gone has a label too', J.keyDirLabel(undefined, 'asc') === 'A→Z');

  const entry = { separator: '\n', sort: [{ fieldId: 'field_3', dir: 'desc', hidden: true }, { fieldId: 'field_4', dir: 'asc' }] };
  const back = J.joinForEntry('rollup', 'join', J.joinFromEntry(entry));
  R.ok('reopen and save keeps separator and order', JSON.stringify(back)
    === JSON.stringify({ separator: '\n', sort: [{ fieldId: 'field_3', dir: 'desc' }, { fieldId: 'field_4', dir: 'asc' }] }), JSON.stringify(back));
  R.ok('an empty separator stays empty', J.joinFromEntry({ separator: '' }).separator === '');
  R.ok('another aggregation sends neither', JSON.stringify(J.joinForEntry('rollup', 'sum', J.JOIN_DEFAULT)) === '{}'
    && JSON.stringify(J.joinForEntry('count', 'join', J.JOIN_DEFAULT)) === '{}');

  const py = fs.readFileSync(path.join(__dirname, '..', '..', 'backend/rollup_join.py'), 'utf8');
  R.ok('the limits are those of the server', py.includes(`MAX_SORT_FIELDS = ${J.MAX_SORT}\n`) && py.includes(`MAX_SEPARATOR = ${J.MAX_SEPARATOR}\n`));
  process.exit(R.fail ? 1 : 0);
})();
