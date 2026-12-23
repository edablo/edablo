// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * recordWidgets/stepperModel.js -- T1531
 *
 * The stage path of one record: which steps exist, where this record stands, and
 * which moves THIS viewer is allowed to make. No React, no fetching -- so the
 * rules can be asserted without a browser, which is the only reason they can be
 * asserted at all.
 *
 * ── WHAT MAINTAINER DECIDED, 2026-09-12 (ticket lines 223+, with the rejected
 *    variants, which is where two of these rules actually come from) ──────────
 *  · THE WHOLE PATH is shown -- past, current and future. Rejected: "current and
 *    next only", and ALSO "the whole path, but collapsible". The second rejection
 *    matters here: it is the compromise a reader would reach for at eight stages,
 *    and it is already answered.
 *  · `allowedTransitions` per role lived in the WIDGET's settings, not in the
 *    field's rules -- two steppers on one field may legitimately differ.
 *    ⚠ REVERSED 2026-09-19 (T1756): they live on the FIELD now. See below.
 *  · The stamp {byField, atField} is OPTIONAL. A stepper with no stamp fields
 *    named MUST work; a tenant without those columns must not see an error.
 *
 * ⚠ AND THE ONE THAT IS EASY TO GET BACKWARDS: "no per-transition rules for now"
 * was REJECTED. So a stepper with no rules configured allows NOTHING -- it is a
 * read-only path, not an open one. The tempting default (no rules = anyone may
 * move anywhere) is precisely the variant that was turned down, and it fails in
 * the dangerous direction: a half-configured widget would hand every viewer every
 * transition. `canPick` on StepBar defaults the same way, for the same reason.
 *
 * ⚠⚠ AND THE ONE THAT DECIDES WHAT THIS FILE IS FOR -- REVERSED by the maintainer,
 * 2026-09-19 (T1750 pt 6, ticket T1756). `allowedTransitions` IS ENFORCED ON THE
 * SERVER at every field write. The previous decision (T1699, 2026-09-14) said the
 * opposite -- "a UI consistency rule, not a security boundary" -- and is kept
 * here in one line rather than deleted, because a reader who met the old wording
 * anywhere else has to be able to tell which sentence is the current one.
 *
 * ⚠ AND THE CONSEQUENCE THAT CHANGES THIS FILE: the rule no longer lives in the
 * WIDGET's config. It lives on the FIELD (field_meta.transitions), because the
 * write boundary is per FIELD -- a rule the widget owns guards the widget's
 * button and nothing else, and the same stage column is editable in an ordinary
 * table cell one screen away (KL-589, T1367, and T1751 the same week). The 2026-
 * 09-12 decision that put the rules in the widget ("two steppers on one field may
 * legitimately differ") is what got reversed: that flexibility is exactly what
 * makes a rule unenforceable, because the server has one field and two answers.
 * `transitionsFor` below is the single reader, and it still accepts a widget
 * config so a layout saved before the migration keeps working.
 *
 * WHAT DID NOT CHANGE, said because it is easy to assume it did: this file is
 * still the UI half. The server does not import it; the authority is Python
 * (validate.py), and this mirrors it the way utils/roles mirrors permissions.py.
 * A disagreement between the two is a bug in whichever drifted, not a fallback.
 *
 * Same family: T1639 (a form creating a row past the per-widget gate), T1269, and
 * T1535 S2, which reached for this same phrase about its own case.
 */

/** Steps in the order the field's options are defined -- that order IS the path.
 *  A non-select field has no path, and says so by returning nothing. */
export function pathSteps(field) {
  const opts = field && Array.isArray(field.options) ? field.options : null;
  if (!opts || field.uidt !== 'SingleSelect') return [];
  return opts.map((o) => ({ value: o.title, label: o.title, color: o.color || null }));
}

/** Where the record stands. -1 means "the stored value is not on this path" --
 *  which happens for real (an option renamed or deleted under a live record) and
 *  is NOT the same as "at the start". Callers must not treat it as step 0: that
 *  would silently claim progress the record never made. */
export function currentIndex(steps, value) {
  // Also belt and braces: String(null) is 'null' and String('') is '', neither of
  // which is an option title, so findIndex already answers -1. Kept for the same
  // reason as above -- it names the rule where it is read, not where it fires.
  if (value === null || value === undefined || value === '') return -1;
  const v = typeof value === 'object' ? (value.title ?? value.value ?? '') : value;
  return steps.findIndex((s) => s.value === String(v));
}

/** T1756 reserved tokens, mirrored from backend/field_meta_schema.py. Both name
 *  something that has no natural value, and both are VISIBLE rows in the editor
 *  rather than hidden behaviour (the maintainer, 2026-09-19):
 *   · AUTOMATION is a pseudo-ROLE -- the workflow bot writes without a session,
 *     so it has no role to match; giving it a name is what lets a designer say
 *     what the bot may do, and see that they said it.
 *   · CREATE is a pseudo-STAGE -- the `from` of a record that does not exist yet,
 *     so that "which stage may a record be created in" is configured as a rule
 *     like every other move instead of as a rule about rules.
 *  ⚠ A CREATE rule must never be offered as a move to an EXISTING record, which
 *  is why allowedTargets skips it below: a record already on the path cannot
 *  enter the path again, and offering it would put a button on screen that the
 *  server refuses. */
export const TRANSITION_AUTOMATION = 'automation';
export const TRANSITION_CREATE = '__create__';

/** T1756: WHERE the rules come from -- one reader, so no surface has to know.
 *  The FIELD owns them (field_meta.transitions, mirrored onto the schema entry by
 *  utils/fieldMeta.applyFieldMeta). The widget's OWN list is accepted as a
 *  FALLBACK for a record layout saved before the migration: that config was the
 *  only home until T1756, and a layout nobody has re-saved must not silently lose
 *  its rules.
 *  ⚠ It takes the legacy LIST, not the whole config object, and that is not
 *  cosmetic: callers pass the result into a hook dependency, and a `config = {}`
 *  default is a fresh reference every render (KL-698, caught by
 *  check_config_defaults on this very commit).
 *  ⚠ The field WINS when both carry rules -- not merged. Merging would let a
 *  widget widen what the server enforces, which is the whole failure this ticket
 *  removes: the client would offer a move the server then refuses, and the user
 *  would read that as a broken button rather than as a rule. */
export function transitionsFor(field, legacyRules = null) {
  const onField = field && Array.isArray(field.transitions) ? field.transitions : null;
  if (onField && onField.length) return onField;
  return (Array.isArray(legacyRules) && legacyRules.length) ? legacyRules : [];
}

/** Transitions are a flat list of {role, from, to}; `from`/`role` may be '*'.
 *  Flat because the designer edits them one line at a time, and because a nested
 *  shape would have to be flattened here anyway to answer this question. */
export function allowedTargets({ steps = [], index = -1, roles = [], rules = [] }) {
  // ⚠ Belt and braces, and said so on purpose: with an empty list the loop below
  // yields nothing anyway, so DELETING this line changes no answer. It stays
  // because it states the decision (no rules = nothing moves) at the top of the
  // function where a reader looks -- but nobody should later "prove" it
  // load-bearing with a mutation, because it is not. Measured 2026-09-12.
  if (!Array.isArray(rules) || !rules.length) return [];
  if (index < 0) return [];                                 // off-path: no position to move FROM
  const from = steps[index]?.value;
  const mine = new Set(roles.map(String));
  // T1758: OWNER BYPASSES, and this file did not know it -- found by the
  // cross-language parity fixture, not by anybody reading either side. The
  // server has bypassed for the owner since T1756 (it is what every role gate in
  // this codebase does), so the panel was STRICTER than the boundary: an owner
  // saw only the configured moves while the server would have taken any of them.
  // The failure direction is the quiet one -- the owner concludes the feature is
  // broken rather than that a rule is being enforced, and there is nothing on
  // screen to correct them.
  if (mine.has('owner')) {
    return steps.map((s, i) => ({ ...s, index: i })).filter((_s, i) => i !== index);
  }
  const out = [];
  const take = (i) => {
    if (i < 0 || i === index) return;                       // unknown target, or a move to where we already are
    const v = steps[i].value;
    if (!out.some((o) => o.value === v)) out.push({ ...steps[i], index: i });
  };
  for (const r of rules) {
    if (!r || !r.to) continue;
    if (r.from === TRANSITION_CREATE) continue;   // an ENTRY rule: it governs create, never a move
    if (r.role === TRANSITION_AUTOMATION) continue;   // the bot's permission, never a human's button
    if (r.role && r.role !== '*' && !mine.has(String(r.role))) continue;
    if (r.from && r.from !== '*' && r.from !== from) continue;
    // T1758: `to: '*'` means EVERY step, and this file did not know that until the
    // cross-language parity fixture asked. The server has honoured it since T1756
    // (it is the shape of the seeded automation row), so a designer writing
    // "role1, from Nowe, to anywhere" got a write the server allowed and a button
    // the panel never offered -- the exact half-state this ticket exists to remove,
    // pointing the other way. Found by the fixture before the gate's first run,
    // which is the argument for writing the cases before the second implementation.
    if (r.to === '*') { steps.forEach((_s, i) => take(i)); continue; }
    take(steps.findIndex((s) => s.value === r.to));
  }
  return out;
}

/** T1758: every step on the path, annotated with whether THIS viewer may move
 *  there from where the record stands -- and, when not, why.
 *
 *  ⚠ WHY ANNOTATED AND NOT FILTERED, which is the whole decision (the maintainer,
 *  2026-09-19): an unreachable stage is GREYED, never hidden. A filtered list
 *  answers "these are the stages" and is lying by omission -- the user cannot
 *  tell a stage that does not exist from one their role may not reach, so the
 *  configuration looks like a missing feature and the support question is
 *  "where did Done go". The same rule the setup panels follow (T1123: present
 *  and disabled, never absent), applied to data instead of to setup.
 *
 *  Built on allowedTargets so there is ONE rule reader: this function decides
 *  PRESENTATION, that one decides PERMISSION, and if they ever disagree the
 *  bug is here.
 *
 *  `rules` empty/absent -> every step reachable, because a field with no
 *  workflow restricts nothing (the same "absent == unrestricted" the server
 *  uses). The CURRENT step is always reachable: writing the value a row
 *  already holds is not a move, and the server agrees (_transition_errors
 *  skips old == new). */
export function reachableTargets({ steps = [], value = null, roles = [], rules = [] }) {
  const list = Array.isArray(steps) ? steps : [];
  if (!Array.isArray(rules) || !rules.length) {
    return list.map((s) => ({ ...s, reachable: true, from: null }));
  }
  const index = currentIndex(list, value);
  const from = index >= 0 ? list[index]?.value : null;
  const ok = new Set(allowedTargets({ steps: list, index, roles, rules }).map((t) => t.value));
  return list.map((s, i) => ({
    ...s,
    reachable: i === index || ok.has(s.value),
    from,                       // the stage the hint names; null when off-path
  }));
}

/** T2543: the setup stores a stamp column as a field ID ('field_123'); the write
 *  needs its live TITLE (the server refuses any other key, T2439). An older
 *  config may hold the title itself, so that is read too. A column that is gone,
 *  or that this viewer may not see, is named in `missing` -- never dropped in
 *  silence. */
export function resolveStamp(stamp, schemaMap = {}) {
  const find = (ref) => {
    if (!ref) return null;
    const f = schemaMap[String(ref)] || Object.values(schemaMap).find((x) => x && x.title === ref);
    return f && f.title && !f._restricted ? f : null;
  };
  const by = find(stamp?.byField), at = find(stamp?.atField);
  const missing = [];
  if (stamp?.byField && !by) missing.push('Moved by');
  if (stamp?.atField && !at) missing.push('Moved at');
  return { byField: by?.title ?? null, atField: at?.title ?? null, atIsDate: at?.uidt === 'Date', missing };
}

/** The patch a transition writes: the field itself, plus the stamp WHEN the
 *  designer named the columns. Absent stamp config writes nothing extra -- the
 *  widget must work without it, so this returns a patch that is still valid. */
export function transitionPatch({ fieldTitle, to, stamp = null, user = null, now = null, atIsDate = false }) {
  if (!fieldTitle || !to) return null;
  const patch = { [fieldTitle]: to };
  const by = stamp && stamp.byField, at = stamp && stamp.atField;
  if (by) patch[by] = (user && (user.name || user.email)) || '';
  if (at) {
    const d = now instanceof Date ? now : new Date(now || Date.now());
    // T2063: a date-only column takes 'YYYY-MM-DD' (the LOCAL day) -- a full
    // ISO datetime there is a Baserow 422 "Date has wrong format".
    const p2 = (n) => String(n).padStart(2, '0');
    patch[at] = atIsDate ? d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()) : d.toISOString();
  }
  return patch;
}
