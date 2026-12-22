// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useCurrentPerson.js -- T1931: the signed-in user as a ROW of the
// workspace's declared People table (Workspace > Roles, T1762).
//
//   useCurrentPerson(enabled)  -> { tableId, rowId, state } | null while loading
//   usePersonForm(form, ...)   -> the form as THIS account fills it in
//   useCollaboratorSeed(user)  -> { id, name } for a collaborator field (T51 S3b)
//   useCurrentPersonLinks(...) -> shows that person in the link fields of a
//                                 create form set to Auto: Signed-in person
//
// Display only. backend/form_submitter.py resolves the person again from the
// session on submit. When the account IS a person, whatever the client sent is
// ignored; when it is not (state "missing", a shared workshop login), the field
// is an ordinary link the person fills in, and the server judges it as one.
import { useEffect, useMemo, useState } from 'react';
import { apiGet } from '../api/client';
import { getBrLinkOptions } from '../api/baserow';
import { isCurrentUserForced } from '../utils/formFieldEditable';

export function useCurrentPerson(enabled = true) {
  const [person, setPerson] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    apiGet('/api/row-scope-identity/me').then(p => { if (alive) setPerson(p); }).catch(() => {});
    return () => { alive = false; };
  }, [enabled]);
  return person;
}

export function useCollaboratorSeed(user) {
  return useMemo(() => (
    user?.baserow_user_id != null ? { id: user.baserow_user_id, name: user.name || user.email || '' } : null
  ), [user]);
}

/** Link fields of this form that the server fills with the submitter's row. */
export function personLinkFields(formWidgets, schemaMap) {
  return Object.values(formWidgets || {}).flatMap(w => {
    const fs = w?.type === 'field' && isCurrentUserForced(w.config) ? schemaMap?.[w.config.fieldId] : null;
    return fs?.title && fs.link_row_table_id != null
      ? [{ fid: w.config.fieldId, title: fs.title, target: Number(fs.link_row_table_id) }] : [];
  });
}

/** The widgets of a form for an account with no person row: a signed-in-person
 *  link becomes an ordinary field that opens empty. A locked one stays as it is. */
export function manualPersonWidgets(widgets, schemaMap, peopleTableId) {
  return Object.fromEntries(Object.entries(widgets || {}).map(([id, w]) => {
    const target = w?.type === 'field' && isCurrentUserForced(w.config) && !w.config.locked
      ? schemaMap?.[w.config.fieldId]?.link_row_table_id : null;
    return [id, target != null && Number(target) === Number(peopleTableId)
      ? { ...w, config: { ...w.config, defaultMode: 'none', dynamicSource: undefined } } : w];
  }));
}

const allWidgets = (form) => (Array.isArray(form?.sections)
  ? Object.assign({}, ...form.sections.map(s => s.body?.widgets ?? {})) : form?.widgets);

export function usePersonForm(form, schemaMap) {
  const person = useCurrentPerson(personLinkFields(allWidgets(form), schemaMap).length > 0);
  const manual = person?.state === 'missing' ? person.tableId : null;
  const shown = useMemo(() => {
    if (manual == null || !form) return form;
    const fix = (ws) => manualPersonWidgets(ws, schemaMap, manual);
    return Array.isArray(form.sections)
      ? { ...form, sections: form.sections.map(s => ({ ...s, body: { ...s.body, widgets: fix(s.body?.widgets) } })) }
      : { ...form, widgets: fix(form.widgets) };
  }, [form, schemaMap, manual]);
  return [shown, person];
}

export default function useCurrentPersonLinks({ person, formWidgets, schemaMap, tableId, seeded, seedRef, setDraft }) {
  useEffect(() => {
    if (!seeded || person?.rowId == null) return undefined;
    let alive = true;
    personLinkFields(formWidgets, schemaMap)
      .filter(f => f.target === Number(person.tableId))
      .forEach(({ fid, title }) => {
        // `keep`: a picker filter limits what may be PICKED, not who is signed in.
        getBrLinkOptions(tableId, fid, '', { keep: [person.rowId] }).then(opts => {
          const label = (Array.isArray(opts) ? opts : []).find(o => Number(o.id) === person.rowId)?.label;
          if (!alive || !label) return;
          const value = [{ id: person.rowId, label }];
          seedRef.current = { ...seedRef.current, [title]: value };   // "Clear form" restores it
          setDraft(d => ({ ...d, [title]: value }));
        }).catch(() => {});
      });
    return () => { alive = false; };
  }, [formWidgets, schemaMap, tableId, seeded, person, seedRef, setDraft]);
}
