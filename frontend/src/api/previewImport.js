// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewImport.js -- T2626: the importer's schema of a table held in memory.
//
// SERVER TWIN: GET /api/import-presets/tables/{id}/schema (router_import_presets.py).
// That route names a type by its database model; the preview's fields carry the
// grid's name for it. Anything not listed (formula, lookup, count, file) is not an
// import target on the server either and is named as what it is: read-only.
const MODEL_OF = {
  SingleLineText: 'textfield', LongText: 'longtextfield', URL: 'urlfield', Email: 'emailfield', PhoneNumber: 'phonenumberfield',
  Number: 'numberfield', Rating: 'ratingfield', Checkbox: 'booleanfield', Date: 'datefield', DateTime: 'datefield',
  SingleSelect: 'singleselectfield', MultiSelect: 'multipleselectfield', LinkToAnotherRecord: 'linkrowfield',
  Attachment: 'filefield', Lookup: 'lookupfield', Count: 'countfield',
};

export function importSchema(table) {
  return {
    table_id: Number(table.id),
    fields: table.fields.map(f => ({
      id: Number(String(f.id).replace('field_', '')), field_key: f.id, name: f.title, primary: !!f.primary,
      type: MODEL_OF[f.base_uidt || f.uidt] || 'formulafield',
      select_options: (f.options || []).map(o => ({ id: o.id, value: o.title })),
      ...(f.date_format ? { date_format: f.date_format, date_include_time: !!f.date_include_time } : {}),
      ...(f.link_row_table_id != null ? { link_row_table_id: f.link_row_table_id } : {}),
    })),
  };
}
