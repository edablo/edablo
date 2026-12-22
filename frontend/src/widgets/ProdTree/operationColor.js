// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/operationColor.js -- T2243: the colour an operation is drawn in.
// Its own file because TWO chunks need it: the lazy widget and the setup panel,
// and the panel importing the widget would pull the whole renderer out of its chunk.
import { CATEGORICAL_PALETTE, categoricalTone } from '../../utils/categoricalColors';

export const PROD_TREE_START_DEPTH = 1;

/** A hand-picked hex wins; otherwise the operation's slot in the categorical palette. */
export function operationColor(op) {
  if (op && typeof op.color === 'string' && op.color) return categoricalTone(op.color);
  const n = CATEGORICAL_PALETTE.length;
  return CATEGORICAL_PALETTE[(((op && Number(op.hue)) || 0) % n + n) % n];
}
