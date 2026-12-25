// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UserPopup.jsx — popup po kliknięciu inicjałów
// Fixed positioning → widoczny niezależnie od rozmiarów/overflow sidebara
// View As przeniesione do Topbar

import { freshFileUrl } from '../state/fileLinks';   // T2615
import { useEffect, useRef } from "react";
import { LogOut, Settings2, History } from 'lucide-react';
import { useAuth }  from "../context/AuthContext";
import { isDeviceFrame } from '../state/deviceFrame';   // T2591
import { onPageSurface } from './sidebarColors';
import useEscapeKey from '../hooks/useEscapeKey';

const IcoLogout   = () => <LogOut   size={16} className="flex-shrink-0" />;

const IcoSettings = () => <Settings2 size={16} className="flex-shrink-0" />;
// T1116 S7: the backstop channel lives here rather than in the Topbar --
// a per-user list nobody opens daily does not earn shared chrome.
const IcoHistory  = () => <History   size={16} className="flex-shrink-0" />;

export default function UserPopup({ user, C, anchorRect, onClose, onOpenSettings, onOpenOperations }) {
  const { logout } = useAuth();
  const ref        = useRef(null);

  useEffect(() => {
    const handler = e => {
      if (ref.current && !ref.current.contains(e.target)) onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => { document.removeEventListener("mousedown", handler); };
  }, [onClose]);

  // T1345: Escape moves to the shared stack; click-away stays here (it has its own
  // containment test and nothing to arbitrate).
  useEscapeKey(onClose);

  const handleLogout = async () => { onClose(); await logout(); };

  const popupStyle = anchorRect
    ? { bottom: window.innerHeight - anchorRect.top + 8, left: anchorRect.left }
    : { bottom: 64, left: 8 };

  // T960: this popup floats on the PAGE's surface, so its ink and hover come
  // from surface tokens once the sidebar is on the dark tone -- see
  // onPageSurface(). Before that, C.text was a light ink here and every label
  // vanished on white; Log out only stayed legible because it hardcoded its own
  // red. That crutch is gone (T1041) -- every row inherits P.text now.
  const P = onPageSurface(C);

  // T1041: both rows share one className and one style object. Settings used to
  // carry text-xs while Log out did not, so Log out fell back to the 16px rem
  // base and rendered a third larger. Size stays a named class (T971), so the
  // shared constant -- not an inline fontSize -- is what keeps the two in step.
  const rowClass = "w-full text-left rounded-lg transition-colors text-xs";

  const rowStyle = {
    display: "flex", alignItems: "center", gap: 8,
    padding: "7px 12px", cursor: "pointer",
    color: P.text, transition: "background 0.15s", borderRadius: 'calc(8px * var(--radius-factor, 1))',
    width: "100%", textAlign: "left", background: "transparent", border: "none",
  };

  const hoverOn  = e => { e.currentTarget.style.background = P.hover; };
  const hoverOff = e => { e.currentTarget.style.background = "transparent"; };

  return (
    <div
      ref={ref}
      className="fixed z-[60] rounded-xl shadow-menu border"
      style={{ background: "var(--popover)", borderColor: C.border, width: 220, ...popupStyle }}
    >
      <div className="px-3 py-2.5" style={{ borderBottom: `1px solid ${C.border}` }}>
        <div className="flex items-center gap-2">
          {user.avatarUrl
            ? <img src={freshFileUrl(user.avatarUrl)} alt={user.initials ?? '?'} style={{ width:28, height:28, borderRadius:'50%', objectFit:'cover', flexShrink:0 }} />
            : <div className="text-2xs" style={{ width:28, height:28, borderRadius:'50%', background:'var(--accent)', display:'flex', alignItems:'center', justifyContent:'center', fontWeight:700, color:'var(--accent-fg)' /* edablo-lint-allow-literal (white initials on accent) */, flexShrink:0 }}>{user.initials ?? '?'}</div>
          }
          <p className="text-xs font-semibold" style={{ color: P.text }}>{user.name}</p>
        </div>
      </div>

      <div className="p-2 space-y-0.5">
        <button onClick={onOpenSettings}
                className={rowClass} style={rowStyle}
                onMouseEnter={hoverOn}
                onMouseLeave={hoverOff}>
          <IcoSettings /> Settings
        </button>
        {onOpenOperations && (
          <button onClick={onOpenOperations}
            className="w-full flex items-center gap-2 px-3 py-2 text-xs transition-colors"
            style={{ color: P.text }} onMouseEnter={hoverOn} onMouseLeave={hoverOff}>
            <IcoHistory /> Recent operations
          </button>
        )}
        {/* T2591: the session is one for the preview and the window around it. */}
        <button onClick={handleLogout} disabled={isDeviceFrame()} title={isDeviceFrame() ? 'Close the preview to log out' : undefined}
                className={rowClass + ' disabled:opacity-40'} style={rowStyle}
                onMouseEnter={hoverOn}
                onMouseLeave={hoverOff}>
          <IcoLogout /> Log out
        </button>
      </div>
    </div>
  );
}
