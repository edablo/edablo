// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2663: the demo page works out computed cells itself after a change (src/api/previewCompute.js).
 * Every cell of every demo is worked out in node and must be what the server wrote; then one press
 * moves the stock.   node frontend/scripts/test_demo_compute.cjs */
const { execFile } = require('child_process');
const os = require('os');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const ROOT = path.join(__dirname, '..', '..');
const LANG = process.argv[2] || 'pl';
const BUILD = `
import datetime, importlib.util, json, os, sys, types
sys.path.insert(0, os.getcwd())
if not importlib.util.find_spec('fastapi'):      # CI's frontend job has plain Python; only the name of an exception is read
    sys.modules['fastapi'] = types.SimpleNamespace(HTTPException=Exception)
from backend import demo_site as d
d.drawn_codes = lambda data: {}      # the pictures of the barcodes need libraries this check does not
lang, part, parts = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
day = datetime.date(2026, 12, 28)
print(json.dumps([{k: v for k, v in d.build_demo(e, lang, day).items() if k in ('id', 'tables', 'compute', 'builtOn')} for e in d.DEMOS[part::parts]], default=str))
`;
const PARTS = Math.min(4, os.cpus().length);
const build = (part) => new Promise((done, fail) => { execFile('python3', ['-c', BUILD, LANG, String(part), String(PARTS)], { cwd: ROOT, maxBuffer: 256 << 20 }, (e, out) => (e ? fail(e) : done(JSON.parse(out)))); });
let bad = 0;
const ok = (what, cond, extra) => { if (!cond) bad += 1; console.log(`${cond ? 'PASS' : 'FAIL'}  ${what}${!cond && extra !== undefined ? `  ${JSON.stringify(extra).slice(0, 600)}` : ''}`); };
const byId = (demo) => Object.fromEntries(demo.tables.map((t) => [String(t.id), t]));

(async () => {
  const { recompute, roundHalfUp } = loadModule(path.join(ROOT, 'frontend/src/api/previewCompute.js'));
  ok('a half goes away from zero', roundHalfUp(382.5 * 0.19, 2) === 72.68 && roundHalfUp(-2.5) === -3 && roundHalfUp(1.005, 2) === 1.01 && Object.is(roundHalfUp(-0.2), 0));
  const demos = (await Promise.all([...Array(PARTS).keys()].map(build))).flat();
  const shop = JSON.parse(JSON.stringify(demos.find((d) => d.id === 'warehouse')));
  for (const demo of demos) {
    const wrote = byId(JSON.parse(JSON.stringify(demo))), tables = byId(demo), errors = [], wrong = [];
    const kept = demo.compute.steps.filter((s) => s.kind !== 'autonumber');
    for (const s of kept) for (const r of tables[s.table].rows) r[s.title] = undefined;      // nothing to lean on
    recompute(tables, demo.compute.steps, demo.builtOn, (s, r, e) => errors.push([s.title, r.id, e.message]));
    let cells = 0;
    for (const s of kept) tables[s.table].rows.forEach((r, i) => { cells += 1; const was = wrote[s.table].rows[i][s.title]; if (JSON.stringify(r[s.title] ?? null) !== JSON.stringify(was ?? null)) wrong.push([wrote[s.table].title, s.title, r.id, was, r[s.title]]); });
    ok(`${demo.id}: ${cells} computed cells are what the server wrote`, !errors.length && !wrong.length, { errors: errors.slice(0, 3), wrong: wrong.length, first: wrong.slice(0, 4) });
    ok(`${demo.id}: a second run changes nothing`, recompute(tables, demo.compute.steps, demo.builtOn).length === 0);
    // the shorter way (only what the touched tables lead to) must end where the full one ends
    const t = demo.tables.reduce((a, b) => (a.rows.length > b.rows.length ? a : b));
    t.rows.splice(0, 5);
    recompute(tables, demo.compute.steps, demo.builtOn, undefined, [String(t.id)]);
    ok(`${demo.id}: after a change the short way ends where the full one does`, recompute(tables, demo.compute.steps, demo.builtOn).length === 0);
  }
  // -- through the layer the widgets ask: one press moves the stock
  const P = loadModule(path.join(ROOT, 'frontend/src/api/previewData.js'));
  P.setClosedLayer(true); P.setPreviewData(shop, { writable: true });
  const T = Object.fromEntries(shop.tables.map((t) => [t.key, t]));
  const N = LANG === 'pl' ? { status: 'Status', done: 'Zrobione', open: 'Otwarte', sent: 'Wysłane', item: 'Towar', from: 'Skąd', to: 'Dokąd',
    order: 'Zamówienie', n: 'Ilość', stock: 'Na stanie', here: 'Sztuk tutaj', kind: 'Rodzaj', issue: 'Wydanie', into: 'Przyjęcie', name: 'Ruch', free: 'Wolne do sprzedaży' } : null;
  if (N) {
    const call = async (url, method, body) => (await P.previewRespond(url, { method, body: JSON.stringify(body) })).json();
    const item = (id) => T.items.rows.find((r) => r.id === id), place = (id) => T.places.rows.find((r) => r.id === id);
    const line = T.moves.rows.find((r) => r[N.status] === N.open && r[N.kind] === N.issue), it = item(line[N.item][0].id), pl = place(line[N.from][0].id);
    const was = [it[N.stock], it[N.free], pl[N.here]], t0 = Date.now();
    const answer = await call(`/api/baserow/tables/${T.moves.id}/data/${line.id}`, 'PATCH', { [N.status]: N.done });
    const took = Date.now() - t0;
    ok('a picked line leaves its place and the stock, what is free stays', it[N.stock] === was[0] - line[N.n] && pl[N.here] === was[2] - line[N.n] && it[N.free] === was[1], [was, it[N.stock], pl[N.here], it[N.free]]);
    ok('...the answer carries the new numbers', answer['Sztuki zaksięgowane'] === line[N.n], answer);
    ok('...fast enough for a phone', took < 600, took);
    console.log(`      ${took} ms`);
    const order = T.orders.rows.find((r) => r[N.status] === 'Nowe'), lines = T.moves.rows.filter((r) => (r[N.order] || [])[0]?.id === order.id);
    const before = lines.map((l) => item(l[N.item][0].id)[N.stock]);
    await call(`/api/baserow/tables/${T.orders.id}/data/${order.id}`, 'PATCH', { [N.status]: N.sent });
    ok('an order that is sent takes all its lines out of the stock', lines.length > 1 && lines.every((l, i) => item(l[N.item][0].id)[N.stock] === before[i] - l[N.n]), before);
    const stock = it[N.stock], here = pl[N.here];
    await call(`/api/baserow/tables/${T.moves.id}/rows`, 'POST', { [N.name]: 'x', [N.kind]: N.into, [N.item]: [it.id], [N.n]: 7, [N.status]: N.done, [N.to]: [pl.id] });
    ok('a new line into a place is seen by the place: a table with two links to it', it[N.stock] === stock + 7 && pl[N.here] === here + 7, [stock, it[N.stock], here, pl[N.here]]);
    const added = T.moves.rows.at(-1).id;
    await call(`/api/baserow/tables/${T.moves.id}/rows/${added}`, 'DELETE');
    ok('...and gone again when it is deleted', it[N.stock] === stock && pl[N.here] === here);
  }
  console.log(bad ? `${bad} FAILED` : 'ALL PASSED');
  process.exit(bad ? 1 : 0);
})();
