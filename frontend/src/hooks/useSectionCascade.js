// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSectionCascade.js
// T1142: the page-level cache of "what is each section's user-filter layer
// currently narrowing to", so the canvas can cascade it to the section's data
// widgets.
//
// It holds NO filter logic, no defaults, no persistence and no role gate -- all
// of that lives in useUserFilters (via useActiveUserTab + useVisibleUserFilters),
// mounted by the section HEADER. That is the whole point of T1142: the section
// used to carry a private, poorer copy of those rules (hooks/useSectionFilters,
// retired here).
//
// Why the header owns the state and this file is only a mailbox: SectionedCanvas
// renders its sections inside a map, where a hook cannot be called per section.
// SectionHeader is the one PER-SECTION component on the runtime path, so the
// hook lives there and reports its derived layers up.
//
// The equality bail is load-bearing, not an optimisation. The reporter runs in
// an effect on every header render; without the bail each report would set
// state, re-render the header, and report again.

import { useState, useRef, useCallback } from 'react';

const EMPTY = {};

export default function useSectionCascade() {
  const [sectionFilterResults, setResults] = useState(EMPTY);
  const seen = useRef({});

  const reportSectionFilters = useCallback((sectionId, result) => {
    if (!sectionId) return;
    const key = JSON.stringify(result ?? null);
    if (seen.current[sectionId] === key) return;
    seen.current[sectionId] = key;
    setResults((prev) => ({ ...prev, [sectionId]: result }));
  }, []);

  return { sectionFilterResults, reportSectionFilters };
}
