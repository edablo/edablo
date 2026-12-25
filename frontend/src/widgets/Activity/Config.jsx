// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Activity/Config.jsx — T1537: what the activity stream watches.
//
// The tables are a MULTI select on purpose: the question this widget answers is
// "what happened in this project", and a project is several tables. Everything
// else here is a narrowing of that one list.
import { useEffect, useState, useMemo } from 'react';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup } from '../../components/widgetConfig/PanelPrimitives';
import { getBrTables } from '../../api/baserow';
import { WINDOWS } from './activityModel';

const inp = 'h-7 rounded-lg border border-line bg-surface px-2 text-xs text-fg focus:border-accent focus:outline-none';

// T1777: "Opening a record" answers what a CLICK does, so it belongs in
// Interactions -- the Data chapter above it defines which tables the stream
// watches and how far back, which is genuinely its source. Exported whole,
// because the comment inside is load-bearing: with several tables watched, a row
// from a second table has no layout and is deliberately not clickable.
export function ActivityOpenRecordCfg() {
  return (
    <SetupGroup label="Opening a record">
      {/* T2385 (the maintainer 2026-12-15): no layout is picked here any more. A click opens the record in
          the layout assigned to the row's OWN table (Record layouts > the table's row-click layout),
          like Raw Data and the notifications do. A table with none assigned is not clickable. */}
      <p className="text-xs text-fg-muted">A click opens the record in the layout assigned to its table. Choose it under Record layouts, for each table.</p>
    </SetupGroup>
  );
}

// T2121: the panel mounts every RICH chapter as <Rich c={draft} ch={applyChange}/>
// (WidgetConfigPanel); this one took {config, onChange} since T1537, so it read an
// empty config and had nothing to write through. Same props as every other chapter.
export default function ActivityConfig({ c: config = {}, ch }) {
  const [tables, setTables] = useState(null);   // null = not loaded / read failed (T935 shape)
  const ids = useMemo(() => (config.tableIds || []).map(String), [config.tableIds]);

  useEffect(() => {
    let alive = true;
    getBrTables()
      .then(r => { if (alive) setTables(Array.isArray(r?.tables) ? r.tables : null); })
      .catch(() => { if (alive) setTables(null); });
    return () => { alive = false; };
  }, []);

  const toggle = (tid) => {
    const s = new Set(ids);
    s.has(String(tid)) ? s.delete(String(tid)) : s.add(String(tid));
    ch({ tableIds: [...s].map(Number) });
  };

  return (
    <div className="space-y-3">
      <SetupGroup label="Tables to watch" help="activity.tableIds">
        {tables === null && <div className="text-2xs text-fg-faint">Could not read the table list.</div>}
        {tables !== null && tables.length === 0 && <div className="text-2xs text-fg-faint">No tables yet.</div>}
        {(tables || []).map(t => (
          <label key={t.id} className="flex items-center gap-2 text-xs text-fg cursor-pointer">
            <input type="checkbox" className="w-4 h-4 accent-accent"
                   checked={ids.includes(String(t.id))} onChange={() => toggle(t.id)} />
            <span className="truncate">{t.title}</span>
            <span className="text-2xs text-fg-faint truncate">{t.base_label}</span>
          </label>
        ))}
      </SetupGroup>

      <SetupGroup label="How far back" help="activity.window">
        <Select density="inline" className="w-full" value={config.window ?? '7d'}
                onChange={v => ch({ window: v })} options={WINDOWS} />
      </SetupGroup>

      <SetupGroup label="How many entries">
        <input type="number" min={1} max={200} className={inp + ' w-24'}
               value={config.limit ?? 50}
               onChange={e => ch({ limit: Math.max(1, Math.min(200, Number(e.target.value) || 50)) })} />
      </SetupGroup>

      <SetupGroup label="What counts as activity">
        {/* Default ON, and the number is the reason: measured on the live log,
            creations and deletions are 79% of it. Off, this widget answers
            "what happened" with a sixth of what happened. */}
        <label className="flex items-center gap-2 text-xs text-fg cursor-pointer">
          <input type="checkbox" className="w-4 h-4 accent-accent"
                 checked={config.showRowEvents !== false}
                 onChange={e => ch({ showRowEvents: e.target.checked })} />
          <span>Show records created, deleted and restored — not only field changes</span>
        </label>
      </SetupGroup>

      <SetupGroup label="Only this person (optional)">
        <input className={inp + ' w-full'} placeholder="full name or sign-in e-mail"
               value={config.actor ?? ''}
               onChange={e => ch({ actor: e.target.value.trim() })} />
      </SetupGroup>

    </div>
  );
}
