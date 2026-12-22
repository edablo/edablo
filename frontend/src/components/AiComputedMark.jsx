// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiComputedMark.jsx -- the "this value came from an AI" cue (T1175).
//
// One component for both places a user looks at a value (grid cell, record
// field), because "two places, one truth" is the point: a marker that appears
// in the table and not in the record detail teaches the user to distrust it.
//
// Deliberately quiet. It sits on a value the user did not type, so it has to be
// findable without competing with the data: 12 px is the T956 size for a marker
// INSIDE a cell or chip, and --fg-faint is the ink for a cue rather than
// content. No background, no border, no badge -- a dense grid with a dozen
// AI-filled cells must still read as a grid.
import { Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { isAiComputed, subscribe } from '../state/aiProvenance';

/** Re-render this cell when the provenance store changes (an AI fill landed, or
 *  the user typed over a marked value). */
export function useAiComputed(tableId, rowId, colId) {
  const [, bump] = useState(0);
  useEffect(() => subscribe(() => bump((n) => n + 1)), []);
  return isAiComputed(tableId, rowId, colId);
}

export default function AiComputedMark({ size = 12, className = '' }) {
  return (
    <Sparkles
      size={size}
      aria-label="AI computed"
      className={'text-fg-faint shrink-0 ' + className}
      style={{ pointerEvents: 'none' }}
    />
  );
}
