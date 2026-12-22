// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/SortableRow.jsx
// Draggable row wrapper shared by SortPanel and GroupPanel (dnd-kit sortable).
import { useSortable } from '@dnd-kit/sortable';

export default function SortableRow({ id, children }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = {
    transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined,
    transition,
    opacity: isDragging ? 0.4 : 1,
  };
  return (
    <div ref={setNodeRef} style={style} {...attributes}>
      {children(listeners)}
    </div>
  );
}
