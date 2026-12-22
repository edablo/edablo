// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/TimelineHoverCard.jsx -- T1320: what a native tooltip could
// not show for one bar: duration or "milestone", group, colour field,
// predecessors (T1319), bad data. Rendered for the pointer AND keyboard focus,
// pointer-events none so it never steals the hover that opened it.
import SmartPortal from '../../components/SmartPortal';
import { dayDiff } from './timelineMath';

const pad2 = (n) => String(n).padStart(2, '0');
const ymd  = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;

// `bar` = {row, start, end, bad}; `field` = (title) => display string of row[title].
export default function TimelineHoverCard({ anchor, bar, label, hasEndField, groupTitle, colorTitle, dependsTitle, field, t }) {
  if (!anchor || !bar) return null;
  const days = dayDiff(bar.start, bar.end || bar.start) + 1;
  const range = bar.end ? `${ymd(bar.start)} → ${ymd(bar.end)}` : ymd(bar.start);
  const tail = bar.end && !bar.bad ? ` · ${t('timeline.days', { count: days })}` : (!bar.end && hasEndField ? ` · ${t('timeline.milestone')}` : '');
  const group = groupTitle ? field(groupTitle) : '';
  const colour = colorTitle && colorTitle !== groupTitle ? field(colorTitle) : '';
  const preds = dependsTitle ? field(dependsTitle) : '';
  return (
    <SmartPortal anchor={anchor} placement="top-start" zIndex={60}>
      <div className="bg-popover border border-line rounded-xl shadow-menu px-3 py-2 text-xs max-w-xs pointer-events-none">
        <div className="font-medium text-fg truncate">{label}</div>
        <div className="text-fg-muted" style={{ fontVariantNumeric: 'tabular-nums' }}>{range}{tail}</div>
        {bar.bad && <div className="text-danger">{t('timeline.endBeforeStart')}</div>}
        {group && <div className="text-fg-2"><span className="text-fg-faint">{groupTitle}: </span>{group}</div>}
        {colour && <div className="text-fg-2"><span className="text-fg-faint">{colorTitle}: </span>{colour}</div>}
        {preds && <div className="text-fg-2"><span className="text-fg-faint">{dependsTitle}: </span>{preds}</div>}
      </div>
    </SmartPortal>
  );
}
