// SPDX-License-Identifier: AGPL-3.0-or-later
// MiniCalendar.jsx - custom date calendar shared by table cells (CellEditor) and
// record-detail fields (FieldDisplay). Arrows navigate month/year; ONLY a day-click
// (or Today/Clear) calls onPick. All controls preventDefault on mousedown so the
// anchored text input keeps focus and never blur-commits. Rendered in SmartPortal
// (data-portal) so click-outside guards ignore it. onPick('') === clear.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ACCENT } from '../constants';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import SmartPortal from './SmartPortal';
import { weekdaysShort, monthName } from '../utils/calendarLabels';

const _cpad = n => String(n).padStart(2, '0');
const _cIso = (y, m, d) => y + '-' + _cpad(m + 1) + '-' + _cpad(d);
const _navBtn = { background: 'transparent', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', padding: 3, borderRadius: 'calc(8px * var(--radius-factor, 1))', display: 'inline-flex', alignItems: 'center' };
const _footBtn = { background: 'transparent', border: 'none', cursor: 'pointer', color: ACCENT, fontWeight: 500, padding: 0 };

// allowClear (default true) keeps the historic footer for the date FIELDS (a cell
// value can legitimately be emptied). T749 reuses this picker as a "jump to date"
// control in the Calendar widget toolbar, where there is no value to clear -- that
// caller passes allowClear={false} and gets Today alone in the footer.
// T2266: minIso / maxIso (YYYY-MM-DD, optional) = the field's "Date allowance"
// rule (utils/dateAllowance.dateRange). Days outside are greyed and not clickable,
// and so is Today when today itself is outside. Navigation stays free, so an
// existing out-of-range value can still be looked at.
export default function MiniCalendar({ isoVal, anchorRef, onPick, onClose, allowClear = true, minIso = null, maxIso = null }) {
  const { t, i18n } = useTranslation('common');
  const valid = isoVal && /^\d{4}-\d{2}-\d{2}/.test(isoVal);
  const base = valid ? new Date(isoVal.slice(0, 10) + 'T00:00:00') : new Date();
  const [vy, setVy] = useState(base.getFullYear());
  const [vm, setVm] = useState(base.getMonth());
  const selIso = valid ? isoVal.slice(0, 10) : null;
  const now = new Date();
  const todayIso = _cIso(now.getFullYear(), now.getMonth(), now.getDate());
  const prevM = () => { if (vm === 0) { setVm(11); setVy(vy - 1); } else setVm(vm - 1); };
  const nextM = () => { if (vm === 11) { setVm(0); setVy(vy + 1); } else setVm(vm + 1); };
  const firstDow = (new Date(vy, vm, 1).getDay() + 6) % 7;
  const dim = new Date(vy, vm + 1, 0).getDate();
  const cells = [];
  for (let i = 0; i < firstDow; i++) cells.push(null);
  for (let d = 1; d <= dim; d++) cells.push(d);
  return (
    <SmartPortal anchor={anchorRef} placement="bottom-start" onClose={onClose} zIndex={10000}>
      <div onMouseDown={e => e.preventDefault()} style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-menu)', padding: 10, width: 248, color: 'var(--fg)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 2, marginBottom: 8 }}>
          <button onMouseDown={e => { e.preventDefault(); setVy(vy - 1); }} style={_navBtn} title={t('datePicker.prevYear')}><ChevronLeft size={14} /><ChevronLeft size={14} style={{ marginLeft: -9 }} /></button>
          <button onMouseDown={e => { e.preventDefault(); prevM(); }} style={_navBtn} title={t('datePicker.prevMonth')}><ChevronLeft size={16} /></button>
          <span style={{ fontWeight: 600, flex: 1, textAlign: 'center' }}>{monthName(i18n.language, vm)} {vy}</span>
          <button onMouseDown={e => { e.preventDefault(); nextM(); }} style={_navBtn} title={t('datePicker.nextMonth')}><ChevronRight size={16} /></button>
          <button onMouseDown={e => { e.preventDefault(); setVy(vy + 1); }} style={_navBtn} title={t('datePicker.nextYear')}><ChevronRight size={14} /><ChevronRight size={14} style={{ marginLeft: -9 }} /></button>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7,1fr)', gap: 2, marginBottom: 4 }}>
          {weekdaysShort(i18n.language).map(w => <div key={w} className="text-2xs" style={{ textAlign: 'center', color: 'var(--fg-faint)', fontWeight: 500 }}>{w}</div>)}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7,1fr)', gap: 2 }}>
          {cells.map((d, i) => {
            if (d === null) return <div key={'e' + i} />;
            const iso = _cIso(vy, vm, d);
            const isSel = iso === selIso;
            const isToday = iso === todayIso;
            const blocked = (!!minIso && iso < minIso) || (!!maxIso && iso > maxIso);
            return (
              <button key={i} disabled={blocked} aria-disabled={blocked || undefined} data-blocked={blocked ? '1' : undefined}
                onMouseDown={e => { e.preventDefault(); if (!blocked) onPick(iso); }}
                style={{ height: 28, borderRadius: 'calc(8px * var(--radius-factor, 1))', border: isToday && !isSel ? '1px solid var(--line)' : '1px solid transparent', background: isSel ? ACCENT : 'transparent', color: isSel ? 'var(--accent-fg)' : 'var(--fg)', cursor: blocked ? 'not-allowed' : 'pointer', opacity: blocked && !isSel ? 0.35 : 1, fontWeight: isSel ? 600 : 400 }}>
                {d}
              </button>
            );
          })}
        </div>
        <div style={{ display: 'flex', justifyContent: allowClear ? 'space-between' : 'flex-end', marginTop: 8 }}>
          {allowClear && <button onMouseDown={e => { e.preventDefault(); onPick(''); }} className="text-xs" style={_footBtn}>{t('datePicker.clear')}</button>}
          {(() => { const tBlocked = (!!minIso && todayIso < minIso) || (!!maxIso && todayIso > maxIso); return (
            <button disabled={tBlocked} onMouseDown={e => { e.preventDefault(); if (!tBlocked) onPick(todayIso); }} className="text-xs"
              style={tBlocked ? { ..._footBtn, opacity: 0.35, cursor: 'not-allowed' } : _footBtn}>{t('datePicker.today')}</button>); })()}
        </div>
      </div>
    </SmartPortal>
  );
}
