// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AutomationKeysPanel.jsx — T852: owner-managed automation keys for
// unattended public-link minting (n8n and friends). Lives on the API access
// page next to the T97 Baserow tokens. A key authenticates
//   POST /api/automation/public-links   (header: X-Automation-Key)
// single {rowId} or batch {rowIds:[...]} — the recommended pattern is: mint,
// then WRITE THE RETURNED URL INTO A ROW FIELD (never derive links from row
// data with formulas; the unguessable token IS the security model).
//
// T1743: a key is shown ONCE, at creation. The server stores sha256 + a short
// prefix and has no way to read a key back, so this panel is the only place it
// ever appears -- hence the banner below, which stays until dismissed rather
// than disappearing on the next re-render.

import { useState, useEffect } from 'react';
import { Copy, Check, Ban, Plus, Eye, EyeOff } from 'lucide-react';
import { listAutomationKeys, createAutomationKey, revokeAutomationKey } from '../api/automationKeys';

const box = 'border border-line bg-surface text-fg rounded-lg px-2.5 py-1.5 text-sm focus:outline-none focus:border-edablo';

function KeyValue({ value }) {
  const [show, setShow] = useState(false);
  const [ok, setOk] = useState(false);
  if (!value) return <span className="text-2xs text-fg-faint">revoked</span>;
  return (
    <span className="inline-flex items-center gap-1.5 min-w-0">
      <code className="text-2xs text-fg-2 truncate max-w-[220px]">
        {show ? value : value.slice(0, 10) + '…'}
      </code>
      <button type="button" onClick={() => setShow(s => !s)} title={show ? 'Hide' : 'Reveal'}
              className="text-fg-faint hover:text-fg">{show ? <EyeOff size={12} /> : <Eye size={12} />}</button>
      <button type="button" title="Copy key"
        onClick={() => { navigator.clipboard?.writeText(value).then(() => { setOk(true); setTimeout(() => setOk(false), 1500); }); }}
        className="text-fg-faint hover:text-fg">{ok ? <Check size={12} className="text-green-600" /> : <Copy size={12} />}</button>
    </span>
  );
}

export default function AutomationKeysPanel() {
  const [keys, setKeys]   = useState([]);
  const [label, setLabel] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy]   = useState(false);
  // The freshly minted key. Held here because nothing can re-fetch it.
  const [fresh, setFresh] = useState(null);

  const reload = () => listAutomationKeys().then(d => setKeys(d.keys || [])).catch(() => setKeys([]));
  useEffect(() => { reload(); }, []);

  const create = async () => {
    setError(''); setBusy(true);
    try {
      const made = await createAutomationKey(label.trim() || undefined);
      setFresh(made || null);
      setLabel('');
      reload();
    } catch (err) {
      setError(err?.message || 'Could not create the key.');
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (id) => {
    try { await revokeAutomationKey(id); reload(); } catch { /* list shows truth */ }
  };

  const fmt = (iso) => iso ? new Date(iso).toLocaleString() : '—';

  return (
    <div className="space-y-3">
      <p className="text-xs text-fg-2 leading-snug">
        Automation keys let n8n (or any workflow) mint public form links without a
        browser session: <code className="text-2xs">POST /api/automation/public-links</code> with
        the <code className="text-2xs">X-Automation-Key</code> header — single
        (<code className="text-2xs">rowId</code>) or batch
        (<code className="text-2xs">rowIds</code>, one link per row). Write the returned URL
        into a row field; never build links with formulas — the random token is the security.
      </p>

      <div className="flex items-center gap-2">
        <input className={`${box} flex-1 min-w-0`} placeholder="Key label (e.g. n8n contract renewals)"
               value={label} onChange={e => setLabel(e.target.value)} maxLength={120} />
        <button type="button" onClick={create} disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-accent text-accent-fg text-xs font-semibold px-3 py-2 disabled:opacity-60">
          <Plus size={14} /> Create key
        </button>
      </div>
      {error && <div className="text-xs text-red-500">{error}</div>}

      {fresh?.key && (
        <div className="rounded-lg border border-line bg-accent-tint/30 px-2.5 py-2 space-y-1">
          <div className="text-xs font-semibold text-fg">
            Copy this key now — it is not shown again
          </div>
          <div className="text-2xs text-fg-2">
            The panel stores only a hash, so there is no way to reveal it later. Lost it? Revoke and create a new one.
          </div>
          <div className="flex items-center gap-2">
            <KeyValue value={fresh.key} />
            <button type="button" onClick={() => setFresh(null)}
                    className="text-2xs text-fg-faint hover:text-fg border border-line rounded-lg px-2 py-0.5">
              Done
            </button>
          </div>
        </div>
      )}

      {!keys.length && <div className="text-xs text-fg-faint">No keys yet.</div>}
      <div className="space-y-1.5">
        {keys.map(k => (
          <div key={k.id} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
            <div className="min-w-0 flex-1">
              <div className="text-xs text-fg truncate">{k.label || `Key #${k.id}`}</div>
              <div className="text-2xs text-fg-faint">
                {k.revoked ? 'revoked' : 'active'} · created {fmt(k.createdAt)} · last used {fmt(k.lastUsedAt)}
              </div>
            </div>
            <code className="text-2xs text-fg-faint truncate max-w-[160px]">
              {k.revoked ? 'revoked' : `${k.keyPrefix || ''}…`}
            </code>
            {!k.revoked && (
              <button type="button" title="Revoke" onClick={() => revoke(k.id)}
                      className="inline-flex items-center gap-1 text-xs text-red-500 border border-line rounded-lg px-2 py-1 hover:bg-danger-bg">
                <Ban size={12} /> Revoke
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
