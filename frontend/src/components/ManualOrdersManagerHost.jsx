// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ManualOrdersManagerHost.jsx
// T195 S2 -- mounts the owner-only manual-orders manager on demand.
// Listens for `edablo:open-manual-orders` (fired by the WCP Table "Manage manual
// orders" button, S3) and renders ManualOrdersManager for that table. Owner-
// gated by the caller (mounted only for owners in InterfacePage); the PUT
// endpoint also enforces the designer capability server-side.

import { useState, useEffect, useCallback } from 'react';
import ManualOrdersManager from './ManualOrdersManager';

export default function ManualOrdersManagerHost() {
  const [mgr, setMgr] = useState(null);
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tableId) return;
      setMgr({ tableId: d.tableId, tableName: d.tableName ?? null, linkFieldId: d.linkFieldId ?? null, linkFieldName: d.linkFieldName ?? null });
    };
    window.addEventListener('edablo:open-manual-orders', h);
    return () => window.removeEventListener('edablo:open-manual-orders', h);
  }, []);
  const close = useCallback(() => { setMgr(null); }, []);
  if (!mgr) return null;
  return <ManualOrdersManager tableId={mgr.tableId} tableName={mgr.tableName} linkFieldId={mgr.linkFieldId} linkFieldName={mgr.linkFieldName} onClose={close} />;
}
