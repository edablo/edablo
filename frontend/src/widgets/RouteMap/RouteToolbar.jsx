// SPDX-License-Identifier: AGPL-3.0-or-later
// The route map's toolbar: the mode switch (Fast / Short / Manual), "Optimize
// list" in Manual, stop count, saved-run stamp, totals and the view switcher. Pure
// rendering -- every value and handler comes from RouteMapWidget / useRoutePlan.
// T2027 (the maintainer 2026-10-24): three modes replaced the one "Optimize route" button,
// which overwrote a hand-made order every time it was pressed.
import { useRef, useState } from 'react';
import { AlertTriangle, ChevronDown, Loader2, ListOrdered } from 'lucide-react';
import ViewSwitcher from '../../components/ViewSwitcher';
import SmartPortal from '../../components/SmartPortal';
import { MenuSurface, MenuItem } from '../../components/MenuPrimitives';
import { btnCls } from '../../components/fieldDensity';
import { ROUTE_MODES } from './useRoutePlan';

const MODE_KEY = { fast: 'modeFast', short: 'modeShort', manual: 'modeManual' };

// T2027 fix (the maintainer 2026-10-24, wingtip): an absolutely positioned menu opened
// UNDER the map -- Leaflet's panes sit at z-index 400-1000 in the same stacking
// context, so a z-20 list lost to the tiles. Portalled like every other menu
// (SmartPortal + MenuSurface, the Tree's row-height picker): it floats above the
// map and gets outside-click and Escape from the portal.
function OptimizeListButton({ t, onPick, disabled }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const pick = (m) => { setOpen(false); onPick(m); };
  return (
    <div ref={btnRef}>
      {/* data-tap: this component renders inside RouteToolbar's [data-toolbar] bar, but
          the tap-target gate reads one component at a time and cannot see that ancestor (T711). */}
      <button type="button" data-tap disabled={disabled} onClick={() => setOpen(o => !o)} aria-expanded={open}
        title={t('routeMap.optimizeListTitle')} className={btnCls('inline', 'disabled:opacity-50')}>
        <ListOrdered size={14} /> {t('routeMap.optimizeList')} <ChevronDown size={12} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <MenuSurface>
            {['fast', 'short'].map(m => (
              <MenuItem key={m} onClick={() => pick(m)}>
                {t(m === 'fast' ? 'routeMap.optimizeByTime' : 'routeMap.optimizeByDistance')}
              </MenuItem>
            ))}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}

export default function RouteToolbar({
  t, maxStops, mode, onMode, onOptimizeList, fieldMode, canPlan, setupIssue, tooMany, routing, result,
  loading, stopCount, missingCount, noAddressCount = 0, savedPlan, sameAsSaved, narrow, engineNote, totalsText, viewNav,
  pointsOnly = false,   // T2126: pins only -- no mode switch, no optimize, no totals
}) {
  const blocked = setupIssue ?? (tooMany ? t('routeMap.tooManyTitle', { max: maxStops }) : null);
  // T1459: `flex-wrap` because at 390 px this bar did not fit and did not wrap --
  // a button broke across two lines and the total distance/time was clipped,
  // which is the one number a driver came for.
  return (
    <div data-toolbar className="flex flex-wrap items-center gap-2 px-2 py-1.5 border-b border-line shrink-0 text-xs">
      {!pointsOnly && <div role="group" aria-label={t('routeMap.modeGroup')} className="inline-flex rounded-lg border border-line overflow-hidden">
        {ROUTE_MODES.map(m => (
          <button key={m} type="button" aria-pressed={mode === m} disabled={!canPlan && mode !== m}
            onClick={() => onMode(m)}
            title={blocked ?? t('routeMap.' + MODE_KEY[m] + 'Title')}
            className={'inline-flex items-center gap-1 px-2.5 h-7 font-medium disabled:opacity-50 '
              + (mode === m ? 'bg-accent text-accent-fg' : 'text-fg-2 hover:bg-surface-2')}>
            {routing && mode === m && <Loader2 size={12} className="animate-spin" />}
            {t('routeMap.' + MODE_KEY[m])}
          </button>
        ))}
      </div>}
      {onOptimizeList && (
        <OptimizeListButton t={t} onPick={onOptimizeList} disabled={!canPlan} />
      )}
      <span className="text-fg-muted tabular-nums">
        {loading ? t('routeMap.loading') : t('routeMap.stops', { count: stopCount })}
        {missingCount > 0 && <span className="text-fg-faint"> · {t('routeMap.notLocated', { count: missingCount })}</span>}
        {/* T2331: rows with an empty address field -- listed under the map, one click opens the record. */}
        {noAddressCount > 0 && <span className="text-fg-faint"> · {t('routeMap.noAddress', { count: noAddressCount })}</span>}
      </span>
      {/* T1372 S2: the stamp is only shown while the run on screen IS the saved one --
          a stamp beside a freshly solved order would date the wrong thing. With an
          order field the order is data and dates itself in the row history. */}
      {/* T1459: hidden on a narrow bar -- the same date is on the drift banner when it matters. */}
      {!fieldMode && result && savedPlan?.at && sameAsSaved && !narrow && (
        <span className="text-2xs text-fg-faint truncate" title={t('routeMap.savedRunTitle')}>
          {t('routeMap.planFrom', { date: new Date(savedPlan.at).toLocaleDateString() })}
        </span>
      )}
      {/* T1459: on a phone the totals leave the toolbar for the list header below the map. */}
      {result && !narrow && (
        <span className="ml-auto text-fg-2 tabular-nums truncate" title={engineNote ?? t('routeMap.totalsTitle')}>
          {totalsText}
          {result.engine === 'local' && <AlertTriangle size={12} className="inline ml-1 text-warn" />}
        </span>
      )}
      {/* T1373 S4: the view switcher sits at the END of the map's own toolbar, like every other renderer. */}
      {viewNav && viewNav.canSwitch && (
        <div className="ml-auto">
          <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
        </div>
      )}
    </div>
  );
}
