// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/SectionHeader/SectionBadges.jsx
// T1047 S1: small aggregate pills drawn on a section header.
//
// Why these are not stat tiles: a collapsed section does not mount its body, so
// anything living in the layout layer is switched off exactly when the reader
// needs the signal. The HEADER always renders. A badge is therefore a section
// setting (section.header.badges[]) and is deliberately the ONE thing that
// survives collapse -- the filter bar, the button strip and the export icon all
// go away with the content (T905), because they act on content that is not
// there. A badge reports on it instead, which is the whole point.
//
// A badge that has nothing to report renders NOTHING. Silence is the signal: if
// every section always showed a pill, no pill would mean anything. That is the
// `hide` rule outcome from T1047 S2, shared with the tile.
import { useEffect, useState, useCallback } from 'react';
import AggPill from '../../components/AggPill';
import { batchedAggregateGet } from '../../state/aggregateBatch';
import { usePageSSE } from '../../hooks/usePageSSE';
import { toWhereString } from '../../components/FilterControl/utils';
import { fmtStatNum, evalColorRules } from '../StatTile/statValue';

// A section shows at most this many badges. Ten rather than a handful because an
// icon-only pill is narrow: a row of them still scans in one glance, while three
// LABELLED pills already fill the header. The cap exists to stop a header
// becoming a wall of numbers, not to ration the feature.
export const MAX_SECTION_BADGES = 10;

// One pill. Value fetching mirrors StatTile's single-source path on purpose:
// batchedAggregateGet coalesces every badge and tile in one flush window into a
// single POST /batch (T984 S5), so a record with a dozen badged sections costs
// one request, not a dozen.
function SectionBadge({ badge, pageId, sectionId, hostTable, hostRow, isCollapsed, onExpand }) {
  const [value, setValue] = useState(null);
  const stat = badge?.stat ?? {};
  // The source table is resolved ONCE at config time and persisted on the stat
  // subobject, exactly as StatRecordWidget locks it to the link target. The
  // renderer must not need the host schema to know what it is counting: a header
  // draws long before (and while) its section body is unmounted.
  const targetTableId = stat.tableId ?? null;

  const where = stat.filters?.conditions?.length ? toWhereString(stat.filters) : (stat.where ?? '');
  const filtersJson = stat.filters ? JSON.stringify(stat.filters) : null;
  const linkField = badge?.fieldId || '';
  const scoped = hostTable != null && hostRow != null && !!linkField;

  // One query builder for both the poll and the SSE path, so the two cannot
  // drift into asking different questions and showing different numbers.
  const buildQuery = useCallback(() => {
    const q = { tableId: targetTableId, aggregation: stat.aggregation || 'count_records',
                pageId, widgetId: sectionId };
    if (stat.field) q.field = stat.field;
    if (where) q.where = where;
    if (filtersJson) q.filters = filtersJson;
    if (scoped) { q.hostTable = hostTable; q.hostRow = hostRow; q.linkField = linkField; }
    return q;
  }, [targetTableId, stat.aggregation, stat.field, where, filtersJson, pageId, sectionId,
      scoped, hostTable, hostRow, linkField]);

  const canFetch = !!pageId && !!sectionId && targetTableId != null && (!linkField || scoped);

  useEffect(() => {
    // S0 GUARD -- do not soften this. is_widget_accessible opens with
    // `if not page_id or not widget_id: return True`, and both values come from
    // the client, so a request that omits either SKIPS the permission gate
    // entirely. A badge that cannot name its page and its section must issue no
    // request at all rather than fall back to an unscoped read.
    if (!canFetch) return;
    let alive = true;
    function fetchValue() {
      if (document.visibilityState === 'hidden') return;
      batchedAggregateGet(buildQuery())
        .then(r => { if (alive) setValue(r?.value ?? null); })
        .catch(() => { if (alive) setValue(null); });
    }
    const t = setTimeout(fetchValue, 250 + Math.floor(Math.random() * 750));
    const poll = setInterval(fetchValue, 20000);
    document.addEventListener('visibilitychange', fetchValue);
    return () => { alive = false; clearTimeout(t); clearInterval(poll);
                   document.removeEventListener('visibilitychange', fetchValue); };
  }, [canFetch, buildQuery]);

  // A badge that only catches up on the 20s poll (or, as the maintainer found, on a page
  // reload) is not a signal -- the point is to see a problem appear the moment
  // it appears. Same live path the tile uses: subscribe to the page SSE and
  // refetch when a watched table changes.
  //
  // A record-scoped badge watches BOTH tables: target rows change the aggregate,
  // and edits to the host row change which rows are even linked. String() on
  // both sides because SSE table ids arrive as number OR string -- the T1017
  // trap, and the reason a plain === would silently never match.
  const watchIds = [targetTableId, hostTable].filter(v => v != null && v !== '');
  const { lastEvent } = usePageSSE(pageId, watchIds);
  useEffect(() => {
    if (!lastEvent || !canFetch) return;
    if (!watchIds.some(t => String(t) === String(lastEvent.table))) return;
    let alive = true;
    batchedAggregateGet(buildQuery())
      .then(r => { if (alive) setValue(r?.value ?? null); })
      .catch(() => {});
    return () => { alive = false; };
    // Deps are lastEvent ALONE, deliberately -- same posture as the tile. This
    // effect reacts to an event, it does not track state: adding buildQuery /
    // canFetch / watchIds would refire it on unrelated re-renders and turn one
    // push into a burst of requests. The values it closes over are read fresh on
    // every render anyway. eslint's exhaustive-deps warning here is expected.
  }, [lastEvent]);

  const rule = evalColorRules(value, stat.colorRules);
  // Nothing to say yet, or a rule says stay quiet.
  if (value == null || rule?.hide) return null;

  const label = (badge?.label ?? '').trim();
  const icon  = badge?.icon || null;
  // An entry with neither icon nor label renders a bare number -- the value is
  // then its own label, which is why AggPill tolerates an empty one.

  // T1244: the pill itself now lives in components/AggPill. A table group header
  // draws the same thing from a number it computed locally instead of fetching
  // one, and a single component is the only way the two stay identical -- a copy
  // would drift on formatting within a month. Everything ABOVE this line (source
  // resolution, batched fetch, SSE refresh, the rule verdict) is what makes a
  // BADGE a badge and is deliberately not shared.
  const text = fmtStatNum(value, stat.decimals ?? 0, stat.separator ?? 'space_comma');
  const pre  = stat.prefix ?? '';
  const suf  = stat.suffix ?? '';
  const reading = label ? `${label}: ${pre}${text}${suf}` : `${pre}${text}${suf}`;

  // T1047 S4a: a badge answers "is there a problem here"; the obvious next
  // question is "show me". Clicking one on a COLLAPSED section opens it, which
  // turns two actions into one -- the reader never has to find the chevron.
  // Only while collapsed. On an open section the pill is static: making it
  // collapse would mean the same control does opposite things depending on
  // state, and clicking a number is a request to see MORE, never less.
  const expandable = isCollapsed && !!onExpand;
  return (
    <AggPill
      icon={icon}
      label={label}
      value={<>{pre}{text}{suf}</>}
      rule={rule}
      title={expandable ? `${reading} \u2014 expand section` : (label ? reading : undefined)}
      onClick={expandable ? (e => { e.stopPropagation(); onExpand(); }) : null}
    />
  );
}

export default function SectionBadges({ badges = [], pageId = null, sectionId = null,
                                        tableId = null, rowId = null,
                                        isCollapsed = false, onExpand = null }) {
  const list = Array.isArray(badges) ? badges.slice(0, MAX_SECTION_BADGES) : [];
  if (!list.length) return null;
  return (
    <span className="flex items-center gap-1.5 shrink-0" onMouseDown={e => e.stopPropagation()}>
      {list.map((b, i) => (
        <SectionBadge
          key={b?.id ?? i}
          badge={b}
          pageId={pageId}
          sectionId={sectionId}
          hostTable={tableId}
          hostRow={rowId}
          isCollapsed={isCollapsed}
          onExpand={onExpand}
        />
      ))}
    </span>
  );
}
