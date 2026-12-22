// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/constants.js
// Shared constants for the Table widget sub-components.
export const USER_GROUP_UNSET = 'UNSET';
// T1913: narrowest a user can drag a data column. TanStack's default is 20px,
// which folds a header into single letters; at 64px the type icon, ~5 chars
// and the ellipsis still fit. Ghost/group columns opt out with minSize:0.
// T1941 (the maintainer 2026-10-20): 64 -> 40. A one-PDF attachment column ("Faktura")
// is an icon, and 64px wasted most of it; headers wrap (T1913 follow-up), so
// a narrow header still reads. 40 = the thumbnail plus cell padding.
const MIN_COL_WIDTH = 40;
// Module-scoped: a fresh object per render would be a new useTable option identity.
export const TABLE_DEFAULT_COLUMN = { minSize: MIN_COL_WIDTH };
