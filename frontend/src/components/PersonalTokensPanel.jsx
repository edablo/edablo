// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PersonalTokensPanel.jsx — T2100: the tenant's personal access
// tokens (PAT, T1840; `designer` scope T2072) with a ONE-CLICK Revoke. That one
// click was the maintainer's condition for letting a designer token live without an
// expiry: it is the only defence on a leak, so it must not need the server CLI.
// Minting stays on the CLI (edablo-pat mint) -- the plaintext is shown once and
// a panel would be one more place it could be left on screen. Revocation is
// checked on every request, so the token answers 401 from the next call on.

import { useState, useEffect } from 'react';
import { Ban } from 'lucide-react';
import { listPersonalTokens, revokePersonalToken } from '../api/personalTokens';

const fmt = (iso) => iso ? new Date(iso).toLocaleString() : '—';

export default function PersonalTokensPanel() {
  const [tokens, setTokens] = useState(null);
  const [error, setError]   = useState('');
  const [busyId, setBusyId] = useState(null);

  const reload = () => listPersonalTokens()
    .then(d => { setTokens(d.tokens || []); setError(''); })
    .catch(e => { setTokens([]); setError(e?.message || 'Could not load tokens.'); });
  useEffect(() => { reload(); }, []);

  const revoke = async (id) => {
    setBusyId(id); setError('');
    try { await revokePersonalToken(id); }
    catch (e) { setError(e?.message || 'Could not revoke the token.'); }
    finally { setBusyId(null); reload(); }
  };

  return (
    <div className="space-y-3">
      <p className="text-xs text-fg-2 leading-snug">
        Personal tokens let an assistant connector act as a person: a <b>data</b> token reads and
        writes records with that person&apos;s role, a <b>designer</b> token can also build tables
        and pages through proposals. Revoke takes effect on the token&apos;s next request.
      </p>
      {error && <div className="text-xs text-danger">{error}</div>}
      {tokens && !tokens.length && <div className="text-xs text-fg-faint">No personal tokens.</div>}
      <div className="space-y-1.5">
        {(tokens || []).map(t => (
          <div key={t.id} data-pat-id={t.id}
               className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
            <div className="min-w-0 flex-1">
              <div className="text-xs text-fg truncate">
                {t.name || t.id} <span className="text-fg-faint">· {t.login} · {t.scope || 'data'}</span>
              </div>
              <div className="text-2xs text-fg-faint">
                <span data-pat-state>{t.state}</span> · id {t.id} · created {fmt(t.created_at)}
                {' '}· last used {fmt(t.last_used_at)}
                {t.expires_at ? ` · expires ${fmt(t.expires_at)}` : ' · no expiry'}
              </div>
            </div>
            {t.state !== 'revoked' && (
              <button type="button" title="Revoke" disabled={busyId === t.id}
                      onClick={() => revoke(t.id)}
                      className="inline-flex items-center gap-1 text-xs text-danger border border-line rounded-lg px-2 py-1 hover:bg-danger-bg disabled:opacity-60">
                <Ban size={12} /> Revoke
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
