#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T701: utils/checklist.js. Cases shared with backend/scripts/test_checklist_value.py. */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
let pass = 0, fail = 0;
const ok = (n, c, d) => { c ? pass++ : fail++; console.log((c ? 'PASS  ' : 'FAIL  ') + n + (c ? '' : '  => ' + JSON.stringify(d))); };
(async () => {
  const src = path.join(__dirname, '../src/utils/checklist.js');
  const m = await import(pathToFileURL(src).href);
  const cases = JSON.parse(fs.readFileSync(path.join(__dirname, '../../backend/scripts/checklist_cases.json'), 'utf8'));
  ok('the cases file is not empty', cases.length > 10, cases.length);
  for (const c of cases) {
    const items = m.strictChecklist(c.raw);
    ok(c.name, (items ? m.checklistText(items) : null) === c.text, items);
  }
  ok('an empty cell is an empty checklist, not a foreign text',
    m.parseChecklist('').length === 0 && m.parseChecklist(null).length === 0 && m.parseChecklist('[]').length === 0);
  ok('a plain text parses to null', m.parseChecklist('Order glass') === null);
  const dup = m.parseChecklist('[{"id":"x","text":"a","done":false},{"id":"x","text":"b","done":true}]');
  ok('doubled ids become different', dup[0].id === 'x' && dup[1].id !== 'x', dup);
  const three = m.parseChecklist('[{"id":"a","text":"1","done":false},{"id":"b","text":"2","done":true},{"id":"c","text":"3","done":false}]');
  const moved = m.parseChecklist(m.serializeChecklist([three[2], three[0], three[1]]));
  ok('a new order survives a save with the same ids', moved.map(i => i.id).join('') === 'cab' && moved[2].done === true, moved);
  ok('stats', m.checklistStats(three).label === '1/3' && m.checklistStats([]).label === '');
  ok('no items = an empty cell', m.serializeChecklist([]) === '' && m.serializeChecklist([{ id: 'a', text: '  ', done: true }]) === '');
  const lines = m.linesToItems('☑ a\n☐ b\n\n- [x] c\n- [ ] d\n- e\n2. f\n[urgent] g\n2.5 mm drill');
  ok('lines to items', lines.map(i => (i.done ? '+' : '-') + i.text).join('|') === '+a|-b|+c|-d|-e|-f|-[urgent] g|-2.5 mm drill', lines);
  ok('new ids do not repeat', new Set(lines.map(i => i.id)).size === lines.length);
  const back = m.linesToItems(m.checklistText(three));
  ok('export text turns back into the same list', back.map(i => i.text + i.done).join() === three.map(i => i.text + i.done).join(), back);
  ok('only a long text can be a checklist', m.isChecklistField({ checklist: true, uidt: 'LongText' })
    && !m.isChecklistField({ checklist: true, uidt: 'Number' }) && !m.isChecklistField({ uidt: 'LongText' }));
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
