// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/SelectionActions.jsx -- T2035 part 2: "Set field values" buttons
// of a TABLE widget that act on the rows the user selected (e.g. "Extend selected to
// next Friday"). Rendered in the selection bar, next to "Edit cells".
//
// Press -> confirm with the count -> /api/actions/run with the selected row ids ->
// the server resolves the values PER ROW (each row its own Friday) and refuses above
// its cap -> each row is written through the ordinary row PATCH (field gates, audit,
// SSE) -> ONE undo step restores every row. Nothing about WHICH fields or WHAT values
// comes from here: the button is read from the page config on the server.
import { useContext, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { PageIdContext } from '../../context/PageIdContext';
import { apiPost } from '../../api/client';
import { getBrRecord, patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { pressWritten, PRESS_TIMEOUT_MS } from '../../utils/buttonPress';   // T2700
import { showToast } from '../../utils/toast';
import { isReadDraft } from '../../state/interfaceView';
import { isSelectionAction } from '../../utils/actionKinds';
import { isButtonHidden } from '../../utils/buttonVisibility';

export const selectionButtons = (buttons) =>
  (Array.isArray(buttons) ? buttons : []).filter(b => b && !isButtonHidden(b) && isSelectionAction(b.action));

// The setup stores a button's id as `buttonId`; `id` is only the older name (T2494).
const buttonKey = (b) => b.buttonId || b.id;

export default function SelectionActions({ buttons, tableId, widgetId, rowIds, onDone }) {
  const pageId = useContext(PageIdContext);
  const { t } = useTranslation('common');
  const [busy, setBusy] = useState(null);
  const list = selectionButtons(buttons);
  if (!list.length || !tableId) return null;
  const run = async (b) => {
    const n = rowIds.length;
    if (!window.confirm(`${b.label || 'Set values'}: ${n} row${n === 1 ? '' : 's'}?`)) return;
    setBusy(buttonKey(b));
    try {
      const res = await apiPost('/api/actions/run', { pageId, widgetId, buttonId: buttonKey(b), draft: isReadDraft(),
        context: { tableId: String(tableId), rowIds } }, { timeoutMs: PRESS_TIMEOUT_MS });
      if (res?.written) {
        pressWritten(res, b.label || t('actions.defaultName'));
        if (res.failed) showToast(t('actions.partly'), 'error');
        else showToast(b.label ? t('actions.done', { name: b.label }) : t('actions.doneGeneric'), 'success');
        if (onDone) onDone();
        return;
      }
      const ids = { pageId: pageId ?? null, widgetId: widgetId ?? null, recordTableId: null };
      const items = [];
      for (const r of (res?.rows || [])) {
        let before = null;
        try { before = await getBrRecord(res.tableId, r.rowId, ids.pageId, ids.widgetId, { silent: true }); } catch { before = null; }
        await patchBrRecord(res.tableId, r.rowId, r.values, ids.pageId, ids.widgetId, null);
        if (before) Object.keys(r.values).forEach(ft => items.push({ tableId: res.tableId, rowId: r.rowId, ft, oldVal: before[ft] ?? null, newVal: r.values[ft] }));
      }
      if (items.length) undoStore.record(items, b.label || t('actions.defaultName'), { ctx: ids, op: 'cell' });
      showToast(b.label ? t('actions.done', { name: b.label }) : t('actions.doneGeneric'), 'success');
      if (onDone) onDone();
    } catch (err) {
      const d = err?.detail || err?.data?.detail;
      showToast((d && d.max) ? `Select at most ${d.max} rows for this button` : (err?.status === 403 ? t('actions.forbidden') : (err?.message || t('actions.failed'))), 'error');
    } finally { setBusy(null); }
  };
  return list.map(b => (
    <button key={buttonKey(b)} onClick={() => run(b)} disabled={!!busy} data-selection-action={buttonKey(b)}
      className="text-xs text-fg-2 hover:bg-canvas disabled:opacity-50"
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 10px', fontWeight: 500,
        border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'transparent', cursor: 'pointer' }}>
      {busy === buttonKey(b) ? '…' : (b.label || 'Set values')}
    </button>
  ));
}
