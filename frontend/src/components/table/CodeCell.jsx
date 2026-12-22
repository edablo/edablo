// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useState } from 'react';
import { getCode } from '../../api/codes';

/**
 * T1530 S1: a table cell that draws its value as a code.
 *
 * Three states, deliberately distinguishable -- a blank square is the one answer
 * this cell must never give, because "empty value", "still loading" and "could
 * not be drawn" look identical as an empty box and mean three different things
 * to whoever is holding the scanner.
 *
 * Size comes from the row height the reader already chose (S/M/L/XL sets the
 * cell box); the image fills it and keeps its aspect. A code drawn larger than
 * its box would be cropped, and a cropped QR is not a slightly worse QR -- it is
 * an unreadable one.
 */
export default function CodeCell({ text, kind = 'qr', size = 44 }) {
  const value = text == null ? '' : String(text);
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    let alive = true;
    if (!value.trim()) { setState({ empty: true }); return undefined; }
    setState({ loading: true });
    getCode(value, kind).then((a) => { if (alive) setState(a); });
    // Cancellation is by IGNORING a late answer, not by aborting the request:
    // the request is shared by every cell holding the same value, so one
    // unmounting cell must not cancel the drawing the others are waiting for.
    return () => { alive = false; };
  }, [value, kind]);

  if (state.empty) return null;
  if (state.loading) {
    return <span className="inline-block rounded-lg bg-surface-2" style={{ width: size, height: size }} aria-hidden="true" />;
  }
  if (state.error) {
    // The reason travels in the tooltip rather than the cell: the column is
    // narrow, and a wall of red text per row hides the rows that DID draw.
    return <span className="text-2xs text-fg-faint" title={state.error}>—</span>;
  }
  // A 1-D symbol is WIDE, and forcing it into the square a QR wants squeezes the
  // bars until a scanner cannot separate them -- the same failure as a cropped QR,
  // arriving as "the printout scans and the screen does not". So the box fixes the
  // HEIGHT (the row height the reader chose) and lets the width follow the symbol.
  const square = kind === 'qr';
  return <img src={state.uri} alt={value} title={value}
              width={square ? size : undefined} height={size}
              style={{ display: 'block', imageRendering: 'pixelated', background: '#ffffff', padding: 3, boxSizing: 'border-box',   /* T2396: a scanner needs a light quiet zone, dark mode has none; edablo-lint-allow-literal (the symbol's paper) */
                       width: square ? size : 'auto', maxWidth: '100%' }} />;
}
