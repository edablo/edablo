#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_add_linked_from_form.cjs -- T1936.
 *
 * "+ new" from a link picker inside a record form: (1) the picker names the
 * link field (viaLink) so the server can judge the create without a widget;
 * (2) the form host STACKS forms, so the child opens on top of the parent
 * instead of replacing it (the parent's typed values and the link-back target
 * survive); (3) the modal sends viaLink in the submit body.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'components');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const picker = fs.readFileSync(path.join(SRC, 'LinkedRecordPicker.jsx'), 'utf8');
const host = fs.readFileSync(path.join(SRC, 'RecordFormHost.jsx'), 'utf8');
const modal = fs.readFileSync(path.join(SRC, 'RecordFormModal.jsx'), 'utf8');

ok('picker names the link field it starts from',   // T2332: built by viaLinkOf, which also carries the placement ids
   /viaLink: viaLinkOf\(brTableId, brFieldId, \{/.test(picker)
   && /return \(brTableId != null && brFieldId != null\)\s*\? \{ tableId: brTableId, fieldId: brFieldId, placement \}\s*: null;/.test(picker));
ok('...independent of a parent row (a NEW record has none)', !/viaLink:[^\n]*parentRowId/.test(picker));
ok('host keeps a stack of forms', /const \[reqs, setReqs\] = useState\(\[\]\)/.test(host) && /setReqs\(list => \[\.\.\.list, \{/.test(host));
ok('host no longer has a single replaceable slot', !/setReq\(/.test(host));
ok('each form closes only itself', /const close = useCallback\(\(key\) => setReqs\(list => list\.filter\(r => r\.key !== key\)\), \[\]\)/.test(host));
ok('host renders every form of the stack', /return reqs\.map\(req => \(/.test(host) && /key=\{req\.key\}/.test(host));
ok('host forwards viaLink', /viaLink: d\.viaLink \?\? null/.test(host) && /viaLink=\{req\.viaLink\}/.test(host));
// T2065: the submit request moved to utils/recordFormSubmit.js -- the modal hands
// viaLink over, the module puts it in the body. Both halves are checked, so the
// chain cannot break at the hand-over unnoticed.
const submitMod = fs.readFileSync(path.join(SRC, '..', 'utils', 'recordFormSubmit.js'), 'utf8');
ok('modal accepts viaLink and hands it to the submit request',
   /viaLink = null,/.test(modal) && /await postRecordForm\(\{.*\bviaLink\b.*\}\)/.test(modal));
ok('...and the submit request sends it in the body', /viaLink: viaLink \?\? null,/.test(submitMod));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
