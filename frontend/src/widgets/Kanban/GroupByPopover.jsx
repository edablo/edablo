// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/GroupByPopover.jsx - the per-session stack/swimlane override (T1479, action 3).
//
// Lifted out of KanbanWidget's return, where it sat eleven levels deep inside a
// JSX expression -- the depth the 2026-09-06 audit named. Nothing about it is
// changed; it is the same markup with its own name, which is the whole benefit:
// the board's render tree now says WHAT is there instead of showing how it is
// built.
//
// Deliberately kanban-specific and NOT shared with the table (T82 S3). In a
// table "group" means multi-field grouping; on a board it means which field
// defines the COLUMNS (stack) and which the LANES (swimlane). Search and Filter
// are shared controls precisely because they do mean the same thing in both.
import { Layers, RotateCcw } from 'lucide-react';
import SmartPortal from '../../components/SmartPortal';
import { Select } from '../../components/FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import { useTranslation } from 'react-i18next';

export default function GroupByPopover({ open, setOpen, btnRef, gb, stackField, swimlaneField, ssFields, fields, patchView }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  return (
            <div className="relative" ref={btnRef}>
              <button type="button" onClick={() => setOpen((p) => !p)}
                title={tc('kanban.groupBy')}
                className={'p-1.5 rounded-lg transition-colors ' + (open ? 'bg-accent-bg text-accent' : ((gb.stackFieldId != null || gb.swimlaneFieldId != null) ? 'text-accent hover:bg-surface-2' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2'))}>
                <Layers size={14} strokeWidth={2} />
              </button>
              {open && (
                <SmartPortal anchor={btnRef} onClose={() => setOpen(false)}>
                  <div className="bg-popover rounded-xl shadow-menu border border-line p-3" style={{ minWidth: 260 }}>
                    <div className="text-2xs font-semibold text-fg-muted mb-2">{tc('kanban.groupBySession')}</div>
                    <label className="block text-2xs text-fg-muted mb-1">{tc('kanban.stackField')}</label>
                    <Select density="form" className="w-full mb-2"
                      value={stackField ? String(stackField.id) : ''}
                      onChange={(v) => patchView({ groupBy: { ...gb, stackFieldId: v || null } })}
                      options={ssFields.length === 0
                        ? [{ value: '', label: tc('kanban.noSingleSelect') }]
                        : ssFields.map((f) => ({ value: String(f.id), label: f.title }))} />
                    <label className="block text-2xs text-fg-muted mb-1">{tc('kanban.swimlaneField')}</label>
                    <Select density="form" className="w-full"
                      value={swimlaneField ? String(swimlaneField.id) : ''}
                      onChange={(v) => patchView({ groupBy: { ...gb, swimlaneFieldId: v } })}
                      options={[{ value: '', label: tc('kanban.none') },
                        ...fields.map((f) => ({ value: String(f.id), label: f.title }))]} />
                    <div className="pt-2 mt-2 border-t border-line flex justify-end">
                      <button type="button"
                        onClick={() => { if (gb.stackFieldId != null || gb.swimlaneFieldId != null) patchView({ groupBy: { stackFieldId: null, swimlaneFieldId: null } }); }}
                        className={'flex items-center gap-1 text-xs transition-colors px-2 py-1 ' + ((gb.stackFieldId != null || gb.swimlaneFieldId != null) ? 'text-fg-faint hover:text-fg-2 cursor-pointer' : 'text-fg-faint cursor-default')}>
                        <RotateCcw size={12} /> {tc('kanban.resetDefault')}
                      </button>
                    </div>
                  </div>
                </SmartPortal>
              )}
            </div>
  );
}
