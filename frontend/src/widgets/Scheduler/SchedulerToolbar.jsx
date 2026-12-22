// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/SchedulerToolbar.jsx -- T1539
 *
 * The right-hand end of the board's header: the day/week/month switch, the view
 * switcher, and "Copy week".
 *
 * Carved out of SchedulerWidget for the same reason LaneHeader was -- that
 * function sits at its size cap with zero headroom, so a new control arrives as
 * a seam or not at all. Seven lines of header JSX left the widget and one call
 * came back, which is what paid for the copy handler.
 *
 * ── TWO DECISIONS THE TICKET LEFT OPEN, ANSWERED HERE ────────────────────────
 * 1. WHOLE WINDOW, NOT ONE RESOURCE. The ticket asked whether the button copies
 *    the whole week or only the selected resource. It copies everything on
 *    screen: the dispatcher's sentence is "next week looks like this week", and
 *    a per-resource copy would need a selection the board does not have. Filters
 *    still apply, because the blocks come from the board -- so "everything on
 *    screen" means exactly that, and narrowing to one resource is a filter away.
 * 2. WEEK SCALE ONLY. The shift is +7 days (the maintainer's decision), which only lines
 *    up with the window the viewer is looking at when that window IS a week. In
 *    day scale it would copy one day to the same weekday next week -- defensible
 *    but not what the button says; in month scale a +7 shift lands the copy on
 *    top of the window it came from. Rather than shift by "one window" and make
 *    the button mean three different things, it appears for the week and says so.
 */
import Segmented from '../../components/Segmented';
import ViewSwitcher from '../../components/ViewSwitcher';
import { CopyPlus } from 'lucide-react';

export default function SchedulerToolbar({ scale, setScale, scales, t, viewNav = null,
                                           onCopyWeek = null, copyBusy = false }) {
  return (
    <>
      {onCopyWeek && scale === 'week' && (
        // data-tap, even though the bar that holds this IS marked data-toolbar:
        // that ancestor lives in index.jsx, and check_tap_targets reads one file
        // at a time, so carving this control into its own component hid the
        // ancestor from the gate while changing nothing at runtime (the CSS rule
        // is a DESCENDANT selector and still applies). Same marker the other
        // extracted bars carry -- UserTabsBar, SectionNav.
        <button type="button" onClick={onCopyWeek} disabled={copyBusy} data-tap
          className="ml-auto inline-flex items-center gap-1 px-2 h-7 rounded-lg border border-line text-xs text-fg-2 hover:bg-surface-2 disabled:opacity-50"
          title={t('scheduler.copyWeekHint')}>
          <CopyPlus size={14} />{t('scheduler.copyWeek')}
        </button>
      )}
      <div className={onCopyWeek && scale === 'week' ? '' : 'ml-auto'}>
        <Segmented size="sm" ariaLabel={t('scheduler.timeScale')} value={scale} onChange={setScale}
          options={scales.map(k => ({ value: k, label: t('scheduler.scale.' + k) }))} />
      </div>
      {viewNav && viewNav.canSwitch && (
        <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
      )}
    </>
  );
}
