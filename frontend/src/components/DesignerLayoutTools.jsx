// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DesignerLayoutTools.jsx — the Designer's layout buttons in the Topbar:
// layout lock, layout guides, overlay-width reset.
//
// T2223: moved out of Topbar.jsx as they were (same state, same events, same
// markup), because the Topbar function had reached its size cap and these three
// own all of their state -- nothing else in the Topbar reads layoutLocked,
// showBorders or the resizable-overlay counter. Rendered as a fragment, so the
// buttons stay direct flex items of the bar. Mounted always and gated inside on
// `editMode`, so the state lives exactly as long as it did in the Topbar.
import { useEffect, useState } from 'react';
import { BoxSelect, FoldHorizontal, Lock } from 'lucide-react';
import { readRaw, writeRaw, LAYOUT_LOCK_KEY } from '../utils/storage';
import { useLayoutGuides, setLayoutGuides } from '../state/layoutGuides';   // T2305

export default function DesignerLayoutTools({ editMode }) {
  const showBorders = useLayoutGuides();   // T2305: one value, read at mount by every canvas
  // T998 S2: layout lock. Dragging a section or a widget by finger needs
  // `touch-action: none` on its handle, which is exactly what makes a stray
  // touch reposition things while reading. Rather than guess a threshold that
  // separates "scroll" from "move" (T994 tried and it cost more than it gave),
  // this hands the choice to the person: lock while inspecting, unlock while
  // arranging. Persisted, because on a phone a reload mid-session is normal and
  // silently re-arming drags after one would be the same surprise all over.
  // Read from storage rather than pushed by an event on mount: InterfacePage
  // reads the SAME key for its initial state, so the two agree before any event
  // fires -- child effects run before parent effects, and relying on that order
  // is how a toggle ends up visibly on while nothing is actually locked.
  const [layoutLocked, setLayoutLocked] = useState(() => readRaw(LAYOUT_LOCK_KEY) === '1');
  const toggleLayoutLock = () => {
    const next = !layoutLocked;
    setLayoutLocked(next);
    writeRaw(LAYOUT_LOCK_KEY, next ? '1' : '0');
    window.dispatchEvent(new CustomEvent('edablo:lock-layout', { detail: { active: next } }));
  };
  // T113 S0 follow-up: shared open-counter for any resizable overlay (record-
  // detail modal + StatTile/chart drill panel, both on useOverlayWidth) — shows
  // ONE reset button here instead of a separate icon buried in each overlay's
  // own header. Click broadcasts edablo:reset-modal-width; every open overlay
  // answers with a smart reset (saved default first, auto/75% only once already
  // there — see useOverlayWidth), which is why this stays editMode-only: only a
  // designer can ever reach the "clear the saved default" step.
  const [resizableModals, setResizableModals] = useState(0);
  useEffect(() => {
    const inc = () => setResizableModals(n => n + 1);
    const dec = () => setResizableModals(n => Math.max(0, n - 1));
    window.addEventListener("edablo:resizable-modal-open", inc);
    window.addEventListener("edablo:resizable-modal-close", dec);
    return () => {
      window.removeEventListener("edablo:resizable-modal-open", inc);
      window.removeEventListener("edablo:resizable-modal-close", dec);
    };
  }, []);

  if (!editMode) return null;
  // T2223: no longer `hidden sm:flex` -- the lock exists FOR touch, and a phone
  // now has a second Topbar row to hold these.
  return (
    <>
      <button
        onClick={toggleLayoutLock}
        title={layoutLocked
          ? 'Layout locked — sections and widgets cannot be moved or resized. Click to unlock.'
          : 'Lock layout — stop sections and widgets from being moved or resized (useful on touch)'}
        aria-pressed={layoutLocked}
        className={`p-1.5 rounded-lg flex-shrink-0 flex items-center justify-center transition-colors ${layoutLocked ? 'bg-accent-tint/10 text-accent' : 'text-fg-muted hover:text-fg hover:bg-surface-2'}`}
      >
        <Lock size={16} />
      </button>
      <button
        onClick={() => setLayoutGuides(!showBorders)}
        title={showBorders ? 'Hide layout guides' : 'Show layout guides — widget outlines and every insert point'}
        className={`p-1.5 rounded-lg flex-shrink-0 flex items-center justify-center transition-colors ${showBorders ? 'bg-accent-tint/10 text-accent' : 'text-fg-muted hover:text-fg hover:bg-surface-2'}`}
      >
        <BoxSelect size={16} />
      </button>
      {resizableModals > 0 && <button
        onClick={() => window.dispatchEvent(new CustomEvent("edablo:reset-modal-width"))}
        title="Reset overlay width — restores the saved default, or clears it to auto (75%) once already there"
        className="p-1.5 rounded-lg flex-shrink-0 flex items-center justify-center text-fg-muted hover:text-fg hover:bg-surface-2 transition-colors"
      >
        <FoldHorizontal size={16} />
      </button>}
    </>
  );
}
