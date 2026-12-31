// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UserAccountsPanel.jsx
// Owner-only user management. Edit modal: avatar · name · email · role.
// Danger zone (vertical list with icons): New invite link · Deactivate · Delete.
// Password management is handled exclusively via invite/reset links — no owner-set passwords.
import { freshFileUrl } from '../state/fileLinks';   // T2615
import { useState, useEffect, useCallback, useMemo } from 'react';
import portal from '../utils/portal';
import {
  X, Loader2, UserPlus, AlertTriangle, Pencil, ImagePlus,
  Copy, Check, Link2, UserX, UserCheck, Trash2, PenTool, Code2, ShieldOff, ShieldCheck,
  Search,
} from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { showToast } from '../utils/toast';
import useKeyNotice from './useKeyNotice';
import { KEYS_WAIT } from '../utils/automationKeyNotice';
import { uiLang } from '../i18n';
import { apiGet, apiPost, apiPatch, apiFetch } from '../api/client';
import { roleLabel, sortRoles } from '../utils/roles';   // T1107: roles have no colour; T1847: chips in Edit user; T1868: one display order
import { collatorCompare } from '../utils/sortingFns';   // T1248: the ONE alphabet this app sorts by
import { matches } from '../utils/textFold';             // T1248: the ONE diacritic-folding matcher
import { RoleSetPicker, RoleFilterPicker } from './widgetConfig/PanelPrimitives';   // T1143: the ONE role-set control; T1252: and the ONE role filter
import { Select } from './FieldPrimitives';   // T1966: the list's sort picker
import { useAuth } from '../context/AuthContext';
import { useSearchParams } from 'react-router-dom';
import { ACCENT } from '../constants';
import useOwnerProof from './OwnerProofDialog';   // T2674

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const inputCls = 'w-full px-3 py-2 text-sm rounded-lg border border-line focus:border-line-2 outline-none';
// T1248: the same box, re-padded to make room for the magnifier and the clear X.
// Derived rather than re-typed, so it cannot drift from the inputs around it --
// and swapping px-3 out matters: two competing padding-left utilities would be
// resolved by Tailwind's own class order, not by the order written here.
const searchInputCls = inputCls.replace('px-3', 'pl-8 pr-7');

function formatLogin(epoch) {
  if (!epoch) return 'Never signed in';
  try { return new Date(epoch * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }); }
  catch { return '—'; }
}

// T1966: "3 h ago" for the list row -- the absolute date stays in the tooltip
// and in the Edit dialog, where formatLogin already shows it. Relative is what
// answers the launch-day question ("has she signed in yet, and when"), and it
// reads the same at a glance down a list of twenty people.
const _rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
function formatSince(epoch) {
  if (!epoch) return null;
  const s = Math.round(epoch - Date.now() / 1000);   // negative = past
  const a = Math.abs(s);
  if (a < 60) return 'just now';
  if (a < 3600) return _rtf.format(Math.round(s / 60), 'minute');
  if (a < 86400) return _rtf.format(Math.round(s / 3600), 'hour');
  if (a < 86400 * 30) return _rtf.format(Math.round(s / 86400), 'day');
  if (a < 86400 * 365) return _rtf.format(Math.round(s / (86400 * 30)), 'month');
  return _rtf.format(Math.round(s / (86400 * 365)), 'year');
}

// T1966: list order. 'name' is the order this list always had (T1248).
const SORT_OPTIONS = [
  { value: 'name',   label: 'Sort: Name' },
  { value: 'login',  label: 'Sort: Last sign-in' },
  { value: 'active', label: 'Sort: Most active' },
];

// One line under the identity: sign-in + change count. "Never signed in" is the
// state of an invited user who has not opened the link yet, which is exactly the
// person the owner is looking for on a launch day.
function ActivityLine({ u, windowDays }) {
  const since = formatSince(u.lastLogin);
  const d7 = u.changes7d || 0;
  const d30 = u.changes30d || 0;
  const tip = [
    `Last sign-in: ${formatLogin(u.lastLogin)}${u.lastIp ? ` (${u.lastIp})` : ''}`,
    u.lastChange ? `Last change: ${formatLogin(u.lastChange)}` : `No changes in the last ${windowDays} days`,
    `Changes: ${d7} in 7 days, ${d30} in ${windowDays} days`,
  ].join('\n');
  return (
    <div className="text-2xs truncate" title={tip} style={{ color: 'var(--fg-faint)' }}>
      {since ? <>Signed in <span className="text-fg-2">{since}</span></> : 'Never signed in'}
      {' · '}
      {d7 > 0
        ? <><span className="text-fg-2">{d7}</span> {d7 === 1 ? 'change' : 'changes'} in 7 days</>
        : d30 > 0
          ? <><span className="text-fg-2">{d30}</span> {d30 === 1 ? 'change' : 'changes'} in {windowDays} days</>
          : `no changes in ${windowDays} days`}
    </div>
  );
}

// The roles a user carries, in the one shape the rest of this file expects.
// Accounts written before the multi-role model carry a single `role`; an account
// with neither must yield [] and not [undefined], or it would match a filter for
// "no role" that nobody asked for. (T1248: was inlined three times.)
const rolesOfUser = (u) => (u?.roles && u.roles.length ? u.roles : (u?.role ? [u.role] : []));

// T1107: a role is its label -- monochrome badge (surface tint, default text),
// the same in both themes; no per-role colour exists any more.
function RoleBadge({ role }) {
  return (
    <span className="text-2xs" style={{
      fontWeight: 600, padding: '2px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
      background: 'var(--surface-2)', color: 'var(--fg-2)', border: '1px solid var(--line)',
      flexShrink: 0, minWidth: 52, textAlign: 'center',
    }}>{roleLabel(role)}</span>
  );
}

// T63: capability chip (designer/developer), shown inline in the user list so
// who can design / develop is visible at a glance without opening the editor.
function CapChip({ label, Icon, color, bg }) {
  return (
    <span className="inline-flex items-center gap-1 text-2xs font-medium rounded-full"
      style={{ color, background: bg, border: `1px solid ${color}33`, padding: '1px 7px', flexShrink: 0 }}>
      <Icon size={12} /> {label}
    </span>
  );
}

// T1143: the roles a user holds are picked with the SAME control as every role
// list elsewhere in the panel -- the RoleSetPicker badge (Users icon + X/Y,
// popover checklist). This file used to hold a private chip strip: nine
// accent-filled buttons wrapping over three lines inside a narrow modal, which
// is the presentation T1099 already retired from every role GATE. The strip's
// "keep at least one role" guard moved into the shared picker, where it shows
// as a disabled row instead of a click that silently does nothing.
// T1847 (the maintainer 2026-10-11: "nie widze gdzie moge ustawic roles"): the bare
// "7/9" badge read as a counter, not a control, and the modal showed none of the
// roles the user list shows. So: the held roles as the SAME chips as the list,
// and a labelled "Edit roles" trigger on the same RoleSetPicker.
function RoleField({ value, onChange }) {
  const held = sortRoles(value);   // T1868: same order as the list row and the picker
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium text-fg-2">Roles</span>
        <RoleSetPicker value={value} onChange={onChange} title="Roles this user holds" label="Edit roles" />
      </div>
      <div className="flex flex-wrap gap-1.5">
        {held.length ? held.map(r => <RoleBadge key={r} role={r} />)
                     : <span className="text-2xs text-fg-faint">No roles yet</span>}
      </div>
    </div>
  );
}

// T56: role-set equality (order/dupe-insensitive) for change detection.
function sameRoleSet(a, b) {
  const A = [...new Set(a || [])].sort();
  const B = [...new Set(b || [])].sort();
  return A.length === B.length && A.every((x, i) => x === B[i]);
}

function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="block text-xs font-medium text-fg-2 mb-1">
        {label}{hint && <span className="font-normal text-fg-faint"> — {hint}</span>}
      </span>
      {children}
    </label>
  );
}

// T1881: why the Designer toggle is locked on your own row.
const SELF_DESIGNER_HINT = 'You cannot remove Designer from your own account — another owner can';

// T2674: your own password and second factor are changed where they are asked for first.
const OWN_ACCOUNT_HINT = 'For your own account use Settings, tab Account';
const standing = (user, selfEmail) => ({
  isSelf: !!selfEmail && user?.email === selfEmail.toLowerCase(),
  isOwner: rolesOfUser(user).includes('owner'),
  // T2713: the server asks for the caller's password (identity_proof.py)
  seesAll: rolesOfUser(user).includes('owner') || !!user?.designer || !!user?.developer,
});

// T2713: the switch this save takes away; taking it from another person asks for the own password.
const takes = (user, designer, developer) => (user.developer && !developer ? 'Developer' : user.designer && !designer ? 'Designer' : '');

// T63: one capability toggle (designer / developer). Orange = on.
function CapToggle({ on, locked, onClick, label, hint }) {
  return (
    <button type="button" disabled={locked} onClick={onClick}
      className="w-full flex items-center gap-3 px-3 py-2 rounded-lg border text-left transition-colors disabled:cursor-default"
      style={{ borderColor: on ? ACCENT : 'var(--line)', background: on ? 'rgb(var(--accent-tint-rgb) / 0.07)' : 'var(--surface)',
               opacity: locked && !on ? 0.55 : 1 }}>
      <span style={{ width: 34, height: 20, borderRadius: 999, flexShrink: 0, position: 'relative',
                     background: on ? ACCENT : 'var(--line-2)', transition: 'background .15s' }}>
        <span style={{ position: 'absolute', top: 2, left: on ? 16 : 2, width: 16, height: 16,
                       borderRadius: '50%', background: 'var(--surface)', transition: 'left .15s' }} />
      </span>
      <span className="flex-1 min-w-0">
        <span className="block text-xs font-medium text-fg">{label}</span>
        {hint && <span className="block text-2xs text-fg-faint leading-tight">{hint}</span>}
      </span>
    </button>
  );
}

// ── Danger zone row ─────────────────────────────────────────────────────────
function DangerRow({ icon: Icon, iconBg, iconColor, label, description, action }) {
  return (
    <div className="flex items-center gap-3 py-2.5 border-b border-line last:border-0">
      <div className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0"
           style={{ background: iconBg, color: iconColor }}>
        <Icon size={14} />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-xs font-medium text-fg">{label}</p>
        {description && <p className="text-2xs text-fg-faint mt-0.5">{description}</p>}
      </div>
      {action}
    </div>
  );
}

function DeleteConfirm({ busy, onCancel, onDelete }) {
  return (
    <div className="flex items-center gap-2 py-2.5 px-1">
      <AlertTriangle size={14} className="text-red-500 flex-shrink-0" />
      <span className="flex-1 text-xs text-red-700">This cannot be undone.</span>
      <button onClick={onCancel} disabled={busy}
        className="px-2.5 py-1 text-xs rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">Cancel</button>
      <button onClick={onDelete} disabled={busy}
        className="px-2.5 py-1 text-xs rounded-lg bg-red-600 text-white hover:bg-red-700 disabled:opacity-40 flex items-center gap-1">
        {busy && <Loader2 size={12} className="animate-spin" />}Delete forever
      </button>
    </div>
  );
}

// ── Edit modal ───────────────────────────────────────────────────────────────
function UserModal({ type, user, tenantId, onClose, onDone, onInvite, currentAvatarUrl, selfEmail, selfTwofa, refreshUser, isDevTenant }) {
  const [busy, setBusy]         = useState(false); const { finish, noticeDialog } = useKeyNotice(onDone, setBusy);
  const [name, setName]         = useState(user?.name  || '');
  const [email, setEmail]       = useState('');
  const [newEmail, setNewEmail] = useState(user?.email || '');
  // T1143 verify: the Add-user default used to be ['biuro'] -- a SEMANTIC role
  // name from before T65 made roles opaque slots (owner + role1..role20).
  // It matches no slot on any tenant, so the picker counted it as nothing
  // ('0/5', title 'none') while the state held one role: the client guard
  // `!roles.length` therefore passed and the save went out as
  // roles:["biuro"], which the server answers 400 'Invalid or empty role
  // selection'. Starting empty makes the badge tell the truth and lets the
  // existing guard say 'Pick at least one role' before any request.
  const [roles, setRoles]       = useState(user?.roles || (user?.role ? [user.role] : []));
  const [designer, setDesigner]   = useState(!!user?.designer);   // T63 capability flags
  const [developer, setDeveloper] = useState(!!user?.developer);
  const [avatarFile, setAvatarFile]       = useState(null);
  const [avatarPreview, setAvatarPreview] = useState(currentAvatarUrl || null);
  const [avatarRemoved, setAvatarRemoved] = useState(false);
  const [avatarError, setAvatarError]     = useState(null);
  const [deleteConfirm, setDeleteConfirm] = useState(false);

  useEscapeKey(() => { if (!busy) onClose(); }, true);
  const [prove, proofDialog] = useOwnerProof(selfTwofa);   // T2674
  const { isSelf, isOwner, seesAll } = standing(user, selfEmail);

  const isAdd  = type === 'add';
  const isEdit = type === 'edit';

  // ── T63 capabilities (developer ⇒ designer; owner has NO implied capability —
  // owner is a data/admin role and grants design/develop to itself HERE, like any
  // user; mirrors permissions.capabilities which no longer folds in owner). ─────
  const capDesignerOn   = developer || designer;
  const capDeveloperOn  = developer;
  const designerLocked  = developer || (isEdit && !!selfEmail && user?.email === selfEmail && !!user?.designer);   // developer keeps designer on; T1881: own Designer is locked (backend 409)
  const toggleDesigner  = () => { if (!designerLocked) setDesigner(v => !v); };
  const toggleDeveloper = () => {
    setDeveloper(v => { const nv = !v; if (nv) setDesigner(true); return nv; });   // developer implies designer
  };
  const capabilitiesSection = (
    <div>
      <span className="block text-xs font-medium text-fg-2 mb-1">Capabilities</span>
      <div className="flex flex-col gap-1.5">
        <CapToggle on={capDesignerOn} locked={designerLocked} onClick={toggleDesigner}
          label="Designer" hint={designerLocked && !developer ? SELF_DESIGNER_HINT : 'Design & publish the interface — page & record layouts, sidebar nav'} />
        {isDevTenant && (
          <CapToggle on={capDeveloperOn} locked={false} onClick={toggleDeveloper}
            label="Developer" hint="Code · deploy · release (developer environment only)" />
        )}
      </div>
      {isDevTenant && developer && <p className="text-2xs text-fg-faint mt-1">Developer includes Designer.</p>}
    </div>
  );

  // ── save ──────────────────────────────────────────────────────────────────
  const submit = async () => {
    try { const answers = [];   // T2703
      if (isAdd) {
        const em = email.trim();
        if (!EMAIL_RE.test(em)) return showToast('Enter a valid email');
        if (!roles.length) return showToast('Pick at least one role');
        setBusy(true);
        const res = await prove(roles.includes('owner'), 'Add an owner', (p) => apiPost('/api/provision/user', { tenant_id: tenantId, email: em, roles, name: name.trim(), designer: designer || developer, developer, lang: uiLang(), ...p }));
        onInvite(em, res?.inviteToken, res?.emailed, res?.inviteUrl, res?.mailOff);
        return;
      } else if (isEdit) {
        setBusy(true);
        let changed = false;
        const nm = name.trim();
        if (nm !== (user.name || '')) {
          await apiPatch('/api/provision/user/name', { email: user.email, name: nm });
          changed = true;
        }
        const em = newEmail.trim().toLowerCase();
        if (em && em !== user.email) {
          if (!EMAIL_RE.test(em)) throw new Error('Enter a valid email');
          const r = await prove(seesAll, 'Change the e-mail of this account', (p) => apiPatch('/api/provision/user/email', { email: user.email, new_email: em, ...p }));
          if (r?.requires_relogin) showToast('Email changed — user must sign in again', 'info');
          changed = true;
        }
        if (!sameRoleSet(roles, user.roles || (user.role ? [user.role] : []))) {
          if (!roles.length) throw new Error('Pick at least one role');
          answers.push(await prove(roles.includes('owner') !== isOwner && (!isOwner || !isSelf), isOwner ? 'Remove the role owner' : 'Give the role owner', (p) => apiPatch('/api/provision/user/role', { email: user.email, roles, ...p }, KEYS_WAIT)));
          changed = true;
        }
        const capDesigner = designer || developer;
        if (capDesigner !== !!user.designer || developer !== !!user.developer) {
          answers.push(await prove(!isSelf && takes(user, capDesigner, developer), `Remove ${takes(user, capDesigner, developer)}`, (p) => apiPatch('/api/provision/user/capabilities', { email: user.email, designer: capDesigner, developer, ...p }, KEYS_WAIT)));
          changed = true;
        }
        if (avatarFile) {
          const fd = new FormData();
          fd.append('email', user.email);
          fd.append('file', avatarFile);
          const res = await apiFetch('/api/provision/user/avatar', { method: 'POST', body: fd, timeoutMs: 0 });
          if (!res.ok) { const m = await res.text().catch(() => 'Upload failed'); throw new Error(m); }
          changed = true;
        } else if (avatarRemoved && currentAvatarUrl) {
          const res = await apiFetch('/api/provision/user/avatar', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: user.email }),
          });
          if (!res.ok) { const m = await res.text().catch(() => 'Remove failed'); throw new Error(m); }
          changed = true;
        }
        if (changed) {
          showToast('User updated', 'success');
          if (selfEmail && user.email === selfEmail) { try { await refreshUser?.(); } catch (_) {} }
        }
      }
      finish(answers);
    } catch (e) {
      setBusy(false);
      showToast(e?.message || 'Action failed');
    }
  };

  // ── danger zone ───────────────────────────────────────────────────────────
  const handleNewInvite = async () => {
    try {
      setBusy(true);
      const res = await prove(seesAll, 'New link for this account', (p) => apiPost('/api/provision/user/new-invite', { email: user.email, lang: uiLang(), ...p }));
      onInvite(user.email, res?.inviteToken, res?.emailed, res?.inviteUrl, res?.mailOff);
    } catch (e) { setBusy(false); showToast(e?.message || 'Action failed'); }
  };

  const handleToggleActive = async () => {
    try {
      setBusy(true);
      const r = await apiPatch('/api/provision/user/active', { email: user.email, active: !user.active }, KEYS_WAIT);
      showToast(user.active ? 'User deactivated' : 'User reactivated', 'success');
      finish([r]);
    } catch (e) { setBusy(false); showToast(e?.message || 'Action failed'); }
  };

  // T33: owner escape hatch for a lost authenticator / lost recovery codes —
  // clears the user's TOTP so they sign in with password only and re-enroll.
  const handleResetTwofa = async () => {
    try {
      setBusy(true);
      await prove(seesAll, 'Reset two-factor auth of this account', (p) => apiPost('/api/provision/user/2fa-reset', { email: user.email, ...p }));
      showToast('Two-factor authentication reset', 'success');
      onDone();
    } catch (e) { setBusy(false); showToast(e?.message || 'Action failed'); }
  };

  const handleDelete = async () => {
    try {
      setBusy(true);
      const res = await apiFetch('/api/provision/user', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: user.email }), ...KEYS_WAIT,
      });
      if (!res.ok) throw new Error(await res.text().catch(() => 'Delete failed'));
      showToast('User deleted', 'success');
      finish([await res.json().catch(() => null)]);
    } catch (e) { setBusy(false); setDeleteConfirm(false); showToast(e?.message || 'Delete failed'); }
  };

  const handlePickAvatar = (e) => {
    const f = e.target.files?.[0];
    e.target.value = '';                       // reset so re-picking the same file still fires onChange
    if (!f) return;
    const okType = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']
      .includes((f.type || '').toLowerCase());
    if (!okType) { setAvatarError('Unsupported file — use JPG, PNG, WebP or GIF'); return; }
    if (f.size > 2 * 1024 * 1024) { setAvatarError('Image is too large — maximum size is 2 MB'); return; }
    setAvatarError(null);
    setAvatarRemoved(false);
    setAvatarFile(f);
    setAvatarPreview(URL.createObjectURL(f));
  };

  const handleRemoveAvatar = () => {
    setAvatarError(null);
    setAvatarFile(null);
    setAvatarPreview(null);
    setAvatarRemoved(true);
  };

  const actionBtn = (label, onClick, color = 'var(--fg-2)', hoverBg = 'var(--surface-2)', disabled = false) => (
    <button type="button" onClick={onClick} disabled={busy || disabled}
      className="px-3 py-1.5 text-xs font-medium rounded-lg border disabled:opacity-40 flex-shrink-0 transition-colors"
      style={{ color, borderColor: 'currentColor', background: 'transparent' }}
      onMouseEnter={e => { if (!busy) e.currentTarget.style.background = hoverBg; }}
      onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
      {label}
    </button>
  );

  return portal(
    <div className="fixed inset-0 z-[300] flex items-center justify-center bg-backdrop"
         onMouseDown={() => { if (!busy) onClose(); }}>
      <div className="w-[440px] max-w-overlay rounded-2xl bg-surface shadow-modal max-h-[90vh] flex flex-col"
           onMouseDown={e => e.stopPropagation()}>

        {/* header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-line flex-shrink-0">
          <div className="flex items-center gap-2">
            {isAdd ? <UserPlus size={18} className="text-fg-2" /> : <Pencil size={18} className="text-fg-2" />}
            <h2 className="text-sm font-semibold text-fg">{isAdd ? 'Add user' : 'Edit user'}</h2>
          </div>
          <button onClick={() => { if (!busy) onClose(); }} disabled={busy}
            className="text-fg-faint hover:text-fg-2 disabled:opacity-40"><X size={18} /></button>
        </div>

        {/* body */}
        <div className="px-5 py-4 space-y-3 overflow-y-auto">

          {/* ── ADD ── */}
          {isAdd && (<>
            <Field label="Name" hint="optional">
              <input autoFocus value={name} onChange={e => setName(e.target.value)}
                placeholder="Jane Doe" className={inputCls} />
            </Field>
            <Field label="Email">
              <input type="email" value={email} onChange={e => setEmail(e.target.value)}
                placeholder="person@example.org" className={inputCls} />
            </Field>
            <RoleField value={roles} onChange={setRoles} />
            {capabilitiesSection}
            <p className="text-xs text-fg-faint flex items-start gap-1.5 pt-1">
              <Link2 size={14} className="flex-shrink-0 mt-0.5" />
              You'll get a one-time invite link — the user sets their own password.
            </p>
          </>)}

          {/* ── EDIT ── */}
          {isEdit && (<>
            {/* avatar */}
            <div className="flex items-start gap-3">
              <div className="w-16 h-16 rounded-full overflow-hidden bg-surface-2 flex items-center justify-center flex-shrink-0"
                   style={{ border: '1px solid var(--line)' }}>
                {avatarPreview
                  ? <img src={avatarPreview} alt="" className="w-full h-full object-cover" />
                  : <span className="text-lg font-semibold text-fg-faint">
                      {(name || user.email || '?').slice(0, 1).toUpperCase()}
                    </span>}
              </div>
              <div className="flex flex-col gap-1.5 min-w-0">
                <div className="flex items-center gap-1.5">
                  <label className="px-3 py-1.5 text-xs font-medium rounded-lg border border-line cursor-pointer hover:bg-surface-2 flex items-center gap-1.5 text-fg-2">
                    <ImagePlus size={14} /> Upload photo
                    <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" className="hidden"
                      onChange={handlePickAvatar} />
                  </label>
                  {avatarPreview && (
                    <button type="button" onClick={handleRemoveAvatar}
                      className="px-2 py-1.5 text-xs font-medium rounded-lg flex items-center gap-1 text-fg-faint hover:text-fg-2">
                      <Trash2 size={14} /> Remove
                    </button>
                  )}
                </div>
                {avatarError
                  ? <p className="text-2xs text-red-500 leading-tight">{avatarError}</p>
                  : <p className="text-2xs text-fg-faint leading-tight">JPG, PNG, WebP or GIF · up to 2 MB</p>}
                <p className="text-2xs text-fg-faint leading-tight">
                  Last sign-in: <span className="text-fg-2">{formatLogin(user.lastLogin)}</span>
                  {user.lastIp && <span className="font-mono ml-1 text-fg-faint">{user.lastIp}</span>}
                </p>
              </div>
            </div>

            {/* profile */}
            <Field label="Name" hint="optional">
              <input autoFocus value={name} onChange={e => setName(e.target.value)}
                placeholder="Jane Doe" className={inputCls} />
            </Field>
            <Field label="Email" hint="changing requires user to sign in again">
              <input type="email" value={newEmail} onChange={e => setNewEmail(e.target.value)}
                placeholder="person@example.org" className={inputCls} />
            </Field>
            <RoleField value={roles} onChange={setRoles} />

            {capabilitiesSection}

            {/* danger zone */}
            <div className="pt-1 border-t border-line">
              <p className="text-2xs uppercase tracking-wide font-semibold text-fg-faint mb-1">Danger zone</p>
              <div className="rounded-lg border border-line divide-y divide-gray-50 px-1">

                <DangerRow
                  icon={Link2} iconBg="#eff6ff" iconColor="#1d4ed8"
                  label="New invite link"
                  description={isSelf ? OWN_ACCOUNT_HINT : 'Generate a fresh 72h activation or password-reset link'}
                  action={actionBtn('Generate', handleNewInvite, '#1d4ed8', '#eff6ff', isSelf)}
                />

                {user.active ? (
                  <DangerRow
                    icon={UserX} iconBg="#fffbeb" iconColor="#b45309"
                    label="Deactivate user"
                    description="Blocks sign-in without deleting any data"
                    action={actionBtn('Deactivate', handleToggleActive, '#b45309', '#fffbeb')}
                  />
                ) : (
                  <DangerRow
                    icon={UserCheck} iconBg="#ecfdf5" iconColor="#059669"
                    label="Reactivate user"
                    description="Restore access to the panel"
                    action={actionBtn('Reactivate', handleToggleActive, '#059669', '#ecfdf5')}
                  />
                )}

                {user.twofa && (
                  <DangerRow
                    icon={ShieldOff} iconBg="#f0fdf4" iconColor="#166534"
                    label="Reset two-factor auth"
                    description={isSelf ? OWN_ACCOUNT_HINT : 'Lost authenticator? Clears 2FA so they sign in with password only'}
                    action={actionBtn('Reset 2FA', handleResetTwofa, '#166534', '#f0fdf4', isSelf)}
                  />
                )}

                {selfEmail !== user.email && (
                  deleteConfirm ? (
                    <DeleteConfirm busy={busy} onCancel={() => setDeleteConfirm(false)} onDelete={handleDelete} />
                  ) : (
                    <DangerRow
                      icon={Trash2} iconBg="#fef2f2" iconColor="#dc2626"
                      label="Delete account"
                      description="Permanently removes this user (cannot be undone)"
                      action={actionBtn('Delete', () => setDeleteConfirm(true), '#dc2626', '#fef2f2')}
                    />
                  )
                )}
              </div>
            </div>
          </>)}
        </div>

        {/* footer */}
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-line flex-shrink-0">
          <button onClick={() => { if (!busy) onClose(); }} disabled={busy}
            className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">Cancel</button>
          <button onClick={submit} disabled={busy}
            className="px-3 py-1.5 text-sm rounded-lg bg-fg text-surface disabled:opacity-50 flex items-center gap-1.5">
            {busy && <Loader2 size={14} className="animate-spin" />}
            {busy ? 'Working…' : isAdd ? 'Add user' : 'Save'}
          </button>
        </div>
      </div>
      {proofDialog}{noticeDialog}
    </div>,
    document.body
  );
}

// ── Invite-link modal ────────────────────────────────────────────────────────
// T35: the link is now MAILED to the user by the backend (`emailed`). The copyable
// link stays as the fallback channel (mail hiccup, or the owner prefers WhatsApp).
function InviteLinkModal({ email, token, emailed, inviteUrl, mailOff, onClose }) {
  const [copied, setCopied] = useState(false);
  // T1739: the link comes from the TENANT REGISTRY (`inviteUrl`, the same string
  // the invite mail carries). It used to be built from window.location.origin,
  // which is the host the OWNER happens to be on -- so a link copied on the beta
  // channel or on dev.example.com sent the invitee to the wrong host, while the
  // mailed link was right. Invite acceptance is host-scoped, so that link fails.
  // The old expression stays as the fallback for a registry with no subdomain
  // (mailer.invite_url returns "" there) -- a same-host guess beats no link.
  const url = inviteUrl || (token ? `${window.location.origin}/panel/invite/${token}` : '');
  useEscapeKey(onClose, true);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { showToast('Could not copy — select the link manually'); }
  };

  return portal(
    <div className="fixed inset-0 z-[300] flex items-center justify-center bg-backdrop" onMouseDown={onClose}>
      <div className="w-[460px] max-w-overlay rounded-2xl bg-surface shadow-modal" onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2">
            <Link2 size={18} className="text-fg-2" />
            <h2 className="text-sm font-semibold text-fg">
              {emailed ? 'Invite email sent' : 'Invite link ready'}
            </h2>
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 space-y-3">
          {emailed ? (
            <p className="text-xs text-fg-2">
              We e-mailed the invite link to <span className="font-medium text-fg">{email}</span> — they open it,
              set their password, and they're in. Expires in 72 hours. You can also share the link yourself:
            </p>
          ) : (
            <p className="text-xs text-fg-2">
              Send to <span className="font-medium text-fg">{email}</span> — they open it, set their password, and they're in. Expires in 72 hours.
            </p>
          )}
          <div className="flex gap-2">
            <input readOnly value={url} onFocus={e => e.target.select()}
              className="flex-1 px-3 py-2 text-xs rounded-lg border border-line bg-surface-2 text-fg-2 font-mono outline-none" />
            <button onClick={copy}
              className="px-3 py-2 text-xs font-medium rounded-lg bg-fg text-surface flex items-center gap-1.5 flex-shrink-0 transition-colors"
              style={copied ? { background: '#16a34a', color: '#fff' } : undefined}> {/* edablo-lint-allow-literal */}
              {copied ? <Check size={14} /> : <Copy size={14} />}{copied ? 'Copied!' : 'Copy'}
            </button>
          </div>
          <p className="text-2xs text-fg-faint">
            {emailed ? 'Single-use link. Delivery can take a minute — the user should check spam.'
                     : 'Share over email or WhatsApp. Single-use link.'}
          </p>
          {mailOff && (
            <p className="text-2xs text-warn">
              E-mail is not set up in this installation, so nothing was sent: see Workspace, Integrations.
            </p>
          )}
        </div>
        <div className="flex justify-end px-5 py-4 border-t border-line">
          <button onClick={onClose} className="px-3 py-1.5 text-sm rounded-lg bg-fg text-surface">Done</button>
        </div>
      </div>
    </div>,
    document.body
  );
}

// ── User list ────────────────────────────────────────────────────────────────
export default function UserAccountsPanel({ selfEmail }) {
  const { user: authUser, refreshUser } = useAuth();
  const isDevTenant = !!authUser?.is_dev_tenant;   // T63: only the dev tenant grants the developer capability
  const [searchParams, setSearchParams] = useSearchParams();   // ?role=<slot>[,<slot>…] deep-link from the Roles page
  // T1252: several roles at once. The param stays a plain CSV so the Roles page's
  // single-slot deep-link is still a valid value of it -- no migration, no second
  // param, and a link somebody bookmarked keeps meaning what it meant.
  const roleFilters = useMemo(
    () => (searchParams.get('role') || '').split(',').map(r => r.trim()).filter(Boolean),
    [searchParams]);   // stable identity, so the list memo below can depend on it
  const setRoleFilters = (list) => setSearchParams(list.length ? { role: list.join(',') } : {});
  const [users,    setUsers]    = useState(null);
  const [query,    setQuery]    = useState('');   // T1248: quick search over name / email / role labels
  const [sortBy,   setSortBy]   = useState('name');   // T1966
  const [windowDays, setWindowDays] = useState(30);   // T1966: the server's activity window
  const [tenantId, setTenantId] = useState('');
  const [error,    setError]    = useState('');
  const [modal,    setModal]    = useState(null);
  const [invite,   setInvite]   = useState(null);

  const load = useCallback(async () => {
    try {
      const d = await apiGet('/api/provision/users');
      setUsers(d.users || []);
      setTenantId(d.tenant_id || '');
      if (d.activityWindowDays) setWindowDays(d.activityWindowDays);
      setError('');
    } catch (e) {
      setError(e?.message || 'Failed to load users');
      setUsers([]);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const onDone = () => { setModal(null); load(); };

  // T1248: name shown on the card, and the fallback the row already displays when
  // it is empty -- so the ORDER matches what the reader sees, not a hidden field.
  const nameOf = (u) => (String(u?.name ?? '').trim() || u?.email || '');

  // Role filter (?role= -- the Roles page deep-links it, the picker below writes
  // it, so there is one place holding the answer) AND the quick search, then
  // alphabetical order. The filter is OR across the checked roles, the same
  // any-overlap test every other role gate in this platform applies.
  //
  // The sort goes through `collatorCompare`, the same Intl.Collator every table
  // column sorts by. Raw UTF-16 order is not "roughly alphabetical with a few
  // oddities": it puts every Polish letter after `z`, so "Śliwińska" lands below
  // "Zielinski" -- which is precisely what this list looked like.
  const shown = useMemo(() => {
    const q = query.trim();
    const want = new Set(roleFilters);
    return (users || [])
      .filter(u => !want.size || rolesOfUser(u).some(r => want.has(r)))
      // One haystack per person, so "hanna serwis" narrows by name AND role in
      // one box -- matches() requires every token, in any order.
      .filter(u => !q || matches([nameOf(u), u.email, ...rolesOfUser(u).map(roleLabel)].join(' '), q))
      // T1966: the two activity orders fall back to the name order on a tie, so
      // "never signed in" people still read alphabetically at the bottom.
      .sort((a, b) => {
        if (sortBy === 'login') {
          const d = (b.lastLogin || 0) - (a.lastLogin || 0);
          if (d) return d;
        } else if (sortBy === 'active') {
          const d = (b.changes30d || 0) - (a.changes30d || 0)
                 || (b.lastChange || 0) - (a.lastChange || 0);
          if (d) return d;
        }
        return collatorCompare(nameOf(a), nameOf(b));
      });
  }, [users, roleFilters, query, sortBy]);
  const filtering = roleFilters.length > 0 || !!query.trim();

  return (
    <div>
      <div className="flex items-center justify-between mb-3">
        <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>Manage who can sign in to this workspace.</p>
        <button onClick={() => setModal({ type: 'add' })}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-fg text-surface hover:opacity-90 flex-shrink-0">
          <UserPlus size={14} /> Add user
        </button>
      </div>

      {users === null && <p className="text-xs py-4" style={{ color: 'var(--fg-faint)' }}>Loading…</p>}
      {error    && <p className="text-xs py-2" style={{ color: '#dc2626' }}>{error}</p>}
      {users !== null && !error && users.length === 0 && (
        <p className="text-xs py-4" style={{ color: 'var(--fg-faint)' }}>No users yet — add the first account above.</p>
      )}

      {/* T1248: find-a-person row. It replaces the old "Filtered by <role> · Clear"
          strip, which could only ever REPORT a filter the Roles page had set --
          there was no way to choose one here, and no way to search at all. The
          picker writes the very same ?role= param that strip read, so the
          deep-link from Roles still lands on a filter that is now visible AND
          adjustable, and "All roles" is the Clear. */}
      {users && users.length > 1 && (
        <div className="flex items-center gap-2 mb-3">
          <div className="relative flex-1 min-w-0">
            <Search size={14} aria-hidden="true"
              style={{ color: 'var(--fg-faint)', position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />
            <input value={query} onChange={e => setQuery(e.target.value)}
              placeholder="Search name, email or role"
              aria-label="Search users"
              className={searchInputCls} />
            {query && (
              <button type="button" onClick={() => setQuery('')} title="Clear search"
                style={{ position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)', color: 'var(--fg-faint)', background: 'none', border: 'none', cursor: 'pointer', lineHeight: 0 }}>
                <X size={12} />
              </button>
            )}
          </div>
          <RoleFilterPicker value={roleFilters} onChange={setRoleFilters}
            className="flex-shrink-0 w-[190px]" />
          <Select density="form" className="flex-shrink-0 w-[170px]" title="Sort users"
            value={sortBy} onChange={setSortBy} options={SORT_OPTIONS} />
        </div>
      )}

      {users && users.length > 0 && filtering && shown.length > 0 && (
        <p className="text-2xs mb-2" style={{ color: 'var(--fg-faint)' }}>
          {shown.length} of {users.length} {users.length === 1 ? 'account' : 'accounts'}
        </p>
      )}

      {users && users.length > 0 && shown.length === 0 && (
        <p className="text-xs py-2" style={{ color: 'var(--fg-faint)' }}>
          {query.trim() ? 'No users match this search.'
            : roleFilters.length > 1 ? 'No users have any of these roles.'
            : 'No users have this role.'}
        </p>
      )}

      {users && users.length > 0 && shown.length > 0 && (
        <div className="flex flex-col gap-2">
          {shown.map(u => {
            return (
            <div key={u.row_id ?? u.email}
              className="flex items-center gap-3 px-3 py-2.5 rounded-lg border transition-opacity"
              style={{ borderColor: 'var(--line)', opacity: u.active ? 1 : 0.5 }}>

              {/* avatar + presence ring. T1970: online = a thick ring with a gap, offline =
                  NOTHING. The old 9px green/grey dot was a colour-only signal the maintainer could not
                  see; present-vs-absent reads by shape, whatever the hue. */}
              <div title={u.online ? 'Online now' : 'Offline'}
                style={{ position: 'relative', flexShrink: 0, width: 36, height: 36, margin: 5 }}>
                <div style={{
                  width: 36, height: 36, borderRadius: '50%', overflow: 'hidden',
                  background: 'var(--line)', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  outline: u.online ? '3px solid var(--success)' : 'none', outlineOffset: 2,
                }}>
                  {u.avatarUrl
                    ? <img src={freshFileUrl(u.avatarUrl)} alt="" loading="lazy" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                    : <span className="text-xs" style={{ fontWeight: 600, color: 'var(--fg-faint)' }}>
                        {(u.name || u.email || '?').slice(0, 1).toUpperCase()}
                      </span>}
                </div>
              </div>

              {/* identity */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-sm font-medium truncate" style={{ color: 'var(--fg)' }}>
                    {u.name || u.email}
                  </span>
                  {selfEmail && u.email === selfEmail && (
                    <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>(you)</span>
                  )}
                  {u.online && (
                    <span className="text-2xs font-semibold px-1.5 py-0.5 rounded-full bg-success"
                          style={{ color: 'var(--surface)' }}>Online</span>
                  )}
                  {!u.active && (
                    <span className="text-2xs font-semibold px-1.5 py-0.5 rounded-full"
                          style={{ color: '#92400e', background: '#fef3c7', border: '1px solid #fde68a' }}>
                      Deactivated
                    </span>
                  )}
                  {/* T63: capability is now real for everyone incl. owner — show the chip from the stored flag. */}
                  {u.developer && <CapChip label="Developer" Icon={Code2} color="#4f46e5" bg="rgba(79,70,229,0.10)" />}
                  {u.designer && !u.developer && <CapChip label="Designer" Icon={PenTool} color="#c2630f" bg="rgba(244,124,32,0.12)" />}
                  {/* T33: second factor active on this account */}
                  {u.twofa && <CapChip label="2FA" Icon={ShieldCheck} color="#166534" bg="rgba(22,163,74,0.10)" />}
                </div>
                {u.name && <div className="text-xs truncate" style={{ color: 'var(--fg-faint)' }}>{u.email}</div>}
                <ActivityLine u={u} windowDays={windowDays} />
              </div>

              {/* role(s) */}
              <div className="flex flex-wrap gap-1 justify-end" style={{ maxWidth: 168 }}>
                {sortRoles(rolesOfUser(u)).map(r => (   /* T1868: picker order, not click order */
                  <RoleBadge key={r} role={r} />
                ))}
              </div>

              {/* edit button */}
              <button type="button" title="Edit user"
                onClick={() => setModal({ type: 'edit', user: u })}
                className="w-7 h-7 flex items-center justify-center rounded-lg transition-colors flex-shrink-0"
                style={{ color: 'var(--fg-faint)', background: 'transparent' }}
                onMouseEnter={e => { e.currentTarget.style.background = 'var(--surface-2, #f3f4f6)'; }}
                onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
                <Pencil size={14} />
              </button>
            </div>
            );
          })}
        </div>
      )}

      {modal && (
        <UserModal
          type={modal.type} user={modal.user} tenantId={tenantId}
          currentAvatarUrl={modal.user?.avatarUrl ?? null}
          selfEmail={selfEmail} selfTwofa={!!(users || []).find(u => u.email === selfEmail?.toLowerCase())?.twofa} refreshUser={refreshUser} isDevTenant={isDevTenant}
          onClose={() => setModal(null)} onDone={onDone}
          onInvite={(email, token, emailed, inviteUrl, mailOff) => { setModal(null); load(); setInvite({ email, token, emailed, inviteUrl, mailOff }); }}
        />
      )}
      {invite && (
        <InviteLinkModal email={invite.email} token={invite.token} emailed={invite.emailed}
                         inviteUrl={invite.inviteUrl} mailOff={invite.mailOff} onClose={() => setInvite(null)} />
      )}
    </div>
  );
}
