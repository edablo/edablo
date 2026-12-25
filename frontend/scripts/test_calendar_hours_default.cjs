// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_calendar_hours_default.cjs -- T2608: the hour grid is OFF unless the
// setup says so. Every calendar saved before T2608 has no `dayLayout` key and must keep its
// day boxes; this reads the sources for the three places that promise it.
//   node frontend/scripts/test_calendar_hours_default.cjs
const fs = require('fs'), path = require('path');
const src = (p) => fs.readFileSync(path.join(__dirname, '..', 'src', p), 'utf8');
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) pass++; else { fail++; console.log('FAIL ' + m); } };

const hook = src('widgets/Calendar/useTimeGrid.js');
ok(/const on = dayLayout === 'hours' && HOUR_SCALES\.includes\(scale\)/.test(hook), 'the grid is on only for dayLayout "hours" and an hour scale');
ok(/const HOUR_SCALES = \['day', '3day', 'week', 'custom'\]/.test(hook), 'month, 2 weeks and custom weeks never use the grid');
ok(/undoStore\.record\(/.test(hook) && /writeQueue\.enqueue\(/.test(hook), 'a gesture is one queued write and one undo entry');

const widget = src('widgets/Calendar/index.jsx');
ok(widget.includes('{tg.on ? <TimeGrid /> : <MonthGrid />}'), 'the widget draws the day boxes unless the grid is on');
ok(/const gridPx\s+= tg\.on \?/.test(widget), 'the old height sum is used whenever the grid is off');

const cfg = src('components/widgetConfig/viewDisplayCfgs/CalendarHoursCfg.jsx');
ok(cfg.includes("ch({ dayLayout: s.v === 'hours' ? 'hours' : undefined })"), 'choosing "Day boxes" removes the key instead of writing a second value');

const env = src('components/widgetConfig/envelopeMachinery.js');
ok(env.includes("'lengthFieldId'"), 'the length field is cleared when the view moves to another table');

const tpl = fs.readFileSync(path.join(__dirname, '..', '..', 'backend', 'template_pages.py'), 'utf8');
ok(tpl.includes("if v.get('hours') else {}"), 'a template calendar gets hours only when its notation asks');

console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
