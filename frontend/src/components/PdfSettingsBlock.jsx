// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PdfSettingsBlock.jsx
// The PDF export settings, as ONE control block used by every surface that can
// export: a page view (DisplayTabs -> Page actions), a section header
// (SectionHeaderCfg) and the record toolbar (OverlayToolbarSettings). T755 S2.
//
// Before this, each of the three had its own rows, its own defaults inlined at
// the call site and its own vocabulary, which is why they drifted: the section
// never got a file name, the record toolbar never got a title, and adding an
// option meant editing three inspectors. Now the rows exist once; a surface only
// says WHICH scope it is.
//
// Scope decides two things and nothing else:
//   'page'          the whole view. Title/file name inherit the view's name.
//   'section'       one section of a page. They inherit the section's name.
//   'recordSection' one section of a record -- the only scope that can choose
//                   whether the record's header block leads the printout (T315),
//                   because it is the only one where printing without it makes
//                   sense.
//   'record'        the whole record from the toolbar (T751). The header always
//                   leads, exactly as a page print does, so no row for it.
//
// `value` is the resolved object from utils/pdfConfig -- never a raw config --
// and `onChange` receives a PATCH of canonical keys. Persisting it is the host's
// job, the way OverlayToolbarSettings has always left persistence to the modal.
import { useEffect, useState } from 'react';
import { Seg, Toggle, RolePicker } from './widgetConfig/PanelPrimitives';
import PdfNameField from './PdfNameField';
import { getBrFields } from '../api/baserow';
import { CODE_KINDS } from '../utils/codeColumn';
import { HelpTip } from '../help/HelpText';   // T2151

// T2055: names a scanner's spec sheet uses -- same words as LabelSheetPopover.
const KIND_LABELS = { qr: 'QR code', code128: 'Code 128', ean13: 'EAN-13' };

// T2055 (the maintainer 2026-10-26): widget scope only. What the print BUTTON does is
// the designer's call: "PDF" (default) = one click to the preview; "PDF or
// labels" = the label popover, prefilled from the preset below. Stored under
// pdf.labels and resolved by utils/pdfConfig.pdfFromWidget.
function LabelPresetRows({ value, onChange, tableId, dense }) {
  const l = value || {};
  const set = (patch) => onChange?.({ ...l, ...patch });
  const [fields, setFields] = useState([]);
  useEffect(() => {
    if (!l.enabled || !tableId) return undefined;
    let alive = true;
    getBrFields(tableId)
      .then((r) => { if (alive) setFields(r?.fields ?? []); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [l.enabled, tableId]);

  const pad = dense ? 'px-3 ' : '';
  const sel = 'flex-1 min-w-0 h-7 px-1.5 rounded-lg border border-line bg-surface text-xs';
  const num = (key, label, min, max) => (
    <label className={pad + 'flex items-center justify-between gap-2 py-1 text-xs text-fg-2'}>
      <span>{label}</span>
      <input type="number" min={min} max={max} value={l[key] ?? ''} data-tap
        onChange={(e) => set({ [key]: Number(e.target.value) })}
        className="w-16 h-7 px-1.5 rounded-lg border border-line bg-surface text-xs text-right" />
    </label>
  );
  const fid = (f) => String(f?.id ?? '');
  const ftitle = (f) => String(f?.title || f?.name || f?.id || '');

  return (
    <>
      <Stack label="Print button" dense={dense} help="print.labelPreset"
        hint={l.enabled ? 'Click opens a menu: the table, or a sheet of labels set up below.' : 'Click opens the PDF preview directly.'}>
        <Seg value={l.enabled ? 'labels' : 'pdf'} onChange={(x) => set({ enabled: x === 'labels' })}
          options={[{ value: 'pdf', label: 'PDF' }, { value: 'labels', label: 'PDF or labels' }]} />
      </Stack>
      {l.enabled && (
        <>
          <label className={pad + 'flex items-center justify-between gap-2 py-1 text-xs text-fg-2'}>
            <span>Encode</span>
            <select value={l.codeFieldId || ''} data-tap className={sel}
              onChange={(e) => {
                const f = fields.find((x) => fid(x) === e.target.value);
                set({ codeFieldId: e.target.value, codeFieldLabel: f ? ftitle(f) : '' });
              }}>
              <option value="">Choose a column…</option>
              {l.codeFieldId && !fields.some((f) => fid(f) === l.codeFieldId) && (
                <option value={l.codeFieldId}>{l.codeFieldLabel || l.codeFieldId}</option>
              )}
              {fields.map((f) => <option key={fid(f)} value={fid(f)}>{ftitle(f)}</option>)}
            </select>
          </label>
          <label className={pad + 'flex items-center justify-between gap-2 py-1 text-xs text-fg-2'}>
            <span>Symbology</span>
            <select value={l.kind || 'qr'} data-tap className={sel} onChange={(e) => set({ kind: e.target.value })}>
              {CODE_KINDS.map((k) => <option key={k} value={k}>{KIND_LABELS[k] || k}</option>)}
            </select>
          </label>
          {num('cols', 'Across', 1, 12)}
          {num('wMm', 'Width (mm)', 10, 210)}
          {num('hMm', 'Height (mm)', 10, 297)}
          <label className={pad + 'flex items-center gap-2 py-1 text-xs text-fg-2'}>
            <input type="checkbox" checked={l.showText !== false} data-tap
              onChange={(e) => set({ showText: e.target.checked })} />
            <span>Print the value under the code</span>
          </label>
        </>
      )}
    </>
  );
}

const ORIENTATIONS = [
  { value: 'auto', label: 'Auto' },
  { value: 'portrait', label: 'Portrait' },
  { value: 'landscape', label: 'Landscape' },
];

// What an empty title / file name falls back to, per scope. Shown as the input's
// placeholder so "empty = inherit" is visible instead of being folklore.
const INHERITS = {
  page: 'view name',
  section: 'section name',
  recordSection: 'section name',
  record: 'record name',
  widget: 'widget name',      // T839: a single widget exported on its own
};

function Row({ label, children, dense }) {
  if (dense) {
    return (
      <div className="flex items-center justify-between gap-4 px-3 py-1.5">
        <span className="text-xs text-fg-2">{label}</span>
        {children}
      </div>
    );
  }
  return (
    <div className="flex items-center justify-between gap-3 py-1.5">
      <span className="text-xs text-fg-2">{label}</span>
      {children}
    </div>
  );
}

// A stacked row: label above a full-width control. Segmented controls and text
// inputs need the width, which a side-by-side row cannot give in the 264px
// toolbar popover.
function Stack({ label, hint, children, dense, help = null }) {
  return (
    <div className={dense ? 'px-3 py-1 space-y-1' : 'py-1 space-y-1'}>
      <span className="text-2xs text-fg-faint">{label}{help && <HelpTip id={help} />}</span>
      {children}
      {hint && <p className="text-2xs text-fg-faint leading-snug">{hint}</p>}
    </div>
  );
}

export default function PdfSettingsBlock({
  value, onChange, scope = 'page',
  dense = false,          // true inside the record-toolbar popover
  enabledLabel = 'Export PDF',
  // T763 S1: what the token menu can offer. tableId unlocks the record's fields;
  // names feed the preview line under each input.
  tableId = null,
  rowId = null,            // T763 S3: sample the preview on the record on screen
  names = null,
  inheritName = null,      // the section's / view's own name, for an empty field
  hideRoles = false,       // T853: the surrounding row already owns the role chip
  hideEnabled = false,     // T853: ...and the row already owns the on/off toggle
}) {
  const v = value || {};
  const set = (patch) => onChange?.(patch);
  const inherits = INHERITS[scope] || INHERITS.page;

  // T825: only this component knows WHICH name a scope inherits, so it composes
  // the {section} / {view} map instead of every host wiring a prop of its own --
  // which is exactly what failed: `names` was optional, nobody passed it, and the
  // file-name preview silently resolved those tokens to empty. A host that knows
  // better still wins; PdfNameField fills the rest from the page-actions store
  // and from the row on screen.
  const resolvedNames = {
    ...(names || {}),
    section: names?.section ?? ((scope === 'section' || scope === 'recordSection') ? inheritName : null),
    view: names?.view ?? (scope === 'page' ? inheritName : null),
    // T839: a widget-scope export inherits the WIDGET's name, and {widget} is the
    // token that says so explicitly.
    widget: names?.widget ?? (scope === 'widget' ? inheritName : null),
  };

  // T839: a widget export is N rows, so {record} can never resolve there -- and a
  // token with no value vanishes together with its separator, which would make
  // the preview promise a name the file never gets. Offer only what resolves.
  const nameTokens = scope === 'widget'
    ? ['{view}', '{widget}']
    : null;

  return (
    <div className={dense ? '' : 'space-y-1'}>
      {!hideEnabled && (
      <Row label={enabledLabel} dense={dense}>
        <Toggle checked={v.enabled === true} onChange={(on) => set({ enabled: on })} />
      </Row>
      )}

      {(v.enabled || hideEnabled) && (
        <div className={dense ? 'pb-1' : 'pl-3 space-y-1'}>
          {scope === 'recordSection' && (
            <Stack label="Record header" dense={dense}>
              <Seg value={v.header ? 'with' : 'without'} onChange={(x) => set({ header: x === 'with' })}
                options={[{ value: 'without', label: 'Section only' }, { value: 'with', label: 'With header' }]} />
            </Stack>
          )}

          <Stack label="Orientation" dense={dense}>
            <Seg value={v.orientation || 'auto'} onChange={(x) => set({ orientation: x })}
              options={ORIENTATIONS} />
          </Stack>

          <Row label="Colours" dense={dense}>
            <Toggle checked={v.colors !== false} onChange={(on) => set({ colors: on })} />
          </Row>

          {scope === 'widget' && (
            <LabelPresetRows value={v.labels} dense={dense} tableId={tableId}
              onChange={(labels) => set({ labels })} />
          )}

          {/* T824: who sees the export BUTTON on this surface. The same control
              and tri-state as every "Who can see this widget" gate (RolePicker,
              T1099; RolePermsChips before), writing the same {visibleTo, ownerOnly}
              keys into the pdf config -- canSeeByPerms then reads the resolved
              object as-is at each render site. Owner always sees; empty = all,
              so nothing changes for configs saved before this row existed.
              T853: `hideRoles` suppresses it where the SURROUNDING row already
              owns the picker (widget scope in InteractionsTab). The keys written
              are identical either way -- the row's picker is the same control in a
              different place, not a second setting. */}
          {!hideRoles && (
          // T1916: label above a full-width role field, not beside a badge.
          <div className={(dense ? 'px-3 ' : '') + 'py-1.5 space-y-1'}>
            <span className="block text-xs text-fg-2">Button visible to</span>
            <RolePicker variant="field" title="Who sees the export button"
              value={{ visibleTo: v.visibleTo, ownerOnly: v.ownerOnly }}
              onChange={(p) => set({ visibleTo: p.visibleTo, ownerOnly: p.ownerOnly })} />
          </div>
          )}

          {/* T763: no separate document-title field. The file name IS the title a
              PDF viewer shows (T736 stamps it), so two inputs meant maintaining one
              visible name twice -- the maintainer, 2026-07-31. `title` stays in the shape and
              in the API for anything already stored. */}
          <PdfNameField dense={dense} tableId={tableId} rowId={rowId} names={resolvedNames}
            inheritName={inheritName}
            inheritsRecord={scope === 'record'}
            allowTokens={nameTokens}
            label={'File name (empty = ' + inherits + ' + timestamp)'}
            placeholder={inherits}
            value={v.filename || ''} onChange={(x) => set({ filename: x })} />
        </div>
      )}
    </div>
  );
}
