// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_copy_crypto.cjs -- T2436: what the server encrypts, the browser opens.
//
// backend/age_crypt.py is our own writer of the age format; age-encryption is the author's
// library. Each direction is checked, with the sizes where a chunked format breaks, and
// the key file goes through the real utils/copyKey.js.
//
//   node frontend/scripts/test_copy_crypto.cjs
const { spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

const ROOT = path.join(__dirname, '..', '..');
const CHUNK = 65536;
let failed = 0;
const check = (name, ok) => { console.log((ok ? 'PASS ' : 'FAIL ') + name); if (!ok) failed += 1; };

function py(code, args, input) {
  const r = spawnSync('python3', ['-c', `import sys; sys.path.insert(0, ${JSON.stringify(ROOT)})\n` +
    'from backend import age_crypt as a\n' + code, ...args], { input, maxBuffer: 1 << 28 });
  if (r.status !== 0) throw new Error(String(r.stderr));
  return r.stdout;
}

(async () => {
  // .js in a package without "type": "module" is CommonJS for node, so a copy named .mjs is loaded.
  const tmp = path.join(__dirname, '..', 'node_modules', `.t2436-copyKey-${process.pid}.mjs`);
  fs.copyFileSync(path.join(__dirname, '..', 'src', 'utils', 'copyKey.js'), tmp);
  try {
    const { newKey, keyFileText, readKeyFile, openSample, openCopy } = await import(pathToFileURL(tmp).href);
    const age = await import('age-encryption');
    const key = await newKey();
    const text = keyFileText(key, 'acme');
    check('the key file gives the key back', readKeyFile(text) === key.identity);
    check('a file without a key gives null', readKeyFile('hello\r\n# AGE-SECRET-KEY-1ABC') === null);
    for (const n of [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK, 1_000_003]) {
      const data = Buffer.alloc(n, 'edablo \u0142');
      const enc = py('w = a.AgeWriter(sys.stdout.buffer, sys.argv[1]); w.write(sys.stdin.buffer.read()); w.close()', [key.recipient], data);
      const out = await new Response(await openCopy(key.identity, new Blob([enc]))).arrayBuffer();
      check(`server -> browser, ${n} bytes`, Buffer.from(out).equals(data));
    }
    const sample = py('w = a.AgeWriter(sys.stdout.buffer, sys.argv[1]); w.write(b"answer"); w.close()', [key.recipient]).toString('base64');
    check('the sample opens', await openSample(key.identity, sample) === 'answer');
    check('another key does not open it', await openSample((await newKey()).identity, sample).then(() => false, () => true));
    const e = new age.Encrypter();
    e.addRecipient(key.recipient);
    const big = Buffer.alloc(200_000, 'x');
    const back = py('[sys.stdout.buffer.write(c) for c in a.decrypt(sys.stdin.buffer, sys.argv[1])]', [key.identity], Buffer.from(await e.encrypt(big)));
    check('browser library -> server reader', back.equals(big));
    // stage 3: the opened copy goes back in parts; the real sendStream, without its imports
    const up = path.join(__dirname, '..', 'node_modules', `.t2436-copyUpload-${process.pid}.mjs`);
    const code = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'copyUpload.js'), 'utf8');
    // apiFetch answers what the test says; resolveErrPayload is the real one, with a stand-in for i18next
    const client = fs.readFileSync(path.join(__dirname, '..', 'src', 'api', 'client.js'), 'utf8');
    const resolver = client.match(/^export function resolveErrPayload[\s\S]*?^}/m)[0].replace('export ', '');
    fs.writeFileSync(up, `const i18next = { t: (k, o) => k === 'errors.copy_restore_missing' ? 'translated' : o.defaultValue };
      const apiFetch = async () => globalThis.t2658Answer;
      ${resolver}\n${code.replace(/^import .*$/gm, '')}\nexport { sendPart };`);
    try {
      const { sendStream, sendPart } = await import(pathToFileURL(up).href);
      const refused = async (status, body) => {
        globalThis.t2658Answer = new Response(body, { status });
        return sendPart('/x', new Uint8Array(1)).then(() => 'sent', e => e.message);
      };
      check('a refused part: a coded answer is its sentence', await refused(404, '{"detail":{"code":"copy_restore_missing","params":{}}}') === 'translated');
      check('a refused part: a plain sentence stays', await refused(409, '{"detail":"Busy"}') === 'Busy');
      check('a refused part: no words = the status', await refused(404, '<html>') === 'HTTP 404' && await refused(404, 'null') === 'HTTP 404');
      for (const n of [0, 1, 999, 1000, 1001, 5000, 200_003]) {
        const data = Buffer.from(Array.from({ length: n }, (_, i) => i % 251));
        const got = [];
        const size = await sendStream(new Blob([data]).stream(), 1000, async (offset, bytes) => { got.push([offset, Buffer.from(bytes)]); });
        check(`parts of ${n} bytes, in order and whole`, size === n && Buffer.concat(got.map(g => g[1])).equals(data)
          && got.every(([o, b], i) => o === i * 1000 && b.length <= 1000));
      }
    } finally { fs.rmSync(up, { force: true }); }
    check('the private key is in no upload', !/(sendPart|apiPost|apiFetch)\([^;]*identity/.test(code));
    const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'CopyKeyPanel.jsx'), 'utf8');
    const sent = [...src.matchAll(/apiPost\(([^;]*)\);/g)].map(m => m[1]).join(' ');
    check('the private key is in no request', sent.includes('recipient') && !/identity|made\.text|\btext\b/.test(sent));
  } finally { fs.rmSync(tmp, { force: true }); }
  console.log(failed ? `\nFAILED: ${failed}` : '\nALL PASS');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
