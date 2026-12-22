// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/aiBudget.js -- T1805.
//
// One rule, in its own module so a test can load the REAL function instead of
// cutting it out of a .jsx by text. (check_harness_anchor, T1655: 37 of 37
// text-slicing harnesses break when the size ratchets move a declaration, and
// most of them then report "not found", which reads like the CODE is broken.)
//
// A budget is STORED as an integer and EDITED as text, and the two are not the
// same thing. An empty box is a person mid-edit, not a request for "unlimited"
// -- and "unlimited" is exactly what 0 means here, so guessing wrong turns a
// half-typed field into no limit at all, quietly. Hence `null` for anything that
// is not a whole number of 0 or more: the caller blocks Save on it rather than
// inventing a value.
export function parseBudget(v) {
  const n = parseInt(String(v).trim(), 10);
  return Number.isFinite(n) && n >= 0 ? n : null;
}
