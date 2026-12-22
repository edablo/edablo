// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/TabsConfig.jsx
// AUD-13 split: extracted 1:1 from RecordLayoutDesigner.jsx -- config list for the
// tabs record-widget (add/patch/remove tabs, each rendered as a TabConfigCard).
import { Plus } from 'lucide-react';
import TabConfigCard from './TabConfigCard';

const newTabId = () => 't_' + Math.random().toString(16).slice(2, 8);

function TabsConfig({ config, schemaMap, linkFieldOpts, onPatch }) {
  const tabs = Array.isArray(config?.tabs) ? config.tabs : [];
  const setTabs = (next) => onPatch({ tabs: next });
  const addTab = () => setTabs([...tabs, { tabId: newTabId(), fieldId: '', label: '', display: 'list', visibleFields: [], attachment: null }]);
  const patchTab = (i, partial) => setTabs(tabs.map((t, idx) => (idx === i ? { ...t, ...partial } : t)));
  const removeTab = (i) => setTabs(tabs.filter((_, idx) => idx !== i));
  return (
    <div className="space-y-2">
      {tabs.length === 0 && <p className="text-2xs text-fg-faint italic px-0.5">No tabs yet. Add one below.</p>}
      {tabs.map((t, i) => (
        <TabConfigCard key={t.tabId || i} index={i} tab={t} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts}
          onPatch={(pp) => patchTab(i, pp)} onRemove={() => removeTab(i)} />
      ))}
      <button type="button" onClick={addTab}
        className="w-full flex items-center justify-center gap-1.5 px-2 py-1.5 text-xs rounded-lg border border-dashed border-line text-fg-muted hover:border-accent/60 hover:text-fg">
        <Plus size={14} /> Add tab
      </button>
    </div>
  );
}

export default TabsConfig;
