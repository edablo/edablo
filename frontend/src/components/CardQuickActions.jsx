// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CardQuickActions.jsx -- T1836: the quick actions around ONE card.
//
// Wraps any card (MiniatureCard stays pure and knows nothing of this) and adds:
//   * a horizontal SWIPE on touch -- the card follows the finger, the action it
//     would commit is revealed behind it, a release past the threshold commits;
//   * BUTTONS on a pointer device -- the same configured actions, shown on hover
//     (and on keyboard focus) in the card's bottom-right corner;
//     With `buttons: 'always'` (T2663) they stand in a strip under the card, for a
//     finger as well: nobody guesses a swipe, and a page may name the button;
//   * the POSTPONE picker -- tomorrow / in 3 days / in a week / pick a date --
//     opened by either door, anchored to whatever opened it.
// What each action MEANS is utils/cardActions.js; what it DOES to the world is
// hooks/useCardActions.js. This file only reads fingers and draws.
//
// GESTURE RULES, each answering a pitfall named in the ticket:
//   * Vertical scroll wins: `touch-action: pan-y` hands vertical movement to the
//     browser, and the axis is locked ONCE at the first 8 px (lockAxis). A
//     vertical lock ends our interest for the rest of that finger.
//   * The system edge is not ours: a finger landing within 24 px of either
//     screen edge (iOS back swipe, Android back) is ignored (startsAtEdge).
//   * pointercancel ends the gesture like a release that commits nothing --
//     KL-655, the ending a phone actually produces when the OS takes the finger.
//   * A swipe swallows the click that follows it, so ending a swipe on a
//     clickable card does not also open the record.
//   * Long-press (row menu) shares the 8 px slop, so the two never both fire:
//     once the finger travels far enough to be a swipe, longPress has cancelled.
//   * `swipe={false}` is the Kanban: dnd-kit owns the finger there, so only the
//     buttons are offered.
//   * Mouse/pen pointers never swipe -- a mouse drag on a card is a text
//     selection or a dnd-kit drag, not an action.
import { useRef, useState, useCallback } from 'react';
import { CalendarDays } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import SmartPortal from './SmartPortal';
import IconDisplay from './IconDisplay';
import { MenuSurface, MenuItem, MenuSeparator } from './MenuPrimitives';
import { isTouchUI } from '../utils/touchUI';
import { startsAtEdge, lockAxis, commitSide, dragOffset, isTailPress, postponeChoices, addDaysYmd } from '../utils/cardActions';
import { dateRange, isBlockedIso } from '../utils/dateAllowance';   // T2266

// T2742: a pressed card may leave its list, and the next one then stands under the pointer
// with the same button in the same place. A second press there within half a second is the tail
// of the first one (a double click), not a decision about a card nobody has read yet.
let lastPress = null;               // { x, y, at, row }

// The designer's icon (IconPicker name), or nothing -- there is no default glyph.
function ActionIcon({ action, size = 14 }) {
  return action?.icon ? <IconDisplay iconName={action.icon} size={size} className="shrink-0" /> : null;
}

// T2266: `field` is the action's target (schema enriched with field_meta), so the
// picker obeys its "Date allowance" like every other panel date editor: presets
// outside the range are disabled, the native input carries min/max, and a day
// typed outside the range is ignored.
function PostponePicker({ anchor, onPick, onClose, field }) {
  const { t } = useTranslation('table');
  const range = dateRange(field?.dateAllowance, null);
  const [custom, setCustom] = useState(false);
  const touch = isTouchUI();
  const rowCls = touch ? 'min-h-[40px]' : '';
  return (
    <SmartPortal anchor={anchor} onClose={onClose} placement="bottom-end">
      <MenuSurface className="min-w-[180px]" onClick={(e) => e.stopPropagation()}>
        {postponeChoices().map((c) => {
          const ymd = addDaysYmd(new Date(), c.days);
          const off = isBlockedIso(ymd, range);
          return (
            <MenuItem key={c.key} className={rowCls} right={ymd.slice(5)} disabled={off}
              data-blocked={off ? '1' : undefined}
              onClick={() => { if (!off) onPick({ days: c.days }); }}>{c.label}</MenuItem>
          );
        })}
        <MenuSeparator />
        {custom ? (
          <div className="px-3 py-1.5">
            <input type="date" autoFocus aria-label={t('controls.pickDateLabel')}
              min={range.min || undefined} max={range.max || undefined}
              className="w-full text-base md:text-xs bg-surface border border-line rounded-lg px-2 py-1 text-fg"
              onChange={(e) => { const v = e.target.value; if (v && !isBlockedIso(v, range)) onPick({ date: v }); }} />
          </div>
        ) : (
          <MenuItem icon={CalendarDays} className={rowCls} onClick={() => setCustom(true)}>{t('controls.pickDate')}</MenuItem>
        )}
      </MenuSurface>
    </SmartPortal>
  );
}

// buttonsClass: where the desktop buttons sit (default: the card's bottom-right
// corner). A one-line tree row passes a vertically centred spot instead.
export default function CardQuickActions({ actions, row, swipe = true, children, className = '', buttonsClass = '' }) {
  const wrapRef = useRef(null);
  const g = useRef(null);            // live gesture: { id, x0, y0, axis, w }
  const swallowRef = useRef(false);
  const [dx, setDx] = useState(0);
  const [animating, setAnimating] = useState(false);
  const [picker, setPicker] = useState(null);   // { anchor, action }

  const left = actions?.left || null;
  const right = actions?.right || null;
  const has = { left: !!left, right: !!right };
  const any = has.left || has.right;

  const fire = useCallback((action, anchor) => {
    if (!action) return;
    if (action.type === 'postpone') { setPicker({ anchor, action }); return; }
    actions.run(action, row);
  }, [actions, row]);

  const press = (e, action) => {
    e.preventDefault(); e.stopPropagation();
    const rowId = row?.Id ?? row?.id;
    if (isTailPress(lastPress, e, rowId)) return;
    lastPress = { x: e.clientX, y: e.clientY, at: Date.now(), row: rowId };
    fire(action, e.currentTarget);
  };

  const settle = () => { setAnimating(true); setDx(0); };

  const end = (commit) => {
    const st = g.current;
    g.current = null;
    if (!st) return;
    if (st.axis === 'x') {
      swallowRef.current = true;
      setTimeout(() => { swallowRef.current = false; }, 400);
    }
    const side = commit && st.axis === 'x' ? commitSide(st.last, st.w, has) : null;
    settle();
    if (side) fire(side === 'left' ? left : right, wrapRef.current);
  };

  const onPointerDown = (e) => {
    if (!swipe || !any || e.pointerType !== 'touch' || !e.isPrimary) return;
    if (startsAtEdge(e.clientX, window.innerWidth)) return;
    g.current = { id: e.pointerId, x0: e.clientX, y0: e.clientY, axis: null, w: wrapRef.current?.offsetWidth || 0, last: 0 };
    setAnimating(false);
  };
  const onPointerMove = (e) => {
    const st = g.current;
    if (!st || e.pointerId !== st.id) return;
    const mx = e.clientX - st.x0, my = e.clientY - st.y0;
    if (!st.axis) {
      st.axis = lockAxis(mx, my);
      if (!st.axis) return;
      if (st.axis === 'y') { g.current = null; return; }
      try { wrapRef.current?.setPointerCapture(e.pointerId); } catch { /* the finger may already be gone */ }
    }
    st.last = mx;
    setDx(dragOffset(mx, has));
  };
  const onPointerUp = (e) => { if (g.current && e.pointerId === g.current.id) end(true); };
  const onPointerCancel = (e) => { if (g.current && e.pointerId === g.current.id) end(false); };
  const onClickCapture = (e) => { if (swallowRef.current) { e.stopPropagation(); e.preventDefault(); swallowRef.current = false; } };

  if (!any) return children;

  const touch = isTouchUI();
  const always = actions.buttons === 'always';
  const strip = always && !buttonsClass;                       // a tree row has its own spot
  const showButtons = !strip && (always || (actions.buttons !== false && !touch));
  const revealing = dx < 0 ? left : dx > 0 ? right : null;
  const ready = revealing && commitSide(dx, wrapRef.current?.offsetWidth || 0, has) != null;

  return (
    <div ref={wrapRef} className={'relative group/qa ' + className}
      style={swipe ? { touchAction: 'pan-y' } : undefined}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove}
      onPointerUp={onPointerUp} onPointerCancel={onPointerCancel}
      onClickCapture={onClickCapture}>
      {revealing && (
        <div aria-hidden className={'absolute inset-0 rounded-lg flex items-center px-4 gap-2 text-xs font-medium '
          + (dx < 0 ? 'justify-end ' : 'justify-start ')
          + (revealing.type === 'postpone' ? 'bg-warn-bg text-warn' : 'bg-success-bg text-success')
          + (ready ? '' : ' opacity-60')}>
          <ActionIcon action={revealing} size={18} />
          {revealing.shown && <span className="truncate">{revealing.shown}</span>}
        </div>
      )}
      {/* While it moves, the layer carries the surface colour: a transparent child
          (a tree row) would otherwise show the revealed action THROUGH itself. */}
      <div className={(dx ? 'bg-surface rounded-lg ' : '') + (strip ? '[&>*]:rounded-b-none!' : '') || undefined}
        style={{ transform: dx ? `translateX(${dx}px)` : undefined, transition: animating ? 'transform 0.18s ease-out' : 'none', position: 'relative' }}
        onTransitionEnd={() => setAnimating(false)}>
        {children}
      </div>
      {strip && (
        // tap-ok: its buttons are 40 px high for a finger (min-h below)
        <div data-card-buttons className="relative flex flex-wrap items-center gap-1.5 px-2 py-1.5 border border-t-0 border-line rounded-b-lg bg-surface">
          {[left, right].filter(Boolean).map((a, i) => (
            <button key={i} type="button" title={a.text} aria-label={a.text} disabled={actions.idle?.(a, row)}
              onPointerDown={(e) => { if (!(swipe && e.pointerType === 'touch')) e.stopPropagation(); }}
              onClick={(e) => press(e, a)}
              className={'flex items-center justify-center gap-1 px-2 rounded-lg border border-line bg-surface-2 font-medium text-fg-2 enabled:hover:text-accent enabled:hover:border-accent/60 disabled:opacity-40 min-w-0 '
                + (touch ? 'min-h-[40px] flex-1 text-sm' : 'min-h-[28px] text-xs')}>
              <ActionIcon action={a} size={touch ? 16 : 14} />
              {(a.shown || !a.icon) && <span className="truncate">{a.shown || a.text}</span>}
            </button>
          ))}
        </div>
      )}
      {showButtons && (
        <div className={'absolute ' + (buttonsClass || 'bottom-1 right-1') + ' z-30 flex items-center gap-1 '
          + (always ? '' : 'opacity-0 group-hover/qa:opacity-100 focus-within:opacity-100 transition-opacity')}>
          {[left, right].filter(Boolean).map((a, i) => (
            <button key={i} type="button" title={a.text} aria-label={a.text}
              // A MOUSE press must not reach a dnd-kit drag (Kanban). A FINGER press
              // must reach the swipe: the buttons render whenever the last pointer
              // was fine (a touch laptop, a phone after one mouse event), invisible
              // at rest, and swallowing the finger there killed the swipe outright
              // (measured T1836). A tap still clicks; a swipe swallows its click.
              onPointerDown={(e) => { if (!(swipe && e.pointerType === 'touch')) e.stopPropagation(); }}
              onClick={(e) => press(e, a)}
              className="flex items-center gap-1 h-6 px-1.5 rounded-lg bg-surface/95 border border-line text-2xs text-fg-muted shadow-sm hover:text-accent hover:border-accent/60">
              <ActionIcon action={a} size={12} />
              {a.shown && <span className="max-w-[96px] truncate">{a.shown}</span>}
            </button>
          ))}
        </div>
      )}
      {picker && (
        <PostponePicker anchor={picker.anchor} field={picker.action?.field}
          onClose={() => setPicker(null)}
          onPick={(choice) => { const a = picker.action; setPicker(null); actions.run(a, row, choice); }} />
      )}
    </div>
  );
}
