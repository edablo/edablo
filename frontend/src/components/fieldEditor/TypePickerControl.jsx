// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/TypePickerControl.jsx — T81-S0: the "Field type"
// control (static chip for locked/computed types OR the searchable grouped
// picker in a SmartPortal) extracted verbatim from FieldEditorModal.jsx.
// The open/search state and the anchor ref stay in the orchestrator — the
// picker's Escape handling depends on the parent's useEscapeKey registration
// order, so ownership of that state must not move.
import SmartPortal from '../SmartPortal';
import { ACCENT } from '../../constants';
import { FieldTypeIconBr } from '../../utils/fieldTypeIcon';
import { ChevronDown } from 'lucide-react';
import { TYPE_GROUPS, TYPE_LABEL, lblCls } from './catalog';

export default function TypePickerControl({ typeStaticDisplay, type, typeBtnRef,
  typePickerOpen, setTypePickerOpen, typeSearch, setTypeSearch,
  restrictTypesTo, onPickType }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      <span className={lblCls}>Field type</span>
      {typeStaticDisplay ? (
        <div style={{ display:'flex', alignItems:'center', gap:7, padding:'8px 10px',
                      background:'var(--surface)', border:'1px solid var(--line)',
                      borderRadius:'calc(8px * var(--radius-factor, 1))', opacity:0.65, cursor:'not-allowed' }}>
          <FieldTypeIconBr brType={type} size={14} style={{ color:'var(--fg-faint)', flexShrink:0 }} />
          <span className="text-sm text-fg-muted">{TYPE_LABEL[type] || type}</span>
        </div>
      ) : (
        <>
          <button ref={typeBtnRef} type="button"
            onClick={() => setTypePickerOpen(o => !o)}
            style={{ display:'flex', alignItems:'center', gap:7, width:'100%', textAlign:'left',
                     padding:'8px 10px', background:'var(--surface)', cursor:'pointer',
                     border:`1px solid ${typePickerOpen ? 'var(--accent)' : 'var(--line)'}`,
                     borderRadius:'calc(8px * var(--radius-factor, 1))', color:'var(--fg)' }}>
            <FieldTypeIconBr brType={type} size={14} style={{ color:'var(--fg-faint)', flexShrink:0 }} />
            <span className="text-sm" style={{ flex:1 }}>{TYPE_LABEL[type] || type}</span>
            <ChevronDown size={12} style={{ color:'var(--fg-faint)', flexShrink:0,
                                            transform: typePickerOpen ? 'rotate(180deg)' : 'none',
                                            transition:'transform 0.15s' }} />
          </button>
          {typePickerOpen && (
            <SmartPortal anchor={typeBtnRef} placement="bottom-start"
              onClose={() => { setTypePickerOpen(false); setTypeSearch(''); }}>
              <div style={{
                background:'var(--surface)', border:'1px solid var(--line)',
                borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)',
                minWidth: typeBtnRef.current?.offsetWidth || 280,
                maxHeight:320, display:'flex', flexDirection:'column',
              }}>
                {/* Search */}
                <div style={{ padding:'7px 7px 5px', borderBottom:'1px solid var(--line)', flexShrink:0 }}>
                  <input
                    autoFocus
                    value={typeSearch}
                    onChange={e => setTypeSearch(e.target.value)}
                    placeholder="Search types…"
                    onKeyDown={e => {
                      if (e.key === 'Escape') { setTypePickerOpen(false); setTypeSearch(''); e.stopPropagation(); }
                    }}
                    className="text-xs" style={{ width:'100%', padding:'5px 8px', 
                             border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                             background:'var(--canvas)', color:'var(--fg)', outline:'none' }}
                  />
                </div>
                {/* Groups */}
                <div style={{ overflowY:'auto', flex:1, padding:'4px 0' }}>
                  {TYPE_GROUPS.map(g => {
                    const q = typeSearch.trim().toLowerCase();
                    let items = q ? g.items.filter(it => it.l.toLowerCase().includes(q)) : g.items;
                    if (restrictTypesTo) items = items.filter(it => restrictTypesTo.has(it.v));
                    if (!items.length) return null;
                    return (
                      <div key={g.label}>
                        <div className="text-2xs" style={{ padding:'4px 10px 2px', fontWeight:700,
                                      color:'var(--fg-faint)', textTransform:'uppercase',
                                      letterSpacing:'0.04em' }}>{g.label}</div>
                        {items.map(it => {
                          const isSoon = !!it.soon && it.v !== type;
                          const isCur  = it.v === type;
                          return (
                            <button key={it.v} type="button" disabled={isSoon}
                              onClick={() => onPickType(it.v)}
                              style={{
                                display:'flex', alignItems:'center', gap:8, width:'100%',
                                padding:'6px 10px', border:'none', textAlign:'left',
                                background: isCur ? 'rgba(251,146,60,0.08)' : 'transparent',
                                cursor: isSoon ? 'not-allowed' : 'pointer',
                                opacity: isSoon ? 0.45 : 1,
                                color: isCur ? ACCENT : 'var(--fg)',
                              }} className="text-xs"
                              onMouseEnter={e => { if (!isSoon && !isCur) e.currentTarget.style.background = 'var(--canvas)'; }}
                              onMouseLeave={e => { if (!isCur) e.currentTarget.style.background = 'transparent'; }}>
                              <FieldTypeIconBr brType={it.v} size={14}
                                style={{ color: isCur ? ACCENT : 'var(--fg-faint)', flexShrink:0 }} />
                              <span>{it.l}{isSoon ? ' — soon' : ''}</span>
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </div>
            </SmartPortal>
          )}
        </>
      )}
      {typeStaticDisplay && (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
          The field type is fixed, but its name, description and source can be changed here.
        </span>
      )}
    </div>
  );
}
