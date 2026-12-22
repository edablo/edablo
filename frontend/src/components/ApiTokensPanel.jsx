// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ApiTokensPanel.jsx
// T97 — owner-only self-service Baserow API tokens. The owner mints ONE
// workspace-scoped Baserow database token and pastes it into n8n's native
// Baserow node. The 32-char key is shown on create/regenerate AND re-surfaced
// on demand via "Show" (read live from Baserow, never cached here) so it can be
// copied again without rotating it; Regenerate (revoke + re-mint) replaces it
// everywhere. T249: four permission toggles (Create / Read / Update / Delete)
// per token — read live from Baserow, PATCHed in place, so scope changes apply
// to the EXISTING key instantly (no re-paste in n8n). New tokens start
// read-only; Regenerate keeps the toggles. T1085: plus a TABLE scope — the
// enabled operations can be limited to a chosen set of tables instead of the
// whole workspace. Backed by /api/tokens (+ /api/baserow/tables for the picker).
import { useState, useEffect, useCallback, useRef } from 'react';
import portal from '../utils/portal';
import {
  KeyRound, Loader2, Check, RefreshCw, Trash2, AlertTriangle, Plus, Info, Eye,
  ShieldCheck, Table2, ChevronDown,
} from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { showToast } from '../utils/toast';
import { apiGet, apiPost, apiPatch, apiDelete } from '../api/client';
import { ACCENT } from '../constants';
import SmartPortal from './SmartPortal';
import CopyBtn from './CopyBtn';
import { MenuSurface, MenuItem, MenuLabel, MenuSeparator, MenuNote } from './MenuPrimitives';
import { HELP } from '../help/registry';   // T1500
import { Toggle } from './widgetConfig/PanelPrimitives';   // T1492: the switch this panel used to draw inline

const mono = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";

function fmtDate(epoch) {
  if (!epoch) return '—';
  try {
    return new Date(epoch * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  } catch { return '—'; }
}

// T249: one permission toggle (workspace-global per operation). A plain
// switch: accent when on, neutral when off; disabled while a PATCH is in
// flight so the four toggles cannot race each other.
const PERM_OPS = [
  { key: 'read', label: 'Read' },
  { key: 'create', label: 'Create' },
  { key: 'update', label: 'Update' },
  { key: 'delete', label: 'Delete' },
];

function PermToggle({ label, checked, disabled, onChange }) {
  return (
    // T1492: the wrapper was a <button role="switch"> that DREW its own switch
    // inside. Now that the switch is the primitive -- itself a <button> -- the
    // wrapper cannot stay one: a button inside a button is invalid HTML and the
    // inner click never reaches the outer handler reliably. It becomes a <label>,
    // which is what it always was semantically: text next to a control.
    <label
      title={`${checked ? 'Disable' : 'Enable'} ${label.toLowerCase()} access for this token`}
      className="inline-flex items-center gap-1.5 text-xs select-none"
      style={{ color: checked ? 'var(--fg)' : 'var(--fg-muted)', opacity: disabled ? 0.55 : 1 }}>
      <Toggle checked={checked} disabled={disabled} onChange={onChange} />
      {label}
    </label>
  );
}

// T1085: ONE table scope per token. Baserow stores a scope per operation, so
// "read on three tables, create on one" is representable — the panel does not
// offer that. The ask behind T1085 is "this key may only touch Orders", and four
// pickers would cost more clarity than the extra expressiveness buys; the
// backend spreads this single choice across every enabled operation.
//
// The draft lives here and only leaves on Save: ticking six tables must not be
// six PATCHes against a live key. Escape and click-away discard it, which is why
// the trigger always renders the SAVED scope and never the draft.
// T2438: the line under a token's table picker. "All tables" is stored as the
// tables that exist at save time, never the system users table; a token saved
// before that limit (legacy_wide) still reaches it until it is saved again.
function scopeNote(t) {
  if (t.legacy_wide) return 'Older scope: this token can still reach the system users table. Save its tables or a permission toggle again to apply the limit.';
  if (t.tables_mixed) return 'Set per operation in Baserow — saving here applies one scope to every enabled operation.';
  if (t.tables) return 'The enabled operations reach only these tables.';
  return 'The enabled operations reach every table of your data, as of the last save. A table added later needs a save.';
}

function TableScopePicker({ value, mixed, tables, loading, disabled, onSave }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(null);       // null = all tables
  const [saving, setSaving] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);

  const byId = new Map((tables || []).map((t) => [String(t.id), t]));
  const names = (value || []).map((id) => byId.get(String(id))?.title || `#${id}`);
  const label = mixed ? 'Mixed scope'
    : !value ? 'All tables'
      : names.length <= 2 ? names.join(', ')
        : `${names.slice(0, 2).join(', ')} +${names.length - 2}`;

  const openPicker = () => {
    setDraft(value ? value.map(String) : null);
    setOpen(true);
  };
  const toggle = (id) => {
    const key = String(id);
    setDraft((d) => (d === null ? [key]            // first tick narrows from "all"
      : d.includes(key) ? d.filter((x) => x !== key) : [...d, key]));
  };
  const save = async () => {
    setSaving(true);
    const ok = await onSave(draft === null ? null : draft.map(Number));
    setSaving(false);
    if (ok) setOpen(false);
  };

  // Group by base so a multi-base tenant can tell two same-named tables apart.
  const groups = [];
  for (const t of tables || []) {
    const g = groups.find((x) => x.label === t.base_label);
    if (g) g.items.push(t); else groups.push({ label: t.base_label, items: [t] });
  }
  const tick = (on) => (on
    ? <Check size={14} className="flex-shrink-0" />
    : <span className="flex-shrink-0" style={{ width: 14 }} />);

  return (
    <>
      <button ref={btnRef} type="button" onClick={openPicker} disabled={disabled}
        title={value ? `Limited to: ${names.join(', ')}` : 'This token reaches every table of your data'}
        className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-lg border transition-colors"
        style={{
          borderColor: 'var(--line, #e5e7eb)',
          color: (value || mixed) ? 'var(--fg)' : 'var(--fg-muted)',
          opacity: disabled ? 0.55 : 1, maxWidth: 280,
        }}>
        <Table2 size={14} style={{ flexShrink: 0, color: value ? ACCENT : 'currentColor' }} />
        <span className="truncate">{label}</span>
        <ChevronDown size={14} style={{ flexShrink: 0 }} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <MenuSurface style={{ minWidth: 260, maxWidth: 340 }}>
            <div style={{ maxHeight: 280, overflowY: 'auto' }}>
              <MenuItem active={draft === null} iconNode={tick(draft === null)}
                onClick={() => setDraft(null)}>
                All tables
              </MenuItem>
              <MenuSeparator />
              {loading && <MenuNote>Loading tables…</MenuNote>}
              {!loading && !(tables || []).length && <MenuNote>No tables in this workspace.</MenuNote>}
              {groups.map((g) => (
                <div key={g.label || 'base'}>
                  {groups.length > 1 && <MenuLabel>{g.label}</MenuLabel>}
                  {g.items.map((t) => {
                    const on = draft !== null && draft.includes(String(t.id));
                    return (
                      <MenuItem key={t.id} active={on} iconNode={tick(on)}
                        onClick={() => toggle(t.id)}>
                        {t.title}
                      </MenuItem>
                    );
                  })}
                </div>
              ))}
            </div>
            <MenuSeparator />
            <div className="px-3 py-2 flex items-center justify-between gap-2">
              <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                {draft === null ? 'Every table' : `${draft.length} selected`}
              </span>
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => setOpen(false)} disabled={saving}
                  className="px-2.5 py-1 text-xs rounded-lg border"
                  style={{ borderColor: 'var(--line, #e5e7eb)', color: 'var(--fg-muted)' }}>
                  Cancel
                </button>
                <button type="button" onClick={save}
                  disabled={saving || (draft !== null && !draft.length)}
                  className="px-2.5 py-1 text-xs font-medium rounded-lg text-accent-fg inline-flex items-center gap-1.5"
                  style={{ background: ACCENT, opacity: (saving || (draft !== null && !draft.length)) ? 0.6 : 1 }}>
                  {saving && <Loader2 size={14} className="animate-spin" />} Save
                </button>
              </div>
            </div>
          </MenuSurface>
        </SmartPortal>
      )}
    </>
  );
}

function Field({ label, value, copyable = true, hint }) {
  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <span className="text-2xs uppercase tracking-wide font-semibold" style={{ color: 'var(--fg-muted)' }}>{label}</span>
        {hint && <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>{hint}</span>}
      </div>
      <div className="flex items-center gap-2">
        <div className="flex-1 px-3 py-2 rounded-lg text-sm break-all"
          style={{ background: 'var(--surface-2, #f3f4f6)', border: '1px solid var(--line, #e5e7eb)', fontFamily: mono, color: 'var(--fg)' }}>
          {value}
        </div>
        {copyable && <CopyBtn value={value} />}
      </div>
    </div>
  );
}

// Show-once reveal of a freshly minted key + ready-to-paste n8n details.
function RevealModal({ data, onClose }) {
  useEscapeKey(onClose);
  return portal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4"
      style={{ background: 'rgba(17,24,39,0.55)' }} onClick={onClose}>
      <div className="w-full max-w-lg rounded-2xl shadow-modal p-5 space-y-4"
        style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2">
          <KeyRound size={18} style={{ color: ACCENT }} />
          <h2 className="text-base font-semibold" style={{ color: 'var(--fg)' }}>Your API token</h2>
        </div>

        <div className="flex items-start gap-2 px-3 py-2 rounded-lg text-xs"
          style={{ background: 'rgb(var(--accent-tint-rgb) / 0.08)', border: '1px solid rgb(var(--accent-rgb) / 0.3)', color: 'var(--fg)' }}>
          <AlertTriangle size={14} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
          <span>
            {data._reshown ? 'Here is your token again. ' : 'Your token is ready. '}
            Keep it secret — paste it only into n8n's credential store. You can reopen it here
            anytime with <strong>Show</strong>, and <strong>Regenerate</strong> replaces it everywhere.
          </span>
        </div>

        <Field label="Token" value={data.key} />
        <Field label="Host" value={data.host} hint="paste into the Baserow node's Host" />
        <Field label="Authentication" value="Token" copyable={false} hint="choose Token, not Basic auth" />

        <div className="flex items-start gap-2 text-xs px-1" style={{ color: 'var(--fg-muted)' }}>
          <Info size={14} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>
            In n8n, add a <strong>Baserow API</strong> credential, set Authentication to <strong>Token</strong>,
            paste the token above, and set Host to the URL above. Any Baserow node will then work
            with your tables, within the permissions enabled on this token. (Picking "Basic auth"
            returns a 401.)
          </span>
        </div>

        <div className="flex justify-end">
          <button type="button" onClick={onClose}
            className="px-4 py-2 text-sm font-medium rounded-lg text-accent-fg"
            style={{ background: ACCENT }}>
            {data._reshown ? 'Done' : "I've copied it — Done"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

function ConfirmModal({ title, body, confirmLabel, danger, busy, onConfirm, onCancel }) {
  useEscapeKey(busy ? () => {} : onCancel);
  return portal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4"
      style={{ background: 'rgba(17,24,39,0.55)' }} onClick={busy ? undefined : onCancel}>
      <div className="w-full max-w-md rounded-2xl shadow-modal p-5 space-y-3"
        style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}
        onClick={(e) => e.stopPropagation()}>
        <h2 className="text-base font-semibold" style={{ color: 'var(--fg)' }}>{title}</h2>
        <p className="text-sm" style={{ color: 'var(--fg-muted)' }}>{body}</p>
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={onCancel} disabled={busy}
            className="px-3 py-1.5 text-sm rounded-lg border"
            style={{ borderColor: 'var(--line, #e5e7eb)', color: 'var(--fg-muted)' }}>
            Cancel
          </button>
          <button type="button" onClick={onConfirm} disabled={busy}
            className="px-3 py-1.5 text-sm font-medium rounded-lg text-white inline-flex items-center gap-1.5"
            style={{ background: danger ? '#dc2626' : ACCENT, opacity: busy ? 0.7 : 1 }}>
            {busy && <Loader2 size={14} className="animate-spin" />}
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default function ApiTokensPanel() {
  const [loading, setLoading] = useState(true);
  const [host, setHost] = useState('');
  const [tokens, setTokens] = useState([]);
  const [minting, setMinting] = useState(false);
  const [reveal, setReveal] = useState(null);          // freshly minted {key, host, name}
  const [confirm, setConfirm] = useState(null);        // { action, row }
  const [busy, setBusy] = useState(false);
  const [revealing, setRevealing] = useState(null);    // row.id whose key is being fetched
  const [permBusy, setPermBusy] = useState(null);      // row.id whose toggles are being PATCHed (T249)
  const [newName, setNewName] = useState('');          // add-token form (T251)
  const [tables, setTables] = useState([]);            // T1085: workspace tables for the scope picker
  const [tablesLoading, setTablesLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const res = await apiGet('/api/tokens');
      if (!res) return;                                // 401 -> redirected
      setHost(res.host || '');
      setTokens(Array.isArray(res.tokens) ? res.tokens : []);
    } catch (e) {
      showToast(e?.message || 'Failed to load tokens', 'error');
    } finally {
      setLoading(false);
    }
  }, []);

  // T1085: the same list the widget pickers use, so a narrowed token can only
  // name tables the owner can actually see. Loaded up front (not on first open
  // of the picker) because the token rows print table NAMES, not ids.
  const loadTables = useCallback(async () => {
    try {
      const res = await apiGet('/api/baserow/tables');
      if (!res) return;
      setTables(Array.isArray(res.tables) ? res.tables : []);
    } catch {
      setTables([]);                                   // picker still opens, ids only
    } finally {
      setTablesLoading(false);
    }
  }, []);

  useEffect(() => { load(); loadTables(); }, [load, loadTables]);

  const generate = async () => {
    const name = newName.trim();
    if (!name) return;
    setMinting(true);
    try {
      const res = await apiPost('/api/tokens', { name });
      if (!res) return;
      setNewName('');
      setReveal(res);
      await load();
    } catch (e) {
      showToast(e?.message || 'Could not generate token', 'error');
    } finally {
      setMinting(false);
    }
  };

  // Re-reveal an existing token's key (read live from Baserow) so the owner can
  // copy it again without rotating it. Reuses the show-once RevealModal.
  const showToken = async (row) => {
    setRevealing(row.id);
    try {
      const res = await apiGet(`/api/tokens/${row.id}/reveal`);
      if (!res) return;                                // 401 -> redirected
      setReveal({ ...res, _reshown: true });
    } catch (e) {
      showToast(e?.message || 'Could not load token', 'error');
    } finally {
      setRevealing(null);
    }
  };

  // T249: flip one permission toggle. Optimistic (the switch answers the click
  // instantly), full 4-key object on the wire (the endpoint replaces the whole
  // set), revert + toast on failure. The token KEY is untouched by design.
  // T1085: the token's TABLE scope rides along on every one of these calls. The
  // endpoint rewrites the permission rows wholesale, so leaving `tables` out
  // here would widen a narrowed token back to the whole workspace on the next
  // toggle click — the exact silent widening T1085 exists to end.
  const setPerm = async (row, opKey, val) => {
    const prev = row.permissions;
    if (!prev) return;
    const next = { ...prev, [opKey]: val };
    setPermBusy(row.id);
    setTokens((ts) => ts.map((t) => (t.id === row.id ? { ...t, permissions: next } : t)));
    try {
      const res = await apiPatch(`/api/tokens/${row.id}/permissions`,
        { ...next, tables: row.tables ?? null });
      if (!res) return;                                // 401 -> redirected
    } catch (e) {
      setTokens((ts) => ts.map((t) => (t.id === row.id ? { ...t, permissions: prev } : t)));
      showToast(e?.message || 'Could not update permissions', 'error');
    } finally {
      setPermBusy(null);
    }
  };

  // T1085: save a new table scope for one token. `next` = null (all tables) or a
  // list of table ids; the toggles travel unchanged. Returns true so the picker
  // knows whether to close.
  const setScope = async (row, next) => {
    const prevTables = row.tables ?? null;
    const prevMixed = !!row.tables_mixed;
    setTokens((ts) => ts.map((t) => (
      t.id === row.id ? { ...t, tables: next, tables_mixed: false } : t)));
    try {
      const res = await apiPatch(`/api/tokens/${row.id}/permissions`,
        { ...(row.permissions || {}), tables: next });
      if (!res) return false;                          // 401 -> redirected
      showToast(next ? 'Table scope updated' : 'Token can now reach every table', 'success');
      return true;
    } catch (e) {
      setTokens((ts) => ts.map((t) => (
        t.id === row.id ? { ...t, tables: prevTables, tables_mixed: prevMixed } : t)));
      showToast(e?.message || 'Could not update table scope', 'error');
      return false;
    }
  };

  const doRegenerate = async (row) => {
    setBusy(true);
    try {
      const res = await apiPost(`/api/tokens/${row.id}/regenerate`, {});
      if (!res) return;
      setConfirm(null);
      setReveal(res);
      await load();
    } catch (e) {
      showToast(e?.message || 'Could not regenerate token', 'error');
    } finally {
      setBusy(false);
    }
  };

  const doRevoke = async (row) => {
    setBusy(true);
    try {
      const res = await apiDelete(`/api/tokens/${row.id}`);
      if (res === null) return;
      setConfirm(null);
      showToast('Token revoked', 'success');
      await load();
    } catch (e) {
      showToast(e?.message || 'Could not revoke token', 'error');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-sm py-4" style={{ color: 'var(--fg-muted)' }}>
        <Loader2 size={16} className="animate-spin" /> Loading…
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-sm leading-relaxed" style={{ color: 'var(--fg-muted)' }}>
        Generate Baserow API tokens to use in n8n's native Baserow node — one per external
        service, each with its own name, permission toggles and table scope, so you can tell your
        integrations apart and scope each to only what it needs. New tokens start read-only and
        reach every table of your data as of the last save (never the system users table); you can
        narrow a token to chosen tables, or change its scope, at any time without replacing its key. Rows written with a token show the token's name as the
        author. Rotate any token with Regenerate.
      </p>

      <div className="flex items-start gap-2 px-3 py-2.5 rounded-lg text-xs leading-relaxed"
        style={{ background: 'rgb(var(--accent-tint-rgb) / 0.08)', border: '1px solid rgb(var(--accent-rgb) / 0.3)', color: 'var(--fg)' }}>
        <AlertTriangle size={14} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
        <span>
          This is a real Baserow API key. It <strong>bypasses edablo's role-based field
          hiding</strong>: within the operations and tables you enable, it returns every column
          of those tables — including ones a user's role hides in the panel. Narrowing the tables
          shrinks what a leak reaches; it is not a substitute for a role. Keep it inside n8n's
          credential store only, and Revoke it immediately if it is ever exposed.
        </span>
      </div>

      {tokens.length === 0 && (
        <div className="flex items-center gap-2 px-4 py-4 rounded-xl text-sm"
          style={{ background: 'var(--surface-2, #f9fafb)', border: '1px dashed var(--line, #e5e7eb)', color: 'var(--fg-muted)' }}>
          <KeyRound size={16} /> No API tokens yet — create the first one below.
        </div>
      )}
      {tokens.length > 0 && (
        <div className="space-y-2">
          {tokens.map((t) => (
            <div key={t.id}
              className="px-4 py-3 rounded-xl space-y-2.5"
              style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
              <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <KeyRound size={14} style={{ color: ACCENT, flexShrink: 0 }} />
                  <span className="text-sm font-medium truncate" style={{ color: 'var(--fg)' }}>{t.name}</span>
                </div>
                <div className="text-xs mt-0.5" style={{ color: 'var(--fg-faint)' }}>
                  Created {fmtDate(t.created_at)}{t.created_by ? ` · ${t.created_by}` : ''}
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button type="button" onClick={() => showToken(t)} disabled={revealing === t.id}
                  title="Show the token again so you can copy it"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border transition-colors"
                  style={{ borderColor: 'var(--line, #e5e7eb)', color: 'var(--fg-muted)' }}>
                  {revealing === t.id ? <Loader2 size={14} className="animate-spin" /> : <Eye size={14} />} Show
                </button>
                <button type="button" onClick={() => setConfirm({ action: 'regenerate', row: t })}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border transition-colors"
                  style={{ borderColor: 'var(--line, #e5e7eb)', color: 'var(--fg-muted)' }}>
                  <RefreshCw size={14} /> Regenerate
                </button>
                <button type="button" onClick={() => setConfirm({ action: 'revoke', row: t })}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border transition-colors"
                  style={{ borderColor: 'rgba(220,38,38,0.3)', color: '#dc2626' }}>
                  <Trash2 size={14} /> Revoke
                </button>
              </div>
              </div>
              {t.permissions && (
                <div className="pt-2 space-y-2" style={{ borderTop: '1px solid var(--line, #e5e7eb)' }}>
                  <div className="flex items-center gap-4 flex-wrap">
                    <span className="inline-flex items-center gap-1 text-2xs uppercase tracking-wide font-semibold"
                      style={{ color: 'var(--fg-muted)' }}>
                      <ShieldCheck size={14} /> Permissions
                    </span>
                    {PERM_OPS.map((op) => (
                      <PermToggle key={op.key} label={op.label}
                        checked={!!t.permissions[op.key]}
                        disabled={permBusy === t.id}
                        onChange={(val) => setPerm(t, op.key, val)} />
                    ))}
                    {!t.permissions.read && !t.permissions.create && !t.permissions.update && !t.permissions.delete && (
                      <span className="text-2xs" style={{ color: '#dc2626' }}>
                        All operations disabled — this token cannot do anything.
                      </span>
                    )}
                  </div>
                  {/* T1085: table scope — one per token, applied to every enabled op. */}
                  <div className="flex items-center gap-3 flex-wrap">
                    <span className="inline-flex items-center gap-1 text-2xs uppercase tracking-wide font-semibold"
                      style={{ color: 'var(--fg-muted)' }}>
                      <Table2 size={14} /> Tables
                    </span>
                    <TableScopePicker
                      value={t.tables || null}
                      mixed={!!t.tables_mixed}
                      tables={tables}
                      loading={tablesLoading}
                      disabled={permBusy === t.id}
                      onSave={(next) => setScope(t, next)} />
                    <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                      {scopeNote(t)}
                    </span>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* T251: add-token form -- many tokens per workspace, one per service. */}
      <div className="flex items-center gap-2 px-4 py-3 rounded-xl"
        style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
        <input type="text" value={newName} maxLength={80}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && newName.trim() && !minting) generate(); }}
          placeholder="New token name, e.g. Invoice sync (n8n)"
          className="flex-1 min-w-0 px-3 py-2 text-sm rounded-lg border outline-none"
          style={{ borderColor: 'var(--line, #e5e7eb)', background: 'var(--surface, #fff)', color: 'var(--fg)' }} />
        <button type="button" onClick={generate} disabled={minting || !newName.trim()}
          className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg text-accent-fg shrink-0"
          style={{ background: ACCENT, opacity: (minting || !newName.trim()) ? 0.6 : 1 }}>
          {minting ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}
          Generate token
        </button>
      </div>

      {host && (
        <p className="text-xs" style={{ color: 'var(--fg-faint)' }}>
          Baserow host: <span style={{ fontFamily: mono }}>{host}</span>
        </p>
      )}

      {reveal && <RevealModal data={reveal} onClose={() => setReveal(null)} />}

      {confirm?.action === 'revoke' && (
        <ConfirmModal
          title="Revoke this token?"
          body={"Any n8n workflow using this token will immediately stop working (401). This cannot be undone, so you would generate a new token and update n8n."}
          confirmLabel="Revoke" danger busy={busy}
          onConfirm={() => doRevoke(confirm.row)}
          onCancel={() => setConfirm(null)} />
      )}

      {confirm?.action === 'regenerate' && (
        <ConfirmModal
          title="Regenerate this token?"
          /* T1500: the registry has carried this warning since T1112 S2 and nothing
             on screen read it -- so the sharper sentence ("the old value is not
             recoverable", "have the list of places to update ready first") was
             written and never shown. This modal is its anchor. */
          body={HELP['api.tokenRotation'].long}
          confirmLabel="Regenerate" busy={busy}
          onConfirm={() => doRegenerate(confirm.row)}
          onCancel={() => setConfirm(null)} />
      )}
    </div>
  );
}
