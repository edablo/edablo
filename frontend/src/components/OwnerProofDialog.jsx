// SPDX-License-Identifier: AGPL-3.0-or-later
// components/OwnerProofDialog.jsx
// T2674, T2713: actions on the account of an owner, a designer or a developer, and a new
// computer for daily copies, ask for the caller's own password, and the
// two-factor code when the caller uses one. The server decides (identity_proof.py);
// this window only collects the answer.
import { useCallback, useState } from 'react';
import { KeyRound, Loader2 } from 'lucide-react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { inputCls } from './fieldDensity';

function OwnerProofDialog({ title, needsCode, run, onDone, onCancel }) {
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const cancel = () => { if (!busy) onCancel(); };
  useEscapeKey(cancel, true);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      onDone(await run({ own_password: password, own_code: code.trim() }));
    } catch (err) {
      // Stays open: a mistyped password is corrected here, not started over.
      setBusy(false);
      setCode('');
      setError(err?.message || 'Action failed');
    }
  };

  return portal(
    <div className="fixed inset-0 z-dialog flex items-center justify-center bg-backdrop" onMouseDown={cancel}>
      <form onSubmit={submit} onMouseDown={e => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={title}
        data-testid="owner-proof" className="w-[380px] max-w-overlay rounded-2xl bg-surface shadow-modal px-5 py-4 space-y-3">
        <h2 className="text-sm font-semibold text-fg flex items-center gap-2">
          <KeyRound size={18} className="text-fg-2" /> {title}
        </h2>
        <p className="text-xs text-fg-2">
          This concerns access to all of your company's data. Confirm that it is you.
        </p>
        <label className="block text-2xs text-fg-muted">Your own password
          <input type="password" autoFocus autoComplete="current-password" value={password}
            onChange={e => setPassword(e.target.value)} className={inputCls('form', 'block mt-1 w-full text-fg')} />
        </label>
        {needsCode && (
          <label className="block text-2xs text-fg-muted">Your two-factor code
            <input autoComplete="one-time-code" value={code}
              onChange={e => setCode(e.target.value)} className={inputCls('form', 'block mt-1 w-full text-fg')} />
          </label>
        )}
        {error && <p role="alert" className="text-xs text-danger">{error}</p>}
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={cancel} disabled={busy}
            className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">Cancel</button>
          <button type="submit" disabled={busy || !password || (needsCode && !code.trim())}
            className="px-3 py-1.5 text-sm rounded-lg bg-fg text-surface disabled:opacity-50 flex items-center gap-1.5">
            {busy && <Loader2 size={14} className="animate-spin" />} Confirm
          </button>
        </div>
      </form>
    </div>,
    document.body
  );
}

/** [prove, dialog]. `prove(needed, title, run)`: without the need it calls run({}) at once;
 *  otherwise it asks, calls run({own_password, own_code}) and resolves with its answer.
 *  Rejects when the person cancels. */
export default function useOwnerProof(needsCode) {
  const [ask, setAsk] = useState(null);
  const prove = useCallback((needed, title, run) => {
    if (!needed) return run({});
    return new Promise((resolve, reject) => {
      setAsk({
        title, run,
        onDone: (res) => { setAsk(null); resolve(res); },
        onCancel: () => { setAsk(null); reject(new Error('Not confirmed: this step was not done')); },
      });
    });
  }, []);
  return [prove, ask && <OwnerProofDialog {...ask} needsCode={needsCode} />];
}
