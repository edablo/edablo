// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/tableColumnDefs.jsx
// T1179 S1: the per-column TanStack definition builder, lifted out of
// useTableData.jsx (the last RED file over 1500 lines).
//
// This is a READABILITY split, not a performance one, and the distinction
// matters: T1207 measured where the time in this hook actually goes, and it is
// the HTTP response parser and the column merge over ROWS -- not the building
// of COLUMNS. Nothing here got faster by moving; the file it came from simply
// stopped being 1673 lines of two unrelated concerns.
//
// The body below is the ORIGINAL text of `buildColumns`'s `.map(id => …)`
// body, identical up to a UNIFORM six-space dedent -- nothing else was touched.
// It was moved, not rewritten, so `diff <(sed 's/^      //' old) new` is empty,
// which is the only cheap proof that a 247-line move changed no behaviour.
//
// It closes over exactly six values from the hook, all read-only, passed as
// `ctx`: cfg, schemaMap, isRaw, authUser, durationFmtRef, numFmtMap. The refs
// are read at CALL time (the hook rebinds `.current` in render), which is why
// the ref itself is passed and never its value.
import { ch } from '../components/table/columnHelper';
import { brHex, textOnBg, fmtDuration, fmtNumber, fmtLinked, fmtDateTimeCell, renderNumberAffix } from '../components/table/columnHelpers';
import { codeKindOf } from '../utils/codeColumn';   // T1530
import CodeCell from '../components/table/CodeCell';   // T1530
import { renderCheckboxIcon, resolveRatingStyle, CB_FILLED_IDS } from '../components/table/checkboxStyles';
import { resolveSelectChip } from '../utils/selectStyle';
import ProgressBar from '../components/ProgressBar';
import NativeButton from '../components/NativeButton';   // T2733
import { canEditByRoles } from '../utils/roles';
import { sortingFnForUidt } from '../utils/sortingFns';
import { showToast } from '../utils/toast';
import { apiPost } from '../api/client';
import { safeHref } from '../utils/safeUrl';

export function buildDynColumnDef(id, ctx) {
  const { cfg, schemaMap, isRaw, authUser: _authUser, durationFmtRef, numFmtMap, tableId: _tableId = null, pageId: _pageId = null, widgetId: _widgetId = null } = ctx;
  const meta    = cfg.columns?.[id] ?? {};
  const schema  = schemaMap[id] ?? {};
  const uidt    = schema.uidt ?? meta.uidt ?? '';
  const dataKey = meta.fieldName ?? meta.label ?? schemaMap[id]?.title ?? id;
  // T264: header label = LOCAL customLabel > GLOBAL displayLabel (both suppressed in raw) > field title.
  const label   = (!isRaw && (String(meta.customLabel ?? '').trim() || schema.displayLabel)) || schema.title || dataKey;
  // T156: locale-aware + natural collation for text-like cols. The option is
  // `sortFn` -- TanStack v9's name. v8 called it `sortingFn`, and keeping the old
  // spelling is SILENT: it stays a legal object key, so nothing lints or fails,
  // and v9 just resolves nothing and falls back to sortFn_basic (bare `>`/`<`,
  // i.e. UTF-16 code points) -- natural order and the reader's alphabet both gone.
  // Guarded by frontend/scripts/test_sortfn_option_name.cjs (T1219).
  const sortFn  = sortingFnForUidt(uidt);

  let cellFn;
  // T1530: a code is a PRESENTATION choice over an ordinary field, not a field
  // type (Baserow has none -- which is why T1530 deleted the NocoDB QrCode relic
  // that handled a field nobody could create). So it is tested BEFORE the uidt
  // branches: it overrides how the value is drawn, whatever the value is.
  const codeKind = codeKindOf(meta);
  if (codeKind) {
    cellFn = info => <CodeCell text={info.getValue()} kind={codeKind} />;
  } else if (uidt === 'Button') {   // T2733: no value and no lock switch -- the field's "Who can edit" decides
    const _off = !canEditByRoles(schema.editRoles, _authUser);
    cellFn = info => <NativeButton field={{ ...schema, id }} disabled={_off}
      rowRef={{ tableId: _tableId, rowId: info.row?.original?.id, pageId: _pageId, widgetId: _widgetId }} />;
  } else if (uidt === 'Password') {
    cellFn = info => info.getValue() ? '••••••••' : '';
  } else if (uidt === 'CreatedTime' || uidt === 'LastModifiedTime' || uidt === 'DateTime') {
    // E18-S1 + record-detail parity: native Baserow timezone / date_format / 12-24h.
    // Shared with FieldValue via fmtDateTimeCell so grid + record detail match.
    cellFn = info => fmtDateTimeCell(info.getValue(), schema, true);
  } else if (uidt === 'Date') {
    cellFn = info => fmtDateTimeCell(info.getValue(), schema, false);
  } else if (uidt === 'FormulaDate') {
    // T183: date-result formula/rollup/lookup -- same native date meta
    // (date_format / timezone / 12-24h / include_time) as a real Date
    // field, but previously fell through to the raw-ISO default cell.
    // Route through the SHARED fmtDateTimeCell; honor the field's own
    // include_time toggle (off -> date only, like a plain Date).
    cellFn = info => fmtDateTimeCell(info.getValue(), schema, !!schema.date_include_time);
  } else if (uidt === 'Duration') {
    const dFmt = schema.duration_format || 'h:mm:ss';
    durationFmtRef.current[id] = dFmt;
    cellFn = info => fmtDuration(info.getValue(), dFmt);
  } else if (uidt === 'FormulaNumber' && schema.rating_lookup) {
    // T310: lookup over a Rating field -- read-only glyph row in the SOURCE
    // field's style + scale (max_value) instead of a bare number.
    const _rMax = Math.min(parseInt(schema.max_value) || 5, 20);
    const { Component: RIco, icoId: _rIcoId, active: _rOn, inactive: _rOff } = resolveRatingStyle(schema.ratingStyle);
    const _rFill = CB_FILLED_IDS.has(_rIcoId);
    cellFn = info => {
      let v = info.getValue();
      if (Array.isArray(v)) v = v.length ? ((v[0] && typeof v[0] === 'object') ? (v[0].value ?? null) : v[0]) : null;
      if (v == null || v === '') return '';
      const cur = parseInt(v) || 0;
      return (
        <div className="flex items-center gap-0.5">
          {Array.from({ length: _rMax }, (_, i) => i + 1).map(n => (
            <RIco key={n} size={14} fill={n <= cur && _rFill ? _rOn : 'none'} stroke={n <= cur ? _rOn : _rOff} strokeWidth={2} />
          ))}
        </div>
      );
    };
  } else if (uidt === 'FormulaNumber' && schema.duration_lookup) {
    // T310: lookup over a Duration field -- format the raw seconds with the
    // source field's duration format (was printing bare seconds).
    const _dlFmt = schema.duration_format || 'h:mm:ss';
    cellFn = info => {
      let v = info.getValue();
      if (Array.isArray(v)) v = v.length ? ((v[0] && typeof v[0] === 'object') ? (v[0].value ?? null) : v[0]) : null;
      if (v == null || v === '') return '';
      return fmtDuration(v, _dlFmt);
    };
  } else if (['Currency', 'Decimal', 'Number', 'Percent', 'FormulaNumber'].includes(uidt)) {
    const fmt = numFmtMap[id] ?? { decimals: 2, separator: '', prefix: '', suffix: '' };
    // Computed once per column, not per cell: the reserve depends on the
    // field's format, never on the row.
    const _progressReserve = renderNumberAffix(
      fmtNumber((typeof fmt.max === 'number' && fmt.max > 0) ? fmt.max : 100, fmt.decimals, fmt.separator),
      fmt.prefix, fmt.suffix);
    cellFn = info => {
      const v = info.getValue();
      if (v == null || v === '') return '';
      const n = Number(v);
      if (isNaN(n)) return String(v);
      const _num = fmtNumber(n, fmt.decimals, fmt.separator);
      const _render = renderNumberAffix(_num, fmt.prefix, fmt.suffix);
      const _pmode = fmt.progressMode;
      // T1194: the widest label this column can show is its own `max` put
      // through the same formatter -- that, not a flat 3.25rem, is how much
      // room the value needs to keep the column's bars ending level.
      if (_pmode === 'bar' || _pmode === 'barValue') return <ProgressBar value={n} max={fmt.max} start={fmt.start} end={fmt.end} label={_render} mode={_pmode} reserve={_progressReserve} />;
      // Plain numeric value -> right-aligned in the cell (numbers read better trailing).
      // T2523: `truncate` HERE -- the "…" is drawn only by the block that holds the text.
      // Without it a narrow column showed 2284.80 as "2284", which reads as an amount.
      return <span className="block w-full truncate text-right tabular-nums">{_render}</span>;
    };
  } else if (uidt === 'FormulaBoolean') {
    cellFn = info => {
      let v = info.getValue();
      if (Array.isArray(v)) v = v.length ? ((v[0] && typeof v[0] === 'object') ? (v[0].value ?? null) : v[0]) : null;
      // Rollup/formula booleans — read-only checkbox glyph via the SAME
      // renderer as native Checkbox cells: inherited/own style when set,
      // else the shared default (check/green). T310b: the old stock
      // CheckSquare/Square pair made an UNSTYLED boolean lookup render a
      // different glyph than its unstyled source checkbox (default !=
      // default) — one renderer, one default, grid == detail == native.
      const _on = v === true || v === 1 || v === 'true';
      return renderCheckboxIcon(schema.checkboxStyle, _on, 17);
    };
  } else if (uidt === 'FormulaButton') {
    // T112-parity: a formula button must respect the SAME lock as every
    // other cell type — per-widget "Allow editing" (meta.locked, the
    // ColumnSettingsPopover toggle) OR the field's global editRoles
    // allowlist (field_meta) not covering the viewing user's roles.
    // Without this the <a> below ignored `locked` entirely and stayed
    // clickable even with editing switched off for the column.
    const _btnLocked = meta.locked === true || !canEditByRoles(schema.editRoles, _authUser);
    // Silent mode (field_meta.webhookSilent): a click fires the button's URL
    // in the BACKGROUND via POST /api/actions/fire-url (server-side, host-
    // allowlisted) instead of opening a new tab. Default (absent) = open link.
    const _silent = schema.webhookSilent === true;
    cellFn = info => {
      const v = info.getValue();
      if (!v || !v.url) return null;
      if (_btnLocked) {
        return (
          <span
            title="Editing is disabled for this column"
            aria-disabled="true"
            onClick={e => { e.preventDefault(); e.stopPropagation(); }}
            style={{ display:'inline-flex', alignItems:'center', padding:'2px 10px',
                     background:'var(--surface-2)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                     fontWeight:500, color:'var(--fg-faint)', textDecoration:'none',
                     whiteSpace:'nowrap', cursor:'not-allowed', userSelect:'none' }} className="text-xs">
            {v.label || v.url}
          </span>
        );
      }
      // T2405: the server fires the CELL, not a URL we hand it -- without the
      // table id (a surface that does not know it) the button stays a link.
      const _rowId = info.row?.original?.id;
      if (_silent && _tableId != null && _rowId != null) {
        return (
          <button type="button"
            onMouseDown={e => e.stopPropagation()}
            onClick={async e => {
              e.preventDefault(); e.stopPropagation();
              const btn = e.currentTarget;
              if (btn.disabled) return;
              btn.disabled = true;
              try {
                await apiPost('/api/actions/fire-url', { tableId: _tableId, rowId: _rowId, fieldId: id, pageId: _pageId, widgetId: _widgetId });
                showToast(v.label ? v.label : 'Done', 'success');
              } catch (err) {
                showToast(err?.message || 'Action failed');
              } finally { if (btn) btn.disabled = false; }
            }}
            style={{ display:'inline-flex', alignItems:'center', padding:'2px 10px',
                     background:'var(--surface-2)', border:'1px solid var(--line-2)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                     fontWeight:500, color:'var(--fg-2)',
                     whiteSpace:'nowrap', cursor:'pointer' }}
            className="text-xs hover:bg-chip">
            {v.label || v.url}
          </button>
        );
      }
      if (!safeHref(v.url)) return <span className="text-xs">{v.label || v.url}</span>;   // T2448: refused address = plain text
      return (
        <a href={safeHref(v.url)} target="_blank" rel="noopener noreferrer"
           onClick={e => e.stopPropagation()}
           style={{ display:'inline-flex', alignItems:'center', padding:'2px 10px',
                    background:'var(--surface-2)', border:'1px solid var(--line-2)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                    fontWeight:500, color:'var(--fg-2)', textDecoration:'none',
                    whiteSpace:'nowrap', cursor:'pointer' }}
           className="text-xs hover:bg-chip">
          {v.label || v.url}
        </a>
      );
    };
  } else if (schema.selectStyle?.options?.length) {
    // T981: formula TEXT result displayed as a select chip (field_meta
    // selectStyle -- Baserow has no formatting for a text result). Keyed off
    // the OVERLAY, not the uidt, so the same branch covers whatever result
    // types the editor opts in later; the editor gates it to text formulas.
    // Sits above the SingleSelect branch and below the number/date/boolean/
    // button ones, which own their result types and must not be hijacked.
    const _ss = schema.selectStyle;
    cellFn = info => {
      const chip = resolveSelectChip(_ss, info.getValue());
      // No match and no fallback -> plain text (pre-T981 rendering).
      if (!chip) { const _v = info.getValue(); return _v == null ? '' : String(_v); }
      const bg = brHex(chip.color) ?? '#e5e7eb'; // edablo-lint-allow-literal (Baserow option colour fallback)
      return <span style={{ background: bg, color: textOnBg(bg) }} className="edablo-chip text-xs font-medium">{chip.label}</span>;
    };
  } else if (uidt === 'SingleSelect') {
    const optColors = {};
    (schema.options ?? []).forEach(o => { optColors[o.title] = brHex(o.color) ?? "#e5e7eb"; }); // edablo-lint-allow-literal (Baserow option colour fallback)
    cellFn = info => {
      const v = info.getValue(); if (!v) return '';
      const bg = optColors[v] ?? '#e5e7eb'; // edablo-lint-allow-literal (Baserow option colour fallback)
      return <span style={{ background: bg, color: textOnBg(bg) }} className="edablo-chip text-xs font-medium">{typeof v === 'object' && v !== null ? (v.value ?? v.title ?? '') : v}</span>;
    };
  } else if (uidt === 'MultiSelect') {
    const msColors = {};
    (schema.options ?? []).forEach(o => { msColors[o.title] = brHex(o.color) ?? '#e5e7eb'; }); // edablo-lint-allow-literal (Baserow option colour fallback)
    cellFn = info => {
      const raw = info.getValue();
      if (!raw || raw === '—') return '';
      const parts = Array.isArray(raw)
        ? raw.map(o => (typeof o === 'object' ? o.value : String(o))).filter(Boolean)
        : String(raw).split(', ').filter(Boolean);
      if (!parts.length) return '';
      return (
        <span style={{ display:'flex', flexWrap:'wrap', gap:2, alignItems:'center' }}>
          {parts.map((opt, idx) => {
            const bg = msColors[opt] ?? '#e5e7eb'; // edablo-lint-allow-literal (Baserow option colour fallback)
            return <span key={idx} style={{ background: bg, color: textOnBg(bg) }} className="px-1.5 py-0.5 rounded-lg text-xs font-medium whitespace-nowrap">{opt}</span>;
          })}
        </span>
      );
    };
  } else if (uidt === 'MultipleCollaborators') {
    cellFn = info => {
      const raw = info.getValue();
      if (!raw || raw === '—') return '';
      const parts = String(raw).split(', ').filter(Boolean);
      if (!parts.length) return '';
      return (
        <span style={{ display:'flex', flexWrap:'wrap', gap:2, alignItems:'center' }}>
          {parts.map((name, idx) => {
            const initials = name.split(' ').map(n => n[0] || '').join('').toUpperCase().slice(0, 2);
            return (
              <span key={idx} style={{ display:'inline-flex', alignItems:'center', gap:3, background:'var(--collab-bg)', color:'var(--collab-fg)', padding:'1px 6px', borderRadius:'calc(8px * var(--radius-factor, 1))' }} className="text-xs font-medium whitespace-nowrap">
                <span className="text-2xs" style={{ background:'#0369a1', color:'white', borderRadius:'50%', width:18, height:18, display:'inline-flex', alignItems:'center', justifyContent:'center', fontWeight:700, flexShrink:0 }}>{initials}</span>
                {name}
              </span>
            );
          })}
        </span>
      );
    };
  } else if (uidt === 'CreatedBy' || uidt === 'LastModifiedBy') {
    cellFn = info => {
      const name = String(info.getValue() ?? '').trim();
      if (!name || name === '—') return '';
      const initials = name.split(' ').map(n => n[0] || '').join('').toUpperCase().slice(0, 2);
      return (
        <span style={{ display:'inline-flex', alignItems:'center', gap:3, background:'var(--collab-bg)', color:'var(--collab-fg)', padding:'1px 6px', borderRadius:'calc(8px * var(--radius-factor, 1))' }} className="text-xs font-medium whitespace-nowrap">
          <span className="text-2xs" style={{ background:'#0369a1', color:'white', borderRadius:'50%', width:18, height:18, display:'inline-flex', alignItems:'center', justifyContent:'center', fontWeight:700, flexShrink:0 }}>{initials}</span>
          {name}
        </span>
      );
    };
  }

  return ch.accessor(
    row => {
      const val = row[dataKey];
      if (val == null) return '';
      if (Array.isArray(val)) return val.map(fmtLinked).filter(Boolean).join(', ');
      if (typeof val === 'object') {
        if (uidt === 'FormulaButton') return val;
        return fmtLinked(val);
      }
      return val;
    },
    { id, header: label, size: 150, ...(cellFn ? { cell: cellFn } : {}), ...(sortFn ? { sortFn } : {}) }
  );
}
