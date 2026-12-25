// SPDX-License-Identifier: AGPL-3.0-or-later
// components/globalSearch/usePalette.js
// T1535 S1 -- the palette's STATE: what to offer above the record hits, which
// row is active, and what a key does. The decisions are all in
// utils/commandPalette.js (pure, gated headless); this hook only wires them to
// the menu, to localStorage and to the router.
//
// PAGES COME FROM THE MENU THE SERVER ALREADY FILTERED. /api/config/menu drops
// every section and subsection the caller may not see, so the palette inherits
// that gate rather than re-deriving it -- which is the only version of "gated at
// list build" that cannot drift from the sidebar. Nothing here adds an entry the
// menu did not carry.
//
// RECENT is per browser and per person (localStorage), and this hook is its only
// writer -- agreed with the T1537 activity stream, whose source is the SERVER
// audit log: "what I looked at" and "who changed what" are different questions
// and must not share a store.
//
// ACTIONS ("New record in X") come from the SERVER sweep
// (/api/search/add-targets, T1535 S2), never from a client guess: the permission
// is per WIDGET, not per table. Choosing one NAVIGATES to that widget rather
// than creating a row in the background -- so no third write path appears beside
// the two that exist, and the action inherits every gate that surface has now or
// grows later. Writing the record here would mean implementing T1639's answer,
// whatever it turns out to be, a second time inside a palette.
// ⚠ The list is UI CONSISTENCY, not enforcement: the panel form path creates
// rows without asking the per-widget question at all (measured; T1639).
import { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { getMenu } from '../../api/system';
import { apiGet } from '../../api/client';
import { writeReveal } from '../../utils/revealRow';   // T230's payload, reused row-less
import { readJSON, writeJSON } from '../../utils/storage';
import { buildSections, flatten, moveActive, pushRecent, RECENT_KEY } from '../../utils/commandPalette';
import { collatorCompare } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { isDeviceFrame } from '../../state/deviceFrame';
import { getInterfaceMode, switchInterfaceMode } from '../../state/interfaceView';   // T1535 S3
import { usePreview } from '../../context/PreviewContext';
import { useAuth } from '../../context/AuthContext';
import { canDesign } from '../../utils/roles';

export default function usePalette({ open, query, onDone, t, onAsk = null }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { setPreviewMode } = usePreview() || {};
  const [menu, setMenu] = useState([]);
  const [targets, setTargets] = useState([]);
  const [recent, setRecent] = useState(() => readJSON(RECENT_KEY, []) || []);
  const [active, setActive] = useState(-1);
  // T1535 S3: the interface mode lives in sessionStorage, which React cannot
  // observe, so it is READ ON OPEN into state rather than called inside a memo.
  // Same answer, but the dependency is then real: a memo listing `open` without
  // using it is a lie the linter is right to call out, and suppressing it would
  // have hidden the actual reason this value needs refreshing.
  const [mode, setMode] = useState(getInterfaceMode);
  const listRef = useRef(null);

  // Fetched on OPEN, not on mount: the palette is chrome that most sessions
  // never open, and menuCache (T105) collapses this into the sidebar's own
  // in-flight request when it is open during a navigation.
  useEffect(() => {
    if (!open) return;
    setMode(getInterfaceMode());
    let alive = true;
    getMenu().then(d => { if (alive) setMenu(Array.isArray(d?.menu) ? d.menu : []); })
             .catch(() => { if (alive) setMenu([]); });
    // A failed sweep leaves NO actions, and that is the honest degradation: an
    // empty ACTIONS group is indistinguishable from "you may not add anywhere",
    // which is exactly why it must never be faked from the client.
    apiGet('/api/search/add-targets')
      .then(d => { if (alive) setTargets(Array.isArray(d?.targets) ? d.targets : []); })
      .catch(() => { if (alive) setTargets([]); });
    return () => { alive = false; };
  }, [open]);

  // Server rows -> palette rows. The label is worded HERE because this is where
  // the translator is; commandPalette.js ranks and groups without knowing a
  // language. `tableName` comes from the sweep, so a table the caller cannot
  // reach cannot appear even if its id were guessed.
  const actions = useMemo(() => (targets || []).map(x => ({
    key: 'action:' + x.tableId,
    kind: 'action',
    label: t ? t('palette.newRecordIn', { table: x.tableName || ('#' + x.tableId) })
              : ('New record in ' + (x.tableName || x.tableId)),
    context: x.pageLabel || '',
    url: x.url || ('/' + x.pageId),
    reveal: { pageId: x.pageId, pageViewId: x.pageViewId || null, sectionId: x.sectionId || null,
              widgetId: x.widgetId, tableId: x.tableId },
  })), [targets, t]);

  // T1535 S3: switching Designer/Live, offered as a row instead of a trip to the
  // pill. GATED AT LIST BUILD, like every other action (the maintainer's requirement):
  // `canDesign` is the same capability that decides whether the pill exists at
  // all, so a user without it is never shown a switch that would do nothing.
  // Read-only users therefore see no ACTIONS group grow by this row.
  //
  // One row, not two: it offers the mode you are NOT in. A list containing both
  // "Switch to Designer" and "Switch to Live" would put a no-op in front of the
  // user and make them read which of the two they are already in.
  //
  // It rides in `actions` rather than in a group of its own, which also means it
  // inherits the empty-query rule: nothing until something is typed. That rule
  // was written for WRITE-shaped offers and a mode switch is not one -- it is
  // reversible in a click and creates nothing. Kept anyway, because one group
  // with two appearance rules is harder to predict than one rule, and typing
  // "des" or "live" surfaces it instantly. If it should lead on an empty
  // palette, that is a one-line change here and a question for the maintainer, not a
  // defect.
  const modeAction = useMemo(() => {
    if (!canDesign(user) || isDeviceFrame()) return [];   // T2591
    const target = mode === 'design' ? 'live' : 'design';
    return [{
      key: 'mode:' + target,
      kind: 'mode',
      // BOTH keys written out in full, never assembled. `test_i18n_locales` reads
      // static literals out of the source, so `t('palette.switchTo' + ...)` would
      // reach it as the key `palette.switchTo` -- which nothing translates, so the
      // gate reports a missing EN entry for a key that never renders. Measured
      // here before it left the worktree. Two literals cost a line and are seen by
      // both gates; a computed key is seen by neither.
      label: target === 'design'
        ? (t ? t('palette.switchToDesigner') : 'Switch to Designer')
        : (t ? t('palette.switchToLive') : 'Switch to Live'),
      context: '',
      // No `url`: this row acts where it stands. `go` reads `run` first.
      run: () => switchInterfaceMode(target, { setPreviewMode }),
    }];
  }, [user, t, setPreviewMode, mode]);

  // T1755 S1b: "Ask about this page". It rides in `actions`, so it inherits the
  // empty-query rule -- and here that rule is exactly right rather than merely
  // inherited: the row IS the question. With nothing typed there is nothing to
  // ask, and an "Ask…" sitting on an empty palette would be a button that opens
  // a box to type into, one keystroke after the user already had one.
  const askAction = useMemo(() => {
    if (!onAsk) return [];
    return [{
      key: 'ask:view',
      kind: 'ask',
      label: t ? t('palette.askAboutView') : 'Ask about this view',
      context: '',
      run: () => onAsk(),
    }];
  }, [onAsk, t]);

  const sections = useMemo(() => buildSections({ menu, recent, actions: [...actions, ...modeAction, ...askAction], query, compare: collatorCompare }), [menu, recent, actions, modeAction, askAction, query]);
  const flat = useMemo(() => flatten(sections), [sections]);

  // Typing re-ranks the list, so the old index would point at a different row --
  // and Enter would open something the user never looked at. Reset rather than
  // clamp: -1 is "nothing is chosen", which is the honest state after a re-rank.
  useEffect(() => { setActive(-1); }, [query, open]);

  const go = useCallback((item) => {
    if (!item) return;
    // T1535 S3: a row that ACTS rather than navigates. Checked before `url` so an
    // item never needs a fake one, and deliberately NOT pushed to RECENT --
    // that list answers "where have I been", and a mode switch is not a place.
    if (item.run) { item.run(); onDone?.(); return; }
    if (!item.url) return;
    // An ACTION lands ON the widget that can create, using T230's existing
    // payload with NO rowId. That is not a trick: InterfacePage's reader needs
    // only `sectionId` (it switches the page view and scrolls), and the ROW
    // consumer returns early on `rowId == null`, so a row-less payload is
    // already a supported shape rather than a key nobody reads.
    if (item.reveal) writeReveal({ ...item.reveal, rowId: null });
    const next = pushRecent(recent, item, undefined);
    setRecent(next);
    writeJSON(RECENT_KEY, next);
    navigate(item.url);
    onDone?.();
  }, [recent, navigate, onDone]);   // `run` items close over their own deps

  // The palette owns Up/Down/Enter ONLY while it has rows. With none it returns
  // false and the caller's own handling (and the browser's) is untouched -- a
  // palette that swallows Enter on an empty list is how a search box stops
  // submitting.
  const onKeyDown = useCallback((e) => {
    if (!flat.length) return false;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      setActive(a => moveActive(flat.length, a, e.key === 'ArrowDown' ? 1 : -1));
      return true;
    }
    if (e.key === 'Enter' && active >= 0 && active < flat.length) {
      e.preventDefault();
      go(flat[active]);
      return true;
    }
    return false;
  }, [flat, active, go]);

  // Keep the active row in view -- a roving activedescendant that scrolls out of
  // sight is the same defect as no selection at all.
  useEffect(() => {
    if (active < 0 || !listRef.current) return;
    const el = listRef.current.querySelector('[data-pal-index="' + active + '"]');
    el?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  return { sections, flat, active, setActive, go, onKeyDown, listRef,
           activeId: active >= 0 && flat[active] ? 'pal-' + flat[active].key : undefined };
}
