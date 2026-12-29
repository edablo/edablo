// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/offered_actions.cjs (T2706)
 *
 * What does the PAGE offer? stdin: [{kind, cfg, buttons, roles}], stdout: [[action, ...]].
 * The answer comes from the real client functions (role gates, add settings, buttons), so
 * check_offered_actions.py compares the server with the page and not with a copy of itself.
 * Only the last step is written here: which renderer shows which switch, with its default.
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const U = path.join(__dirname, '..', 'src', 'utils');
const gates = requireExport(path.join(U, 'roles.js'), 'applyOpRoleGates');
const canPress = requireExport(path.join(U, 'roles.js'), 'canPressButton');
const addActions = requireExport(path.join(U, 'addActions.js'), 'resolveAddActions');

const ROWS = { table: 'acdi', list: 'acd', calendar: 'acd', timeline: 'a' };   // add, copy, delete, import

function offered({ kind, cfg, buttons, roles }) {
  const user = { roles };
  const c = gates(cfg || {}, user);
  const out = [];
  const does = ROWS[kind] || '';
  if (does.includes('a')) {
    const a = addActions(c);
    if (a.addRow || a.createRecord) out.push('add');
  }
  if (does.includes('c') && c.allowCopy) out.push('copy');
  if (does.includes('d') && c.allowDelete) out.push('delete');
  if (does.includes('i') && c.allowExcelImport) out.push('import');
  if (kind === 'wizard') out.push('add');
  if (kind === 'timer') out.push('add', 'delete');
  if (kind === 'scanner' && c.allowAppend !== false) out.push('add');
  if (kind === 'scheduler' && c.allowDragEdit !== false && c.startFieldId) out.push('import');   // Copy week
  (buttons || []).forEach((b, i) => { if (b && b.visibility !== 'hidden' && b.hidden !== true && canPress(b, user)) out.push('button' + i); });
  return out;
}

let text = '';
process.stdin.on('data', (d) => { text += d; });
process.stdin.on('end', () => { process.stdout.write(JSON.stringify(JSON.parse(text).map(offered))); });
