// SPDX-License-Identifier: AGPL-3.0-or-later
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Sigma, Loader2 } from 'lucide-react';
import { fmtDuration, fmtNumber, fmtBytes, renderNumberAffix } from './columnHelpers';
import AggregationPicker, { aggregationsAvailable } from './AggregationPicker';
import SmartPortal from '../SmartPortal';
import { AGG_IN_UNIT } from '../../utils/groupAggregate';
import { MenuSurface } from '../MenuPrimitives';   // T1493: the floating box, from the one source (T963/T958)

const SHORT = {
  empty: 'Empty', filled: 'Filled', pct_empty: 'Empty', pct_filled: 'Filled',
  unique: 'Unique', min: 'Min', max: 'Max', sum: 'Sum', avg: 'Avg',
  median: 'Median', stddev: 'Std', variance: 'Var',
  earliest: 'Earliest', latest: 'Latest',
  checked: 'Checked', unchecked: 'Unchecked',
  pct_checked: 'Checked', pct_unchecked: 'Unchecked',
};
const PCT = new Set(['pct_empty', 'pct_filled', 'pct_checked', 'pct_unchecked']);
const NUMERIC = new Set(['min', 'max', 'sum', 'avg', 'median', 'stddev', 'variance', 'total_size']);
// Aggregations that stay in the column's own unit -> inherit its number format
// (decimals/separator/prefix/suffix). Counts (filled/empty/unique) and the
// percentage aggs are NOT money, so they keep the plain rendering. T1244 moved
// the set to utils/groupAggregate: the group-header chip has to answer "does
// this inherit the column's format" exactly as the footer does, and a second
// copy is how one of them ends up printing a bare 2287434.
const IN_UNIT = AGG_IN_UNIT;

function fmtValue(res, uidt, fmt) {
  if (!res) return '';
  const type = res.type, value = res.value;
  if (type === 'distribution') {
    const uc = res.uniqueCount != null ? res.uniqueCount : Object.keys(value || {}).length;
    return uc + ' unique';
  }
  if (value == null) return '-';
  if (PCT.has(type)) return SHORT[type] + ': ' + value + '%';
  if (type === 'earliest' || type === 'latest') return SHORT[type] + ': ' + String(value).slice(0, 10);
  if (type === 'total_size') return 'Size: ' + fmtBytes(value);
  let v = value;
  if (uidt === 'Duration' && (type === 'sum' || type === 'min' || type === 'max')) {
    v = fmtDuration(value);
  } else if (typeof v === 'number') {
    if (fmt && IN_UNIT.has(type)) {
      // Mirror the column body exactly: number via fmtNumber, then prefix/suffix
      // rendered smaller + faint via the shared renderNumberAffix (same as cells).
      return <>{SHORT[type]}: {renderNumberAffix(fmtNumber(v, fmt.decimals, fmt.separator), fmt.prefix, fmt.suffix)}</>;
    }
    v = v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  return SHORT[type] + ': ' + v;
}

/**
 * TableFooter - Baserow-style "Summarize" footer. Renders a <tfoot> row aligned with
 * the grid columns (mirrors leading checkbox cell + colHidden filter + column widths).
 * Row count on the far-left; per-column clickable aggregation. Keyed by fieldId (column.id).
 */
export default function TableFooter({
  headers, colHidden = {}, hasLeadingCb = false, leadW = 36, allowFillHandle = false, gridLinesV = true,   // T1945: leadW
  uidtById = {}, numFmtById = {}, aggSelections = {}, setAggSelection, aggResults = {},
  aggLoading = false, aggError = false, onRetryAgg = null, rowCount = null, showSummarize = true,   // T2162: aggError + retry
  loadedCount = null, windowTotal = null,   // T108: windowed-load progress (loaded < total => spinner)
  colWindow = null,   // T109-S2: shared horizontal-virtualization window (null = full render)
  frozenColsMap = null,   // T711: {colId: leftPx} -- footer cells pin with the header/body cells above them
}) {
  const { t } = useTranslation('table');
  const [pickerCol, setPickerCol] = useState(null);
  const [distCol, setDistCol] = useState(null);
  const anchorsRef = useRef({});
  const cells = (headers || []).filter(h => !colHidden[h.column.id]);
  const setAnchor = (colId) => (el) => { if (el) anchorsRef.current[colId] = el; };

  const cellBoxBase = {
    background: 'var(--canvas)', borderTop: '1px solid var(--line)', verticalAlign: 'middle',
    color: 'var(--fg-muted)', height: 34, padding: '0 10px',
    overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis',
    opacity: aggLoading ? 0.5 : 1, transition: 'opacity 0.15s',
  };

  return (
    <>
      <tfoot style={{ position: 'sticky', bottom: 0, zIndex: 10 }}>
        <tr style={{ height: 34 }}>
          {hasLeadingCb && (
            <td style={{ width: leadW, padding: 0, background: 'var(--canvas)', borderTop: '1px solid var(--line)',
                         borderRight: allowFillHandle ? '1px solid var(--line)' : (gridLinesV ? '1px solid var(--surface-2)' : undefined),
                         ...(frozenColsMap ? { position: 'sticky', left: 0, zIndex: 6 } : {}) }} />
          )}
          {(() => {
            let _seq;
            if (colWindow) {
              // T109-S2: windowed footer — mirror header/body so aggregation cells align
              // under the same columns (table-layout:fixed). Row count sits on the first
              // frozen cell (Raw Data always has one) else the first virtual cell.
              const _fro = cells.filter(h => colWindow.frozenIds.has(h.column.id));
              const _rest = cells.filter(h => !colWindow.frozenIds.has(h.column.id));
              const _firstId = (_fro[0] || _rest[colWindow.items[0]?.index])?.column.id;
              _seq = [
                ..._fro.map(h => ({ h })),
                { pad: colWindow.padLeft, key: '_fpadL' },
                ...colWindow.items.map(vi => ({ h: _rest[vi.index] })),
                { pad: colWindow.padRight, key: '_fpadR' },
              ].map(d => (d.h ? { ...d, isFirst: d.h.column.id === _firstId } : d));
            } else {
              _seq = cells.map((h, idx) => ({ h, isFirst: idx === 0 }));
            }
            return _seq.map((d) => {
            if (d.pad != null) return d.pad > 0 ? <td key={d.key} aria-hidden="true" style={{ width: d.pad, padding: 0, background: 'var(--canvas)', borderTop: '1px solid var(--line)' }} /> : null;
            const h = d.h; if (!h) return null;
            const colId = h.column.id;
            const uidt = uidtById[colId] || '';
            const sel = aggSelections[colId] || 'none';
            const res = aggResults[colId];
            const available = aggregationsAvailable(uidt);
            const isFirst = d.isFirst;
            const rightAlign = NUMERIC.has(sel) || PCT.has(sel);
            const hasResult = sel !== 'none' && res;
            const isDist = hasResult && res.type === 'distribution';
            return (
              <td key={colId} className="text-xs" style={{ ...cellBoxBase, width: h.getSize(), minWidth: 0,
                         borderRight: allowFillHandle ? '1px solid var(--line)' : (gridLinesV ? '1px solid var(--surface-2)' : undefined),
                         ...(frozenColsMap && frozenColsMap[colId] != null ? { position: 'sticky', left: frozenColsMap[colId], zIndex: 5 } : {}) }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%',
                              justifyContent: isFirst ? 'space-between' : (rightAlign ? 'flex-end' : 'flex-start') }}>
                  {isFirst && (
                    (windowTotal != null && loadedCount != null && loadedCount < windowTotal) ? (
                      <span title="Loading remaining rows…"
                        style={{ color: 'var(--fg-faint)', fontWeight: 500, flexShrink: 0,
                                 display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <Loader2 size={12} className="animate-spin" />
                        {loadedCount.toLocaleString()} / {windowTotal.toLocaleString()}
                      </span>
                    ) : aggError ? (
                      <span data-agg-error="1" role="alert" className="text-danger"
                        style={{ fontWeight: 500, flexShrink: 0, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        {t('footer.aggError')}
                        {onRetryAgg && <button type="button" onClick={onRetryAgg} className="underline hover:no-underline">{t('footer.aggRetry')}</button>}
                      </span>
                    ) : (
                      <span style={{ color: 'var(--fg-faint)', fontWeight: 500, flexShrink: 0 }}>
                        {rowCount != null ? t('footer.rowCount', { count: rowCount }) : ''}
                      </span>
                    )
                  )}
                  {showSummarize && available ? (
                    hasResult ? (
                      <button ref={setAnchor(colId)}
                        onClick={() => setPickerCol(colId)}
                        onMouseEnter={isDist ? () => setDistCol(colId) : undefined}
                        onMouseLeave={isDist ? () => setDistCol(p => (p === colId ? null : p)) : undefined}
                        title={t('footer.changeSummary')}
                        className="text-xs" style={{ border: 'none', background: 'transparent', cursor: 'pointer',
                                 color: 'var(--fg-muted)', padding: 0, maxWidth: '100%',
                                 overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {fmtValue(res, uidt, numFmtById[colId])}
                      </button>
                    ) : (
                      // T1937: an icon, not "+ Summarize" under every column. The maintainer
                      // read the repeated label as noise but wanted the affordance kept
                      // visible -- a hover-only control would leave a client not
                      // knowing the footer is clickable at all. The label survives as
                      // title + aria-label.
                      <button ref={setAnchor(colId)}
                        onClick={() => setPickerCol(colId)}
                        title={t('footer.summarize')} aria-label={t('footer.summarize')}
                        className="inline-flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2 transition-colors">
                        <Sigma size={14} />
                      </button>
                    )
                  ) : <span />}
                </div>
              </td>
            );
            });
          })()}
        </tr>
      </tfoot>

      {pickerCol && anchorsRef.current[pickerCol] && (
        <AggregationPicker
          anchor={{ current: anchorsRef.current[pickerCol] }}
          uidt={uidtById[pickerCol] || ''}
          current={aggSelections[pickerCol] || 'none'}
          onSelect={(t) => setAggSelection && setAggSelection(pickerCol, t)}
          onClose={() => setPickerCol(null)}
        />
      )}

      {distCol && aggResults[distCol] && aggResults[distCol].type === 'distribution' && anchorsRef.current[distCol] && (
        <SmartPortal anchor={{ current: anchorsRef.current[distCol] }} onClose={() => setDistCol(null)} placement="top-start" zIndex={9998}>
          {/* T1493: MenuSurface for the BOX only. The rows below stay plain divs
              on purpose -- they are a read-out (value / count), not actions, and
              MenuItem would give them hover, a pointer and a hit area that promise
              a click that does not exist. What the surface buys is the radius and
              shadow from one place: this box drew `calc(12px * var(--radius-factor))`
              by hand, which is the right number written where no gate can check it. */}
          <MenuSurface data-dropdown-keep
            style={{ padding: '8px 10px', minWidth: 170, maxHeight: 260, overflowY: 'auto' }}>
            {Object.entries(aggResults[distCol].value || {}).map(([k, c]) => (
              <div key={k} className="text-xs" style={{ display: 'flex', justifyContent: 'space-between', gap: 12, color: 'var(--fg-2)', padding: '2px 0' }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 200 }}>{k}</span>
                <span style={{ color: 'var(--fg-faint)', flexShrink: 0 }}>{c}</span>
              </div>
            ))}
          </MenuSurface>
        </SmartPortal>
      )}
    </>
  );
}
