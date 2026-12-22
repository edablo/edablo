// SPDX-License-Identifier: AGPL-3.0-or-later
// T2396: the columns a linked table shows, as the schema names them ("field_<id>").
// The designer stores that form; older configs may hold the plain id. Adding the prefix
// to both asked the server for "field_field_<id>" and the table came back without columns.
export function linkedColumnKeys(visibleFields) {
  return (Array.isArray(visibleFields) ? visibleFields : [])
    .filter((id) => id != null && id !== '')
    .map((id) => 'field_' + String(id).replace(/^field_/, ''));
}
