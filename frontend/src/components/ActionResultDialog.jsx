// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ActionResultDialog.jsx -- T2328: the result of an n8n action button
// in a window that stays until the user closes it.
//
// Before: an awaited n8n action ended in a two-second "Done" toast; whatever the
// workflow answered (`result.message`) was never shown, and a file link in
// `openUrl` went through window.open AFTER the await -- the click's user gesture
// had expired, so the browser's popup blocker swallowed it (measured 2026-12-09,
// "Generuj koszyk": the workflow answered 200, the download webhook never ran).
//
// Now a workflow can describe a window in `result.dialog` (shape and checks in
// utils/actionResult.js). The download is a plain <a> the user clicks, so it is
// a fresh gesture and nothing blocks it. Mounted once in Layout, opened by the
// `edablo:action-result` event. Escape and the button close it; a click on the
// backdrop does NOT -- the point is that the summary cannot vanish by accident.
import { useState, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { ACCENT, Z } from '../constants';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { safeHref } from '../utils/safeUrl';
import { normalizeActionDialog } from '../utils/actionResult';

const R8 = 'calc(8px * var(--radius-factor, 1))';
const BOX = {
  position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.dialog + 1,
  background: 'var(--popover)', borderRadius: 'calc(12px * var(--radius-factor, 1))', padding: '20px 22px',
  boxShadow: 'var(--shadow-modal)', display: 'flex', flexDirection: 'column', gap: 10,
  width: 'min(760px, calc(100vw - 32px))', maxHeight: 'calc(100vh - 48px)',
};
const BODY = { display: 'flex', flexDirection: 'column', gap: 12, overflowY: 'auto', minHeight: 0 };
const TABLE_WRAP = { overflowX: 'auto', border: '1px solid var(--line)', borderRadius: R8 };
const CELL = { padding: '6px 10px', textAlign: 'left', verticalAlign: 'top', borderBottom: '1px solid var(--line)' };
const HEAD = { ...CELL, background: 'var(--surface-2)', color: 'var(--fg-2)', fontWeight: 600, whiteSpace: 'nowrap' };
const BTN = { padding: '7px 16px', borderRadius: R8, cursor: 'pointer', textDecoration: 'none' };
const CLOSE = { ...BTN, background: 'var(--surface-2)', border: '1px solid var(--line)', color: 'var(--fg-2)' };
const LINK = { ...BTN, background: ACCENT, border: 'none', color: 'var(--accent-fg)', fontWeight: 600 };

const MAX_WAITING = 20;   // T2491: windows waiting behind the open one

function ResultWindow({ dialog, onClose }) {
  useEscapeKey(onClose);
  const href = safeHref(dialog.link?.url);
  const { t } = useTranslation('common');
  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.dialog, background: 'var(--backdrop)' }} />
      <div data-action-result="1" role="dialog" aria-modal="true" style={BOX}>
        {dialog.title && <div className="text-base font-semibold" style={{ color: 'var(--fg)' }}>{dialog.title}</div>}
        <div style={BODY}>
          {dialog.lines.map((line, i) => (
            <div key={`l${i}`} className="text-sm" style={{ color: 'var(--fg)', whiteSpace: 'pre-wrap' }}>{line}</div>
          ))}
          {dialog.tables.map((tb, ti) => (
            <div key={`t${ti}`} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {tb.title && <div className="text-sm font-semibold" style={{ color: 'var(--fg)' }}>{tb.title}</div>}
              {tb.rows.length > 0 && (
                <div style={TABLE_WRAP}>
                  <table className="text-sm" style={{ width: '100%', borderCollapse: 'collapse' }}>
                    {tb.columns.length > 0 && (
                      <thead><tr>{tb.columns.map((c, ci) => <th key={ci} style={HEAD}>{c}</th>)}</tr></thead>
                    )}
                    <tbody>
                      {tb.rows.map((row, ri) => (
                        <tr key={ri}>{row.map((cell, ci) => <td key={ci} style={{ ...CELL, color: 'var(--fg)' }}>{cell}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ))}
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 6 }}>
          {href && (
            <a href={href} title={href} target="_blank" rel="noopener noreferrer" style={LINK}
               data-action-result-link="1" className="text-sm hover:opacity-90 transition-opacity">
              {dialog.link.label || href}
            </a>
          )}
          <button onClick={onClose} style={CLOSE} data-action-result-close="1"
                  className="text-sm hover:bg-surface-2 transition-colors">{t('actions.resultClose')}</button>
        </div>
      </div>
    </>,
    document.body,
  );
}

export default function ActionResultDialog() {
  // A queue, not one slot: a second result arriving while the first is open
  // waits behind it instead of replacing a summary nobody has read yet.
  const [queue, setQueue] = useState([]);
  useEffect(() => {
    const h = (e) => {   // T2491: the shape is checked here too, whoever sent the event
      const d = normalizeActionDialog(e.detail);
      if (d) setQueue((q) => (q.length < MAX_WAITING ? [...q, d] : q));
    };
    window.addEventListener('edablo:action-result', h);
    return () => window.removeEventListener('edablo:action-result', h);
  }, []);
  const close = useCallback(() => setQueue((q) => q.slice(1)), []);
  if (!queue.length) return null;
  return <ResultWindow dialog={queue[0]} onClose={close} />;
}
