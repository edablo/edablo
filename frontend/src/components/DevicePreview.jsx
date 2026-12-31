// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DevicePreview.jsx -- T2591: the current page in a phone or tablet frame.
//
// The page runs in a same-origin iframe, so its width IS the width of the device:
// media queries, useNarrowViewport and `md:` classes answer for the frame with no
// second code path. What the frame would otherwise share with this window is cut in
// public/prepaint.js (block 0) and refused in state/interfaceView.js.
// Records are really saved from here (the maintainer, 2026-12-25), as on a real device.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Loader2, Smartphone } from 'lucide-react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { Z } from '../constants';
import { useAuth } from '../context/AuthContext';
import { previewRoles, roleLabel } from '../utils/roles';
import { readJSON, writeJSON } from '../utils/storage';
import { holdToasts } from '../state/toastHold';
import { getInterfaceMode } from '../state/interfaceView';
import { FRAME_ATTR, FRAME_PARAM, FRAME_STEP } from '../state/deviceFrame';
import { DEVICES, SIZE_MIN, SIZE_MAX, clampSize, frameScale, frameSize, readChoice, screenRadius } from '../utils/deviceSizes';

const CHOICE_KEY = 'edablo_device_preview';
const EDGE = 10;   // px of the drawn device around the screen, not scaled
const BACK = 32;   // px, the round Back button beside the device
const GAP = 8;     // px between that button and the device, and at least as much to the window

/** The address of this page. The extra parameter keeps it different from the window's
 *  own: browsers may refuse to load a page inside itself. The frame drops it at once. */
function frameUrl() {
  const u = new URL(window.location.href);
  u.searchParams.set(FRAME_PARAM, '1');
  return u.href;
}

function SizeInput({ label, value, onCommit }) {
  const [text, setText] = useState(String(value));
  useEffect(() => { setText(String(value)); }, [value]);
  const commit = () => { const n = clampSize(text, value); setText(String(n)); if (n !== value) onCommit(n); };
  return (
    <input type="number" min={SIZE_MIN} max={SIZE_MAX} aria-label={label} title={label} value={text}
      onChange={e => setText(e.target.value)} onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') commit(); }}
      className="w-16 px-1.5 py-1 text-xs rounded-lg border border-line bg-surface text-fg outline-none focus:border-accent" />
  );
}

const SWITCH = 'flex items-center overflow-hidden rounded-lg border border-line text-xs';
const switchBtn = (on) => 'px-2.5 py-1 flex items-center gap-1 transition-colors '
  + (on ? 'bg-accent text-accent-fg font-semibold' : 'text-fg-muted hover:text-fg hover:bg-surface-2');
const ORIENTATIONS = [
  { id: 'portrait',  label: 'Portrait',  landscape: false, turn: '' },
  { id: 'landscape', label: 'Landscape', landscape: true,  turn: '-rotate-90' },
];

export default function DevicePreview({ onClose }) {
  const { user } = useAuth();
  const [choice, setChoice] = useState(() => readChoice(readJSON(CHOICE_KEY)));
  const [src] = useState(frameUrl);
  const [loaded, setLoaded] = useState(false);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [canGoBack, setCanGoBack] = useState(false);
  const dialogRef = useRef(null);
  const backRef = useRef(null);
  const stageRef = useRef(null);
  const frameRef = useRef(null);
  const closeRef = useRef(onClose);
  useEffect(() => { closeRef.current = onClose; });

  const change = (part) => setChoice(c => { const next = { ...c, ...part }; writeJSON(CHOICE_KEY, next); return next; });
  useEscapeKey(onClose);
  useEffect(() => holdToasts(), []);   // a message of this window would look like a part of the page in the frame

  useEffect(() => {
    const el = stageRef.current;
    // The room for the Back button is kept also while it is hidden: the device must not change its size on a click.
    const measure = () => setBox({ w: el.clientWidth - 2 * (EDGE + BACK + 2 * GAP), h: el.clientHeight - 2 * EDGE - 32 });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    // Back in the browser moves THIS window, so the preview of the page it left goes away.
    const leave = () => closeRef.current();
    window.addEventListener('popstate', leave);
    return () => { ro.disconnect(); window.removeEventListener('popstate', leave); };
  }, []);

  // T2725: the page in the frame keeps its own list of steps and says when a step back exists.
  useEffect(() => {
    const frame = frameRef.current;
    const step = (e) => {
      // The button goes away with the last step. Focus goes to the dialog, not to Exit preview:
      // one more Enter would close the preview.
      if (!e.detail && backRef.current && document.activeElement === backRef.current) dialogRef.current.focus();
      setCanGoBack(e.detail);
    };
    frame.addEventListener(FRAME_STEP, step);
    return () => frame.removeEventListener(FRAME_STEP, step);
  }, []);

  const size = frameSize(choice);
  const scale = frameScale(size, box);
  const radius = screenRadius(choice, scale);
  const roles = previewRoles(user);
  const shows = getInterfaceMode() === 'live' ? 'Published page'
    : roles.length ? `Draft as ${roles.map(roleLabel).join(', ')}` : 'Draft';

  return portal(
    <div ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Device preview" data-device-preview
      className="fixed inset-0 flex flex-col bg-canvas outline-none" style={{ zIndex: Z.dialog }}>
      <div data-toolbar className="flex flex-wrap items-center gap-2 px-4 py-2 bg-surface border-b border-line">
        <button onClick={onClose}
          className="px-2.5 py-1 flex items-center gap-1 rounded-lg border border-line text-xs text-fg transition-colors hover:bg-surface-2">
          <ArrowLeft size={14} />Exit preview
        </button>
        <div role="group" aria-label="Device" className={SWITCH}>
          {DEVICES.map(d => (
            <button key={d.id} aria-pressed={choice.id === d.id} data-device={d.id}
              onClick={() => change({ id: d.id })}
              className={switchBtn(choice.id === d.id)}>
              {d.label}
            </button>
          ))}
        </div>
        {choice.id === 'custom' && (
          <div className="flex items-center gap-1 text-xs text-fg-muted">
            <SizeInput label="Width" value={size.w} onCommit={n => change(choice.landscape ? { h: n } : { w: n })} />
            ×
            <SizeInput label="Height" value={size.h} onCommit={n => change(choice.landscape ? { w: n } : { h: n })} />
          </div>
        )}
        <div role="group" aria-label="Orientation" className={SWITCH}>
          {ORIENTATIONS.map(o => (
            <button key={o.id} aria-pressed={choice.landscape === o.landscape} data-orientation={o.id}
              onClick={() => change({ landscape: o.landscape })} className={switchBtn(choice.landscape === o.landscape)}>
              <Smartphone size={14} className={o.turn} />{o.label}
            </button>
          ))}
        </div>
        <span data-device-size className="text-xs text-fg-muted tabular-nums">
          {size.w} × {size.h} px · {Math.round(scale * 100)}%
        </span>
        <span className="flex-1" />
        <span className="text-xs text-fg-muted">{shows} · changes to records are saved</span>
      </div>
      <div ref={stageRef} className="relative flex-1 min-h-0 overflow-hidden flex items-center justify-center">
        <div data-device-body className="relative flex-shrink-0 rounded-2xl shadow-modal border-line-2 bg-line-2"
          style={{ boxSizing: 'content-box', borderStyle: 'solid', borderWidth: EDGE,
            // T2613: whole pixels, and the colour of the device behind the page. At most scales the
            // edge of the page falls inside a pixel, and a white box behind it drew a light line there.
            width: Math.floor(size.w * scale), height: Math.floor(size.h * scale),
            // outer = screen + EDGE, so the two curves run parallel
            ...(radius !== null && { borderRadius: radius + EDGE }) }}>
          {canGoBack && (
            <button ref={backRef} aria-label="Back in the preview" title="Back in the preview"
              onClick={() => frameRef.current?.contentWindow?.history.back()}
              className="absolute top-0 flex items-center justify-center rounded-full border border-line bg-surface text-fg-muted shadow-sm transition-colors hover:text-fg hover:bg-surface-2"
              style={{ width: BACK, height: BACK, left: -(EDGE + GAP + BACK) }}><ArrowLeft size={16} /></button>
          )}
          <div className="absolute inset-0 overflow-hidden" style={radius !== null ? { borderRadius: radius } : undefined}>
            {!loaded && <div className="absolute inset-0 flex items-center justify-center bg-surface text-fg-faint"><Loader2 size={20} className="animate-spin" /></div>}
            <iframe ref={frameRef} {...{ [FRAME_ATTR]: '' }} src={src} title="Page on the chosen device" onLoad={() => setLoaded(true)}
              style={{ width: size.w, height: size.h, border: 0, transform: `scale(${scale})`, transformOrigin: '0 0' }} />
          </div>
          {/* T2613: the device once more, 1 px over the page. The browser smooths the round cut of the
              page and of its dimming one after the other, which left a light rim in the corners. */}
          <div aria-hidden="true" className="absolute rounded-2xl border-line-2 pointer-events-none"
            style={{ inset: -EDGE, borderStyle: 'solid', borderWidth: EDGE + 1, ...(radius !== null && { borderRadius: radius + EDGE }) }} />
        </div>
      </div>
    </div>
  );
}
