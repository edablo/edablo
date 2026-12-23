// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TableAccessHost.jsx -- T2561: the one place that draws "Who can see
// this table". It hung in Raw Data; the widget setup and the Publish window open the same
// window now, so it lives in Layout and is loaded the first time somebody asks for it.
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { useAuth } from '../../context/AuthContext';
import { closeTableAccessDialog, useTableAccess } from '../../state/tableAccess';
import { isRealOwner } from '../../utils/roles';

const TableAccessDialog = lazyWithReload(() => import('./TableAccessDialog'), 'table_access');

export default function TableAccessHost() {
  const { user } = useAuth();
  const dialog = useTableAccess().dialog;
  if (!dialog || !isRealOwner(user)) return null;
  return (
    <Suspense fallback={null}>
      <TableAccessDialog key={dialog.table?.id ?? 'all'} table={dialog.table} tables={dialog.tables}
        created={dialog.created} onClose={closeTableAccessDialog} />
    </Suspense>
  );
}
