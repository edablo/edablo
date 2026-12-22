// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formFieldEditable.js
// ONE definition of "is this form field editable" (T900).
//
// A record FORM stores the state as `locked` -- after T896 the Editable toggle
// is ON by default, so an editable field carries NO key at all -- while the
// shared renderer (widgets/recordWidgets/FieldWidget) asks for
// `config.editable === true`. Every surface that renders a form has to bridge
// those two models. Before T900 the runtime modal bridged it inline and the
// DESIGNER did not bridge it at all, so a field marked Editable rendered dead
// (static value, pointer-events-none) in the very screen where it is designed.
//
// Consumers: RecordFormModal (runtime render + the T863 external-seed gate),
// RecordLayoutDesigner (isForm preview). Role checks (canEditByRoles) and
// computed-uidt skips stay with the caller -- those need the field SCHEMA,
// this module only knows the widget CONFIG.

/** currentUser-forced collaborator field (T51 S3b): the server overwrites it
 *  with the submitter, so an editable-looking input would only mislead. */
export function isCurrentUserForced(cfg) {
  return cfg?.defaultMode === 'dynamic' && cfg?.dynamicSource === 'currentUser';
}

/** Can the person filling this form type into this field widget? */
export function formFieldEditable(cfg) {
  return cfg?.locked !== true && !isCurrentUserForced(cfg);
}

/** The widget config as FieldWidget expects it inside a form (adds `editable`,
 *  leaves everything else untouched). */
export function formFieldConfig(cfg) {
  return { ...(cfg ?? {}), editable: formFieldEditable(cfg) };
}
