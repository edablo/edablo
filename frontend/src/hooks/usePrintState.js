// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/usePrintState.js
// T45 S6 -- one line per view: publish what this widget is CURRENTLY showing, so a
// page/record PDF can re-render it server-side in the same shape.
//
// The getter is held in a ref and re-assigned on every render, so it always closes
// over the CURRENT filters / sort / search / cursor. Registering the getter itself
// (rather than a snapshot) is the whole point: print time can be minutes after mount,
// and a snapshot captured at registration would print a stale board.
import { useEffect, useRef } from 'react';
import { registerPrintState } from '../state/printRegistry';

export default function usePrintState(widgetId, build) {
  const ref = useRef(build);
  ref.current = build;
  useEffect(() => {
    if (!widgetId) return undefined;
    return registerPrintState(widgetId, () => (ref.current ? ref.current() : null));
  }, [widgetId]);
}
