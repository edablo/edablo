// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/FieldTransitionsPanel.jsx -- T1756
//
// The stage workflow of ONE field, with its own persistence. Two homes: the
// "Edit field…" dialog (where the rule lives) and the Stages widget's setup
// chapter (where a designer configuring the widget looks for it). Same component,
// so the two cannot drift -- the LinkFilterModal precedent (T1258).
//
// ⚠ WHY IT OWNS ITS OWN LOAD AND SAVE instead of joining the field editor's state
// pipeline, which is where a reader would expect it: FieldEditorModal is under a
// state ratchet (test_field_editor_state.cjs, CAP 102, "lower it in the commit
// that earns it; never raise it"), and the honest reading of that rule is that a
// new property earns its own seam rather than a 103rd useState. It costs nothing:
// putFieldMeta writes the envelope and invalidates the cached GET, and the field
// editor's own save re-reads the envelope at save time and copies unknown keys
// verbatim -- so the two writers cannot clobber each other in either order.
// Measured contract, not hope: useFieldSave.js:495 fetches fresh, and
// _norm_field_meta_entry keeps unknown keys ("additive: unknown keys kept
// verbatim for forward compat").
//
// ⚠ OWNER-ONLY, and it says so rather than hiding: /api/field-meta PUT refuses a
// non-owner. A designer could configure these rules yesterday, when they lived in
// the widget, and cannot today -- a real narrowing that comes with moving a rule
// from interface config to data config. Read-only with the reason beats both
// hiding the section (T1123) and offering a save that 403s.
import { useCallback, useEffect, useRef, useState } from 'react';
import TransitionsEditor from './TransitionsEditor';
import { getFieldMeta, putFieldMeta } from '../../api/builder';
import { useAuth } from '../../context/AuthContext';
import { isOwnerRole } from '../../utils/roles';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // KL-698: `steps = []` reaches a hook dep below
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
function seededDefaults(steps) {
  const first = steps.length ? (steps[0].value ?? steps[0]) : '';
  const out = [{ role: TRANSITION_AUTOMATION, from: '*', to: '*' }];
  if (first) out.push({ role: '*', from: TRANSITION_CREATE, to: first });
  return out;
}

export default function FieldTransitionsPanel({ tableId, fieldId, steps = EMPTY_LIST }) {
  const { user } = useAuth();
  const canWrite = isOwnerRole(user);
  const [envelope, setEnvelope] = useState(null);
  const [err, setErr] = useState(null);
  const key = fieldId ? `field_${String(fieldId).replace(/^field_/, '')}` : null;

  useEffect(() => {
    let alive = true;
    if (!tableId) { setEnvelope(null); return undefined; }
    getFieldMeta(tableId)
      .then((d) => { if (alive) setEnvelope(d && typeof d === 'object' ? d : { fields: {} }); })
      .catch(() => { if (alive) setEnvelope({ fields: {} }); });
    return () => { alive = false; };
  }, [tableId]);

  const rules = (key && envelope?.fields?.[key]?.transitions) || null;

  const save = useCallback(async (next) => {
    if (!tableId || !key || !envelope) return;
    const entry = { ...(envelope.fields?.[key] || {}) };
    // Absent key, never an empty list: the two mean opposite things at the write
    // boundary (no workflow vs. a stage nobody may ever leave).
    if (Array.isArray(next) && next.length) entry.transitions = next;
    else delete entry.transitions;
    const body = { ...envelope, fields: { ...(envelope.fields || {}), [key]: entry } };
    setEnvelope(body);
    setErr(null);
    try {
      await putFieldMeta(tableId, body);
    } catch (e) {
      // Said out loud: a rules editor that fails to save in silence is this
      // ticket's own failure mode one level up.
      setErr(e?.message || 'Could not save the rules for this field.');
    }
  }, [tableId, key, envelope]);

  // The FIRST rule brings the two seeded rows with it (see seededDefaults).
  // `steps` is read through a ref rather than named as a dependency: the caller
  // builds it with `.map(...)`, so it is a fresh array every render, and a fresh
  // reference in a dependency array is the KL-698 shape -- harmless in a
  // useCallback, load-bearing the moment somebody moves this into an effect.
  const stepsRef = useRef(steps);
  stepsRef.current = steps;
  const onChange = useCallback((next) => {
    const had = Array.isArray(rules) && rules.length;
    if (!had && Array.isArray(next) && next.length) {
      save([...seededDefaults(stepsRef.current), ...next]);
      return;
    }
    save(next);
  }, [rules, save]);

  if (!tableId || !fieldId) {
    return <span className="text-2xs text-fg-faint leading-snug">Pick the stage field first — the rules belong to it.</span>;
  }
  return (
    <div className="flex flex-col gap-1.5">
      <TransitionsEditor
        value={rules} onChange={onChange} steps={steps} readOnly={!canWrite}
        disabledNote="These rules live on the field, and only an owner may change a field's rules. Ask an owner, or open them under Edit field…." />
      {err && <span className="text-2xs text-danger leading-snug">{err}</span>}
    </div>
  );
}
