// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ViewTabsBar.jsx
// [E9] S2 -- horizontal view-type tab bar for multi-view ('data') widgets.
// Replaces the left-nav 'Views' list as the primary view selector/manager.
// Envelope-authoritative: every mutation goes through the single patchWidget
// primitive (atomic envelope writes), mirroring ViewsManager.
//
// Per tab: type icon + name (inline rename on dbl-click / menu), eye (hidden ->
// not shown to end users), drag-reorder (dnd-kit, horizontal), and a menu (set
// default / duplicate / role-visibility / delete). '+ Add view' offers the full
// PLANNED_VIEW_TYPES palette -- built selectable, unbuilt greyed/disabled.
//
// Props: { widget, editViewId, setEditViewId, patchWidget }. Wired into
// WidgetConfigPanel in S3; side-effect-free until then.

import { useState, useRef, useEffect } from 'react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, arrayMove, horizontalListSortingStrategy, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Plus, MoreHorizontal, Eye, EyeOff, Star, Copy, GripVertical, Trash2 } from 'lucide-react';
import useEscapeKey from '../../hooks/useEscapeKey';
import SmartPortal from '../SmartPortal';
import ConfirmDelete from '../ConfirmDelete';
import { MenuSurface, MenuItem, MenuSeparator } from '../MenuPrimitives';   // T1493: T963 says a menu is composed, not rewritten   // T1080 S0: used by TabMenu since T1051 S2, never imported -- opening the view menu threw
import { Toggle } from './PanelPrimitives';
import { VIEW_TYPES, LINKED_EXTRA_VIEW_TYPES } from '../../widgets/viewTypes';
import { useDbHealth } from '../../context/DbHealthContext';   // T1416: a beta view type cannot be ADDED off the beta channel either
import { isBetaViewType } from '../../widgets/viewTypes';   // T1441: read-only -- the flag is declared there
import BetaMark, { BETA_HINT } from '../BetaMark';   // T1441: the picker's mark and its sentence, shared rather than copied
import { DEFAULT_TABLE_TYPECONFIG } from '../../constants';

const genViewId = () => 'v_' + Math.random().toString(16).slice(2, 10);
// T792: VIEW_TYPES sits in the same import cycle as this file, so folding it
// into a map WHILE THIS MODULE INITIALISES can read the binding inside its TDZ
// -- the T791 white screen, one level up (T791 fixed viewTypes.js itself; this
// consumer still read it eagerly). Built on first use instead: by then both
// modules have finished evaluating. Do NOT flatten this back to a module-level
// `Object.fromEntries(VIEW_TYPES.map(...))`.
// T962: the linked-only extras fold in too -- lookup-only (icon/label for a
// tab whose view HAS that type), so page envelopes are unaffected; the ADD
// palette gates the extras behind the explicit `extraTypes` prop below.
let _typeMeta = null;
function typeMeta() {
  if (!_typeMeta) _typeMeta = Object.fromEntries([...VIEW_TYPES, ...LINKED_EXTRA_VIEW_TYPES].map((v) => [v.type, v]));
  return _typeMeta;
}

function TypeIcon({ type, size = 13 }) {
  const I = typeMeta()[type]?.Icon;
  return I ? <I size={size} /> : null;
}

function AddViewMenu({ onAdd, types = VIEW_TYPES }) {
  const [open, setOpen] = useState(false);
  const onBeta = (useDbHealth() ?? {}).channel === 'beta';   // T1416
  const offered = onBeta ? types : types.filter((v) => !v.beta);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  return (
    <div className="shrink-0">
      <button ref={btnRef} type="button" onClick={() => setOpen((o) => !o)} title="Add view"
        className="flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium text-accent hover:bg-accent-bg">
        <Plus size={14} /> Add view
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div className="w-44 bg-popover border border-line rounded-xl shadow-menu overflow-hidden py-1">
            {offered.map((v) => (
              <button key={v.type} type="button" disabled={!v.built}
                onClick={() => { if (v.built) { onAdd(v.type); setOpen(false); } }}
                className={'w-full text-left px-3 py-1.5 text-xs flex items-center gap-2 ' + (v.built ? 'text-fg-2 hover:bg-canvas' : 'text-fg-faint opacity-50 cursor-not-allowed')}>
                <v.Icon size={14} /> <span className="flex-1">{v.label}</span>
                {!v.built && <span className="text-2xs uppercase tracking-wide text-fg-faint border border-line rounded-lg px-1">soon</span>}
              </button>
            ))}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}

// T1439 (decyzja opiekuna projektu 2026-09-06): the "Visible to roles" control is GONE from
// this menu, and this note is here so nobody puts it back by reflex.
//
// It wrote `view.visibleTo` / `view.ownerOnly` on a WIDGET's view -- keys no
// reader consults: resolveWidgetViews filters on `hidden` and on a renderer
// existing, ViewRouter reads perms only for operations, and canSeeView is called
// for PAGE views alone. The server agreed: _governing_view_perms walks page
// views. So the picker looked like a role gate and gated nothing, and View-As
// would happily show a view the designer believed hidden -- the T861/KL-066 class.
//
// Removed rather than made real, on the evidence: a scan of every tenant (draft
// and live) found ZERO widget views carrying those keys, so nothing is lost, and
// making it real would have meant a new permission surface in /data and in the
// PDF path for a feature with no users. Widget-level Visibility stays and is
// enforced (roleVisibleWidgets reads shared.permissions), which is where this
// question belongs. If per-view role gating is ever wanted, it comes back WITH
// the server half -- half a gate is what misled people here in the first place.
function TabMenu({ view, isDefault, canDelete = true, onSetDefault, onDuplicate, onDelete, onRename }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const closeAll = () => { setOpen(false); };
  useEscapeKey(closeAll, open);
  return (
    <div className="shrink-0">
      <button ref={btnRef} type="button" onClick={() => setOpen((o) => !o)} title="View options"
        className="flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2">
        <MoreHorizontal size={14} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-end" onClose={closeAll}>
          {/* T1493: the same three rows, composed rather than rewritten. Icons go
              from 12 to 14 -- the T956 size for an in-row action -- and every row
              gains `edablo-menu-item`, which is what puts it under the 40px touch
              rule. `iconNode` rather than `icon` for the star, because its fill
              is conditional and the primitive renders a plain icon. */}
          <MenuSurface className="w-48">
            <MenuItem onClick={() => { onRename(); setOpen(false); }}>Rename</MenuItem>
            <MenuItem onClick={() => { onSetDefault(); setOpen(false); }}
              iconNode={<Star size={14} className={'flex-shrink-0 ' + (isDefault ? 'text-accent fill-accent' : '')} />}>
              {isDefault ? 'Default view' : 'Set as default'}
            </MenuItem>
            <MenuItem icon={Copy} onClick={() => { onDuplicate(); setOpen(false); }}>Duplicate</MenuItem>
            {/* T1080 (the maintainer 2026-08-18): the LAST view cannot be deleted. A
                multi-view widget with an empty view list has nothing to render,
                and in the record designer the old fallback silently converted
                the widget back to a plain field -- a type change hiding inside a
                delete. The way back to a plain field is the List base row, which
                says what it does. Disabled row rather than a hidden one, so the
                menu keeps the same shape and explains itself. */}
            {/* the hairline and the spacing above Delete were an inline style on
                BOTH arms; MenuSeparator is the same rule drawn once. */}
            <MenuSeparator />
            {canDelete ? (
              <ConfirmDelete
                label="Delete view"
                size={14}
                onConfirm={() => { onDelete(); closeAll(); }}
                /* only the class the touch rule keys on: ConfirmDelete draws its
                   own row layout in inline style, which would win over padding
                   classes anyway -- adding them would be decoration that reads
                   like it is doing something. */
                className="edablo-menu-item"
              />
            ) : (
              <MenuItem icon={Trash2} disabled
                title="A widget needs at least one view. Use the List base mode to go back to a plain field.">
                Delete view
              </MenuItem>
            )}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}

// T1441: `betaNote` is the sentence for a beta tab, computed by the PARENT (it
// is the one that knows the other views) and passed down, so this component does
// not grow a second opinion about channels or fallbacks. Null = not a beta type,
// or beta and on the beta channel, where the tab does render what it says.
function Tab({ view, active, isDefault, renaming, onSelect, onToggleHidden, onCommitName, onStartRename, menu, vertical = false, betaNote = null }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: view.viewId });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.5 : 1 };
  const [draft, setDraft] = useState(view.name || '');
  const inputRef = useRef(null);
  useEffect(() => { setDraft(view.name || ''); }, [view.name, renaming]);
  useEffect(() => { if (renaming) inputRef.current?.focus(); }, [renaming]);
  return (
    // [T785] The active/inactive gap used to be one faint tint wide: an inactive
    // tab sat on bg-surface, which in light themes is BRIGHTER than the bar's
    // canvas, so it read as raised -- and its label used text-fg-2 (ink-700),
    // near body strength. Inactive tabs now recede into the bar (transparent
    // chrome, muted label) and the accent tint is the only raised element.
    // Hover is the middle rung so a tab still answers the pointer.
    // [T785] The active/inactive gap used to be one faint tint wide: an inactive
    // tab sat on bg-surface, which in light themes is BRIGHTER than the bar's
    // canvas, so it read as raised -- and its label used text-fg-2 (ink-700),
    // near body strength. Inactive tabs now recede into the bar (transparent
    // chrome, muted label) and the accent tint is the only raised element.
    // Hover is the middle rung so a tab still answers the pointer.
    //
    // [T785 pass 2] One token step (fg-2 -> fg-muted) was still too small a
    // jump: ink-700/600/500 sit ~15% apart in lightness, so the eye read them
    // as the same grey. Inactive tabs now drop to fg-faint (the token the
    // palette reserves for disabled/placeholder), lose the medium weight, AND
    // ride opacity-75 -- three cheap signals stacked, because no single one of
    // them clears the threshold on its own. Hover restores full opacity, so
    // the name is always one pointer-move from readable.
    // [T785 pass 3] The frame comes back. Dropping the border along with the
    // fill left the tabs as floating labels with no edge, so the row stopped
    // reading as "one chip per view". Only the FILL was the problem (bg-surface
    // is brighter than the bar's canvas in light themes); border-line on its own
    // draws the chip without lifting it. Hover firms the edge to line-2.
    <div ref={setNodeRef} style={style}
      className={'group flex items-center gap-1 px-1 py-1 rounded-lg border transition ' + (vertical ? 'w-full ' : 'shrink-0 ') + (active ? 'border-accent bg-accent-bg' : 'border-line bg-transparent opacity-75 hover:opacity-100 hover:border-line-2 hover:bg-surface-2')}>
      <button type="button" {...attributes} {...listeners} title="Drag to reorder"
        className="cursor-grab text-fg-faint hover:text-fg-muted touch-none"><GripVertical size={12} /></button>
      <button type="button" onClick={() => onSelect()}
        className={'flex items-center justify-center w-5 h-5 rounded-lg transition-colors ' + (active ? 'text-accent' : 'text-fg-faint group-hover:text-fg-muted')}>
        <TypeIcon type={view.type} />
      </button>
      {renaming ? (
        <input ref={inputRef} value={draft} onChange={(e) => setDraft(e.target.value)}
          // T1051: `|| view.name` removed -- an empty name committed as the OLD
          // name, so clearing a view's title looked like the edit was ignored.
          // Escape still reverts, which is where "I changed my mind" belongs.
          onBlur={() => onCommitName(draft.trim())}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); onCommitName(draft.trim()); } if (e.key === 'Escape') { onCommitName(view.name); } }}
          className={'text-xs bg-surface border border-accent/60 rounded-lg px-1 py-0.5 outline-none '
            + (vertical ? 'flex-1 min-w-0' : 'w-40')} />
      ) : (
        // [T289] Long view names were silently clipped with no way to read them:
        // native title tooltip + the ACTIVE tab gets a wider budget (the one you
        // work on stays readable, the rest stay compact). Vertical mode has the
        // full row width available, so it flexes instead of capping at 120px.
        <button type="button" onClick={() => onSelect()} onDoubleClick={() => onStartRename()}
          title={view.name || 'Untitled'}
          className={'text-xs truncate text-left transition-colors '
            + (vertical ? 'flex-1 min-w-0 ' : (active ? 'max-w-[260px] ' : 'max-w-[120px] '))
            + (active ? 'font-semibold text-accent-strong' : 'font-normal text-fg-faint group-hover:text-fg-2')}>
          {view.name || 'Untitled'}{isDefault && <Star size={12} className="inline ml-1 text-accent fill-accent" />}
          {/* T1416 left this silent for the DESIGNER: off the beta channel the rail
              still shows the tab, the config panel still edits it, and the canvas
              quietly renders a different view. The tab is where the reader looks,
              so the mark goes here -- and it does NOT change what renders, which
              would break Designer parity (the designer must see what the user sees). */}
          <BetaMark on={!!betaNote} title={betaNote || ''} inline />
        </button>
      )}
      <button type="button" onClick={() => onToggleHidden()} title={view.hidden ? 'Hidden from users' : 'Visible to users'}
        className={'flex items-center justify-center w-5 h-5 rounded-lg ' + (view.hidden ? 'text-fg-faint' : 'text-fg-muted hover:text-fg-2')}>
        {view.hidden ? <EyeOff size={12} /> : <Eye size={12} />}
      </button>
      {menu}
    </div>
  );
}

// [E12 D2] allowedTypes: optional whitelist of view types for the '+ Add view'
// palette — the Raw Data browser passes ['table'] (only the table renderer is
// meaningful on a synthetic raw envelope). null/undefined = full palette.
//
// [T776] showSwitchToggle: opt-in "Users can switch" toggle over
// viewAccess.allowUserSwitch — the flag useWidgetViews reads to decide whether
// the end-user ViewSwitcher renders in the widget toolbar. Opt-in because the
// three consumers of this bar disagree: WCP wants it (without it a multi-view
// widget seeded with allowUserSwitch:false by WidgetConfigPanel could never
// offer switching, and there was no other UI for the flag); Raw Data must NOT
// have it (its false is deliberate — the page-header tabs do the switching, see
// rawDataEnvelope.js); LinkedWidgetConfig already owns the same toggle in
// recordDesigner/LinkedDisplayBar.
// T1080: this bar is no longer a bar. The maintainer's call (2026-08-18) -- the view list
// becomes a normal rail TAB called Views, one row per view, and it is the ONLY
// selector; the horizontal strip above the rail is gone. The three props below
// let the record designer mount this same component instead of keeping its own
// weaker copy (LinkedDisplayBar: no reorder, no duplicate, no role visibility):
//   baseRow      -- optional node rendered above the list. The record designer
//                   passes its "List" base mode (T753), which is not a view: it
//                   is the widget being a plain `field`. Pages have no such
//                   concept and pass nothing.
//   onSelectView -- overrides plain selection. The record designer converts
//                   field -> linked on pick (T750) and lands the panel on a
//                   section the chosen view type actually has.
//   onAfterAdd   -- fires after a view is appended, with (viewId, type), so the
//                   record designer can stamp widget type/displayMode and jump.
export default function ViewTabsBar({ widget, editViewId, setEditViewId, patchWidget, vertical = false, allowedTypes = null, extraTypes = null, showSwitchToggle = false, baseRow = null, onSelectView = null, onAfterAdd = null }) {
  const views = Array.isArray(widget?.views) ? widget.views : [];
  const viewAccess = widget?.viewAccess || {};
  const defaultViewId = viewAccess.defaultViewId;
  // Mirror useWidgetViews' own reading of the flag (`!== false`, so a missing
  // key means allowed) — a toggle showing OFF while the switcher is live would
  // lie about the running state.
  const allowUserSwitch = viewAccess.allowUserSwitch !== false;
  const [renamingId, setRenamingId] = useState(null);
  // T1441: what a beta tab has to say, decided once for the whole bar.
  // On the beta channel a beta view renders, so the mark carries the plain hint.
  // OFF it, ViewRouter falls back to the first non-beta view (T1416) -- true,
  // deliberate, and until now completely unannounced: the designer clicked
  // "Tree", the canvas drew the Table, and nothing anywhere said why.
  const onBetaChannel = (useDbHealth() ?? {}).channel === 'beta';
  const betaNoteFor = (v) => {
    if (!isBetaViewType(v.type)) return null;
    if (onBetaChannel) return BETA_HINT;
    const fallback = views.find((x) => !isBetaViewType(x.type));
    return BETA_HINT + ' \u2014 Live shows '
      + (fallback ? '"' + (fallback.name || 'Untitled') + '"' : 'nothing for this widget')
      + ' instead.';
  };
  const sensors = useDndSensors();
  // T962: `extraTypes` appends context-only entries (linked master detail) to
  // the ADD palette. Computed at render time -- see the typeMeta T792 note.
  const basePalette = Array.isArray(allowedTypes)
    ? VIEW_TYPES.filter((v) => allowedTypes.includes(v.type))
    : VIEW_TYPES;
  const palette = Array.isArray(extraTypes) && extraTypes.length
    ? [...basePalette, ...extraTypes]
    : basePalette;

  const enabledTypesOf = (vs) => Array.from(new Set(vs.map((v) => v.type).filter(Boolean)));
  const patchVA = (partial) => patchWidget((w) => ({ ...w, viewAccess: { ...(w.viewAccess || {}), ...partial } }));
  const mapViews = (fn) => patchWidget((w) => { const nv = (w.views || []).map(fn); return { ...w, views: nv, viewAccess: { ...(w.viewAccess || {}), enabledTypes: enabledTypesOf(nv) } }; });

  const addView = (type) => {
    const id = genViewId();
    const label = typeMeta()[type]?.label || 'View';
    patchWidget((w) => {
      const nv = [...(w.views || []), { viewId: id, name: label, type, userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: type === 'table' ? { ...DEFAULT_TABLE_TYPECONFIG } : {} }];
      return { ...w, views: nv, viewAccess: { ...(w.viewAccess || {}), enabledTypes: enabledTypesOf(nv) } };
    });
    setEditViewId?.(id);
    onAfterAdd?.(id, type);
  };
  // T1080: the last view is not deletable -- guarded here as well as in the menu,
  // because the menu only hides the affordance while this owns the write.
  const removeView = (viewId) => patchWidget((w) => {
    if ((w.views || []).length <= 1) return w;
    const nv = (w.views || []).filter((v) => v.viewId !== viewId);
    const va = { ...(w.viewAccess || {}) };
    if (va.defaultViewId === viewId) va.defaultViewId = nv[0]?.viewId;
    va.enabledTypes = enabledTypesOf(nv);
    return { ...w, views: nv, viewAccess: va };
  });
  const duplicateView = (viewId) => patchWidget((w) => {
    const list = w.views || [];
    const idx = list.findIndex((v) => v.viewId === viewId);
    if (idx < 0) return w;
    const copy = { ...JSON.parse(JSON.stringify(list[idx])), viewId: genViewId(), name: (list[idx].name || 'View') + ' copy' };
    const nv = [...list]; nv.splice(idx + 1, 0, copy);
    return { ...w, views: nv, viewAccess: { ...(w.viewAccess || {}), enabledTypes: enabledTypesOf(nv) } };
  });
  const renameView = (viewId, name) => { mapViews((v) => (v.viewId === viewId ? { ...v, name } : v)); setRenamingId(null); };
  const toggleHidden = (viewId) => mapViews((v) => (v.viewId === viewId ? { ...v, hidden: !v.hidden } : v));
  const setDefault = (viewId) => patchVA({ defaultViewId: viewId });
  const onDragEnd = (e) => {
    const { active, over } = e;
    if (!over || active.id === over.id) return;
    const from = views.findIndex((v) => v.viewId === active.id);
    const to = views.findIndex((v) => v.viewId === over.id);
    if (from < 0 || to < 0) return;
    patchWidget((w) => ({ ...w, views: arrayMove([...(w.views || [])], from, to) }));
  };

  const activeId = views.some((v) => v.viewId === editViewId) ? editViewId : views[0]?.viewId;

  return (
    <div className={vertical ? 'flex flex-col gap-1.5 py-1' : 'flex items-center gap-2 px-3 py-1.5 border-b border-line bg-canvas shrink-0 overflow-x-auto'}>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={views.map((v) => v.viewId)} strategy={vertical ? verticalListSortingStrategy : horizontalListSortingStrategy}>
          <div className={vertical ? 'flex flex-col gap-1 w-full' : 'flex items-center gap-1.5'}>
            {baseRow}
            {views.map((v) => (
              <Tab key={v.viewId} view={v} active={v.viewId === activeId} isDefault={v.viewId === defaultViewId}
                betaNote={betaNoteFor(v)}
                renaming={renamingId === v.viewId}
                onSelect={() => (onSelectView ? onSelectView(v.viewId) : setEditViewId?.(v.viewId))}
                onToggleHidden={() => toggleHidden(v.viewId)}
                onCommitName={(name) => renameView(v.viewId, name)}
                onStartRename={() => setRenamingId(v.viewId)}
                vertical={vertical}
                menu={<TabMenu view={v} isDefault={v.viewId === defaultViewId} canDelete={views.length > 1}
                  onSetDefault={() => setDefault(v.viewId)} onDuplicate={() => duplicateView(v.viewId)}
                  onDelete={() => removeView(v.viewId)}
                  onRename={() => setRenamingId(v.viewId)} />} />
            ))}
          </div>
        </SortableContext>
      </DndContext>
      <AddViewMenu onAdd={addView} types={palette} />
      {showSwitchToggle && views.length > 1 && (
        <label className={'flex items-center gap-2 cursor-pointer select-none '
          + (vertical ? 'w-full justify-between border-t border-line pt-1.5 mt-0.5' : 'shrink-0 ml-auto pl-2 border-l border-line')}>
          <span className="text-2xs text-fg-muted whitespace-nowrap">Users can switch</span>
          <Toggle checked={allowUserSwitch} onChange={(val) => patchVA({ allowUserSwitch: val })} />
        </label>
      )}
    </div>
  );
}
