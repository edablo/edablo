// SPDX-License-Identifier: AGPL-3.0-or-later
// T2505: a new widget starts with the number format of the designer's language; a widget saved
// before keeps space + comma.   node frontend/scripts/test_number_locale.cjs
const path = require('path');
const { pathToFileURL } = require('url');
let failed = 0;
const eq = (what, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  failed += !ok;
  console.log((ok ? 'PASS  ' : 'FAIL  ') + what + (ok ? '' : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`));
};
(async () => {
  const fs = require('fs'), os = require('os');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'numloc-'));
  const load = async (f, edit = s => s) => {
    const to = path.join(dir, path.basename(f, '.js') + '.mjs');
    fs.writeFileSync(to, edit(fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8')));
    return import(pathToFileURL(to).href);
  };
  const L = await load('utils/numberLocale.js');
  eq('English', L.startNumberFormat('separator', 'en'), { separator: 'comma_period' });
  eq('German, with a region', L.startNumberFormat('separator', 'de-AT'), { separator: 'period_comma' });
  eq('Polish stores nothing', L.startNumberFormat('separator', 'pl'), {});
  eq('no page, no language: nothing', L.startNumberFormat('separator'), {});
  eq('a calculator result', L.startResultFormat('en'), { separator: 'COMMA_PERIOD' });
  const text = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/StatTile/statValue.js'), 'utf8');
  const body = text.match(/export const effNumberFormat = [\s\S]*?\n\}\);/)[0].replace('export const effNumberFormat =', 'return');
  const eff = new Function(body)();
  eq('a tile saved before', eff({}, null).separator, 'space_comma');
  eq('a new tile, a field without a format', eff({ startSeparator: 'comma_period' }, null).separator, 'comma_period');
  eq("the field's own format wins", eff({ startSeparator: 'comma_period' }, { separator: 'PERIOD_COMMA' }).separator, 'PERIOD_COMMA');
  eq('the setting wins', eff({ startSeparator: 'comma_period', separator: 'space_period' }, { separator: 'X' }).separator, 'space_period');
  fs.rmSync(dir, { recursive: true });
  console.log(`\n${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
