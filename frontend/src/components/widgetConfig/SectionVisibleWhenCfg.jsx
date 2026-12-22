// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/SectionVisibleWhenCfg.jsx
// T1073: the conditional half of a section's visibility.
//
// Two gates sit on a section and they are perpendicular, not alternatives.
// `visibleTo` (T238, the chips above this block) answers WHO may see it and is
// enforced server-side -- router_pageconfig strips the section from the payload
// for a role that fails it. `visibleWhen` answers whether THIS record has
// anything to say through the section, and is presentation only: the row is at
// the client either way. They multiply. A role that fails visibleTo never sees
// the section however the condition answers, and a rule here never grants
// anything to anybody.
//
// The builder is the same FilterControl a view filter uses, because T947 already
// paid for that: the tree shape, the evaluator (utils/conditionEval) and the
// operator whitelist are shared, so this is a fourth TARGET rather than a fifth
// mechanism. What differs is the vocabulary token: `visibilitySafe="section"`
// admits the date family, which the form-field target still cannot execute (see
// SECTION_VISIBILITY_SAFE_OPS in FilterControl/utils and its mirror in
// backend/form_visibility.py -- edited together or not at all).
//
// AI assist stays OFF for the same reason as on form fields: /api/ai/nl-filter
// answers in the FULL view-filter vocabulary, so its count and aggregate
// operators would land here as conditions no evaluator on either side runs, and
// a condition that compiles to silence is T874.
import { useMemo, useState, useEffect } from 'react';
import { HelpTip } from "../../help/HelpText";   // T1112: shared help registry
import FilterControl from '../FilterControl';
import { Seg } from './PanelPrimitives';
import { upgradeVisibleWhen } from '../../utils/formVisibility';
import SectionStatWhenCfg from './SectionStatWhenCfg';   // T1076 S2: the stat arm's editor
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

export default function SectionVisibleWhenCfg({ header = {}, ch, tableId = null, schemaMap = EMPTY_OBJECT, sectionId = null }) {
  // Read both dialects (flat T152, tree T947), hand the builder a tree. Memoised
  // because a fresh object each render restarts FilterControl's integrity check.
  const tree = useMemo(() => upgradeVisibleWhen(header.visibleWhen, schemaMap),
    [header.visibleWhen, schemaMap]);
  // "Conditional" with nothing built yet is a UI state, never a saved one --
  // otherwise switching to Conditional and changing your mind would leave a
  // section carrying an empty rule. Reset on section switch: this component does
  // not remount between sections, and a leftover `true` would read as "this
  // section has a rule" on one that has none.
  const [armed, setArmed] = useState(false);
  useEffect(() => { setArmed(false); }, [sectionId]);
  // T1076: which ARM this section uses. 'stat' is explicit on disk; anything else
  // (including the absence of the key on every rule written before T1076) is the
  // record arm, which is why the check is for the one value and not against a list.
  const isStat = header.visibleWhen?.source === 'stat';
  // T1076 (the maintainer): a PAGE section has nothing mounted, so "This record" is not a
  // choice there -- it is a dead half of a switch. The arm is decided by where
  // you are, and the switch only appears where both answers are real.
  const isPage = tableId == null;
  const conditional = !!tree || armed || isStat;
  const put = next => ch({ visibleWhen: (next && next.conditions && next.conditions.length) ? next : undefined });
  const mode = header.visibleWhenMode === 'collapse' ? 'collapse' : 'hide';
  // Switching arms CLEARS the other one instead of keeping it parked. A rule that
  // survives invisibly under a switched-off source is the shape of a setting that
  // comes back from the dead three months later; the two arms share a key, so
  // only one of them may be real at a time.
  const setSource = (src) => {
    if (src === 'stat') {
      setArmed(true);
      ch({ visibleWhen: { source: 'stat', stat: { aggregation: 'count_records' }, rule: { operator: 'higher_than', value: 0 } } });
    } else {
      setArmed(true);
      ch({ visibleWhen: undefined });
    }
  };

  return (
    // T1074: no top border any more -- this is a whole tab now, not a block
    // appended under the role chips.
    <div className="space-y-2">
      <p className="text-xs font-medium text-fg-muted uppercase tracking-wide">When this section appears</p>
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">Visible</span>
        <Seg value={conditional ? 'cond' : 'always'}
          onChange={v => {
            if (v === 'cond') { if (isPage) setSource('stat'); else setArmed(true); }
            else { setArmed(false); ch({ visibleWhen: undefined }); }
          }}
          options={[{ value: 'always', label: 'Always' }, { value: 'cond', label: 'Conditional' }]} />
      </div>
      {conditional && !isPage && (
        <div className="flex items-center justify-between pt-1">
          <span className="text-xs font-medium text-fg-muted">Ask about</span>
          <Seg value={isStat ? 'stat' : 'record'}
            onChange={setSource}
            options={[{ value: 'record', label: 'This record' }, { value: 'stat', label: 'A table' }]} />
        </div>
      )}
      {conditional && isStat && (
        <SectionStatWhenCfg vw={header.visibleWhen} ch={ch} tableId={tableId} />
      )}
      {conditional && !isStat && !!tableId && (<>
        <FilterControl
          tableId={tableId}
          value={tree || undefined}
          onChange={put}
          visibilitySafe="section"
          aiAssist={false}
          toolbarLabel="Conditions" />
      </>)}
      {conditional && (<>
        {/* The OUTCOME. Worth a control rather than a constant: a section that
            vanishes produces "where did my tab go", a folded one produces a
            click, and which of those is right depends on whether the section is
            irrelevant or merely quiet for this record. */}
        <div className="flex items-center justify-between pt-1">
          <span className="text-xs font-medium text-fg-muted">When it does not match</span>
          <Seg value={mode}
            onChange={v => ch({ visibleWhenMode: v === 'collapse' ? 'collapse' : undefined })}
            options={[{ value: 'hide', label: 'Hide' }, { value: 'collapse', label: 'Collapse' }]} />
        </div>
        <p className="text-xs text-fg-faint">
          The Designer always renders the section so it stays editable.<HelpTip id="section.visibleWhen" params={{ isStat }} />
        </p>
      </>)}
    </div>
  );
}
