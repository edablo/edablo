// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ViewVisibleWhenCfg.jsx
// T1749: the "Visible when" chapter of a PAGE VIEW (a tab).
//
// The chapter was in the rail since navConfig listed `visible_when` for `view`,
// and WidgetConfigPanel's view branch fell through to `return null` -- so
// clicking it opened an EMPTY WINDOW. That is the worst of the three possible
// states: it reads as a load that never finished rather than as a setting that
// is not there, so a designer waits instead of looking elsewhere. The maintainer's ruling
// (2026-09-19) was to IMPLEMENT the rule rather than drop the entry from the
// rail.
//
// WHY THERE IS ONLY ONE ARM HERE, AND WHY THE OTHER ONE IS STILL DRAWN.
// A section's rule has two arms: `record` (does THIS record have anything to say
// through the section) and `stat` (ask a table a question). A page tab has no
// record -- nothing is mounted under it to evaluate against -- so the record arm
// has no subject, not merely no data. It is drawn DISABLED with the reason in its
// tooltip rather than omitted, because T1123 is exactly about this case: a setup
// the host cannot use is present and greyed, never silently absent. Omitting it
// would make the switch look like it never had two sides.
//
// The editor itself is SectionStatWhenCfg, mounted whole. It already takes a
// `noun` (T1141 added it when the widget arm reused it), so this is a third
// caller of one control, not a third copy of one idea. `tableId={null}` is what
// says "not record-scoped": the link-scope switch inside it hides itself, and the
// rule can only ask about a whole table -- which is the only question a tab can
// ask.
import { useState } from 'react';
import { HelpTip } from '../../help/HelpText';
import { Seg } from './PanelPrimitives';
import SectionStatWhenCfg from './SectionStatWhenCfg';

const NO_RECORD = 'A page tab has no record to evaluate — nothing is mounted under a tab to ask about. Ask a table instead.';

export default function ViewVisibleWhenCfg({ c = {}, ch, viewId = null }) {
  // "Conditional" with nothing built yet is a UI state, never a saved one --
  // same reasoning as SectionVisibleWhenCfg: switching to Conditional and
  // changing your mind must not leave a tab carrying an empty rule.
  const [armed, setArmed] = useState(false);
  const vw = c.visibleWhen;
  const conditional = vw?.source === 'stat' || armed;

  function setMode(v) {
    if (v === 'cond') {
      setArmed(true);
      if (vw?.source !== 'stat') {
        ch({ visibleWhen: { source: 'stat', stat: { aggregation: 'count_records' },
                            rule: { operator: 'higher_than', value: 0 } } });
      }
    } else {
      setArmed(false);
      ch({ visibleWhen: undefined });
    }
  }

  return (
    <div className="space-y-2" data-view-visible-when={viewId || '1'}>
      <p className="text-xs font-medium text-fg-muted uppercase tracking-wide">When this tab appears</p>
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">Visible</span>
        <Seg value={conditional ? 'cond' : 'always'} onChange={setMode}
          options={[{ value: 'always', label: 'Always' }, { value: 'cond', label: 'Conditional' }]} />
      </div>

      {conditional && (
        <div className="flex items-center justify-between pt-1">
          <span className="text-xs font-medium text-fg-muted">Ask about</span>
          <Seg value="stat" onChange={() => {}}
            options={[{ value: 'record', label: 'This record', disabled: true, title: NO_RECORD },
                      { value: 'stat', label: 'A table' }]} />
        </div>
      )}

      {conditional && (
        <SectionStatWhenCfg vw={vw} ch={ch} tableId={null} noun="tab" />
      )}

      {conditional && (
        <p className="text-xs text-fg-faint">
          The Designer always shows the tab, so you can reach its settings.
          <HelpTip id="view.visibleWhen" />
        </p>
      )}
    </div>
  );
}
