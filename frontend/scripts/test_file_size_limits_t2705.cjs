// SPDX-License-Identifier: AGPL-3.0-or-later
// T2705: what the browser keeps and names before an upload starts.
//   node frontend/scripts/test_file_size_limits_t2705.cjs
const path = require('path');
const { pathToFileURL } = require('url');

(async () => {
  const src = path.join(__dirname, '..', 'src', 'utils', 'fileSizeLimits.js');
  const { splitBySize, fileSizeSettingError } = await import(pathToFileURL(src));
  const MB = 1024 * 1024;
  const f = (name, mb) => ({ name, size: mb * MB });
  let pass = 0, fail = 0;
  const eq = (label, got, want) => {
    if (JSON.stringify(got) === JSON.stringify(want)) { pass++; return; }
    fail++; console.log('FAIL', label, JSON.stringify(got));
  };
  const names = r => [r.keep.map(x => x.name), r.refused.map(x => [x.code, x.params.name])];

  eq('several files: the ones that fit are kept, the others named',
    names(splitBySize([f('a', 1), f('big', 9), f('b', 2)], { maxFileMb: 5 })),
    [['a', 'b'], [['file_too_large', 'big']]]);
  eq('the total counts the files already there',
    names(splitBySize([f('a', 3), f('b', 1)], { maxTotalMb: 4 }, [f('old', 2)])),
    [['b'], [['files_total_too_large', 'a']]]);
  eq('a file at the limit goes in', names(splitBySize([f('a', 5)], { maxFileMb: 5, maxTotalMb: 5 })), [['a'], []]);
  eq('no limits, nothing refused', names(splitBySize([f('a', 700)], {})), [['a'], []]);
  eq('the message carries size and limit',
    splitBySize([f('d', 740)], { maxFileMb: 600 }).refused[0].params, { name: 'd', size: 740, limit: 600 });
  eq('editor: above the ceiling', !!fileSizeSettingError('601', '', 600), true);
  eq('editor: total under one file', !!fileSizeSettingError('10', '5', 600), true);
  eq('editor: empty and valid', [fileSizeSettingError('', '', 600), fileSizeSettingError('5', '20', 600)], [null, null]);

  console.log(`${fail ? 'FAIL' : 'OK '} pass=${pass} fail=${fail}`);
  process.exit(fail ? 1 : 0);
})();
