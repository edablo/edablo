// SPDX-License-Identifier: AGPL-3.0-or-later
// T2332: the per-PLACEMENT override of a link field's "+ New record from picker".
// The field holds the default (FieldEditorModal: allowAddLinked + addRoles); a
// table column, a record-layout / form field and a linked-records widget each
// carry this control and store its answer under `addLinked` in their own config.
// Three answers, and the control can only NARROW the field (utils/roles
// resolveAddLinked is the one reader, add_linked_gate.py its server twin):
//   Inherit from field   -> key absent (says in words what is inherited)
//   Off                  -> { mode: 'off' }
//   Only roles...        -> { mode: 'roles', roles: [...] } through the SAME role
//                           picker and role-list convention as the field's own
//                           "Roles allowed to add" (T2334 P3, the maintainer 2026-12-10):
//                           [] = all roles, ['owner'] = owner only. A role the
//                           field does not allow gains nothing by being ticked --
//                           the resolver checks the field first.
// A field with + New switched off leaves the control present and greyed (T1123:
// a section the host cannot use is shown disabled, never hidden).
import { FS, RolePicker } from './PanelPrimitives';
import { HelpTip } from '../../help/HelpText';
import { addLinkedOverride, addLinkedInheritText, permsFromRoleList, roleListFromPerms } from '../../utils/roles';

export default function AddLinkedOverrideCfg({ field, value, onChange }) {
  const fieldOn = field?.allowAddLinked === true;
  const ov = fieldOn ? addLinkedOverride(value) : null;
  const mode = ov?.mode || 'inherit';
  const options = [
    { value: 'inherit', label: `Inherit from field (${addLinkedInheritText(field)})` },
    { value: 'off', label: 'Off in this place' },
    { value: 'roles', label: 'Only roles…' },
  ];
  const setMode = (m) => {
    if (m === 'off') onChange({ mode: 'off' });
    else if (m === 'roles') onChange({ mode: 'roles', roles: [] });   // starts at All roles, like every role gate
    else onChange(undefined);
  };
  return (
    <div className="space-y-1" data-add-linked-override={fieldOn ? mode : 'field-off'}>
      <div className="flex items-center gap-1">
        <div className={'flex-1 min-w-0' + (fieldOn ? '' : ' opacity-50 pointer-events-none')} aria-disabled={!fieldOn}>
          <FS value={mode} onChange={setMode} options={options} />
        </div>
        <HelpTip id="link.addNewOverride" />
      </div>
      {!fieldOn && (
        <p className="text-2xs text-fg-faint leading-snug">
          + New is switched off on the field. Turn it on in Edit field to use it here.
        </p>
      )}
      {mode === 'roles' && (
        <RolePicker variant="field" title="Roles allowed to add" value={permsFromRoleList(ov?.roles)}
          onChange={(p) => onChange({ mode: 'roles', roles: roleListFromPerms(p) })} />
      )}
    </div>
  );
}
