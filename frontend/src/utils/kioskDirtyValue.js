// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/kioskDirtyValue.js
// T1693: "has this person typed something different", as a pure function.
//
// Dependency-free ON PURPOSE, like utils/commandPalette.js and utils/anchorVisible.js:
// the hook that uses it imports React, so a `.cjs` gate cannot load it -- and a rule
// that can only be exercised through a browser is a rule nobody exercises. The
// reverse control that matters here (type, then UNDO, and the hold must END) is
// exactly the assertion a forward-only browser test passes over.
//
// ⚠ ABSENT AND EMPTY ARE ONE STATE (KL-971), and this is the second floor it has had
// to be applied on. Typing "X" into a field whose committed value is null and then
// clearing it leaves '' against null; a plain !== reads that as a change, the hold
// never ends, and a screen in a hall stops refreshing for good. The forward assertion
// ("typing raises the banner") passes either way.

/** True when neither side holds anything a person would call a value. */
export const emptyish = (v) => v == null || v === '' || (Array.isArray(v) && v.length === 0);

/** True when `a` differs from `b` in a way worth holding a kiosk for. */
export function changedValue(a, b) {
  return (emptyish(a) && emptyish(b)) ? false : a !== b;
}

// T1695: the whole rule for an editor whose open-ness is a FACT the caller holds,
// composed HERE rather than in the hook, so a .cjs gate can execute the real thing
// instead of restating it. A harness that redefines the predicate it is checking
// agrees with itself forever -- it proves the decision was written down, never that
// the code implements it.
//
// `open` is passed rather than inferred because a table cell is where inferring it
// breaks: clearing a cell that held text is the most deliberate edit on that
// surface, and it produces the very null that "no editor is open" would claim.
export const editorDirty = (open, now, seed) => !!open && changedValue(now, seed);
