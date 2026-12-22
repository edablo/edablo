// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/TransitionsEditor.jsx -- T1756
//
// The stage WORKFLOW of a single-select field: which moves each role may make,
// as a flat list of {role, from, to}. ONE editor with two homes -- "Edit field…"
// (where the rule now lives) and the Stages widget's setup chapter (where the
// designer configuring the widget looks for it). Same precedent and the same
// reason as LinkFilterModal, which T1258 put in two panels rather than writing a
// second copy: two copies of a rules editor drift, and the drift shows up as a
// rule that means different things depending on which screen wrote it.
//
// ⚠ WHY IT CAN BE READ-ONLY, which is not a styling choice: `field_meta` is
// written by an OWNER-ONLY endpoint (router_recordform.put_field_meta). A
// designer who is not an owner can configure the widget but may not write the
// field's rules -- so the widget's setup chapter renders this greyed with the
// reason rather than hiding it, per the house rule that a setup section the host
// cannot use is PRESENT and disabled, never absent (T1123, the maintainer 2026-08-22). An
// editor that 403s on save would be the worse half of both options.
//
// ⚠ EMPTY LIST vs NO LIST -- the distinction the whole feature rests on. No list
// = this field has no workflow and anything goes. A list = only what it names is
// allowed. So "remove the last rule" must delete the KEY, not store `[]`, or the
// designer would have silently frozen the column for everyone. The normaliser
// enforces that too (field_meta_schema._rule_transitions), belt and braces,
// because this editor is not the only writer of that file.
import { Plus, Trash2 } from 'lucide-react';
import { Select } from '../FieldPrimitives';
import { activeRoles, roleLabel } from '../../utils/roles';
import { TRANSITION_AUTOMATION, TRANSITION_CREATE } from '../../widgets/recordWidgets/stepperModel';

const ANY = { value: '*', label: 'any role' };
// T1756: the bot is a row in the same list as every role, by decision -- a caller
// that can write must be visible where the permissions are written, or the rule
// "automations may do anything" ends up true and unwritten.
const BOT = { value: TRANSITION_AUTOMATION, label: 'Automations' };
const ANY_FROM = { value: '*', label: 'any stage' };
// ...and the entry point is a row too: the `from` of a record that does not exist
// yet. Without it, "which stage may a record be CREATED in" would be a second
// kind of setting, and the answer would default to "any" in silence.
const NEW_FROM = { value: TRANSITION_CREATE, label: 'new record (create)' };
const ANY_TO = { value: '*', label: 'any stage' };
const PICK = { value: '', label: '— select —' };

/** `steps` are the field's option titles in path order; `value` the stored list.
 *  onChange receives the next list, or null when it would be empty -- callers
 *  store null/undefined as "no key", never an empty array (see the header). */
export default function TransitionsEditor({ value = null, onChange, steps = [], readOnly = false, disabledNote = null }) {
  const rules = Array.isArray(value) ? value : [];
  const emit = (next) => onChange(next.length ? next : null);
  const setRule = (i, p) => emit(rules.map((r, k) => (k === i ? { ...r, ...p } : r)));
  const stepOpts = steps.map((s) => ({ value: s.value ?? s, label: s.label ?? s.value ?? s }));
  // The role list is the tenant's ACTIVE slots under their own labels -- the same
  // vocabulary every other role control speaks (utils/roles.activeRoles), so a
  // renamed or deactivated slot needs no change here.
  const roleOpts = [ANY, ...activeRoles().map((r) => ({ value: r, label: roleLabel(r) })), BOT];

  return (
    <div className="flex flex-col gap-1.5">
      {rules.length === 0 && (
        <span className="text-2xs text-fg-faint leading-snug">
          No rules: this field has no workflow and any role may set any stage.
          Add one and only the moves listed here are allowed — everywhere, not just in the widget.
          Two rows come with the first one: what automations may do, and which stage a new record
          may be created in. Both are ordinary rules; delete them if they are wrong for this field.
        </span>
      )}
      {rules.map((r, i) => (
        <div key={i} className="flex items-center gap-1.5 min-w-0">
          <Select density="form" className="flex-1 min-w-0" disabled={readOnly}
                  value={r.role ?? '*'} onChange={(v) => setRule(i, { role: v })} options={roleOpts} />
          <Select density="form" className="flex-1 min-w-0" disabled={readOnly}
                  value={r.from ?? '*'} onChange={(v) => setRule(i, { from: v })} options={[ANY_FROM, NEW_FROM, ...stepOpts]} />
          <Select density="form" className="flex-1 min-w-0" disabled={readOnly}
                  value={r.to ?? ''} onChange={(v) => setRule(i, { to: v })} options={[PICK, ANY_TO, ...stepOpts]} />
          {!readOnly && (
            <button type="button" className="shrink-0 p-1 rounded-lg text-fg-faint hover:text-danger"
                    onClick={() => emit(rules.filter((_, k) => k !== i))} title="Remove this rule">
              <Trash2 size={14} />
            </button>
          )}
        </div>
      ))}
      {!readOnly && (
        <button type="button" className="inline-flex items-center gap-1 px-2 h-7 rounded-lg border border-line text-xs text-fg-2 self-start"
                onClick={() => emit([...rules, { role: '*', from: '*', to: '' }])}>
          <Plus size={14} /> Add a move
        </button>
      )}
      {readOnly && disabledNote && (
        <span className="text-2xs text-fg-faint leading-snug">{disabledNote}</span>
      )}
    </div>
  );
}
