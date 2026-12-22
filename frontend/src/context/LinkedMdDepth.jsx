// SPDX-License-Identifier: AGPL-3.0-or-later
// context/LinkedMdDepth.jsx
// T962 -- nesting depth of the LINKED master-detail shell, distinct from the
// record-modal depth (RecordModalStack): a linked widget inside a first-level
// record modal already reads modal depth 1, yet a master-detail view is
// perfectly legal there. What must NOT happen is master detail INSIDE the
// record pane another linked master detail renders -- layout A -> linked MD ->
// RecordDetailPane(B) -> linked MD -> ... would recurse until the layouts
// stop referencing each other. So the MD shell provides depth+1 around its
// right pane, and LinkedMasterDetail at depth >= 1 renders the plain left
// list full-width instead of another shell (T250 depth-stamp precedent).
//
// CROSS-CHUNK SINGLETON (same reasoning as RecordModalStack): the provider
// lives in the React.lazy master-detail chunk while consumers (the next
// LinkedMasterDetail instance) may be evaluated from another chunk copy of
// this module. Two createContext() calls would give the consumer the default 0
// forever -- the cap would silently vanish. Pinning on globalThis guarantees
// one shared context object across all chunk copies.

import { createContext, useContext } from 'react';

const LinkedMdDepthContext =
  globalThis.__edabloLinkedMdDepthCtx
  || (globalThis.__edabloLinkedMdDepthCtx = createContext(0));

export const LinkedMdDepthProvider = LinkedMdDepthContext.Provider;
export const useLinkedMdDepth = () => useContext(LinkedMdDepthContext);
