// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DisplaySettingsModal.jsx — the Display parameters window (T975).
//
// One place to tune the values the four design axes settled on: shadow depth
// (per colour mode), interface text size, icon size. Every move applies to the
// live app immediately — the same rule as the font picker and the corner
// slider, and the reason this is a window rather than a form with a Save
// button: you judge a shadow by looking at the app behind it, not at a preview
// swatch.
//
// What is NOT here, on purpose:
//   * corner roundness — its own slider since T210; the tenant's setting in
//     Sidebar setup since T1923 (SidebarSetupLook.jsx);
//   * shadow GEOMETRY (blur, offset) — that is what distinguishes a menu from
//     a dialog, so it is a design decision, not a preference;
//   * illustration icon sizes (18+) — sized to their own box (T956).
//
// Values live in ThemeContext and persist per browser as deviations only, so
// Restore defaults is a delete. See theme/display.js for the registry.
//
// T987 — a WINDOW, not a modal. It used to be `fixed inset-0` behind a
// `bg-black/30` backdrop, which contradicted the paragraph above twice over:
// the scrim dimmed the very app you are judging, and it swallowed every click,
// so the "Menus and dropdowns" slider could not be evaluated at all — no menu
// opens while a backdrop is up — and the box sat in the middle, over whatever
// you wanted to watch. It is now shaped like WidgetPickerPanel: no backdrop,
// the page underneath stays live and in its real colours, drag by the header,
// resize by the corner, geometry remembered per browser. Two consequences
// worth stating outright:
//   * it closes ONLY by X or Escape. An outside-click closer would fire the
//     moment you click the app to look at what you just changed.
//   * it sits above the dialog layer (Z below), because half of these sliders
//     describe surfaces you can only see with a dialog or a menu open.
import { useEffect, useState } from 'react';
import { X, RotateCcw, Sun, Moon } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import {
  DISPLAY_PARAMS, DISPLAY_GROUPS, valueOf, isDefault, formatValue, changedCount,
} from '../theme/display';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import startPointerDrag from '../utils/pointerDrag';
// T954 S4a (the maintainer, 2026-09-07): the categorical-tone switch moved HERE from
// SidebarSetupModal. It is not tenant configuration -- it never was -- and this
// window is where the other "how the interface looks to me" values already live.
import { TONE_VARIANTS, getCategoricalTone, setCategoricalTone } from '../utils/categoricalColors';
import { canDevelop } from '../utils/roles';
import { useAuth } from '../context/AuthContext';
import { readJSON, writeJSON } from '../utils/storage';

// Geometry only, and deliberately NOT part of edablo_display: where the window
// sits is not a design value, so Restore defaults must not fling it back to
// the middle of the screen.
const GEO_KEY = 'edablo_display_win';
const DEF_W = 400;
// Above the dialog layer (LinkFilterModal is today's ceiling at 10300), below
// the toast layer (99999). Tuning "Dialogs and drawers" means having a dialog
// open, and a tuning window that hides behind its own subject is useless.
const Z = 10400;

// Keep a grabbable strip of the header on screen at any viewport size: a spot
// saved on a wide monitor must not be unreachable on a laptop.
const clampPos = (x, y) => ({
  x: Math.max(0, Math.min(x, window.innerWidth - 120)),
  y: Math.max(0, Math.min(y, window.innerHeight - 44)),
});

// First open lands top-right, under the topbar button that opens it, rather
// than dead centre over the thing being judged. After that the saved spot wins.
function seedGeo() {
  const saved = readJSON(GEO_KEY, null) || {};
  const w = Number.isFinite(saved.w) ? saved.w : null;
  const h = Number.isFinite(saved.h) ? saved.h : null;
  const box = w || Math.min(DEF_W, Math.round(window.innerWidth * 0.92));
  const seat = Number.isFinite(saved.x) && Number.isFinite(saved.y)
    ? clampPos(saved.x, saved.y)
    : clampPos(window.innerWidth - box - 16, 60);
  return { ...seat, w, h };
}

export default function DisplaySettingsModal({ onClose }) {
  const { theme, display, setDisplayValue, resetDisplay } = useTheme();
  const { user } = useAuth();                // T954 S4a: gates the tone switch below
  // Read once, like the module it reflects: categoricalColors resolves the tone at
  // load, so a reactive value here would only be able to disagree with the app.
  const [catTone] = useState(getCategoricalTone);
  const [seed] = useState(seedGeo);          // localStorage read once, on mount
  const [pos, setPos] = useState({ x: seed.x, y: seed.y });
  useEscapeKey(onClose);

  // centered:false — the box is anchored top-left by `pos`, so the dragged
  // corner follows the pointer 1:1 (see the hook's note on the 2x factor).
  const { boxRef, size, sizeStyle, startResize } = useModalResize({
    minW: 320, minH: 260,
    maxW: () => window.innerWidth - 24,
    maxH: () => window.innerHeight - 24,
    centered: false,
    initial: seed.w ? { w: seed.w, h: seed.h } : null,
  });

  // One writer for both halves of the geometry, settled after the gesture stops
  // — a drag fires many sets a second.
  useEffect(() => {
    const t = setTimeout(() => writeJSON(GEO_KEY, { ...pos, w: size.w, h: size.h }), 300);
    return () => clearTimeout(t);
  }, [pos, size]);

  // A saved position can fall outside a smaller viewport (laptop after a
  // monitor, a phone rotating), so re-clamp instead of stranding the header.
  useEffect(() => {
    const onResize = () => setPos(p => clampPos(p.x, p.y));
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const startDrag = (e) => {
    if (e.button != null && e.button !== 0) return;   // right / middle click
    if (e.target.closest('button')) return;           // the close button
    e.preventDefault();
    const sx = e.clientX, sy = e.clientY, ox = pos.x, oy = pos.y;
    // T857: pointer events, so the window also drags with a finger.
    startPointerDrag(e, {
      onMove: (mv) => setPos(clampPos(ox + (mv.clientX - sx), oy + (mv.clientY - sy))),
    });
  };

  const changed = changedCount(display);
  // An explicit size must also lift the Tailwind caps, or dragging the grip
  // past 92vw / 86vh silently does nothing. T995: sizeStyle brings that with it.
  const boxStyle = {
    left: pos.x, top: pos.y, zIndex: Z,
    ...(sizeStyle || null),
  };

  return (
    <div
      ref={boxRef}
      style={boxStyle}
      className="fixed bg-surface border border-line rounded-2xl shadow-modal w-[400px] max-w-overlay max-h-[86vh] flex flex-col"
    >
      <div
        onPointerDown={startDrag}
        className="edablo-drag-surface flex items-center gap-2 px-4 py-2.5 border-b border-line shrink-0 cursor-move select-none"
      >
        <span className="text-sm font-semibold text-fg">Display parameters</span>
        <span className="text-2xs text-fg-faint">
          {theme === 'dark' ? <Moon size={12} className="inline -mt-0.5 mr-1" /> : <Sun size={12} className="inline -mt-0.5 mr-1" />}
          {theme === 'dark' ? 'dark' : 'light'}
        </span>
        <button
          onClick={onClose}
          aria-label="Close"
          className="ml-auto text-fg-faint hover:text-fg"
        >
          <X size={14} />
        </button>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto">
        {DISPLAY_GROUPS.map(group => (
          <div key={group.id} className="px-4 py-3 border-b border-line">
            <div className="text-2xs font-medium uppercase tracking-wide text-fg-faint select-none">
              {group.label}
            </div>
            <div className="mt-0.5 mb-2.5 text-2xs text-fg-faint leading-snug">
              {group.note}
            </div>
            {DISPLAY_PARAMS.filter(p => p.group === group.id).map(param => {
              const v = valueOf(display, param, theme);
              const atDefault = isDefault(display, param, theme);
              return (
                <div key={param.id} className="mb-2.5 last:mb-0">
                  <div className="flex items-baseline gap-2">
                    <label htmlFor={'disp-' + param.id} className="text-xs text-fg-2 flex-1 truncate">
                      {param.label}
                    </label>
                    <span
                      className={'text-2xs tabular-nums px-1.5 rounded-lg '
                        + (atDefault ? 'text-fg-faint' : 'text-accent-strong bg-accent-bg')}
                      title={atDefault ? 'Default' : 'Changed from the default'}
                    >
                      {formatValue(param, v)}
                    </span>
                  </div>
                  <input
                    id={'disp-' + param.id}
                    type="range"
                    min={param.min}
                    max={param.max}
                    step={param.step}
                    value={v}
                    onChange={e => setDisplayValue(param, Number(e.target.value))}
                    aria-label={param.label}
                    className="edablo-range w-full cursor-pointer mt-0.5"
                  />
                </div>
              );
            })}
          </div>
        ))}

        {/* T954 S3 — still TEMPORARY, and still a decision waiting on the maintainer
            ("let it sit a bit longer, I have not decided yet", 2026-09-07). It
            is localStorage only: no backend field, no tenant key, nothing
            published. It exists so the tone of the NON-accent palettes (charts,
            role badges, colour rules, progress, checkboxes) can be judged on the
            live panel instead of a mockup — which is exactly the argument this
            whole window is built on, and the reason it belongs here rather than
            in sidebar setup, where every neighbour IS tenant configuration.
            Once a variant is picked it gets pinned in utils/categoricalColors.js
            and this block is deleted (S4). Switching reloads the page on
            purpose: the tone is read once at module load, so there is no
            reactive plumbing to unpick later. */}
        {canDevelop(user) && (
          <div className="px-4 py-3 border-b border-line">
            <div className="text-2xs font-medium uppercase tracking-wide text-fg-faint select-none">
              Categorical tone
            </div>
            <div className="mt-0.5 mb-2.5 text-2xs text-fg-faint leading-snug">
              Temporary — the tone of charts, role badges and colour rules. Reloads
              the page, and is not saved in the tenant configuration.
            </div>
            <div className="flex gap-1.5">
              {TONE_VARIANTS.map(v => (
                <button
                  key={v.id}
                  type="button"
                  title={`${v.name} — ${v.hint}`}
                  onClick={() => setCategoricalTone(v.id)}
                  className={'w-8 py-1 rounded-lg border text-2xs font-semibold '
                    + (catTone === v.id
                      ? 'bg-accent-tint/10 border-accent text-accent'
                      : 'border-line text-fg-muted hover:bg-canvas')}
                >
                  {v.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center gap-2 px-4 py-2.5 border-t border-line shrink-0">
        <span className="text-2xs text-fg-faint flex-1">
          {changed === 0
            ? 'Everything at its default.'
            : `${changed} value${changed === 1 ? '' : 's'} changed. Saved in this browser.`}
        </span>
        <button
          onClick={resetDisplay}
          disabled={changed === 0}
          className="flex items-center gap-1.5 px-2.5 py-1 text-xs text-fg-2 border border-line-2 rounded-lg hover:bg-canvas disabled:opacity-40 disabled:cursor-default"
        >
          <RotateCcw size={12} />
          Restore defaults
        </button>
      </div>

      {/* The one grip in the app (T855). Absolutely positioned, so it needs a
          positioned box — `fixed` satisfies that. */}
      <ResizeHandle onPointerDown={startResize} />
    </div>
  );
}
