// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ViewAsMenu.jsx — T67: the per-tenant interface MODE pill.
// Three segments: [Live | View-As | Designer]. (The edit segment used to relabel
// to "Developer" in the dev tenant; that's dropped — developer capability now
// shows ONLY via the dev-only topbar icons, so the pill reads as a uniform
// "Designer" on every tenant and developer/designer is no longer two modes here.)
// Replaces the old 2-segment pill AND the separate InterfacePublishControls
// Draft/Live toggle (which now keeps only Publish).
//
//   Live    -> render the PUBLISHED interface as my REAL roles, read-only.
//   View-As -> open a picker; preview the DRAFT as a role set / specific user /
//              owner (= everything). Apply-gated. Read-only.
//   Designer-> edit the DRAFT as me.
//
// Namespace is owned by state/interfaceView (Live=live, View-As+Designer=draft);
// this component just sets the marker + previewMode + view_as and reloads, so
// AuthContext re-reads /me and reconciles on the next load. View-As is
// PREVIEW-ONLY -- the server always enforces real roles (effective_roles ignores
// view_as); switching here only changes WHAT the client renders/reads.
import { useState, useRef, useEffect } from 'react';
import { Globe, Eye, SquarePen, Check, Users, ChevronLeft, LogOut } from 'lucide-react';
import SmartPortal from './SmartPortal';
import { MenuSurface, MenuLabel, MenuItem, MenuNote, MenuSeparator } from './MenuPrimitives';   // T1493: T963 -- a menu is composed from these, not rewritten
import { ACCENT, DESIGNER_BLUE } from '../constants';
import { activeBusinessRoles, roleLabel, sortRoles } from '../utils/roles';   // T1107: roles have no colour; T1868: one display order
import { apiGet } from '../api/client';
import { previewRoles } from '../utils/roles';
import { getInterfaceMode, shownPreviewRoles, switchInterfaceMode } from '../state/interfaceView';
import { isDeviceFrame } from '../state/deviceFrame';   // T2591
import { longPressProps } from '../utils/longPress';   // T2223: the beta entry by long-press

// T65: business slots resolved at render via activeBusinessRoles() (active-only);
// owner is handled as the exclusive "everything" option below.

// Seed the picker checkmarks from the ACTIVE preview ONLY (T67 fix #2: no more
// localStorage "remembered" set). Role preview -> those roles; owner preview
// (viewas mode, empty roles) -> ['owner']; anything else -> nothing checked.
function seedSel(user) {
  const roles = previewRoles(user);
  if (roles.length) return roles;
  return getInterfaceMode() === 'viewas' ? ['owner'] : [];
}

// T2591: the page inside the device preview has no mode of its own to choose.
export default function ViewAsMenu(props) {
  return isDeviceFrame() ? null : <ModePill {...props} />;
}

function ModePill({ user, setPreviewMode }) {
  const anchorRef = useRef(null);
  const [open, setOpen]   = useState(false);
  const [view, setView]   = useState('main');     // 'main' | 'users'
  const [users, setUsers] = useState(null);
  const [sel, setSel]     = useState(() => seedSel(user));

  const [pillHover, setPillHover] = useState(false);

  const mode       = getInterfaceMode();           // 'live' | 'viewas' | 'design'
  const active     = shownPreviewRoles(user);      // server truth, or the set just applied (T2613)
  // T63 follow-up: the edit segment is ALWAYS "Designer" now — no more "Developer"
  // relabel/recolour in the dev tenant. Developer capability is signalled purely by
  // the dev-only topbar icons (Display parameters, stats pill), which already appear
  // whenever a developer is in this Designer mode, so the pill stays uniform.
  const buildLabel = 'Designer';
  const buildColor = DESIGNER_BLUE;

  // Re-seed from server truth each time the picker opens (T67 fix #2 / #3).
  useEffect(() => { if (open) { setSel(seedSel(user)); setView('main'); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  // Picker selection. Owner is the exclusive "everything" option (T67 fix #1):
  // picking owner clears the roles; picking a role clears owner.
  const toggleRole = r => setSel(s => {
    const base = s.filter(x => x !== 'owner');
    return base.includes(r) ? base.filter(x => x !== r)
                            : activeBusinessRoles().filter(x => base.includes(x) || x === r); // canonical order
  });
  const toggleOwner = () => setSel(s => (s.includes('owner') ? [] : ['owner']));

  // ── mode switches (each reloads; AuthContext reconciles on the next load) ──
  // T1535 S3: the four-step ritual moved to state/interfaceView.js, because the
  // palette became a third caller and three copies of an ordered sequence are
  // how step three drifts. Closing the picker stays here -- that is this
  // component's own business, not part of switching the mode.
  const goLive   = async () => { setOpen(false); await switchInterfaceMode('live', { setPreviewMode }); };
  const goDesign = async () => { setOpen(false); await switchInterfaceMode('design', { setPreviewMode }); };
  // owner selection = preview the draft as EVERYTHING (no role narrowing).
  const applyPreview = async (roles) => {
    setOpen(false);
    await switchInterfaceMode('viewas', { setPreviewMode, roles });
  };

  const openUsers = async () => {
    setView('users');
    if (!users) {
      // T2506: names and roles, for the owner AND a designer (the accounts list is the owner's).
      try { const d = await apiGet('/api/view-as/users'); setUsers(d.users || []); }
      catch { setUsers(false); }   // false = could not read, which is not "nobody"
    }
  };

  // Apply enabled iff the picked set differs from what's actively previewed AND
  // is non-empty (to leave View-As, use the Live / Designer segments).
  const curSel   = seedSel(user);
  const dirty    = sel.length !== curSel.length || sel.some(r => !curSel.includes(r));
  const canApply = dirty && sel.length > 0;
  const applyRoles = sel.includes('owner') ? [] : sel;   // owner -> everything

  const viewAsLabel = mode === 'viewas'
    ? (active.length === 1 ? roleLabel(active[0])
       : active.length > 1 ? `${active.length} roles`
       : 'Owner')                     // viewas + empty roles = owner (everything)
    : 'View-As';

  // Each active segment carries its OWN colour so the three modes read as
  // visually distinct: Live = green (published; matches the LIVE-publish
  // indicator), View-As = slate (neutral preview), Designer = blue (designer
  // tier; matches the Publish button). Inactive segment = transparent.
  // The active segment is spelled out in the DOM as well as in the styling.
  // Colour and font-weight are the only signal a human needs, but they are
  // invisible to anything reading the tree: a verification session that asks
  // "which mode is the panel in?" finds no aria-pressed, no data attribute and
  // an empty className (styles are inline), so it has to infer the mode from a
  // side effect -- e.g. whether owner-only nav happens to be present. That is
  // the T1082 family: read-mode confirmed from a proxy instead of from the
  // thing itself. aria-pressed is also the correct role semantics for a
  // segmented single-choice control, so screen readers gain the same bit.
  const seg = (isActive, activeColor, icon, label, onClick, title, onContext) => (
    // T2223: longPressProps next to onContextMenu (T711 convention) -- iOS never
    // fires contextmenu and Android's is unreliable on a button, so on a phone the
    // beta entry (long-press on the active Designer segment) depended on luck.
    // The click the browser synthesises after the hold is swallowed, so the press
    // does not also switch the mode.
    <button onClick={onClick} onContextMenu={onContext} {...longPressProps(onContext)} title={title}
      aria-pressed={!!isActive} data-mode-segment={label} data-mode-active={isActive ? 'true' : 'false'}
      style={{
        padding: '3px 8px', border: 'none', cursor: 'pointer',
        display: 'flex', alignItems: 'center', gap: 4,
        background: isActive ? activeColor : 'transparent',
        color:      isActive ? '#fff' /* edablo-lint-allow-literal (white on the segment colour) */ : 'var(--fg-muted)',
        fontWeight: isActive ? 600 : 400,
      }}>
      {icon}<span className="hidden lg:inline">{label}</span>   {/* T1346: icon-only below lg -- on an iPad in portrait the full pill pushed the topbar 46 px past the edge; the title still names the mode */}
    </button>
  );

  // T67 follow-up (View-As fidelity): while previewing, the full three-segment
  // pill would leak the Live/Designer controls the previewed user never sees.
  // Collapse it to one unmistakable "Viewing as … · Exit" affordance — the ONLY
  // owner control left on screen; the rest of the topbar already matches the
  // previewed user (Publish + Deploy + Backlog + Help all gate on !previewing).
  // Exit returns to Designer (the owner's working mode). Live is intentionally
  // left with the full pill: only someone who already sees the whole pill ever
  // lands on Live, so there is nothing to hide there.
  if (mode === 'viewas') {
    // Tooltip lines: one label per previewed role, or "Owner (full access)"
    // (T1107: no colour dots -- a role is its label).
    const tooltipLines = active.length > 0
      ? active.map(r => roleLabel(r))
      : ['Owner (full access)'];
    // Only show the tooltip when the label itself doesn't tell the full story
    // (i.e. when there are multiple roles, or always — it's cheap and helpful).
    const showTooltip = pillHover && tooltipLines.length > 0;

    return (
      <div className="relative flex-shrink-0" data-panel-mode={mode}
           onMouseEnter={() => setPillHover(true)}
           onMouseLeave={() => setPillHover(false)}>
        <button onClick={goDesign}
          className="text-2xs" style={{
            display: 'flex', alignItems: 'center', gap: 5,
            padding: '3px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', cursor: 'pointer',
            background: '#6b7280', color: '#fff', fontWeight: 600, // edablo-lint-allow-literal (view-as state colour)
          }}>
          <Eye size={14} /> Viewing as {viewAsLabel}
          <span style={{ opacity: .45, fontWeight: 400 }}>·</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
            <LogOut size={12} /> Exit
          </span>
        </button>
        {showTooltip && (
          <div className="text-2xs" style={{
            position: 'absolute', top: 'calc(100% + 7px)', right: 0,
            background: 'var(--fg)', color: 'var(--surface)',
            borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '7px 11px',
            lineHeight: 1.7,
            boxShadow: 'var(--shadow-menu)',
            whiteSpace: 'nowrap', zIndex: 9999,
            pointerEvents: 'none',
          }}>
            <div className="text-2xs" style={{ fontWeight: 600, opacity: .55, marginBottom: 3, letterSpacing: '.04em', textTransform: 'uppercase' }}>
              Preview roles
            </div>
            {tooltipLines.map((t, i) => (
              <div key={i}>{t}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    // T2223: no longer `hidden sm:block` -- below 640 px the pill (and with it the
    // only beta entry, the Designer segment) simply did not exist; the Topbar now
    // gives it a second row there instead of hiding it.
    <div ref={anchorRef} className="relative flex-shrink-0" data-panel-mode={mode}>
      <div className="text-2xs flex items-center overflow-hidden rounded-lg"
           style={{ border: '1px solid var(--line)' }}>
        {seg(mode === 'live', '#16a34a', <Globe size={14}/>, 'Live', goLive,
             'Live — the published interface as your real role (read-only)')}
        {seg(mode === 'viewas', '#6b7280' /* edablo-lint-allow-literal (view-as state colour) */, <Eye size={14}/>, viewAsLabel,
             () => setOpen(o => !o), 'View-As — preview your draft as a role or user (read-only)')}
        {seg(mode === 'design', buildColor, <SquarePen size={14}/>, buildLabel, goDesign,
             `${buildLabel} — edit your draft`,
             // T84: hidden beta-build entry. While Designer mode is ACTIVE, right-
             // clicking this segment opens the "BETA BUILD" popup — BetaChannelControls
             // listens for edablo:open-beta-channel (replaces the old Ctrl+Shift+B
             // shortcut; preventDefault suppresses the native context menu).
             mode === 'design'
               ? (ev) => { ev.preventDefault(); window.dispatchEvent(new CustomEvent('edablo:open-beta-channel')); }
               : undefined)}
      </div>
      {open && (
        <SmartPortal anchor={anchorRef} onClose={() => setOpen(false)} placement="bottom-end">
          {/* T1493: composed from MenuPrimitives. Two things change on screen and
              both are the app norm catching up with this file: a selected row is
              now the T239 left rule + accent text instead of an accent-tinted
              background, and hover is the menu's `bg-canvas` rather than this
              file's own `bg-accent-bg`. */}
          <MenuSurface className="min-w-[210px]">
            {view === 'main' ? (<>
              <MenuLabel>Preview draft as</MenuLabel>
              {activeBusinessRoles().map(r => {
                const on = sel.includes(r);
                return (
                  <MenuItem key={r} onClick={() => toggleRole(r)} active={on}
                    style={{ fontWeight: on ? 600 : 400 }}
                    iconNode={<span className="w-3 flex justify-center flex-shrink-0">{on && <Check size={14}/>}</span>}>
                    {roleLabel(r)}
                  </MenuItem>
                );
              })}
              <MenuItem onClick={toggleOwner} active={sel.includes('owner')}
                style={{ fontWeight: sel.includes('owner') ? 600 : 400 }}
                title="Owner — see everything, including owner-only items"
                iconNode={<span className="w-3 flex justify-center flex-shrink-0">{sel.includes('owner') && <Check size={14}/>}</span>}>
                Owner <span className="text-fg-faint">(everything)</span>
              </MenuItem>
              {canApply && (
                <div className="px-2 pt-1">
                  <button onClick={() => applyPreview(applyRoles)}
                    className="w-full text-center px-3 py-1.5 text-xs font-semibold rounded-lg text-accent-fg transition-colors"
                    style={{ background: ACCENT }}>
                    Apply preview{sel.includes('owner') ? '' : ` (${sel.length})`}
                  </button>
                </div>
              )}
              <MenuSeparator />
              <MenuItem icon={Users} onClick={openUsers}>Preview as user…</MenuItem>
            </>) : (<>
              <MenuItem icon={ChevronLeft} onClick={() => setView('main')}>Back</MenuItem>
              <MenuLabel>Preview draft as user</MenuLabel>
              <div className="max-h-[260px] overflow-y-auto">
                {users === null && <MenuNote>Loading…</MenuNote>}
                {users === false && <MenuNote>Could not read the people. Open the list again.</MenuNote>}
                {users && users.length === 0 && <MenuNote>No users.</MenuNote>}
                {users && users.map((u, i) => {
                  const all = sortRoles(u.roles || []);   // T1868: picker order
                  const ur  = all.filter(r => r && r !== 'owner');
                  const ownerUser = all.includes('owner');
                  // Owner user -> preview as everything (empty narrowing), same as the Owner option.
                  // Two lines is what `description` IS in the primitive; stacking
                  // them by hand with flex-col would fight the row's own layout,
                  // which puts children inside a single truncating span.
                  // T2506: a person without a role sees no data; an empty set would preview everything.
                  return (
                    <MenuItem key={i} disabled={!all.length}
                      onClick={() => applyPreview(ownerUser ? [] : ur)}
                      title={all.length ? `Preview as ${u.name}` : 'No role yet, so there is nothing to preview'}
                      description={all.map(roleLabel).join(', ') || 'No role'}>
                      {u.name}
                      {/* T1249: through roleLabel, like every other role render
                          site in this file and like the Users panel this list sits
                          next to. Raw slot ids are what roleLabel falls back to for
                          an UNNAMED slot -- printing them for named ones too made the
                          list unreadable: T65 roles are opaque slots, the human name
                          is per-tenant config, so "role4" tells a reader nothing
                          about which role they are about to preview as. It rides
                          `description` now (T1493) rather than a hand-built span. */}
                    </MenuItem>
                  );
                })}
              </div>
            </>)}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
