// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/LinkedDisplayBar.jsx
// AUD-13 split: extracted 1:1 from RecordLayoutDesigner.jsx -- the view list of
// the linked record-widget config.
//
// T1080: this file no longer RENDERS a list. It is an ADAPTER around the shared
// ViewTabsBar, which is now the one view manager in both panels (the maintainer's call,
// 2026-08-18: Views is a normal rail tab, one row per view, and the only
// selector). The copy that used to live here was a strictly weaker parallel
// implementation -- no drag-reorder, no duplicate, no per-view role visibility --
// and keeping two of them is exactly what made the record designer feel unlike
// the page panel. What stays here is what ViewTabsBar cannot know:
//
//   * the "List" BASE ROW (T753). List is not a view: it is the widget being a
//     plain `field`. No menu, no eye, nothing to rename or delete. Passed down
//     as ViewTabsBar's `baseRow` slot.
//   * the field <-> linked CONVERSION (T750). Picking a view on a `field`
//     widget changes its TYPE; picking List converts back. Passed down as
//     `onSelectView` / `onAfterAdd`.
//   * envelope SHAPE. The page panel keeps views on the widget; a record widget
//     keeps them in config.envelope. The `patchWidget` below translates.
//   * "Users can switch" with the record semantics (see the toggle note at the
//     bottom -- the two panels genuinely disagree on the missing-key default).
//
// T1080 also removed the delete-the-last-view path that used to convert the
// widget back to `field`: a type change hiding inside a delete button. The last
// view is now undeletable (ViewTabsBar guards it) and the List row is the
// labelled way back.
//
// T750: this is the ONE view picker for a link field in a record layout. The old
// "Show as:" chip row is gone -- it could only flip the widget TYPE, while this
// owns the view list, default view, rename/hide/delete. One meaning of "List":
// the `field` widget. The legacy displayMode='list' path stays readable
// (LinkedViewWidget still renders it) but is no longer produced here.
import { useCallback } from 'react';
import { List } from 'lucide-react';
import { Toggle } from '../widgetConfig/PanelPrimitives';
import ViewTabsBar from '../widgetConfig/ViewTabsBar';
import { VIEW_TYPES, LINKED_EXTRA_VIEW_TYPES } from '../../widgets/viewTypes';
import { LINKED_VIEW_NAV } from '../widgetConfig/LinkedWidgetConfig';

// Where to land after picking/adding a view. Blindly jumping to 'columns' (the
// old behaviour) left the nav rail highlighting a section the view type does not
// have -- Cards/Calendar/Kanban have no Columns, so LinkedWidgetConfig silently
// fell back to Display while the rail showed a greyed-out 'columns'.
const _START_PREF = ['columns', 'view_display', 'display'];
const startSectionFor = (type) => {
  const nav = LINKED_VIEW_NAV[type] ?? ['display'];
  return _START_PREF.find((s) => nav.includes(s)) ?? nav[0] ?? 'display';
};

// T678 bugfix: every write goes through the designer's header-aware
// updateWidget(id, fn). The raw setWidgets used before always wrote the SECTION
// map, so for a HEADER widget it spread-cloned an undefined entry into an orphan
// duplicate (or threw on a fresh one) -- the inspector then edited that ghost
// while the header rendered the real headerWidgets entry.
// `relatedTableId` (the link target) stamps shared.tableId on a freshly seeded
// envelope; the old hard null made LinkedWidgetConfig reject the envelope and
// silently reseed, wiping the just-added view on the first per-view edit.
function LinkedDisplayBar({ setupWidget, setupId, linkedEditViewId, setLinkedEditViewId, snapshot, updateWidget, setTouched, setSetupSection, relatedTableId = null }) {
  const config = setupWidget?.config ?? {};
  const env = config.envelope ?? null;
  const views = env?.views ?? [];
  const viewAccess = env?.viewAccess ?? {};
  const allowUserSwitch = viewAccess.allowUserSwitch === true;
  // T750: a `field` widget IS the List mode -- this renders for both widget
  // types, so List active = "the widget is currently a plain field". A field
  // widget can still carry an envelope (converting to List keeps the config),
  // so its views stay listed and one click brings them back.
  const isFieldMode = setupWidget?.type === 'field';
  const isListActive = isFieldMode || config.displayMode === 'list' || (!config.displayMode && views.length === 0);
  const activeViewId = !isListActive ? (config.displayMode ?? viewAccess.defaultViewId ?? views[0]?.viewId) : null;

  // T792/T962 discipline: the type palette folds in at RENDER time, never at
  // module level -- this file sits in the viewTypes import cycle and a top-level
  // spread can read the binding inside its TDZ (the T791 white screen).
  const pagePalette = VIEW_TYPES.filter((v) => v.type !== 'record_detail').map((v) => v.type);

  // Shape adapter: ViewTabsBar thinks in { views, viewAccess } on a widget; a
  // record widget keeps both inside config.envelope. Seeding lives here too, so
  // adding the first view to a widget with no envelope yet produces a complete
  // one instead of a fragment LinkedWidgetConfig would reject and reseed.
  const patchWidget = useCallback((fn) => {
    snapshot();
    updateWidget(setupId, (w) => {
      const cur = w?.config?.envelope ?? null;
      const shaped = fn({ views: cur?.views ?? [], viewAccess: cur?.viewAccess ?? {} });
      const base = cur ?? {
        _v: 2, type: 'data',
        shared: { databaseId: 'baserow', tableId: relatedTableId ?? null, developerFilter: { logicalOperator: 'and', conditions: [] }, permissions: {} },
      };
      const nv = shaped.views ?? [];
      // A delete can strip the view this widget is currently showing; repoint
      // displayMode at a live one rather than leaving a dangling id.
      const dm = w?.config?.displayMode;
      const nextMode = (dm && dm !== 'list' && !nv.some((v) => v.viewId === dm)) ? (nv[0]?.viewId ?? dm) : dm;
      return {
        ...(w ?? {}),
        config: { ...(w?.config ?? {}), displayMode: nextMode, envelope: { ...base, views: nv, viewAccess: shaped.viewAccess ?? {} } },
      };
    });
    setTouched(true);
  }, [setupId, snapshot, updateWidget, setTouched, relatedTableId]);

  const patchVA = (partial) => patchWidget((w) => ({ ...w, viewAccess: { ...(w.viewAccess ?? {}), ...partial } }));

  // Picking a view is also the conversion half of the retired "Show as" chips --
  // a no-op when the widget already is linked.
  const selectView = (viewId) => {
    snapshot('discrete', 'Change display');
    updateWidget(setupId, (w) => {
      const cur = w?.config?.envelope ?? null;
      const newEnv = cur ? { ...cur, viewAccess: { ...(cur.viewAccess ?? {}), defaultViewId: viewId } } : null;
      return { ...(w ?? {}), type: 'linked', config: { ...(w?.config ?? {}), displayMode: viewId, envelope: newEnv } };
    });
    setTouched(true);
    setLinkedEditViewId(viewId);
    setSetupSection(startSectionFor(views.find((v) => v.viewId === viewId)?.type));
  };

  const selectList = () => {
    if (isFieldMode) return;                       // already the List mode
    snapshot('discrete', 'Change display');
    // T750: List = the `field` widget (what "Show as: List" used to do). The
    // config rides along untouched, envelope included, so switching back to a
    // view later restores every per-view setting.
    updateWidget(setupId, (w) => ({ ...(w ?? {}), type: 'field', config: { ...(w?.config ?? {}), displayMode: undefined } }));
    setTouched(true);
    setLinkedEditViewId(null);
    setSetupSection('display');
  };

  // ViewTabsBar has already appended the view and set the edit id; this stamps
  // the widget-level keys it knows nothing about. defaultViewType is the seed
  // hint LinkedWidgetConfig/WidgetInspector read when an envelope is somehow
  // absent -- kept in sync exactly as "Show as" used to set it, so the fallback
  // path never disagrees with the envelope.
  const afterAdd = (viewId, type) => {
    updateWidget(setupId, (w) => {
      const cur = w?.config?.envelope ?? null;
      const newEnv = cur ? { ...cur, viewAccess: { ...(cur.viewAccess ?? {}), defaultViewId: cur.viewAccess?.defaultViewId ?? viewId } } : null;
      return { ...(w ?? {}), type: 'linked', config: { ...(w?.config ?? {}), defaultViewType: type, displayMode: viewId, envelope: newEnv } };
    });
    setTouched(true);
    setSetupSection(startSectionFor(type));
  };

  // T753: List is the BASE mode, not a view -- no menu and no eye, because there
  // is nothing to rename, hide or delete. Labelled and separated so it stops
  // reading as a view whose controls went missing.
  const baseRow = (
    <>
      <button type="button" onClick={selectList}
        title="Base mode — the plain field control (inline chips). Always available; cannot be deleted."
        className={'w-full flex items-center gap-1.5 px-2 py-1.5 rounded-lg border text-2xs font-medium transition-colors text-left '
          + (isListActive ? 'border-accent bg-accent-bg text-accent-strong' : 'border-line text-fg-2 hover:border-accent/60 hover:bg-accent-bg')}>
        <List size={12} className="shrink-0" />
        <span className="flex-1">List</span>
        <span className="shrink-0 text-2xs uppercase tracking-wide text-fg-faint font-normal">base</span>
      </button>
      {views.length > 0 && <div className="h-px bg-line mx-1 my-0.5" />}
    </>
  );

  return (
    <div className="space-y-1.5">
      <ViewTabsBar
        widget={{ views, viewAccess }}
        editViewId={activeViewId ?? linkedEditViewId}
        setEditViewId={setLinkedEditViewId}
        patchWidget={patchWidget}
        vertical
        allowedTypes={pagePalette}
        extraTypes={LINKED_EXTRA_VIEW_TYPES}
        baseRow={baseRow}
        onSelectView={selectView}
        onAfterAdd={afterAdd}
      />
      {/* NOT ViewTabsBar's showSwitchToggle: the two panels disagree on the
          missing-key default. The page reads allowUserSwitch !== false (absent =
          allowed, mirroring useWidgetViews), a record widget reads === true
          (absent = not allowed). Rendering the page toggle here would show ON
          for every envelope that never set the key and lie about the running
          state, so the record semantics keep their own control. */}
      {views.length > 1 && (
        <label className="flex items-center justify-between py-1.5 border-t border-line mt-0.5 cursor-pointer select-none">
          <span className="text-2xs text-fg-muted">Users can switch</span>
          <Toggle checked={allowUserSwitch} onChange={(val) => patchVA({ allowUserSwitch: val })} />
        </label>
      )}
    </div>
  );
}

export default LinkedDisplayBar;
