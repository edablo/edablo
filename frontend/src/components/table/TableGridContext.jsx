// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/components/table/TableGridContext.jsx  (T1479 slice 2)
// The values TableGrid hands to its modal layer.
//
// `<TableGridModals>` was receiving 112 props, listed one per line at the call
// site and again in its signature -- 224 lines whose only job was to carry a
// name across one boundary. The cost is not the lines: it is that adding one
// value meant editing both lists, so nobody added one, and the modal layer
// grew its own duplicate state instead.
//
// Deliberately NOT a general "table context": each boundary carries exactly what
// ITS consumer reads, and the providers sit in TableGrid where those values
// already live. HeaderRow and TableBody keep their props for now -- each is its
// own slice, and one 400-line diff that moves four boundaries at once is a diff
// nobody reads.
//
// T1479 slice 4 adds the SECOND boundary, for the toolbar, as its own context
// rather than as more keys on this one. They are not the same set and they are
// not read together: the modal layer opens over the grid, the toolbar sits above
// it, and a single "table context" would mean every toolbar value reaching the
// modals and the other way round -- which is how a boundary stops meaning
// anything and starts being a bag.
//
// No useMemo on the value: the consumer is rendered BY the provider's own
// component, so it re-renders with the parent whatever the identity of this
// object. Memoising 112 dependencies would cost more than it saves and would
// be the kind of "optimisation" that silently goes stale.
import { createContext, useContext } from 'react';

const TableGridModalsCtx = createContext(null);
const TableGridToolbarCtx = createContext(null);
const TableGridHeaderCtx = createContext(null);

export function TableGridModalsProvider({ value, children }) {
  return <TableGridModalsCtx.Provider value={value}>{children}</TableGridModalsCtx.Provider>;
}

export function TableGridHeaderProvider({ value, children }) {
  return <TableGridHeaderCtx.Provider value={value}>{children}</TableGridHeaderCtx.Provider>;
}

export function useTableGridHeader() {
  const ctx = useContext(TableGridHeaderCtx);
  if (!ctx) {
    // The header row is the one boundary where a missing provider would look
    // like a styling bug: no crash, just columns with no menu, no sort arrow and
    // no resize grip.
    throw new Error('useTableGridHeader() called outside <TableGridHeaderProvider>');
  }
  return ctx;
}

export function TableGridToolbarProvider({ value, children }) {
  return <TableGridToolbarCtx.Provider value={value}>{children}</TableGridToolbarCtx.Provider>;
}

export function useTableGridToolbar() {
  const ctx = useContext(TableGridToolbarCtx);
  if (!ctx) {
    // Same reason as below: without this the toolbar would render with 78
    // undefined values -- every button present, every one of them inert.
    throw new Error('useTableGridToolbar() called outside <TableGridToolbarProvider>');
  }
  return ctx;
}

export function useTableGridModals() {
  const ctx = useContext(TableGridModalsCtx);
  if (!ctx) {
    // Loud on purpose: a missing provider would otherwise surface as 112
    // undefined values and a modal that simply never opens.
    throw new Error('useTableGridModals() called outside <TableGridModalsProvider>');
  }
  return ctx;
}

// ---------------------------------------------------------------------------
// T1479 slice 3: the values TableGrid hands to <TableBody>.
//
// A SECOND context, not more keys on the first one. The modal layer and the
// body share almost nothing (`table` and a handful of setters), and one merged
// object would mean every modal-only value is in scope inside the body's hot
// render path -- where a stray name resolves silently instead of failing.
// Separate contexts keep each boundary's list of names honest.
//
// 95 props went in, 94 come out: `renderItems` was passed and never read.
// Measured with unreadParams() BEFORE the migration, so it never had to be
// carried across and deleted afterwards.
const TableGridBodyCtx = createContext(null);

export function TableGridBodyProvider({ value, children }) {
  return <TableGridBodyCtx.Provider value={value}>{children}</TableGridBodyCtx.Provider>;
}

export function useTableGridBody() {
  const ctx = useContext(TableGridBodyCtx);
  if (!ctx) {
    // Same reason as above: without this the body would render with 94
    // undefined values and show an empty table rather than an error.
    throw new Error('useTableGridBody() called outside <TableGridBodyProvider>');
  }
  return ctx;
}
