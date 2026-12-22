// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarNav.jsx — pozycje menu bocznego
// Tryb zwinięty: ikony wyśrodkowane + hover → pływający panel podstron
// Tryb rozwinięty: sekcje z podsekcjami (submenu jaśniejsze od menu głównego)
//
// T849 — in-place editing (designer only, `editMode` prop from Sidebar):
// right-click context menu (rename / add sub / duplicate / hide / move /
// delete / move-sub-to-section / open Setup) + drag&drop reorder of sections
// and subsections (also ACROSS sections; dropping a sub on another section's
// header appends it at the end). Mutations run through the SAME pure helpers
// and resolveDragEnd the Setup modal uses (components/sidebarDraft.js) and are
// persisted by state/sidebarEditStore (optimistic, global-undo, NS_DRAFT — end
// users see nothing until an interface Publish). The drag grip replaces the
// section icon on hover so row geometry never changes for anyone.

import { Link, useNavigate } from "react-router-dom";
import SvgIcon         from "./IconPicker/SvgIcon";
import { useState, useRef, useCallback, useEffect, Fragment } from "react";
import { ChevronUp, ChevronDown, GripVertical, EyeOff } from "lucide-react";
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import useEscapeKey from '../hooks/useEscapeKey';
import { SortableContext, verticalListSortingStrategy, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import SidebarNavMenu from "./SidebarNavMenu";
import { mutateSidebar, ensureSidebarDraft } from "../state/sidebarEditStore";
import { EmptySidebarNav } from "./EmptyStates";   // T1752 S5
import { usePendingProposals, badgeText } from "../state/aiProposalPending";   // T2150 (Ś-5)
import askDeletePagesOnPublish from "./askDeletePagesOnPublish";   // T1859 S2
import {
  genId, resolveDragEnd,
  patchSectionIn, patchSubIn, addSubIn,
  duplicateSectionIn, deleteSectionIn, duplicateSubIn, deleteSubIn, pageIdsUnder,
  moveSectionIn, moveSubToSectionIn,
  planSectionDuplicate, planSubDuplicate, copyDuplicatedPages,
} from "./sidebarDraft";

// Normalizuje URL z config (może mieć prefiks /panel) do ścieżki React Routera
function normUrl(url) {
  return url && url.startsWith('/panel') ? url.slice(6) || '/' : (url || '/');
}

// Znajduje najlepiej pasującą podsekcję (najdłuższy URL pasujący jako prefiks)
// Dzięki temu /zadania/todo nie aktywuje /zadania gdy oba są w menu
function findBestMatch(subsections, pathname) {
  let best = null;
  for (const s of (subsections ?? [])) {
    const url = normUrl(s.url);
    if (pathname === url || pathname.startsWith(url + "/")) {
      if (!best || url.length > normUrl(best.url).length) best = s;
    }
  }
  return best;
}

const toPath = url => url.startsWith('/panel') ? url.slice(6) || '/' : url;

// Stała wysokość wiersza menu — identyczna w obu trybach (collapsed i expanded)
const ROW_H = 34;

// Inline rename field (T849): swapped in place of the label; Enter/blur commit,
// Escape cancels. stopPropagation everywhere so the accordion/Link never fires.
function RenameInput({ initial, onCommit, onCancel, className, style }) {
  const [v, setV] = useState(initial || '');
  const done = useRef(false);
  const commit = () => {
    if (done.current) return;
    done.current = true;
    const t = v.trim();
    // T1051 (the maintainer 2026-08-17): an empty name commits. Refusing it was a bug, not
    // a safeguard -- onCancel here snapped the old name back with no explanation,
    // which read as "the rename did not take". Escape still cancels; only an
    // UNCHANGED value falls through to onCancel now.
    if (t !== (initial || '')) onCommit(t); else onCancel();
  };
  return (
    <input
      autoFocus
      value={v}
      onChange={e => setV(e.target.value)}
      onClick={e => { e.preventDefault(); e.stopPropagation(); }}
      onKeyDown={e => {
        e.stopPropagation();
        if (e.key === 'Enter') commit();
        if (e.key === 'Escape') { done.current = true; onCancel(); }
      }}
      onBlur={commit}
      className={className}
      style={style}
    />
  );
}

// ── expanded-mode section (sortable) ─────────────────────────────────────────
function NavSection({
  sec, open, toggle, location, onClose, C,
  editMode, dragId, openCtx, renaming, setRenaming, navigate,
}) {
  const canEdit = editMode && !sec.system;
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
    useSortable({ id: 'S:' + sec.id, disabled: !canEdit });
  const [hover, setHover] = useState(false);
  const bestMatch = findBestMatch(sec.subsections, location.pathname);
  const isActive = !!bestMatch;
  // While a SECTION drags, render every section collapsed — the list stays
  // short so long-distance reorders don't scroll-fight (same idea as the modal).
  const isOpen = open === sec.id && !(dragId && dragId.startsWith('S:'));
  const renamingThis = !!renaming && renaming.kind === 'sec' && renaming.secId === sec.id;
  const showGrip = canEdit && hover && !renamingThis && !dragId;
  // T849b: hidden sections stay VISIBLE to the designer, greyed, in place — so
  // hiding something does not make it disappear from the surface you edit on.
  const isHidden = editMode && !!sec.hidden;
  const HeaderTag = renamingThis ? 'div' : 'button';
  return (
    <Fragment>
      {sec.system && <div style={{ borderTop: `1px solid ${C.border}`, margin: '4px 0' }} />}
      <div ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.45 : (isHidden ? 0.5 : 1) }}>
        {/* Nagłówek sekcji — menu główne, ta sama wysokość co zwinięty */}
        <HeaderTag
          onClick={renamingThis ? undefined : () => { toggle(sec.id); if (onClose) return; const s0 = sec.subsections?.[0]; if (s0?.url) navigate(toPath(s0.url)); }}
          onContextMenu={canEdit ? (e) => openCtx(e, 'sec', sec.id) : undefined}
          data-nav-id={sec.id}
          title={isHidden ? 'Hidden — visible to you in Designer, gone in Live' : undefined}
          className="w-full flex items-center gap-2 px-3 text-xs font-medium
                     transition-colors text-left tracking-wide"
          style={{
            height: ROW_H,   // identyczna wysokość jak collapsed
            color: isActive ? C.active : C.text,
            cursor: renamingThis ? 'default' : 'pointer',
          }}
          onMouseEnter={e => { setHover(true); e.currentTarget.style.background = C.hover; }}
          onMouseLeave={e => { setHover(false); e.currentTarget.style.background = "transparent"; }}
        >
          {showGrip ? (
            <span
              {...attributes}
              {...listeners}
              onClick={e => { e.preventDefault(); e.stopPropagation(); }}
              title="Drag to reorder"
              className="w-4 h-4 flex-shrink-0 flex items-center justify-center"
              style={{ cursor: 'grab', color: isActive ? C.active : C.text, touchAction: 'none' }}
            >
              <GripVertical size={14} />
            </span>
          ) : (
            <SvgIcon
              id={sec.icon}
              size={16}
              className="w-4 h-4 flex-shrink-0 [&>svg]:w-4 [&>svg]:h-4"
              style={{ color: isActive ? C.active : C.text }}
            />
          )}
          {renamingThis ? (
            <RenameInput
              initial={sec.label}
              onCommit={(t) => { setRenaming(null); mutateSidebar(cfg => patchSectionIn(cfg, sec.id, { label: t }), 'Sidebar: rename section'); }}
              onCancel={() => setRenaming(null)}
              className="flex-1 min-w-0 bg-transparent text-xs font-medium tracking-wide focus:outline-none border-b"
              style={{ color: C.text, borderColor: C.active }}
            />
          ) : (
            <span className="flex-1">{sec.label}</span>
          )}
          {isHidden && <EyeOff size={12} className="flex-shrink-0" style={{ opacity: 0.75 }} />}
          {/* T1937: a chevron on EVERY row read as noise down the whole menu.
              Shown on the open group (it is the "close" cue) and under the
              pointer; otherwise transparent but still laid out, so the label
              never shifts when it appears. The whole row stays the tap target. */}
          <span className={'text-2xs font-normal normal-case tracking-normal transition-opacity ' + ((isOpen || hover) ? 'opacity-35' : 'opacity-0')}
                aria-hidden="true">
            {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </span>
        </HeaderTag>

        {/* Podsekcje — jaśniejsze, mniejszy tekst */}
        {isOpen && (
          <SortableContext items={(sec.subsections ?? []).map(b => 'B:' + b.id)} strategy={verticalListSortingStrategy}>
            <div>
              {sec.subsections?.map(sub => (
                <NavSub
                  key={sub.id}
                  sub={sub}
                  sec={sec}
                  bestMatch={bestMatch}
                  C={C}
                  editMode={editMode}
                  onClose={onClose}
                  openCtx={openCtx}
                  renaming={renaming}
                  setRenaming={setRenaming}
                />
              ))}
            </div>
          </SortableContext>
        )}
      </div>
    </Fragment>
  );
}

// ── expanded-mode subsection (sortable, draggable across sections) ───────────
function NavSub({ sub, sec, bestMatch, C, editMode, onClose, openCtx, renaming, setRenaming }) {
  const canEdit = editMode && !sec.system;
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
    useSortable({ id: 'B:' + sub.id, disabled: !canEdit });
  const [hover, setHover] = useState(false);
  // Aktywna = ten wpis jest najlepszym dopasowaniem dla bieżącej ścieżki
  const active = !!bestMatch && normUrl(bestMatch.url) === normUrl(sub.url);
  const renamingThis = !!renaming && renaming.kind === 'sub' && renaming.subId === sub.id;
  const showGrip = canEdit && hover && !renamingThis;
  // T849b: greyed in place for the designer. When the whole SECTION is already
  // dimmed, the sub keeps full opacity inside it — nested opacity would multiply
  // down to unreadable.
  const pending = usePendingProposals();   // T2150 (Ś-5)
  const badgeHidden = editMode && !!sub.hidden;
  const isHidden = badgeHidden && !sec.hidden;
  const common = {
    ref: setNodeRef,
    onContextMenu: canEdit ? (e) => openCtx(e, 'sub', sec.id, sub.id) : undefined,
    title: badgeHidden ? 'Hidden — visible to you in Designer, gone in Live' : undefined,
    className: "flex items-center gap-2 pl-5 pr-3 py-1.5 text-xs transition-colors",
    style: {
      color:      active ? C.active : C.text,
      fontWeight: active ? 600 : 400,
      borderLeft: active ? `2px solid ${C.active}` : "2px solid transparent",
      marginLeft: "14px",
      position: "relative",
      transform: CSS.Transform.toString(transform),
      transition,
      opacity: isDragging ? 0.45 : (isHidden ? 0.5 : 1),
    },
    onMouseEnter: e => {
      setHover(true);
      e.currentTarget.style.background = C.hover;
      if (!active) e.currentTarget.style.color = C.text;
    },
    onMouseLeave: e => {
      setHover(false);
      e.currentTarget.style.background = "transparent";
      if (!active) e.currentTarget.style.color = C.text;
    },
  };
  const inner = (
    <>
      {showGrip && (
        <span
          {...attributes}
          {...listeners}
          onClick={e => { e.preventDefault(); e.stopPropagation(); }}
          title="Drag to move"
          className="absolute flex items-center justify-center"
          style={{ left: 2, top: '50%', transform: 'translateY(-50%)', width: 14, height: 16, cursor: 'grab', color: C.text, opacity: 0.7, touchAction: 'none' }}
        >
          <GripVertical size={12} />
        </span>
      )}
      {sub.icon && <SvgIcon id={sub.icon} size={14} className="flex-shrink-0 [&>svg]:w-3.5 [&>svg]:h-3.5" style={{ color: active ? C.active : C.text }} />}
      {renamingThis ? (
        <RenameInput
          initial={sub.label}
          onCommit={(t) => { setRenaming(null); mutateSidebar(cfg => patchSubIn(cfg, sec.id, sub.id, { label: t }), 'Sidebar: rename subsection'); }}
          onCancel={() => setRenaming(null)}
          className="flex-1 min-w-0 bg-transparent text-xs focus:outline-none border-b"
          style={{ color: C.text, borderColor: C.active }}
        />
      ) : (
        sub.label
      )}
      {sub.badge === 'aiProposals' && pending > 0 && (
        <span data-nav-badge="aiProposals" className="flex-shrink-0 text-2xs font-semibold rounded-full bg-accent text-accent-fg"
          style={{ marginLeft: 'auto', minWidth: 16, padding: '0 5px', textAlign: 'center', lineHeight: '16px' }}>{badgeText(pending)}</span>
      )}
      {badgeHidden && <EyeOff size={12} className="flex-shrink-0" style={{ marginLeft: 'auto', opacity: 0.75 }} />}
    </>
  );
  // While renaming, a plain div — an <input> inside a <Link> would navigate on
  // stray clicks and nest interactive elements.
  if (renamingThis) return <div {...common}>{inner}</div>;
  return <Link to={toPath(sub.url)} onClick={onClose} {...common}>{inner}</Link>;
}

export default function SidebarNav({ menu, open, toggle, openSection, collapsed, location, onClose, C, editMode = false }) {
  const [popup, setPopup]   = useState(null); // { id, top, subsections, label }
  const closeTimer          = useRef(null);
  const navigate            = useNavigate();
  const [ctx, setCtx]       = useState(null); // { kind, secId, subId?, x, y, contextElement }
  const [renaming, setRenaming] = useState(null); // { kind: 'sec'|'sub', secId, subId? }
  const [dragId, setDragId] = useState(null); // 'S:..' | 'B:..' while dragging
  const sensors = useDndSensors();

  const openPopup = useCallback((sec, el) => {
    clearTimeout(closeTimer.current);
    const rect = el.getBoundingClientRect();
    setPopup({ id: sec.id, top: rect.top, subsections: sec.subsections, label: sec.label });
  }, []);

  const scheduleClose = useCallback(() => {
    closeTimer.current = setTimeout(() => setPopup(null), 120);
  }, []);

  const cancelClose = useCallback(() => {
    clearTimeout(closeTimer.current);
  }, []);

  // T849: open the context menu at the cursor; warm the edit draft so the
  // clicked action commits instantly.
  const openCtx = useCallback((e, kind, secId, subId) => {
    if (!editMode) return;
    e.preventDefault();
    e.stopPropagation();
    ensureSidebarDraft().catch(() => {});
    setCtx({ kind, secId, subId, x: e.clientX, y: e.clientY, contextElement: e.currentTarget });
  }, [editMode]);

  // Leaving Designer mode drops any in-flight menu / rename state.
  useEffect(() => {
    if (!editMode) { setCtx(null); setRenaming(null); }
  }, [editMode]);

  // Every picker/dropdown closes on Escape AND on click-outside. SmartPortal
  // gives SidebarNavMenu only the second half, so the first is wired here (same
  // shape as SectionedCanvas's own right-click menu). No overlap with the rename
  // input's Escape: SidebarNavMenu closes itself (`run`) before any action runs,
  // so the menu and the rename field are never open at the same time.
  useEscapeKey(() => setCtx(null), !!ctx);

  const clientSections = menu.filter(s => !s.system);

  const ctxActions = ctx ? {
    onRename: () => setRenaming({ kind: ctx.kind, secId: ctx.secId, subId: ctx.subId }),
    onAddSub: () => {
      const id = genId();
      mutateSidebar(cfg => addSubIn(cfg, ctx.secId, { id }), 'Sidebar: add subsection')
        .then(ok => { if (ok) { openSection?.(ctx.secId); setRenaming({ kind: 'sub', secId: ctx.secId, subId: id }); } });   // T2507: a folded section has no row for the name field
    },
    // T878: plan the copy's ids BEFORE mutating, so the duplicate gets its own
    // pageId(s) and we know which source page each one must be seeded from.
    onDuplicate: () => {
      const { kind, secId, subId } = ctx;
      return ensureSidebarDraft().then(cfg => {
        const plan = kind === 'sec' ? planSectionDuplicate(cfg, secId) : planSubDuplicate(cfg, secId, subId);
        if (!plan) return false;
        return mutateSidebar(
          c => kind === 'sec' ? duplicateSectionIn(c, secId, plan) : duplicateSubIn(c, secId, subId, plan.newId),
          kind === 'sec' ? 'Sidebar: duplicate section' : 'Sidebar: duplicate subsection'
        ).then(ok => { if (ok) copyDuplicatedPages(plan.copies); return ok; });
      }).catch(() => false);
    },
    onHide: (next) => mutateSidebar(
      cfg => ctx.kind === 'sec' ? patchSectionIn(cfg, ctx.secId, { hidden: next }) : patchSubIn(cfg, ctx.secId, ctx.subId, { hidden: next }),
      next ? 'Sidebar: hide item' : 'Sidebar: show item'
    ),
    onMove: (where) => mutateSidebar(cfg => moveSectionIn(cfg, ctx.secId, where), 'Sidebar: move section'),
    onMoveSubTo: (targetSecId) => mutateSidebar(cfg => moveSubToSectionIn(cfg, ctx.subId, targetSecId), 'Sidebar: move subsection'),
    // T849c: the confirmation lives in the menu itself (second click on Delete),
    // so this fires only on an already-confirmed intent. Ctrl+Z restores it.
    // T1859: a delete that strands pages asks whether they go with the next Publish.
    onDelete: () => ensureSidebarDraft()
      .then(cfg => {
        const ids = pageIdsUnder(cfg, ctx.secId, ctx.kind === 'sec' ? null : ctx.subId);
        return askDeletePagesOnPublish(ids.length).then(yes => (yes ? ids : null));
      })
      .catch(() => null)
      .then(queue => mutateSidebar(
        cfg => ctx.kind === 'sec' ? deleteSectionIn(cfg, ctx.secId) : deleteSubIn(cfg, ctx.secId, ctx.subId),
        ctx.kind === 'sec' ? 'Sidebar: delete section' : 'Sidebar: delete subsection',
        { deletePagesOnPublish: queue }
      )),
    onOpenSetup: () => window.dispatchEvent(new CustomEvent('edablo:open-sidebar-setup')),
  } : null;

  // T1752 S5: the designer arrives here from the Start screen; a nav that says
  // nothing at that moment reads as a panel that lost its pages.
  const emptyNav = editMode && menu.length === 0;
  const sectionNodes = emptyNav
    ? [<EmptySidebarNav key="empty" onOpenSetup={() => window.dispatchEvent(new CustomEvent('edablo:open-sidebar-setup'))} />]
    : menu.map(sec => {
    const bestMatch = findBestMatch(sec.subsections, location.pathname);
    const isActive  = !!bestMatch;
    if (collapsed) {
      return (
        <Fragment key={sec.id}>
          {sec.system && <div style={{ borderTop: `1px solid ${C.border}`, margin: '4px 0' }} />}
          <button
          title={sec.label}
          data-nav-id={sec.id}
          className="w-full flex items-center justify-center transition-colors"
          style={{ height: ROW_H, color: isActive ? C.active : C.text, opacity: (editMode && sec.hidden) ? 0.5 : 1 }}
          onClick={() => { const s0 = sec.subsections?.[0]; if (s0?.url) navigate(toPath(s0.url)); }}
          onContextMenu={editMode && !sec.system ? (e) => openCtx(e, 'sec', sec.id) : undefined}
          onMouseEnter={e => openPopup(sec, e.currentTarget)}
          onMouseLeave={scheduleClose}
        >
          {/* Aktywna ikona ma zaokrąglone tło */}
          <SvgIcon
            id={sec.icon}
            size={16}
            className="flex items-center justify-center [&>svg]:w-4 [&>svg]:h-4 transition-all"
            style={{
              width: 26, height: 26,
              borderRadius: 'calc(8px * var(--radius-factor, 1))',
              background: isActive ? `${C.active}22` : "transparent",
              color:  isActive ? C.active : C.text,
            }}
          />
        </button>
        </Fragment>
      );
    }

    // ── Tryb rozwinięty: sekcja + podsekcje ───────────────
    return (
      <NavSection
        key={sec.id}
        sec={sec}
        open={open}
        toggle={toggle}
        location={location}
        onClose={onClose}
        C={C}
        editMode={editMode}
        dragId={dragId}
        openCtx={openCtx}
        renaming={renaming}
        setRenaming={setRenaming}
        navigate={navigate}
      />
    );
  });

  const onDragStart = (e) => {
    setDragId(String(e.active.id));
    setCtx(null);
    ensureSidebarDraft().catch(() => {});
  };
  const onDragEnd = (e) => {
    setDragId(null);
    const { active, over } = e;
    if (!over || !editMode) return;
    mutateSidebar(cfg => resolveDragEnd(cfg, String(active.id), String(over.id)), 'Sidebar: reorder');
  };

  return (
    <div className="flex-1 overflow-y-auto py-1 overflow-x-hidden relative">
      {collapsed ? sectionNodes : (
        // DndContext is ALWAYS mounted in expanded mode (cheap, inert): the
        // NavSection/NavSub sortables need the context to exist, and drags can
        // only start from the edit-mode grips anyway.
        <DndContext
          sensors={sensors}
          collisionDetection={closestCenter}
          onDragStart={onDragStart}
          onDragCancel={() => setDragId(null)}
          onDragEnd={onDragEnd}
        >
          <SortableContext items={clientSections.map(s => 'S:' + s.id)} strategy={verticalListSortingStrategy}>
            {sectionNodes}
          </SortableContext>
        </DndContext>
      )}

      {/* Pływający panel w trybie zwiniętym — delikatny odcień pomarańczowego */}
      {collapsed && popup && (
        <div
          className="fixed z-50 rounded-xl shadow-menu border py-1.5 min-w-[160px]"
          style={{
            left:        60,
            top:         popup.top,
            // T756: opaque base + tenant tint layered on top. --accent-bg is an
            // opaque hex in light (#fff7ed), but in dark accentTheme.js overwrites
            // it on :root with sidebarColorSectionDark() = rgba(...,0.12) - a
            // section / widget-frame tint, NOT a surface - which left this floating
            // panel see-through over the page. --popover is the surface token (and
            // follows the dark tones + the light "soft" variant); the gradient
            // paints the tint over it, so light renders exactly as before.
            // T957: ...unless the sidebar itself is on the dark tone, in which case
            // the surface token is the WRONG surface -- it follows the app theme, so
            // a navy sidebar in light mode grew a white flyout hanging off it. The
            // panel is chrome belonging to the sidebar, not to the page, so on the
            // dark tone it paints from the sidebar's own background. The tint layer
            // is dropped there too: --accent-bg is derived for light surfaces and
            // only muddies a deep one.
            backgroundColor: C.tone === 'dark' ? C.bg : "var(--popover)",
            backgroundImage: C.tone === 'dark' ? "none" : "linear-gradient(var(--accent-bg), var(--accent-bg))",
            borderColor: C.border,
          }}
          onMouseEnter={cancelClose}
          onMouseLeave={scheduleClose}
        >
          <p className="px-3 pb-1 text-2xs font-semibold tracking-wide"
             style={{ color: C.active }}>
            {popup.label}
          </p>
          {(() => {
            const popupBest = findBestMatch(popup.subsections, location.pathname);
            return popup.subsections?.map(sub => {
            const active = !!popupBest && normUrl(popupBest.url) === normUrl(sub.url);
            return (
              <Link
                key={sub.id}
                to={toPath(sub.url)}
                onClick={() => { setPopup(null); onClose?.(); }}
                className="flex items-center gap-2 px-3 py-1.5 text-xs transition-colors"
                style={{
                  color:      active ? C.active : C.text,
                  fontWeight: active ? 600 : 400,
                  background: active ? `${C.active}15` : "transparent",
                  opacity: (editMode && sub.hidden) ? 0.5 : 1,
                }}
                onMouseEnter={e => e.currentTarget.style.background = C.hover}
                onMouseLeave={e => e.currentTarget.style.background = active ? `${C.active}15` : "transparent"}
              >
                {sub.icon && <SvgIcon id={sub.icon} size={14} className="flex-shrink-0 [&>svg]:w-3.5 [&>svg]:h-3.5" style={{ color: active ? C.active : C.text }} />}
                {sub.label}
              </Link>
            );
          });
          })()}
        </div>
      )}

      {/* T849: right-click menu (designer only) */}
      {editMode && ctx && (
        <SidebarNavMenu
          ctx={ctx}
          sections={clientSections}
          onClose={() => setCtx(null)}
          actions={ctxActions}
        />
      )}
    </div>
  );
}
