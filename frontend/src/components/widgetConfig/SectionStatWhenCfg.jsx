// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/SectionStatWhenCfg.jsx
// T1076 S2: authoring the STAT arm of a section's visibility rule.
//
// The record arm asks about a cell on the mounted row. This one asks a TABLE for
// a number and compares it to a threshold -- "show this section when there is at
// least one overdue row", "hide it when this employee has zero time entries".
//
// Two worlds, one editor, exactly as in BadgesTab (T1047), because it is the same
// question with the same two shapes. In a RECORD layout the aggregate can be
// scoped to the record being viewed by binding through a link field on the host
// table, and the source table is then LOCKED to that link's target. On a PAGE
// section there is nothing mounted, so the designer picks the source table
// directly and StatTileConfig shows its own picker.
//
// The link target is resolved ONCE, here, and persisted on stat.tableId. Neither
// the runtime hook nor the PDF renderer may need the host schema to know what
// they are counting -- the hook answers for sections whose bodies are unmounted,
// and the renderer runs with no client at all.
import { useEffect, useState } from 'react';
import { HelpTip, HelpNote } from "../../help/HelpText";   // T1112: shared help registry
import { getBrFields } from '../../api/baserow';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import FilterControl from '../FilterControl';
import StatTileConfig from '../../widgets/StatTile/Config';
import { F, Seg } from './PanelPrimitives';
import SearchableSelect from '../SearchableSelect';

const LINK_UIDTS = new Set(['Links', 'LinkToAnotherRecord']);

// Mirrors STAT_RULE_OPS in backend/form_visibility.py and evalStatRule in
// hooks/useSectionStatVisibility.js. Three places, one list -- and the list is a
// subset of the operators the rest of the app already speaks, so nothing here
// invents a token.
const RULE_OPS = [
  { value: 'higher_than', label: 'is more than' },
  { value: 'higher_than_or_equal', label: 'is at least' },
  { value: 'lower_than', label: 'is less than' },
  { value: 'lower_than_or_equal', label: 'is at most' },
  { value: 'equal', label: 'is' },
  { value: 'not_equal', label: 'is not' },
  { value: 'not_empty', label: 'is anything but zero' },
  { value: 'empty', label: 'is zero or nothing' },
];
const VALUELESS = new Set(['empty', 'not_empty']);

// T1141: `noun` is what the rule governs, because this editor is mounted by BOTH
// the section arm (SectionVisibleWhenCfg) and, since T1141 S10, the widget arm
// (WidgetVisibleWhenCfg). It kept saying "Show the section when the number" on a
// widget -- the copy of a control is part of the control, and one that names the
// wrong thing is how a designer learns to distrust the panel.
export default function SectionStatWhenCfg({ vw, ch, tableId = null, noun = 'section' }) {
  const [linkOpts, setLinkOpts] = useState([]);
  // T1076 (the maintainer): scope is ONE choice with two shapes, not two controls that
  // happen to fight. Picking a link locked the table -- correct -- but picking a
  // table left the link picker standing next to it with no way back, so the
  // editor showed a state the rule cannot be in. An explicit switch makes both
  // directions reversible and makes the exclusivity visible instead of implied.
  // `armedLink` exists because choosing "linked" is a UI state BEFORE a link is
  // picked; without it the switch would snap back the moment it was clicked.
  const [armedLink, setArmedLink] = useState(false);
  const stat = vw?.stat ?? {};
  const rule = vw?.rule ?? { operator: 'higher_than', value: 0 };
  const isRecordScoped = tableId != null;

  useEffect(() => {
    if (!tableId) { setLinkOpts([]); return; }
    getBrFields(tableId)
      .then(r => setLinkOpts((r?.fields ?? [])
        .filter(f => LINK_UIDTS.has(f.uidt) || f.link_row_table_id != null)
        .map(f => ({ value: f.id, label: f.title, target: f.link_row_table_id ?? null,
                     icon: <FieldTypeIcon uidt={f.uidt} size={12} /> }))))
      .catch(() => {});
  }, [tableId]);

  const put = (patch) => ch({ visibleWhen: { source: 'stat', stat, rule, ...patch } });
  const chStat = (patch) => put({ stat: { ...stat, ...patch } });
  const chRule = (patch) => put({ rule: { ...rule, ...patch } });

  function pickLink(fid) {
    const opt = linkOpts.find(o => o.value === fid);
    put({ stat: { ...stat, linkField: fid || undefined,
                  tableId: opt?.target ?? undefined, field: '', aggregation: 'count_records' } });
  }

  const linkMode = armedLink || !!stat.linkField;
  // Leaving link scope drops the link AND the table it locked: keeping the table
  // would silently promote "this record's rows" to "every row", which is a
  // different and much larger question -- the same refusal the runtime hook and
  // the PDF renderer make when a scope goes missing.
  function setScope(v) {
    if (v === 'link') { setArmedLink(true); return; }
    setArmedLink(false);
    put({ stat: { ...stat, linkField: undefined, tableId: undefined, field: '', aggregation: 'count_records' } });
  }

  return (
    <div className="space-y-3">
      {isRecordScoped && (
        <F label="Count">
          <Seg value={linkMode ? 'link' : 'all'} onChange={setScope}
            options={[{ value: 'all', label: 'A whole table' },
                      { value: 'link', label: 'Linked to this record' }]} />
          <p className="text-2xs text-fg-faint pt-1">
            {linkMode ? 'Only rows linked to the record on screen.' : 'Any table, with whatever filters you set.'}
            <HelpTip id="section.statScope" params={{ link: linkMode }} />
          </p>
        </F>
      )}

      {linkMode && (
        <F label="Through which link">
          <SearchableSelect
            value={stat.linkField ?? ''}
            onChange={pickLink}
            options={linkOpts}
            placeholder="— select a link field —"
          />
        </F>
      )}

      {(!linkMode || stat.linkField) && (<>
        <StatTileConfig c={stat} ch={chStat}
                        lockedTableId={linkMode ? stat.tableId : null}
                        hostTableId={tableId} />
        {stat.tableId != null && (
          <F label="Filter">
            <FilterControl tableId={stat.tableId} value={stat.filters ?? null}
                           onChange={v => chStat({ filters: v })} />
          </F>
        )}
        <div className="pt-2 border-t border-line space-y-2">
          <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">{`Show the ${noun} when the number`}</div>
          <div className="flex items-center gap-2">
            <div className="flex-1 min-w-0">
              <SearchableSelect value={rule.operator ?? 'higher_than'}
                        onChange={op => chRule({ operator: op, ...(VALUELESS.has(op) ? { value: undefined } : {}) })}
                        options={RULE_OPS} />
            </div>
            {!VALUELESS.has(rule.operator) && (
              <input type="number" value={rule.value ?? 0}
                     onChange={e => chRule({ value: e.target.value === '' ? '' : Number(e.target.value) })}
                     className="w-24 text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
            )}
          </div>
          <HelpNote id="section.statWhenNotSecurity" />
        </div>
      </>)}
    </div>
  );
}
