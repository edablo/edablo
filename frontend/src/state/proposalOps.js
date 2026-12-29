// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalOps.js -- T1754 S1/S3: the client's copy of the Proposal
// allowlist, and the check the client runs before it executes anything.
//
// WHY A SECOND COPY AT ALL. The server already validated this proposal when it
// issued it (backend/proposal.py). The client checks again because between
// "issued" and "applied" sit a network, a browser and a user, and the client is
// the thing actually making the write calls. A guard that trusts the payload it
// is guarding is decoration.
//
// WHY THIS IS NOT THE USUAL TWO-COPIES MISTAKE. It is, exactly -- two copies of
// one rule drift in the places neither side can see alone; T1756 found the
// transition rule implemented twice, disagreeing on `to: '*'` and on the owner
// bypass, with neither side looking wrong on its own. So the copy is MECHANICALLY
// PROVEN identical: backend/scripts/test_proposal_mirror.py parses ALLOWED_OPS
// out of proposal.py and ALLOWED_OPS out of this file and asserts they are the
// SAME SET -- not a subset either way. An entry here that the server does not
// have is a hole; an entry the server has and this lacks silently breaks a
// feature. Both fail the gate.
//
// Edit one side without the other and that test names the difference. Do not
// "temporarily" add a route here to make something work.

// Kept deliberately in the same shape as the Python dict, so the mirror test
// compares data rather than interpreting two different structures -- and with
// NO comment lines inside the literal: the test's reader anchors each kind on
// the line that follows it, and a comment there silently drops the kind
// (measured 2026-10-29 while adding the T2071 kinds: 10 of 13 parsed).
//
// T2071: table.create .. record_form.save are the BUILD ops -- additive only.
// Their inverses live in proposalApply.js; what is deliberately absent
// (bulk-delete, publish) is NEVER_ALLOWED in backend/proposal.py,
// asserted on both sides by the mirror test.
// T2113: field.type_change / field.delete / table.delete are the HIGH-RISK ops
// (HIGH_RISK_KINDS below) -- one per proposal, risk high, applied in the panel
// only after the reviewer types the object's name; the server makes a backup
// at the `applying` lock. The type change names two routes because the panel
// itself uses two (passthrough PATCH / relational converter); the SERVER picks
// which when it stores the proposal, this side only re-checks the pair.
// T2116: field_meta.save is EDABLO's per-field settings (Location, unique, ...)
// through the route the field editor saves with; the payload is a patch of ONE
// field's entry (null removes a key), never the table's envelope.
// T2577: row.duplicate / row.trash (a record goes to the trash) come from the data
// assistant only; a deletion stands alone (assertHighRiskAlone).
// T2579: row.update_many (the same values in up to MAX_MANY records) too; it stands alone.
// T2578: comment.create / comment.resolve too; a comment that notifies somebody stands alone.
export const ALLOWED_OPS = {
  'row.update': [
    ['PATCH', '/api/baserow/tables/{table_id}/data/{row_id}'],
    ['POST', '/api/baserow/tables/{table_id}/rows/bulk-patch'],
  ],
  'row.update_many': [
    ['POST', '/api/baserow/tables/{table_id}/rows/bulk-patch'],
  ],
  'row.shift': [   // T2580: a record moved in time with those that depend on it; stands alone too
    ['POST', '/api/baserow/tables/{table_id}/rows/bulk-patch'],
  ],
  'row.move': [   // T2580: a record goes to another place in the table's own order; stands alone
    ['PATCH', '/api/baserow/tables/{table_id}/rows/{row_id}/move'],
  ],
  'row.create': [
    ['POST', '/api/baserow/tables/{table_id}/rows'],
    ['POST', '/api/baserow/tables/{table_id}/rows/bulk-create'],
  ],
  'row.duplicate': [
    ['POST', '/api/baserow/tables/{table_id}/rows/{row_id}/duplicate'],
  ],
  'row.trash': [
    ['DELETE', '/api/baserow/tables/{table_id}/rows/{row_id}'],
  ],
  'comment.create': [
    ['POST', '/api/comments'],
  ],
  'comment.resolve': [
    ['POST', '/api/comments/{comment_id}/resolve'],
  ],
  'page.save': [
    ['POST', '/api/page-config/{page_id}'],
  ],
  'template.apply': [
    ['POST', '/api/templates/{template_id}/apply'],
  ],
  'automation.node': [
    ['POST', '/api/automations/{wf_id}/nodes'],
    ['PATCH', '/api/automations/{wf_id}/nodes/{node_id}'],
  ],
  'automation.create': [
    ['POST', '/api/automations'],
    ['PATCH', '/api/automations/{wf_id}'],
  ],
  'table.create': [
    ['POST', '/api/raw/tables'],
  ],
  'field.create': [
    ['POST', '/api/raw/tables/{table_id}/fields'],
  ],
  'field.update': [
    ['PATCH', '/api/raw/tables/{table_id}/fields/{field_id}'],
  ],
  'page.create': [
    ['POST', '/api/page-config/{page_id}'],
    ['POST', '/api/page-config/{page_id}/duplicate'],
  ],
  'sidebar.save': [
    ['POST', '/api/sidebar/config/full'],
  ],
  'record_layout.save': [
    ['PUT', '/api/record-layouts/{table_id}'],
  ],
  'record_form.save': [
    ['PUT', '/api/record-forms/{table_id}'],
  ],
  'field.type_change': [
    ['PATCH', '/api/raw/tables/{table_id}/fields/{field_id}'],
    ['POST', '/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select'],
  ],
  'field.delete': [
    ['DELETE', '/api/raw/tables/{table_id}/fields/{field_id}'],
  ],
  'table.delete': [
    ['DELETE', '/api/raw/tables/{table_id}'],
  ],
  'field_meta.save': [
    ['PUT', '/api/field-meta/{table_id}'],
  ],
  'table_access.save': [
    ['PUT', '/api/table-access/{table_id}'],
  ],
  'page.delete': [
    ['POST', '/api/sidebar/config/full'],
  ],
};

// T2113: mirrors HIGH_RISK_KINDS in backend/proposal.py. The review page uses it
// to switch to the typed-name confirm; the executor refuses a high-risk op that
// does not travel alone (the server already did -- same reason as every other
// re-check in this file).
export const HIGH_RISK_KINDS = ['field.type_change', 'field.delete', 'table.delete'];
// T2228: page.delete (out of the draft menu + queued for the next Publish, see
// execPageDelete) travels alone like the high-risk ops, but is not one of them:
// no typed name, no backup -- its effect waits for a human's Publish.
export const SOLO_KINDS = [...HIGH_RISK_KINDS, 'page.delete'];
export const MAX_TRASH = 20;   // T2577: mirrors backend/proposal_row_ops.py
export const MAX_MANY = 200;   // T2579: mirrors backend/proposal_row_many.py
export const isHighRisk = (proposal) =>
  (Array.isArray(proposal?.ops) ? proposal.ops : []).some(op => HIGH_RISK_KINDS.includes(op?.kind));

// T2071: field.update may rename, describe and re-option a field -- never
// change its TYPE (a type change rewrites every cell; on a select conversion
// an unmatched value becomes NULL). Mirrors FIELD_UPDATE_FORBIDDEN_KEYS in
// backend/proposal.py; the client refuses it too because the client is the
// one making the call.
export const FIELD_UPDATE_FORBIDDEN_KEYS = ['type', 'primary'];

// Exact comparison, like the server's: no prefix match, no trailing-slash
// tolerance, no case folding. A prefix match on '.../{table_id}/rows' would
// also accept '.../rows/bulk-delete', which is on no list and destroys data.
export function endpointAllowed(kind, method, path) {
  const entries = ALLOWED_OPS[kind];
  if (!entries) return false;
  const m = String(method || '').toUpperCase();
  const p = String(path || '');
  return entries.some(([em, ep]) => em === m && ep === p);
}

// The op's `endpoint` is a TEMPLATE ('/api/baserow/tables/{table_id}/data/{row_id}');
// the concrete URL is built here from op.target, never sent by the server as a
// ready-made string. That is the point: a template plus named values cannot be
// talked into pointing somewhere else, whereas a URL handed over whole can.
export function buildUrl(op) {
  const target = op?.target || {};
  const missing = [];
  const url = String(op?.endpoint || '').replace(/\{([a-z_]+)\}/g, (_m, name) => {
    const key = name.replace(/_([a-z])/g, (_s, c) => c.toUpperCase());   // table_id -> tableId
    const v = target[key] ?? target[name];
    if (v === undefined || v === null || v === '') { missing.push(name); return ''; }
    // T2719: a slash would reach the server as %2F, which it reads as a new path segment.
    if (/[/\\]|^\.\.?$/.test(String(v))) throw new Error(`proposal op ${op?.kind}: target.${key} is not an id`);
    return encodeURIComponent(String(v));
  });
  if (missing.length) {
    throw new Error(`proposal op ${op?.kind}: target is missing ${missing.join(', ')}`);
  }
  return url;
}

// Absent, a number, or a package reference still to be resolved.
const isTargetId = (v) => v == null || /^([1-9]\d*|\$(table|row):.+)$/s.test(String(v));

export function assertOpAllowed(op, index = 0) {
  if (!op || typeof op !== 'object') throw new Error(`ops[${index}]: not an object`);
  if (!endpointAllowed(op.kind, op.method, op.endpoint)) {
    throw new Error(
      `ops[${index}]: ${op.method} ${op.endpoint} is not on the allowlist for ${op.kind}`);
  }
  if (op.kind === 'field.update') {
    const bad = FIELD_UPDATE_FORBIDDEN_KEYS.filter(k => op.payload && k in op.payload);
    if (bad.length) {
      throw new Error(`ops[${index}]: field.update may not change ${bad.join(', ')}`);
    }
  }
  if (op.kind === 'field_meta.save') {
    const p = op.payload;
    if (!p || typeof p !== 'object' || Array.isArray(p) || !Object.keys(p).length) {
      throw new Error(`ops[${index}]: field_meta.save needs a non-empty settings object`);
    }
    if ('fields' in p || '_v' in p) {
      throw new Error(`ops[${index}]: field_meta.save carries one field's settings, not the envelope`);
    }
    if (op.target?.fieldId == null) throw new Error(`ops[${index}]: field_meta.save needs target.fieldId`);
  }
  if (op.kind === 'table_access.save' && !Array.isArray(op.payload?.roles)) {   // T2562
    throw new Error(`ops[${index}]: table_access.save needs payload.roles (a list; empty = everyone)`);
  }
  if (op.kind === 'field.type_change') {
    const p = op.payload || {};
    if (!String(p.type || p.target_type || '').trim()) {
      throw new Error(`ops[${index}]: field.type_change needs payload.type`);
    }
    if ('primary' in p) throw new Error(`ops[${index}]: field.type_change may not change primary`);
  }
  if (op.kind === 'row.update' && ['tableId', 'rowId'].some(k => !isTargetId(op.target?.[k]))) {   // T2693
    throw new Error(`ops[${index}]: row.update needs a number as target.tableId and target.rowId`);
  }
  if (op.kind === 'row.move' && !['prev', 'next'].every(k => op.target?.to && k in op.target.to)) throw new Error(`ops[${index}]: row.move needs target.to, the records it goes between`);   // T2580
  if (['row.duplicate', 'row.trash', 'row.move'].includes(op.kind)) {   // T2577: the target says it all
    if (op.payload && Object.keys(op.payload).length) throw new Error(`ops[${index}]: ${op.kind} takes no payload`);
    if (!Number(op.target?.tableId) || !Number(op.target?.rowId)) throw new Error(`ops[${index}]: ${op.kind} needs target.tableId and target.rowId`);
  }
  if (op.kind === 'row.update_many' || op.kind === 'row.shift') {   // T2579, T2580
    const rows = op.target?.rows, p = op.payload;
    if (!Number(op.target?.tableId) || !Array.isArray(rows) || !rows.length || rows.length > MAX_MANY || !rows.every(r => Number(r?.id))) {
      throw new Error(`ops[${index}]: ${op.kind} needs target.tableId and 1 to ${MAX_MANY} target.rows`);
    }
    const dates = (v) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length && !('id' in v);
    if (op.kind === 'row.shift') {
      if (p && Object.keys(p).length) throw new Error(`ops[${index}]: row.shift takes no payload`);
      if (!rows.every(r => dates(r.after) && dates(r.before))) throw new Error(`ops[${index}]: row.shift needs the dates of every record before and after`);
    } else if (!p || typeof p !== 'object' || Array.isArray(p) || !Object.keys(p).length || 'id' in p) throw new Error(`ops[${index}]: row.update_many needs the values to write`);
  }
  if (op.kind === 'comment.create' && (!String(op.payload?.body || '').trim()   // T2578
      || String(op.payload.table_id) !== String(op.target?.tableId) || String(op.payload.row_id) !== String(op.target?.rowId))) {
    throw new Error(`ops[${index}]: comment.create needs a text and the record of its target`);
  }
  if (op.kind === 'comment.resolve' && typeof op.payload?.resolved !== 'boolean') {
    throw new Error(`ops[${index}]: comment.resolve needs payload.resolved`);
  }
  if (op.kind === 'page.delete') {   // T2228: the target says it all
    if (op.payload && Object.keys(op.payload).length) throw new Error(`ops[${index}]: page.delete takes no payload`);
    if (!String(op.target?.pageId || '').trim()) throw new Error(`ops[${index}]: page.delete needs target.pageId`);
  }
  return true;
}

// T2113: a high-risk op travels alone -- the client refuses a bundle too.
export function assertHighRiskAlone(ops) {
  const list = Array.isArray(ops) ? ops : [];
  const high = list.filter(op => SOLO_KINDS.includes(op?.kind));   // T2228: + page.delete
  if (high.length && list.length > 1) {
    throw new Error(`${high[0].kind} is a high-risk operation and must be the only op of its proposal`);
  }
  const gone = list.filter(op => op?.kind === 'row.trash').length;   // T2577
  if (gone && gone !== list.length) throw new Error('Deleting records never goes together with other changes');
  if (list.length > 1 && list.some(op => op?.kind === 'comment.create' && (op.target?.notify?.length || /<[^<>]*\sdata-mention=/.test(op.payload?.body)))) {
    throw new Error('A comment that notifies a person never goes together with other changes');   // T2578
  }
  if (list.length > 1 && list.some(op => op?.kind === 'row.update_many' || op?.kind === 'row.shift')) throw new Error('Changing many records at once never goes together with other changes');
  if (gone > MAX_TRASH) throw new Error(`${gone} records to delete is more than ${MAX_TRASH}`);
  return true;
}

// T2071: the headers every op call of a proposal carries, so the audit rows the
// routes write say "AI (<instance>) at the request of <actor>" instead of
// looking like a click. promptHash only -- the contract refuses prompt text
// (backend/proposal.py ORIGIN_FORBIDDEN_KEYS), and there is no header for it.
export function provenanceHeaders(proposal) {
  const o = proposal?.origin || {};
  const h = { 'X-Edablo-Origin': 'ai' };
  const feature = o.feature || proposal?.source;
  if (feature) h['X-Edablo-Origin-Feature'] = String(feature);
  if (o.instance) h['X-Edablo-Origin-Instance'] = String(o.instance);
  if (o.promptHash) h['X-Edablo-Origin-Prompt-Hash'] = String(o.promptHash);
  if (proposal?.id) h['X-Edablo-Origin-Proposal'] = String(proposal.id);
  return h;
}

// The label a proposal's undo step (and the version list) shows: who proposed,
// at whose request, what. "AI (connector piotr) at the request of jan: Add
// a delivery-date field" -- epic T2068 invariant 4.
export function proposalLabel(proposal) {
  const o = proposal?.origin || {};
  const who = o.instance ? `AI (${o.instance})` : 'AI';
  const by = o.requestedBy ? ` at the request of ${o.requestedBy}` : '';
  const what = proposal?.summary ? `: ${proposal.summary}` : '';
  return `${who}${by}${what}`;
}
