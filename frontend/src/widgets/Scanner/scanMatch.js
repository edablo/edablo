// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scanner/scanMatch.js
// T1569: the two pieces of the Scanner that CHANGE DATA, out of the component so
// a test can call them.
//
// Both were expressions inside the render: one built the lookup condition, the
// other decided what value a "add this row" click writes. Neither had a test,
// and the reason this ticket refused the cheaper option -- asserting on the SHAPE
// of the source, the way test_beta_widgets.cjs does -- is `appendValue` below: a
// shape assertion passes when the coercion is PRESENT, including when it is
// wrong, which is exactly the case worth catching.

import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';

/**
 * The condition a scan looks up with: "this code field equals this code",
 * ANDed with whatever the developer's own filter already narrows the table to.
 * The developer's half is passed in already reduced (it does not depend on the
 * scan), so this function is pure and takes no widget state.
 */
export function scanWhere(codeField, code, devWhere) {
  const tree = {
    logicalOperator: 'and',
    conditions: [{
      id: 'scan', type: 'condition',
      field: codeField.id, fieldUidt: codeField.uidt,
      operator: 'equal', value: code,
    }],
  };
  return andWhereStrings([toWhereString(tree), devWhere]);
}

/**
 * What the APPEND writes into the code field after a scan found nothing.
 *
 * ⚠ THE SHARP EDGE, pinned rather than "fixed": on a Number or Decimal field this
 * is `Number(code)`, so a scanned "007" is stored as 7 -- a DIFFERENT value from
 * the one on the label, and the next scan of that same label will not find the
 * row it just created. That is not a bug in this line: a numeric column cannot
 * hold "007", and the coercion is what makes the write legal at all. The bug it
 * points at is a barcode kept in a NUMBER field, which is a data-model decision
 * made in the field editor, not here.
 * It is written down because the failure is silent and self-inflicting (scan ->
 * not found -> append -> scan again -> still not found), and because a future
 * reader's instinct will be to drop the coercion, which would trade a wrong
 * value for a rejected write.
 */
export function appendValue(codeField, code) {
  return (codeField.uidt === 'Number' || codeField.uidt === 'Decimal')
    ? Number(code)
    : code;
}

/**
 * T2308: can this code be looked up in this code field at all?
 *
 * A NUMBER code field holds numbers, and a scanned label is usually text (a SKU,
 * a URL from a QR code). Measured on fabrikam (tester #52): the code
 * field was "Price" and the QR held text. Before T2298 the backend DROPPED the
 * unreadable equality, so the scan matched every row ("8 records carry this
 * code") -- after T2298 it matches none, which is right but says nothing useful.
 * The widget asks this first and names the real problem (the code field) instead
 * of querying; it also keeps the append from writing Number("ABC") = NaN.
 * Comma decimals count as numbers ("12,99"), like the backend reads them (T2298).
 */
export function codeFitsField(codeField, code) {
  if (!codeField || (codeField.uidt !== 'Number' && codeField.uidt !== 'Decimal')) return true;
  return /^[-+]?\d+(?:[.,]\d+)?$/.test(String(code ?? '').trim());
}
