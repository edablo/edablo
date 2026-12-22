#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1530 S2 -- the print-time label form, and the guard that its defaults do not
 * drift away from the painter that has to honour them.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
const ROOT = path.join(__dirname, '..', '..');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(SRC, 'utils', 'labelSheet.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { labelsForPrint, labelFieldOptions, LABEL_DEFAULTS } = box;

ok('it returns a plain value, not a proxy that agrees with everything',
   labelsForPrint(null) === null, String(labelsForPrint(null)));

// ── when nothing is asked for, nothing is sent ──────────────────────────────
ok('no form means no labels', labelsForPrint(null) === null, '');
ok('printing the TABLE means no labels', labelsForPrint({ mode: 'table' }) === null, '');
ok('asking for labels WITHOUT choosing a field sends nothing',
   labelsForPrint({ mode: 'labels' }) === null,
   'a half-made choice must not reach the server as a sheet with no content');

// ── when it is asked for ────────────────────────────────────────────────────
{
  const v = labelsForPrint({ mode: 'labels', codeFieldId: 'f7' });
  ok('a chosen field makes a sheet', v && v.on === true && v.codeFieldId === 'f7', JSON.stringify(v));
  ok('and untouched dimensions fall back to the defaults',
     v.cols === LABEL_DEFAULTS.cols && v.wMm === LABEL_DEFAULTS.wMm, JSON.stringify(v));
  ok('the caption is on unless switched off', v.showText === true, '');
}
{
  const v = labelsForPrint({ mode: 'labels', codeFieldId: 'f7', cols: 4, wMm: 50, showText: false });
  ok('chosen dimensions travel', v.cols === 4 && v.wMm === 50, JSON.stringify(v));
  ok('and the caption can be switched off', v.showText === false, '');
}
{
  // Deliberately NOT clamped here: the painter clamps, and a second clamp on this
  // side would be a second truth that drifts.
  const v = labelsForPrint({ mode: 'labels', codeFieldId: 'f7', cols: 900 });
  ok('a nonsense value is passed through, not silently corrected here',
     v.cols === 900, 'backend/pdf_labels.py clamps -- two clamps would be two truths');
}

// ── the symbology, which is not a dimension ─────────────────────────────────
{
  // T1530: the sheet and the screen column are drawn by ONE renderer, so a sheet
  // that forgets the symbology prints QR for a column the reader set to Code 128
  // -- paper and screen disagreeing silently, the single thing assumption Z2 was
  // adopted to prevent.
  const d = labelsForPrint({ mode: 'labels', codeFieldId: 'f7' });
  ok('an untouched form asks for QR', d.kind === 'qr', JSON.stringify(d));
  const c = labelsForPrint({ mode: 'labels', codeFieldId: 'f7', kind: 'code128' });
  ok('a chosen symbology travels to the painter', c.kind === 'code128', JSON.stringify(c));
  const junk = labelsForPrint({ mode: 'labels', codeFieldId: 'f7', kind: 'datamatrix' });
  ok('a symbology the server cannot draw falls back to QR rather than reaching it',
     junk.kind === 'qr', 'the painter would answer every row with an error, which reads as broken data');
}

// ── field list ──────────────────────────────────────────────────────────────
{
  const opts = labelFieldOptions([{ id: 'a', label: 'A' }, { id: 'b' }, null, { label: 'no id' }]);
  ok('only columns with an id AND a label are offered', opts.length === 1 && opts[0].v === 'a',
     JSON.stringify(opts));
}

// ── the drift guard ─────────────────────────────────────────────────────────
// The form's idea of "untouched" must match the painter's, or an unchanged form
// prints a sheet nobody asked for. Read the painter rather than trusting memory.
{
  const py = fs.readFileSync(path.join(ROOT, 'backend', 'pdf_labels.py'), 'utf8');
  const m = py.match(/DEFAULTS\s*=\s*\{([^}]*)\}/);
  ok('the painter still declares DEFAULTS where this test looks', !!m, 'backend/pdf_labels.py');
  if (m) {
    const back = {};
    for (const pair of m[1].split(',')) {
      const kv = pair.split(':');
      if (kv.length !== 2) continue;
      const k = kv[0].trim().replace(/['"]/g, '');
      const raw = kv[1].trim();
      if (!k) continue;
      back[k] = raw === 'True' ? true : raw === 'False' ? false : Number(raw);
    }
    for (const k of Object.keys(LABEL_DEFAULTS)) {
      ok(`default '${k}' agrees with the painter`, back[k] === LABEL_DEFAULTS[k],
         `front ${JSON.stringify(LABEL_DEFAULTS[k])} vs painter ${JSON.stringify(back[k])}`);
    }
  }
}

// ── T2055: the designer's print-button mode (pdf.labels) ─────────────────────
{
  const pc = loadModule(path.join(SRC, 'utils', 'pdfConfig.js'));
  ok('pdfConfig loaded', !pc.__error, pc.__error || '');
  const { pdfFromWidget, labelFormFromPreset } = pc;
  const old = pdfFromWidget({ pdf: { enabled: true } });
  ok('a table saved before the key existed prints straight to PDF (labels off)',
     old.labels && old.labels.enabled === false, JSON.stringify(old.labels));
  ok('and an untouched preset carries the painter defaults',
     old.labels.cols === LABEL_DEFAULTS.cols && old.labels.wMm === LABEL_DEFAULTS.wMm && old.labels.kind === 'qr',
     JSON.stringify(old.labels));
  const on = pdfFromWidget({ pdf: { enabled: true, labels: { enabled: true, codeFieldId: 'field_9', kind: 'code128', cols: 2 } } });
  ok('a designer preset is read back whole', on.labels.enabled === true && on.labels.codeFieldId === 'field_9'
     && on.labels.kind === 'code128' && on.labels.cols === 2, JSON.stringify(on.labels));
  const keep = { ...pdfFromWidget({ pdf: { labels: { enabled: true, codeFieldId: 'field_9' } } }), colors: false };
  ok('a write site spreading the resolved object keeps the preset',
     keep.labels.enabled === true && keep.labels.codeFieldId === 'field_9', JSON.stringify(keep));
  ok('an unknown symbology resolves to QR', pdfFromWidget({ pdf: { labels: { kind: 'aztec' } } }).labels.kind === 'qr', '');
  const form = labelFormFromPreset({ enabled: true, codeFieldId: 'field_9', cols: 4 });
  const sent = labelsForPrint(form);
  ok('the prefilled popover form prints labels without the reader touching it',
     sent && sent.on === true && sent.codeFieldId === 'field_9' && sent.cols === 4, JSON.stringify(sent));
  ok('a preset with no column opens the popover on "Print table"', labelFormFromPreset({ enabled: true }).mode === 'table', '');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
