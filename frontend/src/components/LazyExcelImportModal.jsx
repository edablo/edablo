// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LazyExcelImportModal.jsx
// T1448: the spreadsheet library is 361 kB raw and rode in the main chunk, for
// every reader, on every page -- reachable only by opening the import dialog.
// Both importers (table/TableGridModals and rawData/RawDataOverlays) come through
// here, because lazying one of them would have left the other holding xlsx.
import { Suspense } from 'react';
import lazyWithReload from '../utils/lazyWithReload';

const Inner = lazyWithReload(() => import('./ExcelImportModal'), 'excelimport');

export default function LazyExcelImportModal(props) {
  return (
    <Suspense fallback={<div className="fixed inset-0 z-modal flex items-center justify-center text-xs text-fg-faint">Loading the importer…</div>}>
      <Inner {...props} />
    </Suspense>
  );
}
