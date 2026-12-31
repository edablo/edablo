// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/editorSerde.js
// T81 S4: pure editor logic relocated 1:1 from AutomationEditor.jsx -- graph
// walking (linear order + router branches) and the service <-> draft mapping
// for every editable node kind. No JSX, no React; formula round-trips go
// through ./formula exactly as before the split.
import i18next from 'i18next';
import { readFormula, writeFormula, FORMULA_VERSION } from './formula';
import { PARTS_KEY, composeParts, composeTo, mailValues, parseParts, readParts } from './mailParts';


// T1746 — "Send email (EDABLO)". A panel action with no Baserow node behind it:
// it is an http_request pointed at /api/automations/email, and these markers are
// how the editor recognises one again. They are the SAME four strings as
// compose_email_body/parse_email_body in backend/router_automations.py (the
// backend builds the node, this file re-reads and re-saves it), and
// backend/scripts/test_email_action_parity.py fails the build if the two drift.
//
// Every authored part goes through to_json() so a quote or apostrophe in a row
// value cannot produce malformed JSON at run time — `to` and `subject` normally
// come straight out of a customer record.
export const EMAIL_URL_MARK = '/api/automations/email';
const H = 'concat(\'{"to":\', to_json(';
const M1 = '), \',"subject":\', to_json(';
const M2 = '), \',"body":\', to_json(';
const T = '), \',"html":\', \'';

export function composeEmailBody(toF, subjectF, bodyF, isHtml) {
  return H + (toF || "''") + M1 + (subjectF || "''") + M2 + (bodyF || "''")
       + T + (isHtml ? 'true' : 'false') + "', '}')";
}

// null = this node was hand-edited into a shape we did not write. That is a real
// answer: the editor then shows the plain HTTP card, so a customised node stays
// editable instead of being silently rewritten by a form that cannot hold it.
export function parseEmailBody(expr) {
  const e = String(expr || '');
  if (!e.startsWith(H) || !e.includes(T)) return null;
  let rest = e.slice(H.length);
  if (!rest.includes(M1)) return null;
  const toF = rest.slice(0, rest.indexOf(M1)); rest = rest.slice(rest.indexOf(M1) + M1.length);
  if (!rest.includes(M2)) return null;
  const subjectF = rest.slice(0, rest.indexOf(M2)); rest = rest.slice(rest.indexOf(M2) + M2.length);
  if (!rest.includes(T)) return null;
  const bodyF = rest.slice(0, rest.indexOf(T));
  const tail = rest.slice(rest.indexOf(T) + T.length);
  // Exactly what we emit, not a prefix: a truncated body used to parse, which
  // would put a node we did not write into the mail card and rewrite it on save.
  if (tail !== "true', '}')" && tail !== "false', '}')") return null;
  return { to: toF, subject: subjectF, body: bodyF, html: tail.startsWith('true') };
}

// T2677: what the card saves. Plain text = composeEmailBody above; HTML = the body in parts
// (mailParts.js), where every value from the data is text unless it is in `asHtml`.
// T2740: a To with values from the data goes in parts too, so the server can tell a comma the
// author typed from one inside a value. A To without values is saved as before.
const TO_OPEN = 'concat(\'{"to_parts":[\', ';
const TO_END = ', \'],"subject":\', to_json(';
const EMPTY_TO = H + "''" + M1;

export function composeMail(toF, subjectF, bodyF, isHtml, asHtml) {
  if (mailValues(toF).length > 0) {
    const rest = composeMail("''", subjectF, bodyF, isHtml, asHtml).slice(EMPTY_TO.length);
    return TO_OPEN + composeTo(toF) + TO_END + rest;
  }
  if (!isHtml) return composeEmailBody(toF, subjectF, bodyF, false);
  return H + (toF || "''") + M1 + (subjectF || "''") + PARTS_KEY + composeParts(bodyF, asHtml);
}

// T2740: the fixed line under the mail (who it is from) is written by the server in the panel
// language of the person who first saves the step. A language already there stays: opening
// the step in another language must not change what customers receive.
export function withMailLang(headers, lang) {
  const list = Array.isArray(headers) ? headers : [];
  const code = typeof lang === 'string' ? lang.slice(0, 2).toLowerCase() : '';
  if (!list.length || !/^[a-z]{2}$/.test(code)) return headers;
  if (list.some(h => String(h?.key || '').toLowerCase() === 'accept-language')) return headers;
  return [...list, { key: 'Accept-Language', value: writeFormula({ text: `'${code}'`, advanced: true }) }];
}

// Every stored shape. `older` = HTML saved before the parts and with values in it: the card
// says what the next save changes.
export function parseMail(expr) {
  const all = String(expr || '');
  if (all.startsWith(TO_OPEN)) {
    const end = all.indexOf(TO_END);
    const to = end < 0 ? null : readParts(all.slice(TO_OPEN.length, end), ['typed', 'value']);
    const rest = to === null ? null : parseMail(EMPTY_TO + all.slice(end + TO_END.length));
    return rest && { ...rest, to };
  }
  const old = parseEmailBody(expr);
  if (old) return { ...old, asHtml: [], older: old.html && mailValues(old.body).length > 0 };
  const e = String(expr || '');
  const m = e.indexOf(M1);
  const p = e.indexOf(PARTS_KEY, m);
  if (!e.startsWith(H) || m < 0 || p < 0) return null;
  const parts = parseParts(e.slice(p + PARTS_KEY.length));
  return parts && { to: e.slice(H.length, m), subject: e.slice(m + M1.length, p), html: true, older: false, ...parts };
}

// How many rows "List multiple rows" may read: a new step, and at most (as the batch steps).
export const NEW_LIST_LIMIT = 200;
export const MAX_LIST_LIMIT = 1000;

// Triggers whose payload is a list of rows of one table.
function isRowTrigger(type) {
  return /rows_(created|updated|deleted)|fields_updated/.test(String(type || ''));
}

// The fields of the trigger row later steps can read. "Watched fields change" hands
// over only the watched ones (engine: _serialize_signal_rows), so offering the rest
// would offer values that are always empty.
function triggerRowFields(type, draft, fields) {
  const all = Array.isArray(fields) ? fields : [];
  if (!String(type || '').includes('fields_updated')) return all;
  const watched = new Set((draft?.fieldIds || []).map(String));
  return all.filter(f => watched.has(String(f?.id ?? '').replace(/^field_/, '')));
}

function nodeKind(type) {
  const t = String(type || '');
  if (isRowTrigger(t) || t === 'periodic' || t === 'http_trigger' || t === 'manual') return 'trigger';
  if (t === 'http_request') return 'http';
  // T1057 -- BEFORE the single-row test: 'create_rows' contains 'create_row', and a
  // batch step read as a single-row one would be saved without its `rows`.
  if (t.includes('create_rows') || t.includes('update_rows')) return 'batch';
  if (t === 'csv_file_reader') return 'csv';
  if (t === 'start_workflow') return 'start';
  if (t.includes('update_row') || t.includes('create_row') || t.includes('delete_row')) return 'row';
  if (t.includes('get_row') || t.includes('list_rows')) return 'read';   // T144 S4
  if (t.includes('aggregate_rows')) return 'agg';                        // T144 S4
  if (t === 'smtp_email') return 'email';                                // T144 S4
  if (t === 'iterator') return 'iter';                                   // T144 S7
  if (t === 'ai_agent') return 'ai';                                     // T144 S9
  if (t === 'router') return 'router';
  return 'other_ro';
}

// 'update' | 'create' | 'delete' (or null) for a row-mutation node.
function rowSubtype(type) {
  const t = String(type || '');
  if (t.includes('update_row')) return 'update';
  if (t.includes('create_row')) return 'create';
  if (t.includes('delete_row')) return 'delete';
  return null;
}

// Linear node order from the workflow graph ({"0":rootId,"<id>":{next:{"":[id]}}}).
function orderedIds(graph, nodes) {
  const out = [];
  const ids = new Set((nodes || []).map(n => n.id));
  const root = graph && graph['0'];
  if (root != null) {
    let cur = root; const seen = new Set();
    while (cur != null && ids.has(cur) && !seen.has(cur)) {
      out.push(cur); seen.add(cur);
      const node = graph[String(cur)];
      cur = (node && node.next && node.next['']) ? node.next[''][0] : null;
    }
  }
  for (const n of (nodes || [])) if (!out.includes(n.id)) out.push(n.id);
  return out;
}

// Node ids reachable from `startId` along edge `edgeKey` (the first hop), then
// linearly via next[''] — i.e. one branch of a router (edgeKey = an edge uid, or
// '' for the default/else branch). Cycle-guarded. Excludes startId itself.
function chainFrom(graph, startId, edgeKey) {
  const out = [];
  const start = graph && graph[String(startId)];
  let cur = (start && start.next && start.next[edgeKey]) ? start.next[edgeKey][0] : null;
  const seen = new Set();
  while (cur != null && !seen.has(cur)) {
    out.push(cur); seen.add(cur);
    const node = graph[String(cur)];
    cur = (node && node.next && node.next['']) ? node.next[''][0] : null;
  }
  return out;
}

// T144 S7 — the ordered child chain of a CONTAINER node (iterator). The first
// child is the loop entry and siblings then chain via next[''] exactly like a
// spine. Walk from children[0], then append any listed child the walk missed,
// preserving order.
//
// T1056 S2 — `children` comes in TWO shapes and only one of them was read. The
// live engine sends it EDGE-KEYED, {"<id>": {children: {"": [238]}}}, the same
// way `next` is keyed; the bare array {children: [238]} is what the fixtures
// (and, presumably, an older engine) use. Accepting only the array made every
// loop look EMPTY to anything downstream of here: the canvas drew a ghost
// "empty loop" slot and pushed the real body into the orphan column, and
// deriveTopology reported an empty lane with no router — so a router inside a
// loop was invisible to both renderers. Read both shapes; flatten the object's
// lanes in key order with '' first, since that is the loop's own entry edge.
function iterChildren(graph, id) {
  const info = graph && graph[String(id)];
  const raw = info && info.children;
  let listed = [];
  if (Array.isArray(raw)) {
    listed = raw;
  } else if (raw && typeof raw === 'object') {
    const keys = Object.keys(raw).sort((a, b) => (a === '' ? -1 : b === '' ? 1 : (a < b ? -1 : 1)));
    for (const k of keys) if (Array.isArray(raw[k])) listed = listed.concat(raw[k]);
  }
  if (!listed.length) return [];
  const out = [listed[0], ...chainFrom(graph, listed[0], '')];
  const have = new Set(out.map(String));
  for (const c of listed) if (!have.has(String(c))) { out.push(c); have.add(String(c)); }
  return out;
}

// T1056 S2 — the workflow's CONTAINERS and which router (if any) closes each of
// them. Until now the editor assumed exactly one router, found by scanning the
// spine; the engine has no such limit — a router can be a child of an iterator
// and its branches run per iteration (measured on the sandbox rig: the branch
// fired for the matching item only, run status=success).
//
// A container is either the spine or one loop lane. Within a container the
// actions chain linearly until a router; the router closes the container (its
// branches carry on separately, via chainFrom(graph, routerId, <edge uid>)).
//
// -> { spine: {actions, routerId}, lanes: {"<iterId>": {actions, routerId}},
//      containerOf: {"<routerId>": "spine" | "iter:<iterId>"} }
//
// `kindOf(id)` -> the node kind ('router' / 'iter' / …) so this stays pure and
// testable without the node registry. Cycle-guarded through chainFrom/
// iterChildren; a container with no router reports routerId: null.
function deriveTopology(graph, rootId, kindOf, iterIds) {
  const kind = (id) => String((kindOf && kindOf(id)) || '');
  const split = (ids) => {
    const actions = [];
    let routerId = null;
    for (const id of ids) {
      if (kind(id) === 'router') { routerId = id; break; }
      actions.push(id);
    }
    return { actions, routerId };
  };
  const spine = split(rootId == null ? [] : chainFrom(graph, rootId, ''));
  const lanes = {};
  for (const iterId of (iterIds || [])) lanes[String(iterId)] = split(iterChildren(graph, iterId));
  const containerOf = {};
  if (spine.routerId != null) containerOf[String(spine.routerId)] = 'spine';
  for (const [iterId, lane] of Object.entries(lanes)) {
    if (lane.routerId != null) containerOf[String(lane.routerId)] = 'iter:' + iterId;
  }
  return { spine, lanes, containerOf };
}

// service object -> editable draft (per node kind)
function serviceToDraft(node) {
  const svc = node?.service || {};
  const kind = nodeKind(node?.type);
  if (kind === 'trigger') {
    if (node?.type === 'periodic') {
      return { kind, interval: svc.interval || 'DAY', minute: svc.minute ?? 0, hour: svc.hour ?? 9,
        dayOfWeek: svc.day_of_week ?? 0, dayOfMonth: svc.day_of_month ?? 1, timezone: svc.timezone || 'UTC' };
    }
    if (String(node?.type || '').includes('fields_updated')) {
      return { kind, tableId: svc.table_id ?? null, fieldIds: Array.isArray(svc.field_ids) ? svc.field_ids : [] };
    }
    return { kind, tableId: svc.table_id ?? null };
  }
  if (kind === 'batch') {                             // T1057: create_rows / update_rows
    return {
      kind,
      subtype: String(node?.type || '').includes('update_rows') ? 'update' : 'create',
      tableId: svc.table_id ?? null,
      rows: readFormula(svc.rows),
    };
  }
  if (kind === 'csv') {                               // T1057
    return {
      kind,
      inputType: svc.input_type || 'file',
      file: String((svc.file && typeof svc.file === 'object' ? svc.file.formula : svc.file) ?? ''),
      csv: readFormula(svc.csv),
      separator: svc.separator || ',',
      encoding: svc.encoding || 'utf-8',
      header: svc.first_line_is_header !== false,
    };
  }
  if (kind === 'start') return { kind, workflowId: svc.workflow_id ?? null };   // T1057
  if (kind === 'http') {
    const rawUrl = (svc.url && typeof svc.url === 'object') ? svc.url.formula : svc.url;
    const parsed = String(rawUrl || '').includes(EMAIL_URL_MARK)
      ? parseMail((svc.body_content && typeof svc.body_content === 'object')
          ? svc.body_content.formula : svc.body_content)
      : null;
    if (parsed) {
      return {
        kind: 'edablomail',
        // url + headers ride along UNTOUCHED and are written back as they came.
        // The X-Automation-Key lives in there; a draft that dropped them would
        // save a mail step with no credential, which fails only at run time.
        url: svc.url, headers: svc.headers,
        to: readFormula(parsed.to),
        subject: readFormula(parsed.subject),
        body: readFormula(parsed.body),
        html: !!parsed.html,
        asHtml: parsed.asHtml,
        olderHtml: parsed.older,
      };
    }
    return {
      kind,
      method: svc.http_method || 'POST',
      url: readFormula(svc.url),
      headers: (Array.isArray(svc.headers) ? svc.headers : []).map(h => ({ key: h.key || '', value: readFormula(h.value) })),
      bodyType: svc.body_type || 'none',
      body: readFormula(svc.body_content),
    };
  }
  if (kind === 'row') {
    return {
      kind,
      subtype: rowSubtype(node?.type),
      tableId: svc.table_id ?? null,
      rowId: readFormula(svc.row_id),
      mappings: (Array.isArray(svc.field_mappings) ? svc.field_mappings : []).map(m => ({
        fieldId: m.field_id ?? null,
        value: readFormula(m.value),
        enabled: m.enabled !== false,
      })),
    };
  }
  if (kind === 'read') {                              // T144 S4: get_row / list_rows
    const base = {
      kind,
      subtype: String(node?.type || '').includes('get_row') ? 'get' : 'list',
      tableId: svc.table_id ?? null,
      rowId: readFormula(svc.row_id),                 // only meaningful for 'get'
    };
    if (base.subtype === 'list') {
      // T144 S9 — the engine's service filters: flat rows (no groups),
      // combined with filter_type AND/OR; a value is either a literal
      // (value_is_formula=false) or a formula. search_query is a formula field.
      base.filterType = (svc.filter_type || 'AND').toUpperCase();
      base.filters = (Array.isArray(svc.filters) ? svc.filters : []).map(f => ({
        fieldId: f.field ?? null,
        type: f.type || 'equal',
        // The engine serializes a filter's value as a runtime-formula OBJECT
        // (same shape as url/source); readFormula unwraps it and un-quotes
        // literals. The hand-rolled String() here produced "[object Object]"
        // on the round-trip -> 422 on the next save (live E2E find).
        value: readFormula(f.value),
      }));
      base.searchQuery = readFormula(svc.search_query);
      // The engine reads 20 rows unless told otherwise and says nothing about the rest
      // (T2494). A step without a table is new: it starts with a number people expect.
      base.limit = svc.table_id == null ? NEW_LIST_LIMIT : (svc.default_result_count ?? 20);
    }
    return base;
  }
  if (kind === 'agg') {                               // T144 S4: aggregate_rows
    return {
      kind,
      tableId: svc.table_id ?? null,
      fieldId: svc.field_id ?? null,
      aggregationType: svc.aggregation_type || 'sum',
    };
  }
  if (kind === 'email') {                             // T144 S4: smtp_email
    return {
      kind,
      useInstance: svc.use_instance_smtp_settings !== false,
      fromEmail: readFormula(svc.from_email),
      fromName: readFormula(svc.from_name),
      toEmails: readFormula(svc.to_emails),
      ccEmails: readFormula(svc.cc_emails),
      bccEmails: readFormula(svc.bcc_emails),
      subject: readFormula(svc.subject),
      bodyType: svc.body_type || 'plain',
      body: readFormula(svc.body),
    };
  }
  if (kind === 'iter') {                              // T144 S7: iterator (loop)
    // The engine SERIALIZES `source` as a runtime-formula OBJECT
    // ({formula, version, mode} — observed live on Baserow 2.2.2), while a
    // plain string is accepted on write. Normalize to the bare formula string
    // either way; the editor treats it verbatim like a router condition.
    const raw = svc.source;
    const source = (raw && typeof raw === 'object') ? String(raw.formula ?? '') : String(raw ?? '');
    return { kind, source };
  }
  if (kind === 'ai') {                                // T144 S9: ai_agent
    return {
      kind,
      prompt: readFormula(svc.ai_prompt),
      outputType: svc.ai_output_type || 'text',
      temperature: svc.ai_temperature ?? '',
      genType: svc.ai_generative_ai_type || '',
      genModel: svc.ai_generative_ai_model || '',
      choices: (svc.ai_choices || []).join(', '),
    };
  }
  if (kind === 'router') {
    const edges = Array.isArray(svc.edges) ? svc.edges : [];
    return {
      kind,
      defaultLabel: svc.default_edge_label || '',
      edges: edges.map(e => ({
        uid: e.uid,
        label: e.label || '',
        order: e.order,
        // A branch condition is ALWAYS a formula expression — kept verbatim, never
        // auto-quoted (unlike a row value, which may be a plain literal).
        formula: String((e && e.condition && e.condition.formula) ?? ''),
      })),
    };
  }
  return { kind };
}

// editable draft -> service payload (echoes the node's real service.type)
function draftToService(node, draft) {
  const stype = node?.service?.type;
  if (draft.kind === 'trigger') {
    if (node?.type === 'periodic') {
      return { type: stype, interval: draft.interval, minute: Number(draft.minute) || 0, hour: Number(draft.hour) || 0,
        // left out when the draft has none (a generated spec): the engine then keeps its own
        ...(draft.dayOfWeek != null ? { day_of_week: Number(draft.dayOfWeek) || 0 } : {}),
        ...(draft.dayOfMonth != null ? { day_of_month: Number(draft.dayOfMonth) || 1 } : {}),
        ...(draft.timezone ? { timezone: draft.timezone } : {}) };
    }
    if (node?.type === 'manual') return { type: stype };
    const table_id = draft.tableId ? Number(draft.tableId) : null;
    if (Array.isArray(draft.fieldIds)) return { type: stype, table_id, field_ids: draft.fieldIds.map(Number) };
    return { type: stype, table_id };
  }
  if (draft.kind === 'batch') {                       // T1057
    return { type: stype, table_id: draft.tableId ? Number(draft.tableId) : null, rows: writeFormula(draft.rows) };
  }
  if (draft.kind === 'csv') {                         // T1057
    const base = {
      type: stype, input_type: draft.inputType, separator: draft.separator,
      encoding: draft.encoding, first_line_is_header: !!draft.header,
    };
    if (draft.inputType === 'content') return { ...base, csv: writeFormula(draft.csv) };
    return { ...base, file: writeFormula({ text: draft.file || "''", advanced: true }) };
  }
  if (draft.kind === 'start') {                       // T1057
    return { type: stype, workflow_id: draft.workflowId ? Number(draft.workflowId) : null };
  }
  if (draft.kind === 'edablomail') {
    const expr = f => writeFormula(f).formula;
    return {
      type: stype,
      http_method: 'POST',
      // The node's OWN url/headers win when the draft does not carry them. That
      // is not belt-and-braces: the generate-spec path creates the node (server
      // side, which mints the key into these two fields) and then PATCHes it
      // from a draft built out of the spec, which never had them. Reading them
      // off the draft alone would save a mail step with no credential — a step
      // that looks fine in the editor and fails only when it runs.
      url: draft.url ?? node?.service?.url,
      headers: withMailLang(draft.headers ?? node?.service?.headers, i18next.language),
      body_type: 'json',
      body_content: writeFormula({
        text: composeMail(expr(draft.to), expr(draft.subject), expr(draft.body), !!draft.html, draft.asHtml),
        advanced: true,
      }),
    };
  }
  if (draft.kind === 'http') {
    return {
      type: stype,
      http_method: draft.method,
      url: writeFormula(draft.url),
      headers: (draft.headers || []).filter(h => (h.key || '').trim()).map(h => ({ key: h.key, value: writeFormula(h.value) })),
      body_type: draft.bodyType,
      body_content: writeFormula(draft.body),
    };
  }
  if (draft.kind === 'row') {
    const table_id = draft.tableId ? Number(draft.tableId) : null;
    // Delete: just the target row, no field values.
    if (draft.subtype === 'delete') {
      return { type: stype, table_id, row_id: writeFormula(draft.rowId) };
    }
    const field_mappings = (draft.mappings || [])
      .filter(m => m.fieldId)
      .map(m => ({ field_id: Number(m.fieldId), enabled: m.enabled !== false, value: writeFormula(m.value) }));
    // Update: row_id selects the row, field_mappings set the values.
    if (draft.subtype === 'update') {
      return { type: stype, table_id, row_id: writeFormula(draft.rowId), field_mappings };
    }
    // Create: no row_id (a fresh row), only field_mappings.
    return { type: stype, table_id, field_mappings };
  }
  if (draft.kind === 'read') {                        // T144 S4
    const table_id = draft.tableId ? Number(draft.tableId) : null;
    if (draft.subtype === 'get') {
      return { type: stype, table_id, row_id: writeFormula(draft.rowId) };
    }
    // T144 S9 — list_rows carries flat service filters + search.
    return {
      type: stype, table_id,
      filter_type: (draft.filterType || 'AND').toUpperCase(),
      filters: (draft.filters || [])
        .filter(f => f.fieldId && f.type)
        .map(f => ({
          field: Number(f.fieldId), type: f.type,
          // The engine parses this string as a formula also when the flag says it is none:
          // a bare Overdue was refused with 422 (T2494), so a literal goes out quoted.
          value: writeFormula(f.value).formula,
          value_is_formula: !!f.value?.advanced,
        })),
      search_query: writeFormula(draft.searchQuery),
      default_result_count: Math.min(MAX_LIST_LIMIT, Math.max(1, Number(draft.limit) || NEW_LIST_LIMIT)),
    };
  }
  if (draft.kind === 'agg') {                         // T144 S4
    return {
      type: stype,
      table_id: draft.tableId ? Number(draft.tableId) : null,
      field_id: draft.fieldId ? Number(draft.fieldId) : null,
      aggregation_type: draft.aggregationType || 'sum',
    };
  }
  if (draft.kind === 'email') {                       // T144 S4
    return {
      type: stype,
      use_instance_smtp_settings: draft.useInstance !== false,
      from_email: writeFormula(draft.fromEmail),
      from_name: writeFormula(draft.fromName),
      to_emails: writeFormula(draft.toEmails),
      cc_emails: writeFormula(draft.ccEmails),
      bcc_emails: writeFormula(draft.bccEmails),
      subject: writeFormula(draft.subject),
      body_type: draft.bodyType || 'plain',
      body: writeFormula(draft.body),
    };
  }
  if (draft.kind === 'iter') {                        // T144 S7
    // Always a formula expression (where the items come from) — verbatim.
    return { type: stype, source: String(draft.source ?? '') };
  }
  if (draft.kind === 'ai') {                          // T144 S9
    const t = String(draft.temperature ?? '').trim();
    return {
      type: stype,
      ai_prompt: writeFormula(draft.prompt),
      ai_output_type: draft.outputType || 'text',
      ai_temperature: t === '' ? null : Number(t),
      ai_generative_ai_type: draft.genType || null,
      ai_generative_ai_model: draft.genModel || null,
      ai_choices: String(draft.choices || '').split(',').map(c => c.trim()).filter(Boolean),
    };
  }
  if (draft.kind === 'router') {
    // A router's service type is always 'router' (no table_id -> tenant guard N/A).
    return {
      type: 'router',
      default_edge_label: draft.defaultLabel || '',
      edges: (draft.edges || []).map(e => ({
        ...(e.uid ? { uid: e.uid } : {}),
        label: e.label || '',
        ...(e.order != null ? { order: e.order } : {}),
        condition: { mode: 'simple', version: FORMULA_VERSION, formula: String(e.formula ?? '') },
      })),
    };
  }
  return null;
}

export { nodeKind, isRowTrigger, triggerRowFields, rowSubtype, orderedIds, chainFrom, iterChildren, deriveTopology, serviceToDraft, draftToService };
