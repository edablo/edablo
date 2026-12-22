// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/ColorRulesEditor.jsx
// Conditional color rules editor for StatTile.
// Rule shape: {id, operator, value, color, applyBg, blink, hide}
// T773 S1: `blink` (designer-only, default off) makes the rule's colour pulse
// instead of sitting still — background when applyBg is on, the value itself
// otherwise. Missing key = off, so every pre-T773 rule renders unchanged.
import { useState, useRef, useEffect } from 'react';
import { Copy, Trash2, Plus, Zap, EyeOff } from 'lucide-react';
import portal from '../../utils/portal';
import { CATEGORICAL_PALETTE, categoricalTone } from '../../utils/categoricalColors';
import { selectCls } from '../../components/fieldDensity';
import { Z } from '../../constants';   // T1598: the layer scale
import { Toggle } from '../../components/widgetConfig/PanelPrimitives';   // T1492: three hand-drawn switches became the one primitive

const PALETTE = ['#ffffff' /* edablo-lint-allow-literal (explicit "no colour" swatch) */, ...CATEGORICAL_PALETTE];
const OPS = [['=','='],['!=','≠'],['>','>'],['<','<'],['>=','≥'],['<=','≤']];

// Swatch — fixed-position portal palette, click-outside via portalRef
function Swatch({ color: stored, applyBg = true, blink = false, hide = false, onChange }) {
  const color = categoricalTone(stored);   // T954: shown as the tile draws it
  const [pos, setPos] = useState(null);
  const btnRef    = useRef(null);
  const portalRef = useRef(null);

  useEffect(() => {
    if (!pos) return;
    const h = e => {
      if (btnRef.current?.contains(e.target))    return;
      if (portalRef.current?.contains(e.target)) return;
      setPos(null);
    };
    document.addEventListener('pointerdown', h);
    return () => document.removeEventListener('pointerdown', h);
  }, [pos]);

  function toggle() {
    if (pos) { setPos(null); return; }
    const r = btnRef.current?.getBoundingClientRect();
    if (r) setPos({ top: r.bottom + 204 > window.innerHeight ? Math.max(8, r.top - 204) : r.bottom + 4, left: r.left });
  }

  return (
    <div className="relative shrink-0">
      <button ref={btnRef} onClick={toggle}
        title={hide ? 'Hidden: this rule renders nothing' : undefined}
        className={'w-6 h-6 rounded-lg border-2 flex items-center justify-center transition-colors '
          + (hide ? 'border-dashed border-fg-faint text-fg-faint' : 'border-line-2 hover:border-fg-faint')}
        style={hide ? undefined : { background: color }}>
        {hide ? <EyeOff size={12} /> : null}
      </button>
      {pos && portal(
        <div ref={portalRef} data-portal="color-swatch"
          style={{ position: 'fixed', top: pos.top, left: pos.left, zIndex: Z.popover }}
          className="bg-surface border border-line rounded-lg shadow-menu p-2">
          <div className={'grid grid-cols-6 gap-1 mb-2 transition-opacity ' + (hide ? 'opacity-40' : '')}>
            {PALETTE.map(c => (
              <button key={c} onClick={() => { onChange({ color: c }); setPos(null); }}
                className={'w-6 h-6 rounded-lg border-2 transition-all ' + (color === c ? 'border-fg-2 scale-110' : 'border-line hover:scale-105')}
                style={{ background: c }} />
            ))}
          </div>
          <div className={hide ? 'opacity-40 pointer-events-none' : ''}>
            <div className="flex items-center gap-2">
              <span className="text-xs text-fg-muted flex-1">Background color</span>
              <Toggle checked={applyBg} onChange={v => onChange({ applyBg: v })} />
            </div>
            <div className="flex items-center gap-2 mt-1.5">
              <span className="text-xs text-fg-muted flex-1">Blinking</span>
              <Toggle checked={blink} onChange={v => onChange({ blink: v })}
                title={applyBg ? 'Pulse the tile background' : 'Pulse the value'} />
            </div>
          </div>
          <div className="flex items-center gap-2 mt-1.5 pt-1.5 border-t border-line">
            <span className="text-xs text-fg-muted flex-1">Hide when matched</span>
            <Toggle checked={hide} onChange={v => onChange({ hide: v })}
              title="Render nothing at all for values matching this rule" />
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}

const IcoCopy  = () => <Copy  size={14} />;
const IcoTrash = () => <Trash2 size={14} />;
const IcoPlus  = () => <Plus  size={14} />;

const DEFAULT_OTH = { id: 'otherwise', operator: 'otherwise', color: '#f97316', applyBg: true };

export default function ColorRulesEditor({ rules = [], onChange }) {
  const conds = rules.filter(r => r.operator !== 'otherwise');
  const oth   = rules.find(r => r.operator === 'otherwise') ?? DEFAULT_OTH;

  function sync(newConds, newOth) { onChange([...newConds, newOth]); }

  function updateCond(id, patch) {
    sync(conds.map(r => r.id === id ? { ...r, ...patch } : r), oth);
  }
  function updateOth(patch) { sync(conds, { ...oth, ...patch }); }

  function add() {
    const id = Math.random().toString(36).slice(2, 7);
    sync([...conds, { id, operator: '=', value: '0', color: '#22c55e', applyBg: true }], oth);
  }
  function remove(id) { sync(conds.filter(r => r.id !== id), oth); }
  function dup(rule) {
    const id  = Math.random().toString(36).slice(2, 7);
    const idx = conds.findIndex(r => r.id === rule.id);
    const next = [...conds];
    next.splice(idx + 1, 0, { ...rule, id });
    sync(next, oth);
  }

  return (
    <div className="space-y-2">
      <p className="text-xs text-fg-faint">Numbers are assigned the first color that they match.</p>
      {/* T1051: the rule rows carry no fill. They live inside a badge's expanded
          body, which is surface-2 now, and a canvas fill sat LIGHTER than its
          container in the light themes and DARKER in the dark ones -- the row read
          as a different kind of thing depending on the theme. The border alone
          defines the row; the editable number input carries the white. */}
      <div className="space-y-1">
        {conds.map(rule => (
          <div key={rule.id} className="flex items-center gap-1.5 py-1.5 px-2 border border-line rounded-lg">
            <Swatch color={rule.color} applyBg={rule.applyBg ?? true} blink={rule.blink ?? false} hide={rule.hide ?? false} onChange={p => updateCond(rule.id, p)} />
            {rule.hide ? (
              <span title="Hidden: this rule renders nothing" className="shrink-0 text-fg-faint" style={{ lineHeight: 0 }}><EyeOff size={12} /></span>
            ) : rule.blink && (
              <span title="Blinking" className="shrink-0 text-accent" style={{ lineHeight: 0 }}><Zap size={12} /></span>
            )}
            <span className="text-xs text-fg-faint shrink-0">Where</span>
            <span className="text-xs font-medium text-fg-2 shrink-0">Number</span>
            <select value={rule.operator} onChange={e => updateCond(rule.id, { operator: e.target.value })}
              className={selectCls('inline', 'shrink-0')}>
              {OPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <input type="number" value={rule.value ?? '0'} onChange={e => updateCond(rule.id, { value: e.target.value })}
              className="w-14 px-1.5 py-0.5 text-xs border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
            <div className="flex-1" />
            <button onClick={() => dup(rule)} className="p-1 text-fg-faint hover:text-fg-2 transition-colors"><IcoCopy /></button>
            <button onClick={() => remove(rule.id)} className="p-1 text-fg-faint hover:text-red-500 transition-colors"><IcoTrash /></button>
          </div>
        ))}
        <div className="flex items-center gap-1.5 py-1.5 px-2 border border-line rounded-lg">
          <Swatch color={oth.color} applyBg={oth.applyBg ?? true} blink={oth.blink ?? false} hide={oth.hide ?? false} onChange={p => updateOth(p)} />
          {oth.hide ? (
            <span title="Hidden: this rule renders nothing" className="shrink-0 text-fg-faint" style={{ lineHeight: 0 }}><EyeOff size={12} /></span>
          ) : oth.blink && (
            <span title="Blinking" className="shrink-0 text-accent" style={{ lineHeight: 0 }}><Zap size={12} /></span>
          )}
          <span className="text-xs font-medium text-fg-muted">Otherwise</span>
        </div>
      </div>
      <button onClick={add} className="flex items-center gap-1 text-xs text-accent hover:text-accent font-medium transition-colors">
        <IcoPlus /> Add condition
      </button>
    </div>
  );
}
