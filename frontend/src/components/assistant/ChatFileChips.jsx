// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/ChatFileChips.jsx -- T2578: files waiting to go with the next message.
import { Loader, Paperclip, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function ChatFileChips({ files, onRemove, tooMany }) {
  const { t } = useTranslation('assistant');
  if (!files.length) return null;
  return (
    <div className="px-2 pt-2 flex flex-col gap-1 flex-shrink-0 border-t border-line max-h-40 overflow-y-auto" data-assistant-attached={files.length}>
      {files.map(f => (
        <div key={f.key} data-assistant-file={f.error ? 'error' : f.uploading ? 'uploading' : 'ready'}
          className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-surface-2 text-xs text-fg-2 min-w-0">
          {f.uploading ? <Loader size={12} className="animate-spin flex-shrink-0" /> : <Paperclip size={12} className="flex-shrink-0" />}
          <span className="truncate min-w-0" title={f.label}>{f.label}</span>
          {f.uploading && <span className="text-fg-muted flex-shrink-0">{f.pct}%</span>}
          {f.error && <span className="text-danger min-w-0 break-words">{f.error}</span>}
          <button onClick={() => onRemove(f.key)} title={t('files.remove')} aria-label={t('files.remove')} data-tap="1"
            className="ml-auto p-0.5 text-fg-muted hover:text-fg flex-shrink-0"><X size={12} /></button>
        </div>
      ))}
      {tooMany > 0 && <div className="text-xs text-danger">{t('files.tooMany', { max: tooMany })}</div>}
    </div>
  );
}
