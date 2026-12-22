// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/linkPickerCard.js
// T1259 S2 -- which card the LINK PICKER shows, for the record-bound linked
// widget. The widget's own card view and the picker's card are the same shape
// (photoFieldId / slot1FieldId / slot2Fields), edited with the same component
// (CardContentCfg) over the SAME table: the widget renders the related table's
// rows and the picker picks from that table. Defining both by hand meant filling
// one form twice and then watching the two drift (KL-577 class), so the picker
// INHERITS the view's card unless the designer explicitly customised it.
//
// Config keys (widget config, not the envelope):
//   linkMiniatureConfig  -- the picker's own card. Non-empty = an override.
//   linkPickerCardFrom   -- viewId to inherit from. Set only when the widget has
//                           MORE than one card view, or the designer picked one;
//                           absent = the first card view.
// Absent/empty linkMiniatureConfig with a card view present = inherit. That is
// the one behaviour change vs before T1259: an unconfigured picker card used to
// render the bare default instead of the card sitting right above it.
//
// This module is the SINGLE resolver -- the panel (LinkedWidgetConfig) and the
// runtime (LinkedViewWidget) both call it, so the preview a designer sees and
// the card a user gets cannot disagree. Pure, no imports: also loaded by
// frontend/scripts/test_link_picker_card.cjs.

// Views whose typeConfig carries the shared MiniatureCard model. `miniatures`
// is legacy (migrated to `list` in T87 S1) and stays here so old envelopes
// still resolve.
export const CARD_VIEW_TYPES = ['list', 'gallery', 'kanban', 'miniatures'];

export function cardViewsOf(env) {
  const views = Array.isArray(env && env.views) ? env.views : [];
  return views
    .filter((v) => v && CARD_VIEW_TYPES.indexOf(v.type) !== -1)
    .map((v) => ({ viewId: v.viewId, name: v.name || v.viewId, type: v.type, typeConfig: v.typeConfig || {} }));
}

// "Empty" = nothing a designer could have meant. Used to tell an unconfigured
// picker card (inherit) from a real override.
export function cardIsEmpty(mc) {
  if (!mc || typeof mc !== 'object') return true;
  const set = (v) => v != null && v !== '';
  if (Array.isArray(mc.slot2Fields) && mc.slot2Fields.length > 0) return false;
  if (Array.isArray(mc.lines) && mc.lines.length > 0) return false;   // legacy card model
  return !(set(mc.slot1FieldId) || set(mc.photoFieldId));
}

// The view the picker card comes from. A pin at a view that no longer exists
// falls back to the first card view rather than dropping the designer to a bare
// card -- the pin recorded the INTENT to inherit; which view was secondary.
export function pickerCardSourceView(config) {
  const views = cardViewsOf(config && config.envelope);
  if (!views.length) return null;
  const pinned = config && config.linkPickerCardFrom;
  if (pinned) return views.find((v) => v.viewId === pinned) || views[0];
  return views[0];
}

export function isInheritingPickerCard(config) {
  if (!config) return false;
  if (!pickerCardSourceView(config)) return false;             // nothing to inherit from
  if (config.linkPickerCardFrom) return true;                  // explicit
  return cardIsEmpty(config.linkMiniatureConfig);              // unconfigured
}

export function cardFromView(view) {
  const tc = (view && view.typeConfig) || {};
  const card = {
    photoFieldId: tc.photoFieldId != null && tc.photoFieldId !== '' ? tc.photoFieldId : null,
    slot1FieldId: tc.slot1FieldId != null && tc.slot1FieldId !== '' ? tc.slot1FieldId : null,
    slot2Fields: Array.isArray(tc.slot2Fields) ? tc.slot2Fields : [],
  };
  if (tc.photoSide) card.photoSide = tc.photoSide;   // kanban has none (photo is always on top)
  return card;
}

// What the picker should render. null = no card configured anywhere; the picker
// falls back to its own default (primary field), exactly as before.
export function resolveLinkPickerCard(config) {
  if (isInheritingPickerCard(config)) return cardFromView(pickerCardSourceView(config));
  return (config && config.linkMiniatureConfig) || null;
}
