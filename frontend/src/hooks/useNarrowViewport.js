// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useNarrowViewport.js
// T39 S2: single source of truth for the "narrow" breakpoint (below Tailwind
// `md`, i.e. max-width 767px). Use it ONLY where the render LOGIC changes
// (stack mode, full-screen sheets) -- pure styling belongs in `md:` Tailwind
// classes, not in JS. Matches the LAYOUT viewport: on real devices it fires
// only once the viewport meta is switched to device-width (?mobile=1 opt-in
// today, default flip in T39 S6); in a narrowed desktop window it fires now.
import { useEffect, useState } from 'react';

const QUERY = '(max-width: 767px)';

// One read, for the start value of a state (T2192); a render that must follow the width uses the hook.
export const isNarrowViewport = () => typeof window !== 'undefined' && window.matchMedia(QUERY).matches;

export default function useNarrowViewport() {
  const [narrow, setNarrow] = useState(isNarrowViewport);
  useEffect(() => {
    const mq = window.matchMedia(QUERY);
    const onChange = (e) => setNarrow(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  return narrow;
}
