// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_copy_program.cjs -- T2436: the Windows program of the daily copy.
//
// The real assets/edablo-copy.cmd, filled in by the real utils/copyProgram.js, fetches from
// a server made here: everything once, only what is new the next day, on from a broken
// download, damaged and missing files, an unexpected name, 30 copies kept.
//
//   node frontend/scripts/test_copy_program.cjs        (PWSH=<command> for another PowerShell)
//
// Needs PowerShell for the second part; without it that part is SKIPPED, out loud. The
// scheduled task itself exists only on Windows and is not tested here.
const { spawn, spawnSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
let failed = 0;
const check = (name, ok, detail = '') => { console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : ` -- ${detail}`)); if (!ok) failed += 1; };
const template = fs.readFileSync(path.join(SRC, 'assets', 'edablo-copy.cmd'), 'utf8');
const code = fs.readFileSync(path.join(SRC, 'utils', 'copyProgram.js'), 'utf8')
  .replace(/^import .*$/m, "const source = '';").replace('export function', 'return function');
const programText = new Function(code)();
const TOKEN = ['edpat', '0123456789ab', 'S'.repeat(43)].join('_');   // a fake token, built so no secret scanner reads it as one
const fill = (server, extra = {}) => programText({ server, company: 'acme', token: TOKEN, hour: 20, ...extra }, template);

const text = fill('https://acme.example.com');
check('every placeholder is filled in', !/__[A-Z]+__/.test(text));
check('lines end the way cmd.exe needs, plain ASCII', !/[^\r]\n/.test(text) && /^[\x00-\x7f]*$/.test(text));  // eslint-disable-line no-control-regex
for (const [k, v] of [['server', "https://x'; calc"], ['company', "a'b"], ['token', 'a$b'], ['hour', '20; calc']]) {
  let threw = false;
  try { fill('https://acme.example.com', { [k]: v }); } catch { threw = true; }
  check(`a ${k} that could change the script is refused`, threw);
}

const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const state = { copy: null, body: Buffer.alloc(0), files: {}, cutAt: 0, log: [] };
const server = http.createServer((req, res) => {
  state.log.push(`${req.url}${req.headers.range ? ' ' + req.headers.range : ''}`);
  if (req.headers.authorization !== `Bearer ${TOKEN}`) { res.writeHead(401); return res.end(); }
  const json = (o) => { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (req.url === '/api/copies/ready') return json({ copy: state.copy });
  if (req.url.endsWith('/attachments')) return json({ names: Object.keys(state.files) });
  if (req.url.endsWith('/file')) {
    const from = Number((req.headers.range || 'bytes=0-').match(/\d+/)[0]);
    const part = state.body.subarray(from);
    res.writeHead(from ? 206 : 200, { 'Content-Length': part.length });
    if (state.cutAt) { res.write(part.subarray(0, state.cutAt), () => res.destroy()); state.cutAt = 0; return undefined; }
    return res.end(part);
  }
  const file = state.files[decodeURIComponent(req.url.split('/').pop())];
  if (!file) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Length': file.length });
  return res.end(file);
});
const day = (n, body) => { state.body = body; state.copy = { id: n, name: `edablo-acme-2027-01-${String(n).padStart(2, '0')}-2000.zip.age`, size: body.length, sha256: sha(body), key: 'abcd1234' }; };

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'edablo-copy-'));
  const IMAGE = 'mcr.microsoft.com/powershell:lts-debian-12';
  const own = process.env.PWSH || (spawnSync('pwsh', ['-v']).status === 0 ? 'pwsh' : null);
  const docker = !own && spawnSync('docker', ['image', 'inspect', IMAGE]).status === 0;
  if (!own && !docker) { console.log('SKIP the program itself: no PowerShell here'); process.exit(failed ? 1 : 0); }
  const run = () => new Promise((done) => {
    state.log = [];
    const args = ['-NoProfile', '-NonInteractive', '-File', path.join(dir, 'edablo-copy.ps1'), '-Fetch'];
    const p = own ? spawn(own, args) : spawn('docker', ['run', '--rm', '--network=host', '-u', `${process.getuid()}:${process.getgid()}`,
      '-e', 'HOME=/tmp', '-v', `${dir}:${dir}`, IMAGE, 'pwsh', ...args]);
    let out = '';
    p.stdout.on('data', (d) => { out += d; }); p.stderr.on('data', (d) => { out += d; });
    p.on('close', (exit) => done({ exit, out }));
  });
  try {
    await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
    const folder = path.join(dir, 'kopie żółte');
    fs.writeFileSync(path.join(dir, 'edablo-copy.ps1'), fill(`http://127.0.0.1:${server.address().port}`));
    fs.writeFileSync(path.join(dir, 'folder.txt'), `\ufeff${folder}\r\n`);
    const has = (...p) => fs.existsSync(path.join(folder, ...p));
    const read = (...p) => fs.readFileSync(path.join(folder, ...p));

    let r = await run();
    check('no copy yet is not an error', r.exit === 0, r.out);

    day(1, crypto.randomBytes(3_000_000));
    state.files = { 'a_1.pdf': crypto.randomBytes(200_000), 'b_2.txt': Buffer.from('b') };
    r = await run();
    check('the first day: the copy and every attachment', r.exit === 0 && read(state.copy.name).equals(state.body)
      && read('files-abcd1234', 'a_1.pdf.age').equals(state.files['a_1.pdf']) && has('files-abcd1234', 'b_2.txt.age'), r.out);
    check('the copy comes last', state.log.at(-1) === '/api/copies/1/file', state.log.join(' '));
    r = await run();
    check('the same copy is not downloaded twice', r.exit === 0 && state.log.length === 1, state.log.join(' '));

    day(2, crypto.randomBytes(2_000_000));
    state.files = { ...state.files, 'c_3.txt': Buffer.from('c'), '../evil': Buffer.from('x') };
    state.cutAt = 700_000;
    r = await run();
    check('a broken download is an error and no copy', r.exit === 1 && !has(state.copy.name), r.out);
    check('only the new attachment travelled, the odd name did not', state.log.filter((l) => /attachments\//.test(l)).join() === '/api/copies/2/attachments/c_3.txt', state.log.join(' '));
    r = await run();
    check('the next run goes on from there', r.exit === 0 && state.log.some((l) => /^\/api\/copies\/2\/file bytes=[1-9]/.test(l)) && read(state.copy.name).equals(state.body), state.log.join(' ') + r.out);

    day(3, Buffer.from('damaged'));
    state.copy.sha256 = sha('something else');
    r = await run();
    check('a damaged copy is thrown away', r.exit === 1 && !has(state.copy.name) && !has(`${state.copy.name}.part`), r.out);

    day(4, Buffer.from('four'));
    state.copy.name = '..\\..\\evil.zip.age';
    r = await run();
    check('a name that is a path is refused', r.exit === 1 && /Unexpected answer/.test(r.out), r.out);

    for (let i = 1; i <= 31; i += 1) fs.writeFileSync(path.join(folder, `edablo-acme-2026-11-${String(i).padStart(2, '0')}-2000.zip.age`), 'x');
    day(5, Buffer.from('five'));
    state.files = { 'gone_9.pdf': null, 'b_2.txt': Buffer.from('b') };
    r = await run();
    const kept = fs.readdirSync(folder).filter((n) => n.endsWith('.zip.age')).sort();
    check('an attachment missing on the server does not stop the copy', r.exit === 0 && /not available: 1/.test(r.out), r.out);
    check('the 30 newest copies stay', kept.length === 30 && kept.at(-1) === state.copy.name && kept[0] === 'edablo-acme-2026-11-05-2000.zip.age', kept.join(' '));
    check('attachments are never removed', has('files-abcd1234', 'a_1.pdf.age') && has('files-abcd1234', 'c_3.txt.age'));
  } finally { server.close(); fs.rmSync(dir, { recursive: true, force: true }); }
  console.log(failed ? `\nFAILED: ${failed}` : '\nALL PASS');
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
