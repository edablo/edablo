// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useExcelImportSchema.js
// T1385: the Excel-import modal's open state plus the LAZY one-shot fetch of
// the target table's import schema.
//
// Self-contained: nothing else in the grid reads these four values, and the
// fetch is deliberately deferred to the first open (an import schema is a
// request nobody should pay for on a grid they never import into). Lifted out
// of TableGrid whole -- same states, same guards, same swallow-to-empty on
// failure, so behaviour is unchanged.
//
// The `?? []` on failure is intentional and pre-existing: an unreachable schema
// leaves the picker empty rather than stuck on a spinner, and the modal shows
// its own "no fields" state from there.
//
// T72-S3 (moved here from TableGrid by T2252, where it sat above the call):
// "Import from Excel" surfaced on the interface table widget. The icon
// appears in the toolbar only when the owner/designer enabled `allowExcelImport`;
// the modal is the SAME one Raw Data uses. `fields` come from the technician-
// safe import-schema endpoint (role-blocked columns already stripped server-
// side), fetched lazily on first open so a page that never imports pays nothing.
// The writes go through create-row, which gates on the real role; preset
// management stays designer-only (canManagePresets) — technicians apply presets
// but can't create/edit them. onImported reloads the grid in place.

import { useState, useCallback } from 'react';
import { getImportSchema } from '../api/importPresets';

export default function useExcelImportSchema(tableId) {
  const [importOpen,    setImportOpen]    = useState(false);
  const [importFields,  setImportFields]  = useState(null);   // null = not yet loaded
  const [importLoading, setImportLoading] = useState(false);

  const openImport = useCallback(() => {
    setImportOpen(true);
    if (importFields == null && !importLoading && tableId != null) {
      setImportLoading(true);
      getImportSchema(tableId)
        .then((d) => setImportFields(Array.isArray(d?.fields) ? d.fields : []))
        .catch(() => setImportFields([]))
        .finally(() => setImportLoading(false));
    }
  }, [importFields, importLoading, tableId]);

  return { importOpen, setImportOpen, importFields, importLoading, openImport };
}
