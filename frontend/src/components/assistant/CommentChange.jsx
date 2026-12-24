// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/CommentChange.jsx -- T2578: what a comment step of the card says:
// the whole text as it will be posted, what it answers, and who gets a notification.
import { Bell } from 'lucide-react';
import { useTranslation } from 'react-i18next';

function Quote({ said }) {
  return <div className="text-fg-muted line-clamp-2 break-words">{said.author}: {said.text}</div>;
}

export default function CommentChange({ c }) {
  const { t } = useTranslation('assistant');
  if (c.action === 'resolve_comment') {
    return (
      <div className="pl-3" data-assistant-comment="resolve">
        <div className="text-fg">{t(c.resolved ? 'card.commentResolve' : 'card.commentReopen')}</div>
        {c.said && <Quote said={c.said} />}
      </div>
    );
  }
  return (
    <div className="pl-3 space-y-0.5" data-assistant-comment="create">
      {c.reply_to && <div className="text-fg-muted">{t('card.commentReplyTo')}<Quote said={c.reply_to} /></div>}
      <div className="text-fg whitespace-pre-wrap break-words">{c.text}</div>
      <div className="text-fg-2" data-assistant-notify={(c.notify || []).length}>
        {c.notify?.length > 0
          ? <><Bell size={12} className="inline mr-1" />{t('card.commentNotify', { names: c.notify.join(', ') })}</>
          : t('card.commentNobody')}
      </div>
      {c.silent?.length > 0 && <div className="text-fg-muted">{t('card.commentSilent', { names: c.silent.join(', ') })}</div>}
    </div>
  );
}
