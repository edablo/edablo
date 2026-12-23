// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/widgetTables.js -- T2561: the tables a widget SHOWS, as ids in text form.
// The client mirror of backend/widget_tables.py, read from the setup's draft (a data
// widget arrives flattened, so its table is `tableId` like everywhere else). Link
// columns and buttons are not sources: the widget is not empty without them.
export function widgetTables(type, c) {
  let found;
  if (c?.multiAgg?.sources) found = Object.values(c.multiAgg.sources).map((s) => s?.tableId);
  else if (type === 'alerts') found = (c?.rules ?? []).map((r) => r?.tableId);
  else if (type === 'activity') found = c?.tableIds ?? [];
  else found = [c?.envelope?.shared?.tableId || c?.tableId || c?.sourceTableId];
  return [...new Set(found.filter(Boolean).map(String))];
}

/** Role slots that open the page and the widget but are not on the table's list. */
export function rolesWithoutTable({ pageRoles = [], allowed = null, perms = null }) {
  if (!allowed?.length || perms?.ownerOnly) return [];
  const sees = (r) => !perms?.visibleTo?.length || perms.visibleTo.includes(r);
  return pageRoles.filter((r) => sees(r) && !allowed.includes(r));
}

/** "Only the owner sees this table" / "Only Office, Driver see this table". */
export function whoSees(allowed, labels, what = 'this table') {
  const names = (allowed ?? []).filter((r) => r !== 'owner').map((r) => labels?.[r] || r);
  if (!names.length) return `Only the owner sees ${what}.`;
  return `Only the owner and ${names.join(', ')} see ${what}.`;
}
