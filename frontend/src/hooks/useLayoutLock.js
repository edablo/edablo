// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLayoutLock.js
// T998 S4: "is the Designer layout locked right now?", answered the same way
// everywhere.
//
// The lock first shipped as a prop threaded from InterfacePage down to
// SectionedCanvas and on to InterfaceCanvas. That covered the PAGE canvas and
// nothing else -- and the canvases that mattered to the maintainer were the ones inside a
// record card, mounted by RecordLayoutDesigner / RecordLayoutEngine, which build
// their own SectionedCanvas and InterfaceCanvas and never saw the prop. The
// symptom was exact and misleading: the badge (drawn by the page canvas) said
// "Layout locked" while a section in the record card below it dragged happily.
//
// A prop that must be repeated at every mount point is a prop that will be
// forgotten at the next one -- there are seven such mount points today. So the
// state is read at the point of USE instead of being handed down: any canvas
// calls this hook and is locked correctly, including canvases nobody has written
// yet. Same reasoning as utils/roles.js: one derivation, no copies to keep in
// sync.
//
// Storage seeds the initial value and the event carries live changes, because
// the toggle (Topbar) and the readers sit in different subtrees with no common
// ancestor worth threading through. Reading storage on mount rather than waiting
// for the event also survives a reload, which on a phone is routine.
import { useEffect, useState } from 'react';
import { readRaw, LAYOUT_LOCK_KEY } from '../utils/storage';

export default function useLayoutLock() {
  const [locked, setLocked] = useState(() => readRaw(LAYOUT_LOCK_KEY) === '1');
  useEffect(() => {
    const h = (e) => setLocked(!!e?.detail?.active);
    window.addEventListener('edablo:lock-layout', h);
    return () => window.removeEventListener('edablo:lock-layout', h);
  }, []);
  return locked;
}
