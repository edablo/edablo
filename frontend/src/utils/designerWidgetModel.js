// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/designerWidgetModel.js -- T1479 slice 5: what the Designer canvas needs
// to DECIDE about one widget, separated from how it draws it.
//
// It came out of a 100-line `designerRenderWidget` inside a 1316-line component,
// where eleven booleans were derived inline, immediately above the JSX that used
// them. The derivation is the part that carries the rules -- which widget types
// take the pointer, which count as attachment-like, which show a conditional
// marker -- and it was the part nothing could test, because reaching it meant
// mounting a designer with a record, a schema and thirteen closure values.
//
// The seam is DECISION vs RENDER, not "move lines to another file". Everything
// here is pure and takes what it needs as arguments; nothing closes over a ref,
// a setter, or a piece of the designer's state. If a caller ever has to hand
// this function a ref to make it work, the seam moved to the wrong place --
// that is the failure T1479 names explicitly, where a "split" produced children
// taking 77 props and nothing improved.
import { formFieldConfig } from './formFieldEditable';
import { isAttachmentField } from './fieldMeta';
import { visibleWhenFieldIds } from './formVisibility';
import { permsOf } from './roles';

/**
 * Everything the Designer decides about one widget before drawing it.
 *
 * @param {object} widget     one entry of the layout
 * @param {object} schemaMap  fieldId -> field meta (used for the two lookups below)
 * @param {object} opts       { isForm } -- a form field stores its state as
 *                            `locked` (T896) and a layout field as `editable`,
 *                            so the config has to be bridged before anything
 *                            reads `editable`. That bridge is why `widgetCfg`
 *                            is returned rather than left to the caller.
 * @returns {object} flags + widgetCfg + the names a conditional rule depends on
 */
export function describeDesignerWidget(widget, schemaMap = {}, opts = {}) {
  const { isForm = false } = opts;
  const type = widget?.type;
  const config = widget?.config ?? {};

  const isFieldWidget = type === 'field';
  const widgetCfg = (isFieldWidget && isForm) ? formFieldConfig(config) : config;
  const editableField = isFieldWidget && widgetCfg.editable === true;

  const isLinked = type === 'linked';
  // T1032 (the maintainer): the designer canvas HAS a selected record, so a stat tile
  // computes there like every other data widget -- the dash placeholder is only
  // for a genuinely record-less canvas.
  const isStat = type === 'stat';
  const isSectionHeader = type === 'section_header';
  // T36: comments scroll like history, so they are one case here.
  const isHistory = type === 'history' || type === 'comments';
  // T1286: attachment-LIKE. A files Lookup/Formula renders the same branch, so
  // this asks the field meta, never the bare uidt.
  const isAttachField = isFieldWidget && isAttachmentField(schemaMap?.[config.fieldId]);
  // A label in tooltip mode draws a clickable ⓘ, which needs the pointer for the
  // same reason attachment icons do.
  const isTooltipField = isFieldWidget && config.titleMode === 'tooltip';

  // The designer wrapper is click-through by default so the drag-handle strip
  // gets the click. These are the widgets that must NOT be: each one has
  // something inside it a person is expected to reach.
  const interactive = isSectionHeader || editableField || isLinked
                   || isAttachField || isHistory || isTooltipField;
  // A subset of those also opens the setup panel on click; a section header and
  // history do not, because their own interior handles the click.
  const selectsOnClick = editableField || isAttachField || isTooltipField;

  const conditions = config.visibleWhen?.conditions || [];
  const isConditional = conditions.length > 0;
  // Names, not ids: this feeds a tooltip a person reads. Deduplicated because a
  // rule may test the same field twice, and a title that repeats reads as a bug.
  const conditionalOn = isConditional
    ? [...new Set(visibleWhenFieldIds(config.visibleWhen)
        .map((fid) => schemaMap?.[fid]?.title)
        .filter(Boolean))]
    : [];

  // Widgets that draw values of the record itself; the designer gives them its sample record.
  // T2556: a signature said "No signature" on a signed record.
  const showsRecord = ['field', 'linked', 'tabs', 'text', 'stages', 'signature'].includes(type);

  return {
    widgetCfg, showsRecord,
    isFieldWidget, editableField, isLinked, isStat, isSectionHeader,
    isHistory, isAttachField, isTooltipField,
    interactive, selectsOnClick,
    isConditional, conditionalOn,
    // T697: marked, because Designer draws the item its owner will miss in Live.
    ownerHidden: !isForm && !!permsOf(widget).hideForOwner && !permsOf(widget).ownerOnly,
  };
}

/**
 * Where a badge sits, given how many badges are already to its right.
 *
 * The three markers stack from the right edge and the classes were written out
 * by hand at each site as nested ternaries -- which is why the third one had to
 * count the first two inline, twice. One rule instead: 1rem per slot taken.
 */
export function badgeRightClass(slotsTaken) {
  return ['right-1', 'right-7', 'right-13'][slotsTaken] ?? 'right-13';
}
