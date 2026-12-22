// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ViewRouter.jsx
// Router for multi-view ('data') widgets. Resolves the active view via
// useWidgetViews and delegates rendering to the per-type renderer from
// VIEW_RENDERERS. See DESIGN_multi_view.md SS2.
//
// Envelope-authoritative (slice 3b): EVERY view -- including the default -- is
// reconstructed from shared + view by viewToFlat. The legacy flat config is no
// longer preferred; WCP writes only the v2 envelope. (Guardrail: a diff proved
// viewToFlat(shared, views[0]) reproduces every live flat config with zero
// render-affecting drift.) A widget with no envelope yet (a freshly-added
// picker widget is flat 'table' until the page config is saved + re-read and
// the normalizer envelopes it) falls back to rendering the flat config as a
// single table view.
//
// editViewId (slice 3b): in edit mode the WCP view picker sets editViewId via
// usePageEditor; useWidgetViews gives it priority so the canvas shows exactly
// the view being edited.

import { Suspense, useMemo } from 'react';
import { AlertTriangle } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import useWidgetViews from '../hooks/useWidgetViews';
import useConfigIntegrity from '../hooks/useConfigIntegrity';
import { VIEW_RENDERERS } from './viewRenderers';
import { useAuth } from '../context/AuthContext';
import { canDesign } from '../utils/roles';   // T1468: the fallback notice is for whoever can fix it
import { applyOpRoleGates } from '../utils/roles';
// T1751: applyOpRoleGates MOVED to utils/roles -- it is a role predicate, not a
// router concern, and InterfaceCanvas is now its second caller (a registry
// widget never passes through this router). Re-exported so `ViewRouter.
// applyOpRoleGates`, the name a dozen comments and the server mirror use, keeps
// pointing at something real instead of quietly becoming a wrong reference.
export { applyOpRoleGates };
import { useDbHealth } from '../context/DbHealthContext';   // T1416: a beta VIEW TYPE renders only on the beta channel, like a beta widget (T1411)
import BetaWidgetNotice from '../components/BetaWidgetNotice';
import { isBetaViewType, viewTypeLabel } from './viewTypes';   // both read viewTypes at CALL time -- an eager read here sits in the T791 import cycle

// Rebuild the flat config a renderer expects from the v2 envelope. Only keys
// the normalizer hoisted are restored; empty developerFilter / sort / group are
// omitted so the result matches a legacy flat config that never had them.
export function viewToFlat(shared = {}, view = {}) {
  const flat = { ...(view.typeConfig || {}) };
  if (shared.tableId != null) flat.tableId = shared.tableId;
  const df = shared.developerFilter;
  if (df && Array.isArray(df.conditions) && df.conditions.length > 0) flat.filters = df;
  if (Array.isArray(view.sort) && view.sort.length > 0) flat.setupSort = view.sort;
  if (Array.isArray(view.group) && view.group.length > 0) flat.grouping = view.group;
  const perm = shared.permissions || {};
  if ('ownerOnly' in perm) flat.ownerOnly = perm.ownerOnly;
  if ('visibleTo' in perm) flat.visibleTo = perm.visibleTo;
  return flat;
}

// T68 S4: a view-type config stores field references as the RAW Baserow field id
// (String(f.id)); the integrity resolver keys on the canonical 'field_XXXX'
// token, so normalize here. Empty -> null (an unset / auto field is not a ref).
const _fieldTok = (v) => {
  if (v == null || v === '') return null;
  const s = String(v);
  return s.startsWith('field_') ? s : 'field_' + s;
};
// Chart aggregations that need a numeric value field (count / distinct do not).
// T1443: which typeConfig keys of each view type POINT AT A FIELD, so the
// deleted-field warning (T68) can cover them. This used to be an if/else chain
// per type, and five view types added after it -- timeline, tree, scheduler,
// matrix, route -- were simply never given a branch: the designer got an empty
// view and no hint that a deleted column was the cause. A chain grows by being
// remembered; a table grows by being a LINE, and check_view_integrity_refs.cjs
// fails when a view type has neither an entry nor a written exception.
//
// refId == role on purpose: these are one-per-view-type slots, unlike the chart,
// whose measures share the 'aggregate' role across two slots (y / y2) and so
// keep their own branch below.
const VIEW_FIELD_REFS = {
  kanban:    [['stackFieldId', 'kanban_stack'], ['swimlaneFieldId', 'kanban_swimlane']],
  calendar:  [['dateFieldId', 'calendar_date'], ['colorByFieldId', 'calendar_color'], ['titleFieldId', 'calendar_title']],
  // The roles below are named after what the widget ITSELF demands in its
  // setupIssue line, which is where the type rules come from -- not invented here.
  tree:      [['parentFieldId', 'tree_parent']],
  scheduler: [['resourceFieldId', 'scheduler_resource'], ['startFieldId', 'scheduler_start'], ['endFieldId', 'scheduler_end']],
  matrix:    [['rowFieldId', 'matrix_row'], ['colFieldId', 'matrix_col']],
  timeline:  [['startFieldId', 'timeline_start'], ['endFieldId', 'timeline_end']],
  route:     [['locationFieldId', 'route_location']],
  // T2169 S2: the chart is a linked view type again. Its keys are NESTED (x.fieldId),
  // so a dotted key is read as a path; the roles have no type rule in
  // config_integrity, so they get the existence check (C1) and nothing invented.
  chart:     [['x.fieldId', 'chart_x'], ['group.fieldId', 'chart_group'], ['y.fieldId', 'chart_y']],
  prodtree:  [['parentFieldId', 'prodtree_parent'], ['typeFieldId', 'prodtree_type'], ['labelFieldId', 'prodtree_label'],   // T2243
    ['label2FieldId', 'prodtree_label2'], ['labelFallbackFieldId', 'prodtree_label_fallback'], ['thumbFieldId', 'prodtree_thumb'],
    ['projectFieldId', 'prodtree_project'], ['labelLeadFieldId', 'prodtree_label_lead']],   // T2250: the work list's project grouping; round 2: the field in front of the name
};

// T68: friendly name of the config control a stale ref lives in (derived from
// the ref's source tag, e.g. 'kanban:My board' -> 'Stack by') so the attention
// tooltip can point the designer at the exact setting that needs fixing.
const _SRC_LABEL = { sort: 'Sort', group: 'Group', filter: 'Filter', kanban: 'Stack by', calendar: 'Calendar', chart: 'Chart', stat: 'Summary', aggregate: 'Summary' };
const _srcOf = (s) => _SRC_LABEL[String(s || '').split(':')[0]] || 'Config';

export default function ViewRouter({ config, widget, widgetId, isDev = false, editViewId = null, ...rendererProps }) {
  const { currentView, canSwitch, switchView, availableViews } = useWidgetViews(widget, widgetId, isDev, editViewId);
  const { t } = useTranslation('common');
  // T244: viewer identity for the per-operation role gates below. In design
  // mode (isDev) the gate is skipped so the designer keeps every affordance
  // they are configuring (parity with how visibleTo-gated widgets stay visible
  // in the designer); View-As previews the gated state because rolesOf() is
  // View-As-adjusted and edit mode excludes previewing.
  const { user } = useAuth();
  const _chan = (useDbHealth() ?? {}).channel;   // T1434: null until /api/health answers
  const onBetaChannel = _chan === 'beta';   // T1416

  // T68: designer-only config referential-integrity marker. Validate this
  // widget's filter condition trees (developer filter + any per-view user tabs)
  // against the live schema/domain; a non-empty result shows a subtle amber pill.
  // Hook runs unconditionally (before the early returns) and no-ops off-designer.
  const shared = widget?.shared || {};
  const integrityTrees = useMemo(() => {
    const out = [];
    const df = shared.developerFilter;
    if (df && Array.isArray(df.conditions) && df.conditions.length) out.push({ source: 'developer', tree: df });
    const views = Array.isArray(widget?.views) ? widget.views : [];
    views.forEach((v) => {
      const tabs = v?.typeConfig?.userTabs;
      if (Array.isArray(tabs)) tabs.forEach((tab) => {
        if (tab?.filters?.conditions?.length) out.push({ source: 'tab:' + (tab.label || tab.id || ''), tree: tab.filters });
      });
    });
    return out;
  }, [widget]); // eslint-disable-line react-hooks/exhaustive-deps
  // T68 S3: also validate each view's sort ({id,desc}) and group-by
  // ({fieldId,fieldName,...}) field references. Only field_XXXX tokens are sent;
  // synthetic sort columns ('nr') are skipped. Group rows carry fieldName, sort
  // rows carry an optional stamped _fieldLabel -> last-known label for the pill.
  const integrityRefs = useMemo(() => {
    const out = [];
    const views = Array.isArray(widget?.views) ? widget.views : [];
    views.forEach((v) => {
      const vl = v?.name || v?.viewId || '';
      (Array.isArray(v?.sort) ? v.sort : []).forEach((s) => {
        if (s && typeof s.id === 'string' && s.id.startsWith('field_')) {
          out.push({ source: 'sort:' + vl, refId: s.id, field: s.id, role: 'sort', lastKnownLabel: s._fieldLabel || null });
        }
      });
      (Array.isArray(v?.group) ? v.group : []).forEach((g) => {
        if (g && typeof g.fieldId === 'string' && g.fieldId.startsWith('field_')) {
          out.push({ source: 'group:' + vl, refId: g.fieldId, field: g.fieldId, role: 'group', lastKnownLabel: g.fieldName || null });
        }
      });
      // T68 S4: view-type-specific field references. Each goes through the SAME
      // resolver (validate_field_refs) with a role carrying its type rule, so
      // the canvas pill lights up for a dead kanban stackBy / calendar date
      // exactly as it does for filters and sort/group. The config
      // stores raw field ids -> _fieldTok normalizes to 'field_XXXX'. No label
      // is stamped on these yet, so C1 (deleted) shows the token; C2 (wrong
      // type) gets the live field name from the resolver.
      const tc = v?.typeConfig || {};
      const spec = VIEW_FIELD_REFS[v?.type];
      if (spec) {
        spec.forEach(([key, role]) => {
          const t = _fieldTok(key.split('.').reduce((o, k) => (o == null ? o : o[k]), tc));
          if (t) out.push({ source: v.type + ':' + vl, refId: role, field: t, role, lastKnownLabel: null });
        });
      }
    });
    return out;
  }, [widget]);
  const { issues: integrityIssues } = useConfigIntegrity({ tableId: shared.tableId, trees: integrityTrees, refs: integrityRefs, enabled: isDev });
  const attentionPill = (isDev && integrityIssues.length > 0) ? (
    <div
      className="absolute top-1.5 right-1.5 z-20 flex items-center justify-center w-5 h-5 rounded-full bg-amber-100 border border-amber-300 text-amber-700 shadow-sm cursor-help"
      title={"Configuration needs attention — open this view's settings to fix:\n" + integrityIssues.map((i) => "• " + _srcOf(i.source) + " · " + (i.lastKnownLabel || i.field) + ": " + i.detail).join("\n")}
    >
      <AlertTriangle size={12} className="shrink-0" />
    </div>
  ) : null;

  const TableRenderer = VIEW_RENDERERS.table;

  // No v2 envelope yet -> render the legacy flat config as a single table view.
  if (!currentView) {
    if (!TableRenderer) return null;
    return (
      <div className="relative h-full">
        {attentionPill}
        <TableRenderer config={isDev ? (config || {}) : applyOpRoleGates(config || {}, user)} actionWidgetId={widgetId} viewScopeId={null} {...rendererProps} />
      </div>
    );
  }

  // T1416 (the maintainer: a beta view type is blocked off the beta channel, selection included). Three
  // surfaces, one question (isBetaViewType): the picker (T1411) refuses to ADD it, the switcher
  // below never OFFERS it, and the active view FALLS BACK to the first non-beta view -- computed
  // here, never written, so the designer's beta choice survives on the beta channel. The notice
  // is for the one case with nothing to fall back to; a data widget is type 'table', so the
  // widget gate in InterfaceCanvas never sees the beta view inside it.
  // T1434: with the channel still unknown, a beta CURRENT view has no honest
  // answer -- falling back would mount another view and then swap it out the
  // moment health lands. Hold just this case; a non-beta current view renders
  // straight away, and the switcher gaining a beta entry a moment later is
  // cosmetic where a double mount is not.
  if (_chan == null && isBetaViewType(currentView.type)) return <div aria-hidden="true" />;
  const visibleViews = onBetaChannel ? availableViews : (availableViews || []).filter((v) => !isBetaViewType(v?.type));
  const activeView = (!onBetaChannel && isBetaViewType(currentView.type)) ? (visibleViews[0] ?? null) : currentView;
  if (!activeView) {
    return <BetaWidgetNotice widgetId={widgetId} label={viewTypeLabel(currentView.type) + ' view'} />;
  }
  const Renderer = VIEW_RENDERERS[activeView.type] || null;
  if (!Renderer) {
    return (
      <div className='flex items-center justify-center h-full bg-surface-2 rounded-xl text-xs text-fg-faint'>
        View type not available{activeView.type ? ': ' + activeView.type : ''}
      </div>
    );
  }

  // Envelope authoritative: reconstruct the active view's flat config.
  // T244: then run the per-operation role gates over it (skipped in design
  // mode -- see applyOpRoleGates / the useAuth comment above).
  const flat = viewToFlat(widget?.shared, activeView);
  const gatedFlat = isDev ? flat : applyOpRoleGates(flat, user);

  // Thread switch context to the renderer; the renderer places the switcher in
  // its own toolbar (slice 3c). No router-level overlay anymore.
  const viewNav = { currentView: activeView, availableViews: visibleViews, switchView, canSwitch: canSwitch && visibleViews.length > 1 };   // T1416: beta views are not offered off-beta
  // Ten renderers are lazy (master_detail, pivot, tree, scheduler, matrix, route, and since
  // T2157 calendar, kanban, gallery, timeline), so the
  // render site needs a Suspense boundary. NOT Chart: it stopped being a view type in
  // T80 S2 and is a standalone widget -- the old wording sent a reader to viewRenderers
  // looking for a key that is not there (T1442).
  // T1468: the designer looking at Live sees a table where they set Scheduler as
  // the default view, and nothing says why -- the fallback above is computed and
  // never written, which is right for the config and silent for the person. One
  // line, only for someone who can act on it.
  //
  // Bound to the fallback HAVING HAPPENED, not to `!onBetaChannel`: that reads
  // true while the channel is still unknown as well (null !== 'beta'), and in
  // that state T1434 deliberately says nothing. Today the hold above returns
  // first, so the distinction is invisible -- which is exactly why the condition
  // has to carry it, rather than depending on the order of two blocks.
  const betaFellBack = activeView !== currentView && isBetaViewType(currentView.type) && canDesign(user);
  return (
    <div className="relative h-full">
      {attentionPill}
      {betaFellBack && (
        <div className="absolute top-0 left-0 right-0 z-10 px-2 py-1 text-2xs text-fg-faint bg-surface-2/90 border-b border-line truncate" data-beta-fallback="1">
          Showing {viewTypeLabel(activeView.type)}: the {viewTypeLabel(currentView.type)} view is still being tested and is not available here.
        </div>
      )}
      <Suspense
        fallback={
          <div className='flex items-center justify-center h-full bg-surface-2 rounded-xl text-xs text-fg-faint'>
            {t('viewState.loadingView')}
          </div>
        }
      >
        {/* T1255: actionWidgetId + viewScopeId together name ONE representation.
            The renderers key their per-user session state (sort / grouping / row
            height) on that pair, so two widgets over the same table -- and two
            views of the same widget, each with its own Grouping tab -- stop
            sharing one localStorage entry. */}
        <Renderer config={gatedFlat} viewNav={viewNav} actionWidgetId={widgetId} viewScopeId={activeView.viewId ?? null} {...rendererProps} />
      </Suspense>
    </div>
  );
}
