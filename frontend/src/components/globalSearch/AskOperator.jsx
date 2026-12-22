// SPDX-License-Identifier: AGPL-3.0-or-later
// components/globalSearch/AskOperator.jsx -- T1755 S1b: the Operator reached
// from the Ctrl+K palette.
//
// The ticket asked for a section that acts on "the active widget". There is no
// such thing in LIVE -- `selectedWidgetId` exists only in the Designer's config
// path -- and inventing one would mean tracking "last touched data widget"
// across the whole app for the sake of one entry point. The maintainer's decision
// (2026-09-19): the palette ASKS WHICH data widget, and does not ask when the
// page has only one. No new Live state, and nothing to keep in sync.
//
// WHERE THE LIST COMES FROM: the page config, fetched here by the pageId that
// `state/pageActions` already publishes for the Topbar's PDF button. Not from a
// new store that InterfacePage would have to keep filled -- one more publisher
// is one more thing that can be stale, and this list is needed once, when
// somebody opens the palette and asks a question.
//
// The panel itself is the SAME OperatorPanel the toolbar mounts. Two entry
// points, one surface: a second "ask" UI would be the fifth spelling of the
// three buttons T1754 spent a ticket removing.

import { useEffect, useState } from 'react';
import { apiGet } from '../../api/client';
import { getPageActions } from '../../state/pageActions';
import OperatorPanel from '../OperatorPanel';

// A widget the Operator can work on: it holds rows and names a table. Anything
// else on the page (text, image, a chart with no table of its own) has no view
// to propose.
function dataWidgets(config) {
  const out = [];
  const walk = (list) => {
    for (const w of (list || [])) {
      if (w?.type === 'data' && w?.shared?.tableId) {
        out.push({
          widgetId: w.id,
          tableId: w.shared.tableId,
          // Best-effort label, in the order the user is most likely to
          // recognise: the view tab they see, then the widget id as a last
          // resort. Never an internal table id -- the point of asking is that
          // the person can tell the widgets apart.
          label: w.views?.[0]?.name || w.id,
        });
      }
      if (Array.isArray(w?.widgets)) walk(w.widgets);
    }
  };
  walk(config?.widgets);
  for (const s of (config?.sections || [])) walk(s?.widgets);
  return out;
}

export default function AskOperator({ query, onClose }) {
  const [widgets, setWidgets] = useState(null);   // null = still loading
  const [picked, setPicked] = useState(null);
  const [err, setErr] = useState('');

  useEffect(() => {
    let alive = true;
    const pageId = getPageActions()?.pageId;
    if (!pageId) { setWidgets([]); return undefined; }
    apiGet('/api/page-config/' + encodeURIComponent(pageId))
      .then((cfg) => { if (alive) setWidgets(dataWidgets(cfg)); })
      .catch((e) => { if (alive) { setErr(e?.message || 'Could not read this page'); setWidgets([]); } });
    return () => { alive = false; };
  }, []);

  // One widget: do not ask. Asking a question with one possible answer is a
  // step, not a choice.
  const only = widgets && widgets.length === 1 ? widgets[0] : null;
  const target = picked || only;

  if (widgets === null) {
    return <div className="text-2xs px-3 py-2" style={{ color: 'var(--fg-faint)' }}>Reading this page…</div>;
  }

  if (!target) {
    if (!widgets.length) {
      return (
        <div className="text-2xs px-3 py-2" style={{ color: 'var(--fg-muted)' }}>
          {err || 'There is nothing on this page to ask about — open a page with a table first.'}
        </div>
      );
    }
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '6px 4px' }}>
        <span className="text-2xs px-2" style={{ color: 'var(--fg-faint)' }}>Which one?</span>
        {widgets.map(w => (
          <button key={w.widgetId} type="button" onClick={() => setPicked(w)}
            className="text-xs text-left px-2 py-1.5 rounded-lg hover:bg-surface-2"
            style={{ color: 'var(--fg-2)' }}>
            {w.label}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div style={{ padding: 8 }}>
      <OperatorPanel
        tableId={target.tableId} initialQuery={query} onClose={onClose}
        onShow={(view) => {
          // The palette has no path to the widget's state; the widget listens.
          window.dispatchEvent(new CustomEvent('edablo:operator-show', {
            detail: { widgetId: target.widgetId, view },
          }));
        }} />
    </div>
  );
}
