// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/codeColumn.js -- T1530 S1: the arithmetic of "this column draws its value
// as a code", kept out of React so it can be asserted without a browser.
//
// The server draws (assumption Z2 of the backend author, router_codes.py): one
// implementation of the symbol, so paper and screen match by construction rather
// than by a test nobody wrote. That decision makes the FRONT's job batching --
// and batching is the part with the sharp edges, which is why it lives here.
//
// A code is NOT a field type. Baserow has none, which is why T1530 deleted the
// NocoDB QrCode/Barcode relics: the code handled a field nobody could create.
// So this is a per-column PRESENTATION choice over an ordinary field's value.

// T1530: Code128 and EAN-13 joined QR once the maintainer approved the dependency
// (python-barcode, 2026-09-12). Extended here rather than opened as a second
// path: the server still draws, one implementation per symbol, so paper and
// screen keep agreeing by construction. The browser-rendering variant was on
// the list the maintainer was given and was rejected.
export const CODE_KINDS = ['qr', 'code128', 'ean13'];

/** Is this column configured to draw its value as a code? */
export function codeKindOf(colCfg = {}) {
  const k = colCfg && colCfg.codeAs;
  return CODE_KINDS.includes(k) ? k : null;
}

/**
 * Turn the rows currently on screen into ONE request body.
 *
 * Deduplicated by text, and that is not a micro-optimisation: a warehouse column
 * repeats the same part number down a screen, and the endpoint is capped at 500
 * items -- sending duplicates spends the cap on answers we already have. The
 * caller gets back a map keyed by TEXT, so N rows sharing a value share one
 * drawing.
 *
 * Rows whose value is empty are dropped here rather than sent: the endpoint would
 * answer them with an error entry, and an empty cell is not an error. A cell with
 * nothing in it draws nothing, which is what a reader expects.
 *
 * @param rows      visible rows
 * @param readText  (row) => the value to encode, already formatted
 * @param max       the endpoint's cap (MAX_ITEMS), so the model refuses in the
 *                  same place the server would -- see below.
 */
export function buildCodeRequest(rows = [], readText = () => '', max = 500) {
  const texts = [];
  const seen = new Set();
  for (const r of rows || []) {
    let t = readText(r);
    t = t === 0 ? '0' : (t == null ? '' : String(t));
    if (!t.trim()) continue;
    if (seen.has(t)) continue;
    seen.add(t);
    texts.push(t);
  }
  // The server REFUSES over its cap rather than truncating (a sheet that quietly
  // stops prints a box of labels with a gap nobody notices). The front must not
  // turn that refusal into a silent short request either: it asks for the first
  // `max` and REPORTS the remainder, so the caller can page instead of guessing.
  const over = Math.max(0, texts.length - max);
  return {
    items: texts.slice(0, max).map((t) => ({ id: t, text: t })),
    overflow: over,
  };
}

/**
 * Fold the endpoint's answer into a lookup the cell renderer can read.
 *
 * The response is `{codes: [{id, uri} | {id, error}]}` -- an entry carries a
 * REASON when it fails, and one bad row does not spoil the rest. Both halves are
 * kept: a cell that cannot be drawn says why instead of showing a blank that is
 * indistinguishable from an empty value.
 */
export function indexCodeResponse(resp = {}) {
  const byText = new Map();
  const list = (resp && resp.codes) || [];
  for (const e of list) {
    if (!e || e.id == null) continue;
    if (e.uri) byText.set(String(e.id), { uri: e.uri });
    else if (e.error) byText.set(String(e.id), { error: String(e.error) });
  }
  return byText;
}

// ── which columns can actually honour the option ────────────────────────────
// T1530: measured the hard way. `codeAs` was set on a Location column, the branch
// fired, `codeKindOf` returned 'qr' -- and the cell still drew plain text, because
// TableBody paints Location with its OWN component, which never consults the
// `cell` function the column definition carries. The option was inert with no
// error and nothing on screen.
//
// DESIGN_style is explicit about this shape (T1123, the maintainer 2026-08-22): a setup
// section the host cannot use is PRESENT AND GREYED OUT WITH A REASON, never
// silently absent and never silently inert. So the config chapter has to know
// where the option works -- and this is the one place that answers it.
//
// The list is NOT written from memory: `frontend/scripts/test_code_column.cjs`
// reads TableBody.jsx and fails if the set of editor types with a dedicated cell
// component stops matching this constant. A fifth renderer added next month
// turns that test red instead of quietly producing another mute option.
export const OWN_RENDERER_EDITOR_TYPES = ['checkbox', 'linkedRecord', 'rating'];

/**
 * Can a code be drawn in this column?
 * @param {{editorType?: string, schema?: object}} col
 */
export function codeColumnSupported(col = {}) {
  const et = col && col.editorType;
  if (OWN_RENDERER_EDITOR_TYPES.includes(et)) return false;
  // Location is dispatched by a schema flag rather than by editor type, which is
  // exactly why it was the one that caught me out.
  if (col && col.schema && (col.schema.location || col.schema.checklist)) return false;   // T701: Checklist likewise
  return true;
}

