// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLayoutsManagerHost.jsx
// E1 S3 -- mounts the owner-only record-layouts manager on demand.
//
// Listens for the `edablo:open-record-layouts` CustomEvent (fired by the WCP
// Table "Manage layouts" button) and renders RecordLayoutsManager for the
// requested table. Owner-gated by the caller (mounted only for owners in
// InterfacePage); the PUT endpoint also enforces owner server-side.
//
// Kept separate from RecordHostStack (which hosts the read surfaces) so the
// editing surface stays out of the record-open path. The Designer (S3c) is
// launched from inside the manager.

import { useState, useEffect, useCallback } from 'react';
import RecordLayoutsManager from './RecordLayoutsManager';

export default function RecordLayoutsManagerHost() {
  const [mgr, setMgr] = useState(null); // { tableId, tableName }

  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tableId) return;
      setMgr({ tableId: d.tableId, tableName: d.tableName ?? null, initialKind: d.initialKind ?? null, initialDesignId: d.initialDesignId ?? null, revealSectionId: d.revealSectionId ?? null });
    };
    window.addEventListener('edablo:open-record-layouts', h);
    return () => window.removeEventListener('edablo:open-record-layouts', h);
  }, []);

  const close = useCallback(() => {
    setMgr(null);
    // T44 S10b: let the WCP re-enable its outside-click close once the manager
    // is gone (it was suppressed while open so it didn't dismiss underneath).
    window.dispatchEvent(new CustomEvent('edablo:record-layouts-closed'));
  }, []);
  if (!mgr) return null;
  return <RecordLayoutsManager tableId={mgr.tableId} tableName={mgr.tableName} initialKind={mgr.initialKind} initialDesignId={mgr.initialDesignId} initialRevealSectionId={mgr.revealSectionId} onClose={close} />;
}
