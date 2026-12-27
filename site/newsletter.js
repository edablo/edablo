// Written by site/build.py from frontend/src/utils/formProof.js and site/newsletter.src.js.
// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formProof.js -- T2638: the browser's half of backend/public_form_guard.py.
// Finds a number whose SHA-256 together with the challenge's id starts with the asked
// number of zero bits. Own SHA-256, because crypto.subtle does not exist on a page
// served over plain http (a self-hosted panel in an office), and one block is enough:
// "<22-character id>:<number>" is always shorter than 56 bytes.

const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);
const W = new Uint32Array(64);

// The first 32 bits of SHA-256 of an ASCII text of at most 55 characters.
export function sha256Head(text) {
  W.fill(0, 0, 16);
  const n = text.length;
  for (let i = 0; i < n; i++) W[i >> 2] |= text.charCodeAt(i) << (24 - (i % 4) * 8);
  W[n >> 2] |= 0x80 << (24 - (n % 4) * 8);
  W[15] = n * 8;
  for (let i = 16; i < 64; i++) {
    const x = W[i - 15], y = W[i - 2];
    W[i] = W[i - 16] + W[i - 7]
      + ((x >>> 7 | x << 25) ^ (x >>> 18 | x << 14) ^ (x >>> 3))
      + ((y >>> 17 | y << 15) ^ (y >>> 19 | y << 13) ^ (y >>> 10));
  }
  let a = 0x6a09e667, b = 0xbb67ae85, c = 0x3c6ef372, d = 0xa54ff53a;
  let e = 0x510e527f, f = 0x9b05688c, g = 0x1f83d9ab, h = 0x5be0cd19;
  for (let i = 0; i < 64; i++) {
    const t1 = (h + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7))
      + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
    const t2 = (((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10))
      + ((a & b) ^ (a & c) ^ (b & c))) | 0;
    h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
  }
  return (a + 0x6a09e667) >>> 0;
}

const pause = (ms) => new Promise(done => setTimeout(done, ms));

// In slices of a few milliseconds, so typing never waits for it, on a slow phone either.
async function solve(id, bits) {
  for (let n = 0; ;) {
    const until = Date.now() + 8;
    while (Date.now() < until) {
      for (let i = 0; i < 200; i++, n++) {
        if (sha256Head(`${id}:${n}`) >>> (32 - bits) === 0) return n;
      }
    }
    await pause(0);
  }
}

// One open form. `first` came with the form, `renew()` fetches the next challenge.
// A challenge is solved in the background as soon as it is here, and `withProof` waits
// out the rest of the minimum time. One that ran out (a page left open over lunch) is
// replaced before anything is sent, so the visitor never sees it.
export function createProofs(first, renew) {
  let current = null;
  const start = (guard) => {
    const mine = { ends: 0 };
    mine.proof = Promise.resolve(guard).then(async (g) => {
      const ready = Date.now() + g.waitMs;
      mine.ends = Date.now() + g.ttlMs - 60000;
      const n = await solve(g.challenge.split('.')[0], g.bits);
      await pause(Math.max(0, ready - Date.now()));
      return `${g.challenge};${n}`;
    });
    mine.proof.catch(() => { if (current === mine) current = null; });   // the next try asks again
    current = mine;
    return mine;
  };
  const get = async () => {
    let mine = current || start(renew());
    let proof = await mine.proof;
    if (Date.now() >= mine.ends) {
      mine = current && current !== mine ? current : start(renew());
      proof = await mine.proof;
    }
    return [mine, proof];
  };
  if (first) start(first);
  // `spends`: a submit uses the challenge up whatever the answer is; a file does not.
  return async function withProof(send, spends) {
    for (let again = false; ; again = true) {
      const [mine, proof] = await get();
      let next = spends;
      try {
        const res = await send(proof);
        if (res?.canRepeat === false) { next = false; if (current === mine) current = null; }   // the link is used up
        return res;
      } catch (err) {
        const refused = err?.code === 'public_form_refused';
        next = spends || refused;
        if (!refused || again) throw err;
      } finally {
        if (next && current === mine) start(renew());
      }
    }
  };
}

// SPDX-License-Identifier: AGPL-3.0-or-later
// The sign-up field of the newsletter (T2641). site/build.py puts utils/formProof.js of the panel in
// front of this and writes both as newsletter.js, only while NEWSLETTER is on.
// Nothing is asked of the server before somebody clicks into the field.
const form = document.getElementById('newsletter-form');
const status = document.getElementById('newsletter-status');
const button = form.querySelector('button');
const SAYS = {
  newsletter_address: 'Please check the address. It should look like name@example.com.',
  public_form_full: 'Many people signed up today. Please try again tomorrow.',
};

async function ask(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(), { code: data.detail?.code });
  return data;
}

const challenge = () => ask('/newsletter/challenge');
let withProof = null;
const begin = () => { withProof ||= createProofs(challenge(), challenge); };

form.addEventListener('focusin', begin, { once: true });
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  begin();
  button.disabled = true;
  status.textContent = 'One moment...';
  const { email, info } = form.elements;
  try {
    await withProof(async (proof) => {
      await ask('/newsletter/sign-up', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.value, info: info.value, proof }),
      });
      return { canRepeat: false };
    }, true);
    status.textContent = 'Almost done. Open the link in our mail and press the button there. '
      + 'If nothing comes, look in the spam folder, or you are on the list already.';
    form.hidden = true;
  } catch (err) {
    status.textContent = SAYS[err.code] || 'That did not work. Please try again in a minute.';
    button.disabled = false;
    if (err.code === 'newsletter_address') email.focus();
  }
});
