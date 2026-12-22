// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/OperatorButton.jsx -- T1755 S1a: the Operator's entry in the
// data widget's toolbar.
//
// Carved out of TableToolbar rather than added to it, and not because of the
// size cap that caught it (381 lines against a cap of 321): this block reads
// six things from the toolbar context and hands NOTHING back, which is the
// definition of a seam. The toolbar keeps a button; the Operator keeps its own
// open/closed state, its own anchor and its own idea of what "show this view"
// means.
//
// `widgetId` arrives as a PROP rather than out of the toolbar context, even
// though this component reads six other names from it. The context is shared
// with TableToolbar and a gate holds it to "nothing is provided that nobody
// reads" -- a name only THIS component consumed would have been reported as
// dead. Passing it down keeps that check meaningful instead of teaching it
// about a second consumer, and costs the toolbar no line: both edits landed on
// lines that already existed.
//
// It sits next to Filter because that is the control it proposes an
// alternative to -- "describe it" beside "build it" -- and it is gated on the
// same `userFilterButton` flag as Filter. A widget whose designer did not give
// the viewer a filter control has not given them permission to change the view
// at all, and an AI shortcut past that would be a way around the designer's
// decision rather than a feature.

import { useState, useRef, useMemo, useCallback, useEffect } from 'react';
import { Sparkles } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import OperatorPanel, { SORT_OFF } from '../OperatorPanel';
import { showToast } from '../../utils/toast';
import { useTableGridToolbar } from './TableGridContext';
import { operatorViewFilters } from '../../utils/operatorView';   // T1833

export default function OperatorButton({ widgetId, onAddUserTab = null, canDesignFilters = false }) {
  const {
    tableId, visibleCols, fieldTitlesRef,
    setUserConditions, handleSortingChange, setUserGrouping, allowUserSort,
    // T1755 S3: the viewer's own saved sets. `offerSaving` below is a CONSTANT
    // true and that is the point -- it says "this host holds the store", which
    // is now a fact about the table regardless of the designer's switch. The
    // switch is `saved` being null, and the panel words that case itself.
    saved,
  } = useTableGridToolbar();

  const btnRef = useRef(null);
  const [open, setOpen] = useState(false);

  // Titles, not ids: the review is only checkable by the person who asked if it
  // is written in the words they used.
  const byId = useMemo(() => {
    const out = {};
    for (const c of (visibleCols || [])) {
      out[c.id] = { title: fieldTitlesRef?.current?.[c.id] ?? c.label ?? c.id };
    }
    return out;
  }, [visibleCols, fieldTitlesRef]);

  // "Show" applies the proposal to THIS SESSION and saves nothing -- the same
  // three pieces of state the Filter, Sort and Group buttons write by hand.
  // Deliberately the ad-hoc layer (T383) and not the designer's curated tabs:
  // a viewer's idea is not the tenant's configuration.
  const applyView = useCallback((view) => {
    if (!view) return;
    // T1833: the ENVELOPE, never the bare list -- see utils/operatorView.js.
    if (view.conditions?.length) setUserConditions?.(operatorViewFilters(view));
    if (view.sort?.length && !allowUserSort) showToast(SORT_OFF);   // T2508: from Ctrl+K, which cannot know
    else if (view.sort?.length && handleSortingChange) {
      handleSortingChange(view.sort.map(s => ({ id: s.fieldId, desc: !!s.desc })));
    }
    if (view.group?.length && setUserGrouping) {
      setUserGrouping(view.group.map(g => ({ fieldId: g.fieldId, desc: !!g.desc })));
    }
    // `columns` is deliberately NOT applied: hiding a column the viewer did not
    // ask to lose is a bigger surprise than a filter, and the toolbar has no
    // undo for it. It rides in the proposal so the review can SHOW what was
    // understood; applying it needs its own decision.
  }, [setUserConditions, handleSortingChange, setUserGrouping, allowUserSort]);

  // T1755 S1b: the Ctrl+K palette cannot reach this widget's state, so it asks
  // the widget to apply the view itself. Same pattern as the AI fill modal's
  // `edablo:ai-extract` -- a window event is how a surface with no prop path to
  // another one talks to it in this codebase.
  // Keyed by widgetId so a page with three tables applies it to the one the
  // user picked, and the other two ignore it.
  useEffect(() => {
    const h = (e) => {
      if (!widgetId || e?.detail?.widgetId !== widgetId) return;
      applyView(e.detail.view);
    };
    window.addEventListener('edablo:operator-show', h);
    return () => window.removeEventListener('edablo:operator-show', h);
  }, [widgetId, applyView]);

  return (
    <div className="relative" ref={btnRef}>
      <button onClick={() => setOpen(p => !p)}
        className={'relative p-1.5 rounded-lg transition-colors ' + (
          open ? 'bg-accent-bg text-accent'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title="Describe what you want to see">
        <Sparkles size={14} strokeWidth={2} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" zIndex={9600}
                     onClose={() => setOpen(false)}>
          <div data-dropdown-keep className="rounded-xl shadow-modal border border-line"
               style={{ background: 'var(--popover)', padding: 11 }}>
            <OperatorPanel tableId={tableId} byId={byId} allowSort={!!allowUserSort}
                           offerSaving savedFilters={saved || null}
                           canDesign={canDesignFilters} onAddToPage={onAddUserTab}
                           onShow={applyView} onClose={() => setOpen(false)} />
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
