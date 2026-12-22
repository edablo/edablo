// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UserTabsBar.jsx
//
// T1015: in Designer this strip is ALSO its own reorder control -- pass
// `onReorder` and the tabs become a horizontal dnd-kit sortable, the same
// interaction (and the same 5px arming distance) as the page's view tabs in
// components/ViewTabs.jsx. Without that prop not one extra node mounts: no
// DndContext, no listeners, no a11y live region. Live and View-As therefore
// render byte-for-byte what they rendered before.
//
// `onReorder(activeId, overId)` reports IDS rather than a finished array on
// purpose. This bar only ever receives the VISIBLE tabs (hidden + role
// allowlist, hooks/useVisibleUserFilters) plus the synthetic 'all', so an array
// rebuilt here would silently delete every tab the current user cannot see. The
// caller resolves the move against the full config list -- see
// hooks/useUserFilterReorder.
import { useRef, useState, useEffect } from 'react';
import { ChevronLeft, ChevronRight as ChevronRightIcon } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, horizontalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import useDndSensors from '../hooks/useDndSensors';
import IconDisplay from './IconDisplay';
import { formatTabCount } from '../utils/tabCounts';   // T2252
import { EMPTY_LIST } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

// Pure markup, shared by both modes so the sortable branch cannot drift from the
// plain one. `drag` carries dnd-kit's bits, or null when the strip is read-only.
function TabButton({ tab, isActive, onSelect, drag = null }) {
  return (
    <button
      ref={drag?.setNodeRef}
      style={drag?.style}
      {...(drag?.attributes ?? {})}
      onClick={() => onSelect(tab.id)}
      // The two stoppers predate the drag and stay: they keep the press off the
      // canvas' RGL drag-handle underneath. dnd-kit's activator is COMPOSED with
      // them, never spread over them -- a bare {...listeners} would replace
      // onPointerDown and the tab would move the whole widget instead.
      onMouseDown={e => e.stopPropagation()}
      onPointerDown={e => { e.stopPropagation(); drag?.listeners?.onPointerDown?.(e); }}
      // Native drag off: the browser would otherwise start a text-selection drag,
      // paint its own ghost (the "font changed mid-drag" report) and fire
      // pointercancel, which kills dnd-kit's drag. CSS half: .edablo-sortable-chip.
      draggable={false}
      onDragStart={drag ? (e => e.preventDefault()) : undefined}
      className={[
        'flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors shrink-0 whitespace-nowrap',
        isActive ? 'border-accent text-accent' : 'border-transparent text-fg-muted hover:text-fg-2 hover:border-line',
        drag ? 'cursor-grab active:cursor-grabbing edablo-sortable-chip' : '',
      ].join(' ')}>
      {tab.icon && <IconDisplay iconName={tab.icon} size={14} />}
      <span>{tab.label}</span>
      {/* T2252: `count` is present only when the designer switched counts on;
          null = not answered yet (a dash), a number = rows behind this tab. */}
      {tab.count !== undefined && (
        <span data-tab-count={tab.count ?? ''}
          className={['tabular-nums', isActive ? 'text-accent' : 'text-fg-faint'].join(' ')}>
          {formatTabCount(tab.count)}
        </span>
      )}
    </button>
  );
}

function SortableTab({ tab, isActive, onSelect }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: tab.id });
  return (
    <TabButton tab={tab} isActive={isActive} onSelect={onSelect}
      drag={{
        setNodeRef, attributes, listeners,
        style: {
          // Translate, NOT Transform. Sortable hands the active item a transform
          // that also SCALES it to the size of the item it is displacing, and on a
          // strip of variable-width chips that stretches the label -- read as "the
          // font changes while dragging" (the maintainer, QA on T1015 S1). Translate keeps
          // the chip its own size.
          transform: CSS.Translate.toString(transform), transition,
          opacity: isDragging ? 0.4 : 1, zIndex: isDragging ? 10 : undefined,
        },
      }} />
  );
}

export default function UserTabsBar({ tabs = EMPTY_LIST, activeTabId, onSelect, inline = false, onReorder = null }) {
  const scrollRef = useRef(null);
  const [canLeft,  setCanLeft]  = useState(false);
  const [canRight, setCanRight] = useState(false);
  const sensors = useDndSensors();

  const checkScroll = () => {
    const el = scrollRef.current; if (!el) return;
    setCanLeft(el.scrollLeft > 2);
    setCanRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  };
  // T2194: keyed on WHAT the tabs say, not on the array. Callers build `tabs`
  // fresh every render (withAllTab), so `[tabs]` re-ran this after EVERY commit
  // of the host -- and reading scrollWidth right after the grid mutated the DOM
  // forces a synchronous layout of the whole page. Measured on a 7 700-row table:
  // 1.35 s of forced layout in 3 s of wheel scrolling. Width changes (window,
  // sidebar) are the ResizeObserver's job now, which is what they always needed.
  const tabsSig = tabs.map((t) => `${t.id}\u0001${t.label ?? ''}\u0001${t.icon ?? ''}\u0001${t.count ?? ''}`).join('\u0002');   // T2252: a count widens the tab
  // T2281: skip the MOUNT run. The ResizeObserver below reports the element once
  // after the first layout, which is the same measurement without forcing a layout
  // of the page in the middle of the commit that inserted it (77 ms per expanded
  // record section at CPU 4x). Later tab/active changes still re-check here.
  const tabsCheckedRef = useRef(false);
  useEffect(() => {
    if (!tabsCheckedRef.current) { tabsCheckedRef.current = true; return; }
    checkScroll();
  }, [tabsSig, activeTabId]);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => checkScroll());
    ro.observe(el);
    return () => ro.disconnect();
  }, [tabs.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!tabs.length) return null;

  const scroll = dir => {
    const el = scrollRef.current; if (!el) return;
    el.scrollBy({ left: dir * 120, behavior: 'smooth' });
    setTimeout(checkScroll, 200);
  };

  const wrapCls = inline
    ? 'flex items-center min-w-0 overflow-hidden'
    : 'flex items-center border-b border-line bg-surface shrink-0 overflow-hidden';

  const reorderable = typeof onReorder === 'function';
  const items = tabs.map(tab => (reorderable
    ? <SortableTab key={tab.id} tab={tab} isActive={tab.id === activeTabId} onSelect={onSelect} />
    : <TabButton   key={tab.id} tab={tab} isActive={tab.id === activeTabId} onSelect={onSelect} />
  ));

  return (
    <div className={wrapCls}>
      {/* T1457: the strip arrows are 22x14 without this -- the only way to reach
          tabs that overflow on a phone, which is exactly where they overflow. */}
      {canLeft  && <button data-tap onClick={() => scroll(-1)} onMouseDown={e => e.stopPropagation()} onPointerDown={e => e.stopPropagation()} className="shrink-0 px-1 text-fg-faint hover:text-fg-muted" style={{lineHeight:0}}><ChevronLeft  size={14}/></button>}
      <div ref={scrollRef} onScroll={checkScroll}
        // T1015: opt-in to InterfaceCanvas' edit-mode mousedown guard (T850). That
        // guard swallows presses headed for widget internals, and it runs ONLY in
        // edit mode -- which is why the drag worked on a full-bleed widget (inner
        // canvas editMode=false) and died inside a section.
        {...(reorderable ? { 'data-canvas-interactive': '' } : {})}
        className="flex items-center gap-0.5 overflow-x-auto"
        style={{scrollbarWidth:'none', msOverflowStyle:'none'}}>
        {reorderable ? (
          <DndContext sensors={sensors} collisionDetection={closestCenter}
            onDragEnd={({ active, over }) => { if (over && active.id !== over.id) onReorder(active.id, over.id); }}>
            <SortableContext items={tabs.map(t => t.id)} strategy={horizontalListSortingStrategy}>
              {items}
            </SortableContext>
          </DndContext>
        ) : items}
      </div>
      {canRight && <button data-tap onClick={() => scroll(1)}  onMouseDown={e => e.stopPropagation()} onPointerDown={e => e.stopPropagation()} className="shrink-0 px-1 text-fg-faint hover:text-fg-muted" style={{lineHeight:0}}><ChevronRightIcon size={14}/></button>}
    </div>
  );
}
