// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SectionNav.jsx
// Sticky navigation bar — inline text links with vertical pipe separators.
// When an onReorder(activeId, overId) callback is supplied (edit surfaces only:
// page editor + record-detail designer), the tabs become drag-to-reorder via
// @dnd-kit. The actual data reorder is done by the caller against the FULL
// section list, so untitled sections (which never appear as nav tabs) shift
// along correctly. Without onReorder the bar is a plain read-only navigator
// (live record / forms) — byte-for-byte the previous render. A clean click
// still navigates (T994: the shared sensor needs movement on a mouse, a hold on
// touch); only a real drag reorders.
import { useState, useRef, useEffect, useCallback } from 'react';
import { ChevronRight, ChevronLeft, ChevronUp, ChevronDown } from 'lucide-react';
import { DndContext } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, horizontalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import IconDisplay from './IconDisplay';
import { pointerRectCollision, usePointerDragPoint, PointerDragChip } from './pointerDrag';
import { useTranslation } from 'react-i18next';

function btnClass(collapsed) {
  return 'flex items-center gap-1 py-2 text-xs whitespace-nowrap transition-colors ' +
    (collapsed ? 'text-fg-faint hover:text-accent' : 'text-fg-muted hover:text-accent');
}

function TabButton({ s, collapsed, onActivate, dragListeners = null, dragging = false }) {
  return (
    <button
      onClick={onActivate}
      {...(dragListeners || {})}
      className={btnClass(collapsed) + (dragListeners ? ' cursor-grab active:cursor-grabbing' : '')}
      style={dragging ? { opacity: 0.3 } : undefined}
    >
      {s.config?.titleIcon && (
        <IconDisplay iconName={s.config.titleIcon} size={14} className="shrink-0 opacity-70" />
      )}
      {s.config?.title || 'Section'}
      <span className="inline-flex items-center justify-center ml-1 w-3 shrink-0">
        {collapsed && <ChevronRight className="w-3 h-3 opacity-40" />}
      </span>
    </button>
  );
}

function Sep({ show }) {
  return show ? <span className="mx-1.5 text-fg-faint select-none font-light">|</span> : null;
}

function StaticTab({ s, i, collapsed, onActivate }) {
  return (
    <div className="flex items-center shrink-0">
      <Sep show={i > 0} />
      <TabButton s={s} collapsed={collapsed} onActivate={onActivate} />
    </div>
  );
}

function DragTab({ s, i, collapsed, onActivate }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: s.id });
  // T742: the ACTIVE tab keeps its place (the pointer-anchored chip is what
  // follows the cursor); only the others slide to preview the new order.
  const style = { transform: isDragging ? undefined : CSS.Transform.toString(transform), transition };
  return (
    <div ref={setNodeRef} style={style} {...attributes} className="flex items-center shrink-0">
      <Sep show={i > 0} />
      <TabButton s={s} collapsed={collapsed} onActivate={onActivate} dragListeners={listeners} dragging={isDragging} />
    </div>
  );
}

export default function SectionNav({ sections, collapsedSections, onNavigate, onExpand, onCollapseAll, onExpandAll, onReorder = null }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [dragId, setDragId] = useState(null);
  const { pt: dragPt, seed: seedDragPt } = usePointerDragPoint(!!onReorder && dragId != null);
  const sensors = useDndSensors();

  // Horizontal scroll of the tab strip via arrow buttons (no h-scroll wheel needed).
  const scrollRef = useRef(null);
  const [canL, setCanL] = useState(false);
  const [canR, setCanR] = useState(false);

  const updateArrows = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const { scrollLeft, scrollWidth, clientWidth } = el;
    setCanL(scrollLeft > 1);
    setCanR(scrollLeft + clientWidth < scrollWidth - 1);
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return undefined;
    updateArrows();
    el.addEventListener('scroll', updateArrows, { passive: true });
    let ro;
    if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(updateArrows); ro.observe(el); }
    window.addEventListener('resize', updateArrows);
    return () => {
      el.removeEventListener('scroll', updateArrows);
      ro?.disconnect();
      window.removeEventListener('resize', updateArrows);
    };
  }, [updateArrows]);

  // Recompute after the tab set changes (scrollWidth shifts without an element resize).
  useEffect(() => {
    const id = requestAnimationFrame(updateArrows);
    return () => cancelAnimationFrame(id);
  }, [sections, updateArrows]);

  if (!sections || !sections.length) return null;

  const handleCollapseAllClick = () => {
    // Delegate the scroll-to-top to the parent's onNavigate, which queries within
    // the active record's OWN scroll container. A global document query here would
    // hit the first matching section in DOM order — the wrong record when this nav
    // sits inside a stacked record-detail overlay.
    if (sections.length > 0) onNavigate?.(sections[0].id);
    onCollapseAll?.();
  };

  const activate = (s) => () => { if (collapsedSections[s.id]) onExpand?.(s.id); onNavigate(s.id); };

  function handleDragEnd({ active, over }) {
    setDragId(null);
    if (!over || active.id === over.id) return;
    onReorder?.(active.id, over.id);
  }

  const dragSec = onReorder && dragId ? sections.find(s => s.id === dragId) : null;

  const overflowing = canL || canR;
  const scrollByDir = (dir) => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollBy({ left: dir * Math.max(120, el.clientWidth * 0.7), behavior: 'smooth' });
  };

  const tabs = onReorder ? (
    <DndContext
      sensors={sensors}
      collisionDetection={pointerRectCollision}
      onDragStart={({ active, activatorEvent }) => { seedDragPt(activatorEvent); setDragId(active.id); }}
      onDragCancel={() => setDragId(null)}
      onDragEnd={handleDragEnd}
    >
      <SortableContext items={sections.map(s => s.id)} strategy={horizontalListSortingStrategy}>
        {sections.map((s, i) => (
          <DragTab key={s.id} s={s} i={i} collapsed={collapsedSections[s.id]} onActivate={activate(s)} />
        ))}
      </SortableContext>
      {/* Pointer-anchored chip instead of DragOverlay: this strip lives inside
          record-detail containers that carry transforms, and a position:fixed
          overlay anchors to those instead of the viewport - which is exactly
          the drift the maintainer saw here after the section stack was already fixed. */}
      <PointerDragChip pt={dragPt} label={dragSec?.config?.title || (dragSec ? 'Section' : null)} iconName={dragSec?.config?.titleIcon} />
    </DndContext>
  ) : (
    sections.map((s, i) => (
      <StaticTab key={s.id} s={s} i={i} collapsed={collapsedSections[s.id]} onActivate={activate(s)} />
    ))
  );

  return (
    <div data-section-nav className="bg-surface border-b border-line">
      <div className="flex items-center pl-3 pr-1.5">
        {overflowing && (
          <button
            onClick={() => scrollByDir(-1)}
            title="Scroll tabs left"
            className={'p-2 mr-1 shrink-0 transition-colors ' + (canL ? 'text-fg-faint hover:text-accent' : 'opacity-25 pointer-events-none')}
          >
            <ChevronLeft size={16} />
          </button>
        )}
        <div ref={scrollRef} className="flex items-center min-w-0 flex-1 overflow-x-auto" style={{ scrollbarWidth: 'none' }}>
          {tabs}
        </div>
        {overflowing && (
          <button
            onClick={() => scrollByDir(1)}
            title="Scroll tabs right"
            className={'p-2 ml-1 shrink-0 transition-colors ' + (canR ? 'text-fg-faint hover:text-accent' : 'opacity-25 pointer-events-none')}
          >
            <ChevronRight size={16} />
          </button>
        )}
        {/* collapse all / expand all — pinned right, stays visible even when tabs overflow */}
        <div className="flex items-center gap-0.5 pl-2 ml-1 border-l border-line shrink-0">
          <button data-tap=""
            onClick={handleCollapseAllClick}
            title={tc('tree.collapseAll')}
            className="p-2 text-fg-faint hover:text-accent transition-colors"
          >
            <ChevronUp size={16} />
          </button>
          <button data-tap=""
            onClick={onExpandAll}
            title={tc('tree.expandAll')}
            className="p-2 text-fg-faint hover:text-accent transition-colors"
          >
            <ChevronDown size={16} />
          </button>
        </div>
      </div>
    </div>
  );
}
