// SPDX-License-Identifier: AGPL-3.0-or-later
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Printer, Loader2 } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import { HelpNote } from '../../help/HelpText';   // T1530 DoD p.15
import useEscapeKey from '../../hooks/useEscapeKey';
import { LABEL_DEFAULTS, DEFAULT_KIND, labelsForPrint, labelFieldOptions } from '../../utils/labelSheet';
import { CODE_KINDS } from '../../utils/codeColumn';
import { labelFormFromPreset } from '../../utils/pdfConfig';   // T2055

/**
 * T1530 S2: the print-time choice between the view and a sheet of labels.
 *
 * the maintainer's decision 2026-09-12: the choice is made AT PRINT TIME, not saved on the
 * widget. A warehouse prints stickers today and the same table normally tomorrow,
 * without going into the config to switch a mode back.
 *
 * It is not an entry in the export menu, deliberately: PDF used to live there and
 * was moved out under T839 because it ran a second renderer. Putting a printing
 * choice back into that menu would undo a decision, not extend one.
 *
 * The cost of this shape, said plainly rather than hidden: a plain PDF now takes
 * two clicks instead of one. "Print table" is the first and primary action in the
 * panel for exactly that reason.
 */
// The names on a scanner's spec sheet, not the wire values.
const KIND_LABELS = { code128: 'Code 128', ean13: 'EAN-13' };   // qr: translated at call time (labelSheet.qr)

// T2055 (the maintainer 2026-10-26): the DESIGNER now decides what this button does
// (pdf.labels.enabled, utils/pdfConfig). Off -- the default, and every table saved
// before the key existed -- the button prints the view in one click, exactly like
// every other export button; the popover above is not mounted at all. On -- the
// popover opens PREFILLED from the designer's preset, still editable for one
// print. This supersedes the 2026-09-12 note above about the choice being made
// only at print time; the two-click cost it describes now applies only where a
// designer asked for labels.
const numOf = (id) => String(id ?? '').replace(/^field_/, '');

export default function LabelSheetPopover({ columns = [], busy = false, onPrint, preset = null }) {
  const { t } = useTranslation('table');
  if (!preset?.enabled) {
    return (
      <button onClick={() => { if (!busy) onPrint?.(null); }} disabled={busy}
        title={t('labelSheet.exportPdf')} data-tap
        className={'p-1.5 rounded-lg transition-colors ' + (
          busy ? 'text-accent cursor-wait' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Printer size={14} />}
      </button>
    );
  }
  return <LabelChoice columns={columns} busy={busy} onPrint={onPrint} preset={preset} />;
}

function LabelChoice({ columns, busy, onPrint, preset }) {
  const { t } = useTranslation('table');
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const [form, setForm] = useState(() => {
    const p = labelFormFromPreset(preset);
    // The preset stores the designer's spelling ('field_N'); the options carry
    // the table's column ids. Same field by NUMBER -> use the column's spelling,
    // so the select shows it as chosen instead of "Choose a column…".
    const hit = (columns || []).find(c => c?.id != null && numOf(c.id) === numOf(p.codeFieldId));
    return { ...LABEL_DEFAULTS, kind: DEFAULT_KIND, ...p, codeFieldId: hit ? String(hit.id) : p.codeFieldId };
  });
  useEscapeKey(() => setOpen(false), open);

  // A preset column the view does not show still belongs in the list -- the
  // server fetches it for the sheet (pdf_labels.label_state).
  const base = labelFieldOptions(columns);
  const opts = (form.codeFieldId && !base.some(o => o.v === form.codeFieldId))
    ? [...base, { v: form.codeFieldId, l: preset?.codeFieldLabel || form.codeFieldId }]
    : base;
  const set = (patch) => setForm((p) => ({ ...p, ...patch }));
  const go = () => { setOpen(false); onPrint?.(labelsForPrint(form)); };

  const num = (key, label, min, max) => (
    <label className="flex items-center justify-between gap-2 text-xs text-fg-2">
      <span>{label}</span>
      <input type="number" min={min} max={max} value={form[key]} data-tap
        onChange={(e) => set({ [key]: Number(e.target.value) })}
        className="w-16 h-7 px-1.5 rounded-lg border border-line bg-surface text-xs text-right" />
    </label>
  );

  // `anchor` is NOT optional on SmartPortal. Without it the panel stays at the
  // off-screen position the portal uses to MEASURE -- measured at x=-9871 on the
  // deployed build: present in the DOM, readable, and unreachable by a click. A
  // probe asserting on TEXT finds the panel and reports success (mine did).
  return (
    <div className="relative" ref={btnRef}>
      <button onClick={() => { if (!busy) setOpen((p) => !p); }} disabled={busy}
        title={t('labelSheet.exportPdf')} data-tap
        className={'p-1.5 rounded-lg transition-colors ' + (
          busy ? 'text-accent cursor-wait'
            : open ? 'bg-accent-bg text-accent'
              : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Printer size={14} />}
      </button>
      {open && (
        <SmartPortal anchor={btnRef} onClose={() => setOpen(false)}>
          <div className="w-64 p-3 space-y-2 rounded-xl shadow-menu" style={{ background: 'var(--popover)' }}>
            <button onClick={() => { set({ mode: 'table' }); setOpen(false); onPrint?.(null); }}
              className="w-full h-8 rounded-lg bg-accent text-accent-fg text-xs font-medium" data-tap>
              {t('labelSheet.printTable')}
            </button>
            <div className="pt-1 text-2xs uppercase tracking-wide text-fg-faint">{t('labelSheet.orSheet')}</div>
            {/* T1530 DoD p.15. The gate refuses a help entry no screen points at:
                an explanation nobody can reach is not documentation. */}
            <HelpNote id="print.labelSheet" />
            <label className="flex items-center justify-between gap-2 text-xs text-fg-2">
              <span>{t('labelSheet.encode')}</span>
              <select value={form.codeFieldId} data-tap
                onChange={(e) => set({ codeFieldId: e.target.value, mode: 'labels' })}
                className="flex-1 min-w-0 h-7 px-1.5 rounded-lg border border-line bg-surface text-xs">
                <option value="">{t('labelSheet.chooseColumn')}</option>
                {opts.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
              </select>
            </label>
            {/* T1530: the server has drawn Code 128 and EAN-13 since `6411f350`,
                and until this select existed the sheet could only ask for QR --
                a printer of shelf labels had the symbology its scanners want
                sitting unreachable behind a default. */}
            <label className="flex items-center justify-between gap-2 text-xs text-fg-2">
              <span>{t('labelSheet.symbology')}</span>
              <select value={form.kind || DEFAULT_KIND} data-tap
                onChange={(e) => set({ kind: e.target.value })}
                className="flex-1 min-w-0 h-7 px-1.5 rounded-lg border border-line bg-surface text-xs">
                {CODE_KINDS.map((k) => <option key={k} value={k}>{k === 'qr' ? t('labelSheet.qr') : KIND_LABELS[k]}</option>)}
              </select>
            </label>
            {num('cols', t('labelSheet.across'), 1, 12)}
            {num('wMm', t('labelSheet.width'), 10, 210)}
            {num('hMm', t('labelSheet.height'), 10, 297)}
            <label className="flex items-center gap-2 text-xs text-fg-2">
              <input type="checkbox" checked={form.showText !== false} data-tap
                onChange={(e) => set({ showText: e.target.checked })} />
              <span>{t('labelSheet.showText')}</span>
            </label>
            <button onClick={go} disabled={!form.codeFieldId} data-tap
              className={'w-full h-8 rounded-lg text-xs font-medium border border-line '
                + (form.codeFieldId ? 'text-fg-2 hover:bg-surface-2' : 'text-fg-faint cursor-default')}
              title={form.codeFieldId ? '' : t('labelSheet.printLabelsHint')}>
              {t('labelSheet.printLabels')}
            </button>
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
