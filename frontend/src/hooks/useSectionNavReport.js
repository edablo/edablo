// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSectionNavReport.js — T1928: the record's pinned section bar lists
// only the sections the record actually shows.
//
// THE REPORT (the maintainer 2026-10-19): an invoice's top bar offered "Duplikat" while
// the Duplikat section was hidden by its visibility condition. RecordDetailBody
// draws the pinned bar for sections layouts and filtered it by ROLE only (T238);
// the condition (header.visibleWhen, T1073 -- incl. the server verdict and the
// async stat arm) is evaluated in RecordLayoutEngine, whose own correct bar is
// the one switched off (hideSectionNav). Two lists, one of them wrong.
//
// THE FIX: one answer, the engine's. It reports the ids of the titled sections
// it renders (visibleSections: everything sectionCondition does not 'hide'; a
// 'collapse' section is on screen, folded, so its chip stays). The body filters
// its bar by that report.
//
// TIMING: the engine reports only once the record is in, and the body shows no
// bar until the first report -- otherwise a section the condition is about to
// hide would flash a chip first (the same reason T1081 renders a pending stat
// section as nothing).
import { useEffect, useMemo, useState } from 'react';

/** Engine side: tell the host which titled sections are rendered for this record. */
export function useReportNavSections(onNavSections, record, navSections) {
  const key = record ? navSections.map(s => s.id).join('|') : null;
  useEffect(() => {
    if (onNavSections && key !== null) onNavSections(key ? key.split('|') : []);
  }, [key]);   // eslint-disable-line react-hooks/exhaustive-deps
}

/** Host side: [the nav entries the engine reported as shown, the setter to hand it]. */
export function useEngineNavFilter(navSections) {
  const [ids, setIds] = useState(null);
  const shown = useMemo(() => (ids ? navSections.filter(s => ids.includes(s.id)) : []), [navSections, ids]);
  return [shown, setIds];
}
