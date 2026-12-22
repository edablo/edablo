// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/DropGhost.jsx (T2483)
import { useDroppable } from '@dnd-kit/core';

// The placeholder card at the drop position. Droppable itself, so the pointer
// resting on it still counts as "inside the column body" for dnd-kit's
// auto-scroll of a long column.
export default function DropGhost({ ock, height }) {
  const { setNodeRef } = useDroppable({ id: 'ph:' + ock });
  return <div ref={setNodeRef} data-knb-ghost style={{ height }} aria-hidden="true"
    className="shrink-0 rounded-lg border-2 border-dashed border-accent/50 bg-accent-tint/10" />;
}
