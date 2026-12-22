// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DroppedFilterMarker.jsx -- T2301: one small warning icon on a widget
// whose filter had a condition the server could not apply, so the widget shows
// MORE than its saved filter asks for. Fed by state/droppedConditions (every
// data read reports there). One marker per widget, never a toast: it stays while
// the drop is real and disappears on the first read that builds the filter whole.
//
// Who reads what: a designer (owner included -- /me resolves owner => designer)
// gets the field, operator and reason, because they can fix the filter; anyone
// else gets one sentence, because a field id and an operator name mean nothing
// to them and they cannot act on them anyway.
import { useSyncExternalStore } from 'react';
import { TriangleAlert } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { canDesign } from '../utils/roles';
import { getDropped, subscribeDropped } from '../state/droppedConditions';

export function droppedTooltip(drops, detailed) {
  if (!drops.length) return '';
  const head = 'Some filter conditions could not be applied, so this shows more than the filter asks for.';
  if (!detailed) return head;
  const lines = drops.map((d) => `• ${d.name || d.field} — ${d.operator}: ${d.reason}`);
  return `${head}\nSkipped:\n${lines.join('\n')}`;
}

export default function DroppedFilterMarker({ widgetId }) {
  const drops = useSyncExternalStore(subscribeDropped, () => getDropped(widgetId));
  const auth = useAuth();
  if (!drops.length) return null;
  const tip = droppedTooltip(drops, canDesign(auth?.user));
  return (
    <span
      role="img"
      aria-label={tip}
      title={tip}
      data-testid="dropped-filter-marker"
      className="absolute bottom-1 right-1 z-30 inline-flex items-center justify-center rounded-full bg-warn-bg border border-warn-line text-warn p-0.5 cursor-help"
      style={{ pointerEvents: 'auto' }}
    >
      <TriangleAlert size={12} aria-hidden="true" />
    </span>
  );
}
