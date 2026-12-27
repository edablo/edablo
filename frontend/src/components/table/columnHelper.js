// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/columnHelper.js -- T2647: apart from columnHelpers.jsx, because the
// formatters there are used all over the app and this one line brings the table library.
import { createColumnHelper } from '@tanstack/react-table';

export const ch = createColumnHelper();
