#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2206: the user-filter toolbar rides with the thead on an Auto-height table.
// Evaluates the REAL geometry (stickyOffsets in useShellStickyHeader.js), not a copy.
const path = require('path'), assert = require('assert');
const { requireExport } = require('./src_module.cjs');
const src = path.join(__dirname, '..', 'src/hooks/useShellStickyHeader.js');
const stickyOffsets = requireExport(src, 'stickyOffsets');
const SHARE = requireExport(src, 'TOOLBAR_PIN_MAX_SHARE');

// Card: toolbar 50px at y=100, zone right under it (y=150), 2000px tall, thead 32px.
// Shell viewport starts at y=60 and is 800px tall (bar 50 <= 160 -> pinned).
const base = { shellHeight: 800, zoneHeight: 2000, theadH: 32, toolbarTop: 100, toolbarH: 50, zoneTop: 150 };
const at = (scrolled) => stickyOffsets({ ...base, shellTop: 60,
  toolbarTop: base.toolbarTop - scrolled, zoneTop: base.zoneTop - scrolled });

// 1. Not scrolled past the card: nothing moves.
assert.deepStrictEqual(at(0), { bar: 0, thead: 0 });
// 2. Scrolled 500px: bar top lands on the shell top, thead right under the bar.
{ const o = at(500);
  const barTop = base.toolbarTop - 500 + o.bar, theadTop = base.zoneTop - 500 + o.thead;
  assert.strictEqual(barTop, 60, 'bar pinned to the shell top');
  assert.strictEqual(theadTop, 60 + 50, 'thead stacked under the bar'); }
// 3. Card almost gone: both stop at the card bottom, thead still under the bar.
{ const o = at(5000);
  assert.strictEqual(o.thead, base.zoneHeight - base.theadH, 'thead clamps at the zone bottom');
  const barBottom = base.toolbarTop - 5000 + o.bar + base.toolbarH, theadTop = base.zoneTop - 5000 + o.thead;
  assert.strictEqual(barBottom, theadTop, 'bar parks directly above the parked thead'); }
// 4. Toolbar taller than the share (wrapped phone toolbar): old behaviour, thead alone.
{ const tall = base.shellHeight * SHARE + 1;
  const o = stickyOffsets({ ...base, toolbarH: tall, zoneTop: base.toolbarTop + tall - 500, toolbarTop: base.toolbarTop - 500, shellTop: 60 });
  assert.strictEqual(o.bar, 0, 'tall toolbar not pinned');
  assert.strictEqual(base.toolbarTop + tall - 500 + o.thead, 60, 'thead pins to the shell top as before T2206'); }
// 5. No toolbar at all (suppressToolbarRow / chromeless): identical to T1108.
{ const o = stickyOffsets({ shellTop: 60, shellHeight: 800, zoneTop: -340, zoneHeight: 2000, theadH: 32 });
  assert.deepStrictEqual(o, { bar: 0, thead: 400 }); }
console.log('test_sticky_toolbar: OK (5 cases, pin share ' + SHARE + ')');
