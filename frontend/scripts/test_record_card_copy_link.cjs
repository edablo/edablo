#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_record_card_copy_link.cjs -- T1940.
 *
 * Every record card, at every depth of the record stack, carries a copy-link
 * button (the maintainer 2026-10-20: project -> BOM item -> part had no link). The URL is
 * the whole stack (/r/<table>/<row> repeated, RecordHostStack is URL-
 * authoritative), so the default CopyLinkButton target -- the current href --
 * reopens exactly the chain on screen. The per-layout opt-in (showLink, default
 * OFF since 2026-07-05) is retired for record cards.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'components');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const modal = fs.readFileSync(path.join(SRC, 'RecordLayoutModal.jsx'), 'utf8');
const drawer = fs.readFileSync(path.join(SRC, 'RecordDetailDrawer.jsx'), 'utf8');
const btn = fs.readFileSync(path.join(SRC, 'CopyLinkButton.jsx'), 'utf8');

ok('record layout card renders the link unconditionally',
   /\n\s*<CopyLinkButton size=\{14\} title="Copy link to this record"/.test(modal) && !/\{showLink && \(/.test(modal));
ok('the per-layout showLink opt-in is gone from the card', !/showLink/.test(modal.replace(/\/\/.*$/gm, '')));
ok('the card no longer offers the toggle in its toolbar settings', !/onLinkChange=/.test(modal));
ok('the no-layout drawer card has the link too', /<CopyLinkButton size=\{16\} title="Copy link to this record"/.test(drawer) && /import CopyLinkButton from '\.\/CopyLinkButton'/.test(drawer));
ok('the link defaults to the current href (the whole stack)', /const href = url \|\| window\.location\.href;/.test(btn));
ok('neither card passes a url that would drop the stack', !/<CopyLinkButton[^>]*\burl=/.test(modal) && !/<CopyLinkButton[^>]*\burl=/.test(drawer));

// The URL must carry what the click knew: a pasted link has no widget behind it,
// so without the layout a table with no row-click pin dropped the record.
const { requireExport } = require('./src_module.cjs');
const parseStack = requireExport(path.join(__dirname, '..', 'src', 'utils', 'recordStackPath.js'), 'parseStack');
const buildPath = requireExport(path.join(__dirname, '..', 'src', 'utils', 'recordStackPath.js'), 'buildPath');
const p3 = parseStack('/pg_c146c5/r/870/12/rl_default/r/868/5/r/868/9/rl_73f5d913');
ok('a layout segment is read per record', JSON.stringify(p3.items.map(i => i.layoutId ?? null)) === '[\"rl_default\",null,\"rl_73f5d913\"]', JSON.stringify(p3.items));
ok('rows and tables stay intact around it', p3.items.map(i => i.tableId + ':' + i.rowId).join(',') === '870:12,868:5,868:9');
ok('round trip keeps the layouts', buildPath(p3.basePath, p3.items) === '/pg_c146c5/r/870/12/rl_default/r/868/5/r/868/9/rl_73f5d913', buildPath(p3.basePath, p3.items));
ok('old links without a layout still parse', parseStack('/x/r/1/2/r/3/4').items.length === 2 && !parseStack('/x/r/1/2/r/3/4').items[0].layoutId);
ok('a non-layout segment is never taken as one', parseStack('/x/r/1/2/sp/w9').items[1].kind === 'stat');
ok('a foreign id is not written into the URL', buildPath('/x', [{ kind: 'record', tableId: '1', rowId: '2', layoutId: 'evil/../x' }]) === '/x/r/1/2');
const host = fs.readFileSync(path.join(SRC, 'RecordHostStack.jsx'), 'utf8');
ok('a pasted link opens with the layout it carries', /layoutId: det\.layoutId \?\? it\.layoutId \?\? null/.test(host));
ok('the resolved layout is written back into the URL (replace)',
   /const relaid = withSegmentLayout\(locRef\.current, stackRef\.current\.findIndex\(en => en\.key === pending\.key\), chosen\?\.layoutId\);/.test(host)
   && /if \(relaid\) navigate\(\{ pathname: relaid, search: locSearchRef\.current \}, \{ replace: true \}\);/.test(host));
const withSegmentLayout = requireExport(path.join(__dirname, '..', 'src', 'utils', 'recordStackPath.js'), 'withSegmentLayout');
ok('write-back adds the layout to the right level', withSegmentLayout('/p/r/1/2/r/3/4', 1, 'rl_x') === '/p/r/1/2/r/3/4/rl_x');
ok('write-back is a no-op when the URL already carries it', withSegmentLayout('/p/r/1/2/rl_x', 0, 'rl_x') === null);
ok('write-back ignores a non-record level and a bad id', withSegmentLayout('/p/sp/w1', 0, 'rl_x') === null && withSegmentLayout('/p/r/1/2', 0, '../x') === null);

// Master-detail: the pre-selection must not close a pasted link's cards, and an
// EMBEDDED instance keeps the picked record in the URL under its own key.
const md = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'MasterDetail', 'index.jsx'), 'utf8');
ok('auto-first selection is flagged as such', /setRec\(visIds\[0\], true\);/.test(md));
ok('embedded auto-first stays local (no URL write)', /if \(auto\) return;/.test(md));
ok('full-bleed auto-first keeps the path (cards stay open)', /pathname: auto \? locPathRef\.current : buildPath\(basePath, \[\]\)/.test(md));
ok('embedded uses its own key, never the shared ?rec=', /const recKey = fullBleed \? 'rec' : \(wId \? 'rec_' \+ wId : null\);/.test(md));
ok('embedded reads a pasted selection', /\(localRec \?\? parsedRec\?\.rowId \?\? null\)/.test(md));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
