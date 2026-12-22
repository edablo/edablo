// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/dxfEncoding.js -- T1971.
//
// three-dxf-viewer reads the drawing with fetch(...).text(), i.e. ALWAYS as UTF-8.
// A DXF older than AutoCAD 2007 (AC1021) is not UTF-8: its text is in the code page
// its header names in $DWGCODEPAGE (SolidWorks writes ANSI_1250 for a Polish
// drawing), so every "ę", "ś", "ó" arrived as U+FFFD and the title block read
// "NUMER CZ?CI". The geometry was fine -- only the bytes-to-text step was wrong.
//
// So the viewer decodes the file itself and hands the library a UTF-8 copy:
//   1. valid UTF-8 (pure ASCII, R2007+ files, anything already UTF-8) -> unchanged;
//   2. otherwise decode with the header's $DWGCODEPAGE (ANSI_xxxx -> windows-xxxx,
//      plus the four CJK pages), falling back to windows-1252, the DXF default.
// The header is read from a latin1 view of the first bytes: group codes, variable
// names and the code page value are plain ASCII in every encoding DXF uses.

const CJK = { ANSI_932: 'shift_jis', ANSI_936: 'gbk', ANSI_949: 'euc-kr', ANSI_950: 'big5' };

/** The TextDecoder label for a $DWGCODEPAGE value, or null when unknown. */
export function encodingForCodepage(cp) {
  const v = String(cp || '').trim().toUpperCase();
  if (CJK[v]) return CJK[v];
  const m = /^ANSI_(\d{3,4})$/.exec(v);
  if (m && (m[1] === '874' || /^125\d$/.test(m[1]))) return 'windows-' + m[1];
  if (v === 'DOS866') return 'ibm866';
  return null;
}

/** $DWGCODEPAGE from the header section, read from a latin1 string. */
export function headerCodepage(latin1) {
  const head = latin1.slice(0, 200000);   // the HEADER section sits at the start
  const m = /\$DWGCODEPAGE\s*\r?\n\s*3\s*\r?\n([^\r\n]*)/.exec(head);
  return m ? m[1].trim() : null;
}

/** Decode a DXF's bytes to a JS string, honouring $DWGCODEPAGE (see top). */
export function decodeDxfBytes(bytes) {
  const u8 = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  try {
    return { text: new TextDecoder('utf-8', { fatal: true }).decode(u8), encoding: 'utf-8' };
  } catch { /* not UTF-8: fall through to the header's code page */ }
  const latin1 = new TextDecoder('latin1').decode(u8.subarray(0, 200000));
  const label = encodingForCodepage(headerCodepage(latin1)) || 'windows-1252';
  let dec;
  try { dec = new TextDecoder(label); } catch { dec = new TextDecoder('windows-1252'); }
  return { text: dec.decode(u8), encoding: dec.encoding };
}
