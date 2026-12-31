// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/AutomationEditor.jsx — T21 S2 (increment 2).
// A list-first visual editor over Baserow's native automation engine: a workflow
// is one trigger card followed by ordered action cards. Increment 1 made the
// TRIGGER (row created/updated/deleted on a table, or periodic) and the HTTP
// REQUEST action ("fire to n8n") fully editable plus an explicit Publish.
// Increment 2 adds editors for the ROW-MUTATION actions — Update row, Create row
// and Delete row (table + row_id + per-field values) — and a "trigger field"
// variable picker that inserts a Baserow reference (get('previous_node.<id>.…'))
// into any formula value so an action can read the row that fired the trigger.
// Other Baserow-specific blocks (router/iterator/AI/Slack/email/get/list/…) still
// render READ-ONLY so they never disappear; their editors land later.
//
// Everything is a thin mapping onto S0's audited passthrough:
//   GET  /api/automations/{id}                  -> workflow + nodes
//   POST /api/automations/{id}/nodes            -> add trigger/action (needs
//                                                  reference_node_id for actions)
//   PATCH/api/automations/{id}/nodes/{nodeId}   -> write a node's service
//   POST /api/automations/{id}/publish          -> publish (async)
// Service payloads use the exact shapes verified on the live engine; formula
// fields go through ./formula (quoted literals, or verbatim for references).
// Single source of truth = Baserow.
import { Suspense, useState, useEffect, useCallback, useRef } from 'react';
import {
  X, Save, Loader2, Plus, Trash2, AlertCircle,
  UploadCloud, GitBranch, Workflow, List, Network, TriangleAlert,
} from 'lucide-react';
import { ACCENT } from '../../constants';
import { apiGet, apiPost, apiPatch, apiDelete } from '../../api/client';
import { FORMULA_VERSION } from './formula';
import { runToNodeStatus } from './runTrace';
import { nodeKind, isRowTrigger, triggerRowFields, orderedIds, chainFrom, deriveTopology, serviceToDraft, draftToService } from './editorSerde';
import { triggerVariables, nodeVariables, resultVariable, iterItemVariables, listVariables, requestVariables, fileSources, firstRowRefs } from './conditionTree';
import { controlCls, nodeAction, ConditionField, AddActionMenu } from './StepCards';
import StepCardBody from './StepCardBody';
import TestRun from './TestRun';
import { selfStart } from './selfStart';
import TriggerCard, { TRIGGER_TYPES } from './TriggerCard';
import { TraceCardWrap, TraceBar } from './TraceBits';
import lazyWithReload from '../../utils/lazyWithReload';

// T21 S8 - the read-only graph canvas, lazy so React Flow ships as its own
// chunk and the editor pays nothing until the first switch to the Graph view.
// T1138: lazyWithReload rather than React.lazy -- a deploy deletes this chunk under
// any tab still holding the previous build's filenames.
const GraphView = lazyWithReload(() => import('./GraphView'), 'automation-graph');


export default function AutomationEditor({ workflowId, onClose, onSaved }) {
  const [wf, setWf] = useState(null);
  // T1760: server-reported capability flags for the step catalogue. `undefined`
  // until the first load, and the catalogue greys ONLY on an explicit false --
  // so a slow or failed load offers every step rather than hiding one that works.
  const [flags, setFlags] = useState({});
  const [nodes, setNodes] = useState([]);
  const [tables, setTables] = useState([]);
  const [name, setName] = useState('');
  const nameEdited = useRef(false);   // T2494: a typed name is a draft too -- a reload after "Add action" must keep it
  const [drafts, setDrafts] = useState({});      // nodeId -> draft
  const [fieldsByTable, setFieldsByTable] = useState({}); // tableId -> fields[]
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);        // saving / adding / publishing
  const [msg, setMsg] = useState(null);           // {kind:'ok'|'err', text}
  const [addOpen, setAddOpen] = useState(null);   // open add-menu key: 'top' | 'else' | 'b<idx>' | null
  const [pickTrigger, setPickTrigger] = useState(false);
  const [view, setView] = useState('graph');      // 'graph' (default, T144) | 'steps'
  // T21 S7 — execution-trace overlay: run history for the selector + which run is on.
  const [runs, setRuns] = useState(null);                   // null = loading, [] = none
  const [selectedRunId, setSelectedRunId] = useState(null); // null/'' = trace off
  const fieldReqRef = useRef(new Set());          // tables already requested

  // Load a table's fields once (used by row-action field pickers + variable menu).
  const ensureFields = useCallback(async (tid) => {
    if (!tid) return;
    const key = String(tid);
    if (fieldReqRef.current.has(key)) return;
    fieldReqRef.current.add(key);
    try {
      const r = await apiGet(`/api/baserow/tables/${key}/fields`);
      setFieldsByTable(prev => ({ ...prev, [key]: Array.isArray(r?.fields) ? r.fields : [] }));
    } catch {
      fieldReqRef.current.delete(key); // allow a later retry
      setFieldsByTable(prev => ({ ...prev, [key]: [] }));
    }
  }, []);

  const reload = useCallback(async (fresh = false) => {
    setError(null);
    try {
      const d = await apiGet(`/api/automations/${workflowId}`);
      const raw = Array.isArray(d?.nodes) ? d.nodes : [];
      // T2489: an automation saved before the row number existed is repaired here
      const root = raw.find(n => n.id === d?.workflow?.graph?.['0']);
      const ns = isRowTrigger(root?.type) ? raw.map(n => ({ ...n, service: firstRowRefs(n.service, root.id) })) : raw;
      setWf(d?.workflow || null);
      setFlags({ aiAvailable: d?.aiAvailable, aiModels: d?.aiModels });
      setNodes(ns);
      if (fresh === true) nameEdited.current = false;   // just saved
      if (!nameEdited.current) setName((d?.workflow?.name) || '');
      // T144 S10 (E2E find): adding/removing a node reloads the workflow — the
      // drafts must NOT be rebuilt from the saved services wholesale, or every
      // unsaved edit (the trigger's table, a filter, an iterator's source…)
      // silently vanishes the moment another step is added. Keep the LOCAL
      // draft for every node that still exists; only new nodes get a fresh
      // one. Save draft still persists everything explicitly — and passes
      // fresh=true, because a successful save NORMALIZES services engine-side
      // (router edges get their uid, formulas get canonical shapes); keeping
      // stale local drafts past that point would resend uid-less edges and
      // duplicate branches. `fresh` = true (all) or an array of node ids to
      // rebuild selectively (persistRouterEdges refreshes just the router).
      setDrafts(prev => {
        const freshSet = Array.isArray(fresh) ? new Set(fresh.map(String)) : null;
        const dr = {};
        for (const n of ns) {
          const keep = fresh !== true && !(freshSet && freshSet.has(String(n.id)));
          dr[n.id] = (keep && prev && prev[n.id]) ? prev[n.id] : serviceToDraft(n);
        }
        return dr;
      });
    } catch (e) {
      setError(e?.message || 'Failed to load');
    } finally {
      setLoading(false);
    }
  }, [workflowId]);

  useEffect(() => { reload(); }, [reload]);
  useEffect(() => { apiGet('/api/raw/tables').then(t => setTables(Array.isArray(t) ? t : [])).catch(() => setTables([])); }, []);

  // T21 S7 — run history for the trace selector (same endpoint the list row /
  // RunHistoryPanel uses). Reusable: the T144 S6 test-run poller calls it too.
  const loadRuns = useCallback(async () => {
    const h = await apiGet(`/api/automations/${workflowId}/history`).catch(() => null);
    const r = Array.isArray(h?.results) ? [...h.results] : [];
    r.sort((a, b) => new Date(b?.started_on || 0) - new Date(a?.started_on || 0));
    setRuns(r);
    return r;
  }, [workflowId]);
  useEffect(() => { loadRuns(); }, [loadRuns]);

  // Fetch fields for every table referenced by the trigger or a row action.
  // The DRAFT wins over the saved service: the moment the owner picks the
  // trigger's table in the dropdown it only exists in the draft (it reaches the
  // service on Save draft), and the condition builder / variable catalogue must
  // light up immediately — not one save later.
  useEffect(() => {
    const g = wf?.graph || {};
    const byId = Object.fromEntries(nodes.map(n => [n.id, n]));
    const want = new Set();
    const tnode = byId[g['0']];
    const tdraft = tnode ? drafts[tnode.id] : null;
    if (tdraft?.kind === 'trigger' && tdraft.tableId) want.add(tdraft.tableId);
    else if (tnode?.service?.table_id) want.add(tnode.service.table_id);
    for (const n of nodes) {
      const dr = drafts[n.id];
      if (dr && ['row', 'read', 'agg', 'batch'].includes(dr.kind) && dr.tableId) want.add(dr.tableId);
    }
    want.forEach(t => ensureFields(t));
  }, [nodes, wf, drafts, ensureFields]);

  const graph = wf?.graph || {};
  const order = orderedIds(graph, nodes);   // Save-draft iteration order (all nodes, loop bodies included)
  const nodeById = Object.fromEntries(nodes.map(n => [n.id, n]));
  const rootId = graph['0'];
  // T21 S7 — project the chosen run onto the node ids the editor renders. byNode keys
  // are strings; `node` from node_histories is the same AutomationNode id cards key on.
  // traceMatched/Total answers "do this run's steps match the current version?".
  const selectedRun = (Array.isArray(runs) ? runs : []).find(r => String(r?.id) === String(selectedRunId)) || null;
  const trace = selectedRun ? runToNodeStatus(selectedRun) : null;
  const traceByNode = trace ? trace.byNode : null;
  const cardStatus = (id) => (traceByNode && id != null ? traceByNode[String(id)] : undefined);
  const renderedNodeIds = new Set((nodes || []).map(n => String(n.id)));
  const traceTotal = trace ? Object.keys(trace.byNode).length : 0;
  const traceMatched = trace ? Object.keys(trace.byNode).filter(k => renderedNodeIds.has(k)).length : 0;
  const hasTrigger = rootId != null && nodeById[rootId];

  // Trigger row reference: only row triggers expose row fields as variables.
  const trigNode = hasTrigger ? nodeById[rootId] : null;
  const trigDraft = hasTrigger ? drafts[rootId] : null;
  // draft first (see the fields effect above), saved service as the fallback
  const triggerTableId = (trigDraft?.kind === 'trigger' && trigDraft.tableId)
    ? trigDraft.tableId
    : (trigNode?.service?.table_id || null);
  const triggerIsRow = isRowTrigger(trigNode?.type);
  const triggerVars = (triggerIsRow && triggerTableId)
    ? triggerRowFields(trigNode?.type, trigDraft, fieldsByTable[String(triggerTableId)]) : null;
  // T141 — one variable catalogue for every formula surface in this editor
  // (row-action values, HTTP url/headers/body, branch conditions).
  const formulaVars = (triggerIsRow && rootId != null)
    ? { variables: triggerVariables(rootId, triggerVars), tableId: triggerTableId, nodeId: rootId }
    : null;

  const setDraft = (id, d) => { setDrafts(p => ({ ...p, [id]: d })); setMsg(null); };

  async function addTrigger(type) {
    setPickTrigger(false); setBusy(true); setMsg(null);
    try {
      await apiPost(`/api/automations/${workflowId}/nodes`, { type });
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Could not add trigger' }); }
    finally { setBusy(false); }
  }

  // Add an action node. `refId` is the node it attaches after; `output` (a router
  // edge uid) hangs it on that branch — omitted/undefined puts it on the linear
  // path or the router's default/else branch (next['']). Verified on the live engine.
  // T144 S7: position 'child' (engine NodePosition) puts it INSIDE `refId`
  // when that node is a container (iterator) — the loop's first step.
  async function addAction(type, refId, output, position) {
    setAddOpen(null); setBusy(true); setMsg(null);
    try {
      const body = { type, reference_node_id: refId != null ? refId : rootId };
      if (output != null) body.output = output;
      if (position != null) body.position = position;
      await apiPost(`/api/automations/${workflowId}/nodes`, body);
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Could not add action' }); }
    finally { setBusy(false); }
  }

  // Add a router ("If / branches") at the end of a CONTAINER — the spine by
  // default, or a loop lane when `iterId` is given. Starts with one empty
  // branch; conditions/actions are filled below. T1056 S2: the engine runs a
  // router inside a loop per iteration (measured), so a lane is a legal home.
  // T1056 S2b gave this an argument (which loop lane to add the router to) but
  // left the spine call site as `onRouter={addRouter}` — an onClick handler, so
  // it arrived as the click EVENT, which is != null and turned every spine
  // router into a malformed child insert. Normalise here as well as at the call
  // site: only a real node id names a lane, anything else means the spine.
  async function addRouter(arg) {
    const iterId = (typeof arg === 'number' || typeof arg === 'string') ? arg : null;
    setAddOpen(null); setBusy(true); setMsg(null);
    try {
      const body = { type: 'router' };
      if (iterId != null) {
        const kids = iterLanes[String(iterId)] || [];
        if (kids.length) body.reference_node_id = kids[kids.length - 1];
        else { body.reference_node_id = iterId; body.position = 'child'; }
      } else {
        body.reference_node_id = topActions.length ? topActions[topActions.length - 1] : rootId;
      }
      await apiPost(`/api/automations/${workflowId}/nodes`, body);
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Could not add condition' }); }
    finally { setBusy(false); }
  }

  async function removeNode(id) {
    setBusy(true); setMsg(null);
    try { const r = await apiDelete(`/api/automations/${workflowId}/nodes/${id}`); await reload(); const why = r?.keysNotRevoked ? 'could not be revoked' : r?.keysUnread ? 'could not be read, so it may still work' : null;   // T2450
      if (why) setMsg({ kind: 'err', text: `The step is deleted, but its mail key ${why}. Ask the workspace owner to check API access.` }); } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Could not delete' }); }
    finally { setBusy(false); }
  }

  async function save() {
    setBusy(true); setMsg(null);
    try {
      if ((name || '').trim() && name !== wf?.name) {
        await apiPatch(`/api/automations/${workflowId}`, { name: name.trim() });
      }
      for (const id of order) {
        const node = nodeById[id]; const draft = drafts[id];
        if (!node || !draft) continue;
        const svc = draftToService(node, draft);
        if (svc) await apiPatch(`/api/automations/${workflowId}/nodes/${id}`, { service: svc });
      }
      await reload(true);   // fresh drafts: the engine normalized the services
      setMsg({ kind: 'ok', text: 'Saved as draft' });
      onSaved?.();
      return true;
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Save failed' }); return false; }
    finally { setBusy(false); }
  }

  async function publish() {
    setBusy(true); setMsg(null);
    try {
      // T2494: a refused save used to be swallowed here: the OLD steps went live and the bar said "Published"
      if (!(await save())) return;
      setBusy(true);
      await apiPost(`/api/automations/${workflowId}/publish`, {}, { timeoutMs: 60_000 });   // T2703: may wait for Baserow
      setMsg({ kind: 'ok', text: 'Published — running in Baserow' });
      onSaved?.();
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Publish failed' }); }
    finally { setBusy(false); }
  }


  const startsItself = selfStart(nodeById[rootId], drafts[rootId], nodes, drafts);
  // ---- container / router layout (recomputed each render) ----
  // T1056 S2 — a router closes the CONTAINER it sits in, and a container is
  // either the spine or one loop lane. The engine has always allowed a router
  // inside a loop (measured: its branch runs per iteration); the editor used to
  // assume exactly one, found by scanning the spine. deriveTopology() (pure,
  // covered by scripts/test_topology.cjs) answers both questions at once.
  const iterIds = nodes.filter(n => nodeKind(n?.type) === 'iter').map(n => n.id);
  const topology = deriveTopology(graph, rootId, (id) => nodeKind(nodeById[id]?.type), iterIds);
  const topActions = topology.spine.actions;
  const routerId = topology.spine.routerId;
  // Every router in the workflow, with the branch chains hanging off it. The
  // edges live in the DRAFT (they are service config), the chains in the graph.
  const routerInfo = (rid) => {
    if (rid == null) return null;
    const draft = drafts[rid] || null;
    const edges = (draft && draft.edges) || [];
    const chains = {};
    for (const e of edges) chains[e.uid] = chainFrom(graph, rid, e.uid);
    const els = chainFrom(graph, rid, '');
    return {
      id: rid, draft, edges, branchChains: chains, elseChain: els,
      hasActions: els.length > 0 || Object.values(chains).some(c => c.length > 0),
    };
  };
  const spineRouter = routerInfo(routerId);
  const routerDraft = spineRouter?.draft ?? null;
  const routerEdges = spineRouter?.edges ?? [];
  const branchChains = spineRouter?.branchChains ?? {};
  const elseChain = spineRouter?.elseChain ?? [];
  const routerHasActions = spineRouter?.hasActions ?? false;

  // T1056 S2 — every router in the workflow, keyed by id, so the branch UI works
  // the same whether the router closes the spine or a loop lane.
  const routerOf = {};
  for (const rid of Object.keys(topology.containerOf)) {
    const info = routerInfo(nodeById[rid] ? nodeById[rid].id : Number(rid));
    if (info) routerOf[String(info.id)] = info;
  }
  const laneRouterId = (iterId) => topology.lanes[String(iterId)]?.routerId ?? null;

  // T144 S7 — iterator lanes: every iterator's ordered loop body, wherever the
  // iterator sits (spine, branch, nested loop). Keyed by iterator id. A lane
  // stops at its router, exactly like the spine does; the router block is drawn
  // right after the lane's actions by renderRouterBlock().
  const iterLanes = {};
  for (const id of iterIds) iterLanes[String(id)] = topology.lanes[String(id)]?.actions || [];
  const addIterAction = (iterId, type) => {
    const kids = iterLanes[String(iterId)] || [];
    if (kids.length) addAction(type, kids[kids.length - 1], undefined);
    else addAction(type, iterId, undefined, 'child');   // first step INSIDE the loop
  };
  // Upstream steps that return a LIST: row triggers (their payload is a list of
  // rows), List multiple rows, and the batch / CSV steps (T1057).
  const TRIGGER_NICE = { created: 'Rows are created', updated: 'Rows are updated', deleted: 'Rows are deleted' };
  const listSourcesFor = (targetId) => {
    const out = [];
    for (const id of upstreamOf(targetId)) {
      const n = nodeById[id];
      if (!n) continue;
      const kind = nodeKind(n.type);
      const rowTrig = isRowTrigger(n.type);
      if (!rowTrig && kind !== 'batch' && kind !== 'csv' && !(kind === 'read' && drafts[id]?.subtype === 'list')) continue;
      const nice = TRIGGER_NICE[String(n.type).match(/rows_(created|updated|deleted)/)?.[1]] || 'Watched fields change';
      const label = n.label || (rowTrig ? nice + ' (trigger)' : nodeAction(n).label);
      out.push({ id, label, expr: "get('previous_node." + id + "')" });
    }
    return out;
  };
  // Persist the router's full edge array (labels + conditions) immediately. Used
  // by add/remove-branch because an action can only target a branch whose uid
  // already exists in Baserow; carries any unsaved draft edits along. Baserow
  // renormalizes `order` and preserves uids (verified on the live engine).
  async function persistRouterEdges(rid, edges) {
    if (!rid) return;
    const info = routerOf[String(rid)];
    setBusy(true); setMsg(null);
    try {
      const svc = {
        type: 'router',
        default_edge_label: (info?.draft && info.draft.defaultLabel) || '',
        edges: edges.map(e => ({
          ...(e.uid ? { uid: e.uid } : {}),
          label: e.label || '',
          ...(e.order != null ? { order: e.order } : {}),
          condition: { mode: 'simple', version: FORMULA_VERSION, formula: String(e.formula ?? '') },
        })),
      };
      await apiPatch(`/api/automations/${workflowId}/nodes/${rid}`, { service: svc });
      await reload([rid]);   // the engine just assigned edge uids — pick them up
    } catch (e) { setMsg({ kind: 'err', text: e?.message || 'Could not update branches' }); }
    finally { setBusy(false); }
  }
  function addBranch(rid) {
    const uid = (window.crypto && window.crypto.randomUUID)
      ? window.crypto.randomUUID()
      : `e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    persistRouterEdges(rid, [...(routerOf[String(rid)]?.edges || []), { uid, label: '', order: null, formula: '' }]);
  }
  function removeBranch(rid, i) {
    persistRouterEdges(rid, (routerOf[String(rid)]?.edges || []).filter((_, j) => j !== i));
  }
  const setBranch = (rid, i, patch) => {
    const info = routerOf[String(rid)];
    if (!info?.draft) return;
    setDraft(rid, { ...info.draft, edges: info.edges.map((e, j) => (j === i ? { ...e, ...patch } : e)) });
  };
  const setRouter = (rid, patch) => {
    const info = routerOf[String(rid)];
    if (info?.draft) setDraft(rid, { ...info.draft, ...patch });
  };
  const addBranchAction = (rid, i, type) => {
    const info = routerOf[String(rid)];
    const e = info?.edges[i]; if (!e) return;
    const chain = info.branchChains[e.uid] || [];
    if (chain.length) addAction(type, chain[chain.length - 1], undefined);
    else addAction(type, rid, e.uid);
  };
  const addElseAction = (rid, type) => {
    const info = routerOf[String(rid)];
    if (!info) return;
    if (info.elseChain.length) addAction(type, info.elseChain[info.elseChain.length - 1], undefined);
    else addAction(type, rid, undefined);
  };

  // T144 S8 — rename a step (Baserow's Label field). Immediate PATCH like the
  // router edges: the label lives on the NODE, not in the service draft.
  async function patchNode(id, body, failed) {
    setBusy(true); setMsg(null);
    try {
      await apiPatch(`/api/automations/${workflowId}/nodes/${id}`, body);
      await reload();
    } catch (e) { setMsg({ kind: 'err', text: e?.message || failed }); }
    finally { setBusy(false); }
  }
  const renameNode = (id, label) => patchNode(id, { label: String(label ?? '').trim() }, 'Could not rename the step');
  const saveRetry = (id, retry) => patchNode(id, { retry }, 'Could not save the setting');   // T2733

  // T144 S1 — the canvas edits, so it must SEE the drafts: patch each node's
  // service from its draft (draftToService is the exact payload Save would
  // send), falling back to the saved service when the draft doesn't serialize.
  const liveNodes = nodes.map(n => {
    const d = drafts[n.id];
    if (!d) return n;
    const svc = draftToService(n, d);
    return svc ? { ...n, service: { ...(n.service || {}), ...svc } } : n;
  });
  // T144 S5 — the data catalogue is no longer trigger-only: every ROW-PRODUCING
  // step upstream of the one being edited contributes its variables, exactly
  // like Baserow's data picker. Upstream of a spine node = the spine before it;
  // upstream of a branch node = the whole spine + that branch's earlier steps;
  // the router's conditions see the spine before the router; a loop step sees
  // everything its iterator sees + the current item + earlier loop steps.
  // T144 S8 — STRUCTURAL step numbering for the variable groups. The flat
  // orderedIds walk misses loop bodies and router lanes ("step 0" for anything
  // off the spine), and two same-named steps would then merge under one group
  // header in the palette. Walk the real structure instead: spine (expanding
  // loops in place), then each branch lane, then the else lane.
  const stepIndexById = {};
  {
    let n = 0;
    const visit = (id) => {
      if (id == null || stepIndexById[id] != null) return;
      stepIndexById[id] = ++n;
      for (const kid of (iterLanes[String(id)] || [])) visit(kid);
    };
    if (rootId != null) stepIndexById[rootId] = 0;   // the trigger is no numbered step: the first action is step 1 (card and picker)
    for (const id of topActions) visit(id);
    if (routerId != null) {
      visit(routerId);
      for (const e of routerEdges) for (const id of (branchChains[e.uid] || [])) visit(id);
      for (const id of elseChain) visit(id);
    }
  }
  const producerVars = (id) => {
    const n = nodeById[id]; const d = drafts[id];
    if (!n) return [];
    const kind = nodeKind(n.type);
    const stepLabel = () => (n.label || nodeAction(n).label) + ' (step ' + (stepIndexById[id] ?? '?') + ')';
    const tid = d?.tableId ?? n.service?.table_id ?? null;
    if (kind === 'trigger') {
      if (triggerIsRow) return triggerVariables(id, triggerVars);
      // T144 S8 — an HTTP trigger's payload: one opaque variable (the whole
      // request body). Baserow drills into it with sample data; without a
      // sample the keys are unknowable, so the owner appends `.key` by hand.
      if (String(n.type) === 'http_trigger') return requestVariables(id, runs);
      return [];
    }
    if (kind === 'read' && d?.subtype === 'list') return listVariables(id, fieldsByTable[String(tid)] || [], stepLabel());
    if (kind === 'read' && d?.subtype === 'get') return nodeVariables(id, fieldsByTable[String(tid)] || [], stepLabel());
    if (kind === 'row' && (d?.subtype === 'create' || d?.subtype === 'update'))
      return nodeVariables(id, fieldsByTable[String(tid)] || [], stepLabel());
    if (kind === 'agg') return resultVariable(id, stepLabel());
    if (kind === 'ai') return resultVariable(id, stepLabel(), 'Text');   // T144 S9 — the AI response
    if (kind === 'iter') {
      // T144 S10 — inside the loop, the current item comes from the engine's
      // `current_iteration` data provider ({index, item}); previous_node.<iter>
      // resolves to the WHOLE source list, not the item (live E2E finding).
      // The item's fields are the source table's fields, addressed by TITLE.
      const src = String((d?.kind === 'iter' ? d.source : n.service?.source) ?? '');
      const m = src.match(/previous_node\.(\d+)/);
      const srcNode = m ? nodeById[Number(m[1])] ?? nodeById[m[1]] : null;
      const srcDraft = m ? drafts[Number(m[1])] ?? drafts[m[1]] : null;
      const srcTid = srcDraft?.tableId ?? srcNode?.service?.table_id ?? null;
      const lbl = (n.label || 'Iterate on items') + ' (current item)';
      // A CSV has no table behind it: the item is offered whole and the author adds `.item.Column`.
      if (!srcTid) return nodeKind(srcNode?.type) !== 'csv' ? [] : [{ name: 'Current item', type: 'JSON', expr: "get('current_iteration." + id + ".item')", group: lbl }];
      return iterItemVariables(id, fieldsByTable[String(srcTid)] || [], lbl);
    }
    return [];
  };
  const upstreamOf = (targetId) => {
    // spine (trigger + topActions [+ router]) …
    const spine = [rootId, ...topActions, ...(routerId ? [routerId] : [])];
    const si = spine.indexOf(targetId);
    if (si >= 0) return spine.slice(0, si);
    // … a branch of ANY router (T1056 S2: a router may close the spine or a loop
    // lane): everything the router itself sees, the router, then the branch's
    // earlier steps. Recursion covers a router inside a loop inside a branch.
    for (const info of Object.values(routerOf)) {
      for (const chain of [...Object.values(info.branchChains), info.elseChain]) {
        const ci = chain.indexOf(targetId);
        if (ci >= 0) return [...upstreamOf(info.id), info.id, ...chain.slice(0, ci)];
      }
    }
    // … or INSIDE a loop (T144 S7): everything the iterator sees, the iterator
    // itself (= the current item), then the loop's earlier steps. Recursion
    // covers nested loops.
    for (const [iterId, kids] of Object.entries(iterLanes)) {
      const ci = kids.indexOf(targetId);
      if (ci >= 0) {
        const iid = nodeById[iterId] ? nodeById[iterId].id : iterId;
        return [...upstreamOf(iid), iid, ...kids.slice(0, ci)];
      }
    }
    return [rootId, ...topActions];
  };
  // T1056 — the producers a CONDITION can read. Same walk as producerVars, but
  // a condition needs more than an expression: the field list (to build rows and
  // decide text vs number), the table id (FilterControl renders select options
  // from it) and HOW the producer is addressed — `node` reads
  // previous_node.<id>.field_<id>, `iter` reads current_iteration.<id>.item.<Title>.
  // Producers with no row shape (HTTP payload, Summarize result, AI answer) are
  // not candidates: there are no fields to build a filter row from.
  const producerSources = (targetId) => {
    if (rootId == null) return [];
    const out = [];
    for (const id of upstreamOf(targetId)) {
      const n = nodeById[id]; const d = drafts[id];
      if (!n) continue;
      const kind = nodeKind(n.type);
      const stepLabel = () => (n.label || nodeAction(n).label) + ' (step ' + (stepIndexById[id] ?? '?') + ')';
      const tid = d?.tableId ?? n.service?.table_id ?? null;
      if (kind === 'trigger') {
        if (triggerIsRow && triggerTableId && (triggerVars || []).length) {
          out.push({ key: 'n' + id, kind: 'node', id, list: true, tableId: triggerTableId, fields: triggerVars, label: 'Trigger row' });
        }
        continue;
      }
      if ((kind === 'read' && d?.subtype === 'get')
        || (kind === 'row' && (d?.subtype === 'create' || d?.subtype === 'update'))) {
        const fields = fieldsByTable[String(tid)] || [];
        if (tid && fields.length) out.push({ key: 'n' + id, kind: 'node', id, tableId: tid, fields, label: stepLabel() });
        continue;
      }
      if (kind === 'iter') {
        const src = String((d?.kind === 'iter' ? d.source : n.service?.source) ?? '');
        const m = src.match(/previous_node\.(\d+)/);
        const srcNode = m ? nodeById[Number(m[1])] ?? nodeById[m[1]] : null;
        const srcDraft = m ? drafts[Number(m[1])] ?? drafts[m[1]] : null;
        const srcTid = srcDraft?.tableId ?? srcNode?.service?.table_id ?? null;
        const fields = fieldsByTable[String(srcTid)] || [];
        if (srcTid && fields.length) {
          out.push({ key: 'i' + id, kind: 'iter', id, tableId: srcTid, fields,
            label: (n.label || 'Iterate on items') + ' (current item)' });
        }
      }
    }
    return out;
  };

  // T1057 — File fields the CSV step can read, from every row-shaped producer.
  const fileSourcesFor = (targetId) => producerSources(targetId).filter(p => p.kind === 'node')
    .flatMap(p => fileSources(p.id, p.fields, p.label, p.list));
  const varsFor = (targetId) => {
    if (rootId == null) return null;
    const variables = upstreamOf(targetId).flatMap(producerVars);
    if (!variables.length) return null;
    return { variables, tableId: triggerTableId, nodeId: rootId };
  };
  // Everything the graph needs to mutate the workflow — the editor's own
  // handlers, no second state machine.
  const graphEditor = {
    drafts, setDraft, busy,
    rootId, topActions, routerId, routerDraft, routerEdges, branchChains, elseChain, routerHasActions,
    iterLanes, addIterAction, listSourcesFor, fileSourcesFor, workflowId, renameNode, saveRetry, laneRouterId, routerOf,
    formulaVars, triggerVars, varsFor, producerSources, aiModels: flags.aiModels,
    addTrigger, addAction, addRouter, removeNode,
    setBranch, addBranch, removeBranch, setRouter, addBranchAction, addElseAction,
  };

  // One action card (reused for top-level, branch and else actions). `num` is an
  // optional small index shown for top-level steps; omit it for nested ones.
  const renderActionCard = (id, num) => {
    const node = nodeById[id]; const draft = drafts[id]; const kind = nodeKind(node?.type);
    const meta = nodeAction(node);
    const ActIcon = meta.Icon;
    const cardVars = varsFor(id);   // T144 S5 — every upstream producer, not just the trigger
    const iterKids = kind === 'iter' ? (iterLanes[String(id)] || []) : [];
    return (
      <TraceCardWrap key={id} status={cardStatus(id)}>
      <div className="rounded-lg border border-line overflow-hidden">
        <div className="flex items-center gap-2 px-3 py-2 bg-surface-2">
          {num != null && <span className="text-2xs text-fg-faint w-4">{num}</span>}
          <ActIcon size={14} style={{ color: ACCENT }} />
          <span className="text-sm text-fg-2 flex-1">{node?.label || meta.label}</span>
          <button onClick={() => removeNode(id)} disabled={busy || iterKids.length > 0}
            title={iterKids.length ? 'Remove the steps inside the loop first' : 'Delete step'}
            className="text-fg-faint hover:text-danger disabled:opacity-30"><Trash2 size={14} /></button>
        </div>
        <div className="px-3 py-3">
          <StepCardBody node={node} draft={draft} set={d => setDraft(id, d)} tables={tables} aiModels={flags.aiModels}
            fieldsByTable={fieldsByTable} vars={cardVars} workflowId={workflowId}
            listSources={listSourcesFor(id)} fileSources={fileSourcesFor(id)} busy={busy} onRetry={saveRetry} />
          {kind === 'iter' && (
            // T144 S7 — the loop body, indented under its iterator (mirrors the
            // canvas's sub-column). Adding here uses position 'child' for the
            // first step and appends after the last one otherwise.
            <div className="mt-3 pl-3 border-l-2 border-dashed border-line space-y-2">
              <div className="text-2xs uppercase tracking-wide text-fg-faint">For each item</div>
              {iterKids.map(cid => renderActionCard(cid))}
              {laneRouterId(id) && renderRouterBlock(laneRouterId(id))}
              {!laneRouterId(id) && (
                <AddActionMenu flags={flags} open={addOpen === 'iter' + id} onOpen={() => setAddOpen('iter' + id)}
                  onCancel={() => setAddOpen(null)} busy={busy} fullWidth includeRouter
                  onPick={type => addIterAction(id, type)} onRouter={() => addRouter(id)} />
              )}
            </div>
          )}
        </div>
      </div>
      </TraceCardWrap>
    );
  };

  // T1056 S2 — the "If / branches" block for ONE router. Reused for the router
  // that closes the spine and for a router that closes a loop lane; `key` keeps
  // the AddActionMenu ids unique when two routers are open at once.
  const renderRouterBlock = (rid) => {
    const info = routerOf[String(rid)];
    if (!info) return null;
    return (
      <TraceCardWrap key={'router' + rid} status={cardStatus(rid)}>
      <div className="rounded-lg border border-line overflow-hidden">
        <div className="flex items-center gap-2 px-3 py-2 bg-surface-2">
          <GitBranch size={14} style={{ color: ACCENT }} />
          <span className="text-sm text-fg-2 flex-1">{nodeById[rid]?.label || 'Conditional branches'}</span>
          <button onClick={() => removeNode(rid)} disabled={busy || info.hasActions}
            title={info.hasActions ? 'Clear the actions in its branches first' : 'Remove branches'}
            className="text-fg-faint hover:text-danger disabled:opacity-30"><Trash2 size={14} /></button>
        </div>
        <div className="px-3 py-3 space-y-3">
          {info.edges.map((e, i) => {
            const chain = info.branchChains[e.uid] || [];
            return (
              <div key={e.uid || i} className="rounded-lg border border-line">
                <div className="px-2.5 py-2 border-b border-line bg-surface space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="text-2xs uppercase tracking-wide text-fg-faint shrink-0">If</span>
                    <input className={controlCls + ' flex-1'} value={e.label || ''} placeholder="Branch name (optional)"
                      onChange={ev => setBranch(rid, i, { label: ev.target.value })} />
                    <button type="button" disabled={busy || chain.length > 0}
                      title={chain.length > 0 ? 'Remove this branch’s actions first' : 'Remove branch'}
                      onClick={() => removeBranch(rid, i)}
                      className="text-fg-faint hover:text-danger disabled:opacity-30 shrink-0"><Trash2 size={14} /></button>
                  </div>
                  <ConditionField value={e.formula} onChange={f => setBranch(rid, i, { formula: f })}
                    vars={varsFor(rid)} sources={producerSources(rid)} />
                </div>
                <div className="px-2.5 py-2 space-y-2">
                  {chain.length === 0
                    ? <p className="text-2xs text-fg-faint">No actions yet.</p>
                    : chain.map(aid => renderActionCard(aid, null))}
                  <AddActionMenu flags={flags} open={addOpen === `b${rid}-${i}`} onOpen={() => setAddOpen(`b${rid}-${i}`)}
                    onCancel={() => setAddOpen(null)} busy={busy} fullWidth
                    onPick={type => addBranchAction(rid, i, type)} />
                </div>
              </div>
            );
          })}

          <button type="button" onClick={() => addBranch(rid)} disabled={busy}
            className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 border border-dashed border-line rounded-lg px-3 py-1.5 w-full justify-center">
            <Plus size={12} /> Add branch
          </button>

          {/* default / else branch */}
          <div className="rounded-lg border border-line">
            <div className="px-2.5 py-2 border-b border-line bg-surface flex items-center gap-2">
              <span className="text-2xs uppercase tracking-wide text-fg-faint shrink-0">Otherwise</span>
              <input className={controlCls + ' flex-1'} value={(info.draft && info.draft.defaultLabel) || ''}
                placeholder="Default branch name (optional)"
                onChange={ev => setRouter(rid, { defaultLabel: ev.target.value })} />
            </div>
            <div className="px-2.5 py-2 space-y-2">
              {info.elseChain.length === 0
                ? <p className="text-2xs text-fg-faint">No actions — does nothing when no branch matches.</p>
                : info.elseChain.map(aid => renderActionCard(aid, null))}
              <AddActionMenu flags={flags} open={addOpen === `else${rid}`} onOpen={() => setAddOpen(`else${rid}`)}
                onCancel={() => setAddOpen(null)} busy={busy} fullWidth
                onPick={type => addElseAction(rid, type)} />
            </div>
          </div>
        </div>
        <div className="px-3 pb-3 -mt-1">
          <p className="text-2xs text-fg-faint">An always-run action after a branch isn’t possible — branches don’t rejoin. Put such actions above the condition.</p>
        </div>
      </div>
      </TraceCardWrap>
    );
  };

  // T144b — the editor takes the whole page EXCEPT the app sidebar: measure the
  // real sidebar (it collapses, so no hardcoded width) and anchor the overlay
  // right of it. Falls back to 0 when the shell isn't there (e.g. tests).
  const [leftInset, setLeftInset] = useState(0);
  useEffect(() => {
    const measure = () => {
      const sb = document.querySelector('[data-app-sidebar]');
      setLeftInset(sb ? Math.round(sb.getBoundingClientRect().width) : 0);
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);

  return (
    <div className="fixed top-0 bottom-0 right-0 z-50 flex items-stretch justify-center p-3"
      style={{ left: leftInset, background: 'rgba(0,0,0,0.45)' }}>
      <div className="bg-surface rounded-xl shadow-modal w-full flex flex-col" style={{ maxHeight: '100%' }}>
        {/* header */}
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          <Workflow size={18} style={{ color: ACCENT }} />
          <input className="flex-1 min-w-0 text-base font-semibold bg-transparent outline-none text-fg"
            value={name} onChange={e => { nameEdited.current = true; setName(e.target.value); }} placeholder="Automation name" />
          {hasTrigger && (
            <TestRun workflowId={workflowId} onDemand={!!wf?.immediate_dispatch} runs={runs} loadRuns={loadRuns}
              onRun={setSelectedRunId} busy={busy} setMsg={setMsg} />
          )}
          <div className="flex items-center rounded-lg border border-line overflow-hidden shrink-0">
            <button onClick={() => setView('steps')} title="Steps view"
              className={'px-2 py-1.5 ' + (view === 'steps' ? 'bg-surface-2 text-fg-2' : 'text-fg-faint hover:text-fg-2')}>
              <List size={14} />
            </button>
            <button onClick={() => setView('graph')} title="Graph view"
              className={'px-2 py-1.5 border-l border-line ' + (view === 'graph' ? 'bg-surface-2 text-fg-2' : 'text-fg-faint hover:text-fg-2')}>
              <Network size={14} />
            </button>
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2"><X size={18} /></button>
        </div>

        {/* body — graph mode: fixed column, canvas fills the leftover height;
            steps mode: the usual scrolling list */}
        <div className={view === 'graph'
          ? 'flex-1 min-h-0 overflow-hidden p-4 flex flex-col gap-3'
          : 'flex-1 overflow-y-auto p-4 space-y-3'}>
          {loading && <div className="flex items-center gap-2 text-sm text-fg-faint py-8 justify-center"><Loader2 size={14} className="animate-spin" /> Loading…</div>}
          {error && <div className="flex items-center gap-2 text-sm text-danger"><AlertCircle size={14} /> {error}</div>}

          {!loading && !error && (
            <>
              {/* EXECUTION TRACE — overlay a past run's outcome on the cards (T21 S7) */}
              {hasTrigger && (
                <TraceBar runs={runs} selectedRunId={selectedRunId} onSelect={setSelectedRunId}
                  matched={traceMatched} total={traceTotal} />
              )}
              {startsItself && (   /* T2623: above both views, the graph is the one that opens */
                <p className="flex items-start gap-1.5 px-1 text-xs text-warn">
                  <TriangleAlert size={14} className="mt-0.5 shrink-0" /> <span>{startsItself}</span>
                </p>
              )}
            </>
          )}

          {/* GRAPH VIEW — the primary editing surface (T144 S1): live drafts,
              side-panel node config, "+" slots on the canvas. */}
          {!loading && !error && view === 'graph' && (
            <div className="flex-1 min-h-0">
              <Suspense fallback={<div className="flex items-center gap-2 text-sm text-fg-faint py-8 justify-center"><Loader2 size={14} className="animate-spin" /> Loading graph...</div>}>
                <GraphView nodes={liveNodes} graph={graph} tables={tables} fieldsByTable={fieldsByTable}
                  trace={trace} run={selectedRun} editor={graphEditor} fill />
              </Suspense>
            </div>
          )}

          {!loading && !error && view === 'steps' && (
            <>
              {/* TRIGGER */}
              {!hasTrigger ? (
                <div className="rounded-lg border border-dashed border-line p-4 text-center">
                  <p className="text-sm text-fg-2 mb-2">Start with a trigger</p>
                  {!pickTrigger ? (
                    <button onClick={() => setPickTrigger(true)} disabled={busy}
                      className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg text-accent-fg" style={{ background: ACCENT }}>
                      <Plus size={14} /> Add trigger
                    </button>
                  ) : (
                    <div className="flex flex-col gap-1.5 max-w-sm mx-auto text-left">
                      {TRIGGER_TYPES.map(t => {
                        const I = t.Icon;
                        return (
                          <button key={t.type} onClick={() => addTrigger(t.type)} disabled={busy}
                            className="px-3 py-2 rounded-lg border border-line hover:bg-surface-2 text-left">
                            <span className="flex items-center gap-2 text-sm text-fg-2"><I size={14} style={{ color: ACCENT }} /> {t.label}</span>
                            <span className="block text-2xs text-fg-faint pl-[22px]">{t.desc}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : (
                <TraceCardWrap status={cardStatus(rootId)}>
                  <TriggerCard node={nodeById[rootId]} draft={drafts[rootId]} setDraft={d => setDraft(rootId, d)}
                    tables={tables} fieldsByTable={fieldsByTable} />
                </TraceCardWrap>
              )}

              {/* UNCONDITIONAL ACTIONS (anything before a router) */}
              {hasTrigger && topActions.map((id) => renderActionCard(id, stepIndexById[id]))}

              {/* ROUTER — the "If / branches" block that closes the spine */}
              {hasTrigger && routerId && renderRouterBlock(routerId)}

              {/* add action / condition (only before a router exists — router is terminal) */}
              {hasTrigger && !routerId && (
                <AddActionMenu flags={flags} open={addOpen === 'top'} onOpen={() => setAddOpen('top')}
                  onCancel={() => setAddOpen(null)} busy={busy} includeRouter fullWidth
                  onPick={type => addAction(type, topActions.length ? topActions[topActions.length - 1] : rootId, undefined)}
                  onRouter={() => addRouter()} />
              )}
            </>
          )}
        </div>

        {/* footer */}
        <div className="flex items-center gap-2 px-4 py-3 border-t border-line">
          {msg && (
            <span className="text-xs inline-flex items-center gap-1" style={{ color: msg.kind === 'ok' ? '#15803d' : '#dc2626' }}>
              {msg.kind === 'ok' ? null : <AlertCircle size={12} />}{msg.text}
            </span>
          )}
          <div className="flex-1" />
          <button onClick={save} disabled={busy || loading}
            className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2 disabled:opacity-50">
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save draft
          </button>
          <button onClick={publish} disabled={busy || loading || !hasTrigger}
            className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg text-accent-fg disabled:opacity-50" style={{ background: ACCENT }}>
            <UploadCloud size={14} /> Publish
          </button>
        </div>
      </div>
    </div>
  );
}


