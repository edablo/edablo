#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_table_sight.cjs (T2561) -- the client half of "who is told about a closed table":
 * which tables a widget shows (the mirror of backend/widget_tables.py), which roles miss
 * one, and the sentence that says who sees it. Plus the two places a rewrite would lose
 * without any error: a new table asks its owner, and the canvas draws the one sentence.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

(async () => {
  const src = read('utils/widgetTables.js');
  const { widgetTables, rolesWithoutTable, whoSees } = await import('data:text/javascript,' + encodeURIComponent(src));
  const eq = (name, a, b) => ok(name, JSON.stringify(a) === JSON.stringify(b), JSON.stringify(a));
  eq('a data widget, a chart', [widgetTables('data', { tableId: 7 }), widgetTables('chart', { tableId: '7' })], [['7'], ['7']]);
  eq('a tile over several tables', widgetTables('stat', { tableId: 1, multiAgg: { sources: { A: { tableId: 7 }, B: { tableId: 8 }, C: {} } } }), ['7', '8']);
  eq('alert rules once each, activity, list with details',
    [widgetTables('alerts', { rules: [{ tableId: 7 }, { tableId: 7 }] }), widgetTables('activity', { tableIds: [7] }),
      widgetTables('master_detail', { envelope: { shared: { tableId: 7 } } })], [['7'], ['7'], ['7']]);
  eq('no table yet, no config', [widgetTables('data', {}), widgetTables('text', undefined)], [[], []]);

  const pageRoles = ['role1', 'role2'];
  eq('an owner-only table on a page for two roles', rolesWithoutTable({ pageRoles, allowed: ['owner'] }), pageRoles);
  eq('a table open to one of them', rolesWithoutTable({ pageRoles, allowed: ['role1'] }), ['role2']);
  eq('a table for everyone', rolesWithoutTable({ pageRoles, allowed: undefined }), []);
  eq('a widget limited to a role that sees it', rolesWithoutTable({ pageRoles, allowed: ['role1'], perms: { visibleTo: ['role1'] } }), []);
  eq('a widget for the owner only', rolesWithoutTable({ pageRoles, allowed: ['owner'], perms: { ownerOnly: true } }), []);
  ok('the sentence', whoSees(['owner'], {}) === 'Only the owner sees this table.'
    && whoSees(['role1'], { role1: 'Office' }, 'it') === 'Only the owner and Office see it.');

  const ops = read('pages/rawData/useRawAdminOps.js');
  ok('New table and Duplicate both ask the owner', (ops.match(/afterTableCreated\(/g) || []).length === 2);
  ok('...and so does From file', /onTableCreated=\{[^\n]*afterTableCreated\(/.test(read('components/rawData/RawDataOverlays.jsx')));
  ok('the question starts on the owner', /useState\(created \? 'owner'/.test(read('components/rawData/TableAccessDialog.jsx')));
  ok('the canvas draws the sentence for a marked widget',
    /widget\.noTableAccess && !editMode \? <NoTableAccess \/>/.test(read('components/InterfaceCanvas.jsx')));
  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
