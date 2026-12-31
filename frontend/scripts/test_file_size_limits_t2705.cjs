// SPDX-License-Identifier: AGPL-3.0-or-later
// T2705: what the browser keeps and names before an upload starts.
//   node frontend/scripts/test_file_size_limits_t2705.cjs
const path = require('path');
const { pathToFileURL } = require('url');

(async () => {
  const src = path.join(__dirname, '..', 'src', 'utils', 'fileSizeLimits.js');
  const { splitBySize, noRoom, fileSizeSettingError } = await import(pathToFileURL(src));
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
  eq('T2713: more files than the field takes: the first ones go in, the rest is said once',
    names(splitBySize([f('a', 1), f('b', 1), f('c', 1)], { maxFiles: 2 }, [f('old', 1)])),
    [['a'], [['too_many_files', undefined]]]);
  eq('...with the numbers', splitBySize([f('a', 1), f('b', 1), f('c', 1)], { maxFiles: 2 }, [f('old', 1)]).refused[0].params, { total: 4, limit: 2 });
  eq('...a too large file does not take a place',
    names(splitBySize([f('big', 9), f('b', 1)], { maxFiles: 1, maxFileMb: 5 })), [['b'], [['file_too_large', 'big']]]);
  eq('...from an address: said before it starts', [noRoom({ maxFiles: 1 }, [f('a', 1)])?.code, noRoom({ maxFiles: 2 }, [f('a', 1)]), noRoom({}, [f('a', 1)])],
    ['too_many_files', null, null]);
  for (const lang of ['en', 'pl', 'de', 'es', 'it']) {
    const { errors } = JSON.parse(require('fs').readFileSync(path.join(__dirname, '..', 'src', 'i18n', 'locales', lang, 'common.json'), 'utf8'));
    eq(`${lang}: the server's refusal of a total has a sentence without a file name`,
      [errors.files_total_too_large.includes('{{name}}'), errors.files_total_too_large_named.includes('{{name}}'), errors.too_many_files.includes('{{limit}}')],
      [false, true, true]);
  }
  eq('editor: above the ceiling', !!fileSizeSettingError('601', '', 600), true);
  eq('editor: total under one file', !!fileSizeSettingError('10', '5', 600), true);
  eq('editor: empty and valid', [fileSizeSettingError('', '', 600), fileSizeSettingError('5', '20', 600)], [null, null]);

  console.log(`${fail ? 'FAIL' : 'OK '} pass=${pass} fail=${fail}`);
  process.exit(fail ? 1 : 0);
})();
