// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/usePageEditor.js
import { useEffect, useCallback, useState, useRef } from 'react';
import { readClipboardWidgets } from '../utils/storage';
import { apiGet, apiPost } from '../api/client';
import { useDraft } from '../context/DraftContext';
import { usePageHistory } from './usePageHistory';
import { noteFileLinks } from '../state/fileLinks';   // T2615
import { withDraft } from '../state/interfaceView';
import { loadPageConfig } from '../state/pageConfigPrefetch';   // T1580: builds the URL and takes the prefetch when it matches
import { registerPageSaveFlush } from '../state/pendingPageSave';
import { createPageSaveQueue } from '../state/pageSaveQueue';
import { widgetEditLabel, batchStep, movedStep, layoutOf, findWidget, widgetNames, sectionName, widgetName, humanType } from '../utils/undoLabels';
import { signalInterfaceDirty } from '../state/interfaceDirty';
import { COLS, defaultWidgetConfig } from '../constants';
import { verticalCompactor } from 'react-grid-layout';
import { canSeeView } from '../utils/roles';
import { showToast } from '../utils/toast';
import { setKioskConfig } from '../state/kioskMode';   // T1534 S3

const genId     = () => 'w_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);
const genViewId = () => 'v_' + Date.now().toString(36);

// T1136 S3: legacy body.kind='full_bleed' is normalized AT LOAD into
// composer + fillPage:true. File migration is deferred to the LIVE code
// release on purpose - page_configs are shared between channels, so
// migrating tenant files now would hand LIVE's older frontend a shape it
// cannot fill. On beta the editor and canvas therefore only ever see the
// composer shape; saving a legacy page persists the migrated form for that
// page organically (do NOT publish such a page to LIVE before the release).
export function normalizeLegacyFullBleed(cfg) {
  if (!cfg?.views?.some?.(v => (v.sections ?? []).some(s => s?.body?.kind === 'full_bleed'))) return cfg;
  return {
    ...cfg,
    views: cfg.views.map(v => ({
      ...v,
      sections: (v.sections ?? []).map(s => {
        const body = s?.body;
        if (body?.kind !== 'full_bleed') return s;
        const w = body.widget;
        const layout = w
          ? [{ ...w, x: 0, y: 0, w: COLS, h: w.h ?? 8, config: { ...(w.config ?? {}), fillPage: true } }]
          : [];
        return { ...s, body: { kind: 'composer', layout } };
      }),
    })),
  };
}

const nextY     = layout => layout.length ? Math.max(...layout.map(w => w.y + w.h)) : 0;
// T877: config a brand-new widget starts from -- the per-type seed in constants.js
// (DEFAULT_WIDGET_CONFIG) merged UNDER whatever the caller passed, so an explicit
// initialConfig (e.g. _initViewType from the view-type picker) always wins. Every
// widget-creation site below goes through this, so a future per-type default is a
// one-line change in constants.js instead of five edits here.
const seedConfig = (type, initialConfig) => ({ ...defaultWidgetConfig(type), ...(initialConfig ?? {}) });
const genSectionId = () => 'sec_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);
// T44 (v3): a fresh composer section with chrome-off header (mirrors backend default_section).
const newV3Section = () => ({
  id: genSectionId(),
  header: { visible: false, title: '', frameStyle: 'none', bgColor: 'none', buttons: [], print: true },
  body: { kind: 'composer', layout: [] },
});
// T1136 S8: newV3FullBleedSection retired with the full_bleed shape - Fill is
// a composer widget's config.fillPage now.
// T44 S8 (v3): default shape for a brand-new / configless page -- one view with
// a single composer root section. Mirrors backend default_v3_page so the client
// never falls back to a v2 ({views:[]}) seed; the panel is sections-only now.
const defaultV3Page = (pageId) => ({
  pageId, _v: 3,
  views: [{ id: genViewId(), label: 'View 1', sections: [newV3Section()] }],
});

// Compact: usuwa puste paski wierszy po DELETE
// Wiersz r jest wolny jesli zadny widget go nie zajmuje (w.y <= r < w.y+w.h)
// Znajduje kolejne wolne paski i przesuwa widgety ponizej o ich dlugosc
function compactLayout(layout) {
  if (!layout.length) return layout;
  const maxY = Math.max(...layout.map(w => w.y + w.h));
  const strips = [];
  let start = -1;
  for (let r = 0; r < maxY; r++) {
    const free = !layout.some(w => w.y <= r && r < w.y + w.h);
    if (free && start < 0) start = r;
    if (!free && start >= 0) { strips.push({ start, len: r - start }); start = -1; }
  }
  if (!strips.length) return layout;
  let result = [...layout];
  for (let i = strips.length - 1; i >= 0; i--) {
    const { start: s, len } = strips[i];
    result = result.map(w => w.y >= s + len ? { ...w, y: w.y - len } : w);
  }
  return result;
}

// T970: `initialViewRef` (optional) carries the ?view= query param from the URL.
// A ref, not a value: the fetch effect must read it at RESOLVE time without the
// param being a dependency (a tab switch rewrites the URL, and refetching the
// page config on that would be a request per click -- same reasoning as the
// viewAllowedRef below).
export function usePageEditor(pageId, editMode = false, user = null, initialViewRef = null) {
  const { registerPage } = useDraft() ?? {};
  const [config, setConfig]             = useState(null);
  // T1767: the revision this browser last WROTE (or adopted from a conflict).
  // null = we have not written yet, so the config's own _rev is the base.
  // T2494: kept per page id: a write of page A may end after page B was opened.
  const revRef = useRef({});
  // T1534 S3: the page's kiosk flag reaches Layout from HERE, the place that
  // loads the config, and NOT from the settings panel that edits it.
  // ⚠ It lived in PageSettingsLauncher until this commit, and that made the whole
  // feature dead in the only situation it exists for. The launcher is rendered
  // `{editMode && ...}`, so the flag was published in DESIGNER mode alone -- while
  // a wallboard runs in LIVE, where the launcher never mounts and the store was
  // therefore never told. Measured: in View-As the sidebar and topbar came back
  // with the flag still set on the page. Every chrome assertion had passed,
  // because the probe was reading draft and so had to be in Designer -- the one
  // mode where the broken path happens to work.
  useEffect(() => { setKioskConfig(config?.kiosk); }, [config?.kiosk]);
  const [loading, setLoading]           = useState(true);
  const [saving, setSaving]             = useState(false);
  const [activeViewId, setActiveViewId] = useState(null);
  const [editViewId, setEditViewId]     = useState(null);

  // T861: WHICH view is selected is a permission decision, not a default. This
  // was `data.views[0].id` off the wire, so a view the viewer may not open still
  // RENDERED: InterfacePage filtered it out of the tab strip, and the canvas
  // drew it anyway, tabless but whole. That also made the designer's `hidden`
  // flag half-real for years -- hiding the FIRST view removed its tab and
  // nothing else. Held in a ref rather than in the fetch effect's deps: the
  // predicate moves whenever /me refreshes or View-As flips, and refetching the
  // page config on that would be a request per blink (same reasoning as T820).
  const viewAllowedRef = useRef(() => true);
  viewAllowedRef.current = (v) => canSeeView(v, user, editMode);

  useEffect(() => {
    setLoading(true);
    loadPageConfig(pageId, (u) => apiGet(u, { cache: 'no-cache' }))   // T1580: 'no-cache' STORES and revalidates (the blanket 'no-store' would keep the browser from ever sending If-None-Match); the prefetch is used only when its URL matches exactly
      .then(data => {
        noteFileLinks(data, { path: withDraft(`/api/page-config/${encodeURIComponent(pageId)}`) });   // T2615: the prefetch does not pass api/client
        data = normalizeLegacyFullBleed(data);
        // T1767: reset on a fresh load. Both pages count revisions separately,
        // so A's number is a VALID-looking base for B -- carrying it across would
        // refuse or wave through depending only on which page was saved more.
        revRef.current[pageId] = null;
        setConfig(data);
        // T970: a ?view= deep-link picks the starting view -- but only if that
        // view exists on THIS page and passes the same permission predicate the
        // default pick uses. Anything else (stale id, role-blocked view, typo)
        // falls through to the first allowed view, exactly as before; the URL
        // mirror in InterfacePage then overwrites the bad param.
        const vs = data?.views ?? [];
        const wanted = initialViewRef?.current;
        const hit = wanted ? vs.find(v => v.id === wanted && viewAllowedRef.current(v)) : null;
        setActiveViewId(hit ? hit.id : (vs.find(v => viewAllowedRef.current(v))?.id ?? null));
      })
      .catch(() => setConfig(defaultV3Page(pageId)))
      .finally(() => setLoading(false));
  }, [pageId, initialViewRef]); // T970: ref identity is stable -- listed only for exhaustive-deps

  // The reachable set can change under a live page with NO refetch: an owner
  // steps into or out of View-As, or the designer edits a view's visibility
  // while looking at it. Re-clamp whenever it does, so the selection can never
  // come to rest on a view this viewer may not open. In edit mode the predicate
  // passes everything, so this never fights the designer.
  const allowedViewIds = (config?.views ?? [])
    .filter(v => canSeeView(v, user, editMode)).map(v => v.id).join('\u0000');
  useEffect(() => {
    const ids = allowedViewIds ? allowedViewIds.split('\u0000') : [];
    setActiveViewId(cur => (cur && ids.includes(cur)) ? cur : (ids[0] ?? null));
  }, [allowedViewIds]);

  // T830 S1: page-config writes used to fail in TOTAL SILENCE. save() had no
  // catch, and every call site below is fire-and-forget (the debounce timer,
  // drag/resize, undo/redo, structural ops) -- so a rejection became an unhandled
  // promise: visible in GlitchTip, invisible to the person editing. One page's
  // file carried a foreign pageId, the backend clobber-guard 409'd every write
  // for four weeks, and the designer kept editing into the void.
  // Fix at the root rather than bolting .catch() onto ~10 call sites: save()
  // NEVER rejects. It reports once and resolves to false, which makes every
  // existing fire-and-forget caller safe by construction.
  const [saveError, setSaveError] = useState(null);
  // T834 S2: ref mirror of saveError for the publish bridge. setState is async,
  // and the publish flush must act on the CURRENT verdict -- reading render
  // state there would wave a publish through on the strength of a stale value.
  const saveErrorRef = useRef(null);
  const lastSaveToastRef = useRef({ key: '', t: 0 });
  const SAVE_TOAST_QUIET_MS = 15000;

  const reportSaveFailure = useCallback((err) => {
    const status = err?.status
      ?? ((err?.isNetworkError || err?.isTimeout || err?.isDbError) ? 'network' : 'unknown');
    // T1767: 409 has TWO causes needing opposite words -- an identity fault in
    // this browser's config, or a colleague having saved. Calling the second one
    // corruption sends a designer hunting a bug that does not exist, so the
    // server's CODE travels with the error and the status stops deciding.
    const code = err?.code ?? null;
    setSaveError({ status, code, at: Date.now() });
    saveErrorRef.current = { status, code, at: Date.now() };
    // A permanent failure would otherwise fire a toast per keystroke-batch (the
    // incident logged 50 rejected writes in 18 minutes). One per 15s per kind.
    const key = String(code || status);
    const now = Date.now();
    if (lastSaveToastRef.current.key === key && now - lastSaveToastRef.current.t < SAVE_TOAST_QUIET_MS) return;
    lastSaveToastRef.current = { key, t: now };
    // 409 is the cross-page clobber guard (the server refuses a body whose
    // pageId is not this page). It is a data-level conflict that no retry can
    // clear, so the wording must not suggest a transient blip.
    const msg =
      code === 'stale_page_config'
        ? 'Page not saved: someone else changed this page after you opened it. Load their version, or compare the snapshots in .history.'
      : status === 409   ? 'Page not saved: this page config declares a different page ID. Reload the page; if it repeats, the config file needs fixing.'
      // T862: same conflict, caught one step earlier -- the edit itself belongs
      // to another page, so nothing was sent and nothing on THIS page changed.
      : status === 'stale' ? 'Page not saved: that edit belongs to a different page, so it was discarded. Reload the page if anything looks wrong.'
      : status === 403 ? 'Page not saved: you do not have permission to edit this interface.'
      : status === 'network' ? 'Page not saved: connection problem. Your changes are still here and the next edit will retry.'
      : `Page not saved (error ${status}). Your changes are still here and the next edit will retry.`;
    showToast(msg, 'error');
  }, []);

  // T2494: the latest page and its waiting write, one for both ways of saving.
  const [saveQueue] = useState(() => createPageSaveQueue(600));

  const write = useCallback(async (updated) => {
    // T862: client mirror of the server's identity guard. A config belonging to
    // ANOTHER page must never leave the browser -- the server refuses it with 409
    // anyway, but by then the foreign config is already in state and painted on
    // screen. Refuse at the source and report it like any other failed save.
    if (updated && updated.pageId && updated.pageId !== pageId) {
      reportSaveFailure({ status: 'stale' });
      return false;
    }
    setSaving(true);
    try {
      // T1767: send the freshest revision, not the one frozen in `updated`.
      // ⚠ The guard stands on this: editor state keeps the _rev it LOADED, so
      // after our own first save every later autosave would be stale against
      // ourselves. revRef holds only revisions the server gave US, so a save by
      // anyone else still leaves us behind and is still caught.
      const rev = revRef.current[pageId];
      const body = rev == null ? updated : { ...updated, _rev: rev };
      const res = await apiPost(`/api/page-config/${encodeURIComponent(pageId)}`, body);
      if (res && typeof res._rev === 'number') revRef.current[pageId] = res._rev;
      registerPage?.(pageId, pageId, true);
      // Light the interface Publish badge on EVERY page/widget config save
      // (column & Interactions toggles, layout edits, …) — not only after a
      // reload. The badge just re-queries the cheap draft<->live diff.
      signalInterfaceDirty();
      setSaveError(null);
      saveErrorRef.current = null;
      lastSaveToastRef.current = { key: '', t: 0 };  // a success re-arms the warning
      return true;
    }
    catch (err) { reportSaveFailure(err); return false; }   // never rejects -- see note above
    finally { setSaving(false); }
  }, [pageId, registerPage, reportSaveFailure]);
  const save = useCallback((updated) => saveQueue.save(updated, write), [saveQueue, write]);

  // Debounced save: batches rapid config changes (column toggles, role changes)
  // into one HTTP request after 600ms of inactivity.
  const debouncedSave = useCallback((cfg) => {
    if (cfg == null) return; // guard: never save undefined/null (React may defer updater)
    saveQueue.later(cfg, save);
  }, [save, saveQueue]);

  // Flush a pending debounced save NOW (cancel the timer, write immediately).
  // Bridged to the interface Publish control via registerPageSaveFlush so a
  // publish can never snapshot a draft that is missing the user's last edit
  // (the post-publish "columns went empty" race). No-op when nothing is queued.
  // T834 S2: the flush now REPORTS its verdict. It used to resolve void, so a
  // publish could not tell "nothing was pending" from "the write was rejected"
  // -- and once T830 made save() resolve false instead of throwing, a failed
  // flush went completely invisible to publish, which promoted a draft missing
  // the user's last edit while reporting success. Returning the verdict keeps
  // the old contract (never throws, never blocks by accident) and lets the
  // caller decide. A page whose LAST save failed reports not-ok even with an
  // empty queue -- the draft on disk is stale either way.
  const flushNow = useCallback(async () => {
    try { await saveQueue.flush(save); } catch { /* unreachable: save() reports and resolves (T830 S1) -- kept as belt and braces */ }
    const err = saveErrorRef.current;
    return err ? { ok: false, status: err.status } : { ok: true };
  }, [save, saveQueue]);

  // Only the owner's editing session has pending saves worth flushing; gating on
  // editMode keeps a read-only instance from clobbering the editing registrant.
  useEffect(() => {
    if (!editMode) return undefined;
    return registerPageSaveFlush(flushNow);
  }, [editMode, flushNow]);

  // Cancel any pending debounced save when the editor switches pages. Without
  // this, a save queued for page A (still in the 600ms debounce, or held in
  // the queue for the publish-flush) could fire AFTER navigation and POST
  // page A's config to page B's URL -- silently clobbering an unrelated page (a
  // Faktury table once overwrote the Przeglad dashboard exactly this way).
  // Dropping the queue on pageId change guarantees a pending edit can only ever
  // target the page it was made on. The server rejects any pageId/body mismatch
  // and keeps a rotational history of every overwrite as backstops.
  useEffect(() => () => {
    saveQueue.drop();
  }, [pageId, saveQueue]);

  const configRef = useRef(null);
  useEffect(() => { configRef.current = config; }, [config]);

  // T834 S1: the banner's Retry. A rejected save stays the queue's latest,
  // so the edit the user lost is still in memory and retry re-POSTs exactly
  // that; the live config is the fallback for failures that came from a
  // non-debounced call site (drag/resize, undo, structural ops).
  const retrySave = useCallback(() => save(saveQueue.latest() ?? configRef.current), [save, saveQueue]);
  const clearSaveError = useCallback(() => { saveErrorRef.current = null; setSaveError(null); }, []);

  // T1678: the page undo/redo subsystem lives in usePageHistory.js. It moved
  // whole, not split: it referenced nothing defined below it and exposes exactly
  // one name back here. `undo`/`redo`/`history`/`jumpTo` are deliberately still
  // NOT returned from this hook -- they reach the UI through undoStore.
  const { pushHistory } = usePageHistory({
    pageId, editMode, configRef, save, setConfig,
    setSaveError, saveErrorRef, lastSaveToastRef, reportSaveFailure,
  });

  function updateConfig(fn, kind = 'discrete', label) {
    // Compute `next` synchronously from the latest committed config (configRef),
    // NOT inside the setConfig updater. React 18 may DEFER the updater when other
    // updates are pending (e.g. the column auto-seed's setConfig still in flight
    // when the user clicks "Show all"); the deferred updater left `next` undefined
    // and debouncedSave's null-guard then silently dropped the save -- the edit
    // rendered but never persisted (first "Show all" lost on refresh, second
    // stuck). Writing configRef synchronously also lets rapid successive edits
    // (auto-seed -> Show all) compose instead of clobbering.
    const base = configRef.current ?? defaultV3Page(pageId);
    const next = fn(base);
    pushHistory(base, kind, typeof label === 'function' ? label(base, next) : label);
    configRef.current = next;
    setConfig(next);
    debouncedSave(next);
  }

  function patchActiveLayout(fn, kind = 'discrete', label) {
    const vid = activeViewId;
    updateConfig(prev => ({
      ...prev,
      views: (prev.views ?? []).map(v =>
        v.id === vid ? { ...v, layout: fn(v.layout ?? []) } : v
      ),
    }), kind, label);
  }

  // Called by InterfaceCanvas after drag/resize stop
  const onLayoutSave = useCallback(newLayout => {
    const vid = activeViewId;
    if (!vid) return;
    const prev = configRef.current;
    if (!prev) return;
    pushHistory(prev, 'discrete', movedStep(layoutOf(prev, vid), newLayout));
    // Guard against stale closure: filter newLayout to only widgets that still
    // exist in current state. Fixes race where delete + resize fire before React
    // re-renders — stale newLayout would resurrect deleted widgets. Computed
    // synchronously off configRef (not inside the setConfig updater) so a deferred
    // updater can never skip the save (see updateConfig).
    const prevView = (prev.views ?? []).find(v => v.id === vid);
    const existingIds = new Set((prevView?.layout ?? []).map(w => w.id));
    const safe = newLayout.filter(w => existingIds.has(w.id));
    const next = {
      ...prev,
      views: (prev.views ?? []).map(v =>
        v.id === vid ? { ...v, layout: compactLayout(safe) } : v
      ),
    };
    configRef.current = next;
    setConfig(next);
    save(next); // immediate — drag/resize fires only on mouse-up
  }, [activeViewId, save, pushHistory]);

  // T44 (v3): save a single section's body layout after intra-section drag/resize.
  // Mirrors onLayoutSave (compaction + stale-closure id guard) but targets the
  // active view's sections[].body.layout for the given sectionId. Composer only;
  // full_bleed sections hold a single widget and are not grid-edited here.
  const onSectionLayoutSave = useCallback((sectionId, newLayout) => {
    const vid = activeViewId;
    if (!vid || !sectionId) return;
    const prev = configRef.current;
    if (!prev) return;
    pushHistory(prev, 'discrete', movedStep(layoutOf(prev, vid, sectionId), newLayout));
    // Computed synchronously off configRef (not inside the setConfig updater) so
    // a deferred updater can never skip the save (see updateConfig).
    const next = {
      ...prev,
      views: (prev.views ?? []).map(v => {
        if (v.id !== vid) return v;
        return {
          ...v,
          sections: (v.sections ?? []).map(sec => {
            if (sec.id !== sectionId) return sec;
            const body = sec.body ?? {};
            if (body.kind !== 'composer') return sec;
            const existingIds = new Set((body.layout ?? []).map(w => w.id));
            const safe = newLayout.filter(w => existingIds.has(w.id));
            return { ...sec, body: { ...body, layout: compactLayout(safe) } };
          }),
        };
      }),
    };
    configRef.current = next;
    setConfig(next);
    save(next); // immediate — drag/resize fires only on mouse-up
  }, [activeViewId, save, pushHistory]);

  function onAddWidget(type, defaultSize, atY = null, initialConfig = null) {
    const currentViews = config?.views ?? [];
    if (!currentViews.length || !activeViewId) {
      pushHistory(configRef.current, 'discrete', { label: `Added ${humanType(type)}`, op: 'add' });
      const newViewId = genViewId();
      const w = { id: genId(), type, x: 0, y: atY ?? 0, w: defaultSize?.w ?? 4, h: defaultSize?.h ?? 4, config: seedConfig(type, initialConfig) };
      const next = { ...(config ?? { pageId }), views: [{ id: newViewId, label: 'View 1', layout: [w] }] };
      setActiveViewId(newViewId);
      setConfig(next);
      save(next);
      return w.id;
    }
    const layout = config?.views?.find(v => v.id === activeViewId)?.layout ?? [];
    const wH = defaultSize?.h ?? 4;
    const w  = { id: genId(), type, x: 0, y: atY !== null ? atY : nextY(layout), w: defaultSize?.w ?? 4, h: wH, config: seedConfig(type, initialConfig) };
    patchActiveLayout(prev => {
      const shifted = atY !== null
        ? prev.map(ww => ww.y >= atY ? { ...ww, y: ww.y + wH } : ww)
        : prev;
      return [...shifted, w];
    }, 'discrete', { label: `Added ${humanType(type)}`, op: 'add' });
    return w.id;
  }

  const onRemoveWidget = widgetId =>
    patchActiveLayout(prev => compactLayout(prev.filter(w => w.id !== widgetId)), 'discrete', (b) => ({ label: `Deleted ${widgetName(findWidget(b, activeViewId, widgetId))}`, op: 'remove' }));

  // E7 S3: full-bleed widget insert -- REPLACES the entire active-view layout
  // with one widget in a SINGLE history step (one Ctrl+Z restores the previous
  // page) and a single immediate save (structural operation, like delete-view).
  // Mirrors onAddWidget's empty-page branch when the page has no views yet.
  function onReplaceWidgets(type, defaultSize, initialConfig = null) {
    const w = { id: genId(), type, x: 0, y: 0, w: defaultSize?.w ?? 24, h: defaultSize?.h ?? 48, config: seedConfig(type, initialConfig) };
    const currentViews = config?.views ?? [];
    pushHistory(configRef.current, 'discrete', { label: `Added ${humanType(type)} (full page)`, op: 'add' });
    let next;
    if (!currentViews.length || !activeViewId) {
      const newViewId = genViewId();
      next = { ...(config ?? { pageId }), views: [{ id: newViewId, label: 'View 1', layout: [w] }] };
      setActiveViewId(newViewId);
      setConfig(next);
    } else {
      const vid = activeViewId;
      const prev = configRef.current;
      next = {
        ...prev,
        views: (prev.views ?? []).map(v => v.id === vid ? { ...v, layout: [w] } : v),
      };
    }
    configRef.current = next;
    setConfig(next);
    if (next) save(next);
    return w.id;
  }

  const onDuplicateWidget = widgetId =>
    patchActiveLayout(prev => {
      const original = prev.find(w => w.id === widgetId);
      if (!original) return prev;
      const insertY = original.y + original.h;
      const shifted = prev.map(w => w.y >= insertY ? { ...w, y: w.y + original.h } : w);
      const copy = { ...original, id: genId(), y: insertY };
      return [...shifted, copy];
    }, 'discrete', (b) => ({ label: `Duplicated ${widgetName(findWidget(b, activeViewId, widgetId))}`, op: 'duplicate' }));

  // T18 (multi-select): batch remove from the active-view layout in one history
  // step + one save. Mirrors onRemoveWidget for a set of ids.
  const onRemoveWidgets = ids =>
    patchActiveLayout(prev => compactLayout(prev.filter(w => !ids.includes(w.id))), 'discrete', (b) => batchStep('Deleted', widgetNames(b, activeViewId, ids), 'remove'));

  // T18 (multi-select): batch duplicate of a set of widgets in the active-view
  // layout (one history step + save). Clones are offset +2col/+2row (x clamped to
  // the grid) and get fresh ids. The new ids are pre-generated (idMap) so the
  // return value is deterministic even though patchActiveLayout's updater may run
  // deferred; the caller uses them to re-select the copies.
  const onDuplicateWidgets = ids => {
    const idMap = new Map(ids.map(srcId => [srcId, genId()]));
    patchActiveLayout(prev => {
      const sel = prev.filter(w => idMap.has(w.id));
      if (!sel.length) return prev;
      const clones = sel.map(w => ({ ...w, id: idMap.get(w.id), x: Math.min(Math.max(w.x + 2, 0), COLS - w.w), y: w.y + 2 }));
      return [...prev, ...clones];
    }, 'discrete', (b) => batchStep('Duplicated', widgetNames(b, activeViewId, ids), 'duplicate'));
    return [...idMap.values()];
  };

  const onUpdateWidgetConfig = (widgetId, newCfg) =>
    patchActiveLayout(prev => prev.map(w => w.id === widgetId ? { ...w, config: newCfg } : w), 'config', widgetEditLabel(activeViewId, widgetId));

  const onUpdateWidgetLayout = (widgetId, partial) =>
    patchActiveLayout(prev => prev.map(w => w.id === widgetId ? { ...w, ...partial } : w), 'config', widgetEditLabel(activeViewId, widgetId));

  // T44 (v3): replace a section's header object (active view). Used by the
  // section-header editor (reused WCP, widgetType="section_header"). 'config'
  // kind so rapid edits (typing the title) coalesce into one undo step + save.
  const patchSectionHeader = (sectionId, newHeader) =>
    updateConfig(prev => ({
      ...prev,
      views: (prev.views ?? []).map(v =>
        v.id === activeViewId
          ? { ...v, sections: (v.sections ?? []).map(sec => sec.id === sectionId ? { ...sec, header: newHeader } : sec) }
          : v),
    }), 'config', (b) => ({ label: `Section — ${sectionName(b, activeViewId, sectionId)}`, op: 'section' }));

  // T44 (v3): section-scoped layout patcher — maps a section's body.layout
  // (active view, composer only) through fn. Mirrors patchActiveLayout; all v3
  // widget ops build on it so the logic stays single-sourced.
  function patchSectionLayout(sectionId, fn, kind = 'discrete', label) {
    const vid = activeViewId;
    updateConfig(prev => ({
      ...prev,
      views: (prev.views ?? []).map(v => v.id === vid ? {
        ...v,
        sections: (v.sections ?? []).map(sec => {
          if (sec.id !== sectionId) return sec;
          const body = sec.body ?? {};
          if (body.kind !== 'composer') return sec;
          return { ...sec, body: { ...body, layout: fn(body.layout ?? []) } };
        }),
      } : v),
    }), kind, label);
  }
  // v3 widget ops, scoped to a section (mirror the v2 patchActiveLayout-based ops).
  function onSectionAddWidget(sectionId, type, defaultSize, atY = null, initialConfig = null) {
    const wH = defaultSize?.h ?? 4;
    const id = genId();
    patchSectionLayout(sectionId, prev => {
      const y = atY != null ? atY : nextY(prev);
      const w = { id, type, x: 0, y, w: defaultSize?.w ?? 4, h: wH, config: seedConfig(type, initialConfig) };
      const shifted = atY != null ? prev.map(p => p.y >= atY ? { ...p, y: p.y + wH } : p) : prev;
      return [...shifted, w];
    }, 'discrete', { label: `Added ${humanType(type)}`, op: 'add' });
    return id;
  }
  const onSectionRemoveWidget = (sectionId, widgetId) =>
    patchSectionLayout(sectionId, prev => compactLayout(prev.filter(p => p.id !== widgetId)), 'discrete', (b) => ({ label: `Deleted ${widgetName(findWidget(b, activeViewId, widgetId))}`, op: 'remove' }));
  const onSectionDuplicateWidget = (sectionId, widgetId) =>
    patchSectionLayout(sectionId, prev => {
      const orig = prev.find(p => p.id === widgetId);
      if (!orig) return prev;
      const insertY = orig.y + orig.h;
      const shifted = prev.map(p => p.y >= insertY ? { ...p, y: p.y + orig.h } : p);
      return [...shifted, { ...orig, id: genId(), y: insertY }];
    }, 'discrete', (b) => ({ label: `Duplicated ${widgetName(findWidget(b, activeViewId, widgetId))}`, op: 'duplicate' }));

  // T18 (multi-select): section-scoped batch remove (mirror of onRemoveWidgets on
  // patchSectionLayout).
  const onSectionRemoveWidgets = (sectionId, ids) =>
    patchSectionLayout(sectionId, prev => compactLayout(prev.filter(p => !ids.includes(p.id))), 'discrete', (b) => batchStep('Deleted', widgetNames(b, activeViewId, ids), 'remove'));

  // T18 (multi-select): section-scoped batch duplicate (mirror of onDuplicateWidgets
  // on patchSectionLayout). Same +2/+2 offset + x clamp + pre-generated ids returned
  // for re-selection.
  const onSectionDuplicateWidgets = (sectionId, ids) => {
    const idMap = new Map(ids.map(srcId => [srcId, genId()]));
    patchSectionLayout(sectionId, prev => {
      const sel = prev.filter(p => idMap.has(p.id));
      if (!sel.length) return prev;
      const clones = sel.map(p => ({ ...p, id: idMap.get(p.id), x: Math.min(Math.max(p.x + 2, 0), COLS - p.w), y: p.y + 2 }));
      return [...prev, ...clones];
    }, 'discrete', (b) => batchStep('Duplicated', widgetNames(b, activeViewId, ids), 'duplicate'));
    return [...idMap.values()];
  };
  const onSectionUpdateWidgetConfig = (sectionId, widgetId, newCfg) =>
    patchSectionLayout(sectionId, prev => prev.map(p => p.id === widgetId ? { ...p, config: newCfg } : p), 'config', widgetEditLabel(activeViewId, widgetId));
  const onSectionUpdateWidgetLayout = (sectionId, widgetId, partial) =>
    patchSectionLayout(sectionId, prev => prev.map(p => p.id === widgetId ? { ...p, ...partial } : p), 'config', widgetEditLabel(activeViewId, widgetId));
  // T18 (size-on-paste-format): resize a set of widgets in a section to the same
  // w/h and compact (matches the drag-resize reflow). Composer-only via
  // patchSectionLayout; configRef-synchronous (updateConfig) so it composes after
  // the per-widget typeConfig writes instead of clobbering them.
  const onSectionResizeWidgets = (sectionId, ids, w, h) =>
    patchSectionLayout(sectionId, prev => compactLayout(prev.map(p => ids.includes(p.id) ? { ...p, w, h } : p)), 'config', (b) => batchStep('Resized', widgetNames(b, activeViewId, ids), 'resize'));
  const onSectionPatchWidget = (sectionId, widgetId, fn) =>
    patchSectionLayout(sectionId, prev => prev.map(p => p.id === widgetId ? fn(p) : p), 'config', widgetEditLabel(activeViewId, widgetId));
  const onSectionUpdateWidgetViewTypeConfig = (sectionId, widgetId, viewIdx, tcPatch) =>
    onSectionPatchWidget(sectionId, widgetId, w => ({
      ...w,
      views: (w.views ?? []).map((v, i) => i === viewIdx ? { ...v, typeConfig: { ...(v.typeConfig ?? {}), ...tcPatch } } : v),
    }));
  // T18: build a fresh widget from a clipboard spec at (col 0, given y). The spread
  // keeps envelope fields (views/shared/viewAccess) when the spec carries them.
  const _clipWidgetAt = (sp, y) => ({ ...sp, id: genId(), x: 0, y, w: sp.w ?? 4, h: sp.h ?? 4, config: sp.config ?? {} });

  function onSectionPasteWidget(sectionId, atY = null) {
    const specs = readClipboardWidgets();
    if (!specs.length) return;
    const totalH = specs.reduce((s, sp) => s + (sp.h ?? 4), 0);
    patchSectionLayout(sectionId, prev => {
      let y = atY != null ? atY : nextY(prev);
      const shifted = atY != null ? prev.map(p => p.y >= atY ? { ...p, y: p.y + totalH } : p) : prev;
      const added = specs.map(sp => { const wgt = _clipWidgetAt(sp, y); y += (sp.h ?? 4); return wgt; });
      return [...shifted, ...added];
    }, 'discrete', batchStep('Pasted', specs.map(widgetName), 'paste'));
  }

  // Multi-view (slice 3b): generic per-widget envelope mutator. The WCP Views
  // panel builds shared / per-view / viewAccess patches on top of this so one
  // user action -> one patchActiveLayout -> one debounced save (atomic; the
  // tableId-change resets shared + view + typeConfig in a single call).
  const patchWidget = (widgetId, fn) =>
    patchActiveLayout(prev => prev.map(w => w.id === widgetId ? fn(w) : w), 'config', widgetEditLabel(activeViewId, widgetId));

  // Merge a typeConfig patch into a specific view (in-table header menu:
  // column hide / reorder targets the shown view's typeConfig).
  const onUpdateWidgetViewTypeConfig = (widgetId, viewIdx, tcPatch) =>
    patchWidget(widgetId, w => ({
      ...w,
      views: (w.views ?? []).map((v, i) =>
        i === viewIdx ? { ...v, typeConfig: { ...(v.typeConfig ?? {}), ...tcPatch } } : v),
    }));

  // T44 (v3): section-level ops on the active view's sections[].
  // T1136 S2: Fill (widget.config.fillPage) is only meaningful for a SOLE
  // widget in the LAST section — anything else would leave content trapped
  // under a viewport-filling widget. Every section patch runs through this
  // normalizer: when an edit breaks the invariant (a section added below, a
  // sibling widget added, the section moved up), the flag is stripped and the
  // widget returns to Auto, with a toast so the change is not silent.
  const _demoteBrokenFill = (secs) => {
    let demoted = false;
    const out = (secs ?? []).map((s, i) => {
      const body = s?.body;
      if (body?.kind !== 'composer') return s;
      const lay = Array.isArray(body.layout) ? body.layout : [];
      if (!lay.some(w => w?.config?.fillPage)) return s;
      if (i === secs.length - 1 && lay.length === 1) return s;
      demoted = true;
      return { ...s, body: { ...body, layout: lay.map(w => w?.config?.fillPage ? { ...w, config: { ...w.config, fillPage: false } } : w) } };
    });
    if (demoted) showToast('Fill height reverted to Auto — the widget must be alone in the last section', 'info');
    return out;
  };
  function patchSections(fn, kind = 'discrete', label) {
    const vid = activeViewId;
    updateConfig(prev => ({
      ...prev,
      views: (prev.views ?? []).map(v => v.id === vid ? { ...v, sections: _demoteBrokenFill(fn(v.sections ?? [])) } : v),
    }), kind, label);
  }
  // T50 (S3): optional insert index — the gap "+" strips add a section AT that
  // gap; the bottom "Add section" button keeps appending (no arg).
  const onAddSection = (atIndex = null) => patchSections(prev => {
    const sec = newV3Section();
    if (atIndex == null || atIndex >= prev.length) return [...prev, sec];
    const next = [...prev];
    next.splice(Math.max(0, atIndex), 0, sec);
    return next;
  }, 'discrete', { label: 'Added section', op: 'section' });
  const onRemoveSection = (sectionId) =>
    patchSections(prev => prev.length <= 1 ? prev : prev.filter(s => s.id !== sectionId), 'discrete', (b) => ({ label: `Deleted section — ${sectionName(b, activeViewId, sectionId)}`, op: 'section' })); // root section always stays
  const onMoveSection = (sectionId, dir) =>
    patchSections(prev => {
      const i = prev.findIndex(s => s.id === sectionId);
      if (i < 0) return prev;
      const j = dir < 0 ? i - 1 : i + 1;
      if (j < 0 || j >= prev.length) return prev;
      const next = [...prev];
      [next[i], next[j]] = [next[j], next[i]];
      return next;
    }, 'discrete', (b) => ({ label: `Moved section — ${sectionName(b, activeViewId, sectionId)}`, op: 'section' }));
  // Arbitrary reorder (drag-and-drop from the section nav): move `activeId`
  // to where `overId` sits. Operates on the FULL section list so untitled
  // sections (never shown as nav tabs) shift along correctly.
  const onReorderSection = (activeId, overId) =>
    patchSections(prev => {
      const from = prev.findIndex(s => s.id === activeId);
      const to = prev.findIndex(s => s.id === overId);
      if (from < 0 || to < 0 || from === to) return prev;
      const next = prev.slice();
      next.splice(to, 0, next.splice(from, 1)[0]);
      return next;
    }, 'discrete', { label: 'Reordered sections', op: 'section' });

  // T44 (v3): move a widget from one section's composer body to another's.
  // Default = remove + append at the bottom (WCP "Move to section" picker).
  // T50: optional `at = {x, y}` inserts AT the drop cell — rows at/under the
  // cursor shift down by the widget's height, then ONE verticalCompactor pass
  // resolves any residual overlap with row-spanning neighbours and closes the
  // gaps ("the target compacts once, on drop"). Aborts if the target isn't a
  // composer (can't drop into a full-bleed section) so a widget is never lost.
  const onMoveWidgetToSection = (fromSectionId, widgetId, toSectionId, at = null) => {
    if (!fromSectionId || !toSectionId || fromSectionId === toSectionId) return;
    patchSections(prev => {
      const from = prev.find(s => s.id === fromSectionId);
      const to = prev.find(s => s.id === toSectionId);
      const moving = (from?.body?.layout ?? []).find(w => w.id === widgetId);
      if (!moving || to?.body?.kind !== 'composer') return prev;
      return prev.map(s => {
        if (s.id === fromSectionId)
          return { ...s, body: { ...s.body, layout: compactLayout((s.body.layout ?? []).filter(w => w.id !== widgetId)) } };
        if (s.id === toSectionId) {
          const tgt = s.body.layout ?? [];
          if (at && typeof at.x === 'number' && typeof at.y === 'number') {
            const mw = Math.max(1, moving.w ?? 1), mh = Math.max(1, moving.h ?? 1);
            const x = Math.min(Math.max(at.x, 0), Math.max(0, COLS - mw));
            const y = Math.max(0, at.y);
            const next = [...tgt.map(w => (w.y >= y ? { ...w, y: w.y + mh } : w)), { ...moving, x, y }];
            const boxes = next.map(w => ({ i: w.id, x: w.x, y: w.y, w: Math.max(1, w.w ?? 1), h: Math.max(1, w.h ?? 1) }));
            const comp = verticalCompactor.compact(boxes, COLS);
            const pos = Object.fromEntries(comp.map(b => [b.i, b]));
            return { ...s, body: { ...s.body, layout: next.map(w => pos[w.id] ? { ...w, x: pos[w.id].x, y: pos[w.id].y } : w) } };
          }
          const y = tgt.length ? Math.max(...tgt.map(w => w.y + w.h)) : 0;
          return { ...s, body: { ...s.body, layout: [...tgt, { ...moving, x: 0, y }] } };
        }
        return s;
      });
    }, 'discrete', (b) => ({ label: `Moved ${widgetName(findWidget(b, activeViewId, widgetId))} to another section`, op: 'move' }));
  };

  // T50 (S2): drop in a gap — carve the widget out into a brand-new section
  // inserted at that gap index (one history step, one save). The widget keeps
  // its width/x; the new section starts it at y 0.
  const onCreateSectionFromWidget = (fromSectionId, widgetId, atIndex = null) => {
    patchSections(prev => {
      const from = prev.find(s => s.id === fromSectionId);
      const moving = (from?.body?.layout ?? []).find(w => w.id === widgetId);
      if (!moving) return prev;
      const sec = newV3Section();
      sec.body.layout = [{ ...moving, x: Math.min(Math.max(moving.x ?? 0, 0), Math.max(0, COLS - Math.max(1, moving.w ?? 1))), y: 0 }];
      const stripped = prev.map(s => s.id === fromSectionId
        ? { ...s, body: { ...s.body, layout: compactLayout((s.body.layout ?? []).filter(w => w.id !== widgetId)) } }
        : s);
      const i = atIndex == null ? stripped.length : Math.min(Math.max(atIndex, 0), stripped.length);
      const next = [...stripped];
      next.splice(i, 0, sec);
      return next;
    }, 'discrete', (b) => ({ label: `Moved ${widgetName(findWidget(b, activeViewId, widgetId))} to a new section`, op: 'move' }));
  };

  // T50 (multi): move a SET of widgets from one section's composer body to
  // another's, preserving their relative layout. `at = {x, y}` is where the drag
  // ANCHOR widget lands; the rest keep their offset from the anchor (clamped to
  // the grid). One verticalCompactor pass over the whole target resolves overlap
  // + closes gaps ("compacts once, on drop"). One history step. Aborts if the
  // target isn't a composer so no widget is lost. anchorId = the dragged tile
  // (its top-left is the reference); when absent, the top-left-most selected
  // widget anchors.
  const onMoveWidgetsToSection = (fromSectionId, ids, toSectionId, at = null, anchorId = null) => {
    if (!fromSectionId || !toSectionId || fromSectionId === toSectionId || !ids?.length) return;
    const idSet = new Set(ids);
    patchSections(prev => {
      const from = prev.find(s => s.id === fromSectionId);
      const to = prev.find(s => s.id === toSectionId);
      if (to?.body?.kind !== 'composer') return prev;
      const moving = (from?.body?.layout ?? []).filter(w => idSet.has(w.id));
      if (!moving.length) return prev;
      // Anchor = dragged tile, else top-left-most of the selection.
      const anchor = (anchorId && moving.find(w => w.id === anchorId))
        || moving.slice().sort((a, b) => (a.y - b.y) || (a.x - b.x))[0];
      return prev.map(s => {
        if (s.id === fromSectionId)
          return { ...s, body: { ...s.body, layout: compactLayout((s.body.layout ?? []).filter(w => !idSet.has(w.id))) } };
        if (s.id === toSectionId) {
          const tgt = s.body.layout ?? [];
          // Base position for the anchor (drop cell, or bottom if no cursor cell).
          const baseX = (at && typeof at.x === 'number') ? at.x : 0;
          const baseY = (at && typeof at.y === 'number') ? at.y
            : (tgt.length ? Math.max(...tgt.map(w => w.y + w.h)) : 0);
          // Each moved widget keeps its offset from the anchor; x clamped to grid.
          const placed = moving.map(w => {
            const mw = Math.max(1, w.w ?? 1);
            const x = Math.min(Math.max(baseX + ((w.x ?? 0) - (anchor.x ?? 0)), 0), Math.max(0, COLS - mw));
            const y = Math.max(0, baseY + ((w.y ?? 0) - (anchor.y ?? 0)));
            return { ...w, x, y };
          });
          const combined = [...tgt, ...placed];
          const boxes = combined.map(w => ({ i: w.id, x: w.x, y: w.y, w: Math.max(1, w.w ?? 1), h: Math.max(1, w.h ?? 1) }));
          const comp = verticalCompactor.compact(boxes, COLS);
          const pos = Object.fromEntries(comp.map(b => [b.i, b]));
          return { ...s, body: { ...s.body, layout: combined.map(w => pos[w.id] ? { ...w, x: pos[w.id].x, y: pos[w.id].y } : w) } };
        }
        return s;
      });
    }, 'discrete', (b) => batchStep('Moved to another section:', widgetNames(b, activeViewId, ids), 'move'));
  };

  // T50 (multi): carve a SET of widgets out into a brand-new section at a gap
  // index, preserving relative layout (normalised so the top-left-most widget
  // sits at y 0). One history step.
  const onCreateSectionFromWidgets = (fromSectionId, ids, atIndex = null) => {
    if (!ids?.length) return;
    const idSet = new Set(ids);
    patchSections(prev => {
      const from = prev.find(s => s.id === fromSectionId);
      const moving = (from?.body?.layout ?? []).filter(w => idSet.has(w.id));
      if (!moving.length) return prev;
      const minY = Math.min(...moving.map(w => w.y ?? 0));
      const sec = newV3Section();
      sec.body.layout = moving.map(w => ({
        ...w,
        x: Math.min(Math.max(w.x ?? 0, 0), Math.max(0, COLS - Math.max(1, w.w ?? 1))),
        y: Math.max(0, (w.y ?? 0) - minY),
      }));
      const stripped = prev.map(s => s.id === fromSectionId
        ? { ...s, body: { ...s.body, layout: compactLayout((s.body.layout ?? []).filter(w => !idSet.has(w.id))) } }
        : s);
      const i = atIndex == null ? stripped.length : Math.min(Math.max(atIndex, 0), stripped.length);
      const next = [...stripped];
      next.splice(i, 0, sec);
      return next;
    }, 'discrete', (b) => batchStep('Moved to a new section:', widgetNames(b, activeViewId, ids), 'move'));
  };

  // T1136 S8: onMakeViewFullBleed / onMakeViewComposer / patchFullBleedWidget
  // and the onFullBleed* wrappers are retired - the FULL PAGE flow died in S4,
  // files were migrated at the release, and the load/serve normalizers
  // guarantee the editor only ever sees composer sections. Fill is an
  // ordinary widget-config flag handled by the standard section paths.

  function onAddView() {
    const id = genViewId();
    const v = (config?._v === 3)
      ? { id, label: 'New view', sections: [newV3Section()] }
      : { id, label: 'New view', layout: [] };
    updateConfig(prev => ({ ...prev, views: [...(prev.views ?? []), v] }), 'discrete', { label: `Added view — ${v.label}`, op: 'view' });
    setActiveViewId(id);
  }

  const onRenameView = (id, label) =>
    updateConfig(prev => ({ ...prev, views: prev.views.map(v => v.id === id ? { ...v, label } : v) }), 'config', { label: `Renamed view — ${label}`, op: 'view' });

  const onUpdateView = (id, updates) =>
    updateConfig(prev => ({ ...prev, views: prev.views.map(v => v.id === id ? { ...v, ...updates } : v) }), 'config', { label: 'Edited view settings', op: 'view' });

  // T1534 S3: a patch to the PAGE itself, not to a view or a widget. Kiosk is the
  // first such setting and will not be the last (the maintainer 2026-09-12 chose a page
  // flag over a tenant switch precisely so one screen in a hall can differ from
  // the rest), so this spreads an arbitrary top-level patch rather than naming
  // `kiosk`. Same updateConfig path as every other editor, which is what buys it
  // history, autosave and the Publish badge for free -- a bespoke save here would
  // have been a fourth copy of that plumbing.
  const onPatchPage = (updates) =>
    updateConfig(prev => ({ ...prev, ...updates }), 'config', { label: 'Edited page settings', op: 'page' });

  function onDeleteView(id) {
    const prev = configRef.current;
    if (!prev) return;
    pushHistory(prev, 'discrete', { label: 'Deleted view — ' + ((prev.views ?? []).find(v => v.id === id)?.label || 'view'), op: 'view' });
    const views = prev.views.filter(v => v.id !== id);
    const next = { ...prev, views };
    configRef.current = next;
    setConfig(next);
    save(next); // immediate — structural operation
    setActiveViewId(cur => cur === id
      ? config?.views?.find(v => v.id !== id)?.id ?? null
      : cur
    );
  }

  const onReorderViews = (newViews) =>
    updateConfig(prev => ({ ...prev, views: newViews }), 'discrete', { label: 'Reordered views', op: 'view' });

  const onCopyView = id => {
    const source = (config?.views ?? []).find(v => v.id === id);
    if (!source) return;
    const newId = genViewId();
    const copy = (config?._v === 3)
      ? {
          ...source,
          id: newId,
          label: source.label + ' (copy)',
          sections: (source.sections ?? []).map(sec => ({
            ...sec,
            id: genSectionId(),
            body: sec.body?.kind === 'composer'
              ? { ...sec.body, layout: (sec.body.layout ?? []).map(w => ({ ...w, id: genId() })) }
              : { ...sec.body, widget: sec.body?.widget ? { ...sec.body.widget, id: genId() } : null },
          })),
        }
      : {
          ...source,
          id: newId,
          label: source.label + ' (copy)',
          layout: (source.layout ?? []).map(w => ({ ...w, id: genId() })),
        };
    updateConfig(prev => ({ ...prev, views: [...(prev.views ?? []), copy] }), 'discrete', { label: `Duplicated view — ${copy.label}`, op: 'view' });
    setActiveViewId(newId);
  };

  const activeView = config?.views?.find(v => v.id === activeViewId) ?? null;

  function onPasteWidget(atY = null) {
    const specs = readClipboardWidgets();
    if (!specs.length) return;
    const layout = config?.views?.find(v => v.id === activeViewId)?.layout ?? [];
    const totalH = specs.reduce((s, sp) => s + (sp.h ?? 4), 0);
    let y = atY !== null ? atY : nextY(layout);
    const added = specs.map(sp => { const wgt = _clipWidgetAt(sp, y); y += (sp.h ?? 4); return wgt; });
    patchActiveLayout(prev => {
      const shifted = atY !== null ? prev.map(ww => ww.y >= atY ? { ...ww, y: ww.y + totalH } : ww) : prev;
      return [...shifted, ...added];
    }, 'discrete', batchStep('Pasted', added.map(widgetName), 'paste'));
  }

  return {
    config, loading, saving, saveError, retrySave, clearSaveError,
    activeViewId, setActiveViewId, activeView,
    editViewId, setEditViewId, patchWidget, onUpdateWidgetViewTypeConfig,
    onLayoutSave, onSectionLayoutSave, onAddWidget, onRemoveWidget, onRemoveWidgets, onDuplicateWidget, onDuplicateWidgets, onPasteWidget, onReplaceWidgets,
    onUpdateWidgetConfig, onUpdateWidgetLayout, patchSectionHeader,
    onSectionAddWidget, onSectionRemoveWidget, onSectionRemoveWidgets, onSectionDuplicateWidget, onSectionDuplicateWidgets, onSectionUpdateWidgetConfig, onSectionUpdateWidgetLayout, onSectionResizeWidgets, onSectionPatchWidget, onSectionUpdateWidgetViewTypeConfig, onSectionPasteWidget, onAddSection, onRemoveSection, onMoveSection, onReorderSection, onMoveWidgetToSection, onCreateSectionFromWidget, onMoveWidgetsToSection, onCreateSectionFromWidgets,
    onAddView, onRenameView, onUpdateView, onDeleteView, onCopyView, onReorderViews,
    onPatchPage,   // T1534 S3: page-level settings (kiosk today, more later)
  };
}
