// SPDX-License-Identifier: AGPL-3.0-or-later
// T2385: which <img> address a picture from another website gets. Extracts the REAL functions.
const fs = require('fs');
const src = fs.readFileSync(__dirname + '/../src/utils/imageDomains.js', 'utf8');
const grab = (name) => { const m = src.match(new RegExp('export function ' + name + '[\\s\\S]*?\\n}\\n')); if (!m) throw new Error('missing ' + name); return m[0].replace('export ', ''); };
const { hostAllowed, proxiedImageSrc } = new Function(grab('hostAllowed') + grab('proxiedImageSrc') + 'return { hostAllowed, proxiedImageSrc };')();
let p = 0, f = 0;
const eq = (l, a, b) => { const ok = JSON.stringify(a) === JSON.stringify(b); ok ? p++ : f++; console.log((ok ? 'PASS  ' : 'FAIL  ') + l + (ok ? '' : '  => ' + JSON.stringify(a))); };
const D = ['cdn.example.com'];
eq('listed host goes through the proxy', proxiedImageSrc('https://cdn.example.com/a.png', D), '/api/image-proxy?url=' + encodeURIComponent('https://cdn.example.com/a.png'));
eq('a subdomain too', proxiedImageSrc('https://x.cdn.example.com/a.png', D).startsWith('/api/image-proxy'), true);
eq('another host is left as it is', proxiedImageSrc('https://other.com/a.png', D), 'https://other.com/a.png');
eq('a look-alike host is not listed', hostAllowed('evilcdn.example.com', D), false);
eq('an uploaded file address is untouched', proxiedImageSrc('/api/file?name=a.png', D), '/api/file?name=a.png');
eq('an empty list changes nothing', proxiedImageSrc('https://cdn.example.com/a.png', []), 'https://cdn.example.com/a.png');
eq('garbage stays garbage', proxiedImageSrc('https://', D), 'https://');
console.log(`${p} passed, ${f} failed`); process.exit(f ? 1 : 0);
