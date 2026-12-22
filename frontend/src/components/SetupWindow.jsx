// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SetupWindow.jsx
// T309 -- ONE shell for every widget-setup surface: a floating window that can
// dock to either screen edge.
//
// Before this, two frame implementations solved the same job and diverged:
// WidgetConfigPanel carried its own floating window (header drag + 4-corner
// resize) while the record designer's WidgetInspector / SectionInspector
// carried a left-docked fixed panel whose geometry lived on the SHARED layout
// JSON. Every difference between them was a bug class: the dock clamped
// against the record card (T305), position:fixed anchored to a transformed
// ancestor instead of the viewport (T273 family), and portaled panels tripped
// host click-away closers. The shell owns all of that once:
//
// - Three placements: float / dock-left / dock-right. The header buttons
//   toggle docking (clicking the active side floats again); dragging the
//   header while docked also undocks and the window follows the cursor.
// - T1295 -- a fourth STATE, orthogonal to the three placements: `railed`.
//   Collapsed, the window keeps its docked edge but shrinks to the width of
//   its own icon rail (48 px): chrome gone, content gone, chapter icons left.
//   Clicking a chapter expands the window back to the dock width it had AND
//   opens that chapter, which is the whole point -- the panel gets out of the
//   way without being closed, and comes back aimed at what you wanted.
//   Offered ONLY to a host that passes `railContent`, because the shell has no
//   idea what a 48 px version of someone else's body should look like; hosts
//   without it (DevStatsPill, the record-designer inspectors) show no button
//   and behave exactly as before. `onRailedChange` exists because a host with
//   a click-away closer MUST suppress it while railed -- a parked rail whose
//   reason for existing is "click around the canvas freely" would otherwise
//   close on the first canvas click.
// - Geometry is a PER-USER workstation preference (localStorage via
//   utils/storage, keyed per surface by storageKey), NOT part of any shared
//   layout/config JSON. The float rect and the dock width are remembered
//   separately, so switching modes restores each one's size.
// - Always portal(document.body): position:fixed anchors to the real
//   viewport even when the host sits inside a transformed ancestor
//   (react-grid-layout tiles, modal cards).
// - Root carries data-setup-panel: outside-click closers (RecordLayoutModal)
//   must ignore clicks inside it -- same contract as data-portal.
// - EXACTLY ONE setup window is open app-wide (T772). This rule belongs to the
//   shell, not to the hosts: a host only ever knows its own open-state, so
//   enforcing it host-side means every one of them must remember to clear every
//   OTHER host's -- a rule that decays with each new surface. InterfacePage
//   carries three such states and openViewConfig cleared two, so a section
//   setup plus a view setup stacked two frames on identical coordinates (same
//   storageKey) and read as one window until you closed the top one. A
//   module-level registry makes it structural: mounting evicts the incumbent
//   through its own onClose and inherits its geometry, so the change reads as
//   one window swapping contents.
//   OPT-OUT via exclusive={false} (T989): a surface that exists to be WATCHED
//   while you operate the app -- the dev stats window -- must neither evict a
//   setup window nor be evicted by one, since the whole point is seeing the
//   numbers move as you click. It also skips the geometry inheritance, which
//   would otherwise fling it onto the setup window's dock.
//
// Hosts keep ALL state and content; the shell is pure chrome around
// {children}. Text selection is suppressed on <body> only WHILE a drag /
// resize is tracking, so inputs inside the body stay selectable.

import { useState, useRef, useEffect } from 'react';
import portal from '../utils/portal';
import { X, PanelLeft, PanelRight, Minimize2 } from 'lucide-react';
import { readJSON, writeJSON } from '../utils/storage';
import { ResizeHandle } from '../hooks/useModalResize';
import startPointerDrag from '../utils/pointerDrag';
import useNarrowViewport from '../hooks/useNarrowViewport';

const TOP = 52;                 // app topbar height -- docks start below it
const MIN_W = 300, MIN_H = 320; // float minimums (docks share MIN_W)
const MAX_DOCK_VW = 0.9;        // dock width ceiling (T305)
const RAIL_W = 48;              // collapsed width -- matches ConfigNavRail's own `w-12`

function clampFloat(r) {
  const w = Math.max(MIN_W, Math.min(Math.round(r.w || 460), window.innerWidth - 24));
  const h = Math.max(MIN_H, Math.min(Math.round(r.h || 560), window.innerHeight - TOP - 12));
  const x = Math.max(0, Math.min(r.x ?? Math.round((window.innerWidth - w) / 2), window.innerWidth - 100));
  const y = Math.max(0, Math.min(r.y ?? Math.max(60, Math.round((window.innerHeight - h) / 2)), window.innerHeight - 40));
  return { x, y, w, h };
}
const DEFAULT_DOCK_MIN_W = 540;   // 176 px of it is the chapter rail
const clampDockW = (w) => Math.max(MIN_W, Math.min(Math.round(w), Math.round(window.innerWidth * MAX_DOCK_VW)));

// The one open window, app-wide. An entry is a stable object holding one mounted
// shell's live onClose + geometry. A newcomer READS the incumbent's geometry
// during render (pure, so StrictMode's double render is harmless) and CLOSES it
// from an effect, where side effects belong.
let openWin = null;

export default function SetupWindow({
  storageKey, title, icon = null, actions = null, onClose,
  zIndex = 50, defaultMode = 'float', defaultRect = null,
  // T1295: (expand) => node. Present = this surface can collapse to a rail.
  // T1296: onFrameChange reports BOTH facts a host body needs from the frame --
  // whether it is railed (suppress click-away) and which screen edge it hugs
  // (put the nav rail against it). Replaces T1295's onRailedChange, which had
  // exactly one consumer and shipped the same afternoon.
  railContent = null, onFrameChange = null,
  // T1051 S1 (the maintainer 2026-08-17): setup windows are RECESSED -- the body is
  // `canvas`, not `surface`. That is what makes the rule "white means editable"
  // legible, the same rule record details already follow: a grey reading
  // surface, white only where you type. It also works in dark mode without a
  // second recipe, because canvas is DARKER than surface there, so the panel
  // recedes and the controls rise in both themes.
  bgClass = 'bg-canvas', floatBorder = '1.5px solid var(--line)',
  frameRef = null, exclusive = true, children,
}) {
  // This shell's slot in the registry: stable identity, fields refreshed each render.
  const entry = useRef({ close: null, geo: null }).current;
  entry.close = onClose;
  const [geo, setGeo] = useState(() => {
    // Land exactly where the window being replaced sat (dock side and size
    // included), so the change reads as a swap instead of a second panel
    // appearing somewhere else. Falls through to the saved/default seed when
    // this is the only window.
    const out = exclusive && openWin && openWin !== entry ? openWin.geo : null;
    if (out) return { mode: out.mode, dockW: clampDockW(out.dockW), railed: !!out.railed, ...clampFloat(out) };
    const saved = readJSON(storageKey) || {};
    const seed = (typeof defaultRect === 'function' ? defaultRect() : defaultRect) || {};
    return {
      mode: ['float', 'dock-left', 'dock-right'].includes(saved.mode) ? saved.mode : defaultMode,
      dockW: clampDockW(saved.dockW || Math.max(DEFAULT_DOCK_MIN_W, Math.round(window.innerWidth * 0.2))),   // T2385: 20% of a laptop screen is ~290 px, and the controls of a record setup ran out of it
      railed: !!saved.railed,
      ...clampFloat({ ...seed, ...saved }),
    };
  });
  // Persist quietly after interactions settle (drags fire many sets a second).
  useEffect(() => {
    const t = setTimeout(() => writeJSON(storageKey, geo), 300);
    return () => clearTimeout(t);
  }, [geo, storageKey]);

  const geoRef = useRef(geo); geoRef.current = geo;
  entry.geo = geo;

  // Take the floor. The incumbent is dismissed through its OWN onClose so the
  // host that renders it drops the state behind it -- evicting it any other way
  // would leave that host convinced its panel is still on screen. When the
  // outgoing window unmounts in the same commit (one host swapping between two
  // of its own panels) its cleanup has already cleared the slot, so there is
  // nothing to close and no double-close.
  useEffect(() => {
    if (!exclusive) return undefined;   // T989: watch-along windows stay out of the registry
    const prev = openWin;
    openWin = entry;
    if (prev && prev !== entry) prev.close?.();
    return () => { if (openWin === entry) openWin = null; };
  }, [entry, exclusive]);

  // T857: one pointer-based drag behind all three gestures (header move, dock
  // edge, corners). The callbacks are untouched -- a PointerEvent carries
  // clientX/clientY exactly like the MouseEvent they were written against.
  const track = (e, move) => startPointerDrag(e, { onMove: move });

  // Header drag: moves the float window; while docked it UNDOCKS past a small
  // threshold and the window follows the cursor (grab point near the header).
  const onHeaderDown = (e) => {
    if (e.button !== 0) return;
    if (e.target.closest('button,input,select,textarea,a,[data-no-drag]')) return;
    e.preventDefault();
    const g0 = geoRef.current;
    const s = { sx: e.clientX, sy: e.clientY, ox: g0.x, oy: g0.y, undock: g0.mode !== 'float', started: false };
    track(e, (mv) => {
      if (!s.started && Math.abs(mv.clientX - s.sx) + Math.abs(mv.clientY - s.sy) < 5) return;
      if (!s.started && s.undock) {
        s.ox = mv.clientX - Math.min(geoRef.current.w, 460) / 2;
        s.oy = mv.clientY - 16;
        s.sx = mv.clientX; s.sy = mv.clientY;
        setGeo((g) => ({ ...g, mode: 'float' }));
      }
      s.started = true;
      setGeo((g) => ({
        ...g,
        x: Math.max(0, Math.min(window.innerWidth - 100, s.ox + (mv.clientX - s.sx))),
        y: Math.max(0, Math.min(window.innerHeight - 40, s.oy + (mv.clientY - s.sy))),
      }));
    });
  };

  const onCornerDown = (e, corner) => {
    if (e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    const g0 = geoRef.current;
    const s = { sx: e.clientX, sy: e.clientY, x: g0.x, y: g0.y, w: g0.w, h: g0.h };
    track(e, (mv) => {
      const dx = mv.clientX - s.sx, dy = mv.clientY - s.sy;
      let { x, y, w, h } = s;
      if (corner.includes('e')) w = Math.max(MIN_W, s.w + dx);
      if (corner.includes('s')) h = Math.max(MIN_H, s.h + dy);
      if (corner.includes('w')) { w = Math.max(MIN_W, s.w - dx); x = Math.min(s.x + s.w - MIN_W, s.x + dx); }
      if (corner.includes('n')) { h = Math.max(MIN_H, s.h - dy); y = Math.min(s.y + s.h - MIN_H, s.y + dy); }
      setGeo((g) => ({ ...g, x, y, w: Math.round(w), h: Math.round(h) }));
    });
  };

  const onDockEdgeDown = (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const side = geoRef.current.mode;
    track(e, (mv) => {
      const w = side === 'dock-left' ? mv.clientX : window.innerWidth - mv.clientX;
      setGeo((g) => ({ ...g, dockW: clampDockW(w) }));
    });
  };

  const toggleDock = (m) => setGeo((g) => ({ ...g, mode: g.mode === m ? 'float' : m }));

  // Collapsing a FLOATING window would leave a 48 px sliver adrift in the
  // middle of the canvas, so collapse always parks it on an edge: the one it
  // already occupies, or -- from float -- whichever half of the viewport its
  // centre sits in, which is the edge the user was already leaning toward.
  const collapse = () => setGeo((g) => ({
    ...g,
    railed: true,
    mode: g.mode !== 'float' ? g.mode
      : (g.x + g.w / 2 > window.innerWidth / 2 ? 'dock-right' : 'dock-left'),
  }));
  const expand = () => setGeo((g) => ({ ...g, railed: false }));

  const railed = !!railContent && geo.railed;
  // T2192: on a phone neither a float nor a dock leaves room for the controls (a 300 px window half off a
  // 390 px screen left the formula bar 72 px). There the window is the whole screen under the topbar. Only
  // the drawing changes: the saved float / dock geometry stays what the user chose on a desktop.
  const sheet = useNarrowViewport() && exclusive && !railed;
  // A FLOATING window hugs no edge, so its rail stays on the left, where every
  // other left-nav in the app lives -- there is nothing to be flush with.
  const side = geo.mode === 'dock-right' ? 'right' : 'left';
  useEffect(() => { onFrameChange?.({ railed, side }); }, [railed, side, onFrameChange]);

  // T2185: a window docked RIGHT publishes the width it takes as
  // --setup-dock-right, so a host pinned to the same edge (the record-layout
  // drawer) can step aside instead of disappearing under it. Exclusive windows
  // only -- exactly one exists, so one writer owns the variable; cleared on
  // float, dock-left and unmount.
  const dockRightW = exclusive && !sheet && geo.mode === 'dock-right' ? (railed ? RAIL_W : geo.dockW) : 0;
  useEffect(() => {
    if (!dockRightW) return undefined;
    const root = document.documentElement;
    root.style.setProperty('--setup-dock-right', `${dockRightW}px`);
    return () => root.style.removeProperty('--setup-dock-right');
  }, [dockRightW]);

  const docked = geo.mode !== 'float';
  const style = sheet
    ? { left: 0, right: 0, top: TOP, bottom: 0, zIndex }
    : railed
    ? { [geo.mode === 'dock-left' ? 'left' : 'right']: 0, top: TOP, bottom: 0, width: RAIL_W, zIndex }
    : geo.mode === 'dock-left'
    ? { left: 0, top: TOP, bottom: 0, width: geo.dockW, zIndex }
    : geo.mode === 'dock-right'
      ? { right: 0, top: TOP, bottom: 0, width: geo.dockW, zIndex }
      : { left: geo.x, top: geo.y, width: geo.w, height: geo.h, zIndex, border: floatBorder };

  const dockBtn = (m, Icon, label) => (
    <button onClick={() => toggleDock(m)} title={geo.mode === m ? 'Undock (float)' : label}
      className={`flex items-center justify-center w-6 h-6 rounded-lg transition-colors ${geo.mode === m ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-muted'}`}>
      <Icon size={14} />
    </button>
  );

  return portal(
    <div ref={frameRef} data-setup-panel
      className={`fixed ${bgClass} shadow-modal flex flex-col print:hidden ${docked ? (geo.mode === 'dock-left' ? 'border-r border-line' : 'border-l border-line') : 'rounded-xl overflow-hidden'}`}
      style={style}>
      {railed ? (
        <div className="flex flex-col flex-1 min-h-0 overflow-hidden">
          {typeof railContent === 'function' ? railContent(expand) : railContent}
        </div>
      ) : (<>
      <div onPointerDown={sheet ? undefined : onHeaderDown}
      // T1051 S3: surface-2, not canvas. The rail and the title bar are the
      // window's CHROME -- one layer above the body, not the body itself. While
      // the panel was white, canvas chrome read fine; once the body became canvas
      // the rail was grey on grey and leaned entirely on its 1px border.
        className={`edablo-drag-surface flex items-center gap-2 px-3 py-2 border-b border-line shrink-0 cursor-move select-none bg-surface-2 ${docked ? '' : 'rounded-t-xl'}`}>
        {icon && <span className="text-fg-faint shrink-0">{icon}</span>}
        <span className="flex-1 min-w-0 truncate">{title}</span>
        {actions}
        <span className="w-px h-4 bg-line mx-0.5 shrink-0" />
        {!sheet && dockBtn('dock-left', PanelLeft, 'Dock left')}
        {!sheet && dockBtn('dock-right', PanelRight, 'Dock right')}
        {railContent && (
          <button onClick={collapse} title="Collapse to icon rail"
            className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-muted transition-colors">
            <Minimize2 size={14} />
          </button>
        )}
        {onClose && (
          <button onClick={onClose} title="Close"
            className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-muted transition-colors">
            <X size={14} />
          </button>
        )}
      </div>
      <div className="flex flex-col flex-1 min-h-0 overflow-hidden">{children}</div>
      {sheet ? null : docked ? (
        <div onPointerDown={onDockEdgeDown} title="Resize"
          className={`edablo-drag-surface absolute top-0 w-1.5 h-full cursor-col-resize hover:bg-accent-tint/40 ${geo.mode === 'dock-left' ? 'right-0' : 'left-0'}`} />
      ) : (
        ['nw', 'ne', 'sw'].map((c) => (
          <div key={c} onPointerDown={(e) => onCornerDown(e, c)} className="edablo-drag-surface absolute w-4 h-4 z-10"
            style={{
              cursor: `${c}-resize`,
              ...(c === 'sw' ? { left: 0, bottom: 0 } : c === 'ne' ? { right: 0, top: 0 } : { left: 0, top: 0 }),
            }} />
        )).concat(
          // T989 S8: the bottom-right corner wears the house resize grip
          // (T746) instead of a fourth invisible hitbox. Four hidden corners
          // meant the window WAS resizable and read as fixed -- an affordance
          // that exists but is not drawn is one nobody uses. SE only, matching
          // every other resizable surface; the other three stay silent extras.
          <ResizeHandle key="se" onPointerDown={(e) => onCornerDown(e, 'se')} />
        )
      )}
      </>)}
    </div>,
    document.body
  );
}
