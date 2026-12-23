// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CustomersPanel.jsx — Customers > roster + add customer + lifecycle.  (T83-S1 read, S2 add, S3 lifecycle)
// The EDABLO owner's view of the customer roster: registry/lifecycle fields ONLY
// (name, subdomain, status, base usage). NO business data ever crosses this
// boundary, and there is deliberately no "open" / "log in as" affordance --
// management is lifecycle + provisioning, customer debugging is the beta channel
// (T84), break-glass is SSH/psql.
//
// T83-S2: "Add customer" provisions a NEW tenant from here (owner-EDABLO gated).
// The new customer-owner activates their account and sets their OWN password via a
// one-time invite link -- the EDABLO owner never sets or sees it (privacy boundary).
// Suspend / activate (reversible lifecycle flag -- no data ever deleted) and the
// per-customer base limit live in the Actions column (T83-S3).
//
// T1063: the Alerts column says WHERE this customer's automation-failure mails go.
// An explicit address is shown in full (the EDABLO owner typed it); the owner
// fallback it would hand back to is fetched only when the editor opens and arrives
// MASKED -- the customer's own address is theirs, not ours to display. Naming the
// fallback is the point: it used to be an alphabetical tie-break nobody could see,
// which is how a dead address quietly owned a tenant's alerts (T1059).
import { useEffect, useState } from 'react';
import portal from '../utils/portal';
import {
  Building2, Loader2, CheckCircle2, PauseCircle, PlayCircle, RefreshCw,
  Plus, Pencil, X, Link2, Copy, Check, KeyRound, Mail, Bell,
} from 'lucide-react';
import { apiGet, apiPost } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';
import { rootDomain } from '../utils/rootDomain';
import CustomerUsageCell from './CustomerUsageCell';   // T723 S7
import CustomerLimitsModal from './CustomerLimitsModal';   // T2273
import { uiLang } from '../i18n';

// Name, subdomain and status: display only (T2276: the modal opens from the Edit button in Actions).
const IdentityCells = ({ c, domain }) => (
  <>
    <td className="py-3 pr-6 whitespace-nowrap">
      <div className="font-medium">{c.name || c.tenant_id}</div>
      <div className="text-xs" style={{ color: 'var(--fg-faint)' }}>{c.tenant_id}</div>
    </td>
    <td className="py-3 pr-6 whitespace-nowrap">
      {c.subdomain
        ? <span className="font-mono text-xs">{c.subdomain}.{domain}</span>
        : <span className="text-xs" style={{ color: 'var(--fg-faint)' }}>—</span>}
    </td>
    <td className="py-3 pr-6 whitespace-nowrap">
      {c.active
        ? <span className="inline-flex items-center gap-1 text-xs" style={{ color: '#15803d' }}><CheckCircle2 size={12} /> Active</span>
        : <span className="inline-flex items-center gap-1 text-xs" style={{ color: 'var(--fg-muted)' }}><PauseCircle size={12} /> Suspended</span>}
    </td>
  </>
);

export default function CustomersPanel() {
  const [rows, setRows]     = useState(null);   // null = loading
  // T2358: the domain companies live under comes from the server (a self-hosted
  // installation has its own); the old literal stays as the answer of an older backend.
  const [domain, setDomain] = useState(rootDomain());
  const [err, setErr]       = useState('');
  const [busy, setBusy]     = useState(false);
  const [adding, setAdding] = useState(false);  // T83-S2: add-customer modal open
  const [invite, setInvite] = useState(null);   // T83-S2: {subdomain, token, email} after create
  const [pendingId, setPendingId] = useState('');  // T83-S3: tenant_id with an in-flight lifecycle action
  const [confirmId, setConfirmId] = useState('');  // T83-S3: tenant_id awaiting suspend confirmation
  const [confirmResetId, setConfirmResetId] = useState('');  // T83-S4: tenant_id awaiting send-reset confirmation
  const [notice, setNotice] = useState('');
  const [limitsFor, setLimitsFor] = useState(null);   // T2273: customer whose plan + limits are open
  const [alertEditId, setAlertEditId] = useState('');   // T1063: row being edited
  const [alertDraft, setAlertDraft]   = useState('');
  const [alertInfo, setAlertInfo]     = useState(null); // {fallback_masked, owner_count}
  const [alertErr, setAlertErr]       = useState('');
  const [alertBusy, setAlertBusy]     = useState(false);        // T83-S4: "reset link e-mailed to c***@..." 

  const load = async () => {
    setBusy(true); setErr('');
    try {
      const data = await apiGet('/api/customers');
      setRows(Array.isArray(data?.customers) ? data.customers : []);
      if (data?.domain) setDomain(data.domain);
    } catch (e) {
      setErr('Could not load customers.');
      setRows([]);
    } finally {
      setBusy(false);
    }
  };

  // ── T83-S3: lifecycle mutations (suspend / activate + base limit) ──────────
  // Optimistic: patch the local row immediately and show a row-level spinner via
  // pendingId; on failure surface an error and reload so the table never lies.
  const patchRow = (tid, patch) =>
    setRows(rs => (rs || []).map(r => (r.tenant_id === tid ? { ...r, ...patch } : r)));

  const updateActive = async (c, active) => {
    setConfirmId(''); setErr(''); setPendingId(c.tenant_id);
    try {
      await apiPost('/api/customers/active', { tenant_id: c.tenant_id, active });
      patchRow(c.tenant_id, { active });
    } catch {
      setErr('Could not update status.');
      load();
    } finally {
      setPendingId('');
    }
  };

  // ── T83-S4: privacy-preserving recovery ────────────────────────────────────
  // The reset link is e-mailed STRAIGHT to the customer's owner (resolved server-
  // side from THEIR users table -- we never name the recipient, or we could just
  // name ourselves). The response carries no token: a link the EDABLO owner can
  // read would be a login-as-customer path, which is exactly what T83 removes.
  const sendReset = async (c) => {
    setConfirmResetId(''); setErr(''); setNotice(''); setPendingId(c.tenant_id);
    try {
      const res = await apiPost('/api/customers/send-reset', { tenant_id: c.tenant_id, lang: uiLang() });
      const to = (res?.recipients || []).join(', ');
      setNotice(`Reset link e-mailed to ${to || 'the customer\u2019s owner'} — you never see the link.`);
    } catch {
      setErr('Could not send the reset e-mail. Check the mail channel and try again.');
    } finally {
      setPendingId('');
    }
  };

  // ── T1063: who receives this customer's automation alerts ────────────
  // The fallback is fetched lazily: it costs a read of the CUSTOMER'S user table, which
  // the roster should not pay for on every load just to render a column.
  const openAlertEditor = async (c) => {
    setAlertEditId(c.tenant_id); setAlertDraft(c.alert_recipient || '');
    setAlertErr(''); setAlertInfo(null); setNotice('');
    try {
      setAlertInfo(await apiGet('/api/customers/alert-recipient?tenant_id='
                                + encodeURIComponent(c.tenant_id)));
    } catch {
      setAlertInfo(null);   // the editor still works, we just cannot name the fallback
    }
  };

  const saveAlertRecipient = async (c, email) => {
    setAlertErr(''); setAlertBusy(true);
    try {
      const res = await apiPost('/api/customers/alert-recipient',
                                { tenant_id: c.tenant_id, email });
      patchRow(c.tenant_id, { alert_recipient: res?.recipient || '' });
      setAlertEditId('');
      setNotice(res?.recipient
        ? `Automation alerts for ${c.name || c.tenant_id} now go to ${res.recipient}.`
        : `Automation alerts for ${c.name || c.tenant_id} follow the owner again.`);
    } catch (e) {
      setAlertErr(e?.detail || 'Could not save the recipient.');
    } finally {
      setAlertBusy(false);
    }
  };

  useEffect(() => { load(); }, []);
  if (rows === null) {
    return (
      <div className="flex items-center justify-center py-10" style={{ color: 'var(--fg-faint)' }}>
        <Loader2 size={18} className="animate-spin" />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>
          {rows.length} {rows.length === 1 ? 'customer' : 'customers'} · registry &amp; lifecycle only — no business data
        </p>
        <div className="flex items-center gap-2 flex-shrink-0">
          <button onClick={() => setAdding(true)}
            className="flex items-center gap-1 text-xs rounded-lg px-2.5 py-1 font-medium text-accent-fg transition hover:brightness-95"
            style={{ background: 'var(--accent)' }}
            title="Add a new customer">
            <Plus size={14} /> Add customer
          </button>
          <button onClick={load} disabled={busy}
            className="flex items-center gap-1 text-xs rounded-lg px-2 py-1 transition-colors"
            style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
            title="Refresh">
            {busy ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />} Refresh
          </button>
        </div>
      </div>

      {err && <p className="text-xs" style={{ color: '#dc2626' }}>{err}</p>}
      {notice && (
        <p className="text-xs inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5"
           style={{ color: 'var(--fg-muted)', background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
          <CheckCircle2 size={14} style={{ color: 'var(--accent)' }} /> {notice}
        </p>
      )}

      {rows.length === 0 && !err ? (
        <div className="flex flex-col items-center gap-2 py-10 text-center" style={{ color: 'var(--fg-faint)' }}>
          <Building2 size={30} style={{ opacity: 0.3 }} />
          <p className="text-sm">No customers yet.</p>
        </div>
      ) : rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm" style={{ color: 'var(--fg)' }}>
            <thead>
              <tr className="text-left" style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--line)' }}>
                {['Customer', 'Subdomain', 'Status', 'Bases', 'Plan & limits', 'Alerts'].map(h => (
                  <th key={h} className="font-medium py-2.5 pr-6 whitespace-nowrap">{h}</th>))}
                <th className="font-medium py-2.5 pl-4 text-right whitespace-nowrap">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y" style={{ borderColor: 'var(--line)' }}>
              {rows.map(c => (
                <tr key={c.tenant_id}>
                  <IdentityCells c={c} domain={domain} />
                  <td className="py-3 pr-6 whitespace-nowrap">
                    <span className="text-xs tabular-nums" style={{ color: 'var(--fg-muted)' }}>
                      {c.base_count} / {c.max_databases}
                    </span>
                  </td>
                  <td className="py-3 pr-6"><CustomerUsageCell customer={c} /></td>
                  <td className="py-3 pr-6">
                    {alertEditId === c.tenant_id ? (
                      <div className="flex flex-col gap-1 min-w-[15rem]">
                        <div className="flex items-center gap-1.5">
                          <input
                            autoFocus
                            value={alertDraft}
                            onChange={e => { setAlertDraft(e.target.value); setAlertErr(''); }}
                            onKeyDown={e => {
                              const v = alertDraft.trim();
                              if (e.key === 'Enter' && (!v || _EMAIL_RE.test(v))) saveAlertRecipient(c, v);
                              if (e.key === 'Escape') setAlertEditId('');
                            }}
                            placeholder="alerts@example.org"
                            className="flex-1 px-2 py-1 text-xs rounded-lg outline-none bg-canvas font-mono"
                            style={_inputStyle} />
                          <button onClick={() => saveAlertRecipient(c, alertDraft.trim())}
                            disabled={alertBusy || (!!alertDraft.trim() && !_EMAIL_RE.test(alertDraft.trim()))}
                            className="p-1 rounded-lg text-accent-fg transition hover:brightness-95 disabled:opacity-30"
                            style={{ background: 'var(--accent)' }}
                            title="Save recipient">
                            {alertBusy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
                          </button>
                          <button onClick={() => setAlertEditId('')}
                            className="p-1 rounded-lg transition-colors hover:bg-surface-2"
                            style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
                            title="Cancel">
                            <X size={14} />
                          </button>
                        </div>
                        {alertErr ? (
                          <span className="text-xs" style={{ color: '#dc2626' }}>{alertErr}</span>
                        ) : (
                          <button onClick={() => saveAlertRecipient(c, '')}
                            disabled={alertBusy || !c.alert_recipient}
                            className="text-xs text-left disabled:opacity-60"
                            style={{ color: 'var(--fg-faint)' }}>
                            {alertInfo?.fallback_masked
                              ? `Use the owner instead (${alertInfo.fallback_masked}${alertInfo.owner_count > 1 ? `, first of ${alertInfo.owner_count} \u2014 alphabetical` : ''})`
                              : 'Use the owner instead (no active owner on this customer)'}
                          </button>
                        )}
                      </div>
                    ) : (
                      <button onClick={() => openAlertEditor(c)}
                        className="inline-flex items-center gap-1.5 text-xs rounded-lg px-1.5 py-1 transition-colors hover:bg-surface-2"
                        title="Where this customer's automation-failure alerts are sent">
                        <Bell size={12} style={{ color: 'var(--fg-faint)' }} />
                        {c.alert_recipient
                          ? <span className="font-mono" style={{ color: 'var(--fg-muted)' }}>{c.alert_recipient}</span>
                          : <span style={{ color: 'var(--fg-faint)' }}>owner (default)</span>}
                      </button>
                    )}
                  </td>
                  <td className="py-3 pl-6 text-right whitespace-nowrap">
                    {pendingId === c.tenant_id ? (
                      <Loader2 size={14} className="animate-spin inline-block" style={{ color: 'var(--fg-faint)' }} />
                    ) : confirmResetId === c.tenant_id ? (
                      <span className="inline-flex items-center gap-1.5">
                        <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>E-mail a reset link to the owner?</span>
                        <button onClick={() => sendReset(c)}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 font-medium text-accent-fg transition hover:brightness-95"
                          style={{ background: 'var(--accent)' }}>
                          <Mail size={14} /> Send
                        </button>
                        <button onClick={() => setConfirmResetId('')}
                          className="text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}>
                          Cancel
                        </button>
                      </span>
                    ) : confirmId === c.tenant_id ? (
                      <span className="inline-flex items-center gap-1.5">
                        <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>Suspend?</span>
                        <button onClick={() => updateActive(c, false)}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 font-medium text-white transition hover:brightness-95"
                          style={{ background: '#dc2626' }}>
                          <PauseCircle size={14} /> Suspend
                        </button>
                        <button onClick={() => setConfirmId('')}
                          className="text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}>
                          Cancel
                        </button>
                      </span>
                    ) : c.active ? (
                      <span className="inline-flex items-center gap-1.5">
                        <button onClick={() => setLimitsFor(c)} data-testid={`customer-edit-${c.tenant_id}`}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
                          title="Plan and limits">
                          <Pencil size={14} /> Edit
                        </button>
                        {/* T83-S4: recovery WITHOUT ever seeing the link -- it is mailed
                            straight to the customer's owner. No link is shown here on
                            purpose: a link you can read is a login-as-customer path. */}
                        <button onClick={() => { setNotice(''); setConfirmResetId(c.tenant_id); }}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
                          title="E-mail a password-reset link to this customer's owner (you never see the link)">
                          <KeyRound size={14} /> Send reset link
                        </button>
                        <button onClick={() => setConfirmId(c.tenant_id)}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
                          title="Suspend this customer">
                          <PauseCircle size={14} /> Suspend
                        </button>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5">
                        <button onClick={() => setLimitsFor(c)} data-testid={`customer-edit-${c.tenant_id}`}
                          className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 transition-colors hover:bg-surface-2"
                          style={{ color: 'var(--fg-muted)', border: '1px solid var(--line)' }}
                          title="Plan and limits">
                          <Pencil size={14} /> Edit
                        </button>
                        <button onClick={() => updateActive(c, true)}
                        className="inline-flex items-center gap-1 text-xs rounded-lg px-2 py-1 font-medium text-accent-fg transition hover:brightness-95"
                        style={{ background: 'var(--accent)' }}
                        title="Reactivate this customer">
                        <PlayCircle size={14} /> Activate
                      </button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {adding && (
        <AddCustomerModal
          domain={domain}
          onClose={() => setAdding(false)}
          onCreated={(res) => {
            setAdding(false);
            setInvite({ subdomain: res?.subdomain, token: res?.inviteToken, inviteUrl: res?.inviteUrl,
                        email: res?.owner_email, emailed: !!res?.emailed });
            load();
          }}
        />
      )}
      {limitsFor && (
        <CustomerLimitsModal customer={limitsFor} onClose={() => setLimitsFor(null)} onSaved={load} />
      )}
      {invite && <CustomerInviteModal {...invite} domain={domain} onClose={() => setInvite(null)} />}
    </div>
  );
}

// \u2500\u2500 T83-S2: provision a new customer tenant \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
const _inputCls = 'w-full px-3 py-2 text-sm rounded-lg outline-none bg-canvas';
const _inputStyle = { border: '1px solid var(--line)', color: 'var(--fg)' };
const _EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
// The languages the provisioning core can seed starter role labels in. Mirrors
// backend/roles_pool.py::_STARTER_LABELS_BY_LANG -- anything else falls back to
// English there, so this list is the honest set rather than every UI language.
const STARTER_LANGUAGES = [
  { code: 'en', label: 'English' },
  { code: 'pl', label: 'Polski' },
  { code: 'de', label: 'Deutsch' },
  { code: 'es', label: 'Español' },
  { code: 'it', label: 'Italiano' },
];

const AddCustomerModal = ({ onClose, onCreated, domain }) => {
  useEscapeKey(onClose, true);
  const [name, setName]           = useState('');
  const [subdomain, setSubdomain] = useState('');
  const [email, setEmail]         = useState('');
  const [maxDb, setMaxDb]         = useState(1);
  const [language, setLanguage]   = useState('en');
  const [busy, setBusy]           = useState(false);
  const [err, setErr]             = useState('');

  const slug    = subdomain.toLowerCase().replace(/[^a-z0-9_-]/g, '');
  const emailOk = _EMAIL_RE.test(email.trim());
  const canSubmit = name.trim().length >= 2 && slug.length >= 2 && emailOk && !busy;

  const submit = async () => {
    if (!canSubmit) return;
    setBusy(true); setErr('');
    try {
      const res = await apiPost('/api/customers', {
        name: name.trim(),
        subdomain: slug,
        owner_email: email.trim(),
        owner_name: '',
        language,
        lang: uiLang(),
        max_databases: Math.max(1, parseInt(maxDb, 10) || 1),
      });
      onCreated(res);   // unmounts this modal
    } catch (e) {
      setErr(e?.message || 'Could not create the customer.');
      setBusy(false);
    }
  };

  const onEnter = (e) => { if (e.key === 'Enter') submit(); };

  return portal(
    <div className="fixed inset-0 z-[300] flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.35)' }} onMouseDown={() => !busy && onClose()}>
      <div className="w-[460px] max-w-overlay rounded-2xl shadow-modal"
           style={{ background: 'var(--surface)', color: 'var(--fg)' }}
           onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3" style={{ borderBottom: '1px solid var(--line)' }}>
          <div className="flex items-center gap-2">
            <Building2 size={16} style={{ color: 'var(--accent)' }} />
            <h3 className="text-sm font-medium">Add customer</h3>
          </div>
          <button onClick={onClose} aria-label="Close"
            className="p-1.5 rounded-lg transition-colors hover:bg-surface-2" style={{ color: 'var(--fg-muted)' }}>
            <X size={16} />
          </button>
        </div>

        <div className="px-5 py-4 space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: 'var(--fg-muted)' }}>Company / customer name</label>
            <input autoFocus value={name} onChange={e => setName(e.target.value)} onKeyDown={onEnter}
              className={_inputCls} style={_inputStyle} placeholder="Acme Sp. z o.o." />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: 'var(--fg-muted)' }}>Subdomain</label>
            <div className="flex items-stretch">
              <input value={subdomain} onChange={e => setSubdomain(e.target.value)} onKeyDown={onEnter}
                className="flex-1 px-3 py-2 text-sm rounded-l-lg outline-none font-mono bg-canvas"
                style={_inputStyle} placeholder="acme" />
              <span className="inline-flex items-center px-3 text-xs font-mono rounded-r-lg bg-surface-2"
                style={{ border: '1px solid var(--line)', borderLeft: 'none', color: 'var(--fg-muted)' }}>
                .{domain}
              </span>
            </div>
            <p className="text-xs mt-1" style={{ color: 'var(--fg-faint)' }}>
              Reachable at <span className="font-mono">{slug || '\u2026'}.{domain}</span>
            </p>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: 'var(--fg-muted)' }}>Owner email</label>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} onKeyDown={onEnter}
              className={_inputCls} style={_inputStyle} placeholder="owner@example.org" />
          </div>
          {/* T1739: the provisioning core seeds the four starter role labels in the
              customer's language (T34) -- until now nothing passed it, so every
              customer inherited Northwind's English "Technician / Office / Manager / HR".
              Labels are tenant DATA, so this only picks the seed; the owner renames
              them any time. */}
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: 'var(--fg-muted)' }}>Language</label>
            <select value={language} onChange={e => setLanguage(e.target.value)}
              className={_inputCls} style={_inputStyle}>
              {STARTER_LANGUAGES.map(l => <option key={l.code} value={l.code}>{l.label}</option>)}
            </select>
            <p className="text-xs mt-1" style={{ color: 'var(--fg-faint)' }}>
              Seeds the starter role names — the owner can rename them later.
            </p>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: 'var(--fg-muted)' }}>Database limit</label>
            <input type="number" min={1} value={maxDb} onChange={e => setMaxDb(e.target.value)} onKeyDown={onEnter}
              className="w-28 px-3 py-2 text-sm rounded-lg outline-none bg-canvas" style={_inputStyle} />
          </div>

          <p className="text-xs leading-relaxed rounded-lg px-3 py-2 bg-surface-2" style={{ color: 'var(--fg-muted)' }}>
            No password is set here. The owner activates their account and chooses
            their own password through a one-time link — you never see or set it.
          </p>

          {err && <p className="text-xs" style={{ color: '#dc2626' }}>{err}</p>}
        </div>

        <div className="flex items-center justify-end gap-2 px-5 py-3" style={{ borderTop: '1px solid var(--line)' }}>
          <button onClick={onClose} className="px-3 py-1.5 text-xs rounded-lg transition-colors hover:bg-surface-2"
            style={{ color: 'var(--fg-muted)' }}>Cancel</button>
          <button onClick={submit} disabled={!canSubmit}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg font-medium text-accent-fg transition hover:brightness-95 disabled:opacity-50 disabled:cursor-not-allowed"
            style={{ background: 'var(--accent)' }}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}
            Create customer
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

const CustomerInviteModal = ({ subdomain, token, inviteUrl, email, emailed, domain, onClose }) => {
  useEscapeKey(onClose, true);
  const [copied, setCopied] = useState(false);
  const host = `${subdomain}.${domain}${window.location.port ? ':' + window.location.port : ''}`;
  // T1739: prefer the registry-built link the backend returns (the same string the
  // invite mail carries), so the copied link and the mailed one can never disagree.
  // The local guess stays as the fallback and keeps working for a registry row
  // without a subdomain, where mailer.invite_url honestly returns "".
  const url  = inviteUrl || (token ? `${window.location.protocol}//${host}/panel/invite/${token}` : '');

  const copy = async () => {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch { /* clipboard blocked -- user can select manually */ }
  };

  return portal(
    <div className="fixed inset-0 z-[300] flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.35)' }} onMouseDown={onClose}>
      <div className="w-[480px] max-w-overlay rounded-2xl shadow-modal"
           style={{ background: 'var(--surface)', color: 'var(--fg)' }}
           onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3" style={{ borderBottom: '1px solid var(--line)' }}>
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} style={{ color: '#15803d' }} />
            <h3 className="text-sm font-medium">Customer created</h3>
          </div>
          <button onClick={onClose} aria-label="Close"
            className="p-1.5 rounded-lg transition-colors hover:bg-surface-2" style={{ color: 'var(--fg-muted)' }}>
            <X size={16} />
          </button>
        </div>

        <div className="px-5 py-4 space-y-3">
          <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>
            <span className="font-mono">{host}</span> is ready
            {email && <> · owner <span className="font-mono">{email}</span></>}.
          </p>

          {token ? (
            <>
              <label className="flex items-center gap-1.5 text-xs font-medium" style={{ color: 'var(--fg-muted)' }}>
                <Link2 size={14} /> One-time activation link
                {emailed && <span style={{ color: '#15803d' }}>· e-mailed to the owner</span>}
              </label>
              <div className="flex items-stretch gap-2">
                <input readOnly value={url} onFocus={e => e.target.select()}
                  className="flex-1 px-3 py-2 text-xs rounded-lg outline-none font-mono bg-canvas"
                  style={_inputStyle} />
                <button onClick={copy}
                  className="flex items-center gap-1 px-3 py-2 text-xs rounded-lg font-medium text-white transition hover:brightness-95"
                  style={{ background: copied ? '#16a34a' : 'var(--accent)' }}>
                  {copied ? <Check size={14} /> : <Copy size={14} />}
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
              <p className="text-xs leading-relaxed rounded-lg px-3 py-2 bg-surface-2" style={{ color: 'var(--fg-muted)' }}>
                {emailed
                  ? 'The link was e-mailed to the owner. They choose their own password when they open it — you never see or set it. It expires in 72 hours; share the copy above if the mail does not arrive.'
                  : 'Share this single-use link with the customer. They choose their own password when they open it — you never see or set it. The link expires in 72 hours; you can issue a fresh one later if it lapses.'}
              </p>
            </>
          ) : (
            <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>
              The owner can sign in at <span className="font-mono">{host}</span>.
            </p>
          )}
        </div>

        <div className="flex items-center justify-end px-5 py-3" style={{ borderTop: '1px solid var(--line)' }}>
          <button onClick={onClose}
            className="px-3 py-1.5 text-xs rounded-lg font-medium text-accent-fg transition hover:brightness-95"
            style={{ background: 'var(--accent)' }}>Done</button>
        </div>
      </div>
    </div>,
    document.body
  );
}
