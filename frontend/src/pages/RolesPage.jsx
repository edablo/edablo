// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/RolesPage.jsx — Workspace > Roles (owner-only).
// Define the roles available in this workspace (opaque slot pool: owner +
// role1..role20). Per active slot the owner renames it, recolours it, and can
// deactivate it (owner is locked: always active). Each row carries a live
// user-count badge — hover it to peek the users holding that role, click it to
// jump to Users pre-filtered by that role. Relocated out of the Settings modal
// (the T65 S2 editor lived in RolesSettingsTab) so every owner admin surface
// lives in the sidebar's Workspace group.
// Data: GET /api/roles (config) + GET /api/provision/users (counts + per-role
// lists). Save: PUT /api/roles -> setRolesConfig() refreshes every picker/badge
// app-wide without a reload.
import { freshFileUrl } from '../state/fileLinks';   // T2615
import { useState, useEffect, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Tags, Plus, Loader2, AlertTriangle, X, RotateCcw, ChevronRight, Users, GripVertical } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { apiGet, apiFetch } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { showToast } from '../utils/toast';
import { ACCENT } from '../constants';
import { setRolesConfig, ROLE_POOL, rolesOf } from '../utils/roles';
import RowScopePanel from '../components/RowScopePanel';   // T1744: which ROWS each role may see
import RoleSightPanel from '../components/RoleSightPanel'; // T2161: what a role sees, measured -- and the switch

const clone = (o) => JSON.parse(JSON.stringify(o));
const BUSINESS = ROLE_POOL.slice(1);   // role1..role20

// One draggable role row (T879). Deliberately module-level rather than an inline
// closure inside RolesPage: a component re-created on every render remounts, and
// a remounted useSortable loses its drag mid-gesture. The row body arrives as a
// render prop instead, so it still reads the page's own closures (patchSlot,
// CountBadge) without this wrapper knowing anything about them.
function SortableRow({ id, children }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} {...attributes} className="border-b"
      style={{ borderColor: 'var(--line)', transform: CSS.Transform.toString(transform), transition,
               opacity: isDragging ? 0.4 : 1, position: 'relative', zIndex: isDragging ? 10 : undefined,
               background: isDragging ? 'var(--surface)' : undefined }}>
      {children({ listeners })}
    </div>
  );
}

export default function RolesPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';

  const [cfg, setCfg]     = useState(null);   // working config {slot:{label,active,order}}
  const [orig, setOrig]   = useState(null);   // pristine snapshot for dirty-check
  const [users, setUsers] = useState([]);     // full user objects (counts + lists)
  const [busy, setBusy]   = useState(false);
  const [err, setErr]     = useState('');
  const [confirmOff, setConfirmOff] = useState(null);  // slot pending in-use deactivate confirm
  const [hoverSlot, setHoverSlot]   = useState(null);  // slot whose user popover is open
  // Reorder sensor (T879). The 5px activation distance keeps a plain click on the
  // label input / deactivate X from being swallowed as a drag.
  const sensors = useDndSensors();

  const load = useCallback(async () => {
    try {
      const r = await apiGet('/api/roles');
      const c = r?.config || {};
      setCfg(clone(c));
      setOrig(clone(c));
      setErr('');
      try { const u = await apiGet('/api/provision/users'); setUsers(u?.users || []); }
      catch { /* counts are optional */ }
    } catch (e) { setErr(e?.message || 'Failed to load roles'); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const usersByRole = useMemo(() => {
    const m = {};
    (users || []).forEach((u) => rolesOf(u).forEach((r) => { (m[r] = m[r] || []).push(u); }));
    return m;
  }, [users]);

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center" style={{ color: 'var(--fg-faint)' }}>
        <Tags size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }
  if (err && !cfg) {
    return (
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-3xl mx-auto"><p className="text-xs" style={{ color: '#dc2626' }}>{err}</p></div>
      </div>
    );
  }
  if (!cfg) {
    return (
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-3xl mx-auto flex items-center gap-2 text-xs" style={{ color: 'var(--fg-faint)' }}>
          <Loader2 size={14} className="animate-spin" /> Loading&hellip;
        </div>
      </div>
    );
  }

  // Display position of a slot: the owner-set `order`, falling back to the pool
  // index so a config written before T879 renders exactly as it always did.
  const orderOf = (s) => (Number.isFinite(cfg[s]?.order) ? cfg[s].order : BUSINESS.indexOf(s) + 1);
  const activeSlots  = BUSINESS.filter((s) => cfg[s]?.active)
    .sort((a, b) => orderOf(a) - orderOf(b) || BUSINESS.indexOf(a) - BUSINESS.indexOf(b));
  const nextInactive = BUSINESS.find((s) => !cfg[s]?.active);
  const dirty = JSON.stringify(cfg) !== JSON.stringify(orig);

  const patchSlot = (slot, patch) => setCfg((c) => ({ ...c, [slot]: { ...c[slot], ...patch } }));
  // A newly activated slot lands at the END of the list rather than at its pool
  // index: the owner just clicked "Add a role", so the new row belongs where they
  // are looking, not dropped into the middle of an order they arranged by hand.
  const addRole = () => {
    if (!nextInactive) return;
    const last = activeSlots.reduce((m, s) => Math.max(m, orderOf(s)), 0);
    patchSlot(nextInactive, { active: true, order: last + 1 });
  };
  const askDeactivate = (slot) => {
    if ((usersByRole[slot]?.length || 0) > 0) { setConfirmOff(slot); return; }
    patchSlot(slot, { active: false });
  };
  // A drop renumbers EVERY active slot 1..n from its new position rather than
  // patching just the two rows that moved. Rewriting the whole run keeps `order`
  // dense and collision-free, so the server-side tie-break never has to arbitrate
  // between two slots claiming the same position.
  const handleDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = activeSlots.indexOf(active.id);
    const to   = activeSlots.indexOf(over.id);
    if (from < 0 || to < 0) return;
    const next = arrayMove(activeSlots, from, to);
    setCfg((c) => {
      const out = { ...c };
      next.forEach((slot, i) => { out[slot] = { ...out[slot], order: i + 1 }; });
      return out;
    });
  };

  const goToUsers = (slot) => navigate('/workspace/users?role=' + encodeURIComponent(slot));

  const save = async () => {
    setBusy(true); setErr('');
    try {
      const roles = {};
      BUSINESS.forEach((s) => {
        roles[s] = { label: (cfg[s]?.label || '').trim(),
                     active: !!cfg[s]?.active, order: orderOf(s) };
      });
      const res = await apiFetch('/api/roles', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roles }),
      });
      if (!res.ok) throw new Error(await res.text().catch(() => 'Save failed'));
      const data = await res.json();
      setRolesConfig(data);                 // app-wide refresh of labels/colours/active
      setCfg(clone(data.config));
      setOrig(clone(data.config));
      showToast('Roles updated', 'success');
    } catch (e) { setErr(e?.message || 'Save failed'); showToast(e?.message || 'Save failed'); }
    finally { setBusy(false); }
  };

  const reset = () => { setCfg(clone(orig)); setConfirmOff(null); };

  // ── count badge: hover = peek the users, click = open Users filtered ────────
  // T1107: monochrome -- the accent tint, like every other count pill.
  const CountBadge = ({ slot }) => {
    const list = usersByRole[slot] || [];
    const n = list.length;
    const open = hoverSlot === slot;
    return (
      <div style={{ position: 'relative', flexShrink: 0 }}
           onMouseEnter={() => setHoverSlot(slot)}
           onMouseLeave={() => setHoverSlot((s) => (s === slot ? null : s))}>
        <button type="button" onClick={() => goToUsers(slot)}
          title={n ? `View ${n} user${n > 1 ? 's' : ''} in Users` : 'No users yet — open Users'}
          className="text-2xs inline-flex items-center gap-1 rounded-full transition-opacity"
          style={{ padding: '2px 9px', fontWeight: 600,
                   background: 'var(--accent-bg)', color: ACCENT, border: '1px solid var(--line)', cursor: 'pointer' }}>
          <Users size={12} /> {n}
        </button>
        {open && (
          <div className="rounded-lg shadow-menu"
            style={{ position: 'absolute', top: 'calc(100% + 4px)', right: 0, zIndex: 60,
                     minWidth: 184, maxWidth: 280, maxHeight: 224, overflowY: 'auto',
                     background: 'var(--popover, #fff)', border: '1px solid var(--line)', padding: 6 }}>
            {n === 0 ? (
              <p className="text-2xs px-1.5 py-1.5" style={{ color: 'var(--fg-faint)' }}>No users hold this role yet.</p>
            ) : (
              <>
                {list.map((u) => (
                  <div key={u.row_id ?? u.email} className="flex items-center gap-2 px-1.5 py-1">
                    <span style={{ width: 22, height: 22, borderRadius: '50%', flexShrink: 0, overflow: 'hidden',
                                   background: 'var(--surface-2, #e5e7eb)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>
                      {u.avatarUrl
                        ? <img src={freshFileUrl(u.avatarUrl)} alt="" loading="lazy" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        : <span className="text-2xs" style={{ fontWeight: 600, color: 'var(--fg-muted)' }}>{(u.name || u.email || '?').slice(0, 1).toUpperCase()}</span>}
                    </span>
                    <span className="text-2xs truncate" style={{ color: 'var(--fg)' }}>{u.name || u.email}</span>
                  </div>
                ))}
                <button type="button" onClick={() => goToUsers(slot)}
                  className="flex items-center justify-center gap-1 w-full px-1.5 py-1.5 mt-1 text-2xs font-medium rounded-lg"
                  style={{ color: ACCENT, background: 'transparent', border: 'none', borderTop: '1px solid var(--line)', cursor: 'pointer' }}>
                  Manage in Users <ChevronRight size={12} />
                </button>
              </>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Tags size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Roles</h1>
        </div>

        <div className="rounded-xl shadow-sm p-5" style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
          <p className="text-xs mb-4" style={{ color: 'var(--fg-muted)' }}>
            Name and activate the roles available in this workspace. Only active roles appear
            when assigning users or restricting what each role can see. Hover a count to see who holds
            the role; click it to manage those users.
          </p>

          {/* Owner (locked) */}
          <div className="flex items-center gap-2.5 py-1.5 border-b" style={{ borderColor: 'var(--line)' }}>
            <span style={{ width: 14, flexShrink: 0 }} aria-hidden="true" />
            <span className="flex-1 text-sm font-medium truncate" style={{ color: 'var(--fg)' }}>{cfg.owner?.label || 'Owner'}</span>
            <span className="text-2xs whitespace-nowrap" style={{ color: 'var(--fg-faint)' }}>full access &middot; always on</span>
            <CountBadge slot="owner" />
          </div>

          {/* Active business slots — drag the handle to reorder (T879) */}
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
            <SortableContext items={activeSlots} strategy={verticalListSortingStrategy}>
              {activeSlots.map((slot) => (
                <SortableRow key={slot} id={slot}>{({ listeners }) => (<>
                  <div className="flex items-center gap-2.5 py-1.5">
                    <span {...listeners} title="Drag to reorder"
                      style={{ cursor: 'grab', display: 'inline-flex', lineHeight: 0, flexShrink: 0, touchAction: 'none' }}>
                      <GripVertical size={14} style={{ color: 'var(--fg-faint)' }} />
                    </span>
                    <input
                      value={cfg[slot]?.label || ''}
                      onChange={(e) => patchSlot(slot, { label: e.target.value })}
                      placeholder={slot}
                      maxLength={32}
                      className="flex-1 px-2 py-1 text-xs rounded-lg border outline-none"
                      style={{ borderColor: 'var(--line)', background: 'transparent', color: 'var(--fg)' }}
                    />
                    <CountBadge slot={slot} />
                    <button type="button" onClick={() => askDeactivate(slot)} title="Deactivate role"
                      className="w-6 h-6 flex items-center justify-center rounded-lg flex-shrink-0"
                      style={{ color: 'var(--fg-faint)', background: 'transparent', border: 'none', cursor: 'pointer' }}
                      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--surface-2)'; e.currentTarget.style.color = '#ef4444'; }}
                      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.color = 'var(--fg-faint)'; }}>
                      <X size={14} />
                    </button>
                  </div>

                  {confirmOff === slot && (
                    <div className="flex items-start gap-2 py-2 px-2 mb-2 rounded-lg"
                         style={{ background: '#fffbeb', border: '1px solid #fde68a' }}>
                      <AlertTriangle size={14} style={{ color: '#b45309', flexShrink: 0, marginTop: 1 }} />
                      <span className="flex-1 text-2xs" style={{ color: '#92400e' }}>
                        {usersByRole[slot]?.length} user{usersByRole[slot]?.length > 1 ? 's' : ''} still hold this role.
                        They keep it, but it can't be assigned again until reactivated. Deactivate anyway?
                      </span>
                      <button type="button" onClick={() => setConfirmOff(null)}
                        className="px-2 py-0.5 text-2xs rounded-lg" style={{ color: '#92400e', background: 'transparent', border: 'none', cursor: 'pointer' }}>
                        Cancel
                      </button>
                      <button type="button" onClick={() => { patchSlot(slot, { active: false }); setConfirmOff(null); }}
                        className="px-2 py-0.5 text-2xs rounded-lg text-white" style={{ background: '#b45309', border: 'none', cursor: 'pointer' }}>
                        Deactivate
                      </button>
                    </div>
                  )}
                </>)}</SortableRow>
              ))}
            </SortableContext>
          </DndContext>

          {/* Add a role */}
          {nextInactive ? (
            <button type="button" onClick={addRole}
              className="flex items-center gap-1.5 mt-3 px-2.5 py-1.5 text-xs rounded-lg border"
              style={{ borderColor: 'var(--line)', color: 'var(--fg)', background: 'transparent', cursor: 'pointer' }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--surface-2)'; }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}>
              <Plus size={14} /> Add a role
            </button>
          ) : (
            <p className="text-2xs opacity-40 mt-3" style={{ color: 'var(--fg)' }}>All 20 role slots are in use.</p>
          )}

          {/* Save bar */}
          <div className="flex items-center gap-2 mt-5 pt-3" style={{ borderTop: '1px solid var(--line)' }}>
            <button type="button" onClick={save} disabled={busy || !dirty}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg text-accent-fg disabled:opacity-40"
              style={{ background: ACCENT, border: 'none', cursor: busy || !dirty ? 'default' : 'pointer' }}>
              {busy && <Loader2 size={14} className="animate-spin" />} {busy ? 'Saving…' : 'Save changes'}
            </button>
            {dirty && !busy && (
              <button type="button" onClick={reset}
                className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg"
                style={{ color: 'var(--fg)', background: 'transparent', border: '1px solid var(--line)', cursor: 'pointer' }}>
                <RotateCcw size={12} /> Reset
              </button>
            )}
            {err && <span className="text-2xs" style={{ color: '#dc2626' }}>{err}</span>}
          </div>
        </div>

        {/* T1744. Below the slot editor, not beside it: a role has to EXIST
            before restricting what it sees, and the order on the page is the
            order of the two decisions. Its own card because it saves per rule,
            immediately -- this page's Save bar belongs to the slot config and
            must not look as though it also commits a security boundary. */}
        <RowScopePanel />

        {/* T2161 pt 4. Last on the page on purpose: it MEASURES the result of
            everything above (roles, row rules) plus the lists of every page and
            record card, and the switch that puts the measurement in force sits
            inside it -- so the look comes before the click. */}
        <RoleSightPanel users={users} />
      </div>
    </div>
  );
}
