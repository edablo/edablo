// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordButtonStrip.jsx
// E2x: shared presentational strip rendering a block's config.buttons as
// ActionButtons through useActions -> /api/actions/run. Works in TWO contexts:
//   - record-detail layout: pass record + tableId + rowId + recordWidgetId
//     (+ layoutId). Server re-reads defs from record_layouts/{tableId}.json and
//     role-gates; the n8n payload carries the record.
//   - page layout (canvas): pass pageId + widgetId. Server re-reads defs from
//     page_configs/{pageId}.json (same path the table header uses). No record.
// useActions prefers the record source when recordLayout is set, else the page
// source. Renders nothing when there are no visible buttons or no usable source,
// so a block without buttons (or without context) is never disturbed. The
// wrapper stops mousedown so a button click never starts a grid-tile drag.
import { useMemo, createContext, useContext } from 'react';
import ActionButton from './ActionButton';
import ButtonDropdown from './ButtonDropdown';
import useActions from '../hooks/useActions';
import { isRunnableAction } from '../utils/actionKinds';
import { isButtonHidden } from '../utils/buttonVisibility';
import { normalizeBar, barItems } from '../utils/buttonBar';   // T2057 S3
import { isReadDraft } from '../state/interfaceView';   // T2544
import { useAuth } from '../context/AuthContext';
import { canPressButton } from '../utils/roles';   // T2265

// Set to true by RecordLayoutDesigner around its embedded preview so that a
// designer firing a button there resolves the def from the DRAFT namespace
// (testable WIP). Default false -> live record-detail and pages read live.
// Server still gates draft on can_design (permissions.interface_namespace).
export const DraftLayoutContext = createContext(false);

// T916: the visibility rule ('visible' | 'dropdown' | 'hidden', legacy
// hidden:bool) is NOT restated here any more. This strip used to carry a copy
// that only knew 'hidden', so every button a designer set to "In dropdown" on a
// section header, a Text block or the Buttons block rendered inline instead --
// utils/buttonVisibility is the single source both strips read.

export default function RecordButtonStrip({
  buttons, record, tableId, rowId, layoutId = null, recordWidgetId = null,
  pageId = null, widgetId = null, className = '',
  // T2057 S3: the block's config -- read for its bar layout only (dropdowns,
  // barOrder, and the S1/S2 dropdownLabel / buttonGroups of older configs).
  barLayout = null,
}) {
  const list = Array.isArray(buttons) ? buttons : [];
  // Does this strip render on a record surface (a single row exists) or on the
  // page canvas? Plain expression, not a hook: it gates the filter below, which
  // runs before the memo that builds recordLayout out of the same two props.
  const isRecord = tableId != null && !!recordWidgetId;
  // T755 S0: a button whose action kind the app no longer supports is not
  // rendered at all. Live and draft configs hold none, but a version-snapshot
  // restore or an undo can bring an old kind='pdf' button back, and a control
  // that exists only to fail on click is worse than no control. T775 extends the
  // same rule to record-only kinds ('delete') sitting on a page.
  // T2265: and the role gate (roles / ownerOnly per button) -- checked HERE, not
  // only inside ActionButton, because barItems skips a dropdown with nothing
  // left: a "Generate document" menu whose every row the reader may not press
  // is not painted at all, instead of opening onto rows the server refuses.
  const { user } = useAuth();
  const keep = b => b && typeof b === 'object' && !isButtonHidden(b)
    && isRunnableAction(b.action, { isRecord }) && canPressButton(b, user);
  // T2057 S3: buttons and dropdowns in the designer's order, left to right --
  // no longer "inline buttons, then one chevron" (utils/buttonBar).
  const items = barItems(normalizeBar(list, barLayout), keep);

  // Designer preview marks its subtree so buttons resolve from draft (gated
  // server-side on can_design). Default false everywhere else.
  // T2544: View-As and the Designer show the DRAFT card outside that preview too, so the
  // button is looked up in the namespace the card was read from -- as page buttons are.
  const draftLayout = useContext(DraftLayoutContext) || isReadDraft();

  // Record source (record-detail layout). Stable object so useActions' callback
  // identity holds across renders.
  const recordLayout = useMemo(
    () => (tableId != null && recordWidgetId
      ? { tableId, layoutId: layoutId ?? null, widgetId: recordWidgetId, draft: !!draftLayout }
      : null),
    [tableId, layoutId, recordWidgetId, draftLayout],
  );
  // Page source (canvas) only when there is no record source.
  const pageSource = !recordLayout && pageId != null && widgetId != null;
  // T1958: the host page rides along on a record surface too. /api/actions/run
  // ignores it there (the record source wins), but the write the response
  // triggers is judged by the server per widget and needs a context to judge.
  const { run, pendingId } = useActions(
    recordLayout ? { recordLayout, pageId } : { pageId, widgetId },
  );

  if (!items.length || (!recordLayout && !pageSource)) return null;

  const context = recordLayout
    ? { tableId, rowId, recordUuid: record?.uuid ?? record?.Uuid ?? null, fields: record ?? {} }
    : (tableId != null ? { tableId } : {});

  return (
    <div
      className={'flex flex-wrap items-center gap-1.5 ' + className}
      onMouseDown={e => e.stopPropagation()}
    >
      {items.map(it => (it.kind === 'btn'
        ? (
          <ActionButton
            key={it.key}
            button={it.button}
            onRun={run}
            pending={pendingId === (it.button.buttonId || it.button.id)}
            context={context}
          />
        )
        : (
          <ButtonDropdown key={it.key} buttons={it.buttons} onRun={run} pendingId={pendingId} context={context}
            label={it.label} icon={it.icon} groups={it.groups} />
        )))}
    </div>
  );
}
