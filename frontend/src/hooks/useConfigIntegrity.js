// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useConfigIntegrity.js -- T68 S1 / S3 / S3b
// Designer-only check: ask the backend whether a widget's references still point
// at live fields / options / in-domain values. Reference kinds sent in one
// request:
//   trees  -- filter condition trees (C1-C4 conditions; S1/S2)
//   refs   -- sort / group-by / aggregation field references (C1 + C2; S3/S3b)
//   groups -- per-table {tableId, trees?, refs?} bundles for multi-table widgets
//             (multi-source StatTile, S3b); each validated against its own table
// Returns the flat issue list so the canvas can show a subtle "needs attention"
// marker and editors can render per-row tombstones.
//
// No-ops unless `enabled` (designer / edit context) AND there is at least one
// non-empty tree OR ref -- a live end-user never triggers the request. The fetch
// is best-effort: any failure leaves the issue list empty so detection can never
// block or break a widget's normal render.
import { useState, useEffect, useRef } from 'react';
import { apiPost } from '../api/client';

const _hasConds = (t) => !!(t && Array.isArray(t.conditions) && t.conditions.length);

export default function useConfigIntegrity({ tableId, trees, refs, groups, enabled = false }) {
  const [issues, setIssues] = useState([]);
  const [loading, setLoading] = useState(false);

  // Only the trees that actually carry conditions / refs that name a field are
  // worth validating.
  const realTrees = (trees || []).filter((e) => _hasConds(e && e.tree));
  const realRefs = (Array.isArray(refs) ? refs : []).filter((r) => r && r.field);
  // Multi-table widgets (multi-source StatTile, S3b) pass groups -- each
  // {tableId, trees?, refs?} is validated against its own table. Drop empty
  // groups so an incomplete source never fires a request.
  const realGroups = (Array.isArray(groups) ? groups : [])
    .map((g) => ({
      tableId: g && g.tableId,
      trees: ((g && g.trees) || []).filter((e) => _hasConds(e && e.tree)),
      refs: (Array.isArray(g && g.refs) ? g.refs : []).filter((r) => r && r.field),
    }))
    .filter((g) => g.tableId && (g.trees.length || g.refs.length));
  // Stable key -> re-fetch only when the validated config (tables + trees +
  // refs + groups) changes.
  const hasSingle = !!(tableId && (realTrees.length || realRefs.length));
  const key = enabled && (hasSingle || realGroups.length)
    ? JSON.stringify({ t: tableId, x: realTrees, r: realRefs, g: realGroups })
    : '';
  const lastKey = useRef(null);

  useEffect(() => {
    if (!key) { setIssues([]); lastKey.current = null; return; }
    if (key === lastKey.current) return;
    lastKey.current = key;
    let alive = true;
    setLoading(true);
    const payload = {};
    if (hasSingle) { payload.tableId = tableId; payload.trees = realTrees; payload.refs = realRefs; }
    if (realGroups.length) payload.groups = realGroups;
    apiPost('/api/config/integrity', payload)
      .then((res) => { if (alive) setIssues(Array.isArray(res && res.issues) ? res.issues : []); })
      .catch(() => { if (alive) setIssues([]); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  return { issues, loading };
}
