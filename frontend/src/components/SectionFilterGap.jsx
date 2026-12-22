// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SectionFilterGap.jsx
// T2168: the mark on a widget that an ACTIVE section link filter does not reach.
//
// A section dropdown on a link field may filter widgets of several tables. The
// condition under which the maintainer let go of "one table per section" (D1, T1142) is
// that the reader can SEE what is filtered: a tile that keeps its full number
// next to tiles that just narrowed must say so itself. No active link filter,
// or a widget the filter reaches -> nothing is drawn.
import { FilterX } from 'lucide-react';

export default function SectionFilterGap({ labels }) {
  if (!Array.isArray(labels) || labels.length === 0) return null;
  const tip = 'Not narrowed by the section filter: ' + labels.join(', ')
    + '. This widget reads a table that is not linked to it.';
  return (
    <span data-section-filter-gap title={tip} aria-label={tip}
      className="absolute top-1 right-1 z-10 inline-flex items-center justify-center w-5 h-5 rounded-lg bg-surface-2 text-fg-faint border border-line print:hidden">
      <FilterX size={12} />
    </span>
  );
}
