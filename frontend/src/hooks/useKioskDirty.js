// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useKioskDirty.js -- one form telling a kiosk page it holds unsaved input
// (T1534 S3).
//
// the maintainer's decision 2026-09-12: a kiosk HOLDS its auto-reload while a form has
// unsaved changes, AND SAYS SO. That needs an answer to "is anything unsaved" from
// OUTSIDE the form, which nothing in this app could give before -- state/kioskMode
// holds the registry, and this is how a form joins it.
//
// ⚠ WHY A HOOK for six lines: every host that needs this is a form, and forms here
// are large -- RecordFormModal sits exactly at its function cap (797), so inline
// this costs it fourteen lines it does not have. As a hook the host pays ONE. The
// second form to need it also pays one, which is the real argument.
//
// DERIVED FROM THE DRAFT, not hooked into the change handler, and that is the whole
// design: a field edited and then edited BACK is NOT dirty, and a handler-set flag
// can never learn that -- it would hold the kiosk forever over a change the user
// already undid. Comparing against the seed answers the question that was asked.
import { useEffect, useId } from 'react';
import { markDirty, clearDirty } from '../state/kioskMode';

import { changedValue, editorDirty } from '../utils/kioskDirtyValue';   // T1693/T1695: pure, gate-loadable

// The registration itself: one slot per mounted instance, marked while `changed`.
// Extracted so both public hooks share it rather than restating it -- the T1534
// constraint (a Set OF KEYS, so a shared key means one form's cleanup ends another
// form's hold) has to be structural in EVERY caller, not a rule each one follows.
// `useId` is unique per component instance, so a collision cannot be written.
function useSlotDirty(key, changed) {
  const uid = useId();
  const slot = key + '#' + uid;
  useEffect(() => (changed ? markDirty(slot) : clearDirty(slot)), [slot, changed]);
}

/**
 * T1693 (the maintainer's decision 2026-09-13, variant (c)): the CHANGED CONTENT of an OPEN
 * editor holds the kiosk -- not the open editor itself.
 *
 * Variant (b), "an open editor is dirty", was rejected for a measured reason: a
 * click into a field and a walk away would freeze a hall screen for good, on the
 * one surface where nobody is there to click it back. So the question this answers
 * is "has this person typed something different", never "is an editor open".
 *
 * ⚠ WHY THE FIELD AND NOT ONLY THE FORM. In a form, a commit writes into the form's
 * draft, which `useKioskDirty` below already covers. In RECORD DETAIL there is no
 * draft at all -- `commit()` sends an immediate single-field PATCH -- so the text in
 * an open editor is the ONLY unsaved state that can exist there. Form-only would
 * leave record detail with no protection, on the surface where the loss is most
 * real. (Reasoning from `open tickets 4`, who own T1534.)
 *
 * ⚠ CALLED FROM FieldWidget WITH `draft` AND `liveVal`: `draft` is null while the
 * editor is closed and only fills once the person types, so "nothing typed yet" and
 * "no editor" are the same null and neither holds. That is what keeps this (c) and
 * not (b). `liveVal` is the committed value the editor was opened on.
 *
 * @param key  a readable LABEL for this editor; identity comes from useId
 * @param a    what is in the editor now (null when it is closed)
 * @param b    the committed value it was opened on
 */
/**
 * T1695: the same decision (c) as above, for an editor whose OPEN-ness is a fact
 * the caller already holds instead of something inferable from the value.
 *
 * ⚠ WHY NOT useKioskDirtyValue FOR THIS. That one reads `a === null` as "no
 * editor is open", which works where null cannot ALSO mean "the person cleared the
 * box".
 * A TABLE CELL is exactly where it cannot: clearing a cell that held text is a real
 * unsaved change, and encoding it as null would report the most deliberate edit on
 * the surface as "nothing is open". Passing the open flag separately costs one
 * argument and removes the ambiguity instead of documenting it.
 *
 * @param key   a readable LABEL for this editor; identity comes from useId
 * @param open  is an editor actually open here (a fact, not a guess)
 * @param now   what is in the editor at this moment
 * @param seed  the committed value it was opened on
 */
export function useKioskDirtyEditor(key, open, now, seed) {
  useSlotDirty(key, editorDirty(open, now, seed));
}

export function useKioskDirtyValue(key, a, b) {
  // ⚠ `a === null` means NO EDITOR IS OPEN, and it has to be checked BEFORE the
  // comparison. Without this line every field holding a committed value compares
  // null against that value, reports a change, and holds the kiosk forever -- on
  // every record-detail page, permanently, which is the exact outcome variant (b)
  // was rejected for. Nearly shipped: my first harness assertion for this case was
  // malformed (`=== true === false ||`) and passed over it.
  useSlotDirty(key, a !== null && changedValue(a, b));
}

/**
 * @param key      a LABEL for this form (what it is), not an identity -- see below
 * @param draft    the user's current input, keyed as the seed is
 * @param seedRef  ref holding what the form was seeded with (its "unchanged" state)
 */
export default function useKioskDirty(key, draft, seedRef) {
  // ⚠ THE REGISTRATION IS PER MOUNTED FORM, and it has to be structural rather
  // than a rule the caller follows. The registry is a Set OF KEYS, so two forms
  // sharing a key share one entry: the first to go clean or unmount deletes it
  // while the other is still dirty, the hold silently ends, and the kiosk reloads
  // over unsaved input -- the exact loss this feature exists to prevent, arriving
  // quietly and only when two forms are open.
  // That was reachable from the only call site: RecordFormModal keys on
  // `'recordform:' + (formId ?? tableId ?? '?')`, so two add-record forms on the
  // SAME table collide, and two with neither id both land on `recordform:?`.
  // This used to be a docstring line saying "two open forms must not share one",
  // which is a contract the caller can break by accident and nothing checks.
  // useId is unique per component instance, so a collision can no longer be
  // written; the caller's key stays as a readable label.
  const seeded = (seedRef && seedRef.current) || {};
    // ⚠ ABSENT AND EMPTY ARE THE SAME STATE, and conflating them the other way
    // froze the kiosk permanently -- the worst of the three outcomes the decision
    // weighed. A field the user types into and then CLEARS leaves `{Name: ''}` in
    // the draft while the seed never had that key, so a plain `!==` reads '' vs
    // undefined as a change: the form is back to how it opened, the banner stays
    // up, and the page never refreshes again. Measured in a browser on a real
    // form (T1534 point 5) by the reverse control, not by reading this code --
    // the forward assertion "typing raises the banner" passes either way.
    // Keys from BOTH sides: a key dropped from the draft is a change too, and
    // iterating the draft alone could never see it.
  // Keys from BOTH sides: a key dropped from the draft is a change too, and
  // iterating the draft alone could never see it.
  const keys = new Set([...Object.keys(draft || {}), ...Object.keys(seeded)]);
  const changed = [...keys].some(k => changedValue((draft || {})[k], seeded[k]));
  // markDirty returns its own un-register, so the cleanup covers unmount, submit
  // and clear alike. A forgotten clear would freeze the kiosk permanently, which
  // is the worst of the three outcomes the decision weighed.
  useSlotDirty(key, changed);
}
