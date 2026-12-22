// SPDX-License-Identifier: AGPL-3.0-or-later
// context/RecordModalStack.jsx
// E1 S2 -- nesting depth for record-detail modals.
//
// RecordHostStack opens record modals as a flat sibling stack (every
// `edablo:open-record` is a global window event, so modals are not nested in the
// React tree). Each modal still needs to know how deep it is so it can shrink
// 10px per side per level (the parent peeks out behind it). RecordLayoutModal
// receives its depth as a prop (authoritative, from the stack index) and also
// publishes it here so descendant record-bound widgets (linked/tabs, S4/S5)
// that open further records know their current nesting depth.
//
// PUBLISHED VALUE IS 1-BASED (RecordDetailBody provides depth+1; RecordHostStack
// additionally wraps EVERY overlay -- record modal, flat drawer, stat/chart
// drill panel -- in a provider with its stack index + 1, T250):
//   0     = not inside any overlay surface (page chrome / page lists / search).
//   k >= 1 = rendered inside the overlay at stack index k-1.
// RecordHostStack uses the stamped `sourceDepth` for LEVEL-BASED stacking
// (T250): an open from depth k truncates the stack to k entries and appends,
// so each level holds at most one child overlay and only clicks from inside a
// child nest deeper.
// The 0-based stack index used for the 10px shrink is the modal's `depth` PROP,
// which is separate from this context value.

import { createContext, useContext } from 'react';

// CROSS-CHUNK SINGLETON. ViewRouter (hence every view widget: Table, ListView,
// Gallery, ...) is loaded via React.lazy, so Rollup can emit its subtree into a
// separate chunk that carries its OWN copy of this module. A duplicated module
// would call createContext() a second time, producing a DISTINCT context object;
// the Provider (eager, in RecordDetailBody) and the consumer (lazy, in a view
// widget's useRowOps / useOpenRecord) would then reference different contexts and
// the consumer would always read the default 0 -- making the record-nesting
// depth invisible to exactly the widgets that open nested records. Pinning the
// context on globalThis guarantees one shared object across all chunk copies.
const RecordModalStackContext =
  globalThis.__edabloRecordModalStackCtx
  || (globalThis.__edabloRecordModalStackCtx = createContext(0));

export const RecordModalStackProvider = RecordModalStackContext.Provider;
export const useRecordModalDepth = () => useContext(RecordModalStackContext);
