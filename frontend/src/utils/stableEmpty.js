// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/stableEmpty.js -- T1404
// ---------------------------------------------------------------------------
// Stable empty defaults for CONFIG DESTRUCTURING.
//
// `const { userTabs = [] } = config` mints a NEW array on every render whenever
// the key is absent. A reference-keyed `useMemo` then never hits, anything
// derived from it is new each time, and if that derived value sits in an
// effect's dependency list the effect re-runs forever. Measured on the beta,
// 2026-09-05, requests in nine seconds: Tree 4154, Scheduler 3904, Matrix 3410,
// against 55-84 on pages without that layer. The console filled with
// ERR_INSUFFICIENT_RESOURCES. See KL-699.
//
// The cruel part is which widgets it hits hardest: the ones with the feature
// NOT configured, because that is exactly when the default is used.
//
// Frozen so a caller cannot mutate the shared instance into a surprise.
//
// USE THESE as the default in the destructuring -- do not patch each dependency
// array instead. Fixing it at the source is one line per widget and cannot be
// half-applied; patching deps has to be repeated for every derived value and is
// silently wrong the moment someone adds another one.
export const EMPTY_LIST = Object.freeze([]);
export const EMPTY_OBJECT = Object.freeze({});
