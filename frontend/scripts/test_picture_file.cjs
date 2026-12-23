#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2536: a drawing with the type image/vnd.dxf is not a picture -- neither in the preview,
 * nor in a cell or card, nor as a signature. */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const SRC = path.join(__dirname, '../src');
let pass = 0, fail = 0;
const ok = (l, c) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l); };

(async () => {
  const p = await import(pathToFileURL(path.join(SRC, 'utils/pictureFile.js')).href);
  const s = await import(pathToFileURL(path.join(SRC, 'utils/signatureFile.js')).href);
  const dxf = { name: 'x_1', visible_name: 'plate.dxf', mime_type: 'image/vnd.dxf', is_image: false };
  const png = { name: 'x_2', visible_name: 'photo.png', mime_type: 'image/png', is_image: true };
  ok('a DXF is no picture', !p.isPictureFile(dxf));
  ok('a DWG is no picture', !p.isPictureFile({ visible_name: 'a.dwg', mime_type: 'image/vnd.dwg' }));
  ok('a drawing without its ending is told by the type', !p.isPictureFile({ visible_name: 'plate', mime_type: 'image/vnd.dxf' }));
  ok('a PNG still is', p.isPictureFile(png));
  ok('the signature ignores a DXF', s.pickSignature([dxf]) === null);
  ok('...and takes the picture beside it', s.pickSignature([png, dxf]) === png);

  // No screen spells the test by hand again.
  const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap(e =>
    e.isDirectory() ? walk(path.join(d, e.name)) : /\.jsx?$/.test(e.name) ? [path.join(d, e.name)] : []);
  const own = walk(SRC).filter(f => /is_image\s*\|\|[^\n]*startsWith\('image\//.test(fs.readFileSync(f, 'utf8')));
  ok('no file tests "is it a picture" on the type alone', own.length === 0 || console.log(own));

  const modal = fs.readFileSync(path.join(SRC, 'components/FilePreviewModal.jsx'), 'utf8');
  const cat = modal.match(/const MIME_CAT = \(mime, name\) => \{[\s\S]*?\n\};/)[0];
  const deps = 'const extIsCad=n=>/\\.(dxf|step)$/i.test(n||"");const extIsOffice=()=>false;const extIsText=()=>false;const mimeIsText=()=>false;';
  const MIME_CAT = new Function('isDrawingType', deps + cat + 'return MIME_CAT;')(p.isDrawingType);
  ok('the preview opens a DXF of type image/vnd.dxf as a drawing', MIME_CAT('image/vnd.dxf', 'plate.dxf') === 'cad');
  ok('...and a PNG as a picture', MIME_CAT('image/png', 'photo.png') === 'image');

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
