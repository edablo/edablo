#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/precompress.cjs [dist | --dir <folder>] -- T2647: a brotli copy
 * (<file>.br) next to every script, style and wasm of a finished build. The last step of `npm run build`: after the
 * source map upload, so the copy is of the file as it is served.
 *
 * backend/static_assets.py hands it to a browser that takes brotli, in place of gzip made
 * anew for each request: 13-16 % fewer bytes at no cost per visit. The names carry a
 * content hash, so a copy can never be of an older file with the same name.
 * With --dir: the files of that one folder, JSON included. For the data files of the public
 * demos, which Caddy serves itself (`precompressed br`); 40 % fewer bytes than zstd or gzip.
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { promisify } = require('util');
const brotli = promisify(zlib.brotliCompress);

const own = process.argv[2] === '--dir';
if (own && !process.argv[3]) { console.error('precompress: --dir needs a folder'); process.exit(2); }
const dist = path.resolve((!own && process.argv[2]) || path.join(__dirname, '..', process.env.BUILD_OUT_DIR || 'dist'));
const dir = own ? path.resolve(process.argv[3]) : path.join(dist, 'assets');
const MIN = 2048;                 // as the gzip layer in main.py: below it nothing is compressed
const BIG = 1024 * 1024;          // above it the best level costs many seconds for 1-2 %

async function one(name) {
  const file = path.join(dir, name);
  const raw = await fs.promises.readFile(file);
  if (raw.length < MIN) return [0, 0];
  const out = await brotli(raw, { params: {
    [zlib.constants.BROTLI_PARAM_QUALITY]: raw.length > BIG ? 9 : 11,
    [zlib.constants.BROTLI_PARAM_SIZE_HINT]: raw.length } });
  if (out.length >= raw.length) return [0, 0];
  await fs.promises.writeFile(file + '.br', out);
  return [raw.length, out.length];
}

(async () => {
  const t0 = Date.now();
  const names = fs.readdirSync(dir).filter((n) => /\.(m?js|css|wasm|svg|json)$/.test(n));
  if (!names.length) throw new Error(`nothing to compress in ${dir}`);
  const done = await Promise.all(names.map(one));      // zlib works in node's four threads
  const sum = (i) => done.reduce((a, x) => a + x[i], 0);
  console.log(`precompress: ${done.filter((x) => x[0]).length} files, ${(sum(0) / 1e6).toFixed(1)} -> ${(sum(1) / 1e6).toFixed(1)} MB brotli in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
})().catch((e) => { console.error('precompress:', e.message); process.exit(1); });
