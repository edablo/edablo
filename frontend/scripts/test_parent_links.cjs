#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_parent_links.cjs -- T2602: "Parent record" on a link to another table takes what the
 * parent links to there (utils/parentLinks.js); the planner's name column fits its names (Scheduler/lanes.js). */
const fs = require('fs'); const path = require('path');
const src = (f) => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8');
const FIELDS = [{ title: 'Machine', link_row_table_id: 30 }, { title: 'Customer', link_row_table_id: '40' },
  { title: 'Seller', link_row_table_id: 50 }, { title: 'Driver', link_row_table_id: 50 }, { title: 'Note' }];
const ROW = { Machine: [{ id: 7, value: 'EX-001 Mini excavator' }], Customer: [], Seller: [{ id: 1, value: 'A' }], Driver: [{ id: 2, value: 'B' }] };
const code = src('utils/parentLinks.js').replace(/^import .*$/gm, '').replace(/export (async )?function/g, '$1function');
const load = (row) => new Function('getBrFields', 'getBrRecord', code + '\n;return { linkToTable, linksOfParent };')(async () => FIELDS, async () => row());
const { laneColumnPx } = require('./src_module.cjs').loadModule(path.join(__dirname, '..', 'src', 'widgets', 'Scheduler', 'lanes.js'));
let fail = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) fail++; console.log((ok ? 'PASS  ' : 'FAIL  ') + name + (ok ? '' : '  got ' + JSON.stringify(got))); };
(async () => {
  const { linksOfParent } = load(() => ROW);
  const P = { tableId: '20', rowId: '3' };
  eq('the machine of the booking, id and name', await linksOfParent(P, [{ title: 'Unit', target: 30 }]), { Unit: [{ id: 7, label: 'EX-001 Mini excavator' }] });
  eq('an empty link fills nothing', await linksOfParent(P, [{ title: 'Customer', target: 40 }]), {});
  eq('two links to the same table: no guess', await linksOfParent(P, [{ title: 'By', target: 50 }]), {});
  eq('no link to that table', await linksOfParent(P, [{ title: 'X', target: 99 }]), {});
  let refused = false; await load(() => { throw new Error('403'); }).linksOfParent(P, [{ title: 'Unit', target: 30 }]).catch(() => { refused = true; });
  eq('an unreadable parent rejects, and the hook catches it', [refused, /linksOfParent\([\s\S]*?\.catch\(/.test(src('hooks/useParentLinkLabels.js'))], [true, true]);
  const col = (label, w) => laneColumnPx([{ label }], w);
  eq('short names keep 160 px', [col('Anna'), laneColumnPx([])], [160, 160]);
  eq('"EX-001 Mini excavator 1.8 t" gets more', col('EX-001 Mini excavator 1.8 t') > 185, true);
  eq('never over 260 px, a phone keeps 160', [col('x'.repeat(90)), col('x'.repeat(90), 390)], [260, 160]);
  console.log(fail ? `${fail} failed` : 'all passed'); process.exit(fail ? 1 : 0);
})();
