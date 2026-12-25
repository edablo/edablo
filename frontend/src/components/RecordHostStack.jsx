// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordHostStack.jsx
// Central host for stacked overlay surfaces driven by the URL.
//
// Three kinds of overlays stack here, all encoded as repeated segments appended
// to the current page path (the URL is the SINGLE SOURCE OF TRUTH for what is
// open and in what order):
//   - record detail : /r/{tableId}/{rowId}   (3 segments)
//   - stat panel     : /sp/{widgetId}         (2 segments) -- StatTile drill list
//   - chart drill    : /cd/{widgetId}         (2 segments) -- Chart drill list
// e.g. /oferty/r/865/12/sp/w3 = a stat panel opened on top of a record.
//
// Everything is therefore deep-linkable and Back/Forward unwinds the stack
// naturally. Records open via `edablo:open-record`, stat panels via
// `edablo:stat-click`, chart drills via `edablo:chart-drill` (same events as before
// -- only the host changed from per-event React state to this URL-backed stack).
//
// Context NOT encoded in the URL (record layoutId/pageId/widgetId, the rich
// chart-drill detail, the stat config) is stashed in `pendingDetails` keyed by
// the segment identity so the URL reconciler can enrich a freshly-added entry.
// Cold deep-links have no stash:
//   - records  -> default layout resolution (unchanged).
//   - stat     -> config re-derived from the page layout by widgetId (`widgets`
//                 prop), so a stat-tile link works for anyone who can reach the
//                 page.
//   - chart    -> the drill detail (clicked category / scoped rowIds) cannot be
//                 reconstructed from a cold URL, so an unresolvable /cd/ segment
//                 (and anything stacked above it) is truncated on load. Within a
//                 session (Back/Forward) the stash survives, so it works there.

import {useEffect, useState, useCallback, useRef, Suspense } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import RecordDetailDrawer from './RecordDetailDrawer';
import lazyWithReload from '../utils/lazyWithReload';   // T1138
// T1591: designer-only, reached from a READER surface -- lazy so it does not
// ride in the chunk that paints a record for someone who will never edit it.
const RecordLayoutModal = lazyWithReload(() => import('./RecordLayoutModal'), 'recordlayoutmodal');
import ListPanel from './ListPanel';
import ChartWidget from '../widgets/Chart/LazyChart';  // T226: keep recharts out of the static graph (LazyChart owns the async boundary)
import { getRecordLayouts } from '../api/builder';
import { resolveLayout, clickLayoutIdOf, layoutIssueMessage, reportDanglingClickPin } from '../utils/recordLayouts';
import { parseStack, buildPath, withSegmentLayout, sectionFromSearch } from '../utils/recordStackPath';
import { cellText } from '../utils/cellText';
import { RecordModalStackProvider } from '../context/RecordModalStack';
import { useAuth } from '../context/AuthContext';
import { canDesign, notPreviewing } from '../utils/roles';

// session cache: tableId(string) -> { layouts[], clickLayoutId }
const _layoutCache = new Map();

// T1009 S5: what an open with NO widget behind it resolves to.
//
// A record can be opened from a place that has no widget setup at all -- a
// global-search hit, a notification deep-link, a linked-record chip, a cold
// reload of a /r/ deep link. Those carry no layoutId, so since T927 they all
// resolved to `unset` and answered the click with "No record layout selected.
// Pick one in the widget setup", naming a surface most of the readers cannot
// open. The table's row-click PIN is the answer for exactly this case.
//
// T1410 (the maintainer, 2026-09-05): a widget open does NOT borrow the table's pin.
// Verbatim: "absolutnie ustawiam to w interaction do kazdego widgetu osobno bo
// moze byc roznie" -- every widget names its own record layout in its
// Interactions chapter, precisely because two widgets over the same table may
// want to open different layouts. A pin cannot express that, so borrowing one
// would quietly answer a question the designer has not been asked yet.
//
// So the original rule stands and is now enforceable: a widget with no layout
// picked is a declared intent that CANNOT be met, and it says so ("layout not
// set") instead of opening something plausible. What changed since that rule
// was first written is only that the intent now ARRIVES -- openRecord used to
// strip widgetId unless a layoutId rode with it, so the host never learned a
// widget had asked, and the click died in silence instead of explaining itself.
//
// Order is therefore: explicit pick > widget asked > table pin. The pin stays
// LAST and keeps serving what it was built for -- a plain row click on a table,
// where no widget is behind the open at all.
//
// The accepted cost, named because it is real: a widget on a table WITH a pin
// stops opening records until its designer picks a layout. The maintainer took that
// trade knowingly -- an interim edit that was never configured is worth less
// than every widget getting to differ.
//
// Returns { layoutId, fromPin, declared }:
//   declared false = NOBODY asked for a record view here (no widget, no pin).
//   Nothing is broken in that case, so the open is dropped in silence; a message
//   would be a false alarm about a table that simply has no row click.
function resolveOpenIntent(entry, envelope) {
  if (entry.layoutId) return { layoutId: entry.layoutId, fromPin: false, declared: true };
  if (entry.widgetId) return { layoutId: null, fromPin: false, declared: true };
  const pin = clickLayoutIdOf(envelope);
  if (pin) return { layoutId: pin, fromPin: true, declared: true };
  // Nothing asked: no explicit layout, no pin on the table, no widget behind the
  // click. Dropped in silence for the user -- correct, and unchanged -- with a
  // trace for whoever can act on it.
  return { layoutId: null, fromPin: false, declared: false,
    why: 'no layoutId, no widgetId, and this table has no row-click pin' };
}
let _seq = 0;

// T2309 (GlitchTip 115): how many levels at the TOP of the stack stay mounted.
// Every level is a right-anchored drawer whose width shrinks by 8 px per level
// only for the first three (RecordLayoutModal CASCADE_MAX_STEPS), so below the
// top few the drawers sit exactly under one another and nothing of them shows.
// They were still mounted -- each a full record layout with its related-list
// tables -- and every open re-rendered all of them (new crumbs/onClose props).
// Measured on LIVE northwind 2026-11-27: a reader walking a part tree up and down
// (child, parent link, next child, ...) built a stack of FIFTEEN record layouts
// and the next open blocked the main thread for 2 s.
// Lower levels stay in the URL and in `stack` (breadcrumbs, Back, closing all
// keep working); they mount again when the stack unwinds down to them. Three =
// the record being read, its parent peeking out behind it, and one more.
const MOUNTED_LEVELS = 3;

const idOf = it =>
  it.kind === 'record' ? `r:${it.tableId}:${it.rowId}`
    : it.kind === 'stat' ? `sp:${it.widgetId}`
      : `cd:${it.widgetId}`;

// T2589: the prev/next context belongs to ONE record at ONE level, not to the level alone.
// Kept per level, Back showed the earlier record with the number of the later one, and the
// next arrow counted from there (a record was skipped).
const navKey = (level, it) => `${level}|${idOf(it)}`;

const baseToPageId = (basePath) =>
  (basePath || '').replace(/^\//, '').replace(/\//g, '-') || 'home';

export default function RecordHostStack({
  widgets = null,                 // active view layout (for cold stat reconstruction + live sync)
  onPatchStatLinkedTable = null,  // (widgetId, listTable, ruleKey) => void
  onPatchChartLinkedTable = null, // (widgetId, viewId, listTable) => void
  onPatchStatConfig = null,       // (widgetId, patch) => void -- persist width/etc on the StatTile config
  onPatchChartConfig = null,      // (widgetId, viewId, patch) => void -- persist on the chart view typeConfig
} = {}) {
  const location = useLocation();
  const navigate = useNavigate();
  // T1009 S5: layout diagnostics are DESIGNER-ONLY. View-As reads as live on
  // purpose -- previewing a role has to show what that role gets (T940).
  const { user } = useAuth();
  // T1410: who gets the ACTIONABLE sentence when a record layout is missing.
  // Measured on beta: with canEditInterface() here, a designer standing in Live
  // read "This record view is unavailable - please report it." -- i.e. the person
  // who can fix it in two clicks was told to file a bug, while the sentence
  // written for them ("No record layout selected. Pick one in the widget setup.")
  // was unreachable outside Designer mode. Live is exactly where you are when you
  // notice the click did nothing, so the mode was the wrong axis.
  //
  // CAPABILITY, not mode -- and `notPreviewing` stays, because View-As must keep
  // reading as live (T940): previewing a role has to show what that role gets,
  // and that is a different question from which mode the tab is in.
  const canSeeLayoutHint = canDesign(user) && notPreviewing(user);

  // entry shapes:
  //   record: { key, kind:'record', tableId, rowId, pageId, widgetId, layoutId, columnStyles, rowContext, status, layout }
  //   stat:   { key, kind:'stat',  widgetId, detail:{config}, status:'ready'|'resolving' }
  //   chart:  { key, kind:'chart', widgetId, detail:{...emitted}, status:'ready' }
  const [stack, setStack] = useState([]);
  // T1201 S1: label per stack entry, keyed by idOf() -- the record's IDENTITY
  // (`r:<table>:<row>`), not by index and NOT by entry.key. Both of those look
  // like identities and are not: an index is reused by whatever record lands
  // there next, and `key` is `++_seq`, handed out afresh every time the stack is
  // rebuilt from the URL -- so labels stored under it were orphaned by the very
  // next open and every crumb fell back to `#id` (measured on sandbox before this
  // was fixed). Pruned when the entry leaves, so it cannot grow with browsing.
  const [crumbLabels, setCrumbLabels] = useState({});

  const locRef = useRef(location.pathname);
  locRef.current = location.pathname;
  // master-detail keeps its split-selection in the query string (?rec=...).
  // Every navigation here must PRESERVE the current search.
  const locSearchRef = useRef(location.search);
  locSearchRef.current = location.search;
  const stackRef = useRef(stack);
  stackRef.current = stack;
  const navContextRef = useRef(new Map());

  // Context NOT encoded in the URL, stashed by segment identity.
  const pendingDetails = useRef(new Map());
  // --- Open: record ----------------------------------------------------------
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tableId || !d.rowId) return;
      pendingDetails.current.set(`r:${d.tableId}:${d.rowId}`, {
        pageId: d.pageId ?? null, widgetId: d.widgetId ?? null, layoutId: d.layoutId ?? null,
        sectionId: d.sectionId ?? null,   // T248: open-at-section deep-link
        columnStyles: d.columnStyles ?? null,
      });
      const { basePath, items } = parseStack(locRef.current);
      // T250: LEVEL-BASED stacking. sourceDepth is the 1-based stack position of
      // the surface the click came from (0 = page chrome / page lists; k >= 1 =
      // the overlay at stack index k-1 -- record surfaces via RecordDetailBody's
      // provider, stat/chart drill panels + the flat drawer via the host-level
      // provider in the render below). An open from depth k truncates that level
      // and everything above it, then appends: ONE overlay per level, so
      // clicking successive rows in ANY widget of the same surface swaps the
      // child instead of piling up modals, while a click from INSIDE the child
      // (deeper depth) still nests. Replaces the old same-widgetId top-replace,
      // which only worked for page-level lists and let linked tables inside a
      // record stack one modal per click.
      const depth = Math.min(Math.max(d.sourceDepth ?? 0, 0), items.length);
      const kept = items.slice(0, depth);
      const rec = { kind: 'record', tableId: String(d.tableId), rowId: String(d.rowId) };
      // The record gets FRESH nav context (or none): without the delete, a context
      // stashed when it was opened from another list would leak that list's arrows.
      navContextRef.current.delete(navKey(kept.length, rec));
      if (d.rowIds?.length > 0) {
        navContextRef.current.set(navKey(kept.length, rec), { rowIds: d.rowIds, rowIndex: d.rowIndex ?? 0 });
      }
      navigate({ pathname: buildPath(basePath, [...kept, rec]), search: locSearchRef.current });
    };
    window.addEventListener('edablo:open-record', h);
    return () => window.removeEventListener('edablo:open-record', h);
  }, [navigate]);

  // --- Open: stat panel ------------------------------------------------------
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      const wid = d.widgetId || ('_' + (++_seq));
      // T1032 S4: a record-scoped tile hands the ids it counted, so the drill
      // list shows exactly those rows (value = list invariant). The recordScope
      // triple rides along for the panel's HEADER tile — without it the header
      // recomputed the aggregate globally and could disagree with the number
      // the user just clicked.
      // T1344: a RULE drill (Alert board) has no widget of its own. The board
      // that authorises the list rides separately from the URL identity above,
      // which stays a throwaway precisely because /sp/<board> must not reopen.
      pendingDetails.current.set(`sp:${wid}`, {
        config: d.config ?? d, scopeRowIds: d.scopeRowIds ?? null, recordScope: d.recordScope ?? null,
        ownerWidgetId: d.ownerWidgetId ?? null, ruleKey: d.ruleKey ?? null,
      });
      const { basePath, items } = parseStack(locRef.current);
      const next = [...items, { kind: 'stat', widgetId: String(wid) }];
      navigate({ pathname: buildPath(basePath, next), search: locSearchRef.current });
    };
    window.addEventListener('edablo:stat-click', h);
    return () => window.removeEventListener('edablo:stat-click', h);
  }, [navigate]);

  // --- Open: chart drill -----------------------------------------------------
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      const wid = d.widgetId || ('_' + (++_seq));
      pendingDetails.current.set(`cd:${wid}`, { ...d });
      const { basePath, items } = parseStack(locRef.current);
      const next = [...items, { kind: 'chart', widgetId: String(wid) }];
      navigate({ pathname: buildPath(basePath, next), search: locSearchRef.current });
    };
    window.addEventListener('edablo:chart-drill', h);
    return () => window.removeEventListener('edablo:chart-drill', h);
  }, [navigate]);

  // Designer saved layouts for a table -> drop its session cache.
  useEffect(() => {
    const h = (e) => {
      const tid = e.detail?.tableId;
      if (tid != null) _layoutCache.delete(String(tid));
    };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => window.removeEventListener('edablo:record-layouts-changed', h);
  }, []);

  // T775: a record removed by a "Delete record" action button cannot stay open.
  // Pop the matching entry AND everything above it -- overlays opened FROM the
  // deleted record are meaningless once their parent is gone. `replace` so the
  // browser Back button does not walk into the dead row. A stack that never held
  // this record (deleted from another surface) is left untouched.
  useEffect(() => {
    const h = (e) => {
      const tid = e.detail?.tableId != null ? String(e.detail.tableId) : null;
      const rid = e.detail?.rowId   != null ? String(e.detail.rowId)   : null;
      if (!tid || !rid) return;
      const { basePath, items } = parseStack(locRef.current);
      const idx = items.findIndex(it =>
        it.kind === 'record' && String(it.tableId) === tid && String(it.rowId) === rid);
      if (idx === -1) return;
      navigate({ pathname: buildPath(basePath, items.slice(0, idx)), search: locSearchRef.current }, { replace: true });
    };
    window.addEventListener('edablo:record-deleted', h);
    return () => window.removeEventListener('edablo:record-deleted', h);
  }, [navigate]);

  // --- URL -> stack reconciliation -------------------------------------------
  // Entries matching by position + identity are preserved (no refetch / flicker);
  // added segments become fresh entries; removed segments drop off. A /cd/ chart
  // segment with no stash (cold link) cannot be reconstructed -> truncate it and
  // everything above it.
  useEffect(() => {
    const { basePath, items } = parseStack(location.pathname);

    let cut = items.length;
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      if (it.kind === 'chart' && !pendingDetails.current.has(idOf(it))) { cut = i; break; }
    }
    if (cut < items.length) {
      navigate({ pathname: buildPath(basePath, items.slice(0, cut)), search: locSearchRef.current }, { replace: true });
      return; // next location effect rebuilds from the truncated URL
    }

    const baseId = baseToPageId(basePath);
    setStack(prev => {
      const next = [];
      for (let i = 0; i < items.length; i++) {
        const it = items[i];
        const ex = prev[i];
        if (ex && ex.kind === it.kind && idOf(ex) === idOf(it)) {
          next.push(ex);
          continue;
        }
        if (it.kind === 'record') {
          const det = pendingDetails.current.get(idOf(it)) || {};
          const rowContext = navContextRef.current.get(navKey(i, it)) ?? null;
          next.push({
            key: ++_seq, kind: 'record',
            tableId: it.tableId, rowId: it.rowId,
            pageId: det.pageId ?? baseId, widgetId: det.widgetId ?? null,
            layoutId: det.layoutId ?? it.layoutId ?? null, sectionId: det.sectionId ?? (i === items.length - 1 ? sectionFromSearch(locSearchRef.current) : null),   // T1940: a pasted link carries it; T1956: ?section= opens the TOP record there
            columnStyles: det.columnStyles ?? null,
            rowContext, status: 'resolving', layout: null,
          });
        } else if (it.kind === 'stat') {
          const det = pendingDetails.current.get(idOf(it)) || null;
          next.push({
            key: ++_seq, kind: 'stat', widgetId: it.widgetId,
            detail: det, status: det?.config ? 'ready' : 'resolving',
          });
        } else { // chart -- stash guaranteed present (cold ones truncated above)
          const det = pendingDetails.current.get(idOf(it)) || null;
          next.push({ key: ++_seq, kind: 'chart', widgetId: it.widgetId, detail: det, status: 'ready' });
        }
      }
      if (next.length === prev.length && next.every((e, i) => e === prev[i])) return prev;
      return next;
    });
  }, [location.pathname, navigate]);

  // --- Stat: resolve cold entries + keep ready ones in sync with the layout ---
  useEffect(() => {
    if (!widgets) return;
    setStack(s => {
      let changed = false;
      const next = s.map(e => {
        if (e.kind !== 'stat') return e;
        const w = widgets.find(x => x.id === e.widgetId);
        if (!w) return e;
        const cfg = w.config ?? {};
        if (e.detail?.config === cfg && e.status === 'ready') return e;
        changed = true;
        return { ...e, detail: { ...(e.detail || {}), config: cfg }, status: 'ready' };
      });
      return changed ? next : s;
    });
  }, [widgets]);

  // --- Close: pop this entry and everything above it -------------------------
  const closeKey = useCallback((key) => {
    const { basePath, items } = parseStack(locRef.current);
    const idx = stackRef.current.findIndex(en => en.key === key);
    if (idx === -1) return;
    navigate({ pathname: buildPath(basePath, items.slice(0, idx)), search: locSearchRef.current });
  }, [navigate]);

  // T1201 S2: leave the whole tower at once. Safe to make the X mean this ONLY
  // because S1 gave "back one level" its own affordance (the breadcrumb) -- without
  // it this would REMOVE the one-level retreat and be a regression, not a fix. And
  // it is forgiving by construction: the stack lives in the URL, so Back rebuilds
  // the tower exactly as it was (measured on router 7 during T1195 verification).
  const closeAll = useCallback(() => {
    const { basePath } = parseStack(locRef.current);
    navigate({ pathname: buildPath(basePath, []), search: locSearchRef.current });
  }, [navigate]);

  // T1009 S5: pop an entry that must never have opened -- same truncation as
  // closeKey, but `replace` so the browser Back button does not walk into a
  // record the app just declined to show.
  const dropKey = useCallback((key) => {
    const { basePath, items } = parseStack(locRef.current);
    const idx = stackRef.current.findIndex(en => en.key === key);
    if (idx === -1) return;
    navigate({ pathname: buildPath(basePath, items.slice(0, idx)), search: locSearchRef.current }, { replace: true });
  }, [navigate]);

  const navigateRecord = useCallback((stackIndex, delta) => {
    const entry = stackRef.current[stackIndex];
    if (!entry?.rowContext) return;
    const { rowIds, rowIndex } = entry.rowContext;
    const newIndex = rowIndex + delta;
    if (newIndex < 0 || newIndex >= rowIds.length) return;
    navContextRef.current.set(navKey(stackIndex, { ...entry, rowId: String(rowIds[newIndex]) }), { rowIds, rowIndex: newIndex });
    const { basePath, items } = parseStack(locRef.current);
    navigate({
      pathname: buildPath(basePath, items.map((it, i) =>
        i === stackIndex && it.kind === 'record' ? { ...it, rowId: String(rowIds[newIndex]) } : it
      )),
      search: locSearchRef.current,
    });
  }, [navigate]);

  // --- Resolve the layout for the first pending record entry -----------------
  // T1009 S5: an open with no widget behind it falls back to the table's
  // row-click PIN, and an open nobody asked for at all (no widget, no pin) is
  // dropped in silence instead of answering the click with a modal.
  const applyResolution = useCallback((pending, envelope) => {
    const layouts = Array.isArray(envelope?.layouts) ? envelope.layouts : [];
    const intent = resolveOpenIntent(pending, envelope);
    if (!intent.declared) {
      // T1410: dropping stays SILENT for the user -- that decision is unchanged
      // and correct. What was missing is a trace for the person who can act on
      // it. A click that produced no drawer, no URL change, no HTTP error and no
      // console line left nothing to grab hold of; this is the line that was
      // missing when a Scheduler block click "did nothing" (sandbox table 1216).
      // Gated on the CAPABILITY, not on the interface MODE -- measured, and the
      // first cut had this wrong: canEditInterface() is
      // false in Live, and Live is exactly where you are standing when you notice
      // that a click did nothing. Browser run on sandbox x_t1307sched: the URL
      // went to /r/1216/11 and back (so the drop really fired) while the trace
      // stayed silent for an owner-designer, because the tab was in Live.
      // canDesign() keeps it away from end users and still reaches the person
      // who can act on it, in the mode they were actually in.
      if (canDesign(user)) {
        console.warn('[RecordHostStack] open-record dropped: ' + (intent.why || 'no declared intent')
          + ' (table ' + pending.tableId + ', row ' + pending.rowId + ')');
      }
      dropKey(pending.key);
      return;
    }
    // T913: a PINNED layoutId that is gone opens nothing (status 'missing');
    // an unpinned record with no intent never gets this far.
    const { layout: chosen, missing, unset } = resolveLayout(layouts, intent.layoutId);
    const relaid = withSegmentLayout(locRef.current, stackRef.current.findIndex(en => en.key === pending.key), chosen?.layoutId); if (relaid) navigate({ pathname: relaid, search: locSearchRef.current }, { replace: true });   // T1940
    setStack(s => s.map(e => e.key === pending.key
      ? {
          ...e,
          status: (missing || unset) ? 'missing' : (chosen ? 'modal' : 'drawer'),
          layout: chosen,
          layoutIssue: unset ? 'unset' : (missing ? 'deleted' : null),
        }
      : e));
  }, [dropKey, user, navigate]);

  useEffect(() => {
    const pending = stack.find(e => e.kind === 'record' && e.status === 'resolving');
    if (!pending) return;
    const cached = _layoutCache.get(String(pending.tableId));
    if (cached !== undefined) { applyResolution(pending, cached); return; }
    let alive = true;
    getRecordLayouts(pending.tableId)
      .then(res => {
        const envelope = { layouts: Array.isArray(res?.layouts) ? res.layouts : [], clickLayoutId: clickLayoutIdOf(res) };
        _layoutCache.set(String(pending.tableId), envelope);
        // T1009 S6: a pin whose layout is gone is reported, not just displayed.
        reportDanglingClickPin(pending.tableId, envelope);
        if (!alive) return;
        applyResolution(pending, envelope);
      })
      .catch(() => {
        if (!alive) return;
        setStack(s => s.map(e => e.key === pending.key
          ? { ...e, status: 'drawer', layout: null }
          : e));
      });
    return () => { alive = false; };
  }, [stack, applyResolution]);

  // Drop labels for entries that are no longer on the stack.
  useEffect(() => {
    setCrumbLabels(prev => {
      const live = new Set(stack.map(idOf));
      const next = {};
      let changed = false;
      for (const k of Object.keys(prev)) { if (live.has(k)) next[k] = prev[k]; else changed = true; }
      return changed ? next : prev;
    });
  }, [stack]);

  if (!stack.length) return null;

  // The primary field is the record's name everywhere else in the app
  // (RecordFormModal, MiniatureCard, the link picker all pick it the same way),
  // so the path uses it too rather than inventing a second notion of "title".
  // T1264: through cellText, not String(v). A primary field is not always a
  // scalar -- an array/lookup formula arrives as [{id,value}] and a single
  // select as {id,value,color}, and String() turned every one of those into a
  // literal "[object Object]" in the path band.
  const labelFromPayload = (p) => {
    const pf = Object.values(p?.schemaMap ?? {}).find(f => f.primary);
    const v = pf && p?.record ? p.record[pf.title] : null;
    return cellText(v).trim() || null;
  };
  // A record whose primary value is empty still needs a handle, and its id is the
  // one thing always true about it -- better than "Untitled", which would make two
  // different empty records look like the same crumb.
  const crumbLabel = (en) => crumbLabels[idOf(en)]
    ?? (en.kind === 'record' ? `#${en.rowId}` : (en.detail?.title || 'List'));
  const crumbsUpTo = (i) => stack.slice(0, i + 1).map((en, k) => ({
    label: crumbLabel(en),
    // Clicking crumb k means "keep 0..k": that is exactly closeKey on the entry
    // ABOVE it, which is the truncation the stack already knows how to do. The
    // last crumb is the record on screen and is rendered inert, so it never gets here.
    onClick: () => { const above = stack[k + 1]; if (above) closeKey(above.key); },
  }));

  return stack.map((e, i) => {
    if (i < stack.length - MOUNTED_LEVELS) return null;   // T2309: covered, not mounted
    const isTop = i === stack.length - 1;
    // T250: publish this overlay's 1-based stack depth so ANY surface (record
    // modal, flat drawer, stat/chart drill list) stamps a correct sourceDepth
    // on the opens it originates. RecordDetailBody re-provides the identical
    // value inside record modals; ListPanel and the drawer previously fell
    // through to the page-level 0, so an open from a drill list would have truncated the very panel it came from.
    const wrap = (el) => (
      <RecordModalStackProvider key={e.key} value={i + 1}>{el}</RecordModalStackProvider>
    );

    if (e.kind === 'record') {
      if (e.status === 'resolving') return null;
      // T913: the layout this record was pinned to has been deleted. Say so and
      // open nothing -- silently showing a different layout hid the deletion.
      if (e.status === 'missing') {
        return wrap(
          <div key={e.key} className='fixed inset-0 z-[75] flex items-center justify-center bg-backdrop p-4' onMouseDown={() => closeKey(e.key)}>
            <div className='bg-canvas rounded-2xl shadow-modal px-6 py-5 max-w-sm text-center' onMouseDown={ev => ev.stopPropagation()}>
              {/* T1009 S5: the sentence a live user reads names nothing they
                  cannot reach and asks for the one thing that helps -- a report.
                  The actionable version is for whoever can act on it. */}
              <p className='text-sm text-fg-2'>{layoutIssueMessage(e.layoutIssue || 'unset', canSeeLayoutHint)}</p>
              <button onClick={() => closeKey(e.key)} className='mt-4 text-xs px-3 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2'>Close</button>
            </div>
          </div>
        );
      }
      if (e.status === 'modal') {
        return wrap(
          <Suspense fallback={null}><RecordLayoutModal
            key={e.key}
            depth={i}
            isTop={isTop}
            tableId={e.tableId}
            rowId={e.rowId}
            pageId={e.pageId}
            widgetId={e.widgetId}
            layout={e.layout}
            initialSectionId={e.sectionId ?? null}
            onClose={() => closeKey(e.key)}
            rowContext={e.rowContext ?? null}
            onNavigate={(delta) => navigateRecord(i, delta)}
            crumbs={crumbsUpTo(i)}
            onCloseAll={closeAll}
            onLoaded={(p) => {
              const lbl = labelFromPayload(p);
              const k = idOf(e);
              if (lbl) setCrumbLabels(prev => (prev[k] === lbl ? prev : { ...prev, [k]: lbl }));
            }}
          /></Suspense>
        );
      }
      return wrap(
        <RecordDetailDrawer
          key={e.key}
          depth={i}
          isTop={isTop}
          stackLen={stack.length}
          tableId={e.tableId}
          rowId={e.rowId}
          pageId={e.pageId}
          widgetId={e.widgetId}
          columnStyles={e.columnStyles}
          onClose={() => closeKey(e.key)}
          rowContext={e.rowContext ?? null}
          onNavigate={(delta) => navigateRecord(i, delta)}
        />
      );
    }

    if (e.kind === 'stat') {
      if (!e.detail?.config) return null; // cold, awaiting layout
      // T1344: `widgetId` answers two different questions, and a rule drill is
      // where they come apart -- WHO authorises this list (the spawning widget:
      // the PDF export resolves it server-side and inherits its role gate) vs
      // WHICH segment names it in the URL (a throwaway for a panel that cannot
      // be rebuilt cold). So the panel gets the owner, and the two affordances
      // that only make sense for a real widget are switched off: no copy-link
      // for a URL that will not reopen, and no width persistence, because the
      // config is synthesised per rule and has nowhere to write it back to.
      const ruleDrill = !!e.detail.ruleKey;
      const ownerWid = e.detail.ownerWidgetId ?? e.widgetId;
      return wrap(
        <ListPanel
          key={e.key}
          depth={i}
          isTop={isTop}
          stackLen={stack.length}
          config={e.detail.config}
          widgetId={ownerWid}
          scopeRowIds={e.detail.scopeRowIds ?? undefined}
          recordScope={e.detail.recordScope ?? undefined}
          deepLinkable={!ruleDrill}
          onPatchConfig={(onPatchStatConfig && !ruleDrill) ? (patch) => onPatchStatConfig(e.widgetId, patch) : null}
          onPatchLinkedTable={onPatchStatLinkedTable ? (lt) => {
            onPatchStatLinkedTable(ruleDrill ? ownerWid : e.widgetId, lt, e.detail.ruleKey ?? null);
            setStack(s => s.map(x => x.key === e.key
              ? { ...x, detail: { ...x.detail, config: { ...x.detail.config, listTable: lt } } }
              : x));
          } : null}
          onClose={() => closeKey(e.key)}
        />
      );
    }

    // chart
    if (!e.detail) return null;
    const d = e.detail;
    return wrap(
      <ListPanel
        key={e.key}
        depth={i}
        isTop={isTop}
        stackLen={stack.length}
        config={{ tableId: d.tableId, title: d.title, filters: d.filters, listTable: d.listTable, drillWidthPx: d.drillWidthPx, drillWidthResizable: d.drillWidthResizable }}
        widgetId={e.widgetId}
        scopeRowIds={d.scopeRowIds}
        segment={d.segment || null}
        onPatchConfig={onPatchChartConfig ? (patch) => onPatchChartConfig(e.widgetId, d.viewId, patch) : null}
        headerSlot={(rowIds) => (
          <ChartWidget
            config={d.headerConfig}
            scopeRowIds={rowIds}
            highlightKey={d.highlightKey != null ? d.highlightKey : null}
            actionWidgetId={e.widgetId}
            widgetId={e.widgetId}
          />
        )}
        onPatchLinkedTable={onPatchChartLinkedTable ? (lt) => {
          onPatchChartLinkedTable(e.widgetId, d.viewId, lt);
          setStack(s => s.map(x => x.key === e.key
            ? { ...x, detail: { ...x.detail, listTable: lt } }
            : x));
        } : null}
        onClose={() => closeKey(e.key)}
      />
    );
  });
}
