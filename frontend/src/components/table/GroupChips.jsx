// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/GroupChips.jsx
// T1244: the subtotal chips drawn beside a group's name in a grouped table.
//
// Why beside the name and not under the column it summarises: a chip stays
// readable in the two situations the number is worth most -- when the group is
// COLLAPSED (the whole point: collapse everything, read the totals) and when the
// table is scrolled sideways past its numeric columns. A column-aligned subtotal
// disappears in both. The aligned variant is a later mode, not a replacement.
//
// The value is computed HERE, from rows already in memory (see utils/
// groupAggregate for why that is sound and what would break it). No request, no
// poll, no "not known yet" frame -- so a chip never appears, vanishes and
// reappears while the reader is looking at it.
import { useMemo } from 'react';
import AggPill from '../AggPill';
import { useAuth } from '../../context/AuthContext';
import { canSeeByPerms } from '../../utils/roles';
import { fmtNumber, fmtDuration, fmtBytes, renderNumberAffix, numFmtFromSchema } from './columnHelpers';
import { evalColorRules } from '../../widgets/StatTile/statValue';
import { aggregateRows, AGG_IN_UNIT, AGG_PERCENT, AGG_DATE } from '../../utils/groupAggregate';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

// A group header already carries a chevron, the group value and the row count,
// and nests one indent deeper per level. Section badges cap at ten because a
// section header is a full-width band; here three or four is the honest number,
// so the cap sits just above it rather than inviting a wall.
export const MAX_GROUP_CHIPS = 6;

const rawOf = (r) => (r && typeof r === 'object' && 'original' in r ? r.original : r);

/**
 * resolveGroupChips(chips, schemaMap, dataKeyMap) -- bind each configured chip to
 * the live schema ONCE, in the caller, so a header row does not re-resolve per
 * render. A chip whose field is gone resolves to null and is dropped: a stale
 * reference must go quiet, never answer 0.
 */
export function resolveGroupChips(chips, schemaMap = {}, dataKeyMap = {}) {
  const list = Array.isArray(chips) ? chips : [];
  const out = [];
  for (const c of list) {
    if (!c || !c.agg) continue;
    if (c.agg === 'count_records') { out.push({ ...c, dataKey: null, uidt: '', fmt: null }); continue; }
    const schema = schemaMap[c.fieldId];
    if (!c.fieldId || !schema) continue;
    out.push({
      ...c,
      dataKey: dataKeyMap[c.fieldId] ?? c.fieldId,
      uidt: schema.uidt || '',
      fmt: numFmtFromSchema(schema),
    });
    if (out.length >= MAX_GROUP_CHIPS) break;
  }
  return out;
}

/**
 * formatChipValue -- the same rules TableFooter applies to the grand total, so a
 * subtotal and the total under it read as the same kind of thing. The in-unit
 * family (sum/avg/min/max/median/...) inherits the COLUMN's number format, which
 * is what carries the currency: a summed price is still a price. Counts and
 * percentages deliberately do not -- twelve records are not "12 EUR".
 */
export function formatChipValue(value, aggType, uidt, fmt) {
  if (value == null) return null;
  const type = String(aggType || '').toLowerCase();
  if (AGG_DATE.has(type)) return String(value).slice(0, 10);
  if (AGG_PERCENT.has(type)) return value + '%';
  if (type === 'total_size') return fmtBytes(value);
  if (uidt === 'Duration' && (type === 'sum' || type === 'min' || type === 'max' || type === 'avg' || type === 'median')) {
    return fmtDuration(value);
  }
  if (AGG_IN_UNIT.has(type) && fmt) {
    return renderNumberAffix(fmtNumber(value, fmt.decimals, fmt.separator), fmt.prefix, fmt.suffix);
  }
  return typeof value === 'number' ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(value);
}

// Plain-text twin of the above, for the tooltip (which cannot hold JSX).
function readingOf(value, aggType, uidt, fmt) {
  const type = String(aggType || '').toLowerCase();
  if (AGG_IN_UNIT.has(type) && fmt && typeof value === 'number' && uidt !== 'Duration') {
    return (fmt.prefix ? fmt.prefix + ' ' : '') + fmtNumber(value, fmt.decimals, fmt.separator)
         + (fmt.suffix ? ' ' + fmt.suffix : '');
  }
  const v = formatChipValue(value, aggType, uidt, fmt);
  return typeof v === 'string' ? v : String(value);
}

export default function GroupChips({ chips = EMPTY_LIST, rows = EMPTY_LIST }) {
  // T1257: who may SEE a subtotal. Same {visibleTo, ownerOnly} shape and the same
  // predicate every other gate speaks (widget, view, section, action button), so
  // there is no third vocabulary for one idea -- T861 is what happens when a tab
  // invents its own key: the setting saved, echoed back, and gated nothing.
  //
  // The gate lives HERE, in the render, rather than in resolveGroupChips, because
  // both places that draw chips (every group header AND the "N groups" bar) go
  // through this component -- one filter, no way to gate one and forget the other.
  //
  // IT IS A PRESENTATION GATE, NOT A DATA BOUNDARY, and the difference matters:
  // the number is computed in the browser from rows the client ALREADY holds, so
  // hiding the pill takes nothing away from anyone who can read the column -- the
  // footer's Summarize gives them the same total in two clicks. The real boundary
  // is roleAccess on the FIELD: the server drops that column before the row
  // leaves it, so aggregateValues gets nothing and the chip falls silent on its
  // own. A confidential number is protected there, never here.
  const { user } = useAuth();
  const visible = useMemo(() => chips.filter(c => canSeeByPerms(c, user)), [chips, user]);
  const items = useMemo(() => {
    if (!visible.length || !rows) return [];
    const raws = rows.map(rawOf);
    return visible.map(c => {
      const value = aggregateRows(raws, c.dataKey, c.agg);
      // A rule may say "stay quiet" -- the same silence that makes a badge
      // meaningful. A chip with nothing to report draws nothing at all rather
      // than an em dash, or the row fills with placeholders.
      const rule = evalColorRules(value, c.colorRules);
      if (value == null || rule?.hide) return null;
      return {
        id: c.id,
        icon: c.icon || null,
        label: (c.label || '').trim(),
        showLabel: c.showLabel !== false,
        node: formatChipValue(value, c.agg, c.uidt, c.fmt),
        reading: readingOf(value, c.agg, c.uidt, c.fmt),
        rule,
      };
    }).filter(Boolean);
  }, [visible, rows]);

  if (!items.length) return null;
  return (
    <span className="flex flex-wrap md:flex-nowrap items-center gap-1.5 min-w-0 shrink md:shrink-0">
      {items.map((it, i) => (
        <AggPill
          key={it.id ?? i}
          icon={it.icon}
          label={it.label}
          showLabel={it.showLabel}
          value={it.node}
          rule={it.rule}
          // The label survives being hidden: an icon-only chip still says what it
          // is on hover. Hiding the text must not also destroy the meaning --
          // four unexplained icons in a row is where that road ends.
          title={it.label ? `${it.label}: ${it.reading}` : undefined}
        />
      ))}
    </span>
  );
}
