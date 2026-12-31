#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2282: which base layer a map opens on.
//
// mapBaseLayerRules.js is dependency-free so it loads here without Leaflet. The
// cases that matter: satellite configured on a server WITHOUT the Google key
// must open on the map (not an empty frame), an unknown value from the
// connector degrades the same way, the default is stored as ABSENT (a widget
// that never touched the setting keeps its config byte-identical), and the
// copyright line from Google cannot inject markup into the attribution control.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const RULES = path.join(SRC, 'components', 'mapBaseLayerRules.js');

const R = { pass: 0, fail: 0 };
const ok = (name, cond, detail = '') => {
  if (cond) { R.pass++; console.log('PASS  ' + name); }
  else { R.fail++; console.log('FAIL  ' + name + (detail ? '  => ' + detail : '')); }
};

const raw = fs.readFileSync(RULES, 'utf8');
ok('the rules module stays dependency-free', !/^\s*import\s/m.test(raw));
const src = raw.replace(/^export\s+/gm, '');
const M = {};
new Function('exports', src + '\nObject.assign(exports, { BASE_LAYERS, BASE_LAYER_DEFAULT, availableBaseLayers, resolveBaseLayer, storedBaseLayer, imageryAttribution });')(M);

ok('three layers, map first', M.BASE_LAYERS.map(b => b.id).join() === 'map,satellite,hybrid');
ok('satellite off -> only the map (no switcher)', M.availableBaseLayers(false).length === 1);
ok('satellite on -> all three', M.availableBaseLayers(true).length === 3);
ok('satellite configured, key present -> satellite', M.resolveBaseLayer('satellite', true) === 'satellite');
ok('satellite configured, no key -> map', M.resolveBaseLayer('satellite', false) === 'map');
ok('hybrid configured, no key -> map', M.resolveBaseLayer('hybrid', false) === 'map');
ok('unknown value -> map', M.resolveBaseLayer('terrain', true) === 'map');
ok('absent -> map', M.resolveBaseLayer(undefined, true) === 'map');
ok('default stored as absent', M.storedBaseLayer('map') === undefined);
ok('satellite stored', M.storedBaseLayer('satellite') === 'satellite');
ok('junk not stored', M.storedBaseLayer('x') === undefined);
ok('attribution: no text mark (the logo is an image control), empty stays empty', M.imageryAttribution('', 'google') === '' && !M.imageryAttribution('Imagery', 'google').includes('<b>'));
ok('attribution carries the copyright', M.imageryAttribution('Imagery ©2026 Maxar', 'google').includes('Imagery ©2026 Maxar'));
ok('copyright cannot inject markup', ['google', 'esri'].every(p => !M.imageryAttribution('<img src=x onerror=1>', p).includes('<img')));
const esri = M.imageryAttribution('Powered by Esri | Sources: Esri, GUGiK', 'esri');
ok('Esri: the mark links to esri.com, the sources stay', /^Powered by <a href="https:\/\/www\.esri\.com"[^>]*>Esri<\/a> \| Sources: Esri, GUGiK$/.test(esri), esri);
ok('Esri: never without the mark', M.imageryAttribution('', 'esri').startsWith('Powered by '));

// The two maps must use the shared module, not a private OSM tileLayer each.
for (const f of ['components/MapPicker.jsx', 'widgets/RouteMap/useLeafletRoute.js']) {
  const s = fs.readFileSync(path.join(SRC, f), 'utf8');
  ok(f + ' uses attachBaseLayers', /attachBaseLayers\(/.test(s));
  ok(f + ' has no private tileLayer', !/L\.tileLayer\(/.test(s));
}

// T2739: a day of satellite that is used up. The real mapBaseLayers.js with a stand-in for
// Leaflet and for the server.
async function dayUsedUp() {
  const code = fs.readFileSync(path.join(SRC, 'components', 'mapBaseLayers.js'), 'utf8')
    .replace(/^import .*$/gm, '').replace(/^export\s+/gm, '');
  const run = async (second) => {
    const on = new Set();
    let answers = 0, asked = 0, switcher = 0, chosen = 0;
    const layer = (url) => ({ url, options: {}, handlers: {}, on(e, f) { this.handlers[e] = f; return this; },
      addTo() { on.add(this); return this; }, redraw() {} });
    const L = { Control: { extend: () => function Logo() { this.addTo = this.remove = () => {}; } }, tileLayer: layer,
      control: { layers: () => ({ addTo() { switcher += 1; return this; }, remove() { switcher -= 1; } }) } };
    const map = { on() {}, off() {}, removeLayer: l => on.delete(l), attributionControl: null, getZoom: () => 12,
      getBounds: () => ({ getNorth: () => 1, getSouth: () => 0, getEast: () => 1, getWest: () => 0 }) };
    const apiGet = async (url) => {
      if (!url.endsWith('/layers')) return {};
      asked += 1; answers += 1;
      if (answers === 1) return { satellite: true, provider: 'esri' };
      if (second instanceof Error) throw second;
      return second;
    };
    const attach = new Function('L', 'apiGet', 'BASE_LAYERS', 'availableBaseLayers', 'resolveBaseLayer', 'imageryAttribution', 'googleLogoUrl',
      code + '\nreturn attachBaseLayers;')(L, apiGet, M.BASE_LAYERS, M.availableBaseLayers, M.resolveBaseLayer, M.imageryAttribution, '');
    const h = attach(map, { initial: 'satellite', onChange: () => { chosen += 1; } });
    const settle = () => new Promise(r => setTimeout(r, 5));
    await settle();
    const [sat] = on;
    const before = sat.url;
    for (let i = 0; i < 20; i++) sat.handlers.tileerror();      // a screen full of failed pictures
    await settle();
    const out = { before, after: [...on].map(l => l.url).join(), asked, switcher, chosen };
    h.destroy();
    return out;
  };
  const gone = await run({ satellite: false, capped: true });
  ok('the map opened on satellite', gone.before.includes('/api/map/tiles/satellite'));
  ok('used up: the street map alone, no switcher', gone.after.includes('openstreetmap') && gone.switcher === 0, JSON.stringify(gone));
  ok('  the server is asked once, not once per picture', gone.asked === 2, String(gone.asked));
  ok('  the choice of the person is not overwritten', gone.chosen === 0);
  const one = await run({ satellite: true, provider: 'esri' });
  ok('one failed picture while satellite works: it stays', one.after === one.before && one.switcher === 1, JSON.stringify(one));
  const offline = await run(new Error('offline'));
  ok('no answer from the server: it stays', offline.after === offline.before && offline.switcher === 1, JSON.stringify(offline));
}

dayUsedUp().catch(e => ok('the day limit test ran', false, e.stack)).then(() => {
console.log('\n' + R.pass + ' passed, ' + R.fail + ' failed');
process.exit(R.fail ? 1 : 0);
});
