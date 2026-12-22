// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/linkOps.js — T1242 (the maintainer's decision, 2026-08-29: "dla link i unlink
// default ON").
//
// ONE reading of the two link-operation flags, for every widget that renders a
// link. There used to be two, with OPPOSITE meanings for the same key name:
//   - `field` widget:  config.allowLink !== false   -> absent = ALLOWED  (T909/T921)
//   - `linked` widget: !!typeConfig.allowLink       -> absent = FORBIDDEN
// so the same link, shown through two widget types, defaulted to opposite
// answers about whether anyone could attach anything -- and the field <-> linked
// conversion (T750) walked a designer across that line without saying so.
//
// Opt-out wins: absence means allowed, and forbidding is an explicit `false`.
// That is the friendlier default for a designer who just placed a link field,
// and it is the one the field widget has always had, so the flip changes the
// `linked` widget only.
//
// The flags are PRESENTATION. Whether a user may really attach or detach is
// decided by canMutateLinks and the per-op role gate (allowLinkPerms /
// allowUnlinkPerms) next to the call sites -- this helper only answers "did the
// designer turn this affordance off".
export function linkOpAllowed(cfg, key) {
  return cfg?.[key] !== false;
}
