// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/treeHelpers.js
// T2036 (+ stampFieldLabels, T2275): moved out of utils.js verbatim (pure, no imports) so utils.js stays under its size cap;
// utils.js re-exports them, so every importer keeps importing from './utils'.

// ─── TREE HELPERS ───────────────────────────────────────────────────────────
export function buildItemGroupMap(root, map = {}, groupId = 'root') {
  for (const c of root.conditions) {
    map[c.id] = groupId;
    if (c.type === 'group') buildItemGroupMap(c, map, c.id);
  }
  return map;
}

export function findItem(root, itemId) {
  for (const c of root.conditions) {
    if (c.id === itemId) return c;
    if (c.type === 'group') { const f = findItem(c, itemId); if (f) return f; }
  }
  return null;
}

export function removeItem(root, itemId) {
  return {
    ...root,
    conditions: root.conditions
      .filter(c => c.id !== itemId)
      .map(c => c.type === 'group' ? removeItem(c, itemId) : c),
  };
}

export function insertAfter(root, targetGroupId, item, afterId) {
  const matches = targetGroupId === 'root' ? !root.id : root.id === targetGroupId;
  if (matches) {
    const arr = [...root.conditions];
    if (afterId == null) { arr.push(item); }
    else { const i = arr.findIndex(c => c.id === afterId); arr.splice(i === -1 ? arr.length : i + 1, 0, item); }
    return { ...root, conditions: arr };
  }
  return { ...root, conditions: root.conditions.map(c => c.type === 'group' ? insertAfter(c, targetGroupId, item, afterId) : c) };
}

export function reorderInGroup(root, groupId, fromId, toId) {
  const matches = groupId === 'root' ? !root.id : root.id === groupId;
  if (matches) {
    const from = root.conditions.findIndex(c => c.id === fromId);
    const to   = root.conditions.findIndex(c => c.id === toId);
    if (from === -1 || to === -1) return root;
    const arr = [...root.conditions];
    arr.splice(to < 0 ? arr.length + to : to, 0, arr.splice(from, 1)[0]);
    return { ...root, conditions: arr };
  }
  return { ...root, conditions: root.conditions.map(c => c.type === 'group' ? reorderInGroup(c, groupId, fromId, toId) : c) };
}

// ─── LAST-KNOWN LABEL STAMPING (T68 S2) ──────────────────────────────────────
// Denormalize a non-authoritative hint onto every condition: its field's live
// display label. Used ONLY to render a readable "tombstone" once the field is
// gone -- the field_XXXX id stays the source of truth (rename-safe). On a field
// that still resolves the label is refreshed; on a field that no longer resolves
// the previous stamp is preserved as memory. Select operands are already stored
// as option titles (SelectPill), so the value itself is the last-known value --
// only the field label needs denormalizing. Run on every editor change, so the
// saved tree always carries fresh labels for live fields.
export function stampFieldLabels(tree, fields) {
  if (!tree || !Array.isArray(tree.conditions)) return tree;
  const byId = {}, byTitle = {};
  (fields || []).forEach(f => { byId[f.id] = f; byTitle[f.title] = f; });
  const walk = (node) => ({
    ...node,
    conditions: (node.conditions || []).map(c => {
      if (c.type === 'group') return walk(c);
      const f = byId[c.field] || byTitle[c.field];
      return f ? { ...c, _fieldLabel: f.title } : c;   // live: refresh / dead: keep
    }),
  });
  return walk(tree);
}
