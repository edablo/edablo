// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/SectionUserFiltersCfg.jsx
// T1142: the SECTION's User Filters tab -- the very same UserFiltersTab every
// data widget mounts, plus the one thing a section needs and a widget does not:
// a source table.
//
// D1 (the maintainer, 2026-08-23): ONE table for the WHOLE block, tabs and dropdowns
// together, stored as `header.filterTableId`. A section with filters is in
// practice a dashboard around a single table (a few widgets on it, narrowed by
// contractor, recomputing charts and sums); a strip whose pills each govern a
// different subset is a SUPPORT cost, not an implementation one. The upshot is
// that the shared editor needed no per-row table picker after all -- it is the
// widget flavour unchanged, and the section adds exactly one row above it.
//
// Widgets in the section that read ANOTHER table are simply not filtered. The
// note under the picker says that out loud: without it a designer reads the
// silence as "the filter is broken".
//
// Changing the table CLEARS the entries, because every fieldId on them belongs
// to the table being left. That is stated and confirmed rather than done
// quietly -- silent orphaning is the failure mode this ticket set out to remove,
// not to add. The two-step lives here, in the section's own component, so
// UserFiltersTab carries no section vocabulary at all.

import { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import UserFiltersTab from './UserFiltersTab';
import SectionAlsoTablesCfg from './SectionAlsoTablesCfg';   // T2168: link dropdowns reaching other tables
import { F, FS, useTables, SetupGroup } from './PanelPrimitives';
import { HelpTip } from '../../help/HelpText';   // T1112: shared help registry

const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);

export default function SectionUserFiltersCfg({ c, ch, sectionId = null }) {
  const tables = useTables();
  const src = c.filterTableId ?? '';
  const [pending, setPending] = useState(null);   // table id awaiting confirmation

  const tabs  = c.userTabs      ?? [];
  const drops = c.userDropdowns ?? [];
  const configured = tabs.length + drops.length;

  const write = (next) => {
    const tid = next === '' ? null : next;
    // allTab / defaultTabId describe tabs that no longer exist, so they go with
    // them -- a stored default pointing at a deleted tab is exactly the dangling
    // reference useActiveUserTab has to defend against on every mount.
    ch(configured > 0
      ? { filterTableId: tid, userTabs: [], userDropdowns: [], defaultTabId: undefined, allTab: undefined }
      : { filterTableId: tid });
    setPending(null);
  };

  const pick = (v) => {
    if (String(v ?? '') === String(src ?? '')) return;
    if (configured > 0) { setPending(v); return; }
    write(v);
  };

  return (
    <div className="space-y-4">
      <SetupGroup label={<>Filter source<HelpTip id="filters.sectionSource" /></>}>
        <F label="Table">
          <FS value={String(src ?? '')} onChange={pick} options={tables} />
        </F>
        <p className="text-2xs text-fg-faint leading-snug">
          Tabs and dropdowns here filter every widget in this section that reads this table.
          Widgets on a different table are left alone — except by a dropdown on a link field,
          which also reaches the tables listed below.
        </p>
        {pending !== null && (
          <div className="rounded-lg border border-line bg-surface-2 px-2 py-2 space-y-2">
            <p className="flex items-start gap-1.5 text-xs text-fg-2">
              <AlertTriangle size={14} className="shrink-0 text-fg-faint" style={{ marginTop: 1 }} />
              <span>
                Switching the table clears {plural(tabs.length, 'tab', 'tabs')} and{' '}
                {plural(drops.length, 'dropdown', 'dropdowns')} configured here — their fields
                belong to the table you are leaving.
              </span>
            </p>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => write(pending)}
                className="h-7 px-2 text-xs font-medium rounded-lg bg-red-500 text-white hover:bg-red-600 transition-colors">
                Switch and clear
              </button>
              <button type="button" onClick={() => setPending(null)}
                className="text-xs text-fg-muted hover:text-fg-2 transition-colors">
                Cancel
              </button>
            </div>
          </div>
        )}
      </SetupGroup>
      {src ? (
        // widgetId = the SECTION id. The backend resolves a section-header
        // dropdown by that id since T1144, so the default-value picker below a
        // link_row dropdown reads its options through the SAME server path the
        // end user will hit (T871).
        <UserFiltersTab c={c} ch={ch} tableId={c.filterTableId} fieldsTableId={c.filterTableId}
          viewType="table" widgetId={sectionId} />
      ) : (
        <p className="text-xs text-fg-faint italic py-1">
          Pick a source table above to configure filter tabs and dropdowns.
        </p>
      )}
      <SectionAlsoTablesCfg c={c} ch={ch} tables={tables} />
    </div>
  );
}
