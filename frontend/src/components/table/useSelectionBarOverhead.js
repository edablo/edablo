// SPDX-License-Identifier: AGPL-3.0-or-later
// T2034: the row-selection bar renders BELOW the grid card, outside it. The card
// is height:100% and the bar (sticky, bottom:0) used to lie OVER the card's last
// ~40px -- on the last row, the very row just ticked. Two halves, both here:
//  - cardHeight: the card makes room, calc(100% - bar), so the bar sits under it;
//  - the bar's height joins the toolbar's in the overhead the grid reports, so an
//    Auto/capped widget grows by the bar and the table keeps its size.
// Where the widget cannot grow (full-bleed, fixed height) the card shrinks and
// SelectionBar keeps a scroll box that sat at the bottom at the bottom.
import { useRef, useState, useCallback } from 'react';

export default function useSelectionBarOverhead(onOverheadChange) {
  const cbRef = useRef(onOverheadChange);
  cbRef.current = onOverheadChange;
  const toolbarH = useRef(0);
  const barH = useRef(0);
  const [barHeight, setBarHeight] = useState(0);
  const report = useCallback(() => {
    if (cbRef.current) cbRef.current(toolbarH.current + barH.current);
  }, []);
  const onToolbarHeight = useCallback((h) => { toolbarH.current = h; report(); }, [report]);
  const onSelectionBarHeight = useCallback((h) => {
    if (h === barH.current) return;
    barH.current = h;
    setBarHeight(h);
    report();
  }, [report]);
  return {
    // null keeps useTablePanels' "no reporter, no observer" path when the grid
    // is mounted without a height consumer (Raw Data, record layouts).
    onOverheadChange: onOverheadChange ? onToolbarHeight : null,
    onSelectionBarHeight,
    cardHeight: barHeight > 0 ? `calc(100% - ${barHeight}px)` : '100%',
  };
}
