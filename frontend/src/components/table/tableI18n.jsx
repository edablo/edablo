// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/tableI18n.jsx — one useTranslation per GRID, not per CELL (T1207).
//
// Measured on `northwind` Raw Data over BOM (234 fields, 4351 rows), 5 profiling runs
// on 2026-08-27: inside the longest contiguous busy block (665-925 ms), the
// single hottest application frame was react-i18next's internal useTranslation
// memo -- 45-147 ms per run, and 860 of its 1077 ms across the five runs entered
// through EditableCell. That is the cost of asking for a translator once per
// rendered cell: useTranslation is not a lookup, it builds a fixed-T and clones
// property descriptors, and a wide grid renders thousands of cells per pass.
//
// The grid asks once and hands the answer down through context.
import { createContext, useContext } from 'react';
import i18next from 'i18next';
import { useTranslation } from 'react-i18next';

export const TableTContext = createContext(null);

export function TableTProvider({ children }) {
  const { t } = useTranslation('table');
  return <TableTContext.Provider value={t}>{children}</TableTContext.Provider>;
}

// The cells read it with one cheap useContext. No wrapper component, and no
// fallback branch, because there is nothing to fall back FROM: EditableCell,
// CheckboxCell and LinkedRecordCell are rendered -- and imported -- by exactly
// one file, TableBody, which is the provider. Verified by looking for the JSX
// usage, not for the names: an earlier version of this file carried a
// withTableT() wrapper justified by "four hosts render these cells outside a
// grid", and those four hosts turned out to merely MENTION the names in
// imports or comments. The wrapper cost 108-170 ms per load on BOM to guard a
// case that does not exist (KL-482: a name scan answers a different question
// than a usage scan).
//
// The i18next default keeps a cell from throwing if some future host renders
// one without a provider. It is a real translator, just not a reactive one --
// so if that ever happens, the fix is to add a provider, not to lean on this.
export function useTableT() {
  return useContext(TableTContext) ?? i18next.getFixedT(null, 'table');
}
