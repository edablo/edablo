// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordFormHost.jsx
// Mounts the create-form modal on demand, decoupled from triggers (F8 Slice B).
// Listens for `edablo:open-record-form` (detail: {tableId, formId?, tableName?,
// onCreated?}) and renders RecordFormModal. Using an event + host (instead of
// importing RecordFormModal into a trigger) avoids a circular import
// (modal -> FieldWidget -> link editor -> LinkedRecordPicker) and lets any
// trigger (linked '+ New record', action button) open a form the same way.
// detail.onCreated (if any) runs with (row, label) -- e.g. the linked picker
// links the freshly created row.
import { useState, useEffect, useCallback } from 'react';
import RecordFormModal from './RecordFormModal';

export default function RecordFormHost() {
  // T1936: a STACK, not one slot. A "+ new" link picker inside an open form
  // opens its child form through this same host; a single slot replaced the
  // parent, so the user lost what they had typed and the new record had no form
  // to link back into. The child renders on top; closing it returns to the parent.
  const [reqs, setReqs] = useState([]);
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tableId) return;
      setReqs(list => [...list, {
        key: Date.now() + Math.random(),
        tableId: d.tableId,
        formId: d.formId ?? null,
        tableName: d.tableName ?? null,
        parentCtx: d.parentCtx ?? null,
        viaLink: d.viaLink ?? null,   // T1936
        // T1639: the widget the create came from. The server refuses a submit
        // that names none, so a trigger that forgets this breaks LOUDLY rather
        // than creating a row nobody was allowed to create.
        pageId: d.pageId ?? null,
        widgetId: d.widgetId ?? null,
        button: d.button ?? null,   // T2700: the button that opened it; the server reads its right from there
        recordTableId: d.recordTableId ?? null,   // T1958: a record-card button's host table
        // T273b/T863: optional {fieldTitle: value} seed INFERRED from context
        // (the filter prefill). Explicit per-field defaults win over it (T915).
        initialValues: (d.initialValues && typeof d.initialValues === 'object') ? d.initialValues : null,
        // T915: a DIRECT gesture (calendar "+" on a day). Outranks the form's
        // stored default, because the user pointed at that value.
        forcedValues: (d.forcedValues && typeof d.forcedValues === 'object') ? d.forcedValues : null,
        // T2077: text typed in a link picker that found nothing -> new record's primary.
        primarySeed: typeof d.primarySeed === 'string' ? d.primarySeed : null,
        onCreated: typeof d.onCreated === 'function' ? d.onCreated : null,
      }]);
    };
    window.addEventListener('edablo:open-record-form', h);
    return () => window.removeEventListener('edablo:open-record-form', h);
  }, []);
  const close = useCallback((key) => setReqs(list => list.filter(r => r.key !== key)), []);
  if (!reqs.length) return null;
  return reqs.map(req => (
    <RecordFormModal
      key={req.key}
      tableId={req.tableId}
      formId={req.formId}
      tableName={req.tableName}
      parentCtx={req.parentCtx}
      viaLink={req.viaLink}
      pageId={req.pageId}
      widgetId={req.widgetId}
      recordTableId={req.recordTableId}
      button={req.button}
      initialValues={req.initialValues}
      forcedValues={req.forcedValues}
      primarySeed={req.primarySeed}
      onClose={() => close(req.key)}
      onCreated={(row, label) => { try { req.onCreated?.(row, label); } finally { close(req.key); } }}
    />
  ));
}
