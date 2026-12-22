// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/BadgesTab.jsx
// T1047 S1: the section's Badges tab -- a list of aggregate pills drawn on the
// section header, including while the section is collapsed.
//
// Deliberately the same shape as ButtonList: a collapsed row per entry, expand to
// edit, add at the bottom. A designer who has configured section buttons already
// knows how this works.
//
// The value editor is StatTileConfig ITSELF, not a copy of it. Source, type
// (Count / Summary / Multi), aggregation and number format therefore mean exactly
// what they mean on a tile, and a fix to one is a fix to both. Same for the rule
// list: ColorRulesEditor is reused whole, so the `hide` outcome (S2) is what makes
// a badge disappear when it has nothing to report.
import { useState, useEffect } from 'react';
import { HelpTip } from "../../help/HelpText";   // T1112: shared help registry
import { ChevronDown, ChevronRight, Trash2, Plus, GripVertical, Copy } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import IconPickerButton from '../IconPicker';
import SearchableSelect from '../SearchableSelect';
import StatTileConfig from '../../widgets/StatTile/Config';
import ColorRulesEditor from '../../widgets/StatTile/ColorRulesEditor';
import FilterControl from '../FilterControl';
import { getBrFields } from '../../api/baserow';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { startNumberFormat } from '../../utils/numberLocale';   // T2505
import { F, SetupTile } from './PanelPrimitives';
import { MAX_SECTION_BADGES } from '../../widgets/SectionHeader/SectionBadges';

const LINK_UIDTS = new Set(['LinkToAnotherRecord', 'Link', 'link_row']);

const genId = () => Math.random().toString(36).slice(2, 8);

function newBadge() {
  return {
    id: genId(),
    fieldId: '',
    label: '',
    icon: null,
    stat: { aggregation: 'count_records', decimals: 0, colorRules: [], ...startNumberFormat('separator') },
  };
}

// A copy must share NOTHING mutable with its original: stat is a nested object
// and colorRules a nested array, so a plain {...badge} would hand both badges
// the same rule list and editing one would silently edit the other. Rule ids are
// reminted too -- they are only ever scoped within one badge today, but a
// duplicate id is the kind of thing that stays harmless right up until some
// future code flattens the lists.
function copyBadge(badge) {
  const stat = badge.stat ?? {};
  return {
    ...badge,
    id: genId(),
    stat: {
      ...stat,
      filters: stat.filters ? JSON.parse(JSON.stringify(stat.filters)) : stat.filters,
      colorRules: (stat.colorRules ?? []).map(r => ({ ...r, id: r.operator === 'otherwise' ? r.id : genId() })),
    },
  };
}

function BadgeRow({ badge, tableId, expanded, onToggle, onChange, onRemove, onDuplicate, atCap }) {
  // T1047 S1c: the grip was drawn before it did anything, which is worse than no
  // grip at all -- a handle that does not drag teaches the designer the list is
  // broken. Same dnd-kit wiring as ButtonList so both section lists reorder
  // identically; `listeners` go on the GRIP only, or the expand/collapse click
  // inside the row starts a drag instead.
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: badge.id });
  const dragStyle = {
    transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined,
    transition,
    opacity: isDragging ? 0.5 : 1,
  };
  const [linkOpts, setLinkOpts] = useState([]);
  const stat = badge.stat ?? {};
  // Two worlds, one editor. In a RECORD layout the badge is scoped to the record
  // being viewed, so it binds through a link field on the host table (the T1032
  // binding) and the source table is locked to that link's target. On a PAGE
  // section there is no record to scope to, so the designer picks the source
  // table directly and StatTileConfig shows its own Table picker.
  const isRecordScoped = tableId != null;

  // Link fields on the HOST table -- picking one is what scopes the badge to the
  // record being viewed. Same binding StatRecordWidget uses (T1032).
  useEffect(() => {
    if (!tableId) { setLinkOpts([]); return; }    getBrFields(tableId)
      .then(r => setLinkOpts((r?.fields ?? [])
        .filter(f => LINK_UIDTS.has(f.uidt) || f.link_row_table_id != null)
        .map(f => ({ value: f.id, label: f.title, target: f.link_row_table_id ?? null,
                     icon: <FieldTypeIcon uidt={f.uidt} size={12} /> }))))
      .catch(() => {});
  }, [tableId]);

  // Resolve the link target ONCE, here, and persist it on stat.tableId. The
  // header renderer must never need the host schema to know what it counts --
  // it draws while the section body is unmounted.
  function pickField(fid) {
    const opt = linkOpts.find(o => o.value === fid);
    onChange({ ...badge, fieldId: fid,
               stat: { ...stat, tableId: opt?.target ?? undefined, field: '', aggregation: 'count_records' } });
  }
  const chStat = (patch) => onChange({ ...badge, stat: { ...stat, ...patch } });

  // With no label the row must still identify itself, so fall back to the ICON
  // NAME rather than a generic phrase: several icon-only badges all reading
  // "icon only" is a list that tells you nothing about which row is which.
  const preview = (badge.label || '').trim() || badge.icon || 'unnamed';

  return (
    // T1051 (the maintainer 2026-08-17): a badge row is a draggable, expandable TILE, so
    // it takes the same recipe UserFiltersTab and ButtonsTab already use --
    // border on the wrapper, bg-surface on the HEADER ROW only, expanded body
    // left on the panel's own surface. It used to carry the fill on the whole
    // card instead, which is why badges and user filters never looked alike.
    // White here is not "editable" in the typing sense: it marks the object you
    // grab and open. Hover is surface-2, not canvas -- against a canvas panel a
    // canvas hover would make the tile dissolve into the background.
    // T1051 S2: the tile recipe now lives in SetupTile (PanelPrimitives). Every
    // reason it looks the way it does is documented there, in one place, instead
    // of in five copies that had to be kept in step by hand.
    <SetupTile
      innerRef={setNodeRef}
      style={dragStyle}
      expanded={expanded}
      header={<>
        <button
          ref={undefined}
          {...attributes}
          {...listeners}
          title="Drag to reorder"
          aria-label="Drag to reorder badge"
          className="shrink-0 cursor-grab active:cursor-grabbing text-fg-faint hover:text-fg-2 transition-colors"
        >
          <GripVertical size={14} className="shrink-0" />
        </button>
        <button onClick={onToggle} className="shrink-0 text-fg-muted hover:text-fg transition-colors">
          {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <span className="text-xs text-fg-2 truncate flex-1">{preview}</span>
        <button
          onClick={onDuplicate}
          disabled={atCap}
          title={atCap ? `A section shows at most ${MAX_SECTION_BADGES} badges` : 'Duplicate badge'}
          aria-label="Duplicate badge"
          className={'p-1 transition-colors ' + (atCap ? 'text-fg-faint/40 cursor-not-allowed' : 'text-fg-faint hover:text-fg-2')}
        >
          <Copy size={14} />
        </button>
        <button onClick={onRemove} className="p-1 text-fg-faint hover:text-red-500 transition-colors">
          <Trash2 size={14} />
        </button>
      </>}
    >
      {expanded && (
        <div className="space-y-3">
          {isRecordScoped && (
            <F label="Linked field">
              <SearchableSelect
                value={badge.fieldId ?? ''}
                onChange={pickField}
                options={[{ value: '', label: '\u2014 select link field \u2014' }, ...linkOpts]}
                placeholder="&mdash; select link field &mdash;"
              />
            </F>
          )}

          {(stat.tableId != null || !isRecordScoped) && (
            <>
              {/* hideMulti stays FALSE: multiAgg resolves several sources through a
                  formula to ONE number, which fits a pill unchanged.
                  lockedTableId only in the record world -- on a page the Table
                  picker inside StatTileConfig is the source selector. */}
              <StatTileConfig c={stat} ch={chStat}
                              lockedTableId={isRecordScoped ? stat.tableId : null}
                              hostTableId={tableId} />
              {stat.tableId != null && (
                <F label="Filter">
                  <FilterControl tableId={stat.tableId} value={stat.filters ?? null}
                                 onChange={v => chStat({ filters: v })} />
                </F>
              )}
              <div className="pt-2 border-t border-line space-y-2">
                <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Appearance</div>
                <div className="flex items-center gap-2">
                  <IconPickerButton currentIcon={badge.icon ?? null}
                                    onSelect={icon => onChange({ ...badge, icon })} />
                  <input
                    type="text"
                    value={badge.label ?? ''}
                    onChange={e => onChange({ ...badge, label: e.target.value })}
                    placeholder="Label (leave empty for icon only)"
                    // T1051: bg-surface -- this is an editable field and had no
                    // background of its own, which only worked while the panel
                    // behind it was already white.
                    className="flex-1 min-w-0 text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"
                  />
                </div>
              </div>
              <div className="pt-2 border-t border-line space-y-2">
                <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Rules<HelpTip id="badges.hideWhenMatched" /></div>
                <ColorRulesEditor rules={stat.colorRules ?? []}
                                  onChange={v => chStat({ colorRules: v })} />
              </div>
            </>
          )}
        </div>
      )}
    </SetupTile>
  );
}

export default function BadgeList({ list, onListChange, tableId = null }) {
  const arr = Array.isArray(list) ? list : [];
  const [expanded, setExpanded] = useState(null);
  const sensors = useDndSensors();
  const atCap = arr.length >= MAX_SECTION_BADGES;

  const update = (id, b) => onListChange(arr.map(x => (x.id === id ? b : x)));
  const remove = (id) => { onListChange(arr.filter(x => x.id !== id)); if (expanded === id) setExpanded(null); };
  const add = () => { const b = newBadge(); onListChange([...arr, b]); setExpanded(b.id); };
  // Insert the copy right AFTER its original rather than at the end: a duplicate
  // is made to change one detail, so it belongs next to the thing it was copied
  // from, and the header order stays predictable. Expanded immediately, for the
  // same reason -- that is where the work is.
  const duplicate = (id) => {
    if (arr.length >= MAX_SECTION_BADGES) return;
    const idx = arr.findIndex(x => x.id === id);
    if (idx === -1) return;
    const copy = copyBadge(arr[idx]);
    const next = arr.slice();
    next.splice(idx + 1, 0, copy);
    onListChange(next);
    setExpanded(copy.id);
  };
  // Order is the reading order in the header, so it is a real setting, not a
  // cosmetic one: the pill a viewer should notice first goes first.
  const reorder = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = arr.findIndex(x => x.id === active.id);
    const to   = arr.findIndex(x => x.id === over.id);
    if (from === -1 || to === -1) return;
    const copy = arr.slice();
    const [moved] = copy.splice(from, 1);
    copy.splice(to, 0, moved);
    onListChange(copy);
  };

  return (
    <div className="space-y-2">
      <p className="text-xs text-fg-faint">
        Badges stay on the header while the section is collapsed.<HelpTip id="badges.header" />
      </p>
      {arr.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorder}>
          <SortableContext items={arr.map(b => b.id)} strategy={verticalListSortingStrategy}>
            <div className="space-y-1">
              {arr.map(b => (
                <BadgeRow
                  key={b.id}
                  badge={b}
                  tableId={tableId}
                  expanded={expanded === b.id}
                  onToggle={() => setExpanded(expanded === b.id ? null : b.id)}
                  onChange={next => update(b.id, next)}
                  onRemove={() => remove(b.id)}
                  onDuplicate={() => duplicate(b.id)}
                  atCap={atCap}
                />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
      {/* The cap is a design decision, not a technical limit: it stops a header
          turning into a wall of numbers. State the reason rather than greying
          out a control with no explanation. */}
      <button
        onClick={add}
        disabled={atCap}
        title={atCap ? `A section shows at most ${MAX_SECTION_BADGES} badges` : undefined}
        className={'flex items-center gap-1 text-xs font-medium transition-colors '
          + (atCap ? 'text-fg-faint cursor-not-allowed' : 'text-accent hover:text-accent')}
      >
        <Plus size={14} /> Add badge
      </button>
      {atCap && (
        <p className="text-2xs text-fg-faint">
          {MAX_SECTION_BADGES} is the maximum. Past that the header stops reading as a signal.
        </p>
      )}
    </div>
  );
}
