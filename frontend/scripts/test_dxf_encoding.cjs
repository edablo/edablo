// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_dxf_encoding.cjs -- T1971.
// The DXF preview decodes the drawing itself (widgets/CadViewer/dxfEncoding.js):
// UTF-8 when the bytes are valid UTF-8, else the header's $DWGCODEPAGE. Imports the
// REAL module and feeds it bytes shaped like the reported SolidWorks file.
const path = require('path');
const { pathToFileURL } = require('url');
let pass = 0, fail = 0;
const ok = (n, c, d) => { if (c) { pass++; console.log('PASS  ' + n); } else { fail++; console.log('FAIL  ' + n + (d === undefined ? '' : '  => ' + JSON.stringify(d))); } };

const header = (cp) => `  0\nSECTION\n  2\nHEADER\n  9\n$ACADVER\n  1\nAC1015\n  9\n$DWGCODEPAGE\n  3\n${cp}\n  0\nENDSEC\n`;
const cp1250 = (s) => Buffer.from([...s].map((ch) => ({ 'Ę': 0xCA, 'Ś': 0x8C, 'Ć': 0xC6, 'ó': 0xF3, 'ł': 0xB3, 'ę': 0xEA, 'ś': 0x9C, 'ć': 0xE6 }[ch] ?? ch.charCodeAt(0))));

(async () => {
  const m = await import(pathToFileURL(path.join(__dirname, '..', 'src', 'widgets', 'CadViewer', 'dxfEncoding.js')).href);
  ok('ANSI_1250 -> windows-1250', m.encodingForCodepage('ANSI_1250') === 'windows-1250');
  ok('ANSI_1252 -> windows-1252', m.encodingForCodepage('ansi_1252') === 'windows-1252');
  ok('ANSI_936 -> gbk', m.encodingForCodepage('ANSI_936') === 'gbk');
  ok('unknown page -> null (caller falls back)', m.encodingForCodepage('FOO') === null);
  ok('header code page found', m.headerCodepage(header('ANSI_1250')) === 'ANSI_1250');
  ok('CRLF header code page found', m.headerCodepage(header('ANSI_1250').replace(/\n/g, '\r\n')) === 'ANSI_1250');

  const body = '  0\nTEXT\n  1\nNUMER CZĘŚCI\n  0\nTEXT\n  1\nTolerancje ogólne\n  0\nTEXT\n  1\nWykonał\n';
  const bytes = Buffer.concat([Buffer.from(header('ANSI_1250'), 'latin1'), cp1250(body)]);
  const naive = new TextDecoder('utf-8').decode(bytes);
  ok('control: plain UTF-8 decoding produces replacement chars (the bug)', /�/.test(naive));
  const r = m.decodeDxfBytes(bytes);
  ok('cp1250 file decoded with windows-1250', r.encoding === 'windows-1250', r.encoding);
  ok('Polish text intact: NUMER CZĘŚCI / ogólne / Wykonał', /NUMER CZĘŚCI/.test(r.text) && /ogólne/.test(r.text) && /Wykonał/.test(r.text) && !/�/.test(r.text));

  const utf = Buffer.from(header('ANSI_1250') + '  0\nTEXT\n  1\nILOŚĆ\n', 'utf8');
  const r2 = m.decodeDxfBytes(utf);
  ok('valid UTF-8 file (R2007+) left as UTF-8 even if the header names a code page', r2.encoding === 'utf-8' && /ILOŚĆ/.test(r2.text));
  const ascii = Buffer.from('  0\nSECTION\n  2\nENTITIES\n  0\nLINE\n', 'ascii');
  ok('pure ASCII file without $DWGCODEPAGE unchanged', m.decodeDxfBytes(ascii).text === ascii.toString());
  const noHdr = cp1250('  0\nTEXT\n  1\nó\n');
  ok('no header + non-UTF-8 bytes -> windows-1252 default, no throw', m.decodeDxfBytes(noHdr).encoding === 'windows-1252');
  // The preview's font must HAVE the glyphs: three.js draws '?' for a missing one
  // (FontLoader: glyphs[char] || glyphs['?']) -- helvetiker had not one Polish letter.
  const font = require(path.join(__dirname, '..', 'src', 'widgets', 'CadViewer', 'helvetiker_regular.typeface.json'));
  const missing = [...'ĄĆĘŁŃÓŚŹŻąćęłńóśźżÄÖÜäöüßČŠŽčšžĚŘŮěřů°±×Ø'].filter((c) => !font.glyphs[c]);
  ok('DXF font has every Polish / Czech / German letter and °±×Ø', missing.length === 0, missing.join(''));
  ok('original ASCII glyphs untouched (a, H, ?)', font.glyphs.a.ha === 794 && !!font.glyphs.H && !!font.glyphs['?']);
  ok('added glyphs carry a non-empty outline and advance', ['ę', 'Ś', 'ł'].every((c) => font.glyphs[c].ha > 0 && /^m /.test(font.glyphs[c].o)));
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
