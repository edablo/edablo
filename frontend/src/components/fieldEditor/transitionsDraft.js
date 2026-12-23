// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/transitionsDraft.js -- T2538: what the rules editor SHOWS
// and what may be STORED are two lists. A row without a target is on screen while
// a person fills it in; storing the rest around it turned one click on "Add a move"
// into a workflow that allowed people nothing. Pure, tested by
// frontend/scripts/test_transitions_draft.cjs.
import { TRANSITION_AUTOMATION, TRANSITION_CREATE } from '../../widgets/recordWidgets/stepperModel';

/** The two rows a field gets when its FIRST rule is added (the maintainer, 2026-09-19).
 *  They are seeded as ORDINARY VISIBLE RULES, not as behaviour behind a flag:
 *   · the bot may move anything, so no existing automation breaks on the day the
 *     first rule is written -- and a designer who does not want that deletes the
 *     row they can see;
 *   · a record may be CREATED in the first stage, so forms and imports keep
 *     working, while creating straight into a later stage now needs saying so.
 *  Seeding on the first rule rather than on an empty list is what keeps "no rules
 *  = no workflow" true: a field nobody has configured gets nothing at all. */
export function seededDefaults(steps = []) {
  const first = steps.length ? (steps[0].value ?? steps[0]) : '';
  const out = [{ role: TRANSITION_AUTOMATION, from: '*', to: '*' }];
  if (first) out.push({ role: '*', from: TRANSITION_CREATE, to: first });
  return out;
}

const same = (a, b) => a.role === b.role && a.from === b.from && a.to === b.to;

/** The rows on screen after an edit: the first rule brings the seeded ones along. */
export function nextDraft(shown, next, steps) {
  const list = Array.isArray(next) && next.length ? next : null;
  if (list && !(Array.isArray(shown) && shown.length)) return [...seededDefaults(steps), ...list];
  return list;
}

/** The list that may be stored: finished rows only, null = no workflow. While the
 *  field has no stored rules and the person's own row is unfinished, the seeded
 *  rows alone are NOT a workflow. A field that already has rules keeps the
 *  finished ones: dropping them would open it to everybody. */
export function storableRules(stored, draft, steps) {
  const rows = Array.isArray(draft) ? draft : [];
  const done = rows.filter((r) => r && r.to);
  const seeds = seededDefaults(steps);
  const onlySeeds = done.length < rows.length && done.every((r) => seeds.some((s) => same(s, r)));
  if (onlySeeds && !(Array.isArray(stored) && stored.length)) return null;
  return done.length ? done : null;
}
