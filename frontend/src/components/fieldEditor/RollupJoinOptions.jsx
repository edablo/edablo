// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/RollupJoinOptions.jsx — T709: separator and order of a
// "Join text" rollup. Baserow can keep the order only with the EDABLO patch, so
// the server is asked first; without it the sort fields are greyed out with the
// reason (T1123), and an order saved earlier can still be seen and removed.
import { useEffect, useState } from 'react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import { AlertTriangle, GripVertical, Trash2 } from 'lucide-react';
import SearchableSelect from '../SearchableSelect';
import SortableRow from '../table/SortableRow';
import useDndSensors from '../../hooks/useDndSensors';
import { FieldTypeIcon, modelTypeToUidt } from '../../utils/fieldTypeIcon';
import { getRollupSortSupport } from '../../api/builder';
import { HelpTip } from '../../help/HelpText';
import { lblCls, inputCls, selectCls } from './catalog';
import { SEPARATORS, MAX_SEPARATOR, MAX_SORT, canJoin, keyDirLabel } from './rollupJoin';

const NO_ANSWER = 'The panel could not check whether this Baserow can sort. Close this window and try again.';

export default function RollupJoinOptions({ tableId, fields, value, onChange }) {
  const { separator, sort } = value;
  const [support, setSupport] = useState(null);   // null = still asking
  const [custom, setCustom] = useState(false);
  const sensors = useDndSensors();
  useEffect(() => {
    let alive = true;
    getRollupSortSupport(tableId)
      .then(r => { if (alive) setSupport(r); })
      .catch(() => { if (alive) setSupport({ supported: null, reason: NO_ANSWER }); });
    return () => { alive = false; };
  }, [tableId]);

  const ok = support?.supported === true;
  const byId = new Map((fields || []).map(f => [`field_${f.id}`, f]));
  const free = (fields || []).filter(f => canJoin(f) && !sort.some(s => s.fieldId === `field_${f.id}`));
  const isCustom = custom || !SEPARATORS.some(([v]) => v === separator);
  const setSort = next => onChange({ ...value, sort: next });
  const nameOf = s => (s.hidden ? 'A field you have no access to' : byId.get(s.fieldId)?.name || (fields ? 'Deleted field' : ''));

  return (
    <div className="flex flex-col gap-2" data-rollup-join="1">
      <div className="flex flex-col gap-1">
        <span><span className={lblCls}>Separator</span><HelpTip id="field.rollupJoin" /></span>
        <div className="flex gap-2">
          <select aria-label="Separator" className={selectCls} value={isCustom ? 'custom' : separator}
            onChange={e => {
              setCustom(e.target.value === 'custom');
              if (e.target.value !== 'custom') onChange({ ...value, separator: e.target.value });
            }}>
            {SEPARATORS.map(([v, l]) => <option key={l} value={v}>{l}</option>)}
            <option value="custom">Custom</option>
          </select>
          {isCustom && (
            <input aria-label="Custom separator" className={inputCls} value={separator} maxLength={MAX_SEPARATOR}
              onChange={e => onChange({ ...value, separator: e.target.value.replace(/\\+$/, '') })} />
          )}
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <span className={lblCls}>Sort by (optional)</span>
        <DndContext sensors={sensors} collisionDetection={closestCenter}
          onDragEnd={({ active, over }) => {
            const at = id => sort.findIndex(s => s.fieldId === id);
            if (ok && over && active.id !== over.id) setSort(arrayMove(sort, at(active.id), at(over.id)));
          }}>
          <SortableContext items={sort.map(s => s.fieldId)} strategy={verticalListSortingStrategy}>
            {sort.map(s => (
              <SortableRow key={s.fieldId} id={s.fieldId}>
                {listeners => (
                  <div className="flex items-center gap-2 py-1" data-sort-key={s.fieldId}>
                    <span {...listeners} className={'text-fg-faint shrink-0 ' + (ok ? 'cursor-grab' : 'opacity-60')}>
                      <GripVertical size={14} />
                    </span>
                    <span className="flex-1 min-w-0 truncate text-sm text-fg">{nameOf(s)}</span>
                    <button type="button" disabled={!ok}
                      onClick={() => setSort(sort.map(r => (r === s ? { ...r, dir: r.dir === 'desc' ? 'asc' : 'desc' } : r)))}
                      className="text-xs text-fg-muted hover:text-accent disabled:opacity-60 disabled:hover:text-fg-muted whitespace-nowrap shrink-0">
                      {fields ? keyDirLabel(byId.get(s.fieldId), s.dir) : null}
                    </button>
                    <button type="button" aria-label="Remove sort field" title="Remove sort field"
                      onClick={() => setSort(sort.filter(r => r !== s))}
                      className="text-fg-faint hover:text-danger shrink-0">
                      <Trash2 size={14} />
                    </button>
                  </div>
                )}
              </SortableRow>
            ))}
          </SortableContext>
        </DndContext>
        {sort.length < MAX_SORT && (
          <SearchableSelect value={null} size="sm" disabled={!ok}
            onChange={v => { if (v != null) setSort([...sort, { fieldId: `field_${v}`, dir: 'asc' }]); }}
            options={free.map(f => ({ value: f.id, label: f.name, icon: <FieldTypeIcon uidt={modelTypeToUidt(f.type)} size={12} /> }))}
            placeholder={support === null ? 'Checking…' : sort.length ? '— then by —' : '— pick a sort field —'} />
        )}
        {support && !ok && (
          <div className="flex gap-2 items-start text-xs text-fg-2" data-sort-unsupported="1">
            <AlertTriangle size={14} className="shrink-0 mt-0.5 text-warn" />
            <span>{sort.length > 0 && support.supported === false ? 'The value stays unsorted. ' : ''}{support.reason || NO_ANSWER}</span>
          </div>
        )}
      </div>
    </div>
  );
}
