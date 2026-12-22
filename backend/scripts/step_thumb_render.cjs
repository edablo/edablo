#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// backend/scripts/step_thumb_render.cjs
// Server-side STEP -> JPEG thumbnail renderer. [T1294]
//
// WHY A BROWSER AT ALL: the STEP kernel we already ship (occt-import-js) is wasm and
// has no server-side twin, and three.js needs a WebGL context. Headless Chromium on
// this server provides both -- WebGL 2.0 via SwiftShader, no GPU (verified by drawing and
// reading the pixel back, not merely by asking for a context).
//
// TWO MODES:
//   node step_thumb_render.cjs <in.step> <out.jpg>   one-shot, for a human at a terminal
//   node step_thumb_render.cjs <in.glb>  <out.jpg>   same, for a GLB derivative of a large
//                                                    STEP (T2321, cad_convert_worker.py);
//                                                    the input's extension picks the path
// RESOURCE FOOTPRINT (measured 2026-09-01 on a 15.2MB / 373-mesh part, the largest
// class the 20MB cap admits): 42s wall, ~1.45GB peak RSS summed across node + the six
// chromium processes, up to ~250% CPU. That is why the systemd unit carries CPUQuota
// and MemoryMax (infra/systemd/edablo-thumbnail-prewarm.service in the operations repository): nice alone orders
// CPU but caps nothing, and this branch can reach the free memory on this box. Run a
// manual bulk pass under the same ceiling:
//   systemd-run --scope -p CPUQuota=200% -p MemoryMax=2G nice -n 15 python3 backend/thumbnail_prewarm.py --only step
//
//   node step_thumb_render.cjs --serve               one JSON job per stdin line:
//                                                    {"src":"...","dest":"..."} ->
//                                                    {"ok":true,"parse":..,"meshes":..}
// --serve exists because the browser costs ~1s to launch and the prewarm queue is ~1200
// files: paying that per file would add 20 minutes to a pass that is otherwise pure
// parse time. thumbnail_prewarm.py keeps one of these alive and feeds it the queue.
//
// A FRESH PAGE PER JOB is deliberate: the wasm heap of a big STEP is not returned to
// the process, so a long queue in one page ends in an OOM kill. Recompiling the module
// costs ~150ms against a 6-14s parse.
//
// NO BUILD STEP: the page pulls three.js and occt-import-js straight out of
// frontend/node_modules over a loopback HTTP server (a bundler would be a fourth
// moving part to reinstall after a server rebuild, and a committed bundle would drift
// from the versions the viewer actually uses). wasm needs a real origin, which is why
// there is a server here at all rather than a file:// page.
//
// PLAYWRIGHT LIVES OUTSIDE THE REPO (/path/to/smoke-install, the smoke-test install
// -- see infra/README.md in the operations repository). Nothing here installs it; if it is missing this exits 3 with
// a message naming the path, so a post-rebuild server fails loudly instead of quietly
// producing no thumbnails.
const fs = require('fs');
const path = require('path');
const http = require('http');
const readline = require('readline');

const SRC_DIR = path.join(__dirname, 'step_thumb');
const REPO = path.resolve(__dirname, '..', '..');
const FRONTEND_MODULES = path.join(REPO, 'frontend', 'node_modules');
const PLAYWRIGHT_DIR = process.env.STEP_THUMB_PLAYWRIGHT
  || '/srv/edablo-smoke/node_modules/playwright';
const PX = parseInt(process.env.STEP_THUMB_PX || '512', 10);
const JOB_TIMEOUT_MS = parseInt(process.env.STEP_THUMB_TIMEOUT_MS || '180000', 10);

function die(code, msg) { process.stderr.write(msg + '\n'); process.exit(code); }

// Every URL this renderer serves, mapped to a real file. Explicit map, not a directory
// root: the three files under node_modules are the ONLY thing the page may reach, and
// an explicit map cannot be talked into path traversal.
function fileMap() {
  const three = path.join(FRONTEND_MODULES, 'three', 'build');
  const occt = path.join(FRONTEND_MODULES, 'occt-import-js', 'dist');
  const jsm = path.join(FRONTEND_MODULES, 'three', 'examples', 'jsm');
  const map = {
    '/index.html': path.join(SRC_DIR, 'index.html'),
    '/entry.js': path.join(SRC_DIR, 'entry.js'),
    '/three/three.module.js': path.join(three, 'three.module.js'),
    // three.module.js imports './three.core.js' relatively -- served from the same
    // /three/ prefix so that relative import resolves.
    '/three/three.core.js': path.join(three, 'three.core.js'),
    '/occt-import-js.js': path.join(occt, 'occt-import-js.js'),
    '/occt-import-js.wasm': path.join(occt, 'occt-import-js.wasm'),
    // T2321: a STEP over the viewer's 20MB cap is drawn from its server-side GLB
    // derivative (meshopt-compressed), so the page also needs three's glTF loader and
    // the meshopt decoder -- the same files the viewer bundles, straight from node_modules.
    '/three/addons/loaders/GLTFLoader.js': path.join(jsm, 'loaders', 'GLTFLoader.js'),
    '/three/addons/utils/BufferGeometryUtils.js': path.join(jsm, 'utils', 'BufferGeometryUtils.js'),
    '/three/addons/libs/meshopt_decoder.module.js': path.join(jsm, 'libs', 'meshopt_decoder.module.js'),
  };
  for (const [url, file] of Object.entries(map)) {
    if (!fs.existsSync(file)) {
      die(3, `missing ${file} (for ${url}) -- run npm install in frontend/`);
    }
  }
  return map;
}

// The page holds a keep-alive connection to the loopback server, so a plain
// srv.close() waits for it and the process lingers for minutes after the work is
// done -- harmless in a terminal, but the prewarm job would sit there holding a
// browser it no longer needs.
async function shutdown(browser, srv) {
  await browser.close().catch(() => {});
  srv.closeAllConnections();
  await new Promise((r) => srv.close(r));
}

async function main() {
  const serve = process.argv.includes('--serve');
  const args = process.argv.slice(2).filter((a) => !a.startsWith('--'));
  if (!serve && args.length !== 2) {
    die(2, 'usage: step_thumb_render.cjs <in.step> <out.jpg>   |   step_thumb_render.cjs --serve');
  }
  if (!fs.existsSync(PLAYWRIGHT_DIR)) {
    die(3, `Playwright not found at ${PLAYWRIGHT_DIR} -- it is an out-of-repo install `
         + '(see the operations repository infra/README.md); STEP thumbnails cannot be rendered without it.');
  }
  const { chromium } = require(PLAYWRIGHT_DIR);

  const files = fileMap();
  const srv = http.createServer((req, res) => {
    const file = files[decodeURIComponent(req.url.split('?')[0])];
    if (!file) { res.writeHead(404); return res.end(); }
    const type = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm' }[path.extname(file)]
      || 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': type });
    fs.createReadStream(file).pipe(res);
  });
  // Port 0: the kernel picks a free one. A fixed port would collide with a second
  // renderer (a manual run alongside the hourly timer).
  await new Promise((r) => srv.listen(0, '127.0.0.1', r));
  const origin = `http://127.0.0.1:${srv.address().port}`;
  const browser = await chromium.launch();

  async function render(src, dest) {
    const t0 = Date.now();
    // base64, NOT Array.from(): handing a 7.4MB file to page.evaluate() as an array of
    // 7.4M numbers serialises through CDP and OOM-kills the browser (exit 137). That is
    // how the first attempt at this measurement died.
    const b64 = fs.readFileSync(src).toString('base64');
    const page = await browser.newPage();
    try {
      await page.goto(`${origin}/index.html`, { waitUntil: 'load' });
      // The loser of this race must be CLEARED, not just ignored: a pending timer keeps
      // node's event loop alive, so without this the process sat around for the full
      // JOB_TIMEOUT_MS after finishing its work (measured: 6s of render, 3m01s of exit).
      let timer;
      const r = await Promise.race([
        page.evaluate(async ([s, px, isGlb]) => {
          const bin = atob(s);
          const u = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
          return isGlb ? await window.renderGlb(u.buffer, px) : await window.renderStep(u.buffer, px);
        }, [b64, PX, /\.glb$/i.test(src)]),
        new Promise((_, rej) => { timer = setTimeout(() => rej(new Error(`render timed out after ${JOB_TIMEOUT_MS}ms`)), JOB_TIMEOUT_MS); }),
      ]).finally(() => clearTimeout(timer));
      const jpg = Buffer.from(r.dataUrl.split(',')[1], 'base64');
      if (jpg.length < 512) throw new Error('render produced a suspiciously small image');
      const tmp = `${dest}.${process.pid}.tmp`;
      fs.writeFileSync(tmp, jpg);
      fs.renameSync(tmp, dest);                                // atomic publish
      return { ok: true, init: r.init, parse: r.parse, render: r.render, meshes: r.meshes, bytes: jpg.length, wall: Date.now() - t0 };
    } finally {
      await page.close().catch(() => {});
    }
  }

  if (!serve) {
    try {
      const r = await render(args[0], args[1]);
      process.stdout.write(JSON.stringify(r) + '\n');
    } catch (e) {
      process.stdout.write(JSON.stringify({ ok: false, err: String(e && e.message || e).slice(0, 200) }) + '\n');
      process.exitCode = 1;
    }
    await shutdown(browser, srv);
    return;
  }

  const rl = readline.createInterface({ input: process.stdin });
  process.stdout.write(JSON.stringify({ ready: true, origin }) + '\n');
  for await (const line of rl) {
    const t = line.trim();
    if (!t) continue;
    let out;
    try {
      const job = JSON.parse(t);
      out = await render(job.src, job.dest);
    } catch (e) {
      out = { ok: false, err: String(e && e.message || e).slice(0, 200) };
    }
    process.stdout.write(JSON.stringify(out) + '\n');
  }
  await shutdown(browser, srv);
}

main().catch((e) => die(1, String(e && e.stack || e)));
