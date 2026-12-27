// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyOpenPanel.jsx -- T2436: turn an encrypted copy into an ordinary .zip
// with the key file. Everything happens in this browser; nothing is uploaded.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FileKey, Loader2, PackageOpen } from 'lucide-react';
import CopyFileSteps from './CopyFileSteps';
import { openCopy, readKeyFile } from '../utils/copyKey';
import { saveBlob } from '../utils/saveBlob';

export default function CopyOpenPanel() {
  const { t } = useTranslation('copies');
  const [copies, setCopies] = useState(null);   // the daily copy's attachments are files of their own
  const [key, setKey] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [done, setDone] = useState(false);

  async function open() {
    setBusy(true); setErr(''); setDone(false);
    let target = null;
    try {
      const identity = readKeyFile(await key[0].text());
      if (!identity) { setErr(t('open.noKey')); return; }
      // Straight to the disk where the browser can: a copy may be many gigabytes.
      const folder = copies.length > 1 && window.showDirectoryPicker ? await window.showDirectoryPicker({ mode: 'readwrite' }) : null;
      for (const copy of copies) {
        const name = copy.name.replace(/\.age$/i, '') || 'copy.zip';
        if (folder) target = await (await folder.getFileHandle(name, { create: true })).createWritable();
        else if (copies.length === 1 && window.showSaveFilePicker) target = await (await window.showSaveFilePicker({ suggestedName: name })).createWritable();
        const plain = await openCopy(identity, copy);
        if (target) { await plain.pipeTo(target); target = null; }
        else saveBlob(await new Response(plain).blob(), name);
      }
      setDone(true);
    } catch (x) {
      if (target) await target.abort().catch(() => { /* the picker's file was never written */ });
      if (x?.name !== 'AbortError') setErr(t('open.failed'));
    } finally { setBusy(false); }
  }

  const choose = set => files => { set(files); setDone(false); setErr(''); };

  return (
    <div className="space-y-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg"><PackageOpen size={16} /> {t('open.title')}</h2>
      <p className="text-sm text-fg-2">{t('open.text')}</p>
      <CopyFileSteps multiple copies={copies} copyKey={key} onCopies={choose(setCopies)} onKey={choose(setKey)}
        ids={{ copy: 'copy-open-file', key: 'copy-open-key' }}
        last={{ title: t('open.step'), hint: t('open.stepHint'), button: (
          <button type="button" data-tap disabled={!copies || !key || busy} onClick={open}
            className="inline-flex items-center gap-1.5 h-9 px-3 text-sm font-semibold rounded-lg bg-accent text-accent-fg disabled:opacity-50">
            {busy ? <Loader2 size={16} className="animate-spin" /> : <FileKey size={16} />} {t('open.button')}
          </button>
        ) }} />
      {done && <p className="text-sm text-success">{t('open.done')}</p>}
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
    </div>
  );
}
