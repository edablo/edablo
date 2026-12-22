// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CellExpandPopover.jsx
// Floating popover for viewing / editing full cell content.
// Triggered by the expand icon (⤢) that appears on cell hover in TableGrid.
import { X } from 'lucide-react';
import { useState } from 'react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { brToHex, isLightColor } from '../utils/chipColors';

// T1492: the option palette and the contrast test both live in utils/chipColors.
// This file used to carry its own copy of the map and its own copy of the
// luminance test -- and the copy was NOT a twin, it was an INCOMPLETE one:
// 32 of the canon's 41 pairs, missing brown, dark-brown, darker-brown,
// light-brown, yellow, dark-yellow, darker-yellow, light-yellow and darker-gray.
// Nothing CONFLICTED, so nothing looked wrong; the nine keys were simply absent
// and the lookup fell through to the grey fallback. The result was visible but
// easy to miss: a brown or yellow option showed its real colour in the grid cell
// and turned GREY the moment you expanded that same cell.
// T1595, the maintainer's decision 2026-09-08: DIMMED EVERYWHERE. This badge reads the
// same brToHex() the grid cell reads (table/columnHelpers.jsx, CHIP_DIM_RATIO
// 0.72), so one option is one colour wherever you look at it.
// The line above used to say the grid chip "uses the raw hex" and take the raw
// map on purpose -- that was simply wrong, and being written down as deliberate
// is what let it stand: the grid has mixed with white since brToHex existed, so
// all 32 colours the popover had were a shade brighter than the same chip one
// click away. Dimming is not decoration; it is what keeps the label legible,
// and the label needs to be legible in the popover just as much as in the cell.
const SelectBadge = ({ label, colorName }) => {
  const hex = brToHex(colorName);
  const bg = hex || '#f1f1f2';
  const fg = hex ? (isLightColor(hex) ? '#2d3748' : '#ffffff') : '#71717a'; // edablo-lint-allow-literal (contrast ink over data chip colours)
  return (
    // T198: match the global grid chip format (renderStacked) — borderRadius 4,
    // not a full 999 pill; padding/weight aligned to the cell chips too.
    <span style={{ background: bg, color: fg, padding: '2px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
      fontWeight: 500, display: 'block', width: 'fit-content' }} className="text-xs">
      {label}
    </span>
  );
};

const CloseIcon = () => <X size={14} strokeWidth={2.5} />;

export default function CellExpandPopover({ value, chips = null, editorType, fieldTitle, canEdit, anchorRect, options = [], onSave, onClose }) {
  const [text, setText] = useState(String(value ?? ''));

  // Position below cell, clamped to viewport
  const popW = Math.min(420, window.innerWidth - 16);   // T711: 420 fixed put Save/Close off a phone screen
  let left = anchorRect?.left ?? 0;
  let top  = (anchorRect?.bottom ?? 0) + 6;
  if (left + popW > window.innerWidth - 12) left = window.innerWidth - popW - 12;
  if (left < 8) left = 8;
  // If too close to bottom, flip above
  if (window.innerHeight - top < 220 && anchorRect) top = anchorRect.top - 8;

  useEscapeKey(onClose);

  return portal(
    <>
      {/* Backdrop — closes on outside click */}
      <div style={{ position: 'fixed', inset: 0, zIndex: 9990 }} onMouseDown={onClose} />

      {/* Popover panel */}
      <div
        onMouseDown={e => e.stopPropagation()}
        style={{
          position: 'fixed', top, left, zIndex: 9991,
          background: 'var(--popover)', border: '1px solid var(--line)',
          borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-menu)',
          width: popW, padding: '12px 14px',
          resize: 'both', overflow: 'auto',
          minWidth: 260, minHeight: 120,
        }}
      >
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
          <span className="text-2xs" style={{ fontWeight: 600, color: 'var(--fg-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            {fieldTitle || 'Cell'}
          </span>
          <button
            onClick={onClose}
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '2px', lineHeight: 0, color: 'var(--fg-faint)' }}
            className="hover:text-fg-2"
          >
            <CloseIcon />
          </button>
        </div>

        {/* Content */}
        {canEdit ? (
          <textarea
            autoFocus
            value={text}
            onChange={e => setText(e.target.value)}
            onFocus={e => { e.target.style.borderColor = 'var(--accent)'; }}
            onBlur={e => { e.target.style.borderColor = 'var(--line)'; }}
            className="text-sm" style={{
              width: '100%', minHeight: 130, resize: 'vertical',
              border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
              padding: '7px 9px', outline: 'none',
              fontFamily: 'inherit', color: 'var(--fg)', lineHeight: 1.5,
              boxSizing: 'border-box',
            }}
          />
        ) : (
          (chips && chips.length) ? (
            // T196: Lookup fields (esp. of a select) — stack chips one below another,
            // same look as the grid cell (colored badge when the lookup target has a
            // color, plain pill otherwise). Mirrors the singleSelect/multiSelect chip
            // rendering below instead of falling through to raw String(value).
            <div style={{ display:'flex', flexDirection:'column', gap:5, padding:'4px 0', maxHeight:360, overflowY:'auto' }}>
              {chips.map((c, i) => c.color
                ? <SelectBadge key={i} label={c.label} colorName={c.color} />
                : <span key={i} className="text-xs" style={{ background:'var(--surface-2)', padding:'2px 8px', borderRadius:'calc(8px * var(--radius-factor, 1))', color:'var(--fg)', display:'block', width:'fit-content' }}>{c.label}</span>
              )}
            </div>
          ) :
          (editorType === 'singleSelect' || editorType === 'multiSelect') ? (() => {
            const optMap = Object.fromEntries((options ?? []).map(o => [
              typeof o === 'string' ? o : (o.title ?? String(o)),
              typeof o === 'string' ? null : (o.color ?? null)
            ]));
            const vals = editorType === 'singleSelect'
              ? [String(value ?? '')].filter(Boolean)
              : String(value ?? '').split(',').map(v => v.trim()).filter(Boolean);
            if (!vals.length) return <div className="text-xs" style={{ padding:'4px 0', color:'var(--fg-faint)' }}>&nbsp;</div>;
            return (
              <div style={{ display:'flex', flexDirection:'column', gap:5, padding:'4px 0', maxHeight:360, overflowY:'auto' }}>
                {vals.map((v, i) => <SelectBadge key={i} label={v} colorName={optMap[v] ?? null} />)}
              </div>
            );
          })() :
          editorType === 'linkedRecord' ? (
            (() => {
              const parts = String(value ?? '').split(', ').filter(Boolean);
              if (!parts.length) return <div className="text-xs" style={{ padding:'4px 0', color:'var(--fg-faint)' }}>&nbsp;</div>;
              return (
                <div style={{ display:'flex', flexDirection:'column', gap:4, padding:'4px 0', maxHeight:360, overflowY:'auto' }}>
                  {parts.map((p, i) => (
                    <span key={i} className="text-xs" style={{ background:'var(--surface-2)', padding:'4px 10px', borderRadius:'calc(8px * var(--radius-factor, 1))', color:'var(--fg)', display:'block' }}>{p}</span>
                  ))}
                </div>
              );
            })()
          ) : (
            <div className="text-sm" style={{
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              color: 'var(--fg)', lineHeight: 1.6,
              minHeight: 80, maxHeight: 360, overflowY: 'auto',
              padding: '4px 0',
            }}>
              {String(value ?? '') ? String(value) : <span style={{ color: 'var(--fg-faint)' }}>&nbsp;</span>}
            </div>
          )
        )}

        {/* Footer — only when editable */}
        {canEdit && (
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 10 }}>
            <button
              onClick={onClose}
              className="text-xs hover:bg-surface-2 hover:text-fg-2" style={{ color: 'var(--fg-faint)', background: 'none', border: 'none', cursor: 'pointer', padding: '5px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))' }}
            >
              Cancel
            </button>
            <button
              onClick={() => onSave(text)}
              className="text-xs hover:bg-accent-strong" style={{ color: 'var(--accent-fg)', background: 'var(--accent)', border: 'none', cursor: 'pointer', padding: '5px 14px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 500 }}
            >
              Save
            </button>
          </div>
        )}
      </div>
    </>,
    document.body
  );
}
