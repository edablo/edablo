// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarNavMenu.jsx — T849: right-click menu for the in-place
// sidebar editor. One component, two variants (section / subsection). Pure
// presentation — every action is a callback; SidebarNav owns the mutations.
// Anchored at the cursor through the same floating-ui virtual-element pattern
// SectionedCanvas uses for its section context menu.
import { useState, useEffect } from 'react';
import SmartPortal from './SmartPortal';
import ConfirmDelete from './ConfirmDelete';
import { MenuSurface, MenuItem, MenuSeparator } from './MenuPrimitives';
import {
  Pencil, Plus, Copy, Eye, EyeOff,
  ArrowUp, ArrowDown, ArrowUpToLine, ArrowDownToLine,
  CornerDownRight, Settings2, ChevronRight,
} from 'lucide-react';

// T960: this row used to be a local copy of ViewTabs' -- same className, two
// files. Kept as a thin alias so the call sites below stay readable.
function Item({ icon, label, onClick, disabled }) {
  return <MenuItem icon={icon} onClick={onClick} disabled={disabled}>{label}</MenuItem>;
}

const Sep = MenuSeparator;

// ctx: { kind: 'sec'|'sub', secId, subId?, x, y, contextElement }
// sections: VISIBLE non-system client sections (display order) — drives the
// move-disabled edges and the "Move to section" target list.
export default function SidebarNavMenu({ ctx, sections, onClose, actions }) {
  const [moveOpen, setMoveOpen] = useState(false);
  const targetKey = ctx ? `${ctx.kind}:${ctx.secId}:${ctx.subId || ''}` : '';
  useEffect(() => { setMoveOpen(false); }, [targetKey]);
  if (!ctx || !actions) return null;
  const { kind, secId } = ctx;
  const idx = sections.findIndex(s => s.id === secId);
  const last = sections.length - 1;
  // T849b: hidden items are rendered greyed in place, so the same entry has to
  // work both ways — Hide on a visible item, Show on a hidden one.
  const secObj = sections[idx];
  const target = kind === 'sec' ? secObj : (secObj?.subsections || []).find(b => b.id === ctx.subId);
  const isHidden = !!target?.hidden;
  const subCount = kind === 'sec' ? (secObj?.subsections?.length || 0) : 0;
  // The row itself stays the shared widget-menu control (Delete -> "Click again
  // to confirm"); the consequence for a section with children rides in the
  // tooltip so the wording never drifts from the widget menu.
  const deleteTitle = subCount > 0
    ? `Deletes this section and its ${subCount} subsection${subCount === 1 ? '' : 's'} (Ctrl+Z restores it)`
    : undefined;
  const anchor = {
    getBoundingClientRect: () => ({
      width: 0, height: 0, x: ctx.x, y: ctx.y,
      top: ctx.y, left: ctx.x, right: ctx.x, bottom: ctx.y,
    }),
    contextElement: ctx.contextElement,
  };
  const run = (fn, ...args) => () => { onClose(); fn && fn(...args); };
  return (
    <SmartPortal anchor={anchor} placement="bottom-start" onClose={onClose} zIndex={9999}>
      <MenuSurface className="min-w-[190px]">
        <Item icon={Pencil} label="Rename" onClick={run(actions.onRename)} />
        {kind === 'sec' && <Item icon={Plus} label="Add subsection" onClick={run(actions.onAddSub)} />}
        <Item icon={Copy} label="Duplicate" onClick={run(actions.onDuplicate)} />
        <Sep />
        {kind === 'sec' ? (
          <>
            <Item icon={ArrowUp} label="Move up" disabled={idx <= 0} onClick={run(actions.onMove, -1)} />
            <Item icon={ArrowDown} label="Move down" disabled={idx < 0 || idx >= last} onClick={run(actions.onMove, 1)} />
            <Item icon={ArrowUpToLine} label="Move to top" disabled={idx <= 0} onClick={run(actions.onMove, 'top')} />
            <Item icon={ArrowDownToLine} label="Move to bottom" disabled={idx < 0 || idx >= last} onClick={run(actions.onMove, 'bottom')} />
          </>
        ) : (
          <>
            <MenuItem
              icon={CornerDownRight}
              onClick={() => setMoveOpen(o => !o)}
              right={<ChevronRight size={12} className={'transition-transform ' + (moveOpen ? 'rotate-90' : '')} />}
            >
              Move to section
            </MenuItem>
            {moveOpen && sections.filter(s => s.id !== secId).map(s => (
              <MenuItem key={s.id} indent onClick={run(actions.onMoveSubTo, s.id)}>
                {s.label || s.id}
              </MenuItem>
            ))}
          </>
        )}
        <Sep />
        <Item icon={isHidden ? Eye : EyeOff} label={isHidden ? 'Show' : 'Hide'} onClick={run(actions.onHide, !isHidden)} />
        <ConfirmDelete
          resetKey={targetKey}
          title={deleteTitle}
          onConfirm={() => { onClose(); actions.onDelete(); }}
          className="text-xs" style={{ gap: 8 }}
        />
        {kind === 'sec' && (
          <>
            <Sep />
            <Item icon={Settings2} label="Open in Setup" onClick={run(actions.onOpenSetup)} />
          </>
        )}
      </MenuSurface>
    </SmartPortal>
  );
}
