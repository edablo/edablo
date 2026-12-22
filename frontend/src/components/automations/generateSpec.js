// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/generateSpec.js — T21 S3 (NL -> automation).
// Pure mapping from the backend's normalized generate-spec to the S2 editor's
// draft shapes, plus the materializer that turns an ACCEPTED spec into a real
// Baserow DRAFT workflow through the same audited S0 endpoints the editor uses
// (create workflow -> trigger -> unconditional actions -> router edges ->
// branch/else actions). The single source of truth for service payload shapes
// stays editorSerde's draftToService — this module only builds DRAFTS, never
// raw service objects. materializeSpec NEVER publishes: the owner reviews the
// draft in AutomationEditor and hits Publish explicitly (T21 S3 hard rule).
//
// Spec (backend-normalized; ids already validated against the tenant catalog):
//   { name, trigger, actions[], branches[{label,formula,actions[]}], elseActions[] }
//   trigger: {type:'local_baserow_rows_*', tableId, tableName}
//          | {type:'periodic', interval, hour, minute}
//   action:  {type:'http_request', method, url:V, headers:[{key,value:V}], bodyType, body:V}
//          | {type:'local_baserow_(update|create|delete)_row', tableId, rowId?:V, mappings?:[{fieldId,value:V}]}
//   V = {text, formula:bool} — formula=true is a runtime expression (maps to the
//   editor's `advanced` flag); such texts may carry the {{trigger}} placeholder,
//   substituted here once the real trigger node id exists.
import { apiPost, apiPatch } from '../../api/client';
import { draftToService } from './editorSerde';

const TRIGGER_TOKEN = '{{trigger}}';

// V -> the editor's formula-field draft {text, advanced}. Bare strings (a
// defensive path — the backend always sends objects) become plain literals.
function valToField(v) {
  if (v == null) return { text: '', advanced: false };
  if (typeof v === 'string') return { text: v, advanced: false };
  return { text: String(v.text ?? ''), advanced: !!v.formula };
}

// Substitute the trigger placeholder with the real trigger node id — ONLY
// inside formula expressions; plain literals keep their text verbatim.
const subText = (text, triggerId) => String(text ?? '').split(TRIGGER_TOKEN).join(String(triggerId));
function subField(f, triggerId) {
  return f && f.advanced ? { ...f, text: subText(f.text, triggerId) } : f;
}

// Spec trigger -> serde draft (draftToService echoes the created node's own
// service.type, so the draft only carries the editable values).
function triggerToDraft(t) {
  if (t.type === 'periodic') {
    return { kind: 'trigger', interval: t.interval || 'DAY', minute: t.minute ?? 0, hour: t.hour ?? 9 };
  }
  return { kind: 'trigger', tableId: t.tableId ?? null };
}

// Spec action -> serde draft, with {{trigger}} resolved in every formula value.
function actionToDraft(a, triggerId) {
  if (a.type === 'http_request') {
    return {
      kind: 'http',
      method: a.method || 'POST',
      url: subField(valToField(a.url), triggerId),
      headers: (a.headers || []).map(h => ({ key: h.key || '', value: subField(valToField(h.value), triggerId) })),
      bodyType: a.bodyType || 'none',
      body: subField(valToField(a.body), triggerId),
    };
  }
  if (a.type === 'edablo_email') {
    // T1746: url + headers are deliberately ABSENT here. The node is created
    // server-side by _materialize_email_node, which mints the key and writes
    // both; this draft carries only what the author wrote. draftToService for
    // 'edablomail' echoes draft.url/draft.headers, so on the FIRST save after
    // creation they come from the created node, not from this object.
    return {
      kind: 'edablomail',
      to: subField(valToField(a.to), triggerId),
      subject: subField(valToField(a.subject), triggerId),
      body: subField(valToField(a.body), triggerId),
      html: !!a.html,
    };
  }
  const t = String(a.type || '');
  const subtype = t.includes('update_row') ? 'update' : t.includes('create_row') ? 'create' : 'delete';
  return {
    kind: 'row',
    subtype,
    tableId: a.tableId ?? null,
    rowId: subField(valToField(a.rowId), triggerId),
    mappings: (a.mappings || []).map(m => ({
      fieldId: m.fieldId ?? null,
      value: subField(valToField(m.value), triggerId),
      enabled: true,
    })),
  };
}

// Router-branch edge uid — the same client-side generation the editor's
// addBranch uses; Baserow keeps caller-supplied uids on the full-array PATCH
// (S5 live-verified) and branch actions attach by this uid at CREATE (`output`).
function newEdgeUid() {
  return (window.crypto && window.crypto.randomUUID)
    ? window.crypto.randomUUID()
    : `e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

// Materialize an accepted spec as a DRAFT workflow. Returns { workflowId }.
// On a mid-way failure the thrown error carries .workflowId when the workflow
// already exists, so the caller can open the partial draft for manual repair
// (everything created so far is a plain draft — visible, fixable, deletable).
async function materializeSpec(spec) {
  let wfId = null;
  try {
    const wf = await apiPost('/api/automations', { name: (spec.name || 'AI draft').slice(0, 80) });
    wfId = wf?.id;
    if (wfId == null) throw new Error('Workflow was not created');

    // Trigger first — Baserow requires the first node to be a trigger.
    const tnode = await apiPost(`/api/automations/${wfId}/nodes`, { type: spec.trigger.type });
    await apiPatch(`/api/automations/${wfId}/nodes/${tnode.id}`, {
      service: draftToService(tnode, triggerToDraft(spec.trigger)),
    });
    const triggerId = tnode.id;

    const addAction = async (a, refId, output) => {
      const body = { type: a.type, reference_node_id: refId };
      if (output != null) body.output = output;
      const n = await apiPost(`/api/automations/${wfId}/nodes`, body);
      await apiPatch(`/api/automations/${wfId}/nodes/${n.id}`, {
        service: draftToService(n, actionToDraft(a, triggerId)),
      });
      return n.id;
    };

    let prev = triggerId;
    for (const a of spec.actions || []) prev = await addAction(a, prev, undefined);

    const branches = spec.branches || [];
    if (!branches.length && (spec.elseActions || []).length) {
      // The backend folds else-only specs into unconditional actions; keep the
      // same guard here so a hand-crafted spec cannot strand elseActions.
      for (const a of spec.elseActions) prev = await addAction(a, prev, undefined);
    }
    if (branches.length) {
      const rnode = await apiPost(`/api/automations/${wfId}/nodes`, { type: 'router', reference_node_id: prev });
      const edges = branches.map(b => ({
        uid: newEdgeUid(), label: b.label || '', order: null,
        formula: subText(b.formula, triggerId),
      }));
      await apiPatch(`/api/automations/${wfId}/nodes/${rnode.id}`, {
        service: draftToService(rnode, { kind: 'router', defaultLabel: '', edges }),
      });
      for (let i = 0; i < branches.length; i++) {
        let bp = null;   // first branch action hangs on the edge uid, the rest chain
        for (const a of branches[i].actions || []) {
          bp = await addAction(a, bp ?? rnode.id, bp == null ? edges[i].uid : undefined);
        }
      }
      let ep = null;     // else actions hang on the router with no output (next[''])
      for (const a of spec.elseActions || []) ep = await addAction(a, ep ?? rnode.id, undefined);
    }
    return { workflowId: wfId };
  } catch (e) {
    const err = new Error(e?.message || 'Could not create the draft');
    if (wfId != null) err.workflowId = wfId;
    throw err;
  }
}

export { valToField, subText, subField, triggerToDraft, actionToDraft, materializeSpec, TRIGGER_TOKEN };
