// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetActionButtons.jsx
// T787: THE header action-button strip for page widgets -- one implementation
// instead of the per-widget copies that grew before it.
//
// Until now Table and ListView each carried their own copy of the same four
// lines (visibility split -> useActions -> ActionButton row -> ButtonDropdown),
// and the other view renderers carried none, so a button configured on a kanban
// or a calendar view saved fine and then rendered nowhere. The Buttons tab has
// been available to every multi-view widget for a while (shared tier,
// NAV_DATA_ACCESS in WidgetConfigPanel) -- only the render was missing.
//
// Scope: PAGE widgets. The record-surface twin is RecordButtonStrip, which
// resolves its buttons from a record layout and sends a row context; the two
// stay separate because their button LOOKUP differs server-side
// (recordLayout vs pageId/widgetId in /api/actions/run). What they share --
// ActionButton, ButtonDropdown, useActions, isRunnableAction -- they both
// import rather than reimplement.
//
// pageId comes from context, not a prop: every renderer already sits under
// PageIdContext, so the widgets embedding this strip do not have to thread it.
//
// T930: prefillRef is the channel for the filter seed on a 'form' action. The
// active filter layers live inside the view renderer BELOW this strip (user and
// quick conditions are built by useTableFilters within TableGrid), so a
// renderer that has them publishes a resolver function into this ref and
// useActions calls it when a form action fires. Renderers that pass nothing
// keep the old behaviour -- the form just opens unseeded.
import { useContext } from 'react';
import ActionButton from './ActionButton';
import ButtonDropdown from './ButtonDropdown';
import useActions from '../hooks/useActions';
import { PageIdContext } from '../context/PageIdContext';
import { isRunnableAction } from '../utils/actionKinds';
// T916: "kept identical on purpose" is what all four copies of this rule said,
// and one of them still drifted. The rule lives in utils/buttonVisibility.
import { isButtonHidden, splitByVisibility } from '../utils/buttonVisibility';

// Buttons this strip would actually paint. Renderers gate their whole toolbar on
// "is there anything to show", and a widget with no title and no view switcher
// must still grow a toolbar when it has buttons -- so the predicate lives HERE,
// next to the filter it has to agree with, instead of being re-derived per file.
export function widgetActionButtons(buttons) {
  if (!Array.isArray(buttons)) return [];
  // isRunnableAction with isRecord:false also drops record-only kinds ('delete',
  // T775) and retired ones ('pdf'): on a page there is no row to act on, so such
  // a button -- copied config, restored version snapshot -- would fail on click.
  return buttons.filter(b => b && typeof b === 'object'
    && !isButtonHidden(b)
    && isRunnableAction(b.action, { isRecord: false }));
}
export const hasWidgetActionButtons = (buttons) => widgetActionButtons(buttons).length > 0;

export default function WidgetActionButtons({ buttons, tableId = null, widgetId = null, prefillRef = null, className = '' }) {
  const pageId = useContext(PageIdContext);
  const { run, pendingId } = useActions({ pageId, widgetId, prefillRef });

  const all = widgetActionButtons(buttons);
  const { direct, grouped } = splitByVisibility(all);
  if (!all.length) return null;

  const context = tableId != null ? { tableId } : {};
  return (
    <div className={'flex items-center gap-1.5 ' + className}>
      {direct.map(b => (
        <ActionButton
          key={b.buttonId || b.id}
          button={b}
          onRun={run}
          pending={pendingId === (b.buttonId || b.id)}
          context={context}
        />
      ))}
      {grouped.length > 0 && (
        <ButtonDropdown buttons={grouped} onRun={run} pendingId={pendingId} context={context} />
      )}
    </div>
  );
}
