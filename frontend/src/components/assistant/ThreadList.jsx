// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/ThreadList.jsx -- T2108: "History" -- the user's own
// conversations in this workspace (the server scopes the list; T2107).
import { useEffect, useState } from 'react';
import { Trash2, Loader } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { listThreads, deleteThread } from '../../api/assistant';
import { fmtWhen } from '../AiProposalBits';
import { refusalText } from './assistantState';
import ConfirmDialog from '../ConfirmDialog';

export default function ThreadList({ mode, currentId, onOpen, onDeleted }) {
  const { t } = useTranslation('assistant');
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState('');
  const [askDel, setAskDel] = useState(null);   // T2150 (Ś-10): the row waiting for a yes; the server deletes its messages at once

  useEffect(() => {
    let alive = true;
    listThreads(mode).then(r => { if (alive) setRows(r); })
      .catch(e => { if (alive) { setErr(refusalText(e)); setRows([]); } });
    return () => { alive = false; };
  }, [mode]);

  const remove = async (id) => {
    try {
      await deleteThread(id);
      setRows(r => r.filter(x => x.id !== id));
      onDeleted?.(id);
    } catch (e) { setErr(refusalText(e)); }
  };

  if (rows == null) {
    return <div className="flex items-center gap-2 text-sm text-fg-muted p-3"><Loader size={14} className="animate-spin" /> {t('thread.loading')}</div>;
  }
  return (
    <div className="flex-1 min-h-0 overflow-y-auto py-1" data-assistant-history="1">
      {err && <div className="text-sm text-danger px-3 py-2">{err}</div>}
      {!err && rows.length === 0 && <div className="text-sm text-fg-muted px-3 py-4">{t('thread.empty')}</div>}
      {rows.map(row => (
        <div key={row.id} className={'group flex items-center gap-2 px-3 py-2 hover:bg-surface-2 '
          + (row.id === currentId ? 'border-l-2 border-accent' : 'border-l-2 border-transparent')}>
          <button onClick={() => onOpen(row.id)} data-tap="1" className="flex-1 min-w-0 text-left">
            <div className="text-sm text-fg truncate">{row.title || t('thread.untitled')}</div>
            <div className="text-xs text-fg-muted">{fmtWhen(row.updated_at)}</div>
          </button>
          <button onClick={() => setAskDel(row)} title={t('thread.delete')} data-tap="1"
            className="p-1 rounded-lg text-fg-muted hover:text-danger hover:bg-surface flex-shrink-0">
            <Trash2 size={14} />
          </button>
        </div>
      ))}
      {askDel && (
        <ConfirmDialog
          message={t('thread.confirmMessage', { title: askDel.title || t('thread.untitled') })}
          confirmLabel={t('thread.confirmLabel')}
          onCancel={() => setAskDel(null)}
          onConfirm={() => { const id = askDel.id; setAskDel(null); remove(id); }}
        />
      )}
    </div>
  );
}
