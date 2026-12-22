// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetPickerPanel.jsx
import { X, Hash, AlignLeft, Type, LayoutDashboard, Columns2, Image as ImageIcon, BarChart2, Grid3x3, Route, ScanLine, Timer as TimerIcon, Calculator as CalcIcon, ListChecks, CalendarRange, ListTree, Grid2x2, BellRing, Star, Search, ChartBarStacked, History } from 'lucide-react';
import BetaMark, { BETA_HINT } from './BetaMark';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { useState, useRef, useEffect, useMemo, useCallback } from 'react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, rectSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import useDndSensors from '../hooks/useDndSensors';   // T994: ONE sensor config for the whole app
import useUiPref from '../hooks/useUiPref';           // T1526: favourites live on the ACCOUNT, not in this browser
import { EMPTY_LIST } from '../utils/stableEmpty';   // KL-698: a fresh [] per render restarts every memo that reads it
import useEscapeKey from '../hooks/useEscapeKey';
import portal from '../utils/portal';
import { readClipboardWidgets } from '../utils/storage';
import { ACCENT, Z } from '../constants';   // T1600: Z = the layer scale
// T1295: useEscapeKey is BACK. T1136 S7's note recorded that the import left
// with the confirmFP dialog (S4) -- but the dialog owned only its OWN escape;
// the panel's went with it and nobody noticed, so the picker had click-outside
// and no Escape, against the house rule that every picker has both. Measured
// 2026-09-01: Escape on the open ADD WIDGET panel did nothing.
import { WIDGET_REGISTRY, STUB_WIDGET_TYPES } from '../widgets/registry';
import { WIDGET_PRESETS } from '../widgets/presets';   // T2169
import { PLANNED_VIEW_TYPES, isViewTypeBuilt } from '../widgets/viewTypes';
import { useDbHealth } from '../context/DbHealthContext';   // T1411: beta widgets are offered on the beta channel only
import IconDisplay from './IconDisplay';

// T1295: full width (COLS) has always been right; the HEIGHT was the bug. h:8
// is ~215 px, and the toolbar plus the header row eat half of that, so a fresh
// table opened showing two rows and read as "it came in the wrong size". 16 is
// the height the registry's own `table` entry has always declared -- the picker
// was the odd one out. Applies to every data view (table/list/calendar/kanban/
// gallery/miniatures/timeline); resize from the bottom edge as before.
const DATA_DEFAULT_SIZE = { w: 24, h: 16 };

// T961: grid default for an EMBEDDED master detail (section widget). Taller
// than a data view -- the split needs room for a usable detail pane -- but far
// from the 24x48 full-page default the registry keeps for the replace path.
const MD_GRID_SIZE = { w: 24, h: 28 };

// Picker panel width. Wide enough for a 6-column card grid so the whole picker
// fits in the viewport without an inner scrollbar on a typical desktop.
const PANEL_W = 600;

// T1136 S4: PAGE_CLASS_VIEW_TYPES lived here for the FULL PAGE picker group;
// the backend keeps its own PAGE_CLASS_TYPES for legacy-shape validation.

// Lucide icons for utility (non-data) widgets — same visual weight as the view-type icons (T1526: read by PickerTile)
// T2190: `activity` was missing, so its tile fell through to IconDisplay with the
// registry's raw SVG string (not a lucide name) and drew nothing.
const UTIL_ICONS = {
  stat: Hash, section_header: AlignLeft, text: Type, image: ImageIcon, chart: BarChart2, pivot: Grid3x3,
  map: Route, scanner: ScanLine, timer: TimerIcon, calculator: CalcIcon, wizard: ListChecks,
  scheduler: CalendarRange, tree: ListTree, matrix: Grid2x2, alerts: BellRing, activity: History,
};

// Resolve the best lucide icon for any type (view or utility)
function getWidgetIcon(type) {
  const vt = PLANNED_VIEW_TYPES.find(v => v.type === type);
  return vt?.Icon ?? UTIL_ICONS[type] ?? LayoutDashboard;
}

// Portaled to <body> so the picker's scroll container (overflow:auto, which
// forces overflow-x to clip) can't cut the tooltip off, and clamped to the
// viewport so an edge card's tooltip never spills off-screen. `anchor` = the
// info icon's getBoundingClientRect() captured on hover; null = hidden.
function InfoTooltip({ text, anchor }) {
  if (!anchor) return null;
  const W = 200;
  const center = anchor.left + anchor.width / 2;
  const left = Math.max(8, Math.min(center - W / 2, window.innerWidth - W - 8));
  const arrowLeft = Math.max(12, Math.min(W - 12, center - left));
  return portal(
    <div className="text-2xs" style={{
      position:'fixed', left, top: anchor.top - 8, transform:'translateY(-100%)',
      width:W, background:'#1a1a1a', color:'#f0f0f0', lineHeight:1.5,
      padding:'7px 9px', borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)',
      // T1600: a hover TOOLTIP, not a drag ghost -- the audit filed it as one.
      // It sat at 99999 (the toast tier) while the panel it belongs to is at 60,
      // so it also covered the offline overlay. Z.popover clears the panel by four
      // orders of magnitude and stays under every dialog.
      zIndex: Z.popover, pointerEvents:'none',
    }}>
      {text}
      <div style={{
        position:'absolute', bottom:-5, left:arrowLeft, transform:'translateX(-50%)',
        width:0, height:0, borderLeft:'5px solid transparent',
        borderRight:'5px solid transparent', borderTop:'5px solid #1a1a1a',
      }}/>
    </div>,
    document.body
  );
}

// T1411 (the maintainer, 2026-09-05): a widget that has not been tested yet is a BETA
// widget, and it is offered ONLY on the beta channel -- off beta the picker does
// not list it at all. Releasing a widget to live is one deletion: drop
// `beta: true` from its registry entry. That CHANNEL GATE is untouched here.
//
// T1526 (the maintainer, 2026-09-06): what changed is the MARK, not the gate. The badge
// was a filled orange pill reading "BETA" and it was the loudest thing in a
// window whose whole job is scanning ~25 labels -- it shouted the least useful
// fact about a tile. It is now the flask, the same glyph that says "beta
// channel" in the Topbar and in BetaChannelModal, so the reader already knows
// it from somewhere else. Nothing is lost: BETA_HINT still rides in the title
// AND in the info tooltip, which is where the sentence belongs.
// T1441: the mark itself moved to components/BetaMark.jsx -- the view tabs bar
// needs the SAME one, and two copies of a glyph drift (T963: one component, not N).
// BETA_HINT is re-exported so existing importers of this module keep working.
export { BETA_HINT };

// T1526: the star that puts a tile in the Favourites row. Always rendered so the
// tile never reflows on hover; only its colour changes, and a favourited star
// stays visible when the pointer leaves.
function StarToggle({ on, onToggle }) {
  return (
    <button type="button" title={on ? 'Remove from favourites' : 'Add to favourites'}
      onClick={e => { e.stopPropagation(); onToggle(); }}
      onPointerDown={e => e.stopPropagation()}
      style={{ position: 'absolute', top: 2, right: 2, padding: 2, lineHeight: 0,
               background: 'none', border: 'none', cursor: 'pointer', zIndex: 11,
               color: on ? 'var(--accent)' : 'var(--line-2)' }}>
      <Star size={12} strokeWidth={2} fill={on ? 'var(--accent)' : 'none'} />
    </button>
  );
}

// T1526: ONE tile for every offerable thing -- a data view type, a standalone
// widget, master detail. Until now there were three components (ViewTypeCard /
// WidgetCard / WidgetTileCard) that differed only in where the icon came from
// and what the tooltip said, which is exactly the duplication the house rule
// tells us to merge rather than copy a fourth time.
function PickerTile({ item, isFav, onToggleFav }) {
  const [tip, setTip] = useState(null);   // null | DOMRect of the info icon
  const { Icon, iconName, label, built, beta, info, onPick } = item;
  return (
    <div
      onClick={() => built && onPick()}
      style={{ cursor: built ? 'pointer' : 'not-allowed', position: 'relative' }}
      className="relative flex flex-col items-center gap-1 p-2 rounded-lg border border-line bg-surface"
      onMouseEnter={e => { if (built) { e.currentTarget.style.borderColor=ACCENT; e.currentTarget.style.boxShadow='0 0 0 3px rgb(var(--accent-rgb) / 0.12)'; } }}
      onMouseLeave={e => { e.currentTarget.style.borderColor=''; e.currentTarget.style.boxShadow=''; }}
    >
      <div style={{width:48,height:48,display:'flex',alignItems:'center',justifyContent:'center',color:built?'var(--fg-muted)':'var(--line-2)'}}>
        {Icon ? <Icon size={26} strokeWidth={1.5} /> : <IconDisplay iconName={iconName} size={30} />}
      </div>
      <span className="text-2xs" style={{fontWeight:600,color:built?'var(--fg-2)':'var(--fg-faint)',textAlign:'center',lineHeight:1.2}}>{label}</span>
      {!built && <span className="text-2xs" style={{color:'var(--fg-faint)',fontWeight:700,textTransform:'uppercase',letterSpacing:'0.05em'}}>soon</span>}
      <BetaMark on={beta} />
      <StarToggle on={isFav} onToggle={onToggleFav} />
      <div
        className="text-2xs" style={{position:'absolute',bottom:3,right:3,width:14,height:14,borderRadius:'50%',background:tip?'var(--fg-muted)':'var(--line)',display:'flex',alignItems:'center',justifyContent:'center',cursor:'default',fontWeight:700,color:tip?'var(--surface)':'var(--fg-muted)',zIndex:10}}
        onMouseEnter={e => { e.stopPropagation(); setTip(e.currentTarget.getBoundingClientRect()); }}
        onMouseLeave={e => { e.stopPropagation(); setTip(null); }}
        onClick={e => e.stopPropagation()}
      >i</div>
      {tip && <InfoTooltip anchor={tip} text={(beta ? BETA_HINT + ' \u2014 ' : '') + info} />}
    </div>
  );
}

// T1526: a favourite is the SAME tile, made draggable -- so the star that put it
// there is the star that takes it out, and there is no second interaction to
// learn. Translate, not Transform (UserTabsBar): sortable's transform would also
// scale the tile to its neighbour's width.
function SortableTile({ item, isFav, onToggleFav }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.key });
  return (
    <div ref={setNodeRef} {...attributes}
      style={{ transform: CSS.Translate.toString(transform), transition,
               opacity: isDragging ? 0.4 : 1, zIndex: isDragging ? 10 : undefined }}
      onPointerDown={e => { listeners?.onPointerDown?.(e); }}
      draggable={false}
      onDragStart={e => e.preventDefault()}>
      <PickerTile item={item} isFav={isFav} onToggleFav={onToggleFav} />
    </div>
  );
}

export default function WidgetPickerPanel({ onAdd, onClose, onPaste, onReplace = null, hasWidgets = false, hideSectionHeader = false, registry = WIDGET_REGISTRY, zIndex = 60 }) {
  // T44 S2: in a v3 section the section OWNS its header, so section_header is
  // never an addable body widget (the v3 schema rejects it on save). Drop it
  // from the util list when the caller is adding into a section.
  //
  // T1526 (the maintainer, 2026-09-06): the DATA / CONTENT split is GONE and this is a
  // deliberate reversal of T1136 S7, not an oversight. That split grouped by
  // meaning, which is a fine idea and was the maintainer's own -- but the grid it
  // produced concatenated THREE different orderings (view types in canonical
  // order, then master detail injected by hand, then the data widgets
  // alphabetically), and then hid the rest under a second heading. The maintainer's
  // words: "teraz jest zamieszanie nie wiadomo co jest gdzie". One list, A to Z,
  // one ordering, plus a search box and a favourites row. The cost he accepted
  // out loud: Text and Image now sit next to Table and Kanban, so the layout no
  // longer whispers "this one shows data and that one does not" -- that fact
  // lives in the info tooltip, which is where it can be read rather than guessed.
  //
  // T1411: a BETA widget is offered only where it can be judged -- the beta
  // channel. `channel` is PANEL_ENV of the process that answered /api/health, so
  // it reports which BUILD is serving, not what anyone selected; a page opened on
  // the LIVE build simply never lists them. Off beta the entry is absent rather
  // than greyed, and that is deliberate: T1123's "present and explained" rule is
  // about a control the host cannot USE, while this one does not exist here yet
  // at all -- offering it disabled would advertise a widget nobody can obtain.
  const onBeta = (useDbHealth() ?? {}).channel === 'beta';
  const offerable = useCallback((meta) => onBeta || !meta?.beta, [onBeta]);

  // ONE item model, so the alphabet can sort things that reach onAdd by three
  // different routes: a view type carries its type as the third argument, a
  // widget carries its own default size, and master detail has a size of its own.
  const items = useMemo(() => {
    const out = [];
    for (const vt of PLANNED_VIEW_TYPES) {
      if (!offerable(vt)) continue;
      const built = isViewTypeBuilt(vt.type);
      out.push({
        key: 'view:' + vt.type, label: vt.label, Icon: vt.Icon, beta: !!vt.beta, built,
        info: built ? `Add a ${vt.label} data view to this page` : `${vt.label} — coming soon`,
        onPick: () => onAdd('table', DATA_DEFAULT_SIZE, vt.type),
      });
    }
    // T1526, found by measuring: after T1373 four things exist BOTH ways -- matrix,
    // route map, scheduler and tree are view types AND standalone widgets. In the old
    // grouped grid that was survivable; in one alphabetical list they land as adjacent
    // twins with the same label and no way to tell them apart, which is the very
    // confusion this ticket set out to remove. Both are legitimate placements (a view
    // lives inside a data widget and can be switched away from; the standalone cannot),
    // so the answer is to NAME the difference rather than to hide one of them.
    // Matched on the LABEL, not on the type name, and that is not a shortcut: the
    // widget is type 'map' while its view type is 'route' (T1373 S4 named the view
    // after the state it already published). Matching type names silently missed
    // exactly that pair -- measured on beta, where 'Route map' stayed doubled while
    // the other three were fixed. The label is what the reader compares, so the
    // label is what decides whether two tiles look like twins.
    const viewTwinLabels = new Set(PLANNED_VIEW_TYPES.filter(offerable).map(v => v.label));
    for (const [type, meta] of Object.entries(registry)) {
      if (STUB_WIDGET_TYPES.has(type)) continue;
      if (!offerable(meta)) continue;
      if (hideSectionHeader && type === 'section_header') continue;
      const isMD = type === 'master_detail';
      const twin = viewTwinLabels.has(meta.label);
      out.push({
        key: 'widget:' + type, label: meta.label + (twin ? ' (standalone)' : ''), Icon: isMD ? Columns2 : UTIL_ICONS[type],
        iconName: meta.icon, beta: !!meta.beta, built: true,
        info: isMD
          ? 'Split view in this section — record list left, selected record\u2019s detail right'
          : (twin ? meta.description + ' — its own widget, rather than a view you can switch away from.' : meta.description),
        onPick: () => onAdd(type, isMD ? MD_GRID_SIZE : meta.defaultSize),
      });
    }
    // T2169: presets -- an item of its own for the designer, an existing type
    // with its config seeded underneath (widgets/registry.js WIDGET_PRESETS).
    for (const pr of WIDGET_PRESETS) {
      if (!registry[pr.type] || !offerable(pr)) continue;
      out.push({
        key: 'preset:' + pr.key, label: pr.label, Icon: ChartBarStacked, beta: !!pr.beta, built: true,
        info: pr.description, onPick: () => onAdd(pr.type, pr.defaultSize, null, pr.config),
      });
    }
    return out.sort((a, b) => collatorCompare(a.label, b.label));
  }, [registry, hideSectionHeader, offerable, onAdd]);

  // T1526: favourites live on the ACCOUNT (the maintainer's call), as an ordered list of
  // item keys. Order is the user's own, so it is NEVER re-sorted alphabetically.
  const [favKeys, setFavKeys] = useUiPref('widgetFavourites', []);
  // KL-698: the fallback MUST be the shared frozen list -- a literal [] here is a
  // new identity every render, which would restart isFav/toggleFav (and every memo
  // downstream of them) on each pass. That is the fetch-loop trap, one layer up.
  const favList = Array.isArray(favKeys) ? favKeys : EMPTY_LIST;
  const byKey = useMemo(() => new Map(items.map(i => [i.key, i])), [items]);
  // A key can outlive its item (a widget renamed away, or a beta item on a
  // non-beta channel), so resolve through the map and drop what no longer exists
  // rather than rendering a hole.
  const favItems = favList.map(k => byKey.get(k)).filter(Boolean);
  const isFav = useCallback(k => favList.includes(k), [favList]);
  const toggleFav = useCallback(k => {
    setFavKeys(favList.includes(k) ? favList.filter(x => x !== k) : [...favList, k]);
  }, [favList, setFavKeys]);
  const sensors = useDndSensors();

  const [query, setQuery] = useState('');
  const q = query.trim().toLowerCase();
  const shown = q ? items.filter(i => i.label.toLowerCase().includes(q)) : items;

  // T44 S4: confirm dialog state for any "replace page with full-page widget"
  // action (master_detail or a page-class data view). Null = closed.
  // T1136 S4: the full-page replace flow (confirmFP + handleFullPage) is gone
  // with the FULL PAGE picker group; Fill is a height mode now.
  const panelRef = useRef(null);
  const dragging = useRef(false);
  const offset   = useRef({ x:0, y:0 });
  const [pos, setPos] = useState(null);
  const [clipboard] = useState(() => readClipboardWidgets()); // T18: array of widget specs (legacy single + v2 multi)

  useEffect(() => {
    const el = panelRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setPos({ x: Math.round((window.innerWidth - r.width)/2), y: Math.max(20, Math.round((window.innerHeight - r.height)/2)) });
  }, []);

  useEffect(() => {
    const move = e => { if (!dragging.current) return; setPos({ x: Math.max(0, Math.min(window.innerWidth-PANEL_W, e.clientX - offset.current.x)), y: Math.max(0, Math.min(window.innerHeight-60, e.clientY - offset.current.y)) }); };
    const up   = () => { dragging.current = false; };
    // T857: pointer events, and pointercancel is not optional here -- a touch
    // taken away by the OS would otherwise leave dragging.current stuck true
    // and the panel glued to the finger.
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); };
  }, []);

  useEffect(() => {
    const h = e => { if (panelRef.current && !panelRef.current.contains(e.target)) onClose(); };
    document.addEventListener('pointerdown', h);
    return () => document.removeEventListener('pointerdown', h);
  }, [onClose]);
  useEscapeKey(onClose);

  const startDrag = e => { dragging.current = true; offset.current = { x: e.clientX - (pos?.x ?? 0), y: e.clientY - (pos?.y ?? 0) }; e.preventDefault(); };
  const style = pos
    ? { position:'fixed', left:pos.x, top:pos.y, width:PANEL_W, zIndex }
    : { position:'fixed', left:'50%', top:'50%', transform:'translate(-50%,-50%)', width:PANEL_W, zIndex, opacity:0 };

  return (
    <div ref={panelRef} style={style} className={"bg-popover rounded-xl shadow-2xl border border-line flex flex-col overflow-visible" /* edablo-lint-allow-shadow: draggable tool window -- no backdrop, the page stays live, so it is neither a menu nor a modal; its elevation sits between the two and keeps the raw class until it has siblings worth a token. */}>
      <div className="edablo-drag-surface flex items-center justify-between px-4 py-2.5 border-b border-line bg-canvas select-none cursor-grab active:cursor-grabbing rounded-t-xl" onPointerDown={startDrag}>
        <span className="text-xs font-bold text-fg-muted uppercase tracking-widest">Add widget</span>
        <button onClick={onClose} className="p-1 rounded-lg hover:bg-surface-2 text-fg-faint">
          <X size={16} />
        </button>
      </div>
      <div className="p-3 flex flex-col gap-3" style={{maxHeight:'80vh',overflowY:'auto'}}>
        {/* T1526: search first, autofocused. The alphabet answers "where is
            Kanban"; the box answers "where is the thing with 'cal' in it", which
            is the question you have when you remember only part of a name. */}
        <div style={{position:'relative'}}>
          <Search size={14} style={{position:'absolute',left:8,top:'50%',transform:'translateY(-50%)',color:'var(--fg-faint)',pointerEvents:'none'}} />
          <input
            autoFocus value={query} onChange={e => setQuery(e.target.value)}
            placeholder="Search widgets"
            className="w-full h-7 text-xs rounded-lg border border-line bg-surface text-fg"
            style={{paddingLeft:28,paddingRight:8}}
          />
        </div>
        {/* Favourites: the user's own order, so it is never alphabetised, and it
            is hidden while searching -- a filtered list of favourites answers a
            question nobody asked. */}
        {!q && favItems.length > 0 && (
          <div>
            <p className="text-2xs" style={{fontWeight:700,color:'var(--fg-faint)',textTransform:'uppercase',letterSpacing:'0.07em',marginBottom:6}}>Favourites</p>
            <DndContext sensors={sensors} collisionDetection={closestCenter}
              onDragEnd={({ active, over }) => {
                if (!over || active.id === over.id) return;
                const from = favList.indexOf(active.id);
                const to   = favList.indexOf(over.id);
                if (from < 0 || to < 0) return;
                const next = favList.slice();
                next.splice(to, 0, next.splice(from, 1)[0]);
                setFavKeys(next);
              }}>
              <SortableContext items={favItems.map(i => i.key)} strategy={rectSortingStrategy}>
                <div style={{display:'grid',gridTemplateColumns:'repeat(6,1fr)',gap:8}}>
                  {favItems.map(item => (
                    <SortableTile key={item.key} item={item} isFav onToggleFav={() => toggleFav(item.key)} />
                  ))}
                </div>
              </SortableContext>
            </DndContext>
          </div>
        )}
        <div>
          <div style={{display:'grid',gridTemplateColumns:'repeat(6,1fr)',gap:8}}>
            {shown.map(item => (
              <PickerTile key={item.key} item={item} isFav={isFav(item.key)} onToggleFav={() => toggleFav(item.key)} />
            ))}
          </div>
          {shown.length === 0 && (
            <p className="text-2xs text-center" style={{color:'var(--fg-faint)',padding:'12px 0'}}>Nothing matches “{query}”.</p>
          )}
        </div>
        {/* T1136 S4: the FULL PAGE group is gone — full-bleed is no longer a
            page shape. The same result is now: add the widget normally, then
            pick "Fill" in Widget height (sole widget in the last section). */}
        <p className="text-2xs text-center" style={{color:'var(--fg-faint)'}}>Click to add · star to keep it on top · hover i for info</p>
        {clipboard.length > 0 && onPaste && (
          <div style={{paddingTop:8,borderTop:'1px solid var(--line)'}}>
            <p className="text-2xs" style={{fontWeight:700,color:'var(--fg-faint)',textTransform:'uppercase',letterSpacing:'0.07em',marginBottom:6}}>Clipboard</p>
            <div
              onClick={()=>{onPaste();onClose();}}
              style={{display:'flex',alignItems:'center',gap:8,padding:'7px 10px',borderRadius:'calc(8px * var(--radius-factor, 1))',border:'1.5px dashed '+ACCENT,background:'var(--accent-bg)',cursor:'pointer'}}
            >
              <div style={{width:32,height:32,flexShrink:0,display:'flex',alignItems:'center',justifyContent:'center',color:ACCENT}}>
                {(() => { const IC = getWidgetIcon(clipboard[0].type); return <IC size={20} strokeWidth={1.5} />; })()}
              </div>
              <div style={{minWidth:0,flex:1}}>
                <p className="text-2xs" style={{fontWeight:700,color:ACCENT,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>
                  {clipboard.length === 1 ? ('Paste: ' + (registry[clipboard[0].type]?.label ?? clipboard[0].type)) : ('Paste ' + clipboard.length + ' widgets')}
                </p>
                <p className="text-2xs" style={{color:'#f9a55a'}}>Copied config → paste on this page</p>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
