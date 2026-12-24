// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/RecordActionCard.jsx -- T2579: a button of a record, shown in the chat.
// It is the panel's own button (ActionButton + useActions): the person presses it here, with
// its own confirmation, and POST /api/actions/run looks the button up and checks the rights
// again. Nothing in the assistant presses it. Always the LIVE card, as the server found it.
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import ActionButton from '../ActionButton';
import useActions from '../../hooks/useActions';
import useOpenRecordLink from './useOpenRecordLink';
import { RecordLink } from './DataProposalCard';

export default function RecordActionCard({ shown, onNavigate }) {
  const { t } = useTranslation('assistant');
  const openRec = useOpenRecordLink();
  const { tableId, rowId, layoutId, widgetId } = shown.ref;
  const recordLayout = useMemo(() => ({ tableId, layoutId: layoutId ?? null, widgetId, draft: false }), [tableId, layoutId, widgetId]);
  const { run, pendingId } = useActions({ recordLayout });
  const context = useMemo(() => ({ tableId, rowId }), [tableId, rowId]);
  const open = (e, link) => {
    if (!openRec(link)) return;
    e.preventDefault();
    onNavigate?.();
  };
  return (
    <div data-assistant-button={shown.ref.buttonId} style={{ maxWidth: '92%' }}
         className="border border-line rounded-xl bg-surface px-3 py-2.5 flex flex-col gap-2">
      <div className="text-xs text-fg-2 break-words">
        {shown.table} · <RecordLink link={shown.link} name={shown.record} open={open} />
        {/* T2579: another button of this record may have the same name. */}
        {shown.place && <span data-assistant-button-place="1"> · {shown.place}</span>}
      </div>
      <div className="flex items-center gap-2 flex-wrap">
        <ActionButton button={shown.button} onRun={run} pending={pendingId === shown.ref.buttonId} context={context} />
        <span className="text-xs text-fg-muted">{t('card.buttonYours')}</span>
      </div>
    </div>
  );
}
