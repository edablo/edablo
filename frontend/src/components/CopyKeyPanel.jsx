// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyKeyPanel.jsx -- T2436: create the key of "My copy", or replace it.
//
// Two steps on purpose. The key is in use only after the owner has picked the file they
// SAVED and this browser has opened a sample with it: the commonest way to lose a backup
// is a key nobody saved, and that shows up on the day the backup is needed.
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Download, FileKey, KeyRound, Loader2 } from 'lucide-react';
import { apiPost } from '../api/client';
import { btnCls, inputCls } from './fieldDensity';
import { keyFileText, newKey, openSample, readKeyFile } from '../utils/copyKey';
import { saveBlob } from '../utils/saveBlob';

const PRIMARY = 'inline-flex items-center gap-1.5 h-9 px-3 text-sm font-semibold rounded-lg bg-accent text-accent-fg disabled:opacity-50';

export default function CopyKeyPanel({ tenant, needsCode, replacing, onDone, onCancel }) {
  const { t } = useTranslation('copies');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [made, setMade] = useState(null);      // {text, sample}: the key waits for its proof
  const picker = useRef(null);

  const save = text => saveBlob(new Blob([text], { type: 'text/plain' }), `edablo-key-${tenant}.txt`);

  async function create(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr('');
    try {
      const key = await newKey();
      const { sample } = await apiPost('/api/copies/key', { recipient: key.recipient, password, code });
      const text = keyFileText(key, tenant);
      save(text);
      setPassword(''); setCode('');
      setMade({ text, sample });
    } catch (x) { setErr(x?.message || t('failed')); }
    finally { setBusy(false); }
  }

  async function prove(file) {
    if (!file) return;
    setBusy(true); setErr('');
    try {
      const identity = readKeyFile(await file.text());
      const answer = identity && await openSample(identity, made.sample).catch(() => null);
      if (!answer) { setErr(t('key.wrongFile')); return; }
      const r = await apiPost('/api/copies/key/confirm', { answer });
      onDone(r.key);
    } catch (x) { setErr(x?.message || t('failed')); setMade(null); }
    finally { setBusy(false); if (picker.current) picker.current.value = ''; }
  }

  return (
    <div className="space-y-3" data-testid="copy-key-panel">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg">
        <KeyRound size={16} /> {t(replacing ? 'key.replaceTitle' : 'key.title')}
      </h2>
      {made ? (
        <>
          <p className="text-sm text-fg-2">{t('key.proveText', { file: `edablo-key-${tenant}.txt` })}</p>
          <div className="flex flex-wrap items-center gap-2">
            <input ref={picker} type="file" accept=".txt,text/plain" className="hidden" data-testid="copy-key-file"
              onChange={e => prove(e.target.files?.[0])} />
            <button type="button" data-tap className={PRIMARY} disabled={busy} onClick={() => picker.current?.click()}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <FileKey size={16} />} {t('key.pick')}
            </button>
            <button type="button" data-tap className={btnCls('form', 'text-sm')} onClick={() => save(made.text)}>
              <Download size={16} /> {t('key.saveAgain')}
            </button>
          </div>
        </>
      ) : (
        <form onSubmit={create} className="space-y-3">
          <p className="text-sm text-fg-2">{t(replacing ? 'key.replaceText' : 'key.text')}</p>
          <p className="text-sm font-semibold text-warn">{t('key.warning')}</p>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-2xs text-fg-muted">{t('key.password')}
              <input type="password" autoComplete="current-password" value={password} data-testid="copy-key-password"
                onChange={e => setPassword(e.target.value)} className={inputCls('form', 'block mt-1 w-56 text-fg')} />
            </label>
            {needsCode && (
              <label className="text-2xs text-fg-muted">{t('key.code')}
                <input inputMode="numeric" autoComplete="one-time-code" value={code}
                  onChange={e => setCode(e.target.value)} className={inputCls('form', 'block mt-1 w-32 text-fg')} />
              </label>
            )}
            <button type="submit" data-tap className={PRIMARY} disabled={busy || !password || (needsCode && !code)}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <KeyRound size={16} />} {t('key.create')}
            </button>
            {onCancel && <button type="button" data-tap className={btnCls('form', 'text-sm')} onClick={onCancel}>{t('cancel')}</button>}
          </div>
        </form>
      )}
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
    </div>
  );
}
