// SPDX-License-Identifier: AGPL-3.0-or-later
// components/NativeButton.jsx
// T2733: the Button field of Baserow 3 -- ONE renderer for the table cell, the record
// card and every other place that draws a field. The field holds no value: its label
// rides in the schema (`field.button`), its actions live and run in Baserow. A press
// names the cell and the server does the rest (backend/native_button.py).
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { apiPost } from '../api/client';
import { safeHref } from '../utils/safeUrl';
import { showToast } from '../utils/toast';

const PRESS_TIMEOUT_MS = 90_000;   // the server itself stops waiting after 50 s

// A new tab may only be opened by the click itself (popup blockers), so it is opened
// empty and gets its address when the server answers.
function openEmptyTab() {
  const tab = window.open('', '_blank');
  if (tab) tab.opener = null;
  return tab;
}

/** Open what the button asks for; false when the browser refused a tab. */
export function openAddresses(list, tab) {
  let ok = true, own = null, waiting = tab;
  for (const { url, newTab } of list || []) {
    const href = safeHref(url);
    if (!href) continue;
    if (!newTab) { own = href; continue; }
    // never with 'noopener': window.open then answers null for a tab that did open
    const target = waiting || openEmptyTab();
    waiting = null;
    if (target) target.location.replace(href);
    else ok = false;
  }
  if (waiting) waiting.close();
  if (own) window.location.assign(own);   // last: it leaves this page
  return ok;
}

export default function NativeButton({ field, rowRef, disabled = false, textCls = 'text-xs' }) {
  const { t } = useTranslation('common');
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const info = field?.button;
  const label = info?.label || field?.title || '';
  const empty = info?.hasActions === false;
  const off = disabled || empty || rowRef?.tableId == null || rowRef?.rowId == null;
  const hint = empty ? t('recordField.buttonEmpty') : disabled ? t('recordField.buttonLocked') : undefined;

  const press = async (e) => {
    e.preventDefault(); e.stopPropagation();
    if (off || running.current) return;
    running.current = true; setBusy(true);
    const tab = info?.opensNewTab ? openEmptyTab() : null;
    try {
      const res = await apiPost('/api/actions/press-field', {
        tableId: rowRef.tableId, rowId: rowRef.rowId, fieldId: field.id,
        pageId: rowRef.pageId ?? null, widgetId: rowRef.widgetId ?? null,
      }, { timeoutMs: PRESS_TIMEOUT_MS, noOfflineReport: true });
      const opened = openAddresses(res?.open, tab);
      if (!opened) showToast(t('recordField.buttonPopup'));
      else showToast(res?.running ? t('recordField.buttonRunning') : label, 'success');
    } catch (err) {
      if (tab) tab.close();
      showToast(err?.message || t('recordField.buttonFailed'));
    } finally { running.current = false; setBusy(false); }
  };

  return (
    <button type="button" title={hint} aria-disabled={off || undefined} aria-busy={busy || undefined}
      onMouseDown={e => e.stopPropagation()} onClick={press}
      className={`${textCls} ${off ? '' : 'hover:bg-chip'}`}
      style={{ display: 'inline-flex', alignItems: 'center', padding: '0.2em 0.7em', maxWidth: '100%',
        borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 500, lineHeight: 1.4, whiteSpace: 'nowrap',
        background: 'var(--surface-2)', border: `1px solid ${off ? 'var(--line)' : 'var(--line-2)'}`,
        color: off ? 'var(--fg-faint)' : 'var(--fg-2)', opacity: busy ? 0.6 : 1,
        cursor: off ? 'not-allowed' : busy ? 'progress' : 'pointer' }}>
      <span className="truncate">{label}</span>
    </button>
  );
}
