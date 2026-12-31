// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/DataProposalCard.jsx -- T2135 (AI Builder H3): a change to
// RECORDS the data assistant (Ask mode) proposed, confirmed right in the chat.
//
// A structure proposal opens the review screen (ProposalCard -> /ai-proposals/<id>);
// a record change is small enough to read where it was asked for, so this card shows
// it whole -- record -> field: was -> will be -- with Apply / Reject, and Undo after.
//
// The card does not write anything itself either. Apply / Undo / Reject are the review
// screen's own moves (state/aiProposalActions: the `applying` lock, the executors of
// state/proposalApply, the stored inverse), so the writes go through the panel's row
// routes with THIS person's session and role, carrying the AI provenance headers --
// the record's history reads "<person> via AI" (HistoryWidget, T2071).
//
// BEFORE VALUES. The server read the record when the model proposed (target.before:
// what Undo writes back). Minutes can pass before Apply, so the card reads the record
// AGAIN right before applying and uses THAT as the before-state: Undo then restores
// what the field really held, and a value that moved meanwhile is said out loud
// instead of being silently overwritten later.
//
// ONE LINE PER CHANGE, by its `action` (T2577): create, update, files, duplicate, delete,
// comment, resolve_comment, update_many (T2579, ManyChange), shift (T2580, ShiftChange), move (T2580, PlaceChange; also the place of a new record). The server makes the lines (ai_data_write, ai_file_ops, ai_record_ops, ai_comments); a new action adds
// its head to LineHead and, when it needs more than fields and files, a block under it.
// A deletion never comes with another action, so it turns the whole card red.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Rows3, ArrowRight, Check, X, Undo2, Loader, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getProposal } from '../../api/aiBuilder';
import { getBrRecord } from '../../api/baserow';
import { applyStored, rejectStored, undoStored, canUndo, restSteps } from '../../state/aiProposalActions';
import { AI_PROPOSAL_EVENT } from '../../hooks/useAppSSE';
import useOpenRecordLink from './useOpenRecordLink';
import { StatusChip } from '../AiProposalBits';
import CommentChange from './CommentChange';
import ManyChange from './ManyChange';
import ShiftChange from './ShiftChange';
import PlaceChange from './PlaceChange';
import { withFreshBefore } from './freshBefore';
import { safeHref } from '../../utils/safeUrl';
import { isRealOwner } from '../../utils/roles';
import { useAuth } from '../../context/AuthContext';

const COMMENTS = ['comment', 'resolve_comment'];   // T2578
const RED = 'bg-danger text-white hover:opacity-90';

export function RecordLink({ link, name, open }) {
  return link ? <a href={safeHref(link)} onClick={e => open(e, link)} className="text-accent hover:underline">{name}</a> : name;
}

function LineHead({ c, open, t }) {
  if (c.action === 'create') return t('card.newRecordIn', { table: c.table });
  if (c.action === 'update_many') return t('card.manyHead', { count: c.count, table: c.table });   // T2579
  if (c.action === 'shift') return t('card.shiftHead', { count: c.count, table: c.table });   // T2580
  return <>{c.table} · {c.action === 'duplicate' && `${t('card.copyOf')} `}<RecordLink link={c.link} name={c.record} open={open} /></>;
}

function FileLine({ f, open, t }) {
  return (
    <li className="break-words" data-assistant-files={f.field}>
      <span className="text-fg-muted">{f.field}: </span>
      {f.add?.length > 0 && <span className="text-fg">{t('card.filesAdd', { files: f.add.join(', ') })}</span>}
      {f.remove?.length > 0 && <span className="text-fg">{t('card.filesRemove', { files: f.remove.join(', ') })}</span>}
      {(f.rename || []).map((r, i) => <span key={i} className="text-fg">{t('card.filesRename', r)}</span>)}
      {f.order?.length > 0 && <span className="text-fg">{t('card.filesOrder', { files: f.order.join(', ') })}</span>}
      {f.upload && <span className="text-fg-muted"> {t('card.filesUpload')}</span>}
      {f.from && (
        <div className="text-fg-muted">{t('card.filesFrom')} {f.from.table} · <RecordLink link={f.from.link} name={f.from.record} open={open} /> · {f.from.field}</div>
      )}
      {f.there?.length > 0 && <div className="text-fg-muted">{t('card.filesThere', { files: f.there.join(', ') })}</div>}
    </li>
  );
}

export default function DataProposalCard({ proposal, onNavigate }) {
  const { t } = useTranslation('assistant');
  const openRecLink = useOpenRecordLink();
  const { user } = useAuth();
  const [live, setLive] = useState(null);
  // T2162: no setState after unmount (see ProposalCard).
  const aliveRef = useRef(true);
  useEffect(() => { aliveRef.current = true; return () => { aliveRef.current = false; }; }, []);
  const [busy, setBusy] = useState('');
  const [note, setNote] = useState('');
  const id = proposal?.id;

  const refresh = useCallback(() => {
    if (!id) return Promise.resolve(null);
    return getProposal(id).then(p => { if (aliveRef.current) setLive(p); return p; }).catch(() => null);
  }, [id]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const onFocus = () => { refresh(); };
    window.addEventListener('focus', onFocus);
    window.addEventListener(AI_PROPOSAL_EVENT, onFocus);   // T2574: undone with Ctrl+Z, or closed by the server
    return () => { window.removeEventListener('focus', onFocus); window.removeEventListener(AI_PROPOSAL_EVENT, onFocus); };
  }, [refresh]);

  if (!id) return null;
  const status = live?.status || proposal.status || 'proposed';
  const changes = Array.isArray(proposal.changes) ? proposal.changes : [];
  const deletes = changes.length > 0 && changes.every(c => c.action === 'delete');   // T2577

  const noUndo = changes.length > 0 && changes.every(c => c.no_undo);   // T2578: the server would refuse it

  const run = async (what, fn) => {
    setBusy(what);
    setNote('');
    try {
      const row = live || await refresh();
      if (!row) { setNote(t('card.unreadable')); return; }
      const r = await fn(row);
      if (r?.message || r?.info) setNote(r.message || r.info);   // T2579: info = what an Undo left
    } catch (e) {
      setNote(e?.message || t('card.generic'));
    } finally {
      setBusy('');
      refresh();
    }
  };
  const onApply = () => run('apply', async (row) => {
    const rest = restSteps(row) > 0;   // T2728: only what the last attempt did not send
    const { row: freshRow, moved } = await withFreshBefore(row, getBrRecord, rest ? row.kept : 0);
    const r = await applyStored(freshRow, { rest });
    if (r.ok && moved.length) {
      return { message: t('card.appliedMoved', { fields: moved.join(', ') }) };
    }
    return r;
  });
  const onReject = () => run('reject', (row) => rejectStored(row, 'Rejected in the chat'));
  const onUndo = () => run('undo', (row) => undoStored(row));

  const openLink = (e, link) => {
    if (!openRecLink(link)) return;
    e.preventDefault();
    onNavigate?.();
  };

  const btn = 'inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg disabled:opacity-50';
  return (
    <div data-assistant-data-proposal={id}
         data-assistant-deletes={deletes ? changes.length : undefined}
         className={`border ${deletes ? 'border-danger' : 'border-line'} rounded-xl bg-surface px-3 py-2.5 flex flex-col gap-2`}
         style={{ maxWidth: '92%' }}>
      <div className="flex items-center gap-2">
        {deletes ? <Trash2 size={14} className="text-danger flex-shrink-0" /> : <Rows3 size={14} className="text-accent flex-shrink-0" />}
        <span className={`text-xs flex-1 ${deletes ? 'text-danger font-medium' : 'text-fg-muted'}`}>
          {deletes ? t('card.deleteTitle', { count: changes.length }) : t('card.proposedChange')}
        </span>
        <StatusChip status={status} stale={live?.stale} />
      </div>
      {proposal.summary && !deletes && <div className="text-sm text-fg font-medium break-words">{live?.summary || proposal.summary}</div>}
      <div className="flex flex-col gap-1.5">
        {changes.map((c, i) => (
          <div key={i} className="text-xs" data-assistant-change={c.action}>
            <div className="text-fg-2 break-words">
              <LineHead c={c} open={openLink} t={t} />
            </div>
            {c.action === 'duplicate' && (
              <div className="pl-3 text-fg-muted">
                {t('card.copyAll')}
                {c.empty?.length > 0 && <div data-assistant-copy-empty="1">{t('card.copyEmpty', { fields: c.empty.join(', ') })}</div>}
              </div>
            )}
            {c.action === 'update_many' && <ManyChange c={c} open={openLink} />}
            {c.action === 'shift' && <ShiftChange c={c} open={openLink} />}
            {c.place && <PlaceChange c={c} open={openLink} />}
            {COMMENTS.includes(c.action) && <CommentChange c={c} />}
            {c.ai_filled && (   // T2580: the values come from the AI fill of the table
              <div className="pl-3 text-fg-2" data-assistant-ai-filled="1">
                {t('card.aiFilled')}{c.no_value?.length > 0 && ` ${t('card.aiNoValue', { fields: c.no_value.join(', ') })}`}
              </div>
            )}
            {c.no_undo && <div className="pl-3 text-fg-2" data-assistant-no-undo="1">{t('card.noUndo')}</div>}
            <ul className="pl-3 space-y-0.5">
              {c.action !== 'update_many' && (c.fields || []).map((f, j) => (
                <li key={j} className="break-words" data-assistant-field={f.field}>
                  <span className="text-fg-muted">{f.field}: </span>
                  {c.action !== 'create' && (
                    <><span className="line-through text-fg-muted">{f.was || t('card.empty')}</span>
                      <ArrowRight size={12} className="inline mx-1 text-fg-muted" /></>
                  )}
                  <span className="text-fg">{f.will || t('card.empty')}</span>
                </li>
              ))}
              {(c.files || []).map((f, j) => <FileLine key={`f${j}`} f={f} open={openLink} t={t} />)}
            </ul>
          </div>
        ))}
      </div>
      {deletes && <div className="text-xs text-fg-2">{t('card.toTrash')}{!isRealOwner(user) && ` ${t('card.undoDay')}`}</div>}
      <div className="flex items-center gap-2 flex-wrap">
        {status === 'proposed' && (
          <>
            <button onClick={onApply} disabled={!!busy} data-assistant-apply={id} data-tap="1"
              className={`${btn} ${deletes ? RED : 'bg-accent text-accent-fg hover:bg-accent-strong'}`}>
              {busy === 'apply' ? <Loader size={12} className="animate-spin" /> : deletes ? <Trash2 size={12} /> : <Check size={12} />}
              {deletes ? t('card.delete') : t('card.apply')}
            </button>
            <button onClick={onReject} disabled={!!busy} data-assistant-reject={id} data-tap="1"
              className={`${btn} border border-line text-fg-2 hover:bg-surface-2`}>
              <X size={12} /> {t('card.reject')}
            </button>
            <span className="text-xs text-fg-muted">{t('card.nothingChanges')}</span>
          </>
        )}
        {restSteps(live) > 0 && (
          <button onClick={onApply} disabled={!!busy} data-assistant-rest={id} data-tap="1"
            className={`${btn} bg-accent text-accent-fg hover:bg-accent-strong`}>
            {busy === 'apply' ? <Loader size={12} className="animate-spin" /> : <Check size={12} />} {t('card.applyRest')}
          </button>
        )}
        {!noUndo && (status === 'applied' || canUndo(live)) && (
          <button onClick={onUndo} disabled={!!busy} data-assistant-undo={id} data-tap="1"
            className={`${btn} border border-line text-fg-2 hover:bg-surface-2`}>
            {busy === 'undo' ? <Loader size={12} className="animate-spin" /> : <Undo2 size={12} />}
            {status === 'failed' ? t('card.undoApplied') : t('card.undo')}
          </button>
        )}
      </div>
      {/* T2146: a failed apply keeps its sentence -- "step N may have completed" must
          outlive a reload, and it is the stored one the worker reads the next day. */}
      {status === 'failed' && live?.error && !note && (
        <div className="text-xs text-fg-2 break-words" data-assistant-failed="1">{live.error}</div>
      )}
      {note && <div className="text-xs text-fg-2 break-words" data-assistant-note="1">{note}</div>}
    </div>
  );
}
