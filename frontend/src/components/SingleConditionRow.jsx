// SPDX-License-Identifier: AGPL-3.0-or-later
// SingleConditionRow.jsx
import { useState, useEffect } from 'react';
import { getBrWorkspaceUsers } from '../api/baserow';
// One-field condition row — field is locked, operator + value are editable.
// Used in UserFiltersTab dropdown setup.
import { getOperators, getFieldKind, DATE_SUB_OPTIONS, parseSubValue, buildSubValue } from './FilterControl/utils';
import SelectPill from './FilterControl/SelectPill';
import { selectCls, inputCls, Select } from './FieldPrimitives';

// T968: metrics come from FieldPrimitives (inline density, 28px), replacing
// this file's private copy of the ~30px recipe. Same note as ConditionRow: the
// the old 11px crams ride text-2xs now (T971) -- same 11px, no debt.
const SEL = selectCls('inline', 'w-full');
const INP = inputCls('inline', 'w-full');

function DateSubPicker({ value, onChange }) {
  // Empty value = genuinely unset (shows "— select —"); no phantom "today". The
  // filter applies only once the user picks a token (dropdownsToConditions skips
  // empty values), so what the pill shows always equals what is applied.
  const [sub, extra] = value ? parseSubValue(value) : ['', ''];
  const subOpt = DATE_SUB_OPTIONS.find(o => o.value === sub) || null;
  const handleSub = newSub => {
    if (!newSub) { onChange(''); return; }
    const opt = DATE_SUB_OPTIONS.find(o => o.value === newSub) || DATE_SUB_OPTIONS[0];
    if (opt.needsN)  { onChange(buildSubValue(newSub, extra || '1')); return; }
    if (opt.isExact) { onChange(buildSubValue(newSub, extra || ''));  return; }
    onChange(newSub);
  };
  return (
    <div className="flex gap-1 w-full min-w-0">
      <select value={sub} onChange={e => handleSub(e.target.value)} className={SEL + ' text-2xs'}>
        <option value="">— select —</option>
        {DATE_SUB_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {subOpt?.needsN && (
        <input type="number" value={extra || '1'} min="1"
          onChange={e => onChange(buildSubValue(sub, e.target.value))}
          className={INP + ' text-2xs'} style={{width:56}}/>
      )}
      {subOpt?.isExact && (
        <input type="date" value={extra || ''}
          onChange={e => onChange(buildSubValue(sub, e.target.value))}
          className={INP + ' text-2xs'} style={{width:120}}/>
      )}
    </div>
  );
}

// fieldMeta: { title, uidt, options } — same shape as fields[] in ConditionRow
function UserSelectPill({ value, onChange, multi }) {
  const [users, setUsers] = useState([]);
  useEffect(() => {
    getBrWorkspaceUsers().then(res => {
      const list = Array.isArray(res) ? res : (res?.users ?? []);
      setUsers(list.map(u => ({ title: u.name ?? u.email ?? String(u.id), color: '' })));
    }).catch(() => {});
  }, []);
  if (!users.length) return <input value={value || '' } onChange={e => onChange(e.target.value)} placeholder="user name" className={INP}/>;
  return <SelectPill value={value || '' } options={users} onChange={onChange} multi={!!multi}/>;
}

export default function SingleConditionRow({ fieldMeta, operator, value, onChange }) {
  const ops    = getOperators(fieldMeta?.uidt ?? '', fieldMeta);   // T985: options -> select vocabulary for a selectStyle formula
  const kind   = getFieldKind(fieldMeta?.uidt ?? '');
  const curOp  = ops.find(o => o.value === operator) || ops[0];
  const noValue = !!(curOp?.noValue);
  const vt      = curOp?.valueType ?? null;

  const setOp = op => {
    // Preserve the current value across an operator change (don't fabricate
    // 'today' for dates). Only seed where a value is structurally required.
    const nextOp = ops.find(o => o.value === op);
    let nextVal = value ?? '';
    if (nextOp?.noValue) nextVal = '';
    else if (kind === 'boolean' && !nextVal) nextVal = 'true';
    onChange({ operator: op, value: nextVal });
  };
  const setVal = v => onChange({ operator, value: v });

  function renderValue() {
    if (noValue) return null;
    if (vt === 'boolean') {
      return (
        <select value={value || 'true'} onChange={e => setVal(e.target.value)} className={SEL}>
          <option value="true">checked</option>
          <option value="false">not checked</option>
        </select>
      );
    }
    if (vt === 'date_sub') {
      return <DateSubPicker value={value || ''} onChange={setVal} />;
    }
    if (vt === 'number') {
      return <input type="number" value={value ?? ''} onChange={e => setVal(e.target.value)} placeholder="value" className={INP}/>;
    }
    if ((vt === 'select_single' || vt === 'select_multi') && fieldMeta?.options?.length) {
      return (
        <SelectPill
          value={value || ''}
          options={fieldMeta.options}
          onChange={setVal}
          multi={vt === 'select_multi'}
        />
      );
    }
    if (vt === 'user') {
      return <UserSelectPill value={value ?? ''} onChange={setVal} multi={true}/>;
    }
    const inputType = (kind === 'number' || kind === 'rating' || kind === 'autonumber') ? 'number' : 'text';
    return <input type={inputType} value={value ?? ''} onChange={e => setVal(e.target.value)} placeholder="value" className={INP}/>;
  }

  // T1938: stacked, not three columns. In a 300px popover each column got ~1/3
  // and the operator -- the part that decides what the filter MEANS -- was cut
  // to "doe…", so "doesn't have value contains" and "has value contains" looked
  // identical. The locked field box was the least useful third (the chip that
  // opened this already names the field), so it shrinks to a caption and the
  // operator and the value each get the full width.
  return (
    <div className="flex flex-col gap-1.5 w-full">
      <div className="text-2xs text-fg-faint truncate">{fieldMeta?.title ?? 'field'}</div>
      <div className="w-full">
        <Select density="inline" className="w-full"
          value={curOp?.value ?? ''} onChange={setOp}
          options={ops.map(o => ({ value: o.value, label: o.label }))} />
      </div>
      {!noValue && <div className="w-full min-w-0">{renderValue()}</div>}
    </div>
  );
}
