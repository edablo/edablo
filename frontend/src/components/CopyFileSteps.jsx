// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyFileSteps.jsx -- T2654: the copy, its key, then the button, as three
// numbered steps. Shared by "Open a copy" and "Restore a copy" on Workspace > My copy.
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Check } from 'lucide-react';
import { btnCls } from './fieldDensity';
import { fileKind } from '../utils/copyKey';

const WRONG = {
  copy: { key: 'steps.copyIsKey', other: 'steps.notCopy' },
  key: { copy: 'steps.keyIsCopy', other: 'open.noKey' },
};

/** Choose the copy or the key (`kind`). A file of the wrong kind is refused at once. */
export function CopyFilePick({ kind, files, multiple = false, next = false, onPick, testId }) {
  const { t } = useTranslation('copies');
  const [err, setErr] = useState('');
  const ref = useRef(null);

  async function choose(e) {
    const chosen = [...(e.target.files || [])];
    e.target.value = '';                          // the same file can be chosen again
    if (!chosen.length) return;
    let wrong = '';
    try {
      const kinds = await Promise.all(chosen.map(fileKind));
      wrong = WRONG[kind][kinds.find(k => k !== kind)] || '';
    } catch { wrong = 'failed'; }                 // the file is gone or cannot be read
    setErr(wrong && t(wrong));
    onPick(wrong ? null : chosen);
  }

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <input ref={ref} type="file" multiple={multiple} accept={kind === 'copy' ? '.age' : '.txt,text/plain'}
          className="hidden" data-testid={testId} onChange={choose} />
        {files && (
          <span className="inline-flex items-start gap-1.5 min-w-0 text-sm text-fg" data-testid={`${testId}-name`}>
            <Check size={16} className="shrink-0 mt-0.5 text-success" />
            <span className="min-w-0 break-all">{files.length > 1 ? t('open.count', { count: files.length }) : files[0].name}</span>
          </span>
        )}
        <button type="button" data-tap onClick={() => ref.current?.click()}
          className={btnCls('form', `text-sm ${next ? 'border-accent! text-fg font-semibold' : ''}`)}>
          {t(files ? 'steps.another' : kind === 'copy' ? 'open.pickCopy' : 'open.pickKey')}
        </button>
      </div>
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
    </div>
  );
}

function Step({ n, title, hint, done, current, children }) {
  const mark = done ? 'border-transparent bg-success-bg text-success'
    : current ? 'border-transparent bg-accent text-accent-fg' : 'border-line text-fg-muted';
  return (
    <li className="flex gap-3" aria-current={current ? 'step' : undefined} data-done={done}>
      <span className={`flex items-center justify-center shrink-0 w-6 h-6 rounded-full border text-xs font-semibold ${mark}`}>
        {n}
      </span>
      <div className="flex-1 min-w-0 space-y-2">
        <div>
          <h3 className={`text-sm font-semibold ${done || current ? 'text-fg' : 'text-fg-2'}`}>{title}</h3>
          <p className="text-sm text-fg-2">{hint}</p>
        </div>
        {children}
      </div>
    </li>
  );
}

/** `last`: {title, hint, button}. The button is the caller's, disabled until both files are there. */
export default function CopyFileSteps({ copies, copyKey, multiple, onCopies, onKey, ids, last }) {
  const { t } = useTranslation('copies');
  const current = !copies ? 1 : !copyKey ? 2 : 3;
  const need = !copies ? (copyKey ? 'steps.needCopy' : 'steps.needBoth') : !copyKey && 'steps.needKey';
  return (
    <ol className="space-y-4">
      <Step n={1} title={t('steps.copy')} hint={t(multiple ? 'steps.copiesHint' : 'steps.copyHint')} done={!!copies} current={current === 1}>
        <CopyFilePick kind="copy" files={copies} multiple={multiple} next={current === 1} onPick={onCopies} testId={ids.copy} />
      </Step>
      <Step n={2} title={t('steps.key')} hint={t('steps.keyHint')} done={!!copyKey} current={current === 2}>
        <CopyFilePick kind="key" files={copyKey} next={current === 2} onPick={onKey} testId={ids.key} />
      </Step>
      <Step n={3} title={last.title} hint={last.hint} done={false} current={current === 3}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {last.button}
          {need && <span className="text-sm text-fg-2" data-testid={`${ids.copy}-need`}>{t(need)}</span>}
        </div>
      </Step>
    </ol>
  );
}
