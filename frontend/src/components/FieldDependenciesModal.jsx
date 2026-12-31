// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FieldDependenciesModal.jsx — E12-display D3: "Show dependencies"
// Read-only popover-modal answering "where is this field used?" in two flat
// dimensions (NO graph, per the maintainer's decision):
//   (a) DATA  — Baserow's own dependency graph (what computes from this field,
//               what this field is computed from, link target). Rename-safe,
//               authoritative — we reuse Baserow's engine, no formula parsing.
//   (b) CONFIG — every panel-config usage of the field_XXXX token, located in
//               the sidebar tree (pages) or by table (record layouts / forms /
//               miniatures / raw views).
// Opened from ColumnSettingsPopover ("Field in database" section). Browse-gated
// server-side; the modal only renders. Escape + click-outside to close.
//
// D3-followup (2026-06-12):
//   · Internal nav stack: click any related field in "Used by" / "Computed from"
//     to drill into its own dependencies (breadcrumb "← prev" in the header).
//   · Toggle "Hide auto-display edges": link row fields auto-register a
//     dependency on the primary field they display — gets dense for primary /
//     formula fields. Button hides rows where row.type === 'linkrowfield'.
//   · Clickable config rows: page → navigate to page; record layout / form /
//     miniature → dispatch edablo:open-record-layouts; raw_view → /workspace/databases/<tid>.
import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import portal from '../utils/portal';
import { writeReveal } from '../utils/revealRow';
import useEscapeKey from '../hooks/useEscapeKey';
import { apiGet } from '../api/client';
import Spinner from './Spinner';
import { FieldTypeIcon } from '../utils/fieldTypeIcon';
import { Z } from '../constants';   // T1598: the layer scale
import {
  X, Workflow, Link2, AlertTriangle, ChevronLeft, ChevronRight, EyeOff, Eye, Crosshair,
  FileText, LayoutGrid, ClipboardList, Image, Database, Box, MousePointerClick,
} from 'lucide-react';

// Baserow Django model (ct.model) -> { label, uidt-for-icon }
const MODEL = {
  textfield:                 { label: 'Single line text', uidt: 'Text' },
  longtextfield:             { label: 'Long text',        uidt: 'LongText' },
  urlfield:                  { label: 'URL',              uidt: 'URL' },
  emailfield:                { label: 'Email',            uidt: 'Email' },
  phonenumberfield:          { label: 'Phone number',     uidt: 'PhoneNumber' },
  numberfield:               { label: 'Number',           uidt: 'Number' },
  ratingfield:               { label: 'Rating',           uidt: 'Rating' },
  durationfield:             { label: 'Duration',         uidt: 'Duration' },
  autonumberfield:           { label: 'Autonumber',       uidt: 'AutoNumber' },
  booleanfield:              { label: 'Boolean',          uidt: 'Boolean' },
  datefield:                 { label: 'Date',             uidt: 'Date' },
  singleselectfield:         { label: 'Single select',    uidt: 'SingleSelect' },
  multipleselectfield:       { label: 'Multiple select',  uidt: 'MultipleSelect' },
  filefield:                 { label: 'File',             uidt: 'Attachment' },
  linkrowfield:              { label: 'Link to table',    uidt: 'LinkToAnotherRecord' },
  formulafield:              { label: 'Formula',          uidt: 'Formula' },
  lookupfield:               { label: 'Lookup',           uidt: 'Lookup' },
  rollupfield:               { label: 'Rollup',           uidt: 'Rollup' },
  countfield:                { label: 'Count',            uidt: 'Count' },
  uuidfield:                 { label: 'UUID',             uidt: 'UUID' },
  createdonfield:            { label: 'Created on',       uidt: 'CreatedOn' },
  lastmodifiedfield:         { label: 'Last modified',    uidt: 'LastModifiedOn' },
  createdbyfield:            { label: 'Created by',       uidt: 'CreatedBy' },
  lastmodifiedbyfield:       { label: 'Last modified by', uidt: 'LastModifiedBy' },
  multiplecollaboratorsfield:{ label: 'Collaborators',    uidt: 'MultipleCollaborators' },
  passwordfield:             { label: 'Password',         uidt: 'Password' },
  buttonfield:               { label: 'Button',           uidt: 'Button' },
};
export const modelLabel = (m) => MODEL[m]?.label || (m || 'Field');
export const modelUidt  = (m) => MODEL[m]?.uidt || 'Text';

export const SOURCE_META = {
  page:             { label: 'Page',          Icon: FileText },
  record_layout:    { label: 'Record layout', Icon: LayoutGrid },
  record_form:      { label: 'Record form',   Icon: ClipboardList },
  record_miniature: { label: 'Miniature',     Icon: Image },
  raw_view:         { label: 'Raw view',      Icon: Database },
  // T1009 S6: the per-table row-click pin. Not a page and not an item inside a
  // collection -- it is a setting ON the table, which is why it reads "Table
  // setting" rather than naming a surface that does not exist.
  record_click:     { label: 'Table setting', Icon: MousePointerClick },
};

export function Chip({ children, color }) {
  return (
    <span className="text-2xs" style={{
      fontWeight: 600, padding: '1px 6px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
      border: '1px solid var(--line)', color: color || 'var(--fg-faint)',
      whiteSpace: 'nowrap', lineHeight: '15px',
    }}>{children}</span>
  );
}

// One related-field row (data dimension).
// onClick(row) — optional; when provided the row becomes a button that drills
// into that field's own dependencies.
// onLocate(row) — optional; shows a Crosshair icon button that fires
// edablo:scroll-to-column for that field (does NOT trigger drill-in).
export function FieldRow({ row, selfTableId, onClick, onLocate }) {
  const crossTable = row.table_id != null && selfTableId != null && row.table_id !== selfTableId;
  const clickable  = !!onClick && row.field_id != null && !row.broken;
  // T202 Faza B: the crosshair is SAME-TABLE only. A cross-table target lives in
  // a grid that is not mounted, so TableGrid's tableId guard drops the event and
  // the sessionStorage relay never fires -- the button looked live but did
  // nothing. Cross-table navigation is deliberately out of scope here.
  const locatable  = !!onLocate && row.field_id != null && !row.broken && !crossTable;

  const inner = (
    <>
      <span style={{ color: 'var(--fg-faint)', lineHeight: 0, flexShrink: 0 }}>
        {row.broken
          ? <AlertTriangle size={14} style={{ color: '#dc2626' }} />
          : <FieldTypeIcon uidt={modelUidt(row.type)} size={14} />}
      </span>
      <span className="truncate text-xs" style={{ color: 'var(--fg)', fontWeight: 500 }}>
        {row.name}
      </span>
      <span className="text-2xs" style={{ color: 'var(--fg-faint)', whiteSpace: 'nowrap' }}>
        {row.broken ? 'broken reference' : modelLabel(row.type)}
      </span>
      <span style={{ marginLeft: 'auto', display: 'flex', gap: 5, alignItems: 'center', flexShrink: 0 }}>
        {crossTable && row.table_name && <Chip>{row.table_name}</Chip>}
        {row.via && (
          <span title={`via link "${row.via.name}"`}
            className="text-2xs" style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: 'var(--fg-faint)' }}>
            <Link2 size={12} /> {row.via.name}
          </span>
        )}
        {locatable && (
          <button
            type="button"
            title="Scroll to this column in the grid"
            onClick={(e) => { e.stopPropagation(); onLocate(row); }}
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '1px 3px',
                     lineHeight: 0, color: 'var(--fg-faint)', borderRadius: 'calc(3px * var(--radius-factor, 1))', flexShrink: 0 }} /* edablo-lint-allow-radius (micro element below the control step) */
            className="hover:text-accent"
          >
            <Crosshair size={12} />
          </button>
        )}
        {clickable && <ChevronRight size={12} style={{ color: 'var(--fg-faint)' }} />}
      </span>
    </>
  );

  const sharedStyle = {
    display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
  };

  if (clickable) {
    return (
      <button type="button" onClick={() => onClick(row)} className="hover:bg-canvas"
        style={{ ...sharedStyle, width: '100%', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>
        {inner}
      </button>
    );
  }
  return <div style={sharedStyle} className="hover:bg-canvas">{inner}</div>;
}

// One config-usage row.
// onClick(item) — optional; when provided the row becomes a button that
// navigates to the config location (page / record-layout modal / raw view).
export function ConfigRow({ item, onClick }) {
  const meta = SOURCE_META[item.source] || { label: 'Config', Icon: Box };
  const { Icon } = meta;
  // T259 S1: record-layout usages carry "locations" ("<section> › <widget>",
  // built server-side) -- appended after the table name so the second line
  // answers WHERE inside the layout, not just which layout.
  // T946: pages carry them too now ("<view> › <section> › <widget>"), appended
  // to the sidebar breadcrumb in the SAME line. A page that hangs off no
  // sidebar entry (in_menu === false) says so instead of leaving the row as a
  // bare pg_xxxxxx with nothing under it.
  // T1084 (the maintainer 2026-08-19): the server no longer SENDS those rows to any
  // dependency surface -- an unreachable page cannot be opened, edited or
  // deleted, so naming it was the wrong half of the fix. The in_menu branch
  // stays as a backstop: a future usage source that forgets the filter
  // degrades to a labelled row instead of a bare id.
  const locs = Array.isArray(item.locations) ? item.locations.filter(Boolean) : [];
  const navParts = [item.section, item.subsection].filter(Boolean);
  const breadcrumb = item.source === 'page'
    ? [...(navParts.length ? navParts : (item.in_menu === false ? ['not in the menu'] : [])), ...locs]
        .filter(Boolean).join(' › ')
    : [item.table_name || (item.table_id != null ? `Table ${item.table_id}` : ''), ...locs]
        .filter(Boolean).join(' · ');
  const clickable = !!onClick;

  const inner = (
    <>
      <Icon size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="truncate text-xs" style={{ color: 'var(--fg)', fontWeight: 500 }}>{item.label}</div>
        {breadcrumb && (
          <div className="truncate text-2xs" title={`${meta.label} · ${breadcrumb}`}
            style={{ color: 'var(--fg-faint)' }}>
            {meta.label}{breadcrumb ? ' · ' + breadcrumb : ''}
          </div>
        )}
        {/* T944 follow-up (the maintainer 2026-08-07): optional muted third line for
            callers with extra low-priority context (the asset where-used puts
            "Renders on N pages: ..." here -- as right-side chips it drowned
            the pin-kind chip). Absent for field/table usage entries. */}
        {item.note && (
          <div className="truncate text-2xs" title={item.note_full || item.note}
            style={{ color: 'var(--fg-faint)', fontStyle: 'italic' }}>
            {item.note}
          </div>
        )}
      </div>
      <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap', justifyContent: 'flex-end', flexShrink: 0, maxWidth: '45%' }}>
        {(item.kinds || []).map(k => <Chip key={k}>{k}</Chip>)}
      </span>
      {clickable && <ChevronRight size={12} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />}
    </>
  );

  const sharedStyle = {
    display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
  };

  if (clickable) {
    return (
      <button type="button" onClick={() => onClick(item)} className="hover:bg-canvas"
        style={{ ...sharedStyle, width: '100%', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>
        {inner}
      </button>
    );
  }
  return <div style={sharedStyle} className="hover:bg-canvas">{inner}</div>;
}

export function Section({ title, count, children, action }) {
  return (
    <div style={{ marginBottom: 4 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '2px 8px 4px' }}>
        <span className="text-2xs" style={{ fontWeight: 700, textTransform: 'uppercase', letterSpacing: '.04em', color: 'var(--fg-faint)' }}>{title}</span>
        {count != null && <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>· {count}</span>}
        {action && <span style={{ marginLeft: 'auto' }}>{action}</span>}
      </div>
      {children}
    </div>
  );
}

export function Empty({ children }) {
  return <div className="text-2xs" style={{ color: 'var(--fg-faint)', padding: '2px 8px 8px' }}>{children}</div>;
}

// One automation-usage row (T21 S4 EDEP): a workflow that references this field
// or table, plus HOW it does (trigger / condition / action / webhook) and
// whether it is live. Read-only -- deleting the field/table would break it.
const AUTOMATION_KIND_LABEL = {
  trigger: 'Trigger', condition: 'Condition', action: 'Action', webhook: 'Webhook',
};
export function AutomationRow({ item }) {
  const kinds = Array.isArray(item?.kinds) ? item.kinds : [];
  const live = item?.state === 'live' || item?.state === 'published';
  return (
    <div className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', color: 'var(--fg)' }}>
      <Workflow size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
      <span style={{ fontWeight: 500, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {item?.name || `Automation ${item?.workflow_id}`}
      </span>
      <span style={{ display: 'flex', gap: 4, marginLeft: 'auto', flexShrink: 0 }}>
        {kinds.map(k => <Chip key={k}>{AUTOMATION_KIND_LABEL[k] || k}</Chip>)}
        <Chip color={live ? '#16a34a' : '#9ca3af' /* edablo-lint-allow-literal (draft state colour) */}>{live ? 'Live' : 'Draft'}</Chip>
      </span>
    </div>
  );
}

// Navigate to a config-usage location. ONE implementation for every surface
// that renders usage rows (this modal, TableDependenciesModal via ConfigRow's
// onClick, AssetUsagesModal -- T944 follow-up): a hand copy of this switch is
// exactly the drift T861 warns about. Returns true when the item was handled
// (callers close themselves on true). item_id (T944) rides into
// initialDesignId, so a record-layout / form usage opens the Designer on the
// exact item instead of just the manager list; entries without it land on the
// list as before. The manager host must be MOUNTED on the calling surface
// (InterfacePage and RawDataPage mount it) -- an unhosted dispatch is a dead
// click, not an error.
export function navigateToUsage(item, navigate) {
  if (item.source === 'page' && item.page_id) {
    // T944 follow-up (the maintainer 2026-08-07): landing in front of a COLLAPSED
    // section is half a navigation. Page asset usages carry the host section
    // the pin sits in (host_sections, first ref wins); hand it to the T230
    // reveal relay -- InterfacePage already expands a collapsed section,
    // switches the page view when needed (T859) and scrolls to it. The event
    // dispatch covers the already-on-that-page case, where navigate() changes
    // nothing and no effect deps move. Field/table usage entries carry no
    // host_sections and keep plain navigation.
    const hs = Array.isArray(item.host_sections) ? item.host_sections[0] : null;
    if (hs?.section_id) {
      writeReveal({
        pageId: item.page_id,
        sectionId: hs.section_id,
        ...(hs.view_id ? { pageViewId: hs.view_id } : {}),
      });
    }
    navigate('/' + item.page_id);
    if (hs?.section_id) window.dispatchEvent(new CustomEvent('edablo:reveal-row'));
    return true;
  }
  if (
    (item.source === 'record_layout' || item.source === 'record_form' || item.source === 'record_miniature')
    && item.table_id != null
  ) {
    const kindMap = { record_layout: 'layouts', record_form: 'forms', record_miniature: 'miniatures' };
    // T944 follow-up (the maintainer 2026-08-07): the Designer opened blind -- every
    // section collapsed, the one holding the pin included. host_sections
    // names it; the manager chain hands it to the Designer's T248
    // open-at-section (expand + settle scroll).
    const hs = Array.isArray(item.host_sections) ? item.host_sections[0] : null;
    window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', {
      detail: {
        tableId:     item.table_id,
        tableName:   item.table_name || null,
        initialKind: kindMap[item.source],
        ...(item.item_id ? { initialDesignId: item.item_id } : {}),
        ...(item.item_id && hs?.section_id ? { revealSectionId: hs.section_id } : {}),
      },
    }));
    return true;
  }
  // T1009 S6: a row-click pin lives on the table's layouts envelope, so the way
  // to it is the Layouts list -- there is no single layout to open at (the pin
  // may well be pointing at one that was deleted, which is why the row is here).
  if (item.source === 'record_click' && item.table_id != null) {
    window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', {
      detail: { tableId: item.table_id, tableName: item.table_name || null, initialKind: 'layouts' },
    }));
    return true;
  }
  if (item.source === 'raw_view' && item.table_id != null) {
    navigate('/workspace/databases/' + item.table_id);
    return true;
  }
  return false;
}

// Nav-stack entry: { tableId, fieldId, label } — label set from API data once loaded.
// The initial entry is seeded from props; every "drill-in" click pushes a new entry.
export default function FieldDependenciesModal({ tableId: initTableId, fieldId: initFieldId, onClose }) {
  const navigate = useNavigate();

  // Internal navigation stack for drilling into related fields (D3-followup).
  const [navStack, setNavStack] = useState(() => [
    { tableId: initTableId, fieldId: initFieldId, label: null },
  ]);
  const cur     = navStack[navStack.length - 1];
  const tableId = cur.tableId;
  const fieldId = cur.fieldId;

  const [data, setData] = useState(null);
  const [err,  setErr]  = useState(null);

  // Toggle for "hide auto-display edges" in Used by.
  // Heuristic: linkrowfield entries in used_by are auto-generated by Baserow
  // (link fields depend on the primary field of their target table to display it).
  // Particularly noisy for primary / formula fields.
  const [hideAutoEdges, setHideAutoEdges] = useState(false);

  useEscapeKey(onClose);

  // Fetch dependency data whenever the current field changes.
  useEffect(() => {
    let alive = true;
    setData(null); setErr(null);
    const fid = String(fieldId).replace(/^field_/, '');
    apiGet(`/api/raw/tables/${tableId}/fields/${fid}/dependencies`)
      .then(d => { if (alive) setData(d); })
      .catch(e => { if (alive) setErr(e?.message || 'Failed to load dependencies'); });
    return () => { alive = false; };
  }, [tableId, fieldId]);

  // Backfill the label of the current stack entry once data arrives (needed for
  // the breadcrumb when the user navigates backward to this entry).
  useEffect(() => {
    if (!data?.field?.name) return;
    setNavStack(prev => {
      const last = prev[prev.length - 1];
      if (last.label != null) return prev;  // already set (forward navigation)
      return prev.map((it, i) => i === prev.length - 1 ? { ...it, label: data.field.name } : it);
    });
  }, [data]);

  // Drill into a related field's own dependencies.
  const handleFieldClick = (row) => {
    if (row.field_id == null || row.broken) return;
    setNavStack(prev => [
      ...prev,
      { tableId: row.table_id ?? tableId, fieldId: row.field_id, label: row.name },
    ]);
    setHideAutoEdges(false);
  };

  // Go back one level in the nav stack.
  const handleBack = () => {
    setNavStack(prev => prev.length > 1 ? prev.slice(0, -1) : prev);
    setHideAutoEdges(false);
  };

  // Normalize any field id (numeric or "field_XXXX") to the "field_XXXX" key.
  const _fieldKey = (rawId) => `field_${String(rawId).replace(/^field_/, '')}`;

  // Locate a related field in the current page's grid (Crosshair icon button).
  // Dispatches edablo:scroll-to-column (same-page, immediate) AND writes
  // sessionStorage so the next TableGrid mount can pick it up (cross-page relay).
  const handleLocate = (row) => {
    if (row.field_id == null || row.broken) return;
    const fieldKey = _fieldKey(row.field_id);
    const tId = row.table_id ?? tableId;
    window.dispatchEvent(new CustomEvent('edablo:scroll-to-column', { detail: { tableId: tId, fieldId: fieldKey } }));
    try { sessionStorage.setItem('edablo:pending-col-scroll', JSON.stringify({ fieldKey, tableId: tId, at: Date.now() })); } catch {}
  };

  // Navigate to a config usage location (shared navigateToUsage above).
  // For page entries with kind "Column": also fire scroll-to-column (same-page
  // dispatch + sessionStorage relay for cross-page navigation).
  const handleConfigClick = (item) => {
    if (item.source === 'page' && item.page_id && item.kinds?.includes('Column')) {
      const fieldKey = _fieldKey(fieldId);
      window.dispatchEvent(new CustomEvent('edablo:scroll-to-column', { detail: { tableId: tableId, fieldId: fieldKey } }));
      try { sessionStorage.setItem('edablo:pending-col-scroll', JSON.stringify({ fieldKey, tableId: tableId, at: Date.now() })); } catch {}
    }
    if (navigateToUsage(item, navigate)) onClose();
  };

  const f      = data?.field;
  const usedBy = data?.data?.used_by || [];
  const refs   = data?.data?.references || [];
  const link   = data?.data?.link;
  const deep   = data?.deep || [];
  const config = data?.config || [];
  const automations = data?.automations || [];

  // Partition used_by into auto-display edges (linkrowfield = link auto-displays
  // primary) and "real" computed dependencies (formulas, lookups, rollups, …).
  const autoEdges      = usedBy.filter(r => r.type === 'linkrowfield');
  const filteredUsedBy = hideAutoEdges ? usedBy.filter(r => r.type !== 'linkrowfield') : usedBy;
  const hasAutoEdges   = autoEdges.length > 0;

  // Breadcrumb: show the previous entry's label when the nav stack has > 1 item.
  const prevEntry = navStack.length > 1 ? navStack[navStack.length - 2] : null;

  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)' }} onMouseDown={onClose} />
      <div style={{
        position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.modal + 1,
        background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)',
        width: 560, maxWidth: 'var(--overlay-max-w)', maxHeight: '85vh', display: 'flex', flexDirection: 'column', overflow: 'hidden',
      }}>
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '12px 16px', borderBottom: '1px solid var(--surface-2)', flexShrink: 0 }}>
          {/* Back button (D3-followup: shown when drilled in) */}
          {prevEntry && (
            <button onClick={handleBack}
              title={`Back to ${prevEntry.label || 'previous field'}`}
              style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)',
                       padding: '2px 6px 2px 2px', lineHeight: 0, borderRadius: 'calc(8px * var(--radius-factor, 1))',
                       display: 'flex', alignItems: 'center', gap: 3, flexShrink: 0 }} className="text-2xs">
              <ChevronLeft size={14} />
              <span className="truncate" style={{ maxWidth: 100 }}>{prevEntry.label || '…'}</span>
            </button>
          )}
          <Workflow size={16} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="truncate text-sm" style={{ fontWeight: 600, color: 'var(--fg)' }}>
              Dependencies{f?.name ? ` — ${f.name}` : ''}
            </div>
            {f && (
              <div className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                {modelLabel(f.type)}{f.primary ? ' · primary' : ''}{f.table_name ? ` · ${f.table_name}` : ''}
              </div>
            )}
          </div>
          <button onClick={onClose}
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', padding: 4, lineHeight: 0, borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div style={{ padding: '10px 8px', overflowY: 'auto', flex: 1 }}>
          {err ? (
            <div className="text-xs" style={{ color: '#dc2626', padding: '12px 8px' }}>{err}</div>
          ) : !data ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (
            <>
              {/* (a) DATA — Used by */}
              <Section
                title="Used by"
                count={filteredUsedBy.length}
                action={hasAutoEdges && (
                  <button onClick={() => setHideAutoEdges(v => !v)}
                    title={hideAutoEdges
                      ? `Show ${autoEdges.length} auto-display edge${autoEdges.length !== 1 ? 's' : ''} (link fields displaying this field)`
                      : `Hide ${autoEdges.length} auto-display edge${autoEdges.length !== 1 ? 's' : ''} (link fields displaying this field)`}
                    style={{ background: 'none', border: '1px solid var(--line)', cursor: 'pointer',
                             borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '1px 6px', display: 'flex', alignItems: 'center',
                             gap: 4, color: 'var(--fg-faint)' }} className="text-2xs">
                    {hideAutoEdges
                      ? <><Eye size={12} /> Show links ({autoEdges.length})</>
                      : <><EyeOff size={12} /> Hide links ({autoEdges.length})</>}
                  </button>
                )}
              >
                {filteredUsedBy.length === 0
                  ? <Empty>
                      {hideAutoEdges && autoEdges.length > 0
                        ? `No other dependencies (${autoEdges.length} link auto-display edge${autoEdges.length !== 1 ? 's' : ''} hidden).`
                        : 'No formula, lookup, rollup, count or link field depends on this field.'}
                    </Empty>
                  : filteredUsedBy.map((r, i) => (
                      <FieldRow
                        key={`u${r.field_id}-${r.via?.field_id || 0}-${i}`}
                        row={r}
                        selfTableId={f?.table_id}
                        onClick={handleFieldClick}
                        onLocate={handleLocate}
                      />
                    ))}
              </Section>

              {refs.length > 0 && (
                <Section title="Computed from" count={refs.length}>
                  {refs.map((r, i) => (
                    <FieldRow
                      key={`r${r.field_id || 'x'}-${r.via?.field_id || 0}-${i}`}
                      row={r}
                      selfTableId={f?.table_id}
                      onClick={handleFieldClick}
                      onLocate={handleLocate}
                    />
                  ))}
                </Section>
              )}

              {link && (
                <Section title="Link target">
                  <div className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', color: 'var(--fg)' }}>
                    <Link2 size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
                    <span style={{ fontWeight: 500 }}>
                      {link.target_table_name || `Table ${link.target_table_id}`}
                    </span>
                    {link.related_field && (
                      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                        ↔ {link.related_field.name}
                      </span>
                    )}
                  </div>
                </Section>
              )}

              {/* T89 follow-up: transitive cross-table dependants — the exact
                  closure the relational-conversion guard (S5/S6) blocks on.
                  used_by above shows only DIRECT edges; this section adds the
                  multi-hop chains (e.g. a lookup in another table over a
                  formula reading this field), so the risk is visible while
                  browsing, not only on Save in the field editor. */}
              {deep.length > 0 && (
                <Section title="Cross-table dependants" count={deep.length}>
                  <div className="text-2xs" style={{ display: 'flex', gap: 7, alignItems: 'flex-start', margin: '0 8px 6px',
                                padding: '7px 9px', borderRadius: 'calc(8px * var(--radius-factor, 1))', lineHeight: 1.45,
                                background: 'rgba(217,119,6,0.08)', border: '1px solid rgba(217,119,6,0.35)',
                                color: 'var(--fg)' }}>
                    <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
                    <span>
                      Fields in <b>other tables</b> that read this field, directly or through
                      formula / lookup chains. Type conversions that change this field's storage
                      shape (link / lookup ↔ select / text) are <b>blocked</b> while these exist —
                      Baserow cannot rebuild such chains mid-conversion and they would break.
                      Delete or repoint them first, then convert.
                    </span>
                  </div>
                  {deep.map((r, i) => (
                    <FieldRow
                      key={`d${r.field_id}-${i}`}
                      row={r}
                      selfTableId={f?.table_id}
                      onClick={handleFieldClick}
                      onLocate={handleLocate}
                    />
                  ))}
                </Section>
              )}

              <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />

              {/* (b) CONFIG */}
              <Section title="Used in the panel" count={config.length}>
                {config.length === 0
                  ? <Empty>Not referenced by any page, record layout, form, miniature or raw view.</Empty>
                  : config.map((it, i) => (
                      <ConfigRow
                        key={`c${i}`}
                        item={it}
                        onClick={handleConfigClick}
                      />
                    ))}
              </Section>

              {/* (c) AUTOMATIONS (T21 S4 EDEP) -- only shown when present */}
              {automations.length > 0 && (
                <Section title="Used by automations" count={automations.length}>
                  {automations.map((a, i) => (
                    <AutomationRow key={`a${a.workflow_id}-${i}`} item={a} />
                  ))}
                </Section>
              )}
            </>
          )}
        </div>
      </div>
    </>,
    document.body
  );
}
