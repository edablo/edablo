// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/DownloadCard.jsx -- T2580: a file the assistant offers: the PDF of a
// record, or a table as Excel, CSV or PDF. The person presses the button; the server makes the
// file then, with this person's rights. A PDF opens in the panel's own preview (print or save).
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Download, Loader, Printer } from 'lucide-react';
import { getChatDownload } from '../../api/assistant';
import { saveFile } from '../../api/baserow';
import PdfPreviewModal from '../PdfPreviewModal';
import useOpenRecordLink from './useOpenRecordLink';
import { RecordLink } from './DataProposalCard';

const NAMES = { pdf: 'PDF', csv: 'CSV', xlsx: 'Excel' };

export default function DownloadCard({ shown, onNavigate }) {
  const { t } = useTranslation('assistant');
  const openRec = useOpenRecordLink();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [preview, setPreview] = useState(null);   // {blob, filename}
  const pdf = shown.format === 'pdf';
  const Icon = busy ? Loader : pdf ? Printer : Download;

  const open = (e, link) => {
    if (!openRec(link)) return;
    e.preventDefault();
    onNavigate?.();
  };
  const get = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const file = await getChatDownload(shown.ref, `${shown.table}.${shown.format}`);
      if (file && pdf) setPreview(file);
      else if (file) saveFile(file);
    } catch (e) {
      setError(e?.message || t('card.generic'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-assistant-download={shown.format} style={{ maxWidth: '92%' }}
         className="border border-line rounded-xl bg-surface px-3 py-2.5 flex flex-col gap-2">
      <div className="text-xs text-fg-2 break-words">
        {shown.table}
        {shown.record != null && <> · <RecordLink link={shown.link} name={shown.record} open={open} /></>}
        {shown.layout && <span> · {shown.layout}</span>}
        {shown.count != null && <span data-assistant-download-count={shown.count}> · {t('card.fileRecords', { count: shown.count })}</span>}
      </div>
      <div className="flex items-center gap-2 flex-wrap">
        <button type="button" onClick={get} disabled={busy} data-tap="1" data-assistant-download-get="1"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line text-xs font-medium text-fg hover:bg-surface-2 disabled:opacity-50">
          <Icon size={14} className={busy ? 'animate-spin' : ''} />
          {t(pdf ? 'card.filePdf' : 'card.fileGet', { format: NAMES[shown.format] || shown.format })}
        </button>
        <span className="text-xs text-fg-muted">{t('card.fileYours')}</span>
      </div>
      {error && <div role="alert" data-assistant-download-error="1" className="text-xs text-danger break-words">{error}</div>}
      {preview && <PdfPreviewModal blob={preview.blob} filename={preview.filename} onClose={() => setPreview(null)} />}
    </div>
  );
}
