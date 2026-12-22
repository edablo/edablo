// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/selectStyle.js — T981
// Single source for resolving a FORMULA field's text result into a coloured
// select chip, from the field_meta `selectStyle` overlay:
//
//   selectStyle: { options: [{ value, color }], fallback: "<one option value>" }
//
// Airtable's "Formatting -> Single select" on a formula field, which Baserow has
// no equivalent for (it exposes formatting only for number/date results). The
// field stays TEXT everywhere else — filters, sorting and grouping are untouched;
// this is presentation only.
//
// Imported by every surface that renders a field value, so the chip is identical
// in the grid, record detail, forms and card widgets:
//   - hooks/useTableData.jsx   (grid cell renderer)
//   - components/FieldDisplay.jsx (record detail / cards / forms)
// The PDF/export twin lives in backend/router_export.py (_formula_chip) — keep
// the two matching rules in sync, same as _flatten_cell / exportTable.flattenCell.

/**
 * Resolve one cell value against a selectStyle overlay.
 *
 * Returns { label, color } for the chip to render, or null when the field should
 * fall through to its normal plain-text rendering (no overlay, or a value that
 * matches no option and no fallback is configured).
 *
 * Matching is exact on the TRIMMED string form of the value. An empty / missing
 * value is a legitimate input: it matches no option, so it lands on the fallback
 * — that is the whole point of the fallback (a formula returning "" for "nothing
 * to do" prints the configured default chip instead of a blank cell).
 */
export function resolveSelectChip(style, value) {
  const opts = Array.isArray(style?.options) ? style.options : null;
  if (!opts || !opts.length) return null;
  // Unwrap the shapes a cell value can arrive in (bare scalar, Baserow lookup
  // array, {value} object) before comparing — a raw object would stringify to
  // "[object Object]" and silently match nothing.
  let v = value;
  if (Array.isArray(v)) v = v.length ? v[0] : null;
  if (v && typeof v === 'object') v = v.value ?? v.title ?? v.name ?? null;
  const s = v == null ? '' : String(v).trim();
  const hit = s ? opts.find(o => o && String(o.value).trim() === s) : null;
  if (hit) return { label: hit.value, color: hit.color || null };
  const fb = style?.fallback;
  if (typeof fb === 'string' && fb) {
    const fbOpt = opts.find(o => o && String(o.value).trim() === fb.trim());
    if (fbOpt) return { label: fbOpt.value, color: fbOpt.color || null };
  }
  return null;
}

/**
 * True when the field carries a usable selectStyle overlay. Cheap guard for the
 * render paths that would otherwise build a chip resolver per cell.
 */
