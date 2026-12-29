// SPDX-License-Identifier: AGPL-3.0-or-later
import { splitBySize, sizeNote } from '../../utils/fileSizeLimits.js';   // T2705
import { useRef } from 'react';
import { useTableT } from './tableI18n';   // T1207: the grid asks for `t` once, not once per cell
import { collatorCompare } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { flexRender } from '@tanstack/react-table';
import CellEditor from '../CellEditor';
import SmartPortal from '../SmartPortal';
import AttachmentCell from '../AttachmentCell';
import RichTextCell, { decodeHtmlEntities } from '../RichTextCell';
import { ExpandIcon, ExtLinkIcon, renderStacked, actionMask, contentFade, FillHandleCorner, cellBox, isCursorOnlyClick } from './tableHelpers';
import { resolveProgressMode } from '../../utils/progressColor';
import { brHex, fmtDuration, fmtLinked, brDateFmt, numFmtFromSchema } from './columnHelpers';
import { showToast } from '../../utils/toast';
import { isDefiniteWriteFailure } from '../../utils/optimisticSave';
import { Maximize2, ChevronDown } from 'lucide-react';
import { apiFetch } from '../../api/client';
import { uploadFileUrl, uploadError } from '../../utils/uploadTarget.js';   // T1556
import { useAuth } from '../../context/AuthContext';
import { canAddByRoles } from '../../utils/roles';
import { contactHref, contactLabel } from '../../utils/contactHref';   // T2032

import FlashAuthor from '../FlashAuthor';
import AiFillOverlay from '../AiFillOverlay';   // T1175 mark + T1963 running / failed / Recompute

// T1027: "renders like a lookup" is a property of the field's FLAGS, not of its
// uidt. A lookup that carries a filter compiles to a Baserow formula field, so
// its uidt is 'Formula' while the payload stays the identical lookup shape
// ([{id, value:{id,value,color}}]) -- gating on uidt therefore dropped exactly
// those fields into the generic comma-joined text path, and the same select
// rendered as a coloured chip in one column and as bare text in the next
// (the maintainer 2026-08-14). The backend already ships the flags for both kinds
// (select_lookup / link_lookup), same rule T272 adopted for attachment_lookup:
// read the flag, do not re-derive the type in the client.
const rendersAsLookup = f => !!f && (f.uidt === 'Lookup' || f.select_lookup === true || f.link_lookup === true);


// ── Cell value renderers, one per cell SHAPE ─────────────────────────────────
// T1180. Every one of these was an IIFE inside a chained conditional expression,
// and four of them shared a single 3192-character line -- the longest in the
// repo. That is not a style complaint: at that length a one-character change
// shows up in a diff as "line 282 changed" and there is no way for a reviewer to
// see WHAT changed. This file decides how every cell of every table renders, so
// an unreviewable change here is the cheapest possible place to introduce a
// silent bug.
//
// Same logic, same output, named. Each takes the value it draws rather than the
// refs it would have to dig it out of, which is what makes them readable on
// their own: the caller resolves `dataKey` / `colSchema` once and hands over
// data, so none of these functions knows anything about columns or refs.

// Shared chip geometry. `fontSize: 12` is text-xs; it is written as a number
// because renderStacked takes a style OBJECT, not a class.
const CHIP = {
  borderRadius: 'calc(8px * var(--radius-factor, 1))',
  fontSize: 12 /* edablo-lint-allow-font (renderStacked chip style-arg; 12 == text-xs) */,
};

function SelectChipCell({ raw, rowPx, schema }) {
  const value = raw && typeof raw === 'object' ? (raw.value ?? raw.title ?? '') : (raw ?? '');
  if (!value) return null;
  const opt = (schema?.options ?? []).find(o => o.title === value);
  const bg = opt ? (brHex(opt.color) ?? 'var(--line)') : 'var(--line)';
  // T1254: padding and radius come from .edablo-chip now -- they used to be
  // restated here, one of the six hand-kept copies of the same chip. Size and
  // weight stay explicit: the class deliberately carries neither.
  return renderStacked([value], rowPx,
    { fontSize: CHIP.fontSize, fontWeight: 500, background: bg },
    { [value]: bg }, { chipClass: 'edablo-chip' });
}

function MultiSelectChipCell({ raw, rowPx, schema }) {
  const parts = Array.isArray(raw)
    ? raw.map(o => (typeof o === 'object' ? (o.value ?? '') : String(o))).filter(Boolean)
    : String(raw || '').split(', ').filter(Boolean);
  const colors = {};
  (schema?.options ?? []).forEach(o => { colors[o.title] = brHex(o.color) ?? 'var(--line)'; });
  return renderStacked(parts, rowPx,
    { ...CHIP, padding: '2px 6px', background: 'var(--line)' }, colors);
}

function LinkedChipsCell({ raw, rowPx, sortAlpha }) {
  let parts = (Array.isArray(raw) ? raw : raw ? [raw] : [])
    .map(x => (typeof x === 'object' && x !== null
      ? (x.value || x.title || x.Title || x.label || x.name || 'Unnamed row')
      : String(x ?? '')))
    .filter(Boolean);
  if (sortAlpha) parts = [...parts].sort((a, b) => collatorCompare(a, b));
  return renderStacked(parts, rowPx,
    { ...CHIP, background: 'var(--chip)', padding: '2px 6px' });
}

function LookupChipsCell({ raw, rowPx, schema }) {
  // A lookup OF a select nests its option one level deeper
  // ([{id, value:{id,value,color}}]); a lookup of a link carries rows with no
  // colour at all. Both shapes come through here, which is why the label is
  // built by fmtLinked and the colour probed rather than assumed.
  const isSelect = schema?.select_lookup === true;
  const isLink = schema?.link_lookup === true;
  const colors = {};
  let parts = (Array.isArray(raw)
    ? raw.map(x => {
        if (x === null || typeof x !== 'object') return String(x ?? '');
        const label = fmtLinked(x) || ((isLink && !isSelect) ? 'Unnamed row' : '');
        const color = (x.value && typeof x.value === 'object' && x.value.color)
          ? (brHex(x.value.color) ?? null) : null;
        if (color) colors[label] = color;
        return label;
      })
    : String(raw ?? '').split(', ')).filter(Boolean);
  if (schema?.sortAlphabetically) parts = [...parts].sort((a, b) => collatorCompare(a, b));
  // No fontSize here, deliberately: a lookup chip inherits the cell's size, and
  // pinning it to 12 would shrink lookups of plain text next to the text cells
  // beside them.
  return renderStacked(parts, rowPx,
    { background: 'var(--chip)', padding: '2px 6px',
      borderRadius: 'calc(8px * var(--radius-factor, 1))' },
    colors, { plainWhenNoColor: !isLink });
}

function AttachmentLookupCell({ raw, rowPx, schema, displayMode, fieldTitle, rowId, colId, setAttachmentModal }) {
  let files = Array.isArray(raw) ? raw : [];
  if (schema?.sortAlphabetically) {
    files = [...files].sort((a, b) => collatorCompare(a.visible_name ?? a.name, b.visible_name ?? b.name));
  }
  return <AttachmentCell
    files={files} rowPx={rowPx} displayMode={displayMode} editable={false} readOnly
    onOpen={() => setAttachmentModal({ rowId, colId, fieldTitle, files, readOnly: true,
      sortAlpha: !!schema?.sortAlphabetically, maxFiles: null })}
  />;
}

function AttachmentEditCell({
  raw, rowPx, schema, displayMode, fieldTitle, rowId, colId, canEdit,
  setAttachmentModal, setBrRows, patchCell, brSourceId, dataKey, t,
}) {
  let files = Array.isArray(raw) ? raw : [];
  if (schema?.sortAlphabetically) {
    files = [...files].sort((a, b) => collatorCompare(a.visible_name ?? a.name, b.visible_name ?? b.name));
  }
  const maxFiles = schema?.maxFiles ?? null;
  const openModal = () => setAttachmentModal({ rowId, colId, fieldTitle, files, readOnly: !canEdit,
    sortAlpha: !!schema?.sortAlphabetically, maxFiles, limits: schema });

  const onDrop = async (droppedFiles) => {
    let drop = Array.from(droppedFiles);
    if (maxFiles != null) {
      const remaining = maxFiles - files.length;
      if (remaining <= 0) { showToast(t('toast.fileLimitReached', { count: files.length, max: maxFiles })); return; }
      if (drop.length > remaining) {
        drop = drop.slice(0, remaining);
        showToast(t('toast.fileOnlyMore', { remaining, max: maxFiles }));
      }
    }
    const sized = splitBySize(drop, schema, files);   // T2705
    if (sized.refused.length) showToast(sizeNote(sized.refused));
    drop = sized.keep;
    const uploaded = [];
    for (const file of drop) {
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await apiFetch(uploadFileUrl({ tableId: brSourceId, field: fieldTitle }),   // T1556
          { method: 'POST', body: fd, timeoutMs: 0 });
        if (!res.ok) throw await uploadError(res);   // T1556
        const brFile = await res.json();
        brFile.visible_name = file.name;
        uploaded.push(brFile);
      } catch (err) { showToast(t('toast.uploadFailed', { error: String(err).slice(0, 60) })); }
    }
    if (!uploaded.length) return;
    setBrRows(p => p?.map(r => ((r.Id ?? r.id) === rowId
      ? { ...r, [dataKey]: [...(Array.isArray(r[dataKey]) ? r[dataKey] : []), ...uploaded] }
      : r)) ?? null);
    if (brSourceId) {
      try {
        await patchCell(brSourceId, rowId,
          { [fieldTitle]: [...files, ...uploaded].map(f => ({ name: f.name, visible_name: f.visible_name || f.name })) });
      } catch (e) { if (isDefiniteWriteFailure(e)) showToast(t('toast.saveFailed')); }
    }
  };

  return <AttachmentCell
    files={files} rowPx={rowPx} displayMode={displayMode} editable={canEdit}
    maxFiles={maxFiles} onOpen={openModal} onDrop={canEdit ? onDrop : undefined}
  />;
}

function PlainValueCell({ cell, editorType, isMultiline, isLinkStyled, linkText, rowPx }) {
  // Multi-line plain / formula text is laid out as a clamped box; everything
  // else is a single truncated line. The clamp line-height (22) is the same
  // number the row-height presets are built from.
  const lines = Math.max(1, Math.floor((rowPx - 8) / 22));
  const cls = 'block ' + (isMultiline ? 'whitespace-pre-line break-words' : 'truncate')
    + (isLinkStyled && cell.getValue() ? ' text-blue-500' : '');
  return (
    <span
      className={cls}
      title={linkText && cell.getValue() ? String(cell.getValue()) : undefined}
      style={isMultiline ? {
        display: '-webkit-box', WebkitBoxOrient: 'vertical', WebkitLineClamp: lines,
        lineHeight: '22px', maxHeight: lines * 22, overflow: 'hidden', width: '100%',
      } : undefined}
    >
      {/* T2238: the content sits in a wrapper KEYED BY WHAT IT SHOWS. A page
          translator (Chrome / Google Translate) swaps the bare text node React
          owns for <font><font>…</font></font>; rows are keyed by index, so a
          refetch (tab, filter) hands this same cell another record, and when
          the text has to go (value -> '') React calls removeChild on a node
          that is no longer here -> NotFoundError, table body gone. With the
          key, any change of value replaces the WRAPPER, which is still our
          child, so the translated text leaves with it and nothing throws. */}
      <span key={cellContentKey(cell.getValue(), linkText)}>
        {linkText && cell.getValue()
          ? linkText
          : flexRender(cell.column.columnDef.cell, cell.getContext())}
      </span>
    </span>
  );
}

function cellContentKey(value, linkText) {
  let v;
  if (value == null) v = '';
  else if (typeof value === 'object') {
    try { v = JSON.stringify(value); } catch { v = String(value); }
  } else v = String(value);
  return (linkText && value ? 'l:' + linkText + ':' : 'v:') + v;
}

// ── Overflow probes ──────────────────────────────────────────────────────────
// T1180: "is this cell's content clipped?" is asked by BOTH the mouse-enter
// handler and the touch pointer-down handler, which is exactly why it used to
// be written out twice, inline, in two 900- and 700-character lines that had
// already drifted apart in their handling of the not-a-linked-cell case.

// null = this is not a linked-record cell, so the caller should keep probing.
function linkedChipsClipped(td) {
  const els = td.querySelectorAll('.lr-value');
  if (!els.length) return null;
  return !!(td.querySelector('.lr-more')
    || Array.from(els).some(el => el.scrollWidth > el.clientWidth));
}

// T2320: a click on a link inside the cell (markdown/HTML in a rich-text cell)
// opens that link and nothing else -- not the record (row click), not the
// editor. New tab: the panel must not navigate away. true = handled.
function openCellLink(e) {
  const a = e.target.closest?.('a[href]');
  if (!a || !e.currentTarget.contains(a)) return false;
  e.preventDefault(); e.stopPropagation();
  window.open(a.href, '_blank', 'noopener,noreferrer');
  return true;
}

function truncatedTextClipped(td) {
  return [...td.querySelectorAll('.truncate')].some(el => el.scrollWidth > el.clientWidth);   // T2523: a number is cut in its own inner block
}


export default function EditableCell({
  cell, row, rowPx, colId, editorType, isEditing, isOverlay, rowId,
  canEdit, isCellError, cellErrorMsg, _isFillCorner, _cellHL, _cellDA, _ri, _ci,
  setHoveredExpandCell, hoveredExpandCell, setAttachmentModal, setEditingCell, editingCell,
  setRtPreview, setExpandCell, setBrRows, setSelAnchor, setSelFocus, setFillDragging, setFillFocusSt,
  dataKeyRef, fieldTitlesRef, durationFmtRef, colForceTzRef, widgetColConfigRef, schemaMapRef, multiSelectSaves,
  widgetColConfig, richTextCols, statusColors, selBounds, brRows, brSourceId,
  patchCell, commitCell, getLabel, getOptions, getCollaboratorOptions, getLinkText, colAlign, onPatch,
  allowEnlarge = false, onExpandRow = null, bulkActive = false,
  frozenLeft = undefined, isRowHovered = false,
}) {
  const t = useTableT();
  const tdRef = useRef(null);
  const { user } = useAuth();   // T101-S2: role-gate inline select "+New value"

  // Build edit value + open the cell editor anchored to `anchor` (a <td>).
  // Shared by the cell double-click and the single/multiSelect dropdown chevron.
  const startEdit = (anchor) => {
    if (!canEdit || isEditing) return;
    if (editorType === 'file') return;
    const dk = dataKeyRef.current[colId] ?? colId;
    const _rawEV = row.original[dk] ?? row.original[colId] ?? '';
    let _editVal;
    if (editorType === 'collaborators') {
      // Collaborators: pass raw array [{id,name,email}] to picker
      _editVal = Array.isArray(_rawEV) ? _rawEV : [];
    } else if (Array.isArray(_rawEV)) {
      // MultiSelect: Baserow returns [{id, value}, ...]
      _editVal = _rawEV.map(o => typeof o === 'object' ? (o.value ?? '') : String(o)).filter(Boolean).join(', ');
    } else if (_rawEV && typeof _rawEV === 'object') {
      // RichText: {value:"...",mentions:[]}
      _editVal = _rawEV.value ?? '';
    } else {
      _editVal = _rawEV;
      // Decode entity-encoded HTML for longText (Baserow native rich text stores &lt;h1&gt; etc.)
      if (editorType === 'longText' && typeof _editVal === 'string' && /&lt;[a-z]/i.test(_editVal)) {
        const _dd = decodeHtmlEntities(_editVal);   // T2299: inert parse, never the page's document
        if (/<[a-z]/i.test(_dd)) _editVal = _dd;
      }
    }
    if (editorType === 'duration' && _editVal != null && _editVal !== '') {
      _editVal = fmtDuration(_editVal, durationFmtRef.current[colId] || 'h:mm');
    }
    // T1214: number is deliberately NOT pre-formatted here. The display text is
    // the editor's business (NumberCellEditor seeds it with fmtNumberEdit), and
    // what sits in editingCell.value has to stay a RAW number — the outside-click
    // commit path in useTableEditing sends that value to the backend verbatim, so
    // a localised "40480,00" parked here came back 422 "Must be a number.".
    setEditingCell({ rowId: row.original.Id ?? row.original.id, colId, value: _editVal, seed: _editVal, anchor });   // T1695: `seed` = what the editor opened on; see useTableEditing
  };

  // Multi-line plain / Formula text: value carries real newline chars (e.g. a
  // concat(...) formula built with line breaks). Baserow renders these across
  // lines; our default `truncate` span collapsed them to one. When present, lay
  // the cell out like longText (top-aligned) and wrap with pre-line below.
  // T1180: the column's data key, schema row and raw value, resolved ONCE.
  // Every value renderer below used to dig these three out of the refs itself,
  // which is most of why each of them was a paragraph rather than a function --
  // and why the same `dataKeyRef.current[colId] ?? colId` appeared eight times.
  const dataKey = dataKeyRef.current[colId] ?? colId;
  const colSchema = schemaMapRef.current[colId];
  const rawValue = row.original[dataKey];
  const colFieldTitle = fieldTitlesRef.current[colId] ?? dataKey;
  const originalRowId = row.original.Id ?? row.original.id;
  const attachmentDisplayMode = widgetColConfigRef.current?.columns?.[colId]?.attachmentDisplayMode ?? 'thumbnails';

  // T1180: ONE editor config, not two. The inline editor and the portal overlay
  // editor were handed a 615-character object literal each, character-for-
  // character identical -- so a field property added to one and forgotten in the
  // other would apply in a table cell and not in its dropdown, which is the kind
  // of difference nobody reports as a bug because it just looks like the picker
  // "being like that".
  const editorColumnConfig = {
    ...(widgetColConfig?.columns?.[colId] ?? {}),
    render_mode: colSchema?.render_mode ?? null,
    allowNegative: colSchema?.number_negative !== false,
    forceTz: colForceTzRef.current[colId] ?? null,
    fieldId: (typeof colId === 'string' && colId.startsWith('field_')) ? Number(colId.slice(6)) : null,
    dateFormat: brDateFmt(colSchema) || null, dateAllowance: colSchema?.dateAllowance ?? null,   // T2266: field's "Date allowance" rule
    numFmt: numFmtFromSchema(colSchema),
    allowAddOptions: (colSchema?.allowAddOptions === true) && canAddByRoles(colSchema?.addRoles, user), transitions: Array.isArray(colSchema?.transitions) ? colSchema.transitions : null, stageValue: cell.getValue(),   // T1758: BOTH halves travel, the rule is about a PAIR
  };

  const _mlCellVal = cell.getValue();
  const _isMultilineText = typeof _mlCellVal === 'string' && _mlCellVal.indexOf('\n') !== -1;
  // T175: formula/text field flagged Display as URL -> treat an http(s) value like a URL
  // cell (blue text + hover open-link icon). Keyed off field_meta (a formula's editorType
  // is 'readonly'), gated on an http(s) value so non-URL output stays plain text.
  // T175 follow-up: predict URL rendering. Formula fields auto-linkify an http(s)
  // value (Baserow types a concatenated URL as text, so detect by value, not
  // formula_type); text fields opt in via displayAsUrl. Keyed off base-schema uidt so
  // it works in Raw Data without depending on field_meta forwarding.
  const _dauEnabled = schemaMapRef.current[colId]?.uidt === 'Formula' || schemaMapRef.current[colId]?.displayAsUrl === true;
  const _dauActive = _dauEnabled && typeof _mlCellVal === 'string' && /^https?:\/\//i.test(_mlCellVal);
  // A cell whose value is an openable address -- the hover affordance, the
  // blue text and the link-out button all key off the same question.
  const _isLinkCell = ['url', 'email', 'phone'].includes(editorType) || _dauActive;

                  // T201: the hover action icon overlays the value, so fade the content's
                  // right edge with an alpha mask while it is visible. Background-agnostic
                  // (see contentFade) -- the row may be hovered, selected or zebra-striped.
                  const _chevronAct = canEdit && (editorType === 'singleSelect' || editorType === 'multiSelect') && isRowHovered && !isEditing;
                  const _hoverAct = !isEditing && hoveredExpandCell?.rowId === rowId && hoveredExpandCell?.colId === colId && !(canEdit && ['singleSelect','multiSelect','date','dateTime'].includes(editorType));
                  const _actionFade = _chevronAct || _hoverAct;
                  return (
                    <td ref={tdRef} key={cell.id}
                      style={{
                        width: cell.column.getSize(), height: rowPx, padding: 0,
                        position: 'relative', verticalAlign: 'middle',
                        // The fill handle hangs OUTSIDE the cell box, so the corner
                        // cell of a selection must not clip it.
                        overflow: _isFillCorner ? 'visible' : 'hidden',
                        outline: isCellError ? '2px solid #ef4444' : 'none',
                        outlineOffset: '-1px',
                        ..._cellHL,
                        // A frozen column overrides position and overflow set above.
                        ...(frozenLeft != null ? {
                          position: 'sticky', left: frozenLeft, zIndex: 5,
                          background: 'var(--canvas)', overflow: 'hidden',
                          boxShadow: 'var(--shadow-frozen)',
                        } : {}),
                      }}
                      {..._cellDA}
                      className={'text-fg-2 max-w-0 ' + (canEdit && !isEditing ? 'cursor-default' : (!canEdit && allowEnlarge && !bulkActive && editorType !== 'file' ? 'cursor-pointer' : ''))}
                      onMouseEnter={e => {
                        const td = e.currentTarget;
                        const has = !!cell.getValue();
                        if (_isLinkCell && has) { setHoveredExpandCell({ rowId, colId }); return; }
                        if ((editorType === 'longText' || richTextCols.has(colId)) && has) { setHoveredExpandCell({ rowId, colId }); return; }
                        const lr = linkedChipsClipped(td);
                        if (lr !== null) { if (lr) setHoveredExpandCell({ rowId, colId }); return; }
                        if (truncatedTextClipped(td)) { setHoveredExpandCell({ rowId, colId }); return; }
                        if (_isMultilineText) {
                          const ml = td.querySelector('span.block');
                          if (ml && ml.scrollHeight > ml.clientHeight + 1) setHoveredExpandCell({ rowId, colId });
                        }
                      }}
                      onMouseLeave={() => setHoveredExpandCell(null)}
                      onPointerDown={e => {
                        // Touch has no hover, so the same probes run on the press.
                        // Unlike the mouse path this one CLEARS the affordance when
                        // nothing is clipped -- there is no mouse-leave to do it.
                        if (e.pointerType !== 'touch') return;
                        const td = e.currentTarget;
                        if (_isLinkCell && cell.getValue()) { setHoveredExpandCell({ rowId, colId }); return; }
                        const lr = linkedChipsClipped(td);
                        if (lr !== null) { setHoveredExpandCell(lr ? { rowId, colId } : null); return; }
                        setHoveredExpandCell(truncatedTextClipped(td) ? { rowId, colId } : null);
                      }}
                      onClick={e => {
                        // T988 S3: modifier+click places the cell cursor and opens NOTHING
                        // - no editor, no picker, no attachment modal, no expand. The cursor
                        // itself was already set by tbody's mousedown, so bailing here is the
                        // whole feature.
                        if (isCursorOnlyClick(e)) return;
                        if (openCellLink(e)) return;   // T2320
                        if (editorType === 'file') {
                          const _fdk = dataKeyRef.current[colId] ?? colId;
                          let _ffiles = Array.isArray(row.original[_fdk]) ? row.original[_fdk] : [];
                          if (schemaMapRef.current[colId]?.sortAlphabetically) _ffiles = [..._ffiles].sort((a,b)=>collatorCompare(a.visible_name??a.name, b.visible_name??b.name));
                          const _fft = fieldTitlesRef.current[colId] ?? _fdk;
                          setAttachmentModal({ rowId: row.original.Id ?? row.original.id, colId, fieldTitle: _fft, files: _ffiles, readOnly: !canEdit, 
                            sortAlpha: !!(schemaMapRef.current[colId]?.sortAlphabetically), maxFiles: schemaMapRef.current[colId]?.maxFiles ?? null, limits: schemaMapRef.current[colId] });
                          return;
                        }
                        if (!canEdit && allowEnlarge && !bulkActive && editorType !== 'file' && !e.target.closest('[data-expand-row-btn]')) { onExpandRow?.(rowId); return; }
                        // T96: single-click enters edit (the orange hover affordance already signals editability — double-click no longer required). startEdit self-guards file/non-editable/already-editing. Range-select stays on shift+drag; fill handle uses its own corner mousedown — both unaffected.
                        if (canEdit && !bulkActive && !isEditing) { startEdit(e.currentTarget); return; }
                        setHoveredExpandCell({ rowId, colId });
                      }}>
                      {/* T204 follow-up: shared corner (same component as Checkbox/Rating/
                          LinkedRecord cells) so every editable cell type renders the fill
                          handle through one code path. */}
                      <FillHandleCorner fh={{ isFillCorner: _isFillCorner, ri: _ri, ci: _ci, selBounds, setSelAnchor, setSelFocus, setFillDragging, setFillFocusSt }} />
                      {canEdit && (editorType === 'singleSelect' || editorType === 'multiSelect') && isRowHovered && !isEditing && (
                        <span
                          data-cell-chevron
                          onMouseDown={e => e.stopPropagation()}
                          onClick={e => { e.stopPropagation(); startEdit(e.currentTarget.closest('td')); }}
                          title={_cellDA?.title ? undefined : t('chrome.edit')}   /* T2596: the hint of the light stands here */
                          style={{ ...actionMask(), zIndex:6, color:'var(--fg-faint)', cursor:'pointer' }}
                        >
                          <ChevronDown size={12} style={{ pointerEvents:'none' }} />
                        </span>
                      )}
                      {!canEdit && allowEnlarge && !bulkActive && editorType !== 'file' && hoveredExpandCell?.rowId === rowId && hoveredExpandCell?.colId === colId && (
                        <span data-expand-row-btn style={{position:'absolute',top:2,left:3,zIndex:6,color:'var(--accent)',lineHeight:0,pointerEvents:'none'}}><Maximize2 size={12}/></span>
                      )}
                      {!isEditing && hoveredExpandCell?.rowId === rowId && hoveredExpandCell?.colId === colId && (
                        (['url','email','phone'].includes(editorType) || _dauActive) ? (() => {
                          const _dk = dataKeyRef.current[colId] ?? colId;
                          const _rv = String(row.original[_dk] ?? row.original[colId] ?? '');
                          if (!_rv) return null;
                          const _kind = (editorType === 'email' || editorType === 'phone') ? editorType : 'url';   // T2032: one href source with the record form
                          const _href = contactHref(_kind, _rv);
                          if (!_href) return null;
                          const _lbl = contactLabel(_kind);
                          return (
                            <a href={_href} target={(editorType === 'url' || _dauActive) ? '_blank' : undefined} rel="noopener noreferrer"
                              onMouseDown={e => e.stopPropagation()}
                              onClick={e => e.stopPropagation()}
                              style={{ ...actionMask(), zIndex:5, cursor:'pointer', lineHeight:0, color:'#3b82f6' }}
                              title={_cellDA?.title ?? _lbl}
                            >
                              <ExtLinkIcon />
                            </a>
                          );
                        })() : (canEdit && (editorType === 'singleSelect' || editorType === 'multiSelect' || editorType === 'date' || editorType === 'dateTime')) ? null : (
                        <button
                          data-expand-btn
                          onMouseDown={e => e.stopPropagation()}
                          onClick={e => {
                            e.stopPropagation();
                            const dk = dataKeyRef.current[colId] ?? colId;
                            const rawV = row.original[dk] ?? row.original[colId] ?? '';
                            // longText/richText: open formatted preview modal
                            if (editorType === 'longText' || richTextCols.has(colId)) {
                              const _rtval = rawV && typeof rawV === 'object' ? rawV.value ?? '' : String(rawV);
                              setRtPreview({ value: _rtval, mode: schemaMapRef.current[colId]?.render_mode ?? 'auto' });
                              return;
                            }
                            const tdRect = e.currentTarget.closest('td').getBoundingClientRect();
                            // T196: Lookup fields (esp. of a select) carry option objects nested one
                            // level deeper ([{id, value:{id,value,color}}]) — the naive x.value below
                            // stringifies that nested object to "[object Object]". Build the same
                            // {label,color} chips the grid cell already renders (fmtLinked + color
                            // unwrap, mirroring the readonly/Lookup branch further down this file) so
                            // the expand popover can stack them instead of showing raw objects.
                            let expandChips = null;
                            if (editorType === 'readonly' && rendersAsLookup(schemaMapRef.current[colId])) {
                              const _lsel = schemaMapRef.current[colId]?.select_lookup === true;
                              const _llink = schemaMapRef.current[colId]?.link_lookup === true;
                              expandChips = (Array.isArray(rawV) ? rawV : rawV ? [rawV] : []).map(x => {
                                if (x === null || typeof x !== 'object') return { label: String(x ?? ''), color: null };
                                const label = fmtLinked(x) || ((_llink && !_lsel) ? 'Unnamed row' : '');
                                const color = (x.value && typeof x.value === 'object' && x.value.color) ? (brHex(x.value.color) ?? null) : null;
                                return { label, color };
                              }).filter(c => c.label);
                              if (schemaMapRef.current[colId]?.sortAlphabetically) expandChips = [...expandChips].sort((a, b) => collatorCompare(a.label, b.label));
                            }
                            const displayV = typeof rawV === 'object' && rawV !== null
                              ? (rawV?.value ?? (Array.isArray(rawV) ? rawV.map(x => typeof x === 'object' ? (x.value ?? x.title ?? '') : String(x)).filter(Boolean).join(', ') : JSON.stringify(rawV)))
                              : String(rawV ?? '');
                            setExpandCell({ rowId, colId, value: displayV, chips: expandChips, editorType, rect: tdRect, canEdit: canEdit && editorType !== 'readonly' && editorType !== 'autoNumber' && editorType !== 'linkedRecord', fieldTitle: getLabel(colId), options: getOptions(colId, statusColors) });
                          }}
                          className=""
                          style={{ ...actionMask(), zIndex:5, cursor:'pointer', color:'var(--fg-faint)', lineHeight:0, border:'none' }}
                          title={_cellDA?.title ?? 'Expand'}
                        >
                          <ExpandIcon />
                        </button>
                        )
                      )}
                      {/* Inline editor (non-overlay) */}
                      {isEditing && !isOverlay ? (
                        <div data-cell-editor style={cellBox({ height:'100%', textAlign: colAlign(colId) === 'right' ? 'right' : colAlign(colId) === 'center' ? 'center' : 'left' })}>
                          <CellEditor type={editorType} value={editingCell.value}
                            options={getOptions(colId, statusColors)}
                            onChange={v => setEditingCell(p => ({...p, value: v}))}
                            onCommit={(v) => commitCell(rowId, colId, v !== undefined ? v : editingCell.value)}
                            onCancel={() => setEditingCell(null)}
                            columnConfig={editorColumnConfig}
                            onValidationError={msg => showToast(msg)}
                            fieldTitle={getLabel(colId)}
                          />
                        </div>
                      ) : (
                        <div style={cellBox({ height:rowPx, overflow:'hidden', justifyContent: colAlign(colId) === 'right' ? 'flex-end' : colAlign(colId) === 'center' ? 'center' : 'flex-start', ...(_actionFade ? contentFade() : {}) })}>
                          {/* T1180: the cell SHAPE decides the renderer. This
                              used to be the same chain written as four nested
                              conditional expressions with the branch bodies
                              inlined as IIFEs; flattening it changes nothing
                              about which branch wins -- a right-nested ternary
                              chain and a flat one are the same expression -- it
                              just makes the chain legible and the branches
                              reviewable one at a time. */}
                          {editorType === 'file' ? (
                            <AttachmentEditCell
                              t={t}
                              raw={rawValue} rowPx={rowPx} schema={colSchema}
                              displayMode={attachmentDisplayMode} fieldTitle={colFieldTitle}
                              rowId={originalRowId} colId={colId} canEdit={canEdit}
                              dataKey={dataKey} setAttachmentModal={setAttachmentModal}
                              setBrRows={setBrRows} patchCell={patchCell} brSourceId={brSourceId}
                            />
                          ) : editorType === 'linkedRecord' ? (
                            <LinkedChipsCell raw={rawValue ?? []} rowPx={rowPx}
                              sortAlpha={colSchema?.sortAlphabetically} />
                          ) : editorType === 'singleSelect' ? (
                            <SelectChipCell raw={rawValue ?? row.original[colId]} rowPx={rowPx}
                              schema={colSchema} />
                          ) : editorType === 'multiSelect' ? (
                            <MultiSelectChipCell raw={rawValue ?? []} rowPx={rowPx}
                              schema={colSchema} />
                          ) : (richTextCols.has(colId) || editorType === 'longText') ? (
                            <RichTextCell value={cell.getValue()} maxHeight={rowPx - 8}
                              mode={colSchema?.render_mode ?? 'auto'} />
                          ) : colSchema?.attachment_lookup ? (
                            <AttachmentLookupCell
                              raw={rawValue} rowPx={rowPx} schema={colSchema}
                              displayMode={attachmentDisplayMode} fieldTitle={colFieldTitle}
                              rowId={originalRowId} colId={colId}
                              setAttachmentModal={setAttachmentModal}
                            />
                          ) : (editorType === 'readonly' && rendersAsLookup(colSchema)) ? (
                            <LookupChipsCell raw={rawValue} rowPx={rowPx} schema={colSchema} />
                          ) : ['bar', 'barValue'].includes(resolveProgressMode(widgetColConfig?.fieldFormats?.[colId])) ? (
                            /* T982: no height here - ProgressBar carries h-full, and against a
                               fixed rowPx it would fill the cell and re-centre itself, undoing
                               the top alignment. */
                            <div className="text-xs flex items-start" style={{ width: '100%' }}>
                              {flexRender(cell.column.columnDef.cell, cell.getContext())}
                            </div>
                          ) : widgetColConfig?.fieldFormats?.[colId]?.display === 'progress' ? (
                            <div className="w-full">
                              {flexRender(cell.column.columnDef.cell, cell.getContext())}
                            </div>
                          ) : (
                            <PlainValueCell
                              cell={cell} editorType={editorType} rowPx={rowPx}
                              isMultiline={_isMultilineText} isLinkStyled={_isLinkCell}
                              linkText={(editorType === 'url' || _dauActive) ? getLinkText(colId) : null}
                            />
                          )}
                        </div>
                      )}
                      {/* Overlay editor (multiSelect, longText, singleSelect) — rendered via portal into document.body
                           to escape react-grid-layout CSS transform containing block.
                           Backdrop (z:9998) catches all outside clicks; picker (z:9999) sits on top. */}
                      {isEditing && isOverlay && (
                        <SmartPortal anchor={editingCell.anchor} placement="bottom-start" onClose={() => setEditingCell(null)} zIndex={9999}>
                          <div data-cell-editor>
                            <CellEditor type={editorType} value={editingCell.value}
                              options={editorType === 'collaborators' ? getCollaboratorOptions() : getOptions(colId, statusColors)}
                              onChange={v => setEditingCell(p => ({...p, value: v}))}
                              onCommit={(v) => commitCell(rowId, colId, v !== undefined ? v : editingCell.value)}
                              onCancel={() => setEditingCell(null)}
                              onPatch={
                                editorType === 'multiSelect' ? (v) => {
                                  const _dk = dataKeyRef.current[colId] ?? colId;
                                  const _ft = fieldTitlesRef.current[colId] ?? _dk;
                                  if (brRows != null && brSourceId) {
                                    setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? { ...r, [_dk]: v } : r) ?? null);
                                    // Debounce: send PATCH only 400ms after the last toggle click in THIS cell
                                    multiSelectSaves.schedule(`${rowId}:${colId}`, () => {
                                      patchCell(brSourceId, rowId, { [_ft]: v }).catch((e) => { if (isDefiniteWriteFailure(e)) showToast(t('toast.saveFailed')); });
                                    });
                                  } else if (onPatch) {
                                    onPatch(rowId, colId, v);
                                  }
                                } :
                                editorType === 'collaborators' ? (users) => {
                                  const _dk = dataKeyRef.current[colId] ?? colId;
                                  const _ft = fieldTitlesRef.current[colId] ?? _dk;
                                  if (brRows != null && brSourceId) {
                                    setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? { ...r, [_dk]: users } : r) ?? null);
                                    patchCell(brSourceId, rowId, { [_ft]: users.map(u => ({ id: u.id })) }).catch((e) => { if (isDefiniteWriteFailure(e)) showToast(t('toast.saveFailed')); });
                                  }
                                } : undefined
                              }
                              columnConfig={editorColumnConfig}
                              fieldTitle={getLabel(colId)}
                            />
                          </div>
                        </SmartPortal>
                      )}
                      {cellErrorMsg && (
                        <SmartPortal anchor={tdRef} placement="bottom-start" zIndex={10000}>
                          <div className="text-2xs" style={{ background:'#ef4444', color:'#fff' /* edablo-lint-allow-literal (white on danger) */, lineHeight:1.3, padding:'3px 7px', borderRadius:'calc(8px * var(--radius-factor, 1))', maxWidth:260, whiteSpace:'normal', boxShadow:'var(--shadow-menu)', pointerEvents:'none' }}>
                            {cellErrorMsg}
                          </div>
                        </SmartPortal>
                      )}
                      {((_cellHL?.animation || '').includes('edabloFlash')) && row.original?._lmb?.name && (
                        <div style={{ position:'absolute', top:1, right:1, zIndex:22, pointerEvents:'none' }}>
                          <FlashAuthor lmb={row.original._lmb} size={14} />
                        </div>
                      )}
                      {/* T1175: the AI mark yields to the change-flash avatar (transient, somebody
                          else's edit). T1963: the same element shows a running fill, a failed one,
                          and Recompute on row hover. `brSourceId` is the table id on this path. */}
                      <AiFillOverlay tableId={brSourceId} rowId={rowId} colId={colId} aiFill={colSchema?.aiFill === true}
                        canEdit={canEdit} hover={isRowHovered && !isEditing}
                        showMark={!(((_cellHL?.animation || '').includes('edabloFlash')) && row.original?._lmb?.name) && !isEditing} />
                    </td>
                  );
}
