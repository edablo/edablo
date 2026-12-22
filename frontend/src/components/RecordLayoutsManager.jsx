// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLayoutsManager.jsx
// Owner-only MODAL manager for a table's record-detail LAYOUTS and create-FORMS
// (E1 S3 + F8 Slice B / F9). Opened via the `edablo:open-record-layouts`
// CustomEvent (RecordLayoutsManagerHost). Thin wrapper: all the list / actions
// / data / save logic lives in the shared RecordLayoutsPanel (variant="modal"),
// which is also reused inline by the Raw Data page (Layouts / Forms modes).
// Internal Layouts|Forms tabs + explicit Save/Cancel with discard-confirm.

import RecordLayoutsPanel from './RecordLayoutsPanel';

export default function RecordLayoutsManager({ tableId, tableName = null, initialKind = null, initialDesignId = null, initialRevealSectionId = null, onClose }) {
  return (
    <RecordLayoutsPanel
      variant='modal'
      tableId={tableId}
      tableName={tableName}
      initialKind={initialKind}
      initialDesignId={initialDesignId}
      initialRevealSectionId={initialRevealSectionId}
      onClose={onClose}
    />
  );
}
