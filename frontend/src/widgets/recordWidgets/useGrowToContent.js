// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/useGrowToContent.js -- T2396
// A strip of buttons or stages is one line on a desktop and three on a phone, while the
// grid height the designer gave it stays the same -- so the last buttons were cut off.
// This reports the rows the content needs, and only ever ABOVE the designer's height:
// a layout that already fits is not touched.
import { useEffect, useRef } from 'react';
import { ROW_HEIGHT, MARGIN } from '../../constants';

/** @param report  ctx.setHeightOverride (null = nothing to report to)
 *  @param gridH   the height the designer stored, in grid rows; null switches this off */
export function useGrowToContent(report, gridH) {
  const ref = useRef(null);
  const reportRef = useRef(report);
  useEffect(() => { reportRef.current = report; });
  useEffect(() => {
    const el = ref.current;
    if (!el || gridH == null || !reportRef.current) return undefined;
    const measure = () => {
      const rows = Math.ceil((el.offsetHeight + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]));
      reportRef.current?.(rows > gridH ? rows : null);
    };
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    measure();
    return () => ro.disconnect();
  }, [gridH]);
  return ref;
}
