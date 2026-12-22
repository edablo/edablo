// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/BulkEditModal.jsx
// T827: bulk "Edit cells" for the row-selection bar (and the row context menu).
// Shows the widget's visible, EDITABLE columns (readonly / autonumber / locked /
// role-blocked are filtered out by the caller), one per-type value editor and
// Apply / Clear. The box is draggable by its header and resizable by the
// bottom-right corner (useModalResize -- centered box, 2x delta) so it can be
// moved off the cells the user wants to watch.
// Value SHAPES mirror what the single-cell editors send through patchCell
// (multi-select joined string is normalized server-side in validate_write):
//   text family -> string ('' clears)      number/rating/duration -> number (null clears)
//   checkbox -> boolean                    date -> 'YYYY-MM-DD', dateTime -> ISO (null clears)
//   singleSelect -> option label / null    multiSelect -> 'A, B' joined labels ('' clears)
//   collaborators -> [{id}] (display keeps full user objects)
//   linkedRecord -> PATCH [ids], optimistic [{id,value}]
//   attachment -> CLEAR ONLY in v1 (there is no bulk upload path)
// Apply payloads: {kind:'set', patchVal, displayVal} for constants, or
// {kind:'adjust', adj:{op:'numAdd'|'dateAdd', ...}} for per-row relative edits
// ("add N days" / "add amount") -- the caller computes each row's value from
// its CURRENT one and skips rows with an empty/invalid base.
// The caller (TableGrid.handleBulkEditApply) owns the rest of the operation
// contract (T775): optimistic rows, ONE batched bulkPatchCells request,
// undoStore registration (single Ctrl+Z reverts everything) and rollback.
import { useState, useEffect } from 'react';
import portal from '../../utils/portal';
import { X, Star, Square, CheckSquare, Loader2, SquarePen } from 'lucide-react';
import useEscapeKey from '../../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../../hooks/useModalResize';
import { coercePasteValue, clearValueFor } from './tableHelpers';
import { brHex } from './columnHelpers';
import { getBrLinkOptions } from '../../api/baserow';
import startPointerDrag from '../../utils/pointerDrag';

import { Z } from '../../constants';   // T1598: the layer scale
const TEXTY = ['text', 'email', 'phone', 'url'];
const ADJUSTABLE = ['number', 'date', 'dateTime'];

const INPUT_ST = { width: '100%', boxSizing: 'border-box', padding: '8px 10px', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--surface)', color: 'var(--fg)', outline: 'none' };
const BTN_GHOST = { padding: '7px 12px', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'transparent', cursor: 'pointer' };

// What "Clear field" writes, per editor type.
// T1291: the per-type clear value moved to tableHelpers.clearValueFor, so this
// button and the Delete key over a cell selection cannot drift apart. The move
// also FIXED this button on rating columns: the old default branch sent null,
// which validate.py refuses ("This field may not be null."), so "Clear field"
// on a rating column had always 422'd. Every other type is byte-identical.
const clearShape = (t) => { const v = clearValueFor(t); return { kind: 'set', patchVal: v, displayVal: v }; };

export default function BulkEditModal({ cols = [], count = 0, tableId, collaborators = [], onApply, onClose }) {
  const [col, setCol] = useState(cols.length === 1 ? cols[0] : null);
  const [busy, setBusy] = useState(false);
  // per-type editor state (all reset when the field changes)
  const [txt, setTxt] = useState('');
  const [adjMode, setAdjMode] = useState('set'); // 'set' | 'add' (number / date / dateTime)
  const [adjTxt, setAdjTxt] = useState('');
  const [boolVal, setBoolVal] = useState(true);
  const [rate, setRate] = useState(0);
  const [dateVal, setDateVal] = useState('');
  const [dtVal, setDtVal] = useState('');
  const [selOne, setSelOne] = useState(null);
  const [selMany, setSelMany] = useState([]);   // multiSelect labels
  const [selUsers, setSelUsers] = useState([]); // collaborator user objects (display shape)
  const [linkQuery, setLinkQuery] = useState('');
  const [linkOpts, setLinkOpts] = useState([]);
  const [linkBusy, setLinkBusy] = useState(false);
  const [picked, setPicked] = useState([]);     // linked rows [{id,label}]
  const [pos, setPos] = useState(null);         // null = centered; {x,y} = dragged center (px)
  const { boxRef, sizeStyle, startResize } = useModalResize({ minW: 460, minH: 300 });
  useEscapeKey(onClose);

  useEffect(() => { // field switch -> blank editor
    setTxt(''); setAdjMode('set'); setAdjTxt(''); setBoolVal(true); setRate(0); setDateVal(''); setDtVal('');
    setSelOne(null); setSelMany([]); setSelUsers([]); setLinkQuery(''); setLinkOpts([]); setPicked([]);
  }, [col?.id]);

  // linked-record candidate search (debounced; empty query lists the first page)
  useEffect(() => {
    if (col?.type !== 'linkedRecord') return;
    let dead = false;
    setLinkBusy(true);
    const h = setTimeout(() => {
      getBrLinkOptions(tableId, col.id, linkQuery.trim())
        .then(res => {
          if (dead) return;
          const list = Array.isArray(res) ? res : (res?.options ?? res?.list ?? []);
          setLinkOpts(list.map(o => ({ id: o.id, label: o.label ?? o.value ?? String(o.id) })));
        })
        .catch(() => { if (!dead) setLinkOpts([]); })
        .finally(() => { if (!dead) setLinkBusy(false); });
    }, 250);
    return () => { dead = true; clearTimeout(h); };
  }, [col?.id, col?.type, linkQuery, tableId]);

  // Drag by the header: keep the translate(-50%,-50%) CENTER anchor (that is
  // also what makes useModalResize's 2x delta correct) and move the anchor
  // point itself. Lightly clamped so the header can never leave the viewport.
  const startDrag = (e) => {
    if (e.button != null && e.button !== 0) return;
    const el = boxRef.current;
    if (!el) return;
    e.preventDefault();
    const rect = el.getBoundingClientRect();
    const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
    const sx = e.clientX, sy = e.clientY;
    // T857: pointer events, so the modal also drags by its header on touch.
    startPointerDrag(e, { onMove: (mv) => {
      const x = Math.min(Math.max(cx + (mv.clientX - sx), 80), window.innerWidth - 80);
      const y = Math.min(Math.max(cy + (mv.clientY - sy), 60), window.innerHeight - 60);
      setPos({ x, y });
    } });
  };

  const opts = (col?.options ?? []).map(o => typeof o === 'object'
    ? { title: String(o.value ?? o.title ?? ''), color: o.color ?? null }
    : { title: String(o), color: null });
  const optDot = (c) => !c ? null : (String(c).startsWith('#') ? c : (brHex(c) ?? 'var(--surface-2)'));
  const ratingMax = Number(col?.meta?.max_value ?? col?.meta?.maxRating ?? 5) || 5;
  const showAdjust = ADJUSTABLE.includes(col?.type ?? '');

  const buildResult = () => { // null = nothing valid to apply yet (Apply disabled)
    const t = col?.type;
    if (!t || t === 'file') return null;
    if (showAdjust && adjMode === 'add') {
      if (t === 'number') {
        const r = coercePasteValue(adjTxt, 'number');
        return r.ok && r.value != null ? { kind: 'adjust', adj: { op: 'numAdd', amount: r.value } } : null;
      }
      const days = parseInt(String(adjTxt).trim(), 10);
      if (!Number.isFinite(days) || String(days) !== String(adjTxt).trim()) return null;
      return { kind: 'adjust', adj: { op: 'dateAdd', days, withTime: t === 'dateTime' } };
    }
    if (TEXTY.includes(t) || t === 'longText') return { kind: 'set', patchVal: txt, displayVal: txt };
    if (t === 'number' || t === 'duration') {
      const r = coercePasteValue(txt, t);
      return r.ok && r.value != null ? { kind: 'set', patchVal: r.value, displayVal: r.value } : null;
    }
    if (t === 'rating') return rate > 0 ? { kind: 'set', patchVal: rate, displayVal: rate } : null;
    if (t === 'checkbox') return { kind: 'set', patchVal: boolVal, displayVal: boolVal };
    if (t === 'date') return dateVal ? { kind: 'set', patchVal: dateVal, displayVal: dateVal } : null;
    if (t === 'dateTime') {
      if (!dtVal) return null;
      const d = new Date(dtVal);
      return Number.isNaN(d.getTime()) ? null : { kind: 'set', patchVal: d.toISOString(), displayVal: d.toISOString() };
    }
    if (t === 'singleSelect') return selOne != null ? { kind: 'set', patchVal: selOne, displayVal: selOne } : null;
    if (t === 'multiSelect') {
      if (!selMany.length) return null;
      const j = selMany.join(', ');
      return { kind: 'set', patchVal: j, displayVal: j };
    }
    // Collaborators: PATCH the [{id}] shape (mirrors the inline editor,
    // EditableCell users.map(u => ({id: u.id}))); the row keeps full objects.
    if (t === 'collaborators') return selUsers.length
      ? { kind: 'set', patchVal: selUsers.map(u => ({ id: u.id })), displayVal: selUsers }
      : null;
    if (t === 'linkedRecord') return picked.length
      ? { kind: 'set', patchVal: picked.map(p => p.id), displayVal: picked.map(p => ({ id: p.id, value: p.label })) }
      : null;
    return null;
  };
  const result = buildResult();

  const run = async (payload) => {
    if (!col || busy) return;
    setBusy(true);
    try { await onApply(col, payload); } finally { onClose(); }
  };

  const modeBtn = (v, label) => (
    <button key={v} onClick={() => setAdjMode(v)}
      className={'text-xs ' + (adjMode === v ? 'bg-accent-bg border-accent text-accent-strong' : 'border-line text-fg-2 hover:bg-canvas')}
      style={{ padding: '5px 12px', fontWeight: 500, borderWidth: 1, borderStyle: 'solid', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: adjMode === v ? undefined : 'transparent', cursor: 'pointer' }}>
      {label}
    </button>
  );

  const checkRow = (key, on, onClick, label, dot = undefined) => (
    <div key={key} onClick={onClick}
      className={'text-xs ' + (on ? 'text-accent-strong font-medium' : 'text-fg-2 hover:bg-canvas')}
      style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '7px 10px', cursor: 'pointer' }}>
      {on
        ? <CheckSquare size={14} fill="var(--accent)" stroke="var(--accent-fg)" strokeWidth={2.5} style={{ flexShrink: 0 }} />
        : <Square size={14} stroke="var(--fg-faint)" strokeWidth={2} style={{ flexShrink: 0 }} />}
      {dot !== undefined && dot !== null && <span style={{ width: 10, height: 10, borderRadius: '50%', background: dot, flexShrink: 0 }} />}
      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
    </div>
  );

  const editor = () => {
    const t = col?.type;
    if (!col) return <div className="text-sm" style={{ color: 'var(--fg-faint)', padding: '8px 2px' }}>Select a field on the left.</div>;
    if (t === 'file') return (
      <div className="text-sm" style={{ color: 'var(--fg-muted)', lineHeight: 1.5 }}>
        Attachments can only be <b>cleared</b> in bulk. Use the &quot;Clear field&quot; button below to remove the files from every selected row.
      </div>
    );
    const adjustBar = showAdjust ? (
      <div style={{ display: 'flex', gap: 6, marginBottom: 10 }}>
        {modeBtn('set', t === 'number' ? 'Set value' : 'Set date')}
        {modeBtn('add', t === 'number' ? 'Add amount' : 'Add days')}
      </div>
    ) : null;
    if (showAdjust && adjMode === 'add') return (
      <div>
        {adjustBar}
        <input autoFocus value={adjTxt} onChange={e => setAdjTxt(e.target.value)}
          placeholder={t === 'number' ? 'e.g. 5 or -2,5' : 'e.g. 7 or -14'} inputMode="numeric" className="text-sm" style={INPUT_ST} />
        <div className="text-2xs" style={{ color: 'var(--fg-faint)', marginTop: 6 }}>
          {t === 'number'
            ? 'Adds the amount to each row\u2019s current value (negative subtracts). Rows with an empty value are skipped.'
            : 'Shifts each row\u2019s current date by this many days (negative moves back). Rows with an empty date are skipped.'}
        </div>
      </div>
    );
    if (TEXTY.includes(t)) return <input autoFocus value={txt} onChange={e => setTxt(e.target.value)} placeholder="New value" className="text-sm" style={INPUT_ST} />;
    if (t === 'longText') return <textarea autoFocus value={txt} onChange={e => setTxt(e.target.value)} rows={5} placeholder="New value" style={{ ...INPUT_ST, resize: 'vertical' }} />;
    if (t === 'number') return (
      <div>
        {adjustBar}
        <input autoFocus value={txt} onChange={e => setTxt(e.target.value)} placeholder="e.g. 42 or 3,14" inputMode="decimal" className="text-sm" style={INPUT_ST} />
      </div>
    );
    if (t === 'duration') return <input autoFocus value={txt} onChange={e => setTxt(e.target.value)} placeholder="e.g. 1:30 or 90" className="text-sm" style={INPUT_ST} />;
    if (t === 'rating') return (
      <div style={{ display: 'flex', gap: 4, padding: '4px 0' }}>
        {Array.from({ length: ratingMax }, (_, i) => i + 1).map(n => (
          <span key={n} onClick={() => setRate(n)} style={{ cursor: 'pointer', lineHeight: 0 }}>
            <Star size={22} fill={n <= rate ? 'var(--accent)' : 'none'} stroke={n <= rate ? 'var(--accent)' : 'var(--fg-faint)'} strokeWidth={2} />
          </span>
        ))}
      </div>
    );
    if (t === 'checkbox') return (
      <div style={{ display: 'flex', gap: 8 }}>
        {[{ v: true, l: 'Checked' }, { v: false, l: 'Unchecked' }].map(o => (
          <button key={String(o.v)} onClick={() => setBoolVal(o.v)}
            className={'text-sm ' + (boolVal === o.v ? 'bg-accent-bg border-accent text-accent-strong' : 'border-line text-fg-2 hover:bg-canvas')}
            style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '7px 14px', borderWidth: 1, borderStyle: 'solid', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: boolVal === o.v ? undefined : 'transparent', cursor: 'pointer' }}>
            {o.v ? <CheckSquare size={14} /> : <Square size={14} />}{o.l}
          </button>
        ))}
      </div>
    );
    if (t === 'date') return (
      <div>
        {adjustBar}
        <input type="date" autoFocus value={dateVal} onChange={e => setDateVal(e.target.value)} className="text-sm" style={INPUT_ST} />
      </div>
    );
    if (t === 'dateTime') return (
      <div>
        {adjustBar}
        <input type="datetime-local" autoFocus value={dtVal} onChange={e => setDtVal(e.target.value)} className="text-sm" style={INPUT_ST} />
      </div>
    );
    if (t === 'singleSelect') return (
      <div style={{ border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', maxHeight: 240, overflowY: 'auto' }}>
        {opts.length === 0 && <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>No options</div>}
        {opts.map(o => checkRow(o.title, selOne === o.title, () => setSelOne(prev => prev === o.title ? null : o.title), o.title, optDot(o.color)))}
      </div>
    );
    if (t === 'multiSelect') return (
      <div style={{ border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', maxHeight: 240, overflowY: 'auto' }}>
        {opts.length === 0 && <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>No options</div>}
        {opts.map(o => checkRow(o.title, selMany.includes(o.title),
          () => setSelMany(prev => prev.includes(o.title) ? prev.filter(x => x !== o.title) : [...prev, o.title]),
          o.title, optDot(o.color)))}
      </div>
    );
    if (t === 'collaborators') return (
      <div style={{ border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', maxHeight: 240, overflowY: 'auto' }}>
        {collaborators.length === 0 && <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>No users</div>}
        {collaborators.map(u => checkRow(u.id, selUsers.some(x => x.id === u.id),
          () => setSelUsers(prev => prev.some(x => x.id === u.id) ? prev.filter(x => x.id !== u.id) : [...prev, u]),
          u.name))}
      </div>
    );
    if (t === 'linkedRecord') return (
      <div>
        <input autoFocus value={linkQuery} onChange={e => setLinkQuery(e.target.value)} placeholder="Search records..." className="text-sm" style={INPUT_ST} />
        {picked.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, padding: '8px 0 2px' }}>
            {picked.map(p => (
              <span key={p.id} className="text-xs" style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '2px 8px', borderRadius: 999, border: '1px solid var(--line)', background: 'var(--surface-2)', color: 'var(--fg-2)' }}>
                {p.label}
                <X size={12} style={{ cursor: 'pointer', flexShrink: 0 }} onClick={() => setPicked(prev => prev.filter(x => x.id !== p.id))} />
              </span>
            ))}
          </div>
        )}
        <div style={{ marginTop: 6, border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', maxHeight: 180, overflowY: 'auto' }}>
          {linkBusy && <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>Searching...</div>}
          {!linkBusy && linkOpts.length === 0 && <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>No records</div>}
          {!linkBusy && linkOpts.map(o => {
            const on = picked.some(p => p.id === o.id);
            return checkRow(o.id, on,
              () => setPicked(prev => on ? prev.filter(x => x.id !== o.id) : [...prev, { id: o.id, label: o.label }]),
              o.label);
          })}
        </div>
        <div className="text-2xs" style={{ color: 'var(--fg-faint)', marginTop: 6 }}>Replaces the current links on every selected row.</div>
      </div>
    );
    return <input value={txt} onChange={e => setTxt(e.target.value)} placeholder="New value" className="text-sm" style={INPUT_ST} />;
  };

  const applyOff = busy || !result;
  const posStyle = pos ? { top: pos.y, left: pos.x } : { top: '50%', left: '50%' };
  const boxSize = sizeStyle
    // T995: sizeStyle already carries `maxWidth/maxHeight: none` -- the hook is
    // the only clamp once the box has an explicit size.
    ? sizeStyle
    : { width: 620, maxWidth: 'var(--overlay-max-w)', maxHeight: '78vh' };
  return portal(
    <>
      <div data-portal="" style={{ position: 'fixed', inset: 0, zIndex: Z.dialog, background: 'var(--backdrop)' }} onMouseDown={onClose} />
      <div data-portal="" ref={boxRef} style={{ position: 'fixed', ...posStyle, transform: 'translate(-50%,-50%)', zIndex: Z.dialog + 1, background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)', ...boxSize, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <div onPointerDown={startDrag} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 14px', borderBottom: '1px solid var(--line)', flexShrink: 0, cursor: 'move', userSelect: 'none', touchAction: 'none' }}>
          <SquarePen size={14} style={{ color: 'var(--fg-2)', flexShrink: 0 }} />
          <span className="text-sm font-semibold text-fg">Edit cells</span>
          <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>{count} row{count !== 1 ? 's' : ''} selected</span>
          <button onClick={onClose} onMouseDown={e => e.stopPropagation()} style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', padding: 2, lineHeight: 0, color: 'var(--fg-faint)' }}><X size={14} /></button>
        </div>
        <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
          <div style={{ width: 200, borderRight: '1px solid var(--line)', overflowY: 'auto', padding: '6px 0', flexShrink: 0 }}>
            {cols.map(c => {
              const active = col?.id === c.id;
              return (
                <div key={c.id} onClick={() => setCol(c)}
                  className={'text-xs ' + (active ? 'text-accent-strong font-medium' : 'text-fg-2 hover:bg-canvas')}
                  style={{ padding: '7px 12px', cursor: 'pointer', borderLeft: active ? '2px solid var(--accent)' : '2px solid transparent' }}>
                  <span style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.ft}</span>
                </div>
              );
            })}
            {cols.length === 0 && <div className="text-xs" style={{ padding: '10px 12px', color: 'var(--fg-faint)' }}>No editable fields in this view.</div>}
          </div>
          <div style={{ flex: 1, minWidth: 0, padding: 14, overflowY: 'auto' }}>{editor()}</div>
        </div>
        <div style={{ borderTop: '1px solid var(--line)', padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <span className="text-xs" style={{ color: 'var(--fg-muted)', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {col ? (result?.kind === 'adjust'
              ? `Will adjust ${count} row${count !== 1 ? 's' : ''} \u00b7 ${col.ft}`
              : `Will update ${count} row${count !== 1 ? 's' : ''} \u00b7 ${col.ft}`) : ''}
          </span>
          <button onClick={onClose} disabled={busy} className="text-sm text-fg-2 hover:bg-canvas" style={BTN_GHOST}>Cancel</button>
          {col && (
            <button onClick={() => run(clearShape(col.type))} disabled={busy} className="text-sm text-fg-2 hover:bg-canvas" style={BTN_GHOST}>Clear field</button>
          )}
          <button onClick={() => result && run(result)} disabled={applyOff}
            className="text-sm text-accent-fg" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '7px 14px', fontWeight: 500, border: 'none', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: applyOff ? 'var(--surface-2)' : 'var(--accent)', color: applyOff ? 'var(--fg-faint)' : undefined, cursor: applyOff ? 'default' : 'pointer' }}>
            {busy && <Loader2 size={14} className="animate-spin" />}Apply
          </button>
        </div>
        <ResizeHandle onPointerDown={startResize} />
      </div>
    </>,
    document.body
  );
}
