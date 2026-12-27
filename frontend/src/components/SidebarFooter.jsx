// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarFooter.jsx — dół sidebara
// Inicjały → klik → UserPopup (fixed positioning, nie przycinany przez sidebar)
// Narzędzia DEV/LIVE (wersje, logi, publish, switch) → przeniesione do UserPopup

import { freshFileUrl } from '../state/fileLinks';   // T2615
import { useState, useEffect, useRef } from "react";
import UserPopup     from "./UserPopup";
import { previewRoles } from "../utils/roles";
import { Circle } from "lucide-react";
import { useTranslation } from 'react-i18next';
import { lazyDialog } from './lazyPart';
const RecentOperationsModal = lazyDialog(() => import('./RecentOperationsModal'), 'recentops');   // T2647
const SettingsModal = lazyDialog(() => import('./SettingsModal'), 'settings');   // T2647

export default function SidebarFooter({ user, collapsed, C, menu }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [showPopup,    setShowPopup]    = useState(false);
  const [showOps,      setShowOps]      = useState(false);   // T1116 S7
  const [showSettings, setShowSettings] = useState(false);
  const [settingsTab, setSettingsTab] = useState(null);
  const [anchorRect,   setAnchorRect]   = useState(null);
  const btnRef = useRef(null);

  useEffect(()=>{
    const h=e=>{setSettingsTab(e.detail?.tab||null);setShowSettings(true);};
    window.addEventListener('edablo:open-settings',h);
    return()=>window.removeEventListener('edablo:open-settings',h);
  },[]);

  if (!user) return null;

  const isOwner     = user?.real_role === "owner";
  const isViewingAs = previewRoles(user).length > 0;

  // Owner (not previewing): ring, no fill. Non-owner or previewing: subtle
  // active-icon tint. (DEV orange fill removed — the topbar tools already signal
  // dev/preview state, so the avatar tint was a redundant environment tell.)
  const isActualOwner  = isOwner && !isViewingAs;
  const initialsBg     = isActualOwner ? "transparent" : `${C.active}22`;
  const initialsColor  = C.active;
  const initialsBorder = isActualOwner ? `1.5px solid ${C.border}` : "none";

  const handleOpenPopup = () => {
    if (btnRef.current) setAnchorRect(btnRef.current.getBoundingClientRect());
    setShowPopup(p => !p);
  };

  return (
    <>
      {showSettings && <SettingsModal onClose={() => setShowSettings(false)} C={C} user={user} menu={menu} initialTab={settingsTab} />}

      {showOps && <RecentOperationsModal onClose={() => setShowOps(false)} />}

      {showPopup && (
        <UserPopup
          user={user}
          C={C}
          anchorRect={anchorRect}
          onClose={() => setShowPopup(false)}
          onOpenSettings={() => { setShowSettings(true); setShowPopup(false); }}
          onOpenOperations={() => { setShowOps(true); setShowPopup(false); }}
        />
      )}

      <div
        className="flex-shrink-0 px-2.5 py-2.5"
        style={{ borderTop: `1px solid ${C.border}` }}
      >
        <div className="flex items-center gap-2">

          {/* Inicjały */}
          <button data-tap
            ref={btnRef}
            onClick={handleOpenPopup}
            title={tc('chrome.account')}
            className="rounded-full flex items-center justify-center text-xs font-medium flex-shrink-0
                       transition-all hover:opacity-80"
            style={{
              width: 32, height: 32,
              background: user.avatarUrl ? 'transparent' : initialsBg,
              color:      initialsColor,
              border:     user.avatarUrl ? 'none' : initialsBorder,
              overflow:   'hidden',
              padding:    0,
            }}
          >
            {user.avatarUrl
              ? <img src={freshFileUrl(user.avatarUrl)} alt={user.initials ?? '?'} style={{ width:'100%', height:'100%', objectFit:'cover' }} />
              : (user.initials ?? "?")}
          </button>

          {/* Imię — tylko na rozwinietym */}
          {!collapsed && (
            <div className="flex-1 min-w-0">
              <p className="text-xs font-semibold truncate" style={{ color: C.text }}>
                {user.name}
              </p>
              {user.tenant_name && (
                <p className="text-2xs truncate mt-0.5 flex items-center gap-0.5"
                   style={{ color: C.active, opacity: 0.75 }}>
                                    <Circle size={7} fill="currentColor" strokeWidth={0} className="flex-shrink-0" /> {/* edablo-lint-allow-icon-size (status dot, not a glyph) */}
                  {user.tenant_name}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
