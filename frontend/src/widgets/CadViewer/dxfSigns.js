// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/dxfSigns.js -- T2597: AutoCAD's special signs in DXF texts.
// three-dxf-viewer draws TEXT, MTEXT and dimension texts as written (it has a replace
// function it never calls), so "%%c20" stood on the drawing as letters.
//   %%c diameter   %%d degree   %%p plus-minus   %%% percent
//   %%u %%o %%k    underline / overline / strike on-off: the switch is not a letter
// The viewer's font has no U+2300 / U+2205, so a diameter sign written as the
// character itself came out as "?": both are drawn with "Ø" too.
const SIGNS = { c: 'Ø', d: '°', p: '±', '%': '%', u: '', o: '', k: '' };

export function acadSigns(text) {
  return String(text)
    .replace(/%%([%cdpuok])/gi, (_, k) => SIGNS[k.toLowerCase()])
    .replace(/[\u2300\u2205]/g, 'Ø');
}
