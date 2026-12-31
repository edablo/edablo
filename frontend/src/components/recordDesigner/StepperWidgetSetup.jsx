// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/StepperWidgetSetup.jsx -- the Stages widget's setup
// chapter (T1531). Lives beside StatWidgetSetup in the room that seam made; the
// inspector keeps a one-line call.
//
// ⚠ T1756 REVERSED the decision this file was built on. The maintainer, 2026-09-12, put
// the transition rules in THIS WIDGET's settings ("two steppers on one field may
// legitimately differ"), knowing the cost the option named: the same rules get
// written more than once. The maintainer, 2026-09-19 (T1750 pt 6): the rules are enforced
// on the SERVER at every write, which makes that flexibility impossible -- the
// server has one field and would have two answers. So the rules moved to the
// FIELD (field_meta.transitions) and this chapter now EDITS THE FIELD.
//
// What survives unchanged: the stage field picker and the optional stamp, which
// are genuinely this widget's, and the rule that an empty list means no workflow.
//
// ⚠ AND THE CONSEQUENCE NOBODY WOULD GUESS FROM THE TICKET: field_meta is written
// by an OWNER-ONLY endpoint (router_recordform.put_field_meta). A designer who is
// not an owner could configure these rules yesterday and cannot today -- not a
// bug and not an oversight, but a narrowing that comes with moving a rule from
// interface config to data config. The chapter therefore renders the rules
// READ-ONLY with the reason for a non-owner, rather than hiding them or offering
// an editor whose save would 403 (T1123, the maintainer 2026-08-22: a setup section the
// host cannot use is present and disabled, never absent).
import { F, SetupGroup, ToggleRow } from '../widgetConfig/PanelPrimitives';
import { Select } from '../FieldPrimitives';
import { HelpNote } from '../../help/HelpText';
import FieldTransitionsPanel from '../fieldEditor/FieldTransitionsPanel';

const EMPTY = { value: '', label: '— none —' };

export default function StepperWidgetSetup({ setupWidget, setupId, patchConfig, fields = [], tableId = null }) {
  const c = setupWidget.config ?? {};
  const ch = (p) => patchConfig(setupId, p);
  const field = fields.find((f) => String(f.id) === String(c.fieldId)) || null;
  const steps = (field && Array.isArray(field.options) ? field.options : []).map((o) => ({ value: o.title, label: o.title }));

  const selects = [EMPTY, ...fields.filter((f) => f.uidt === 'SingleSelect').map((f) => ({ value: f.id, label: f.title }))];
  // Any column can hold the stamp; a text column takes a name and a date column a
  // timestamp. Deliberately not narrowed to one type: the decision says a tenant
  // WITHOUT the right columns must not be blocked, so the picker does not pretend
  // to know better than the tenant's schema.
  const anyField = [EMPTY, ...fields.map((f) => ({ value: f.id, label: f.title }))];

  return (<>
    <SetupGroup label="Stage path">
      <F label="Stage field"
         children={<Select density="form" className="w-full" value={c.fieldId ?? ''}
                           onChange={(v) => ch({ fieldId: v })} options={selects} />}
         hint="The single-select field whose options are the path. Option order IS step order." />
      <ToggleRow label="No buttons without rules" on={!!c.pathOnly} set={(v) => ch({ pathOnly: v })}
                 hint="While the field has no rules, show the path without the grey buttons under it." />
    </SetupGroup>
    <SetupGroup label="Who may move it">
      <HelpNote id="stages.transitions" />
      <FieldTransitionsPanel tableId={tableId} fieldId={c.fieldId} steps={steps} />
    </SetupGroup>
    <SetupGroup label="Record who and when (optional)">
      <F label="Moved by"
         children={<Select density="form" className="w-full" value={c.stamp?.byField ?? ''}
                           onChange={(v) => ch({ stamp: { ...(c.stamp ?? {}), byField: v } })} options={anyField} />}
         hint="You can leave this empty. The widget works without it." />
      <F label="Moved at"
         children={<Select density="form" className="w-full" value={c.stamp?.atField ?? ''}
                           onChange={(v) => ch({ stamp: { ...(c.stamp ?? {}), atField: v } })} options={anyField} />}
         hint="A date/time column. The record's history already logs every change; this is for showing it on the record." />
    </SetupGroup>
  </>);
}
