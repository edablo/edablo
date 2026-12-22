// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/HeaderRow.jsx - table <thead> (extracted from TableGrid, S8.6)
import { useContext, useState, useRef } from 'react';
import { useTableGridHeader } from './TableGridContext';   // T1479 slice 5
import portal from '../../utils/portal';
import { sevColor, brokenMessage } from '../../utils/healthSeverity';
import { CheckSquare, Square, Plus, Info, AlertTriangle, ChevronUp, ChevronDown } from 'lucide-react';
import { ACCENT } from '../../constants';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import HeaderTintContext from '../../state/headerTintContext';
import { countWrappedLines, HEADER_LINE_HEIGHT } from '../../utils/headerTextWrap';
import { longPressProps } from '../../utils/longPress';   // T711: column menu by touch long-press
import { leadColWidth } from './tableHelpers';   // T1945

// Instant hover tooltip for field descriptions (replaces sluggish native title=).
// Uses createPortal so it escapes sticky thead / transformed parents.
function DescBadge({ text }) {
  const [pos, setPos] = useState(null);
  const ref = useRef(null);
  const show = () => {
    if (!ref.current) return;
    const r = ref.current.getBoundingClientRect();
    setPos({ left: r.left, top: r.bottom + 5 });
  };
  return (
    <>
      <span ref={ref} onMouseEnter={show} onMouseLeave={() => setPos(null)}
        style={{ display:'inline-flex', lineHeight:0, flexShrink:0, cursor:'default' }}>
        <Info size={12} style={{ color:'var(--fg-faint)', marginTop:2 }} />
      </span>
      {pos && portal(
        <div className="text-xs" style={{ position:'fixed', left: pos.left, top: pos.top, zIndex:9999,
                      background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                      boxShadow:'var(--shadow-menu)', padding:'6px 10px',
                      maxWidth:280, color:'var(--fg-2)', lineHeight:1.5,
                      pointerEvents:'none', whiteSpace:'pre-wrap' }}>
          {text}
        </div>,
        document.body
      )}
    </>
  );
}

// T179: broken-field marker on a Raw Data column header (Airtable-style). Shown
// when the field's own definition references a deleted field (formula / lookup /
// rollup / count / link). Portal tooltip names the last-known dead target(s);
// click opens the table Dependencies overview. Only Raw Data supplies brokenFor
// via HeaderTintContext (null elsewhere -> no triangle).
// T1149 S2: the marker now carries SEVERITY, so it agrees with the Raw Data
// status dot and the Topbar pill instead of painting both grades red. Colour and
// wording come from utils/healthSeverity — one source, so the three surfaces
// cannot drift apart again.
function BrokenBadge({ names, severity }) {
  const [pos, setPos] = useState(null);
  const ref = useRef(null);
  const show = () => { if (!ref.current) return; const r = ref.current.getBoundingClientRect(); setPos({ left: r.left, top: r.bottom + 5 }); };
  const msg = brokenMessage(names);
  const col = sevColor(severity);
  return (
    <>
      <span ref={ref} onMouseEnter={show} onMouseLeave={() => setPos(null)}
        onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent('edablo:open-table-deps')); }}
        title={msg}
        style={{ display:'inline-flex', lineHeight:0, flexShrink:0, cursor:'pointer', marginTop:1 }}>
        <AlertTriangle size={12} style={{ color: col }} />
      </span>
      {pos && portal(
        <div className="text-xs" style={{ position:'fixed', left: pos.left, top: pos.top, zIndex:9999,
                      background:'var(--surface)', border:'1px solid ' + col, borderRadius:'calc(8px * var(--radius-factor, 1))',
                      boxShadow:'var(--shadow-menu)', padding:'6px 10px',
                      maxWidth:280, color: col, lineHeight:1.5,
                      pointerEvents:'none', whiteSpace:'pre-wrap' }}>
          {msg}
        </div>,
        document.body
      )}
    </>
  );
}

// T1932 (variant C, the maintainer 2026-10-19): the sort indicator lives UNDER the column
// name, never beside it -- the old arrow sat on the cell's left edge at mid height
// and covered the first letters ("↓Data"), worst in tight columns. A sorted column
// gets a chevron centred under the name and a 2px bar across the full width at the
// bottom; level 1 in accent (plus a light tint of the cell), level 2+ in grey.
// Every column of a sortable table reserves the band, so toggling never jumps.
const SORT_BAND = 15;   // 13px chevron row + 2px bar, below the label
function SortMark({ dir, level }) {
  const first = level === 0;
  const Icon = dir === 'asc' ? ChevronUp : ChevronDown;
  return (<>
    <span aria-hidden="true" style={{ position:'absolute', left:'50%', bottom:2, transform:'translateX(-50%)', lineHeight:0, pointerEvents:'none' }}>
      <Icon size={12} strokeWidth={2.5} style={{ color: first ? 'var(--accent)' : 'var(--fg-muted)' }} />
    </span>
    <span aria-hidden="true" style={{ position:'absolute', left:0, right:0, bottom:0, height:2, background: first ? 'var(--accent)' : 'var(--fg-faint)', pointerEvents:'none' }} />
  </>);
}

export default function HeaderRow() {
  // T1479 slice 5: fifty props became one context. Names, order, defaults and
  // the comments explaining them are UNCHANGED -- the same list, read from an
  // object instead of from a signature.
  // SIX of the fifty were already dead: colAlign, fieldType, headerMenu,
  // isLocked, setHeaderMenu, setHeaderMenuAnchor -- passed, declared, never
  // read; three of them the tail of T1498, which removed their last use and
  // left the props. Twelve per cent of this boundary was names that did
  // nothing, and as PROPS none of it was visible: an unused prop is not an
  // unused variable. Measured with unreadParams() before the move.
  const {
  table,
  selectableRows = null,   // T2274: tree mode -> the HITS (path rows and search misses are not "all")
  allowCopy,
  allowDelete,
  allowBulkEdit,
  allowEnlarge = false,
  allowFillHandle,
  gridLinesV = true,
  selectedRows,
  setSelectedRows,
  colHidden,
  dragOverColId,
  setDragOverColId,
  isDev,
  onColReorder,
  dragColRef,
  widgetColConfig,
  editingHeader,
  setEditingHeader,
  editingLabel,
  setEditingLabel,
  fieldTitlesRef,
  setColLabels,
  onColumnPropChange,
  getLabel,
  getDescription = null,
  sorting,
  allowUserSort,
  allowColMenu = false,
  onColumnSettings,
  DEFAULT_LABELS,
  showFieldTypeIcons = false,
  highlightedColId = null,
  activeMenuColId = null,
  headerSel = null,          // T1091 S1: {has, select, count, clear} - null = feature off
  getFieldUidt,
  frozenColsMap = null,
  colWindow = null,
  onLeadColContextMenu = null,
  showLeadCol = true, treeOn = false,   // T2085: a hierarchy widens the lead column for its chevron
  allowUserResizeColumns = false,
  addFieldColumn = false,
  onAddField = null,
  addColumnPicker = false,
  onAddColumnPick = null,
} = useTableGridHeader();

  const tintCtx = useContext(HeaderTintContext);   // Raw Data type X-ray (null elsewhere → no-op)
  // T1091 S1: modifier-click on a header is a SELECTION gesture, not a sort.
  // Returns true when consumed, so the label's sort handler skips that click;
  // stopPropagation keeps the <th>-level handler from toggling the same column
  // a second time on the way up.
  const selectHeader = (colId, e) => {
    if (!headerSel?.select(colId, e)) return false;
    e.preventDefault();
    e.stopPropagation();
    return true;
  };
  // Lead column is independent: it shows when row numbers are requested OR a
  // row operation (copy/delete/enlarge) needs the selection cell.
  const hasLeadCol = showLeadCol || allowCopy || allowDelete || allowBulkEdit || allowEnlarge;

  // T128: header row height computed from ALL columns (not just the ones
  // currently inside the horizontal-virtualization window, `colWindow`) so it
  // stays fixed across horizontal scroll — previously the row re-sized to the
  // tallest VISIBLE header on every scroll tick, causing a visible jump
  // between e.g. 2-line and 3-line heights as different columns scrolled in.
  // Manual signature-cache (not useMemo): several of the inputs (getLabel,
  // getDescription) are recreated every TableGrid render (incl. on scroll),
  // which would defeat a dependency-array memo; comparing a cheap string
  // signature avoids re-running the canvas measurement unless labels/widths/
  // hidden-set actually changed.
  const _padB = (allowUserSort || sorting?.length > 0) ? SORT_BAND : 8;   // T1932: band reserved on sortable tables
  const _hhRef = useRef({ sig: '', height: HEADER_LINE_HEIGHT + 8 + _padB });
  const _allHeaders = table.getHeaderGroups()[0]?.headers || [];
  let _hhSig = (showFieldTypeIcons ? 'i;' : '') + _padB + ';';
  for (const h of _allHeaders) {
    if (colHidden[h.column.id]) continue;
    _hhSig += h.column.id + ':' + h.getSize() + ':' + getLabel(h.column.id) + (getDescription?.(h.column.id) ? ':d' : '') + '|';
  }
  let headerRowHeight = _hhRef.current.height;
  if (_hhSig !== _hhRef.current.sig) {
    const TH_PAD_H = 20, TH_PAD_V = 16, ICON_W = 15, DESC_W = 16; // px-[10px]*2, py-2*2, icon+gap, badge+gap
    let maxLines = 1;
    for (const h of _allHeaders) {
      if (colHidden[h.column.id]) continue;
      let avail = h.getSize() - TH_PAD_H;
      if (showFieldTypeIcons && getFieldUidt) avail -= ICON_W;
      if (getDescription?.(h.column.id)) avail -= DESC_W;
      const lines = countWrappedLines(getLabel(h.column.id), Math.max(avail, 10));
      if (lines > maxLines) maxLines = lines;
    }
    headerRowHeight = maxLines * HEADER_LINE_HEIGHT + TH_PAD_V - 8 + _padB;
    _hhRef.current = { sig: _hhSig, height: headerRowHeight };
  }

  return (
          <thead className="group/hdr" style={{ position: 'sticky', top: 0, zIndex: 10 }}>
            {table.getHeaderGroups().map(hg => (
              <tr key={hg.id} className="bg-canvas border-b border-line" style={{ height: headerRowHeight }}>
                                {hasLeadCol && (() => {
                  const _thSt = {width:leadColWidth(hasLeadCol, allowEnlarge, treeOn),padding:0,background:'var(--canvas)', borderRight: allowFillHandle ? '1px solid var(--line)' : (gridLinesV ? '1px solid var(--surface-2)' : undefined), borderBottom: allowFillHandle ? '1px solid var(--line)' : undefined, borderTop: allowFillHandle ? '1px solid var(--line)' : undefined, ...(frozenColsMap ? { position:'sticky', left:0, zIndex:13 } : {})};
                  if (!(allowCopy || allowDelete || allowBulkEdit)) return <th key="_cb" style={_thSt} className="border-b border-line"
                    onContextMenu={onLeadColContextMenu ? e => { e.preventDefault(); e.stopPropagation(); const cx=e.clientX,cy=e.clientY; onLeadColContextMenu({getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}); } : undefined}
                    {...longPressProps(onLeadColContextMenu ? e => { const cx=e.clientX,cy=e.clientY; onLeadColContextMenu({getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}); } : null)}   /* T1346: lead-column menu by long-press */
                  ></th>;
                  const _sr = selectableRows || table.getRowModel().rows;
                  const _aS = _sr.length>0 && _sr.every(r=>selectedRows.has(r.original.Id??r.original.id));
                  const _pS = !_aS && _sr.some(r=>selectedRows.has(r.original.Id??r.original.id));
                  return (
                    <th key="_cb" style={_thSt} className="border-b border-line"
                      onContextMenu={onLeadColContextMenu ? e => { e.preventDefault(); e.stopPropagation(); const cx=e.clientX,cy=e.clientY; onLeadColContextMenu({getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}); } : undefined}
                    {...longPressProps(onLeadColContextMenu ? e => { const cx=e.clientX,cy=e.clientY; onLeadColContextMenu({getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}); } : null)}   /* T1346: lead-column menu by long-press */>
                      <div onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();if(_aS){setSelectedRows(new Set());}else{setSelectedRows(new Set(_sr.map(r=>r.original.Id??r.original.id)));}}}
                        style={{display:'flex',alignItems:'center',justifyContent:'center',padding:'8px 0',cursor:'pointer'}}>
                        {_aS?<CheckSquare size={14} fill="var(--accent)" stroke="white" strokeWidth={2.5}/>:_pS?<CheckSquare size={14} fill="rgb(var(--accent-rgb) / 0.5)" stroke="white" strokeWidth={2.5}/>:<Square size={14} fill="none" stroke="var(--fg-faint)" strokeWidth={2}/>}
                      </div>
                    </th>);
                })()}
                {(() => {
                  const _hs = hg.headers.filter(h => !colHidden[h.column.id]);
                  const _lastColId = _hs.length ? _hs[_hs.length - 1].column.id : null;
                  let _seq;
                  if (colWindow) {
                    // T109-S2: windowed header. Frozen (sticky) headers always render;
                    // the rest are windowed with pad-th's reserving off-screen width so
                    // horizontal scroll + column alignment with body/footer stay exact.
                    const _fro = _hs.filter(h => colWindow.frozenIds.has(h.column.id));
                    const _rest = _hs.filter(h => !colWindow.frozenIds.has(h.column.id));
                    _seq = [
                      ..._fro.map((h, i) => ({ h, vIdx: i })),
                      { pad: colWindow.padLeft, key: '_hpadL' },
                      ...colWindow.items.map(vi => ({ h: _rest[vi.index], vIdx: vi.index })),
                      { pad: colWindow.padRight, key: '_hpadR' },
                    ];
                  } else {
                    _seq = _hs.map((h, _vIdx) => ({ h, vIdx: _vIdx }));
                  }
                  return _seq.map((d) => {
                  if (d.pad != null) return d.pad > 0 ? <th key={d.key} aria-hidden="true" style={{ width: d.pad, padding: 0, border: 'none', background: 'var(--canvas)' }} /> : null;
                  const h = d.h; const _vIdx = d.vIdx;
                  if (!h) return null;
                  const _isLast = h.column.id === _lastColId;
                  const _isHL = highlightedColId === h.column.id;
                  const _isMenuActive = activeMenuColId === h.column.id;
                  const _isSel = !!headerSel?.has(h.column.id);   // T1091 S1
                  const _frozenLeft = frozenColsMap?.[h.column.id];
                  const _isPrimary = _frozenLeft != null;
                  // Type X-ray (Raw Data only; tintCtx is null elsewhere → no-op).
                  // Three modes driven by tintCtx.mode:
                  //   null / off  → no tint
                  //   'all'       → every column gets its type colour
                  //   uidt string → only that type gets colour, others go neutral (grey bg)
                  const _xrUidt = tintCtx ? (tintCtx.uidtFor?.(h.column.id) ?? (getFieldUidt ? getFieldUidt(h.column.id) : '')) : '';
                  const _mode   = tintCtx?.mode ?? null;
                  const _broken = tintCtx?.brokenFor?.(h.column.id) || null;   // T179
                  const _tint   = !_mode ? null
                    : _mode === 'all' ? tintCtx.colorFor(_xrUidt)
                    : _xrUidt === _mode ? tintCtx.colorFor(_xrUidt)
                    : null;  // non-matching → original header colour (no tint)
                  const _sortDir = h.column.getIsSorted(); const _sortLvl = _sortDir ? sorting.findIndex(s => s.id === h.column.id) : -1;   // T1932
                  return (
                  <th key={h.id}
                    data-colid={h.column.id}
                    className="px-[10px] pt-2 text-xs font-medium text-fg-muted select-none border-r border-transparent"
                    style={{ width: h.getSize(), position:'relative', verticalAlign:'top', minWidth:0, paddingBottom: _padB, background: (_isHL || _isMenuActive || _isSel) ? 'linear-gradient(rgb(var(--accent-tint-rgb) / 0.12),rgb(var(--accent-tint-rgb) / 0.12)),var(--canvas)' : (_tint ? `linear-gradient(${_tint},${_tint}),var(--canvas)` : (_sortLvl === 0 ? 'linear-gradient(rgb(var(--accent-tint-rgb) / 0.08),rgb(var(--accent-tint-rgb) / 0.08)),var(--canvas)' : 'var(--canvas)')), textAlign: 'left', borderRight: allowFillHandle ? '1px solid var(--line)' : (gridLinesV ? '1px solid var(--surface-2)' : undefined), borderBottom: '1px solid var(--line)', boxShadow: dragOverColId?.id === h.column.id ? (dragOverColId.side === 'left' ? '-2px 0 0 0 '+ACCENT : '2px 0 0 0 '+ACCENT) : (_isHL || _isMenuActive || _isSel) ? '0 0 0 2px var(--accent) inset' : undefined, transition:'box-shadow 0.08s, background 0.12s', ...(_isPrimary ? { position:'sticky', left:_frozenLeft, zIndex:12, boxShadow:'var(--shadow-frozen)' } : {}) }} /* edablo-lint-allow-shadow (drag-over edge indicator, a line not a lift) */
                    draggable={isDev && !!onColReorder}
                    onDragStart={isDev && onColReorder ? e => { dragColRef.current = h.column.id; e.dataTransfer.effectAllowed = 'move'; } : undefined}
                    onDragEnd={isDev && onColReorder ? () => { dragColRef.current = null; setDragOverColId(null); } : undefined}
                    onDragOver={isDev && onColReorder ? e => { e.preventDefault(); if (!dragColRef.current || dragColRef.current === h.column.id) return; const rect = e.currentTarget.getBoundingClientRect(); const side = (e.clientX - rect.left) < rect.width / 2 ? 'left' : 'right'; setDragOverColId(prev => (prev?.id === h.column.id && prev?.side === side) ? prev : { id: h.column.id, side }); } : undefined}
                    onDragLeave={isDev && onColReorder ? e => { if (!e.currentTarget.contains(e.relatedTarget)) setDragOverColId(p => p?.id === h.column.id ? null : p); } : undefined}
                    onDrop={isDev && onColReorder ? e => { e.preventDefault(); const info = dragOverColId; setDragOverColId(null); const fid = dragColRef.current; dragColRef.current = null; if (!fid || fid === h.column.id) return; const fullOrd = (widgetColConfig?.colOrder?.length > 0 ? [...widgetColConfig.colOrder] : Object.keys(widgetColConfig?.columns ?? {})); const fi = fullOrd.indexOf(fid); const ti = fullOrd.indexOf(h.column.id); if (fi < 0 || ti < 0) return;
                      /* T1091 S4: a drag that starts on a SELECTED header moves the whole
                         selection as one contiguous block, in its current visible order.
                         A drag that starts outside the selection stays a single-column
                         move, so the old gesture is untouched. */
                      const moving = (headerSel?.has(fid) && headerSel.ids.length > 1)
                        ? headerSel.ids.filter(id => fullOrd.indexOf(id) >= 0)
                        : [fid];
                      if (moving.indexOf(h.column.id) >= 0) return;   /* dropped inside the block itself */
                      const side = info?.side ?? 'right'; const newOrd = fullOrd.filter(id => moving.indexOf(id) < 0); const insertAt = newOrd.indexOf(h.column.id) + (side === 'right' ? 1 : 0); newOrd.splice(insertAt, 0, ...moving); onColReorder(newOrd); } : undefined}
                    onClick={headerSel ? e => { selectHeader(h.column.id, e); } : undefined}
                    onContextMenu={allowColMenu && editingHeader !== h.column.id ? e => { e.preventDefault(); e.stopPropagation(); const cx=e.clientX,cy=e.clientY; const anchor={getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}; onColumnSettings?.(h.column.id, anchor); } : undefined}
                    {...longPressProps(allowColMenu && editingHeader !== h.column.id ? e => { const cx=e.clientX,cy=e.clientY; const anchor={getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}; onColumnSettings?.(h.column.id, anchor); } : null)}>
                    <div className="flex items-start gap-1" style={{ minWidth:0 }}>
                      {/* Field type icon — raw data only (showFieldTypeIcons). Top-aligned: stays on first line when label wraps. */}
                      {showFieldTypeIcons && getFieldUidt && editingHeader !== h.column.id && (
                        <FieldTypeIcon uidt={getFieldUidt(h.column.id)} size={12}
                          style={{ flexShrink:0, color:'var(--fg-faint)', opacity:0.7, marginTop:2 }} />
                      )}
                      {editingHeader === h.column.id ? (
                        <input autoFocus value={editingLabel}
                          onChange={e => setEditingLabel(e.target.value)}
                          placeholder={DEFAULT_LABELS[h.column.id] ?? fieldTitlesRef.current[h.column.id] ?? h.column.id}
                          onBlur={e => { const v = e.target.value.trim(); if (v) { setColLabels(p => ({...p, [h.column.id]: v})); onColumnPropChange?.(h.column.id, 'customLabel', v); } else { setColLabels(p => { const n={...p}; delete n[h.column.id]; return n; }); onColumnPropChange?.(h.column.id, 'customLabel', undefined); } setEditingHeader(null); }}
                          onKeyDown={e => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') setEditingHeader(null); }}
                          onClick={e => e.stopPropagation()}
                          className="bg-surface border border-accent rounded-lg px-1 py-0.5 outline-none text-fg text-xs font-semibold flex-1"
                        />
                      ) : (
                        <span className={"flex-1 min-w-0 break-words" + (allowUserSort ? " cursor-pointer hover:text-fg-2" : " cursor-default")}
                          title={getLabel(h.column.id) /* T1913: full name on hover; wraps anywhere (the maintainer 2026-10-18), 64px min width */}
                          style={_isMenuActive ? { color: ACCENT } : undefined}
                          onClick={(allowUserSort || headerSel) ? (e) => {
                            if (selectHeader(h.column.id, e)) return;
                            if (allowUserSort) h.column.getToggleSortingHandler()(e);
                          } : undefined}>
                          {getLabel(h.column.id)}
                        </span>
                      )}
                      {editingHeader !== h.column.id && _broken && (
                        <BrokenBadge names={_broken.names} severity={_broken.severity} />
                      )}
                      {editingHeader !== h.column.id && getDescription?.(h.column.id) && (
                        <DescBadge text={getDescription(h.column.id)} />
                      )}
                    </div>

                    {_sortDir && <SortMark dir={_sortDir} level={_sortLvl} />}

                    {allowUserResizeColumns && (<>
                      {_vIdx === 0 && (
                        <div className="absolute left-0 top-0 h-full w-px pointer-events-none group-hover/hdr:bg-line" />
                      )}
                      {/* Last column: inset the grab ~8px so it clears the RGL
                          widget east-resize handle (right:0,width:8px,z-index:30),
                          which otherwise wins the hit-test on record-detail table
                          widgets — the sticky thead (z-index:10) traps this handle
                          below it. Extreme-right 8px stays widget-widen; the strip
                          just inside is column-resize. */}
                      <div onMouseDown={e => { e.stopPropagation(); e.preventDefault(); h.getResizeHandler()(e); }} onTouchStart={h.getResizeHandler()}
                        className="col-resize-handle absolute top-0 h-full cursor-col-resize select-none touch-none flex justify-end"
                        style={_isLast ? { right: 8, width: 14 } : { right: 0, width: 4 }}>
                        <div className={'h-full w-px ' + (h.column.getIsResizing() ? 'bg-fg-muted' : 'group-hover/hdr:bg-line')} />
                      </div>
                    </>)}
                  </th>
                  );
                });
                })()}
                {/* Raw Data: trailing "+" header cell → create a field at the end
                    of the table. Header-only affordance (no matching body cell),
                    mirroring Airtable's add-field column. */}
                {addFieldColumn && onAddField && (
                  <th key="_addfield"
                    title="Add field"
                    onMouseDown={e => e.stopPropagation()}
                    onClick={e => { e.stopPropagation(); onAddField(); }}
                    className="px-2 py-2 select-none cursor-pointer text-fg-faint hover:text-accent hover:bg-surface-2"
                    style={{ width: 44, minWidth: 44, textAlign: 'center', verticalAlign: 'middle', background: 'var(--canvas)', borderBottom: allowFillHandle ? '1px solid var(--line)' : undefined }}>
                    <Plus size={14} style={{ display: 'inline-block' }} />
                  </th>
                )}
                {/* Designer: "+" affordance at the end of the header row ->
                    popover listing the columns hidden in THIS view (reveal, not
                    create). Mutually exclusive with the Raw Data add-FIELD "+"
                    above so the row never ends with two plus cells.
                    ZERO-WIDTH CELL on purpose: a real 44px <th> pushed the row
                    past the table's declared width (tableLayout:fixed +
                    width=getTotalSize()), so the scroll container gained 44px of
                    overflow and showed a horizontal scrollbar that LIVE (no "+")
                    never had. The cell now measures 0 and the icon is painted
                    INWARD over the tail of the last header cell, offset from the
                    right edge so it clears that column's resize handle. */}
                {addColumnPicker && !addFieldColumn && onAddColumnPick && (
                  <th key="_addcolpick"
                    style={{ width: 0, minWidth: 0, maxWidth: 0, padding: 0, position: 'relative', overflow: 'visible',
                             background: 'transparent', borderBottom: allowFillHandle ? '1px solid var(--line)' : undefined }}>
                    <span
                      title="Show a hidden column"
                      onMouseDown={e => e.stopPropagation()}
                      onClick={e => { e.stopPropagation(); onAddColumnPick(e.currentTarget); }}
                      onMouseEnter={e => { e.currentTarget.style.opacity = '1'; }}
                      onMouseLeave={e => { e.currentTarget.style.opacity = '0.4'; }}
                      style={{ position: 'absolute', right: 10, top: '50%', transform: 'translateY(-50%)',
                               display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                               width: 20, height: 20, borderRadius: 'calc(8px * var(--radius-factor, 1))',
                               color: 'var(--fg-muted)', opacity: 0.4, cursor: 'pointer', zIndex: 3 }}>
                      <Plus size={14} />
                    </span>
                  </th>
                )}
              </tr>
            ))}
          </thead>
  );
}
