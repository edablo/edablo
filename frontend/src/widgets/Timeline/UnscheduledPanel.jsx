// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/UnscheduledPanel.jsx -- T37 S5, split out in T1320: the
// toolbar pill + dropdown listing records without a start date. Owns its
// open/close state and the Escape + click-outside pair every picker must have.
import { useEffect, useRef, useState } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { MenuSurface, MenuLabel, MenuItem } from '../../components/MenuPrimitives';   // T1493: the surface, the eyebrow and the row are one source (T963)

export default function UnscheduledPanel({ rows, label, onOpen, canOpen, t }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    window.addEventListener('mousedown', onDown);
    return () => window.removeEventListener('mousedown', onDown);
  }, [open]);
  // T1345: Escape on the shared stack; click-away keeps its own containment test.
  useEscapeKey(() => setOpen(false), open);
  if (!rows.length) return null;
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen((o) => !o)}
        title={t('timeline.unscheduledTitle')}
        className={'px-1.5 py-0.5 text-2xs rounded-lg border transition-colors '
          + (open ? 'border-accent/60 text-accent' : 'border-line text-fg-faint hover:text-fg-2 hover:border-line-2')}>
        {t('timeline.unscheduled', { count: rows.length })}
      </button>
      {open && (
        /* T1493: MenuSurface/MenuLabel/MenuItem instead of a fourth hand-written
           copy of them. What changes on screen and is meant to: the surface is
           `bg-popover` (a WINDOW tone in dark, where `bg-surface` read as a
           card), the radius is the menu's `xl` rather than `lg` -- the T958
           scale, which the radius gate could not enforce here because it keys
           on `bg-popover` -- and the rows carry `edablo-menu-item`, so the 40px
           touch rule in index.css finally covers them. */
        <MenuSurface className="absolute right-0 top-full mt-1 z-30 w-60 max-h-64 overflow-y-auto">
          <MenuLabel>{t('timeline.noStart')}</MenuLabel>
          {rows.map((r, i) => (
            <MenuItem key={r.Id ?? r.id ?? i}
              disabled={!canOpen}
              onClick={() => { setOpen(false); onOpen(r); }}>
              {label(r)}
            </MenuItem>
          ))}
        </MenuSurface>
      )}
    </div>
  );
}
