// SPDX-License-Identifier: AGPL-3.0-or-later
import { Check } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import useEscapeKey from '../../hooks/useEscapeKey';

const BASE = ['empty', 'filled', 'pct_empty', 'pct_filled'];
const UD   = ['unique', 'distribution'];
const NUM  = ['min', 'max', 'sum', 'avg', 'median', 'stddev', 'variance'];

// uidt -> ordered aggregation types offered (besides 'none').
// Baserow already encodes formula/rollup result type into uidt
// (FormulaNumber / FormulaBoolean / FormulaDate), so this honors "by result type".
export function aggsForUidt(uidt) {
  switch (uidt) {
    case 'Number': case 'Decimal': case 'Currency': case 'Percent':
    case 'Rating': case 'Count': case 'AutoNumber': case 'FormulaNumber':
      return [...BASE, ...UD, ...NUM];
    case 'Duration':
      return [...BASE, ...UD, 'min', 'max', 'sum'];
    case 'Date': case 'DateTime': case 'CreatedTime': case 'LastModifiedTime': case 'FormulaDate':
      return [...BASE, ...UD, 'earliest', 'latest'];
    case 'Checkbox': case 'FormulaBoolean':
      return ['checked', 'unchecked', 'pct_checked', 'pct_unchecked', 'distribution'];
    case 'SingleLineText': case 'LongText': case 'Email': case 'URL':
    case 'PhoneNumber': case 'Time': case 'SingleSelect':
    case 'CreatedBy': case 'LastModifiedBy': case 'Formula':
      return [...BASE, ...UD];
    case 'MultiSelect': case 'Links': case 'LinkToAnotherRecord':
      return [...BASE];
    case 'Attachment':
      return [...BASE, 'total_size'];
    case 'Password':
      return [...BASE];
    // Lookup, UUID, MultipleCollaborators -> none only
    default:
      return [];
  }
}

export function aggregationsAvailable(uidt) {
  return aggsForUidt(uidt).length > 0;
}

// T1244: exported -- the group-header chip editor offers the same aggregations
// and must name them with the same words. A second dictionary is how "Average"
// becomes "Avg" in one panel and not the other.
export const AGG_LABELS = {
  none: 'None', empty: 'Empty', filled: 'Filled',
  pct_empty: 'Percent empty', pct_filled: 'Percent filled',
  unique: 'Unique', distribution: 'Distribution',
  min: 'Min', max: 'Max', sum: 'Sum', avg: 'Average',
  median: 'Median', stddev: 'Standard deviation', variance: 'Variance',
  earliest: 'Earliest', latest: 'Latest',
  checked: 'Checked', unchecked: 'Unchecked',
  pct_checked: 'Percent checked', pct_unchecked: 'Percent unchecked',
  total_size: 'Total size',
};

// Escape closes (useEscapeKey); click-outside closes (SmartPortal onClose). Both, per project rule.
export default function AggregationPicker({ anchor, uidt, current = 'none', onSelect, onClose }) {
  useEscapeKey(onClose, true);
  const opts = ['none', ...aggsForUidt(uidt)];

  return (
    <SmartPortal anchor={anchor} onClose={onClose} placement="top-start" zIndex={10000}>
      <div data-dropdown-keep
        style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                 boxShadow: 'var(--shadow-menu)', padding: 4, minWidth: 190,
                 maxHeight: 320, overflowY: 'auto' }}>
        {opts.map(op => (
          <button key={op}
            onClick={() => { onSelect?.(op); onClose?.(); }}
            className="text-xs hover:bg-surface-2"
            style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                     textAlign: 'left', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '6px 10px',
                     border: 'none', background: current === op ? 'var(--accent-bg)' : 'transparent',
                     color: 'var(--fg-2)', cursor: 'pointer' }}>
            <span>{AGG_LABELS[op] || op}</span>
            {current === op && <Check size={14} color="var(--accent)" />}
          </button>
        ))}
      </div>
    </SmartPortal>
  );
}
