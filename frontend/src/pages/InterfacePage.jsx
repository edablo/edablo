// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/InterfacePage.jsx
import { useState, useEffect, useMemo, useCallback, useRef, Suspense } from 'react';
import PageSettingsLauncher from '../components/PageSettingsLauncher';   // T1534 S3
import { useLocation, useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import NoPageHere from '../components/NoPageHere';   // T1752 S1
import { EmptyPage } from '../components/EmptyStates';   // T1752 S5
import { hasVisibleClientSections } from '../config/systemSections';   // T1739
import { canEditInterface, isOwnerRole, canSeeByPerms, ownerHides, canDesign, canBuild } from '../utils/roles';
import { getMenu, getMenuAll, getUnlinkedPages } from '../api/system';
import { PageIdContext } from '../context/PageIdContext';
import { peekReveal } from '../utils/revealRow';
import { formatBase, formatTypeKey, pickWidgetFormat, applyableWidgetFormat } from '../utils/widgetFormat';   // T1246
import { setPageActions, resetPageActions } from '../state/pageActions';
import { usePageEditor } from '../hooks/usePageEditor';
import { activeViewIndex, resolveWidgetViews } from '../hooks/useWidgetViews';
import Spinner from '../components/Spinner';
import SectionedCanvas from '../components/SectionedCanvas';
import ViewTabs from '../components/ViewTabs';
import useVisibleTabs from '../hooks/useVisibleTabs';   // T1749: a tab's own condition
import CopyLinkButton from '../components/CopyLinkButton';
import PdfButton from '../components/PdfButton';
import useWidgetConfigPersist from '../hooks/useWidgetConfigPersist';
import useLayoutsManagerOpen from '../hooks/useLayoutsManagerOpen';
import lazyWithReload from '../utils/lazyWithReload';   // T1138: a deploy can delete the chunk under an open tab
import { SectionTablesContext, sectionTableIds } from '../context/SectionTablesContext';   // T2168
// T1591: a reader opens none of these three; static imports put ~1.2 MB of designer code on every page. Lazy on the DOOR, never the panel behind it -- T1433 wants no unguarded panel importable.
const WidgetPickerPanel = lazyWithReload(() => import('../components/WidgetPickerPanel'), 'widget_picker');
const GuardedConfigPanel = lazyWithReload(() => import('../components/GuardedConfigPanel'), 'widget_config');
import RecordHostStack from '../components/RecordHostStack';
import SaveErrorBanner from '../components/SaveErrorBanner';   // T1534: seam measured, not guessed
import AiExtractMount from '../components/AiExtractMount';
const RecordLayoutsManagerHost = lazyWithReload(() => import('../components/RecordLayoutsManagerHost'), 'record_layouts');
import ManualOrdersManagerHost from '../components/ManualOrdersManagerHost';
import RecordFormHost from '../components/RecordFormHost';
import RecordDeleteHost from '../components/RecordDeleteHost';
import { useV3SectionCollapse } from '../hooks/useSectionCollapse';
import useSectionCascade from '../hooks/useSectionCascade';
import { usePreview }          from '../context/PreviewContext';
import SectionNav from '../components/SectionNav';
import useSectionStatVisibility, { statHidesSection } from '../hooks/useSectionStatVisibility';
import MultiSelectToolbar from '../components/MultiSelectToolbar';
import { writeClipboardWidgets } from '../utils/storage';
import { showToast } from '../utils/toast';
import { COLS } from '../constants.js';
import { FillModeCtx } from '../context/FillModeContext';   // T1591: the channel, not the designer control that used to declare it
import useNarrowViewport from '../hooks/useNarrowViewport';
import { pageChrome } from '../utils/pageChrome';   // T1670
import { useTranslation } from 'react-i18next';
import { useLayoutGuides } from '../state/layoutGuides';   // T2305
import { withRuleList } from '../widgets/AlertBoard/alertModel';

const pathToPageId = p => ((p || '').split(/\/(?:r|sp|cd)\//)[0] || '').replace(/^\//, '').replace(/\//g, '-') || 'home';

// T1084 verify: the three-way answer to "may this pageId render?", pulled out
// of the JSX so a regression test can pin it without a browser. The bug it
// guards against was a MISSING branch, not a wrong value: `menuMiss` alone sent
// every unlinked page to "This page doesn't exist", including the ones the
// "Pages not in the menu" panel links to on purpose.
//   'ok'      render the page
//   'pending' the designer-gated lookup has not answered yet -- render nothing,
//             so a real page never flashes "doesn't exist" on its way in
//   'blocked' a typo'd URL, or a non-designer, or a page no inventory knows
export function pageAccess(menuMiss, mayAskUnlinked, unlinkedOk) {
  if (!menuMiss) return 'ok';
  if (!mayAskUnlinked) return 'blocked';
  if (unlinkedOk === null) return 'pending';
  return unlinkedOk ? 'ok' : 'blocked';
}

export default function InterfacePage() {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const { user } = useAuth();
  const mayBuild = canBuild(user);   // T2416: owner OR designer builds (was owner-only)
  const pageId   = pathToPageId(useLocation().pathname);
  const narrowViewport = useNarrowViewport();   // T711: replaces a bare window.innerWidth read (not resize-aware)
  // T970: the active view is deep-linkable via ?view=<viewId>. The param is read
  // ONCE per page-config load (usePageEditor's fetch effect, through this ref)
  // and WRITTEN on every activeViewId change (mirror effect below) -- so a
  // copied URL restores the view, and CopyLinkButton (which copies
  // window.location.href) ships the view for free. RecordHostStack already
  // carries location.search through every record navigation, so the param
  // survives opening/closing record overlays.
  const [searchParams, setSearchParams] = useSearchParams();
  const urlViewRef = useRef(null);
  urlViewRef.current = searchParams.get('view');
  const { previewMode } = usePreview() ?? {};
  const editMode = canEditInterface(user, previewMode);
  // A page may only render if its pageId maps to a real sidebar subsection.
  // Phantom URLs (the /home fallback, typos, removed pages) must NOT surface the
  // page designer or an empty config canvas for ANY user -- only subsection pages
  // are reachable. validPages = set of pageIds derived from subsection URLs:
  //   editMode  -> getMenuAll (?all=1, includes hidden, so the owner can still
  //                edit a hidden page);
  //   view mode -> getMenu (role-filtered, mirroring exactly what the Sidebar
  //                shows for this user / previewed role).
  // Sentinels: undefined = loading; null = menu fetch failed (fail OPEN, never
  // block a real page on a transient error); Set = resolved.
  //
  // Deep-link RBAC: the raw menu response is kept in state and validPages is
  // DERIVED with the same per-item visibleTo narrowing the Sidebar applies
  // (allowedByRoles, View-As-aware via rolesOf). Without it, an owner previewing
  // as a role -- whose menu response is unfiltered because the server sees the
  // REAL owner role -- could paste a URL of a role-restricted page and see it
  // render, defeating View-As fidelity. A section's visibleTo cascades to its
  // subsections (a page under an office-only section is office-only even when
  // the sub itself is unrestricted). Real non-owners are already narrowed
  // server-side (router_menu + the page-config 403); this is the preview mirror
  // + defense-in-depth. knownPages (pre-narrowing) distinguishes "role-blocked"
  // from "doesn't exist" for the message below.
  const [navMenu, setNavMenu] = useState(undefined);
  useEffect(() => {
    let alive = true;
    const load = () => {
      const fetcher = editMode ? getMenuAll : getMenu;
      fetcher().then(d => { if (alive) setNavMenu(d?.menu ?? []); })
        .catch(() => { if (alive) setNavMenu(null); });
    };
    load();
    window.addEventListener('edablo:menu-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:menu-changed', load); };
  }, [editMode]);
  const { validPages, knownPages } = useMemo(() => {
    if (!Array.isArray(navMenu)) return { validPages: navMenu, knownPages: navMenu };
    const toId = (u) => {
      const norm = (u || '').startsWith('/panel') ? ((u || '').slice(6) || '/') : (u || '');
      return norm.replace(/^\//, '').replace(/\//g, '-') || 'home';
    };
    // editMode fetched ?all=1 on purpose (designer edits hidden pages); a real
    // owner not previewing keeps god-mode (isOwnerRole short-circuit, parity
    // with Sidebar.displayMenu). During a View-As preview rolesOf reads the
    // previewed slot, so isOwnerRole goes false and the narrowing kicks in.
    const god = editMode || isOwnerRole(user);
    const known = new Set(); const valid = new Set();
    for (const sec of navMenu) {
      const secOk = god || canSeeByPerms(sec, user);
      for (const sub of (sec.subsections ?? [])) {
        const id = toId(sub?.url || '');
        known.add(id);
        if (secOk && (god || canSeeByPerms(sub, user))) valid.add(id);
      }
    }
    return { validPages: valid, knownPages: known };
  }, [navMenu, user, editMode]);
  // T1084 verify: a page that hangs off NO sidebar entry is exactly what the
  // "Pages not in the menu" panel exists to reach, and its Open button is the
  // only way in -- but the phantom-page guard below derives validPages from the
  // MENU, so every one of those links landed on "This page doesn't exist".
  // S2c fixed the URL SHAPE (/panel/<id>, so FastAPI serves index.html) and was
  // verified with a 200 from curl; the block that actually fires is one layer
  // up, in React, which a server-side check cannot see.
  //
  // Asking the designer-gated inventory keeps the SERVER the authority on what
  // is a real unlinked page: a typo'd URL is still blocked (it is in no list),
  // and the View-As narrowing above is untouched, because this runs only for a
  // user who can design and only after validPages has already missed.
  const [unlinkedOk, setUnlinkedOk] = useState(null);   // null = not asked / pending
  const menuMiss = validPages instanceof Set && !validPages.has(pageId);
  const mayAskUnlinked = menuMiss && canDesign(user);
  useEffect(() => {
    if (!mayAskUnlinked) { setUnlinkedOk(null); return; }
    let alive = true;
    setUnlinkedOk(null);
    getUnlinkedPages()
      .then(d => {
        if (!alive) return;
        const rows = Array.isArray(d?.pages) ? d.pages : [];
        setUnlinkedOk(rows.some(r => r?.page_id === pageId));
      })
      .catch(() => { if (alive) setUnlinkedOk(false); });
    return () => { alive = false; };
  }, [mayAskUnlinked, pageId]);

  const showBorders = useLayoutGuides();   // T2305: the Topbar switch, read -- not heard -- at mount
  // T998 S2: the Topbar's layout lock. Initial value comes from the SAME storage
  // key the toggle writes, so a reload lands with the canvases already agreeing
  // with the lit button instead of waiting for an event that fires only on the
  // next click.
  // T998 S4: no layout-lock state here. The canvases call useLayoutLock()
  // themselves, so nothing has to be threaded down from this page.
  const {
    config, loading, saving, saveError, retrySave, clearSaveError,
    activeViewId, setActiveViewId, activeView,
    editViewId, setEditViewId, patchWidget,
    onSectionLayoutSave, onRemoveWidget, onRemoveWidgets, onDuplicateWidget, onDuplicateWidgets,
    onUpdateWidgetConfig, onUpdateWidgetLayout, patchSectionHeader,
    onSectionAddWidget, onSectionRemoveWidget, onSectionRemoveWidgets, onSectionDuplicateWidget, onSectionDuplicateWidgets, onSectionUpdateWidgetConfig, onSectionUpdateWidgetLayout, onSectionResizeWidgets, onSectionPatchWidget, onSectionUpdateWidgetViewTypeConfig, onSectionPasteWidget,
    onAddSection, onRemoveSection, onMoveSection, onReorderSection, onMoveWidgetToSection, onCreateSectionFromWidget, onMoveWidgetsToSection, onCreateSectionFromWidgets,
    onAddView, onRenameView, onUpdateView, onDeleteView, onCopyView, onReorderViews, onPatchPage,
  } = usePageEditor(pageId, editMode, user, urlViewRef);

  // T44 S7: all pages are v3 (S8 cutover) -- v2 InterfaceCanvas path removed.
  // SectionNav shows sections with a non-empty title (regardless of titleMode).
  // T1141: the nav strip drops a section the viewer's roles exclude, for the
  // same reason SectionedCanvas does not render it -- otherwise the title of a
  // restricted section stays on screen (a leak of the one thing the allowlist
  // was hiding) above a tab that scrolls to nothing. editMode is exempt in both
  // places, so the designer keeps navigating what they are restricting.
  // T2494: the same for a section whose table count hides it: gone from the page, its
  // name stayed in the strip. Asked once, here; the canvas gets the answers.
  const sectionVerdicts = useSectionStatVisibility(activeView?.sections, { pageId, enabled: !editMode });
  const navSections = useMemo(
    () => (activeView?.sections ?? [])
        .filter(s => (s?.header?.title || '').trim() !== '')
        .filter(s => editMode || (canSeeByPerms(s?.header ?? {}, user) && !ownerHides(s?.header, user, false)))   // T697
        .filter(s => editMode || !statHidesSection(s, sectionVerdicts))
        .map(s => ({ id: s.id, config: s.header ?? {} })),
    [activeView, editMode, user, sectionVerdicts]
  );
  const { collapsed, toggle, expand, collapseAll, expandAll } = useV3SectionCollapse(activeView?.sections);
  // T1142: no seed and no per-section defaults here any more. The section HEADER
  // owns its curated filter state (useUserFilters, the same hook a data widget
  // mounts) and reports the derived layers up; this store only remembers the last
  // report per section id so the canvas can cascade it.
  const { sectionFilterResults, reportSectionFilters } = useSectionCascade();
  const scrollerRef = useRef(null);
  const pendingColumnOpenRef = useRef(null);
  const openConfigRef = useRef(null);

  const scrollToSection = useCallback((id) => {
    // Expand is handled by SectionNav onExpand={toggle} before this is called.
    // scrollToSection only scrolls; delay=250 if section was collapsed (animation time).
    const delay = collapsed[id] ? 250 : 80;
    setTimeout(() => {
      // Scope to the page scroller so a stacked record-detail overlay (which can
      // contain sections with matching ids) doesn't steal the match via a global
      // document query.
      const scroller = scrollerRef.current;
      if (!scroller) return;
      const el = scroller.querySelector('[data-section-id="' + id + '"]');
      if (!el) return;
      const navH = 40;
      const elTop = el.getBoundingClientRect().top;
      const scrollerTop = scroller.getBoundingClientRect().top;
      const target = scroller.scrollTop + elTop - scrollerTop - navH;
      scroller.scrollTo({ top: Math.max(0, target), behavior: 'smooth' });
    }, delay);
  }, [collapsed]);

  // T230: reveal-in-context — a GlobalSearch placement click hands off a payload
  // (utils/revealRow). When it targets THIS page and names a section, expand it
  // if collapsed and scroll to it (scoped scrollToSection — never a global
  // querySelector, see the stacked-record-detail lesson). Row-level scroll +
  // flash happens independently inside the target widget's TableBody
  // (useRowReveal), which is also the one to CONSUME the payload; here we only
  // peek, and a per-payload ts ref keeps collapse toggles from re-scrolling.
  const revealTsRef = useRef(0);
  useEffect(() => {
    const attempt = () => {
      const p = peekReveal();
      if (!p || !p.sectionId) return;
      if (String(p.pageId || '') !== String(pageId || '')) return;
      if (revealTsRef.current === p.ts) return;
      // T859 round 2+3: on a cross-page jump InterfacePage does NOT remount --
      // it is one component for every page -- so `config` in state is the
      // PREVIOUS page's config until the fetch lands (T862 lesson: page-scoped
      // state must reset with the page). Round 2 guarded existence only, which
      // an alien config satisfies: the pageViewId lookup then missed (the
      // target view is not among the OLD page's views), fell through, and
      // consumed the one-shot ts against the wrong config. Guard IDENTITY, not
      // presence: every page config declares its own pageId (enforced by
      // check_pageconfig_ids). `config` is in the deps, so the real load
      // re-runs this effect and the attempt repeats against the right views.
      if (!Array.isArray(config?.views) || String(config?.pageId || '') !== String(pageId || '')) return;
      // T859: the payload may address a section living under a DIFFERENT page
      // view (a StatTile jump target picked from a non-default view). Switch
      // first and leave the ts UNCONSUMED -- the view change swaps activeView,
      // so collapsed/toggle/scrollToSection are rebuilt, this effect re-runs,
      // and the re-attempt finds the section under the now-active view.
      if (p.pageViewId && p.pageViewId !== activeViewId
          && config.views.some(v => v.id === p.pageViewId)) {
        setActiveViewId(p.pageViewId);
        return;
      }
      // T1284: do NOT consume the one-shot before the collapse map knows this
      // section. `useV3SectionCollapse` seeds `{}` and fills it from `sections`
      // in an effect, so in the very commit where `config` first matches, the
      // map is still empty -- this effect ran, consumed `ts`, expanded nothing,
      // and every later re-run was blocked by the ts guard. The section then sat
      // collapsed with the payload already spent. Measured on a v3 page reached
      // by a full reload (Health list, T1284), where the race is near-certain;
      // GlobalSearch and the dependencies modal reach the same code by an
      // in-app navigate, where warm state usually hid it.
      if (!(p.sectionId in collapsed)) return;
      revealTsRef.current = p.ts;
      // `expand`, not `toggle`: idempotent by design (T248). The guarded toggle
      // was correct but says the wrong thing -- a reveal must never be able to
      // CLOSE a section, whatever the state it finds.
      expand(p.sectionId);
      scrollToSection(p.sectionId);
    };
    attempt();
    window.addEventListener('edablo:reveal-row', attempt);
    return () => window.removeEventListener('edablo:reveal-row', attempt);
  }, [pageId, collapsed, expand, scrollToSection, activeViewId, setActiveViewId, config]);

  // T970: mirror the active view into the URL (?view=) so every view has its own
  // shareable address. replace:true -- tab switches must not pile up history
  // entries (back should leave the page, not replay every tab ever clicked).
  // Identity guard (T859 lesson): InterfacePage does not remount across pages,
  // so until the fetch lands `config` -- and activeViewId with it -- still
  // belong to the PREVIOUS page; mirroring that would stamp the old page's view
  // id onto the new page's URL.
  useEffect(() => {
    if (!activeViewId) return;
    if (String(config?.pageId || '') !== String(pageId || '')) return;
    if (searchParams.get('view') === activeViewId) return;
    const next = new URLSearchParams(searchParams);
    next.set('view', activeViewId);
    setSearchParams(next, { replace: true });
  }, [activeViewId, config, pageId, searchParams, setSearchParams]);


  const [pickerInsert, setPickerInsert]   = useState(null); // T44 v3: {sectionId, atY} | null
  const [configuring,   setConfiguring]   = useState(null);
  const [configuringView, setConfiguringView] = useState(null);
  const [configuringSection, setConfiguringSection] = useState(null); // T44: v3 section-header editor
  const [multiSel, setMultiSel] = useState({ sectionId: null, ids: new Set() }); // T18: single-section multi-selection {sectionId, ids:Set}
  // T18: Ctrl/Cmd+click toggles a widget in the multi-selection WITHOUT opening WCP.
  // Single-section scope: a click in a different section resets the selection there.
  function toggleMultiSelect(secId, wid) {
    setConfiguring(null); // ctrl+click never keeps the single-widget WCP open
    setMultiSel(prev => {
      if (prev.sectionId && prev.sectionId !== secId) return { sectionId: secId, ids: new Set([wid]) };
      const ids = new Set(prev.ids);
      if (ids.has(wid)) ids.delete(wid); else ids.add(wid);
      return { sectionId: ids.size ? secId : null, ids };
    });
  }
  // T18: drop the multi-selection when leaving edit mode or switching view.
  useEffect(() => { setMultiSel({ sectionId: null, ids: new Set() }); }, [editMode, activeViewId]);
  // T113 S4b: publish the active view's page-action flags so the Topbar page-level
  // export / copy-link buttons can hide when the designer turned them off. Reset to
  // shown on unmount so system pages / navigation fall back to shown.
  // T782: `allowPrint` is no longer published -- the printer icon is gone and the
  // export button is gated by pdfFromView(...).enabled alone.
  useEffect(() => {
    setPageActions({ allowCopyLink: activeView?.allowCopyLink,
                     // T763 fix: the CANONICAL object has to travel too. S2 made the
                     // designer write view.pdf, but this call still forwarded only the
                     // legacy flat keys -- so a page export silently used the inherited
                     // name however the settings were filled in. Legacy keys stay for
                     // views nobody has re-saved; pdfFromView prefers the canon.
                     pdf: activeView?.pdf, allowPdf: activeView?.allowPdf, pdfOrientation: activeView?.pdfOrientation, pdfColors: activeView?.pdfColors, pdfTitle: activeView?.pdfTitle, pdfFilename: activeView?.pdfFilename,
                     pageId, viewId: activeViewId, viewLabel: activeView?.label ?? null });   // T746: view name for the printed path
  }, [activeView?.allowCopyLink, activeView?.allowPdf, activeView?.pdfOrientation, activeView?.pdfColors, activeView?.pdfTitle, activeView?.pdfFilename, activeView?.pdf, activeView?.label, pageId, activeViewId]);
  useEffect(() => () => resetPageActions(), []);
  // T18: descriptors of the currently multi-selected widgets (for the toolbar's
  // delete-confirm list) + the actions, routed to the section-scoped batch ops
  // (falling back to the legacy active-view ops if there is no owning section).
  const _multiSecLayout = multiSel.sectionId
    ? ((activeView?.sections ?? []).find(s => s.id === multiSel.sectionId)?.body?.layout ?? [])
    : (activeView?.layout ?? []);
  const multiSelItems = _multiSecLayout
    .filter(w => multiSel.ids.has(w.id))
    .map(w => ({ id: w.id, type: w.type, label: w.config?.label || w.config?.title || w.type }));
  const handleMultiDuplicate = () => {
    const ids = [...multiSel.ids];
    if (!ids.length) return;
    const newIds = multiSel.sectionId ? onSectionDuplicateWidgets(multiSel.sectionId, ids) : onDuplicateWidgets(ids);
    setMultiSel({ sectionId: multiSel.sectionId, ids: new Set(newIds || []) });
  };
  const handleMultiDelete = () => {
    const ids = [...multiSel.ids];
    if (!ids.length) return;
    if (multiSel.sectionId) onSectionRemoveWidgets(multiSel.sectionId, ids); else onRemoveWidgets(ids);
    setConfiguring(prev => (prev && ids.includes(prev.widgetId)) ? null : prev);
    setMultiSel({ sectionId: null, ids: new Set() });
  };
  const handleMultiDeselect = () => setMultiSel({ sectionId: null, ids: new Set() });
  // T18 (cross-page clipboard): copy the active multi-selection (composer section
  // only) to the widget clipboard, ordered top-to-bottom by layout position and
  // envelope-preserving. Paste lands via the picker's "Paste N widgets" on any page.
  const handleMultiCopyToClipboard = () => {
    const secId = multiSel.sectionId;
    if (!secId || !multiSel.ids.size) return;
    const layout = (activeView?.sections ?? []).find(s => s.id === secId)?.body?.layout ?? [];
    const widgets = [...multiSel.ids]
      .map(wid => layout.find(x => x.id === wid))
      .filter(Boolean)
      .sort((a, b) => (a.y - b.y) || (a.x - b.x))
      .map(w => { const { id: _id, x: _x, y: _y, ...spec } = w; return spec; });
    if (widgets.length) writeClipboardWidgets(widgets);
  };
  // T18 (single-widget clipboard): right-click "Copy to clipboard" on any section
  // widget -- reads the live layout item so views/shared/viewAccess/interactions are
  // all captured, then writes to edablo_widget_clipboard for picker "Paste N widgets".
  const handleCopyWidget = (secId, wid) => {
    const w = _findSecWidget(secId, wid);
    if (!w) return;
    const { id: _id, x: _x, y: _y, ...spec } = w;
    writeClipboardWidgets([spec]);
    showToast('Widget copied — paste on another page', 'success');
  };
  // T18 (format clipboard), rewritten in T1246: ephemeral {widgetType, typeKey,
  // typeConfig, size} holding a widget's LOOK -- the allow-listed presentation keys
  // of its default-view typeConfig (envelope) or flat config. Paste applies it to the
  // right-clicked widget plus any same-type widgets in the active multi-selection.
  // The vocabulary of "format" lives in utils/widgetFormat.js, not here: T18 kept a
  // six-name deny-list inline and it silently carried the title, the description, the
  // summary field, the aggregation, the jump target and the role gates.
  const [formatClipboard, setFormatClipboard] = useState(null);
  const _findSecWidget = (secId, wid) => {
    const sec = (activeView?.sections ?? []).find(s => s.id === secId);
    return (sec?.body?.layout ?? []).find(w => w.id === wid) || null;
  };
  // Bug fix: RecordHostStack's StatTile/Chart drilldown callbacks only carry a
  // widgetId (the ListPanel host mounts once at the page level, outside any
  // section), so -- unlike _findSecWidget above -- they need to locate the
  // OWNING section themselves. Also backs the `widgets` prop RecordHostStack
  // uses for cold stat-panel reconstruction + live WCP-edit sync. Both
  // previously read the long-gone v2 activeView.layout, always empty/null
  // since the T44 S7/S8 sections-only cutover -- silently dropping drilldown
  // "This view" column-settings writes and stat-panel live sync with zero error.
  const findWidgetSection = useCallback((wid) => {
    for (const sec of (activeView?.sections ?? [])) {
      const w = (sec.body?.layout ?? []).find(x => x.id === wid);
      if (w) return { sectionId: sec.id, widget: w };
    }
    return null;
  }, [activeView]);
  // T1087: a drill panel (StatTile tile, chart segment) writes its settings back
  // through whichever config SHAPE its host widget actually has, resolved here
  // once instead of per call site.
  //   envelope host (widget.views) -> the active view's typeConfig
  //   flat host                    -> the widget's own config
  // Chart used to be a view TYPE; T80 S2 made it a standalone widget
  // (viewRenderers.js: "'chart' left this map"), so a page chart is flat --
  // {id, type:'chart', config:{...}} with no `views` -- and it renders without
  // ViewRouter, hence without viewNav, hence it dispatches edablo:chart-drill with
  // viewId:null. The former chart-only handlers still resolved that viewId
  // against `widget.views ?? []`, got idx -1 and returned SILENTLY, so every
  // chart drill setting (column visibility, colOrder/widths/formats, panel
  // width, toolbar icons) was dropped before it could reach a save -- the drill
  // looked configured until it was closed, because RecordHostStack mirrors the
  // patch into its own stack state. A chart living as a view inside a linked
  // widget still carries an envelope and keeps the typeConfig path.
  const patchDrillHostConfig = useCallback((wid, viewId, patch, ruleKey = null) => {
    const found = findWidgetSection(wid);
    if (!found) return;
    const views = Array.isArray(found.widget?.views) ? found.widget.views : null;
    if (views && views.length > 0) {
      // Envelope host: an unresolvable viewId stays a no-op ON PURPOSE -- writing
      // the patch onto the flat config of a multi-view widget would strand it
      // where no renderer reads it.
      const idx = views.findIndex(v => (v.viewId != null ? v.viewId : v.id) === viewId);
      if (idx < 0) return;
      onSectionUpdateWidgetViewTypeConfig(found.sectionId, wid, idx, patch);
      return;
    }
    const cfg = found.widget?.config ?? {};   // T2494: the list of an alert RULE is kept on that rule
    onSectionUpdateWidgetConfig(found.sectionId, wid, ruleKey ? { ...cfg, rules: withRuleList(cfg.rules, ruleKey, patch.listTable) } : { ...cfg, ...patch });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [findWidgetSection]);
  const allSectionWidgets = useMemo(() => {
    const out = [];
    for (const sec of (activeView?.sections ?? [])) {
      out.push(...(sec.body?.layout ?? []));
    }
    return out;
  }, [activeView]);
  const _shownIdx = (w) => activeViewIndex(w, w.id, true, configuring?.widgetId === w.id ? editViewId : null);   // T2613: the format of the view on the screen, not of the first one
  const _widgetFormat = (w) => pickWidgetFormat(formatBase(w, _shownIdx(w)), formatTypeKey(w, _shownIdx(w)));
  const handleCopyFormat = (secId, wid) => {
    const w = _findSecWidget(secId, wid);
    if (!w) return;
    // T18 (size-on-paste): capture grid w/h too. Composer layout items carry w/h;
    // full-bleed widgets have none -> size:null and paste leaves geometry untouched.
    const size = (typeof w.w === 'number' && typeof w.h === 'number') ? { w: w.w, h: w.h } : null;
    // typeKey (view type for envelope widgets, widget type for flat ones) is what
    // the type-specific half of the allow-list is keyed on at paste time.
    setFormatClipboard({ widgetType: w.type, typeKey: formatTypeKey(w, _shownIdx(w)), typeConfig: _widgetFormat(w), size });
  };
  const handlePasteFormat = (secId, wid) => {
    if (!formatClipboard) return;
    const w = _findSecWidget(secId, wid);
    if (!w || w.type !== formatClipboard.widgetType) return;
    const targetIds = new Set([wid]);
    if (multiSel.sectionId === secId && multiSel.ids.size) {
      const layout = (activeView?.sections ?? []).find(s => s.id === secId)?.body?.layout ?? [];
      for (const tid of multiSel.ids) {
        const tw = layout.find(x => x.id === tid);
        if (tw && tw.type === formatClipboard.widgetType) targetIds.add(tid);
      }
    }
    for (const tid of targetIds) {
      const tw = _findSecWidget(secId, tid);
      if (!tw) continue;
      // T1246: PAINT, don't merge. applyableWidgetFormat returns every allow-listed
      // key, including the ones the source lacks (as undefined), so the target ends
      // up looking like the source instead of merely gaining its decorations --
      // pasting a plain tile's format onto a coloured one now clears the colours.
      // Resolved per TARGET, because the type-specific half only applies when source
      // and target are the same view/widget type.
      const fmt = applyableWidgetFormat(formatClipboard.typeConfig, formatClipboard.typeKey, formatTypeKey(tw, _shownIdx(tw)), formatBase(tw, _shownIdx(tw)));   // T2209: target base -> nested progress keys merge into its own `progress`
      if (Array.isArray(tw.views) && tw.views.length) onSectionUpdateWidgetViewTypeConfig(secId, tid, _shownIdx(tw), fmt);
      else onSectionUpdateWidgetConfig(secId, tid, { ...(tw.config ?? {}), ...fmt });
    }
    // T18: size rides along with formatting (opt A). One compacting layout pass for
    // all targets, AFTER the typeConfig writes -- both funnel through
    // patchSectionLayout->updateConfig (configRef-synchronous) so they compose on
    // the same composer items. Full-bleed sections (no composer layout) no-op.
    if (formatClipboard.size) onSectionResizeWidgets(secId, [...targetIds], formatClipboard.size.w, formatClipboard.size.h);
  };
  const [pendingConfigId, setPendingConfigId] = useState(null); // auto-open WCP after add
  const [pendingConfigSection, setPendingConfigSection] = useState(null); // T44 v3: {sectionId, widgetId} auto-open WCP after add

  // T862: every selection below names a widget / section / view that exists in
  // THIS page's config. InterfacePage is mounted once on the '*' route and only
  // its pageId changes, so without this an open config panel or a live
  // multi-selection survives the jump and keeps addressing ids that belong to the
  // page the designer just left — the same staleness class that let the page undo
  // stack cross pages (see the [pageId] reset in usePageEditor). Updaters return
  // the previous value when there is nothing to clear, so a plain mount does not
  // cost a second render.
  useEffect(() => {
    setPickerInsert(null);
    setConfiguring(null);
    setConfiguringView(null);
    setConfiguringSection(null);
    setPendingConfigId(null);
    setPendingConfigSection(null);
    setMultiSel(prev => (prev.sectionId || prev.ids.size) ? { sectionId: null, ids: new Set() } : prev);
  }, [pageId]);



  // Keep openConfigRef always pointing to current openConfig (avoids stale closure in event listener)
  openConfigRef.current = openConfig;

  // Open WCP on columns section + auto-open column settings popover
  useEffect(() => {
    const h = e => {
      const {fieldId, widgetId: wid} = e.detail || {};
      if (!fieldId || !wid) return;
      openConfigRef.current?.(wid);
      pendingColumnOpenRef.current = fieldId;
    };
    window.addEventListener('edablo:open-column-settings', h);
    return () => window.removeEventListener('edablo:open-column-settings', h);
  }, []);

  useWidgetConfigPersist({ editMode, sections: activeView?.sections, onSectionPatchWidget, patchWidget });   // T1372 S2: widget bodies persist a slice of their own config


  // Re-dispatch once WCP is open (ColumnsSection is now mounted)
  useEffect(() => {
    if (configuring && pendingColumnOpenRef.current) {
      const fid = pendingColumnOpenRef.current;
      pendingColumnOpenRef.current = null;
      setTimeout(() => {
        window.dispatchEvent(new CustomEvent('edablo:wcp-nav', { detail: { section: 'columns' } }));
        window.dispatchEvent(new CustomEvent('edablo:open-column-settings', { detail: { fieldId: fid } }));
      }, 150);
    }
  }, [configuring]);

  useEffect(() => {
    if (!pendingConfigId) return;
    const w = activeView?.layout?.find(w => w.id === pendingConfigId);
    if (w) { openConfig(pendingConfigId); setPendingConfigId(null); }
  }, [activeView, pendingConfigId]); // eslint-disable-line

  useEffect(() => {
    if (!pendingConfigSection) return;
    const { sectionId, widgetId } = pendingConfigSection;
    const arr = activeView?.sections?.find(s => s.id === sectionId)?.body?.layout ?? [];
    if (arr.find(w => w.id === widgetId)) { openConfig(widgetId, sectionId); setPendingConfigSection(null); }
  }, [activeView, pendingConfigSection]); // eslint-disable-line

  // T1136 S4: the "auto-open WCP after going full-bleed" effect is gone with
  // the FULL PAGE picker group (pendingFullBleedConfig machinery retired).

  function openConfig(widgetId, sectionId = null) {
    let w = null;
    if (sectionId) {
      const sec = activeView?.sections?.find(s => s.id === sectionId);
      w = (sec?.body?.layout ?? []).find(x => x.id === widgetId);
    } else {
      w = (activeView?.layout ?? []).find(x => x.id === widgetId);
    }
    if (w) {
      setConfiguringSection(null);
      setConfiguringView(null);
      setConfiguring({ widgetId, sectionId, widgetType: w.type, config: w.config ?? {} });   // T1498: layoutH/W had no reader
      setMultiSel({ sectionId: null, ids: new Set() }); // T18: opening WCP clears multi-selection
      // [T784] Open the panel on the view you are LOOKING AT, not the default
      // one. The canvas resolves its view through resolveWidgetViews (persisted
      // choice -> default -> nearest renderable), so seeding from defaultViewId
      // alone meant that after a ViewSwitcher switch the tabs highlighted a
      // different view than the canvas rendered. Not cosmetic: editViewId feeds
      // editIdx in WidgetConfigPanel, so every per-view section (fields, sort,
      // filter, grouping, display) silently edited the other view. Same T780
      // resolver as the render and the write path -- one answer to "which view".
      const isData = w.type === 'data' || w.type === 'table';
      setEditViewId(isData ? (resolveWidgetViews(w, widgetId, true, null).currentView?.viewId ?? null) : null);
    }
  }
  const layoutsMgrOpen = useLayoutsManagerOpen(
    configuring && { widgetId: configuring.widgetId, sectionId: configuring.sectionId, viewId: editViewId },
    (was) => { openConfig(was.widgetId, was.sectionId); if (was.viewId) setEditViewId(was.viewId); });

  function openViewConfig(viewId) {
    const v = (config?.views ?? []).find(v => v.id === viewId);
    if (v) { setConfiguring(null); setConfiguringView(viewId); }
  }

  function handleWidgetUpdate(widgetId, newCfg) {
    if (configuring?.sectionId) onSectionUpdateWidgetConfig(configuring.sectionId, widgetId, newCfg);
    else onUpdateWidgetConfig(widgetId, newCfg);
    setConfiguring(prev => prev?.widgetId === widgetId ? { ...prev, config: newCfg } : prev);
    // Open stat panels read their config live from the layout (widgets prop on
    // RecordHostStack), so editing a StatTile in WCP propagates automatically.
  }

  function handleRemove(widgetId) {
    if (configuring?.sectionId) onSectionRemoveWidget(configuring.sectionId, widgetId);
    else onRemoveWidget(widgetId);
    if (configuring?.widgetId === widgetId) setConfiguring(null);
  }

  function handleLayoutUpdate(widgetId, partial) {
    if (configuring?.sectionId) onSectionUpdateWidgetLayout(configuring.sectionId, widgetId, partial);
    else onUpdateWidgetLayout(widgetId, partial);
    setConfiguring(prev => {
      if (prev?.widgetId !== widgetId) return prev;
      const next = { ...prev };
      return next;
    });
  }

  // T1749: this block sits ABOVE the early returns because it now contains
  // HOOKS -- useSectionStatVisibility, useMemo and useEffect must run in the same
  // order on every render, and the three `return`s below are conditional. The
  // pageChrome call itself is pure and could have stayed where it was; keeping it
  // WITH the values derived from it is what makes the dependency readable.
  // T1670: the page-chrome rules live in utils/pageChrome.js -- eight values,
  // eight lines of code and thirty-five of reasoning, lifted out so this file
  // has room for the next page property at all. See that file for why the cut
  // is here and not at the editors block.
  const { allViews, views, showViewTabs, allowCopyLink, allowPdf, showActionRow }
    = pageChrome({ config, activeView, user, editMode });
  // T1749: the tab's own condition -- the second, perpendicular gate on top of
  // the role filter above. See hooks/useVisibleTabs.js for why it is one unit.
  const visibleViews = useVisibleTabs(views, { pageId, editMode, activeViewId, setActiveViewId });

  if (loading || validPages === undefined) return <Spinner />;

  // Block phantom pages (not a sidebar subsection) for every user -- no designer,
  // no empty config canvas. validPages is null only when the menu fetch failed,
  // in which case we fail open and render normally rather than block a real page.
  // Still waiting on the unlinked lookup: show nothing rather than flash a
  // "doesn't exist" that is about to be replaced by the page itself.
  if (pageAccess(menuMiss, mayAskUnlinked, unlinkedOk) === 'pending') return <Spinner />;
  if (pageAccess(menuMiss, mayAskUnlinked, unlinkedOk) === 'blocked') {
    // T1752: the three-way answer (Start screen / named role / unchanged
    // sentence) lives in NoPageHere -- including WHY the third one stays
    // indistinguishable from "does not exist".
    return <NoPageHere user={user} roleBlocked={knownPages instanceof Set && knownPages.has(pageId)}
             hasClientSections={Array.isArray(navMenu) ? hasVisibleClientSections(navMenu) : undefined} />;
  }

  // Asked once: the widget picker wants it to decide its own first-run copy, and
  // the empty state wants it to decide whether there is anything to look at.
  const pageHasWidgets = (activeView?.sections ?? [])
    .some(s => (s.body?.layout?.length ?? 0) > 0 || !!s.body?.widget);

  return (
    <PageIdContext.Provider value={pageId}>
    <div className="flex flex-col h-full">
      {/* T1534: the save-error banner moved to components/SaveErrorBanner.jsx --
          see that file for the Reload/Retry split and for why the cut is here. */}
      {editMode && <SaveErrorBanner error={saveError} onRetry={retrySave} onDismiss={clearSaveError} />}
      {showActionRow && (
      <div data-toolbar className="flex items-center border-b border-line bg-surface pr-4">
        {/* T711: min-w-0 -- without it seven view tabs pushed <main> to 747 px on a
            390 px phone and the whole page scrolled sideways (measured 2026-09-02). */}
        <div className="flex-1 min-w-0">
          {showViewTabs && (
          <ViewTabs views={visibleViews} activeId={activeViewId} onSelect={setActiveViewId}
            editMode={editMode} onAddView={onAddView} onRenameView={onRenameView} onUpdateView={onUpdateView} onDeleteView={onDeleteView} onCopyView={onCopyView} onConfigureView={openViewConfig} onReorderViews={onReorderViews} />
          )}
        </div>
        {mayBuild && editMode && saving && (
          <span className="text-xs text-fg-muted shrink-0">Saving…</span>
        )}
        {/* Document actions for this page/view (T261, moved from Topbar T113 S4).
            Visibility per active view via the WCP "Page actions" toggles. */}
        {editMode && <PageSettingsLauncher config={config} onPatchPage={onPatchPage} />}
        {allowCopyLink && <CopyLinkButton size={14} title={tc('chrome.copyLink')} className="flex-shrink-0 p-1.5 rounded-lg text-fg-muted hover:bg-surface-2 transition-colors" />}
        {allowPdf && <PdfButton size={14} title={tc('chrome.printPdf')}
          className="flex-shrink-0 p-1.5 rounded-lg text-fg-muted hover:bg-surface-2 transition-colors" />}
      </div>
      )}

      {navSections.length > 1 && (
        <SectionNav sections={navSections} collapsedSections={collapsed} onNavigate={scrollToSection} onExpand={toggle} onCollapseAll={collapseAll} onExpandAll={expandAll} onReorder={editMode ? onReorderSection : undefined} />
      )}
      <div ref={scrollerRef} className="flex-1 overflow-y-auto overscroll-y-contain p-4 bg-surface" style={(configuring || configuringView || configuringSection) && !narrowViewport ? {paddingBottom: "230px"} : {}}>
        {!views.length && !editMode ? (
          <div className="flex flex-col items-center justify-center h-64 text-fg-muted gap-2">
            {/* T861: "no content yet" and "every view here is restricted" are
                different problems and used to read the same. The page itself is
                already in this user's nav, so naming the role block leaks
                nothing they cannot see -- it is the same message a role-blocked
                page shows above, and it tells the designer their gating is
                total rather than that the page came out empty. */}
            <p className="text-xs">{allViews.length ? 'This page is not available for your role.' : 'This page has no content yet.'}</p>
          </div>
        ) : (
          /* T1752 S5: a page with no WIDGETS rendered as an empty grid, which in
             Live is indistinguishable from a page that failed to load. Decided
             here rather than in the canvas: this is where the view and the mode
             are already known, and SectionedCanvas sits on its size cap.
             ⚠ NO WIDGETS, not "no sections": the schema refuses a view with zero
             sections outright (`views[0].sections must contain at least one
             (root) section`, measured against /api/page-config), so a
             sections-length test would have been an empty state for a state that
             cannot exist. The real empty page is a root section with nothing in
             it -- which is exactly what a freshly created page IS. */
          <>
          {!pageHasWidgets && <EmptyPage editMode={editMode} missing={!!config?._missing} />}
          {!(config?._missing && !editMode) /* T1809: nothing below "no longer exists" -- no 2nd empty text */ && <SectionedCanvas view={activeView} editMode={editMode} sectionVerdicts={sectionVerdicts} onSectionLayoutSave={onSectionLayoutSave}
            collapsed={collapsed} onToggleCollapse={toggle}
            selectedSectionId={configuringSection}
            onSelectSection={(id) => { setConfiguring(null); setConfiguringView(null); setConfiguringSection(id); setMultiSel({ sectionId: null, ids: new Set() }); }}
            onConfigureWidget={editMode ? ((secId, wid) => openConfig(wid, secId)) : undefined}
            onRemoveWidget={(secId, wid) => { onSectionRemoveWidget(secId, wid); setConfiguring(prev => prev?.widgetId === wid ? null : prev); }}
            onDuplicateWidget={(secId, wid) => onSectionDuplicateWidget(secId, wid)}
            onUpdateWidgetConfig={(secId, wid, cfg) => onSectionUpdateWidgetConfig(secId, wid, cfg)}
            onUpdateWidgetViewTypeConfig={(secId, wid, vi, patch) => onSectionUpdateWidgetViewTypeConfig(secId, wid, vi, patch)}
            selectedWidgetId={configuring?.widgetId ?? null}
            multiSelIds={multiSel.ids} multiSelSectionId={multiSel.sectionId} onToggleMultiSelect={toggleMultiSelect}
            onCopyFormat={handleCopyFormat} onPasteFormat={handlePasteFormat} formatClipboardType={formatClipboard?.widgetType ?? null}
            onCopyWidget={editMode ? handleCopyWidget : undefined}
            editViewId={editViewId}
            onInsertWidget={mayBuild && editMode ? ((secId, atY) => setPickerInsert({ sectionId: secId, atY })) : null}
            onAddSection={mayBuild && editMode ? onAddSection : null}
            onMoveSection={mayBuild && editMode ? onMoveSection : null}
            onReorderSections={mayBuild && editMode ? onReorderSection : null}
            onMoveWidgetToSection={mayBuild && editMode ? onMoveWidgetToSection : null}
            onCreateSectionFromWidget={mayBuild && editMode ? onCreateSectionFromWidget : null}
            onMoveWidgetsToSection={mayBuild && editMode ? ((from, ids, to, at, anchorId) => { onMoveWidgetsToSection(from, ids, to, at, anchorId); setMultiSel({ sectionId: null, ids: new Set() }); }) : null}
            onCreateSectionFromWidgets={mayBuild && editMode ? ((from, ids, atIndex) => { onCreateSectionFromWidgets(from, ids, atIndex); setMultiSel({ sectionId: null, ids: new Set() }); }) : null}
            sectionFilterResults={sectionFilterResults} onSectionFilters={reportSectionFilters} showBorders={showBorders} />}
          </>
        )}
      </div>

      {pickerInsert && (
        <Suspense fallback={null}><WidgetPickerPanel
          hasWidgets={pageHasWidgets}
          hideSectionHeader
          onAdd={(type, defaultSize, viewType, presetConfig) => {
            const sid = pickerInsert.sectionId;
            const nid = onSectionAddWidget(sid, type, defaultSize, pickerInsert.atY, viewType ? { _initViewType: viewType } : (presetConfig ? JSON.parse(JSON.stringify(presetConfig)) : null));   // T2169: a preset seeds its config
            setPickerInsert(null);
            if (nid) setPendingConfigSection({ sectionId: sid, widgetId: nid });
          }}
          onPaste={() => { onSectionPasteWidget(pickerInsert.sectionId, pickerInsert.atY); setPickerInsert(null); }}
          onClose={() => setPickerInsert(null)}
        /></Suspense>
      )}
      {editMode && multiSel.ids.size >= 2 && (
        <MultiSelectToolbar items={multiSelItems} onDuplicate={handleMultiDuplicate} onDelete={handleMultiDelete} onDeselect={handleMultiDeselect} onCopyToClipboard={handleMultiCopyToClipboard} />
      )}
      <AiExtractMount />
      <RecordHostStack
        widgets={allSectionWidgets}
        onPatchStatLinkedTable={(wid, lt, ruleKey) => patchDrillHostConfig(wid, null, { listTable: lt }, ruleKey)}
        onPatchChartLinkedTable={(wid, viewId, lt) => patchDrillHostConfig(wid, viewId, { listTable: lt })}
        onPatchStatConfig={(wid, patch) => patchDrillHostConfig(wid, null, patch)}
        onPatchChartConfig={(wid, viewId, patch) => patchDrillHostConfig(wid, viewId, patch)}
      />
      {mayBuild && <Suspense fallback={null}><RecordLayoutsManagerHost /></Suspense>}
      {mayBuild && <ManualOrdersManagerHost />}
      <RecordFormHost />
      <RecordDeleteHost />
      {configuringView && (() => {
        const vw = (config?.views ?? []).find(v => v.id === configuringView);
        return vw ? (
          <Suspense fallback={null}><GuardedConfigPanel
            widgetId={vw.id}
            widgetType="view"
            config={vw}
            onUpdate={(id, patch) => onUpdateView(id, patch)}
            onClose={() => setConfiguringView(null)}
          /></Suspense>
        ) : null;
      })()}
      {configuringSection && (() => {
        const sec = (activeView?.sections ?? []).find(s => s.id === configuringSection);
        return sec ? (
          <SectionTablesContext.Provider value={sectionTableIds(sec)}><Suspense fallback={null}><GuardedConfigPanel
            widgetId={sec.id}
            widgetType="section_header"
            config={sec.header ?? {}}
            onUpdate={(id, nh) => patchSectionHeader(id, nh)}
            onRemove={(activeView?.sections?.length ?? 0) > 1 ? (id) => onRemoveSection(id) : undefined}
            onClose={() => setConfiguringSection(null)}
          /></Suspense></SectionTablesContext.Provider>
        ) : null;
      })()}
      {configuring && (() => {
        const sec = configuring.sectionId ? (activeView?.sections ?? []).find(s => s.id === configuring.sectionId) : null;
        const cw = configuring.sectionId
          ? (sec?.body?.layout ?? []).find(w => w.id === configuring.widgetId)
          : (activeView?.layout ?? []).find(w => w.id === configuring.widgetId);
        // T1136 S2: Fill eligibility for the height control, provided by
        // context so no display cfg prop-drills it. Eligible = composer
        // widget alone in the LAST section; enabling snaps to full width
        // (T1096 rule: full page means full page).
        const _secsAll = activeView?.sections ?? [];
        const _secIdx = configuring.sectionId ? _secsAll.findIndex(s => s.id === configuring.sectionId) : -1;
        const _fillEligible = !!sec && sec.body?.kind === 'composer'
          && _secIdx === _secsAll.length - 1 && (sec.body?.layout ?? []).length === 1;
        const _fillActive = !!cw?.config?.fillPage;
        const _fillCtx = (_fillEligible || _fillActive) ? {
          eligible: _fillEligible, active: _fillActive,
          onChange: (on) => onSectionPatchWidget(configuring.sectionId, configuring.widgetId,
            (w) => on
              ? { ...w, x: 0, w: COLS, config: { ...(w.config ?? {}), fillPage: true } }
              : { ...w, config: { ...(w.config ?? {}), fillPage: false } }),
        } : null;
        return (
        <FillModeCtx.Provider value={_fillCtx}>
        <Suspense fallback={null}><GuardedConfigPanel
          widgetId={configuring.widgetId} widgetType={configuring.widgetType}
          config={configuring.config} onUpdate={handleWidgetUpdate}
          widget={cw ?? null}
          disableOutsideClose={layoutsMgrOpen}
          patchWidget={(fn) => configuring.sectionId ? onSectionPatchWidget(configuring.sectionId, configuring.widgetId, fn) : patchWidget(configuring.widgetId, fn)}
          editViewId={editViewId} setEditViewId={setEditViewId}
          onUpdateLayout={handleLayoutUpdate}
          onClose={() => setConfiguring(null)}
          onRemove={handleRemove}
          onDuplicate={configuring.sectionId ? (wid) => onSectionDuplicateWidget(configuring.sectionId, wid) : onDuplicateWidget}
        /></Suspense>
        </FillModeCtx.Provider>
        );
      })()}
    </div>

  </PageIdContext.Provider>
  );
}
