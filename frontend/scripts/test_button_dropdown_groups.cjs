#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_button_dropdown_groups.cjs -- T2057.
 *
 * The overflow dropdown of action buttons carries named groups (a heading, an
 * optional icon) and a label on its trigger. Guarded:
 *   S1 - the REAL utils/buttonVisibility.dropdownRows: no group == flat menu,
 *        a heading per run, separators, ungrouped runs without an empty heading;
 *   S2 - a grouped button is always a dropdown button unless hidden
 *        (getButtonVis); the REAL utils/buttonGroups designer model: rows from
 *        buttons + stored groups, membership by position, drag in / out / group
 *        as a block, rename in one place (duplicates refused), remove keeps the
 *        buttons, group icons reach the menu headings;
 *   wiring - ButtonDropdown, RecordButtonStrip, the three record strips, the
 *        record designer inspectors and ButtonsTab.
 * Run: node frontend/scripts/test_button_dropdown_groups.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 300))); };

const { dropdownRows, getButtonVis, splitByVisibility } = loadModule(path.join(SRC, 'utils/buttonVisibility.js'));
const G = loadModule(path.join(SRC, 'utils/buttonGroups.js'));
for (const f of ['deriveGroups', 'groupIconMap', 'toRows', 'fromRows', 'moveRow', 'renameGroup', 'setGroupIcon', 'removeGroup', 'newGroupName']) {
  if (typeof G[f] !== 'function') throw new Error('utils/buttonGroups.js no longer exports ' + f);
}

const shape = rows => rows.map(r => r.kind === 'item' ? r.button.buttonId : r.kind === 'sep' ? '|' : '#' + r.text + (r.icon ? '@' + r.icon : '')).join(' ');

console.log('== S1: menu rows ==');
const flat = [{ buttonId: 'a' }, { buttonId: 'b' }];
ok('no groups: flat, no heading, no separator', shape(dropdownRows(flat)) === 'a b', shape(dropdownRows(flat)));
const two = [
  { buttonId: 't1', group: 'Due date' }, { buttonId: 't2', group: 'Due date' },
  { buttonId: 'p1', group: 'Postpone to' }, { buttonId: 'p2', group: 'Postpone to' },
];
ok('two groups: heading, items, separator, heading, items', shape(dropdownRows(two)) === '#Due date t1 t2 | #Postpone to p1 p2', shape(dropdownRows(two)));
ok('ungrouped tail: separated, no empty heading', shape(dropdownRows([two[0], { buttonId: 'x' }])) === '#Due date t1 | x', shape(dropdownRows([two[0], { buttonId: 'x' }])));
ok('whitespace-only group counts as none', shape(dropdownRows([{ buttonId: 'a', group: '  ' }, { buttonId: 'b' }])) === 'a b');
ok('garbage list does not throw', dropdownRows(null).length === 0 && dropdownRows([null, 1, { buttonId: 'a' }]).length === 1);
const icons = G.groupIconMap([{ name: 'Due date', icon: 'CalendarCheck' }, 'Postpone to']);
ok('group icon beside its heading', shape(dropdownRows(two, icons)) === '#Due date@CalendarCheck t1 t2 | #Postpone to p1 p2', shape(dropdownRows(two, icons)));

console.log('\n== S2: a grouped button is a dropdown button ==');
ok('grouped + stored visible -> dropdown', getButtonVis({ group: 'G', visibility: 'visible' }) === 'dropdown');
ok('grouped + legacy no visibility -> dropdown', getButtonVis({ group: 'G' }) === 'dropdown');
ok('grouped + hidden stays hidden', getButtonVis({ group: 'G', visibility: 'hidden' }) === 'hidden' && getButtonVis({ group: 'G', hidden: true }) === 'hidden');
ok('ungrouped unchanged', getButtonVis({ visibility: 'visible' }) === 'visible' && getButtonVis({ visibility: 'dropdown' }) === 'dropdown');
const sp = splitByVisibility([{ buttonId: 'v', visibility: 'visible' }, { buttonId: 'g', group: 'G', visibility: 'visible' }]);
ok('split puts the grouped button behind the chevron', sp.direct.map(b => b.buttonId).join() === 'v' && sp.grouped.map(b => b.buttonId).join() === 'g');

console.log('\n== S2: designer model ==');
const btn = (id, extra) => ({ buttonId: id, visibility: 'visible', ...extra });
const live = [btn('del', { visibility: 'visible' }),
  btn('d1', { visibility: 'dropdown', group: 'Ustaw termin' }), btn('d2', { visibility: 'dropdown', group: 'Ustaw termin' }),
  btn('o1', { visibility: 'dropdown', group: 'Odłóż do' })];
const rshape = rows => rows.map(r => r.kind === 'group' ? '[' + r.name + (r.icon ? '@' + r.icon : '') + ']' : r.id).join(' ');
let rows = G.toRows(live, undefined);
ok('old config (no buttonGroups): groups from the buttons, first-seen order', rshape(rows) === 'del [Ustaw termin] d1 d2 [Odłóż do] o1', rshape(rows));
rows = G.toRows(live, [{ name: 'Odłóż do', icon: 'CalendarClock' }, { name: 'Empty' }]);
ok('stored order + icon + empty group kept, unknown names appended', rshape(rows) === 'del [Odłóż do@CalendarClock] o1 [Empty] [Ustaw termin] d1 d2', rshape(rows));
let out = G.fromRows(rows);
ok('round trip keeps every button', out.buttons.map(b => b.buttonId).join() === 'del,o1,d1,d2', out.buttons.map(b => b.buttonId).join());
ok('round trip stores group order + icon', JSON.stringify(out.buttonGroups) === JSON.stringify([{ name: 'Odłóż do', icon: 'CalendarClock' }, { name: 'Empty' }, { name: 'Ustaw termin' }]), JSON.stringify(out.buttonGroups));

rows = G.toRows(live, undefined);
let moved = G.moveRow(rows, 'del', 'o1');   // drag the visible button down into "Odłóż do"
out = G.fromRows(moved);
const del = out.buttons.find(b => b.buttonId === 'del');
ok('drag INTO a group: joins it', del.group === 'Odłóż do', JSON.stringify(del));
ok('drag INTO a group: becomes a dropdown button', del.visibility === 'dropdown' && getButtonVis(del) === 'dropdown');
moved = G.moveRow(G.toRows(out.buttons, out.buttonGroups), 'd1', G.toRows(out.buttons, out.buttonGroups)[0].id);
out = G.fromRows(moved);
const d1 = out.buttons.find(b => b.buttonId === 'd1');
ok('drag OUT above every group: ungrouped and back on the bar', !('group' in d1) && d1.visibility === 'visible', JSON.stringify(d1));
const hid = G.fromRows(G.moveRow(G.toRows([btn('x'), btn('h', { visibility: 'hidden', group: 'G' })], undefined), 'h', 'x'));
ok('a hidden button stays hidden when it leaves a group', hid.buttons.find(b => b.buttonId === 'h').visibility === 'hidden');

rows = G.toRows(live, undefined);
const blk = G.moveRow(rows, 'grp::Odłóż do', 'grp::Ustaw termin');
ok('a group drags as a block with its buttons', rshape(blk) === 'del [Odłóż do] o1 [Ustaw termin] d1 d2', rshape(blk));
const blk2 = G.moveRow(rows, 'grp::Odłóż do', 'del');
ok('a group dropped on an ungrouped button stays below the ungrouped buttons', rshape(blk2) === 'del [Odłóż do] o1 [Ustaw termin] d1 d2', rshape(blk2));

const ren = G.renameGroup(rows, 'Ustaw termin', 'Ustaw termin realizacji');
ok('rename: header and every button of the group in one step',
  ren && rshape(ren) === 'del [Ustaw termin realizacji] d1 d2 [Odłóż do] o1'
  && G.fromRows(ren).buttons.filter(b => b.group === 'Ustaw termin realizacji').length === 2, ren && rshape(ren));
ok('rename to an existing group name: refused', G.renameGroup(rows, 'Ustaw termin', 'Odłóż do') === null);
ok('rename to empty: refused', G.renameGroup(rows, 'Ustaw termin', '   ') === null);
ok('set icon', rshape(G.setGroupIcon(rows, 'Odłóż do', 'CalendarClock')).includes('[Odłóż do@CalendarClock]'));

const rem = G.removeGroup(rows, 'Ustaw termin');
out = G.fromRows(rem);
ok('remove group: its buttons stay, ungrouped above the other groups', rshape(rem) === 'del d1 d2 [Odłóż do] o1', rshape(rem));
ok('remove group: freed buttons are back on the bar', out.buttons.filter(b => ['d1', 'd2'].includes(b.buttonId)).every(b => !b.group && b.visibility === 'visible'));
ok('new group name is free', G.newGroupName(G.toRows([], ['Group', 'Group 2'])) === 'Group 3' && G.newGroupName([]) === 'Group');

console.log('\n== S3: the bar (several dropdowns, free order) ==');
const B = loadModule(path.join(SRC, 'utils/buttonBar.js'));
for (const f of ['normalizeBar', 'barItems', 'placeButton', 'setDropdownContent', 'patchDropdown', 'addDropdown', 'removeDropdown', 'moveOnBar', 'serializeBar']) {
  if (typeof B[f] !== 'function') throw new Error('utils/buttonBar.js no longer exports ' + f);
}
const ishape = items => items.map(i => i.kind === 'btn' ? i.button.buttonId : '[' + (i.label || '') + (i.icon ? '@' + i.icon : '') + ':' + i.buttons.map(b => b.buttonId).join(',') + ']').join(' ');
// What the four northwind cards hold today (S1/S2 config): one dropdown, no ids.
const s2owner = { dropdownLabel: 'Termin / odłóż', buttonGroups: [{ name: 'Ustaw termin', icon: 'CalendarCheck' }, { name: 'Odłóż do', icon: 'CalendarClock' }] };
let norm = B.normalizeBar(live, s2owner);
ok('S2 config: one implicit dropdown with its label, after the bar buttons', ishape(B.barItems(norm)) === 'del [Termin / odłóż:d1,d2,o1]', ishape(B.barItems(norm)));
ok('S2 config: the group icons carry over', JSON.stringify(norm.dropdowns[0].groups) === JSON.stringify(s2owner.buttonGroups), JSON.stringify(norm.dropdowns[0].groups));
ok('a plain bar is unchanged', ishape(B.barItems(B.normalizeBar([btn('a'), btn('b')], null))) === 'a b');

let out3 = B.serializeBar(norm);
ok('serialize: explicit dropdown + order, S1/S2 owner keys retired',
  out3.dropdowns.length === 1 && out3.barOrder.join() === 'b:del,d:dd_main'
  && out3.dropdownLabel === undefined && out3.buttonGroups === undefined
  && out3.buttons.filter(b => b.dropdown === 'dd_main').length === 3, JSON.stringify(out3).slice(0, 300));
const again = B.normalizeBar(out3.buttons, out3);
ok('serialize -> normalize round trip paints the same bar', ishape(B.barItems(again)) === ishape(B.barItems(norm)), ishape(B.barItems(again)));

norm = B.moveOnBar(norm, 'b:del', 'd:dd_main');
ok('the delete button can stand AFTER the dropdown', ishape(B.barItems(norm)) === '[Termin / odłóż:d1,d2,o1] del', ishape(B.barItems(norm)));
norm = B.addDropdown(norm, 'Raporty');
norm = B.patchDropdown(norm, 'dd_1', { icon: 'FileText' });
norm = B.placeButton(norm, 'del', 'dd_1');
ok('a second dropdown with its own label + icon; a bar button moved into it', ishape(B.barItems(norm)) === '[Termin / odłóż:d1,d2,o1] [Raporty@FileText:del]', ishape(B.barItems(norm)));
const moved3 = norm.buttons.find(b => b.buttonId === 'del');
ok('moved into a dropdown: dropdown id set, visibility dropdown', moved3.dropdown === 'dd_1' && getButtonVis(moved3) === 'dropdown');
norm = B.placeButton(norm, 'd1', null);
const back = norm.buttons.find(b => b.buttonId === 'd1');
ok('moved to the bar: no dropdown, no group, visible, appended at the end', !back.dropdown && !back.group && back.visibility === 'visible'
  && norm.barOrder[norm.barOrder.length - 1] === 'b:d1', JSON.stringify(back));
const rd = B.removeDropdown(norm, 'dd_main');
ok('remove a dropdown: its buttons land on the bar where it stood', ishape(B.barItems(rd)) === 'd2 o1 [Raporty@FileText:del] d1', ishape(B.barItems(rd)));
ok('remove a dropdown: freed buttons are plain bar buttons', rd.buttons.filter(b => ['d2', 'o1'].includes(b.buttonId)).every(b => !b.dropdown && !b.group && b.visibility === 'visible'));
const empty = B.addDropdown(B.normalizeBar([btn('a')], null));
ok('an empty dropdown is kept in the layout but not painted', empty.barOrder.join() === 'b:a,d:dd_1' && ishape(B.barItems(empty)) === 'a');
const hid3 = B.normalizeBar([btn('a'), btn('h', { dropdown: 'dd_x', visibility: 'hidden' })], { dropdowns: [{ id: 'dd_x', label: 'X' }] });
ok('hidden buttons are not painted; a dropdown left with none is skipped',
  ishape(B.barItems(hid3, b => getButtonVis(b) !== 'hidden')) === 'a', ishape(B.barItems(hid3, b => getButtonVis(b) !== 'hidden')));
const cont = B.setDropdownContent(B.normalizeBar(live, s2owner), 'dd_main',
  [btn('o1', { group: 'Odłóż do', visibility: 'visible' }), btn('d1')], [{ name: 'Odłóż do' }]);
ok('dropdown content: its buttons stay dropdown buttons, whatever the rows said',
  cont.buttons.filter(b => b.dropdown === 'dd_main').every(b => b.visibility === 'dropdown'), JSON.stringify(cont.buttons));
ok('a bad barOrder key is dropped, a missing one appended',
  B.normalizeBar([btn('a'), btn('b')], { barOrder: ['b:zz', 'b:b'] }).barOrder.join() === 'b:b,b:a');

console.log('\n== wiring ==');
const read = p => fs.readFileSync(path.join(SRC, p), 'utf8');
const dd = read('components/ButtonDropdown.jsx');
ok('ButtonDropdown renders dropdownRows with the group icons', /dropdownRows\((buttons|rows), groupIconMap\(groups\)\)/.test(dd));   // T2265: rows = buttons after the role gate
ok('ButtonDropdown draws headings and separators', /MenuLabel/.test(dd) && /MenuSeparator/.test(dd));
ok('ButtonDropdown shows icon + label on its trigger', /\{icon && <IconDisplay/.test(dd) && /\{text && <span>/.test(dd));
const strip = read('components/RecordButtonStrip.jsx');
ok('RecordButtonStrip paints barItems in order', /barItems\(normalizeBar\(list, barLayout\), keep\)/.test(strip) && /items\.map\(/.test(strip));
ok('RecordButtonStrip gives each dropdown its label, icon and groups', /label=\{it\.label\} icon=\{it\.icon\} groups=\{it\.groups\}/.test(strip));
for (const f of ['widgets/SectionHeader/index.jsx', 'widgets/Text/index.jsx', 'widgets/recordWidgets/ButtonsWidget.jsx']) {
  ok(f + ' passes its config as the bar layout', /barLayout=\{config\}/.test(read(f)));
}
const sec = read('components/recordDesigner/SectionInspector.jsx');
ok('record designer: section buttons get the bar editor', /onOwnerPatch=\{p => patchSectionHeader\(setupSectionId, p\)\}/.test(sec));
const wi = read('components/recordDesigner/WidgetInspector.jsx');
ok('record designer: both block button lists get the bar editor', (wi.match(/onOwnerPatch=\{p => patchConfig\(setupId, p\)\}/g) || []).length === 2);
const tab = read('components/widgetConfig/ButtonsTab.jsx');
ok('ButtonList hands an owned list to ButtonBarEditor', /typeof onOwnerPatch === 'function'[\s\S]{0,80}<ButtonBarEditor/.test(tab));
ok('ButtonEditor: in a dropdown only In dropdown / Hidden; on the bar no dropdown option',
  /btn\.group \|\| btn\.dropdown \? VIS_OPTS_IN_GROUP : meta\?\.placements \? VIS_OPTS_BAR : VIS_OPTS/.test(tab));
ok('ButtonEditor: Place field (bar or a dropdown)', /label="Place"/.test(tab) && /dropdown: v \|\| undefined/.test(tab));
const bar = read('components/widgetConfig/ButtonBarEditor.jsx');
ok('bar editor: Add button + Add dropdown on the bar, Add button + Add group in a dropdown',
  /Add dropdown/.test(bar) && /Add group/.test(bar) && (bar.match(/Add button/g) || []).length >= 2);
ok('bar editor: dropdown card has an icon picker and a label', /currentIcon=\{dd\.icon\}/.test(bar) && /value=\{dd\.label\}/.test(bar));
ok('bar editor does not import ButtonsTab (no cycle)', !/from '\.\/ButtonsTab'/.test(bar));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
