// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/PublicLinkCard.jsx -- T2580: a public link to a form the assistant
// PREPARED: who can open it, what they see and fill in, how long. Only the press of Create
// link makes it (the panel's own route, with this person's rights); Switch off is its Undo.
// `shown.made` = the link made from this card earlier, when the conversation is opened again.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Ban, Check, Copy, Link2, Loader } from 'lucide-react';
import { createChatLink } from '../../api/assistant';
import { revokePublicLink } from '../../api/publicLinks';
import useOpenRecordLink from './useOpenRecordLink';
import { RecordLink } from './DataProposalCard';

const btn = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-50';

export default function PublicLinkCard({ shown, onNavigate }) {
  const { t, i18n } = useTranslation('assistant');
  const openRec = useOpenRecordLink();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [made, setMade] = useState(shown.made || null);   // {id, url, expiresAt}
  const [off, setOff] = useState(false);
  const [copied, setCopied] = useState(false);

  const open = (e, link) => {
    if (!openRec(link)) return;
    e.preventDefault();
    onNavigate?.();
  };
  const run = async (fn) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e?.message || t('card.generic'));
    } finally {
      setBusy(false);
    }
  };
  const create = () => run(async () => { setMade(await createChatLink(shown)); });
  const revoke = () => run(async () => { await revokePublicLink(made.id); setOff(true); });
  const copy = () => navigator.clipboard?.writeText(made.url).then(() => setCopied(true)).catch(() => {});   // the address stays on screen

  const lines = [
    [t(shown.mode === 'create' ? 'card.linkAdds' : 'card.linkFills'), shown.editable],
    [t('card.linkSees'), shown.context],
    [t('card.linkPrefill'), (shown.prefill || []).map(p => `${p.field} = ${p.value}`)],
  ].filter(([, v]) => v?.length);

  return (
    <div data-assistant-link={shown.mode} style={{ maxWidth: '92%' }}
         className="border border-line rounded-xl bg-surface px-3 py-2.5 flex flex-col gap-2">
      <div className="flex items-center gap-2 text-xs text-fg-2 break-words">
        <Link2 size={14} className="text-accent flex-shrink-0" />
        <span>{t('card.linkTitle')} · {shown.table}
          {shown.record != null && <> · <RecordLink link={shown.link} name={shown.record} open={open} /></>}
          {shown.form && <> · {shown.form}</>}</span>
      </div>
      {shown.label && <div className="text-sm text-fg font-medium break-words">{shown.label}</div>}
      <ul className="text-xs space-y-0.5">
        {lines.map(([name, v]) => (
          <li key={name} className="break-words"><span className="text-fg-muted">{name}: </span><span className="text-fg">{v.join(', ')}</span></li>
        ))}
      </ul>
      <div className="text-xs text-fg-2" data-assistant-link-who={shown.require_login ? 'login' : 'anyone'}>
        {t(shown.require_login ? 'card.linkLogin' : 'card.linkAnyone')}
        {' '}{t('card.linkDays', { count: shown.days })}
        {shown.single_use && ` ${t('card.linkOnce')}`}
        {shown.max_uses != null && ` ${t('card.linkMax', { count: shown.max_uses })}`}
      </div>
      {!made && (
        <div className="flex items-center gap-2 flex-wrap">
          <button type="button" onClick={create} disabled={busy} data-tap="1" data-assistant-link-create="1"
            className={`${btn} bg-accent text-accent-fg hover:bg-accent-strong`}>
            {busy ? <Loader size={12} className="animate-spin" /> : <Link2 size={12} />} {t('card.linkCreate')}
          </button>
          <span className="text-xs text-fg-muted">{t('card.linkNotYet')}</span>
        </div>
      )}
      {made && (
        <>
          {!off && made.expiresAt && (
            <div className="text-xs text-fg-2" data-assistant-link-exists="1">
              {t('card.linkExists', { date: new Date(made.expiresAt).toLocaleString(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }) })}
            </div>
          )}
          <div className={`text-xs break-all ${off ? 'line-through text-fg-muted' : 'text-fg'}`} data-assistant-link-url="1">{made.url}</div>
          <div className="flex items-center gap-2 flex-wrap">
            {!off && (
              <>
                <button type="button" onClick={copy} data-tap="1" className={`${btn} border border-line text-fg hover:bg-surface-2`}>
                  {copied ? <Check size={12} /> : <Copy size={12} />} {t(copied ? 'card.linkCopied' : 'card.linkCopy')}
                </button>
                <button type="button" onClick={revoke} disabled={busy} data-tap="1" data-assistant-link-off="1"
                  className={`${btn} border border-line text-fg-2 hover:bg-surface-2`}>
                  {busy ? <Loader size={12} className="animate-spin" /> : <Ban size={12} />} {t('card.linkOff')}
                </button>
              </>
            )}
            {off && <span className="text-xs text-fg-2" data-assistant-link-dead="1">{t('card.linkIsOff')}</span>}
          </div>
        </>
      )}
      {error && <div role="alert" data-assistant-link-error="1" className="text-xs text-danger break-words">{error}</div>}
    </div>
  );
}
