// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyOpenPanel.jsx -- T2436: turn an encrypted copy into an ordinary .zip
// with the key file. Everything happens in this browser; nothing is uploaded.
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FileKey, Loader2, PackageOpen } from 'lucide-react';
import { btnCls } from './fieldDensity';
import { openCopy, readKeyFile } from '../utils/copyKey';
import { saveBlob } from '../utils/saveBlob';

export default function CopyOpenPanel() {
  const { t } = useTranslation('copies');
  const [copies, setCopies] = useState(null);   // the daily copy's attachments are files of their own
  const [key, setKey] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [done, setDone] = useState(false);
  const copyRef = useRef(null), keyRef = useRef(null);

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

  const pick = (ref, files, label, accept, set, id, multiple = false) => (
    <>
      <input ref={ref} type="file" accept={accept} multiple={multiple} className="hidden" data-testid={id}
        onChange={e => { set(e.target.files?.length ? [...e.target.files] : null); setDone(false); setErr(''); }} />
      <button type="button" data-tap className={btnCls('form', 'text-sm max-w-xs')} onClick={() => ref.current?.click()}>
        <span className="truncate">{!files ? label : files.length > 1 ? t('open.count', { count: files.length }) : files[0].name}</span>
      </button>
    </>
  );

  return (
    <div className="space-y-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg"><PackageOpen size={16} /> {t('open.title')}</h2>
      <p className="text-sm text-fg-2">{t('open.text')}</p>
      <div className="flex flex-wrap items-center gap-2">
        {pick(copyRef, copies, t('open.pickCopy'), '.age', setCopies, 'copy-open-file', true)}
        {pick(keyRef, key, t('open.pickKey'), '.txt,text/plain', setKey, 'copy-open-key')}
        <button type="button" data-tap disabled={!copies || !key || busy} onClick={open} className={btnCls('form', 'text-sm disabled:opacity-50')}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <FileKey size={16} />} {t('open.button')}
        </button>
      </div>
      {done && <p className="text-sm text-success">{t('open.done')}</p>}
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
    </div>
  );
}
