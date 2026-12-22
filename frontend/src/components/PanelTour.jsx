// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PanelTour.jsx — T1542 part (2): the first-run tour.
//
// the maintainer's decision (2026-09-08) fixed the shape: FIVE bubbles, on the owner's
// FIRST entry, skippable, and it does not come back once closed (a flag in
// browser storage). What it POINTS AT was not fixed, and was confirmed
// separately on 2026-09-12 from a named list -- see the ticket for the wording
// and the rejected alternatives. The five, in order:
//   1. the sidebar and switching pages
//   2. the mode pill (Live / View-As / Designer)
//   3. adding a widget from the palette
//   4. "From template" -- the shortcut to a ready-made page
//   5. the help assistant
//
// WHY (2) IS SECOND AND NOT LAST, since it looks like a detail: without the mode
// pill the owner does not know anything CAN be changed, so bubbles 3-5 would be
// explaining things they cannot reach. That reasoning is mine, accepted with the
// list; it is written here because the order looks arbitrary otherwise.
//
// A STEP WHOSE ANCHOR IS NOT ON SCREEN IS NOT SHOWN -- it WAITS. Measured while
// building this (2026-09-12): two of the five confirmed bubbles point at controls
// that do not exist at first entry. The panel starts in Live (T63: everyone does,
// owner included), and both the widget palette and the help assistant appear only
// in Designer. A bubble pointing at nothing teaches a control the reader cannot
// find, so the naive fix -- show it anyway -- is worse than not showing it.
//
// the maintainer's call, asked because it changes what he had already confirmed: THREE now
// (sidebar, mode pill, "From template"), the other TWO once the owner switches to
// Designer -- which is exactly what bubble 2 asks them to do. All five survive and
// each points at a control that is really there.
//
// So "seen" is not a boolean: it is the SET of steps already shown. A step stays
// pending across sessions until its anchor appears. Skipping ends the whole tour
// permanently -- that is the one gesture that means "stop showing me this".
import { useEffect, useState, useCallback } from 'react';
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import useEscapeKey from '../hooks/useEscapeKey';
// The shared storage helpers never throw -- a private try/catch around every read
// would be a fourth spelling of the same guard (utils/storage.js).
import { readRaw, writeRaw, writeJSON } from '../utils/storage';
import { visibleSteps, placeBubble } from '../utils/anchorVisible';   // T1682, T1885
import { getUiPrefs, setUiPref } from '../api/uiPrefs';  // T1526 store, T1740

const SEEN_KEY = 'edablo_tour_seen';
// T1740: the same value on the ACCOUNT (T1526's per-user store), because "I have
// seen this" is a fact about the PERSON, not about the browser they first opened
// the panel in. Browser storage stays as the first-paint cache -- the tour has to
// decide whether to speak before a request can answer -- but the account is the
// source of truth, and the two are merged as a UNION: a step shown anywhere is
// shown, and the skip sentinel from either side ends it everywhere.
const SEEN_PREF = 'tour_seen';

// Anchors are DATA ATTRIBUTES, not class names or DOM paths: a class is a styling
// decision that may change for visual reasons, and a path breaks on any reshuffle.
// A missing anchor is a skipped step, never a crash -- see STEPS handling below.
// T2296: the words live in the translation layer (common:tour.step.<id>.title /
// .body, all five languages), read at RENDER time -- so the bubble speaks the
// language the user has set when it opens, including a change made in Settings
// a moment ago without a new login. Only ids and anchors are kept here.
export const TOUR_STEPS = [
  // T1752 S4: the tour follows the PATH, so it begins where a new tenant begins.
  // No condition is needed to keep this out of an established tenant's way: the
  // Start screen only renders where there is nothing built, so the anchor simply
  // is not there otherwise -- and a step whose anchor is absent waits, silently,
  // for ever. The same property that made the old `mode` step a bug makes this
  // one self-limiting.
  { id: 'start',    sel: '[data-start-tile="data"]' },
  // Anchors 1 and 2 use attributes the panel ALREADY carries -- adding a
  // `data-tour` beside them would be a second name for the same element, and the
  // two would drift the first time someone moved one.
  { id: 'nav',      sel: '[data-app-sidebar]' },
  { id: 'mode',     sel: '[data-panel-mode]',
    needs: 'designer' },
  // T1740: the owner of a tenant provisioned BEFORE T1739 has no `designer`
  // capability, so they have no mode pill -- the step above pointed at a control
  // that does not exist for them, and a step whose anchor never appears waits for
  // ever, which is indistinguishable from a finished tour. They get this instead:
  // the one thing that unblocks every later step. Its anchor is the Workspace nav
  // group, which a non-designer owner ALWAYS sees (shouldShowWorkspace).
  { id: 'designer', sel: '[data-nav-id="sys_workspace"]',
    needs: 'no-designer' },
  { id: 'addwidget',sel: '[data-tour="addwidget"]' },
  // Two anchors, first visible wins: "From template" sits inside the Sidebar Setup
  // modal, and the tour runs with that modal closed. The fallback is the pencil
  // that opens it, so the bubble always points at a real way in (T1740).
  { id: 'template', sel: ['[data-tour="template"]', '[data-tour="sidebar-edit"]'] },
  { id: 'help',     sel: '[data-tour="help"]' },
];

/** The steps that apply to THIS caller. A step with no `needs` applies always;
 *  `designer` / `no-designer` split the two owners who need different first moves.
 *  Kept as a function rather than two lists so the order above stays the order the
 *  reader gets, whichever branch they are on. */
export function stepsFor({ designer }) {
  return TOUR_STEPS.filter(s => (
    s.needs === 'designer' ? !!designer : s.needs === 'no-designer' ? !designer : true));
}

/** Steps already shown, or the sentinel '1' meaning the user skipped out for good.
 *  Reading returns a Set; '1' (the pre-T1542 shape and the skip marker) reads as
 *  "everything", so an old flag never re-opens the tour. */
export function shownSteps() {
  const raw = readRaw(SEEN_KEY, null);
  if (!raw) return new Set();
  // '1' is both the skip marker and the pre-T1542 shape, so an old flag reads as
  // "everything shown" and never re-opens the tour.
  if (raw === '1') return new Set(TOUR_STEPS.map(s => s.id));
  try { return new Set(JSON.parse(raw)); }
  catch { return new Set(TOUR_STEPS.map(s => s.id)); }   // unreadable -> stay quiet
}
/** Remember, in BOTH places: the browser (so the next paint is right, before any
 *  request answers) and the account (so the other device agrees). The account write
 *  is best-effort -- a tour that refuses to advance because a convenience store is
 *  unreachable would be worse than one that repeats a bubble on a second device. */
function remember(value) {
  setUiPref(SEEN_PREF, value).catch(() => { /* silent-ok: browser copy already written */ });
}
export function markShown(ids) { writeJSON(SEEN_KEY, [...ids]); remember([...ids]); }
/** The user asked to stop. Ends the tour for good, whatever is still pending. */
export function markTourSkipped() { writeRaw(SEEN_KEY, '1'); remember('1'); }

/** T1885 (tester #1): the guide can be asked for again, from Help -- "it
 *  never comes back once closed" was right for the AUTOMATIC run and wrong as the
 *  only way in: a reader who skipped it in a hurry had no road back, not even by
 *  clearing storage (the account copy, T1740, re-closed it on the next load).
 *  Replay FORGETS what was shown, in both places, and tells the mounted tour to
 *  start over. It is the same machinery from then on: steps whose anchors are on
 *  screen show now, the rest wait for theirs, and Skip ends it again for good. */
export const TOUR_REPLAY_EVENT = 'edablo:tour-replay';
export function replayTour() {
  writeJSON(SEEN_KEY, []);
  remember([]);
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(TOUR_REPLAY_EVENT));
}

/** The account's copy, read into the same Set shape as shownSteps(). */
function seenFromPref(value) {
  if (value === '1' || value === true) return new Set(TOUR_STEPS.map(s => s.id));
  return new Set(Array.isArray(value) ? value : []);
}

/** `active` is decided by the CALLER (owner, first entry) -- this component does
 *  not read the user. Keeping the audience decision outside means the tour can be
 *  reused or triggered deliberately later without unpicking a role check. */
export default function PanelTour({ active, designer = false }) {
  const { t } = useTranslation('common');   // T2296: re-renders on a language change
  const [queue, setQueue] = useState([]);     // steps to show right now
  const [i, setI] = useState(0);
  const [rect, setRect] = useState(null);
  const [shown, setShown] = useState(() => shownSteps());
  // Nothing is shown until the account has answered (or failed to). Without this
  // the tour would speak from the browser cache alone, which is EMPTY on a second
  // device -- so closing it on the laptop would not stop it on the tablet, the
  // exact complaint that moved this state onto the account.
  const [prefsRead, setPrefsRead] = useState(false);

  const skip = useCallback(() => { markTourSkipped(); setShown(new Set(TOUR_STEPS.map(s => s.id))); setQueue([]); }, []);
  // (skip marks the FULL list, not stepsFor(): "stop showing me this" must survive
  // the reader later gaining the capability that would unlock the other branch.)
  const closeRun = useCallback(() => {
    const next = new Set(shown);
    queue.forEach(s => next.add(s.id));
    markShown(next); setShown(next); setQueue([]); setI(0);
  }, [queue, shown]);
  useEscapeKey(skip, queue.length > 0);

  // T1885: "Show getting started guide" in Help. Only the in-memory state is
  // reset here -- replayTour() already cleared both stores before it fired.
  useEffect(() => {
    const onReplay = () => { setShown(new Set()); setQueue([]); setI(0); };
    window.addEventListener(TOUR_REPLAY_EVENT, onReplay);
    return () => window.removeEventListener(TOUR_REPLAY_EVENT, onReplay);
  }, []);

  useEffect(() => {
    if (!active) return undefined;
    let alive = true;
    getUiPrefs()
      .then(all => {
        if (!alive || !all || typeof all !== 'object') return;
        if (!Object.prototype.hasOwnProperty.call(all, SEEN_PREF)) return;
        // UNION, never replace: the browser may know about a step this account row
        // predates, and the account may know about a device this browser is not.
        const remote = seenFromPref(all[SEEN_PREF]);
        setShown(prev => new Set([...prev, ...remote]));
      })
      .catch(() => { /* silent-ok: fall back to the browser copy */ })
      .finally(() => { if (alive) setPrefsRead(true); });
    return () => { alive = false; };
  }, [active]);

  // Look for anchors of the steps still pending. There is NO event when the
  // interface mode changes (interfaceView writes storage and the shell re-renders),
  // so this polls -- cheaply, two querySelector calls, and only while something is
  // still pending. A MutationObserver was the alternative and would have had to
  // guess WHICH subtree the missing controls appear in; polling does not have to be
  // right about that.
  useEffect(() => {
    if (!active || !prefsRead) return undefined;
    if (queue.length) return undefined;
    const pending = stepsFor({ designer }).filter(s => !shown.has(s.id));
    if (!pending.length) return undefined;
    const look = () => {
      // T1682: VISIBLE, not merely present. `document.querySelector` answers "is it
      // in the document"; every step here means "can the reader see this". Kiosk
      // hides the sidebar with CSS rather than unmounting it, so step 1 fired on a
      // screen with nobody standing at it -- and the bubble, positioned from a zero
      // rect, sat in the top-left corner anchored to nothing. Same shape waits on
      // any surface that hides chrome instead of removing it.
      const found = visibleSteps(pending);
      if (found.length) { setQueue(found); setI(0); }
    };
    const first = setTimeout(look, 900);      // let the shell finish its first paint
    const iv = setInterval(look, 2000);
    return () => { clearTimeout(first); clearInterval(iv); };
  }, [active, prefsRead, designer, shown, queue.length]);

  // Position the bubble beside its anchor, re-read per step: the sidebar collapses,
  // the window resizes, and a stored rectangle would point at where things were.
  useEffect(() => {
    if (!queue.length) return;
    const el = document.querySelector(queue[i]?.sel);
    if (!el) { setRect(null); return; }
    setRect(placeBubble(el.getBoundingClientRect(), window.innerWidth, window.innerHeight));
  }, [queue, i]);

  if (!active || !queue.length) return null;
  const step = queue[i];
  const last = i === queue.length - 1;

  return (
    <div className="fixed inset-0 z-modal" data-tour-overlay="1">
      <div className="absolute inset-0 bg-backdrop" onClick={skip} />
      <div className="absolute w-[300px] rounded-xl bg-popover shadow-modal p-3" data-tour-bubble="1"
        style={rect ? { top: rect.top, left: rect.left } : { top: '40%', left: '50%', transform: 'translate(-50%,-50%)' }}>
        <div className="flex items-start gap-2">
          <div className="flex-1 min-w-0">
            <div className="text-sm font-semibold text-fg" data-tour-title>{t(`tour.step.${step.id}.title`)}</div>
            <p className="text-xs text-fg-2 mt-1 leading-snug" data-tour-body>{t(`tour.step.${step.id}.body`)}</p>
          </div>
          <button onClick={skip} title={t('tour.skipTitle')} data-tap
            className="-mt-1.5 -mr-1.5 flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2">
            <X size={14} />
          </button>
        </div>
        <div className="flex items-center gap-2 mt-3">
          <span className="text-2xs text-fg-faint tabular-nums">{i + 1} / {queue.length}</span>
          <div className="flex-1" />
          <button onClick={skip} className="rounded-lg px-2 py-1.5 text-xs text-fg-faint hover:text-fg-2 hover:bg-surface-2">{t('tour.skip')}</button>
          <button onClick={() => (last ? closeRun() : setI(i + 1))} data-tap
            className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-accent-fg">
            {last ? t('tour.done') : t('tour.next')}
          </button>
        </div>
      </div>
    </div>
  );
}
