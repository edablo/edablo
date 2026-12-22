// SPDX-License-Identifier: AGPL-3.0-or-later
// components/globalSearch/RecordResults.jsx
// T1535 S1 -- the RECORD hits of the Ctrl+K palette, moved out of GlobalSearch
// CHARACTER FOR CHARACTER (only the props changed: `results`, `totalHits`,
// `onPick`, `t`). Nothing about how a record hit looks or behaves changed here.
//
// WHY IT MOVED. The palette gains groups above these hits (pages, recent, and
// later actions), and the GlobalSearch function stood at exactly its size cap --
// 315 of 315, measured. So the choice was not "extract or inline": it was
// "extract, or do not build the feature". This is a real seam either way: a
// record hit is one KIND of palette row, and the other kinds now live beside it
// rather than inside the component that owns the input and the fetch.
import { Search } from 'lucide-react';

// The one icon this file needs. Declared ABOVE its use: a name read above its
// own const is only safe when the read happens later, and the next reader
// cannot tell that at a glance (check_use_before_define).
const SearchIcon = () => <Search size={12} className="text-fg-muted flex-shrink-0" />;

export default function RecordResults({ results, totalHits, onPick, t }) {
  // T38-S7: results may span several bases — show the base tag on group headers
  // only when they actually differ (single-base tenants render exactly as before).
  const multiBase = new Set(results.map(r => r.base_id)).size > 1;
  return (
    <>
      {results.map(tbl => (
        <div key={tbl.table_id}>
          <div className="px-3 pt-2.5 pb-1 text-xs font-semibold text-fg-muted uppercase tracking-wide bg-canvas border-b border-line">
            {tbl.table_name}
            {multiBase && tbl.base_label && (
              <span className="ml-1.5 normal-case font-normal opacity-70">· {tbl.base_label}</span>
            )}
          </div>
          {tbl.rows.map(row => (
            <button
              key={row.id}
              onClick={() => onPick(tbl, row)}
              className="w-full text-left px-3 py-2 text-sm text-fg hover:bg-accent-bg hover:text-accent-strong transition-colors flex items-center gap-2"
            >
              <SearchIcon />
              <span className="truncate">{row.label || `#${row.id}`}</span>
            </button>
          ))}
        </div>
      ))}
      <div className="px-3 py-2 text-xs text-fg-muted border-t border-line bg-canvas">
        {t('globalSearch.resultCount', { count: totalHits })}
        <span className="mx-1">·</span>
        {t('globalSearch.maxPerTable')}
      </div>
    </>
  );
}

