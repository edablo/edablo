// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/integrityRefs.js -- T68 S3b
// Single source of truth for the config-integrity references a StatTile holds,
// shared by the widget pill (index.jsx) and the editors (Config.jsx for summary
// mode, MultiAggConfig.jsx for multi-source mode) so the "what does a StatTile
// reference" logic lives in exactly one place.
//
// A StatTile references data fields in two shapes:
//   summary mode -> c.field on c.tableId, aggregated by c.aggregation
//   multi   mode -> c.multiAgg.sources[k].field on its own .tableId, fn .fn,
//                   plus an optional nested filter tree .filters
// Each reference is field-ID keyed (field_XXXX); the synthetic / empty pickers
// are skipped. The aggregation (summary) or fn (multi) decides whether the field
// must stay numeric / date -- a chosen summary that no longer matches the live
// field type is a C2 type_incompatible, surfaced via `requires`.

// Summary aggregations that only make sense on a numeric / date field. The
// "common" aggregations (count/percent empty/filled/unique) work on any type
// and therefore carry no type requirement.
const NUMERIC_ONLY_AGGS = new Set(['sum', 'avg', 'median', 'min', 'max', 'range', 'std_dev']);
const DATE_ONLY_AGGS = new Set(['earliest_date', 'latest_date', 'date_range_days', 'date_range_months']);

export function aggRequires(aggregation) {
  if (NUMERIC_ONLY_AGGS.has(aggregation)) return 'numeric';
  if (DATE_ONLY_AGGS.has(aggregation)) return 'date';
  return null;
}

/**
 * T2546: the summary type after a field is picked. Before the first field the value is
 * only the placeholder `count_empty` (it is what says "Summary" with nothing to sum), so
 * the field takes the first type of its own list; a type chosen on purpose is kept.
 */
export function aggregationForField(prevField, prevAgg, options) {
  const placeholder = !prevField && prevAgg === 'count_empty';
  if (!placeholder && options.some(o => o.value === prevAgg)) return prevAgg;
  return options[0]?.value;
}

// Multi-source fns: sum/avg/min/max need a numeric field; count works on any.
export function fnRequires(fn) {
  return fn === 'count' ? null : 'numeric';
}

const _isFieldId = (v) => typeof v === 'string' && v.startsWith('field_');

// Build per-table {tableId, refs, trees} groups for useConfigIntegrity.
// withFilters=false (editors) omits the nested filter trees -- in multi-source
// mode each source's FilterControl self-validates its own conditions (S2), so
// the editor only needs the field tombstone; the widget pill (withFilters=true)
// folds the filters in so a dead condition still lights the canvas marker.
export function statTileGroups(c, { withFilters = true } = {}) {
  if (!c) return [];

  if (c.multiAgg) {
    const srcs = c.multiAgg.sources || {};
    return Object.entries(srcs)
      .filter(([, s]) => s && s.tableId)
      .map(([k, s]) => {
        const refs = [];
        if (_isFieldId(s.field)) {
          refs.push({
            source: 'agg:' + k,
            refId: 'agg:' + k + ':' + s.field,
            field: s.field,
            role: 'aggregate',
            requires: fnRequires(s.fn),
            lastKnownLabel: s._fieldLabel || null,
          });
        }
        const trees = (withFilters && s.filters && Array.isArray(s.filters.conditions) && s.filters.conditions.length)
          ? [{ source: 'agg-filter:' + k, tree: s.filters }]
          : [];
        return { tableId: s.tableId, refs, trees };
      })
      .filter((g) => g.refs.length || g.trees.length);
  }

  // summary mode (count mode has no field -> no reference)
  if (c.tableId && _isFieldId(c.field)) {
    return [{
      tableId: c.tableId,
      refs: [{
        source: 'summary',
        refId: 'summary:' + c.field,
        field: c.field,
        role: 'aggregate',
        requires: aggRequires(c.aggregation),
        lastKnownLabel: c._fieldLabel || null,
      }],
      trees: [],
    }];
  }

  return [];
}
