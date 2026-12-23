// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/FieldTransitionsPanel.jsx -- T1756
//
// The stage workflow of ONE field. Two homes: the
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
//
// T2538: WHEN it saves depends on the home. The Stages setup has no Save button, so
// there every finished change is stored at once. "Edit field…" has one, so there the
// panel only leaves the result in `pendingRef` ({draft, value}) and useFieldSave
// stores it with "Save changes" -- Cancel leaves the field as it was. A ref and not
// a state of the modal, for the ratchet named above.
import { useCallback, useEffect, useState } from 'react';
import TransitionsEditor from './TransitionsEditor';
import { getFieldMeta, putFieldMeta } from '../../api/builder';
import { useAuth } from '../../context/AuthContext';
import { isOwnerRole } from '../../utils/roles';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // KL-698: `steps = []` reaches a hook dep below
import { nextDraft, storableRules } from './transitionsDraft';   // T2538

export default function FieldTransitionsPanel({ tableId, fieldId, steps = EMPTY_LIST, pendingRef = null }) {
  const { user } = useAuth();
  const canWrite = isOwnerRole(user);
  const [envelope, setEnvelope] = useState(null);
  const [err, setErr] = useState(null);
  const [draft, setDraft] = useState(() => pendingRef?.current?.draft ?? null);   // {key, rules}: the rows on screen once edited
  const key = fieldId ? `field_${String(fieldId).replace(/^field_/, '')}` : null;

  useEffect(() => {
    let alive = true;
    if (!tableId) { setEnvelope(null); return undefined; }
    getFieldMeta(tableId)
      .then((d) => { if (alive) setEnvelope(d && typeof d === 'object' ? d : { fields: {} }); })
      .catch(() => {
        // T2538: NOT an empty envelope -- saving over that would delete every rule of the table.
        if (alive) { setEnvelope(null); setErr('Could not load the rules of this field. Open it again.'); }
      });
    return () => { alive = false; };
  }, [tableId]);

  const stored = (key && envelope?.fields?.[key]?.transitions) || null;
  const rules = draft && draft.key === key ? draft.rules : stored;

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
      setEnvelope(envelope);   // not stored: the next change must try again
      // Said out loud: a rules editor that fails to save in silence is this
      // ticket's own failure mode one level up.
      setErr(e?.message || 'Could not save the rules for this field.');
    }
  }, [tableId, key, envelope]);

  const onChange = (next) => {
    if (!envelope) return;   // still loading: what is stored is not known yet
    const shown = { key, rules: nextDraft(rules, next, steps) };
    const value = storableRules(stored, shown.rules, steps);
    setDraft(shown);
    if (pendingRef) { pendingRef.current = { draft: shown, value }; return; }
    if (JSON.stringify(value) !== JSON.stringify(stored)) save(value);
  };

  if (!tableId || !fieldId) {
    return <span className="text-2xs text-fg-faint leading-snug">Pick the stage field first — the rules belong to it.</span>;
  }
  return (
    <div className="flex flex-col gap-1.5">
      <TransitionsEditor
        value={rules} onChange={onChange} steps={steps} readOnly={!canWrite}
        disabledNote="These rules live on the field, and only an owner may change a field's rules. Ask an owner, or open them under Edit field…." />
      {Array.isArray(rules) && rules.some((r) => !r.to) && (
        <span className="text-2xs text-fg-faint leading-snug" data-transition-unfinished="">Choose where the move goes. A rule without a target stage is not saved.</span>
      )}
      {err && <span className="text-2xs text-danger leading-snug">{err}</span>}
    </div>
  );
}
