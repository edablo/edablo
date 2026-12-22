// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ConfirmDialog.jsx -- the app's own confirm dialog (T1927), out of
// ActionButton since T1963 so the AI fill Recompute asks in the same box instead
// of the browser's window.confirm (the maintainer 2026-10-21: "not a system one").
// Escape + click outside cancel; `message` takes the ConfirmMessage markup
// (first **line** = headline, blank line = paragraph, **bold**).
import { useTranslation } from 'react-i18next';
import { ACCENT, Z } from '../constants';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import ConfirmMessage from './ConfirmMessage';

// T1927 (the maintainer, 2026-10-19): the message used to be ONE bold <span> -- line
// breaks collapsed and nothing could be stressed. ConfirmMessage renders the
// designer's text as headline + normal paragraphs with **bold** runs. Long
// messages: the box grows to 520px and the TEXT scrolls inside a viewport-high
// dialog, so the Cancel / Confirm row never leaves the screen.
const R8 = 'calc(8px * var(--radius-factor, 1))';
const BOX = {
  position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.dialog + 1,
  background: 'var(--popover)', borderRadius: 'calc(12px * var(--radius-factor, 1))', padding: '20px 22px',
  boxShadow: 'var(--shadow-modal)', display: 'flex', flexDirection: 'column', gap: 8,
  minWidth: 300, maxWidth: 'min(520px, calc(100vw - 32px))', maxHeight: 'calc(100vh - 48px)',
};
const BODY = { display: 'flex', flexDirection: 'column', gap: 8, overflowY: 'auto', minHeight: 0 };
const BTN = { padding: '7px 16px', borderRadius: R8, cursor: 'pointer' };
const CANCEL = { ...BTN, background: 'var(--surface-2)', border: '1px solid var(--line)', color: 'var(--fg-2)' };
const CONFIRM = { ...BTN, background: ACCENT, border: 'none', color: 'var(--accent-fg)', fontWeight: 600 };

export default function ConfirmDialog({ message, onConfirm, onCancel, confirmLabel }) {
  useEscapeKey(onCancel);
  const { t } = useTranslation('common');
  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.dialog, background: 'var(--backdrop)' }} onMouseDown={onCancel} />
      <div data-confirm-dialog="1" style={BOX}>
        <div data-confirm-body="1" style={BODY}>
          <ConfirmMessage message={message} fallback={t('areYouSure')} />
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 8 }}>
          <button onClick={onCancel} style={CANCEL} className="text-sm hover:bg-surface-2 transition-colors">{t('cancel')}</button>
          <button onClick={onConfirm} data-confirm-ok="1" style={CONFIRM} className="text-sm hover:opacity-90 transition-opacity">
            {confirmLabel || t('confirm')}
          </button>
        </div>
      </div>
    </>,
    document.body,
  );
}
