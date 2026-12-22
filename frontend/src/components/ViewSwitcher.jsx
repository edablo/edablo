// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ViewSwitcher.jsx
// Multi-view (slice 3c): reusable view switcher placed in a data widget's
// toolbar (table toolbar today; kanban / calendar / etc. place it analogously
// later). An icon button + dropdown listing each available view as a
// lucide-icon-per-type + label, styled like the other toolbar dropdowns.
// Escape + click-outside via SmartPortal + useEscapeKey (same pattern as the
// Sort / Filter / RowHeight dropdowns in this toolbar). Rendered only when the
// admin allows switching and there is more than one view. See
// DESIGN_multi_view.md SS2.

import { useState, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Table2 } from 'lucide-react';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { MenuSurface, MenuItem } from './MenuPrimitives';

// T1467: the icon comes from the view-type REGISTRY, which is the only place that
// knows what view types exist. This file used to keep its own map of nine, frozen
// on 2026-08-10; the registry has thirteen. The six added since (timeline, tree,
// scheduler, matrix, route, pivot) all fell through to Table2, so the switcher told
// the user "you are in a table" while they were looking at a scheduler -- and the
// button in the toolbar carried that same wrong icon.
//
// Two entries the old map had are NOT missing from the registry, they are gone on
// purpose: 'chart' stopped being a view type in T80 S2 and 'miniatures' collapsed
// into 'list' in T87. The switcher only ever lists availableViews, which come from
// the registry, so those two were unreachable -- dropping them changes nothing.
//
// Table2 stays as the fallback for a type the registry does not know, which is the
// honest answer to "no idea", not a default anybody should hit.
import { PLANNED_VIEW_TYPES } from '../widgets/viewTypes';

function VIcon({ type, size = 14 }) {
  const I = PLANNED_VIEW_TYPES.find(v => v.type === type)?.Icon || Table2;
  return <I size={size} />;
}

export default function ViewSwitcher({ currentView, availableViews = [], switchView }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const { t } = useTranslation('common');
  useEscapeKey(() => setOpen(false), open);
  if (!availableViews || availableViews.length < 2) return null;
  const cur = currentView || availableViews[0];
  return (
    <div className='relative' ref={btnRef}>
      {/* T1457: data-tap, because this switcher is the widget's main navigation and
          it does not always sit inside a [data-toolbar] -- Matrix renders it in a
          plain header. One attribute here covers Matrix, Tree and RecordDetailView. */}
      <button data-tap onClick={() => setOpen(p => !p)} title={t('viewSwitcher.switch')}
        className={'flex items-center gap-1 p-1.5 rounded-lg transition-colors ' + (open ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        <VIcon type={cur && cur.type} />
        <ChevronDown size={12} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} onClose={() => setOpen(false)}>
          <MenuSurface style={{ minWidth: 168 }}>
            {availableViews.map(v => (
              <MenuItem key={v.viewId}
                onClick={() => { if (switchView) switchView(v.viewId); setOpen(false); }}
                iconNode={<VIcon type={v.type} />}
                active={(cur && cur.viewId) === v.viewId}>
                {v.name || t('viewSwitcher.untitled')}
              </MenuItem>
            ))}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
