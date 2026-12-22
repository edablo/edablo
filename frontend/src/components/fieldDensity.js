// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldDensity.js — the DENSITY map and class helpers for form
// controls (T968), split out of FieldPrimitives.jsx so that PLAIN-JS modules
// can consume the map too: fieldEditor/catalog.js exports its class strings to
// a family of panels and may be pulled into node-side tooling, where a .jsx
// import would not parse. Tokens are data; the <Select> component stays in
// FieldPrimitives.jsx, which re-exports everything from here so components
// keep a single import path.
//
//   inline  h-7 (28px)  text-xs  px-2   toolbars, filter rows, chip bars --
//                                        the height of an icon button and of a
//                                        MenuItem row (T963)
//   form    h-9 (36px)  text-sm  px-3   labelled fields in panels and dialogs
//
// Height + flex centring instead of py-*: padding times line-height produced
// four heights (22/26/30/38) out of two intentions. Change this map and every
// migrated control follows -- the one-line answer to "if I ever decide on ONE
// size" (the maintainer, 2026-08-08).

export const DENSITY = {
  inline: { box: 'h-7', text: 'text-xs', px: 'px-2' },
  form:   { box: 'h-9', text: 'text-sm', px: 'px-3' },
};

const BASE =
  'border border-line rounded-lg bg-surface focus:outline-none focus:border-accent min-w-0';

/** Class string for a native <select>. */
export function selectCls(density = 'inline', extra = '') {
  const d = DENSITY[density] || DENSITY.inline;
  return `${d.box} ${d.text} ${d.px} ${BASE} cursor-pointer disabled:opacity-50 ${extra}`.trim();
}

/** Class string for a native <input>. */
export function inputCls(density = 'inline', extra = '') {
  const d = DENSITY[density] || DENSITY.inline;
  return `${d.box} ${d.text} ${d.px} ${BASE} ${extra}`.trim();
}

/** Class string for a ghost BUTTON standing in a control row (T1491): the same
 *  height and padding as the boxes beside it, plus the two states a box does not
 *  have. `boxCls` was the near-miss it kept being written next to -- it has no
 *  hover and no disabled, so reusing it would have quietly dropped both.
 *
 *  It deliberately does NOT set a text size, which is the one place it departs
 *  from its siblings: all nine copies inherited theirs, and adding `text-xs`
 *  here would be a visible change to four widgets rather than a move of the same
 *  value into one place. That unification is a decision about appearance, and it
 *  belongs to whoever makes it on purpose. */
export function btnCls(density = 'inline', extra = '') {
  const d = DENSITY[density] || DENSITY.inline;
  return `inline-flex items-center gap-1 rounded-lg border border-line ${d.px} ${d.box} text-fg-2 hover:bg-surface-2 ${extra}`.trim();
}

/** Class string for a read-only box standing IN a control row (a locked field
 *  label, a "this record" placeholder). Same metrics, so the row stays level. */
export function boxCls(density = 'inline', extra = '') {
  const d = DENSITY[density] || DENSITY.inline;
  return `${d.box} ${d.text} ${d.px} flex items-center border border-line rounded-lg min-w-0 ${extra}`.trim();
}
