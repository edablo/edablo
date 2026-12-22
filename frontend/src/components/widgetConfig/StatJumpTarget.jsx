// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/StatJumpTarget.jsx -- T859
// Target picker for the StatTile "go to page" click action: page (a sidebar
// subsection) -> optional section on that page -> optional widget in that
// section -> optional view of that widget -> optional curated filter tab of
// that view (T1013) -> optional section INSIDE a record detail (T1020).
// onChange receives a PATCH of the target keys {pageId, url, sectionId,
// pageViewId, widgetId, viewId, tabId, recordSectionId}; the parent merges it
// into c.statJump. Every step up the chain clears the steps below it, so a
// stored target can never point across two different pages.
//
// T1020: a record_detail view renders sections of its own -- they live in the
// RECORD LAYOUT (record_layouts/<tableId>.json), not in the page config, so the
// page-level Section select cannot see them. The layout is resolved from the
// view's OWN recordLayoutId (resolveLayout, never the table default): one table
// can hold several layouts whose sections share names but not ids.
//
// Page options come from getMenuAll (?all=1: a designer may target a hidden
// page); sections/widgets come from the target page's own config
// (GET /api/page-config/:id, draft-aware). Both are the exact sources the
// Sidebar and InterfacePage render from, so what the picker offers is what
// navigation can actually reach. A stored id that no longer resolves surfaces
// as an inline amber note instead of an empty select, so the designer sees the
// target died without leaving the panel (soft integrity -- the canvas pill's
// field-integrity engine is table-schema based and does not cover page refs).

import { sectionLabel, viewsOf } from '../../utils/recordViews';   // T684
import { useContext, useEffect, useMemo, useState } from 'react';
import { CardSectionsContext } from '../../context/CardSectionsContext';   // T2196 #3
import CardJumpPicker, { CLEAR_JUMP_PAGE, JUMP_MODE_OPTS } from './CardJumpPicker';
import { AlertTriangle } from 'lucide-react';
import SearchableSelect from '../SearchableSelect';
import { F, Seg } from './PanelPrimitives';
import { getMenuAll } from '../../api/system';
import { apiGet } from '../../api/client';
import { getRecordLayouts } from '../../api/builder';
import { withDraft } from '../../state/interfaceView';
import { resolveWidgetViews } from '../../hooks/useWidgetViews';
import { resolveLayout } from '../../utils/recordLayouts';
import { withAllTab } from '../../utils/userTabs';

// InterfacePage.jsx derives a pageId from a subsection url with exactly this
// transform (strip /panel, slashes -> dashes); replicated here so the stored
// pageId matches what the reveal handler compares against.
const urlToPageId = (u) => {
  const norm = (u || '').startsWith('/panel') ? ((u || '').slice(6) || '/') : (u || '');
  return norm.replace(/^\//, '').replace(/\//g, '-') || 'home';
};

function MissingNote({ label }) {
  return (
    <div className="flex items-center gap-1.5 px-2 py-1 rounded-lg border border-amber-300 bg-amber-50">
      <AlertTriangle size={12} className="text-amber-600 shrink-0" />
      <span className="text-2xs text-amber-700 truncate">{label}</span>
    </div>
  );
}

function StatJumpTarget({ value, onChange }) {
  const v = value ?? {};
  const [menu, setMenu] = useState(null);       // null = loading; [] = loaded
  const [pageCfg, setPageCfg] = useState(null); // target page config; {error:true} on fetch failure
  const [recLayouts, setRecLayouts] = useState(null); // T1020: record layouts of the target widget's table

  useEffect(() => {
    let alive = true;
    getMenuAll()
      .then((d) => { if (alive) setMenu(d?.menu ?? []); })
      .catch(() => { if (alive) setMenu([]); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    if (!v.pageId) { setPageCfg(null); return; }
    setPageCfg(null);
    apiGet(withDraft('/api/page-config/' + v.pageId))
      .then((d) => { if (alive) setPageCfg(d ?? { error: true }); })
      .catch(() => { if (alive) setPageCfg({ error: true }); });
    return () => { alive = false; };
  }, [v.pageId]);

  const pageOpts = useMemo(() => {
    const out = [];
    for (const sec of (menu ?? [])) {
      for (const sub of (sec.subsections ?? [])) {
        if (!sub?.url) continue;
        out.push({ value: sub.url, label: [sec.label, sub.label].filter(Boolean).join(' \u203a ') || sub.url });
      }
    }
    return out;
  }, [menu]);

  // Flatten sections across every page-view; prefix with the view label only
  // when the target page actually has more than one view. Each option carries
  // its OWNING page-view id -- the reveal handler must switch the page to that
  // view before the section can scroll (a section under a non-default view is
  // otherwise unreachable, T859 fix #3).
  const sections = useMemo(() => {
    const views = Array.isArray(pageCfg?.views) ? pageCfg.views : [];
    const multi = views.length > 1;
    const out = [];
    for (const pv of views) {
      const secs = pv?.sections ?? [];
      secs.forEach((s, i) => {
        if (!s?.id) return;
        // A titleless section used to render as a literal "Untitled section" --
        // and a page with several of them offered the same dead label N times
        // (widgets already dedupe with an ordinal, sections did not). The
        // position is at least an address the designer can count to.
        const title = String(s.header?.title ?? '').trim() || `Section ${i + 1}`;
        out.push({ id: s.id, sec: s, pageViewId: pv.id ?? null, label: multi ? (pv.label || 'View') + ' \u203a ' + title : title });
      });
    }
    return out;
  }, [pageCfg]);

  // T1020 r2: a chain link with exactly ONE candidate is not a choice. A page
  // that is a single full-bleed record_detail forced the designer to first pick
  // "Untitled section" and then an unnamed widget before the record's own
  // sections appeared -- three clicks to express "this page", and the first two
  // read as noise, so the feature looked absent. Unambiguous links resolve
  // silently. Nothing is written to the config by resolving; the record-section
  // pick below writes the WHOLE resolved chain at once, because the payload's
  // reader addresses the widget by id and a half-stored chain has no addressee.
  const autoSection = (!v.sectionId && sections.length === 1) ? sections[0] : null;
  const effSectionId = v.sectionId || autoSection?.id || null;
  const selSection = sections.find((s) => s.id === effSectionId) ?? null;

  // T859 round 2: a data widget's title lives PER VIEW in view.typeConfig.title
  // (viewToFlat merges it into the flat config at render time) -- w.config.title
  // only exists on legacy flat widgets. Resolve: flat title -> default view's
  // title -> any view's title -> widget type; then dedupe repeated labels with
  // an ordinal so two untitled tables don't read as identical options.
  const widgetLabel = (w) => {
    const flatT = String(w.config?.title || w.config?.label || '').trim();
    if (flatT) return flatT;
    const vs = (Array.isArray(w.views) ? w.views : []).filter((x) => x && x.viewId);
    const dflt = vs.find((x) => x.viewId === w.viewAccess?.defaultViewId) || vs[0];
    const vT = String(dflt?.typeConfig?.title || '').trim()
      || vs.map((x) => String(x?.typeConfig?.title || '').trim()).find(Boolean);
    return vT || w.type || w.id;
  };

  const widgets = useMemo(() => {
    const body = selSection?.sec?.body;
    if (!body) return [];
    // T1136 S8: sections are composer-only (files migrated, server + load
    // normalizers keep it that way), so the widget list is just the layout.
    const list = body.layout ?? [];
    const out = list.filter((w) => w && w.id).map((w) => ({ id: w.id, w, label: widgetLabel(w) }));
    const seen = {};
    for (const x of out) {
      seen[x.label] = (seen[x.label] || 0) + 1;
      if (seen[x.label] > 1) x.label = x.label + ' (' + seen[x.label] + ')';
    }
    return out;
  }, [selSection]);

  // Same "one candidate is not a choice" rule as the section above: a lone
  // widget in the resolved section needs no picking for the record step to open.
  const autoWidget = (!v.widgetId && widgets.length === 1) ? widgets[0] : null;
  const effWidgetId = v.widgetId || autoWidget?.id || null;
  const selWidget = widgets.find((x) => x.id === effWidgetId) ?? null;
  const views = (Array.isArray(selWidget?.w?.views) ? selWidget.w.views : []).filter((x) => x && x.viewId);

  // T1013: curated filter tabs live PER VIEW (in that view's typeConfig), so the
  // list must come from the view that will ACTUALLY render after the jump --
  // otherwise a two-view widget offers the calendar's tabs for a table landing.
  // resolveWidgetViews answers "which view" with the renderer's own priority
  // chain, fed the picked viewId through the very slot the jump writes at
  // runtime (persisted = priority 2); no pick -> the widget's default view.
  const jumpView = useMemo(
    () => (selWidget ? resolveWidgetViews(selWidget.w, null, false, null, v.viewId || null).currentView : null),
    [selWidget, v.viewId],
  );

  // T1020: a record_detail view scrolls to the sections of its RECORD LAYOUT,
  // which the page config knows nothing about. Fetch the layouts of the
  // widget's table (getRecordLayouts is draft-aware and cached) only when the
  // view that will actually render after the jump is a record detail.
  const jumpTableId = selWidget?.w?.shared?.tableId ?? selWidget?.w?.config?.tableId ?? null;
  const isRecordJump = jumpView?.type === 'record_detail';
  useEffect(() => {
    let alive = true;
    if (!isRecordJump || !jumpTableId) { setRecLayouts(null); return; }
    setRecLayouts(null);
    getRecordLayouts(jumpTableId)
      .then((r) => { if (alive) setRecLayouts(Array.isArray(r?.layouts) ? r.layouts : []); })
      .catch(() => { if (alive) setRecLayouts([]); });
    return () => { alive = false; };
  }, [isRecordJump, jumpTableId]);

  // Titled sections of the PINNED layout (resolveLayout, T913: a layoutId that
  // no longer resolves is an error, not a reason to fall back to the table
  // default). Both layout shapes, mirroring RecordDetailBody's own nav lists so
  // the picker offers exactly what the record can scroll to: T44 `sections[]`
  // and the legacy flat grid, where a section is a `section_header` widget.
  const recordSections = useMemo(() => {
    if (!isRecordJump || recLayouts === null) return [];
    const { layout } = resolveLayout(recLayouts, jumpView?.typeConfig?.recordLayoutId ?? null);
    if (!layout) return [];
    if (Array.isArray(layout.sections)) {
      return layout.sections
        .filter((s) => s?.id && String(s.header?.title ?? '').trim() !== '')
        .map((s) => ({ value: s.id, label: sectionLabel(s, viewsOf(layout)), sec: s }));
    }
    return (layout.grid ?? [])
      .map((g) => ({ id: g.i, w: layout.widgets?.[g.i] }))
      .filter((x) => x.id && x.w?.type === 'section_header' && String(x.w.config?.title ?? '').trim() !== '')
      .map((x) => ({ value: x.id, label: String(x.w.config.title).trim(), sec: null }));
  }, [isRecordJump, recLayouts, jumpView]);

  const selRecordSection = recordSections.find((s) => s.value === v.recordSectionId) ?? null;

  // T1020 r3: the record's sections hold widgets of their own, and those widgets
  // carry their own view envelope -- so the chain continues INSIDE the record
  // exactly as it does on a page: section -> widget -> filter tab. The keys the
  // runtime reads are the same ones (`edablo_jump_tab` is scoped by the widget id
  // that LinkedViewWidget hands ViewRouter, i.e. the record widget's own id), so
  // nothing new is needed on the landing side.
  const recordWidgets = useMemo(() => {
    const body = selRecordSection?.sec?.body;
    if (!body) return [];
    const out = (body.grid ?? [])
      .map((g) => ({ id: g.i, w: body.widgets?.[g.i] }))
      .filter((x) => x.id && x.w && x.w.type !== 'section_header')
      .map((x) => ({
        id: x.id,
        w: x.w,
        label: String(x.w.config?.title || x.w.config?.lastKnownTitle || '').trim() || x.w.type || x.id,
      }));
    const seen = {};
    for (const x of out) {
      seen[x.label] = (seen[x.label] || 0) + 1;
      if (seen[x.label] > 1) x.label = x.label + ' (' + seen[x.label] + ')';
    }
    return out;
  }, [selRecordSection]);

  const autoRecordWidget = (!v.recordWidgetId && recordWidgets.length === 1) ? recordWidgets[0] : null;
  const effRecordWidgetId = v.recordWidgetId || autoRecordWidget?.id || null;
  const selRecordWidget = recordWidgets.find((x) => x.id === effRecordWidgetId) ?? null;

  // The record widget's own envelope (config.envelope) is the same v2 shape a
  // page widget has, so the view that will render is resolved by the renderer's
  // own chain -- and its typeConfig is where the curated tabs live (T1013).
  const recordJumpView = useMemo(() => {
    const env = selRecordWidget?.w?.config?.envelope;
    return env ? resolveWidgetViews(env, null, false, null, null).currentView : null;
  }, [selRecordWidget]);

  const recordTabOpts = useMemo(() => {
    const tc = recordJumpView?.typeConfig ?? {};
    const raw = Array.isArray(tc.userTabs) ? tc.userTabs : [];
    if (!raw.length || tc.userTabsEnabled === false) return [];
    return withAllTab(raw.filter((t) => t && t.hidden !== true), tc.allTab ?? null)
      .map((t) => ({ value: t.id, label: t.label || t.id }));
  }, [recordJumpView]);

  // Designer-time list, so only the eye toggle applies. The ROLE half of the
  // end-user rule (useVisibleUserFilters, T1012) is deliberately NOT applied here:
  // the designer picks ONE target for every role, and a user who cannot see the
  // named tab quietly keeps their own default (useActiveUserTab decides that,
  // against the list the user actually sees).
  const tabOpts = useMemo(() => {
    const tc = jumpView?.typeConfig ?? {};
    const raw = Array.isArray(tc.userTabs) ? tc.userTabs : [];
    if (!raw.length || tc.userTabsEnabled === false) return [];
    return withAllTab(raw.filter((t) => t && t.hidden !== true), tc.allTab ?? null)
      .map((t) => ({ value: t.id, label: t.label || t.id }));
  }, [jumpView]);

  const cfgLoaded = !!pageCfg && !pageCfg.error;
  const sectionMissing = cfgLoaded && v.sectionId && !selSection;
  const widgetMissing = cfgLoaded && selSection && v.widgetId && !selWidget;
  const viewMissing = cfgLoaded && selWidget && v.viewId && !views.some((x) => x.viewId === v.viewId);
  const tabMissing = cfgLoaded && selWidget && v.tabId && !tabOpts.some((o) => o.value === v.tabId);
  // recLayouts !== null == the layouts landed, so an absent id is a deleted
  // section rather than a list that has not arrived yet.
  const recordSectionMissing = isRecordJump && recLayouts !== null && v.recordSectionId
    && !recordSections.some((o) => o.value === v.recordSectionId);
  const recordWidgetMissing = isRecordJump && selRecordSection && v.recordWidgetId && !selRecordWidget;
  const recordTabMissing = isRecordJump && selRecordWidget && v.recordTabId
    && !recordTabOpts.some((o) => o.value === v.recordTabId);

  // Whatever the chain resolved silently has to be MATERIALISED on every write
  // below it: the payload's readers address the record widget (and the page
  // widget hosting it) by id, so a half-stored chain arrives at nobody.
  const pageChain = { sectionId: effSectionId, pageViewId: selSection?.pageViewId ?? null, widgetId: effWidgetId };

  return (
    <div className="space-y-2">
      <F label="Page">
        <SearchableSelect
          clearable
          value={v.url ?? ''}
          onChange={(url) => onChange({ pageId: url ? urlToPageId(url) : null, url: url || null, sectionId: null, pageViewId: null, widgetId: null, viewId: null, tabId: null, recordSectionId: null })}
          options={pageOpts}
          placeholder={'\u2014 select page \u2014'}
        />
      </F>
      {v.pageId && pageCfg?.error && (
        <MissingNote label="Page config could not be loaded \u2014 the page may have been removed." />
      )}
      {/* A single-candidate link is resolved, not asked about: showing "Section 1"
          and an unnamed container widget on a page that IS one record detail was
          pure noise (the maintainer, 2026-08-13). The row returns the moment there is a
          real choice, and a dead saved id still surfaces its note below. */}
      {cfgLoaded && sections.length > 1 && (
        <F label="Section (optional)">
          <SearchableSelect
            clearable
            value={v.sectionId ?? ''}
            onChange={(id) => {
              const hit = sections.find((s) => s.id === id) ?? null;
              onChange({ sectionId: id || null, pageViewId: hit?.pageViewId ?? null, widgetId: null, viewId: null, tabId: null, recordSectionId: null, recordWidgetId: null, recordTabId: null });
            }}
            options={sections.map((s) => ({ value: s.id, label: s.label }))}
            placeholder="(top of page)"
          />
        </F>
      )}
      {sectionMissing && <MissingNote label="Saved section no longer exists on this page." />}
      {cfgLoaded && selSection && widgets.length > 1 && (
        <F label="Widget (optional)">
          <SearchableSelect
            clearable
            value={v.widgetId ?? ''}
            onChange={(id) => onChange({ sectionId: effSectionId, pageViewId: selSection?.pageViewId ?? null, widgetId: id || null, viewId: null, tabId: null, recordSectionId: null, recordWidgetId: null, recordTabId: null })}
            options={widgets.map((x) => ({ value: x.id, label: x.label }))}
            placeholder="(none)"
          />
        </F>
      )}
      {widgetMissing && <MissingNote label="Saved widget no longer exists in this section." />}
      {cfgLoaded && selWidget && views.length > 1 && (
        <F label="Widget view (optional)">
          <SearchableSelect
            clearable
            value={v.viewId ?? ''}
            onChange={(id) => onChange({ ...pageChain, viewId: id || null, tabId: null, recordSectionId: null, recordWidgetId: null, recordTabId: null })}
            options={views.map((x) => ({ value: x.viewId, label: x.label || x.type || x.viewId }))}
            placeholder="(default view)"
          />
          {viewMissing && <div className="mt-1"><MissingNote label="Saved view no longer exists on this widget." /></div>}
        </F>
      )}
      {cfgLoaded && selWidget && tabOpts.length > 1 && (
        <F label="Filter tab (optional)">
          <SearchableSelect
            clearable
            value={v.tabId ?? ''}
            onChange={(id) => onChange({ ...pageChain, tabId: id || null })}
            options={tabOpts}
            placeholder="(user's own tab)"
          />
          {tabMissing && <div className="mt-1"><MissingNote label="Saved tab no longer exists on this view." /></div>}
        </F>
      )}
      {cfgLoaded && selWidget && tabMissing && tabOpts.length <= 1 && (
        <MissingNote label="Saved tab no longer exists on this view." />
      )}
      {/* T1020: the record layout's own sections. Named separately from the page
          "Section" row for the same reason view and filter tab are (T1013): two
          different things that look alike must never share one label. */}
      {isRecordJump && recordSections.length > 0 && (
        <F label="Section in record (optional)">
          <SearchableSelect
            clearable
            value={v.recordSectionId ?? ''}
            onChange={(id) => onChange({ ...pageChain, recordSectionId: id || null, recordWidgetId: null, recordTabId: null })}
            options={recordSections.map((s) => ({ value: s.value, label: s.label }))}
            placeholder={'(top of record)'}
          />
        </F>
      )}
      {recordSectionMissing && <MissingNote label="Saved record section no longer exists in this layout." />}
      {isRecordJump && selRecordSection && recordWidgets.length > 1 && (
        <F label="Widget in record (optional)">
          <SearchableSelect
            clearable
            value={v.recordWidgetId ?? ''}
            onChange={(id) => onChange({ ...pageChain, recordSectionId: v.recordSectionId ?? null, recordWidgetId: id || null, recordTabId: null })}
            options={recordWidgets.map((x) => ({ value: x.id, label: x.label }))}
            placeholder="(none)"
          />
        </F>
      )}
      {recordWidgetMissing && <MissingNote label="Saved record widget no longer exists in this section." />}
      {isRecordJump && selRecordWidget && recordTabOpts.length > 1 && (
        <F label="Filter tab in record (optional)">
          <SearchableSelect
            clearable
            value={v.recordTabId ?? ''}
            onChange={(id) => onChange({ ...pageChain, recordSectionId: v.recordSectionId ?? null, recordWidgetId: effRecordWidgetId, recordTabId: id || null })}
            options={recordTabOpts}
            placeholder="(user's own tab)"
          />
        </F>
      )}
      {recordTabMissing && <MissingNote label="Saved record tab no longer exists on this widget." />}
    </div>
  );
}

// T2196 #3: inside a card designer the target can be a section of THIS card; the card half
// lives in CardJumpPicker and this wrapper only chooses between the two (the page picker
// above is unchanged, and stays under its function-size cap).
export default function JumpTarget({ value, onChange }) {
  const cardSections = useContext(CardSectionsContext);
  const hasCard = Array.isArray(cardSections) && cardSections.length > 0;
  if (!hasCard) return <StatJumpTarget value={value} onChange={onChange} />;
  if (value?.cardSectionId != null) return <CardJumpPicker value={value} onChange={onChange} cardSections={cardSections} />;
  return (
    <div className="space-y-2">
      <Seg value="page" onChange={(m) => m === 'card' && onChange({ ...CLEAR_JUMP_PAGE, cardSectionId: '' })} options={JUMP_MODE_OPTS} />
      <StatJumpTarget value={value} onChange={onChange} />
    </div>
  );
}
