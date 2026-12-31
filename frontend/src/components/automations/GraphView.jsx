// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/GraphView.jsx — T21 S8 canvas, made EDITABLE in T144 S1.
//
// The n8n/Baserow-style picture of a workflow is now the primary editing
// surface, not a read-only mirror:
//   • the canvas renders the LIVE state — AutomationEditor hands it nodes whose
//     service is patched from the drafts (draftToService), so picking a table
//     or renaming a branch shows up immediately, before Save draft;
//   • click a node -> a side panel with the SAME editable cards the Steps list
//     uses (TriggerCard / HttpCard / RowActionCard; for the router: branch
//     labels + conditions + add/remove branch — branch ACTIONS stay on the
//     canvas as lanes, that's what the picture is for);
//   • "+" nodes ON the canvas add steps exactly where they will run: under the
//     spine (action or Condition while no router exists), and under each
//     branch / the Otherwise lane once there is one. Empty lanes render the
//     "+" directly (no dead "No actions" ghost in edit mode).
// All mutations go through AutomationEditor's own handlers (the `editor` prop
// bag) — this file owns NO state machine of its own beyond "which node is
// selected / which + menu is open".
//
// Run overlay unchanged: `trace` colours nodes via TraceCardWrap and lights the
// taken edges in ACCENT; with a run selected the panel appends that run's
// node_histories under the editor. Edge ids stay `${parent}->${child}` — the
// exact runTrace.takenEdges key format.
import { useCallback, useMemo, useState } from 'react';
import { ReactFlow, Background, Controls, Handle, Position, MarkerType,
  BaseEdge, EdgeLabelRenderer, getSmoothStepPath } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { X, Zap, GitBranch, Plus, Trash2 } from 'lucide-react';
import { ACCENT } from '../../constants';
import { nodeAction, controlCls, AddActionMenu, ConditionField } from './StepCards';
import StepCardBody from './StepCardBody';
import TriggerCard, { TRIGGER_TYPES, WEEKDAYS } from './TriggerCard';
import { nodeKind } from './editorSerde';
import { normTraceStatus, traceStatusColor } from './runTrace';
import { TraceCardWrap } from './TraceBits';
import { buildFlow, NODE_W, ROW_H } from './graphLayout';

const trunc = (s, n) => (String(s).length > n ? String(s).slice(0, n - 1) + '…' : String(s));
const fm = (v) => String((v && v.formula) ?? '');

// Icon + title + one-line summary for a node card, straight from (live) service.
function nodeMeta(n, tableName) {
  const kind = nodeKind(n && n.type);
  const svc = (n && n.service) || {};
  if (kind === 'trigger') {
    const t = TRIGGER_TYPES.find(x => x.type === (n && n.type));
    let sub;
    if ((n && n.type) === 'periodic') {
      const hh = String(svc.hour ?? 0).padStart(2, '0');
      const mm = String(svc.minute ?? 0).padStart(2, '0');
      const day = svc.interval === 'WEEK' ? ' on ' + WEEKDAYS[Number(svc.day_of_week) || 0]
        : svc.interval === 'MONTH' ? ' on day ' + (svc.day_of_month ?? 1) : '';
      sub = String(svc.interval || 'DAY').toLowerCase() + day + ' @ ' + hh + ':' + mm;
    } else {
      sub = tableName(svc.table_id);
    }
    return { kind, Icon: (t && t.Icon) || Zap, title: (n && n.label) || (t && t.label) || 'Trigger', sub };
  }
  if (kind === 'router') {
    const cnt = Array.isArray(svc.edges) ? svc.edges.length : 0;
    return {
      kind, Icon: GitBranch,
      title: (n && n.label) || 'Conditional branches',
      sub: cnt + (cnt === 1 ? ' branch' : ' branches') + ' + else',
    };
  }
  const meta = nodeAction(n);
  let sub = '';
  if (kind === 'http') sub = (svc.http_method || 'POST') + ' ' + trunc(fm(svc.url), 30);
  else if (kind === 'email') sub = trunc(fm(svc.to_emails).replace(/^'|'$/g, ''), 30);
  else if (kind === 'csv') sub = svc.input_type === 'content' ? 'from text' : 'from a file';
  else if (kind === 'agg') sub = (svc.aggregation_type || 'sum') + (svc.table_id != null ? ' · ' + tableName(svc.table_id) : '');
  else if (kind === 'iter') {
    const raw = svc.source;
    sub = trunc((raw && typeof raw === 'object') ? String(raw.formula ?? '') : String(raw ?? ''), 30);
  }
  else if (svc.table_id != null) sub = tableName(svc.table_id);
  return { kind, Icon: meta.Icon, title: (n && n.label) || meta.label, sub };
}

const HANDLE_STYLE = {
  opacity: 0, width: 4, height: 4, minWidth: 0, minHeight: 0,
  border: 'none', background: 'transparent', pointerEvents: 'none',
};

function StepNode({ data, selected }) {
  if (data.plus) {
    return (
      <button type="button"
        className="rounded-lg border border-dashed border-line bg-surface px-3 py-2 text-2xs text-fg-muted hover:text-fg-2 hover:border-fg-faint text-center inline-flex items-center justify-center gap-1"
        style={{ width: NODE_W }}>
        <Handle type="target" position={Position.Top} style={HANDLE_STYLE} isConnectable={false} />
        <Plus size={12} /> Add action
      </button>
    );
  }
  if (data.ghost) {
    return (
      <div className="rounded-lg border border-dashed border-line bg-surface px-3 py-2 text-2xs text-fg-faint text-center"
        style={{ width: NODE_W }}>
        <Handle type="target" position={Position.Top} style={HANDLE_STYLE} isConnectable={false} />
        No actions
      </div>
    );
  }
  const I = data.Icon;
  return (
    <TraceCardWrap status={data.status}>
      <div title={data.sub ? data.title + ' — ' + data.sub : data.title}
        className={'rounded-lg bg-surface px-3 py-2 border cursor-pointer ' + (selected ? 'border-fg-faint shadow-sm' : 'border-line')}
        style={{ width: NODE_W }}>
        <Handle type="target" position={Position.Top} style={HANDLE_STYLE} isConnectable={false} />
        <div className="flex items-center gap-1.5">
          {I ? <I size={14} style={{ color: ACCENT }} className="shrink-0" /> : null}
          <span className="text-xs font-medium text-fg-2 truncate">{data.title}</span>
        </div>
        {data.sub ? <div className="text-2xs text-fg-faint truncate mt-0.5 pl-[19px]">{data.sub}</div> : null}
        <Handle type="source" position={Position.Bottom} style={HANDLE_STYLE} isConnectable={false} />
      </div>
    </TraceCardWrap>
  );
}
const nodeTypes = { step: StepNode };

// T144b — an edge that carries a Baserow-style "+" at its midpoint: insert a
// step BETWEEN the two nodes it connects. data.insert = {refId, output} — the
// exact reference-node semantics addAction speaks (the engine relinks the
// child onto the new node). Branch-label edges show the label next to the +.
function PlusEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
  style, markerEnd, label, data }) {
  const [path, labelX, labelY] = getSmoothStepPath({
    sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition,
  });
  const insert = data && data.insert;
  return (
    <>
      <BaseEdge id={id} path={path} style={style} markerEnd={markerEnd} />
      {(label || insert) && (
        <EdgeLabelRenderer>
          <div className="nodrag nopan flex items-center gap-1"
            style={{ position: 'absolute', pointerEvents: 'all',
              transform: `translate(-50%,-50%) translate(${labelX}px,${labelY}px)` }}>
            {label ? (
              <span className="text-2xs text-fg-muted bg-surface border border-line rounded-full px-1.5 py-px">{label}</span>
            ) : null}
            {insert ? (
              <button type="button" title="Insert a step here"
                onClick={(ev) => { ev.stopPropagation(); data.onInsert(insert); }}
                className="w-5 h-5 rounded-full bg-surface border border-line text-fg-muted hover:text-fg-2 hover:border-fg-faint shadow-sm flex items-center justify-center">
                <Plus size={12} />
              </button>
            ) : null}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
const edgeTypes = { plus: PlusEdge };

// --- side panel -------------------------------------------------------------
// The node's EDITOR (same cards as the Steps list) + this run's outcome when a
// run is selected. Router config = labels / conditions / add-remove branch;
// its branch actions are the lanes on the canvas.
function NodePanel({ node, meta, editor, run, tables, fieldsByTable, tableName, onClose }) {
  const { drafts, setDraft, busy, removeNode, varsFor, producerSources, renameNode,
    routerId, routerOf, routerHasActions,
    iterLanes,
    setBranch, addBranch, removeBranch, setRouter } = editor;
  const draft = drafts[node.id];
  const kind = meta.kind;
  // T144 S8 — rename a step: type freely, commit on blur / Enter (a PATCH per
  // keystroke would reload the workflow under the caret).
  const [nameDraft, setNameDraft] = useState(null);   // null = not editing
  const commitName = () => {
    if (nameDraft == null) return;
    const v = nameDraft.trim();
    setNameDraft(null);
    if (v !== String(node.label || '')) renameNode(node.id, v);
  };
  // T144 S5 — this step's catalogue: every producer upstream of it.
  const formulaVars = varsFor(String(node.id) === String(routerId) ? routerId : node.id);
  const iterKids = kind === 'iter' ? ((iterLanes || {})[String(node.id)] || []) : [];
  const hist = (run && Array.isArray(run.node_histories) ? run.node_histories : [])
    .filter(h => h && String(h.node) === String(node.id));
  const I = meta.Icon;
  const isRouter = kind === 'router';
  const canDelete = kind !== 'trigger' && !(isRouter && routerHasActions) && !(kind === 'iter' && iterKids.length > 0);
  return (
    <div className="absolute inset-y-0 right-0 w-[360px] bg-surface border-l border-line shadow-modal z-10 overflow-y-auto">
      <div className="flex items-center gap-2 px-3 py-2.5 border-b border-line sticky top-0 bg-surface z-10">
        {I ? <I size={14} style={{ color: ACCENT }} className="shrink-0" /> : null}
        <input className="text-sm text-fg-2 font-medium flex-1 min-w-0 bg-transparent outline-none rounded-lg px-1 -mx-1 focus:bg-surface-2"
          value={nameDraft != null ? nameDraft : (node.label || meta.title)}
          placeholder={meta.title} title="Rename this step"
          onFocus={() => setNameDraft(String(node.label || ''))}
          onChange={e => setNameDraft(e.target.value)}
          onBlur={commitName}
          onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setNameDraft(null); }} />
        {kind !== 'trigger' && (
          <button onClick={() => { onClose(); removeNode(node.id); }} disabled={busy || !canDelete}
            title={canDelete ? 'Delete step' : (kind === 'iter' ? 'Remove the steps inside the loop first' : 'Clear the actions in its branches first')}
            className="text-fg-faint hover:text-danger disabled:opacity-30"><Trash2 size={14} /></button>
        )}
        <button onClick={onClose} className="text-fg-faint hover:text-fg-2"><X size={14} /></button>
      </div>

      <div className="px-3 py-3">
        {kind === 'trigger' ? (
          <TriggerCard node={node} draft={draft} setDraft={d => setDraft(node.id, d)} tables={tables} fieldsByTable={fieldsByTable} />
        ) : isRouter && routerOf[String(node.id)] ? (
          <div className="space-y-3">
            {routerOf[String(node.id)].edges.map((e, i) => {
              const chain = routerOf[String(node.id)].branchChains[e.uid] || [];
              return (
                <div key={e.uid || i} className="rounded-lg border border-line px-2.5 py-2 space-y-2 bg-surface">
                  <div className="flex items-center gap-2">
                    <span className="text-2xs uppercase tracking-wide text-fg-faint shrink-0">If</span>
                    <input className={controlCls + ' flex-1'} value={e.label || ''} placeholder="Branch name (optional)"
                      onChange={ev => setBranch(node.id, i, { label: ev.target.value })} />
                    <button type="button" disabled={busy || chain.length > 0}
                      title={chain.length > 0 ? 'Remove this branch’s actions first' : 'Remove branch'}
                      onClick={() => removeBranch(node.id, i)}
                      className="text-fg-faint hover:text-danger disabled:opacity-30 shrink-0"><Trash2 size={14} /></button>
                  </div>
                  <ConditionField value={e.formula} onChange={f => setBranch(node.id, i, { formula: f })}
                    vars={formulaVars} sources={producerSources(node.id)} />
                  <p className="text-2xs text-fg-faint">{chain.length} action{chain.length === 1 ? '' : 's'} on the canvas.</p>
                </div>
              );
            })}
            <button type="button" onClick={() => addBranch(node.id)} disabled={busy}
              className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 border border-dashed border-line rounded-lg px-3 py-1.5 w-full justify-center">
              <Plus size={12} /> Add branch
            </button>
            <div>
              <span className="text-2xs uppercase tracking-wide text-fg-faint">Otherwise</span>
              <input className={controlCls + ' mt-1'} value={routerOf[String(node.id)].draft?.defaultLabel || ''}
                placeholder="Default branch name (optional)"
                onChange={ev => setRouter(node.id, { defaultLabel: ev.target.value })} />
              <p className="text-2xs text-fg-faint mt-1">{routerOf[String(node.id)].elseChain.length} action{routerOf[String(node.id)].elseChain.length === 1 ? '' : 's'} on the canvas. Branches don’t rejoin — always-run actions go above the condition.</p>
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            <StepCardBody node={node} draft={draft} set={d => setDraft(node.id, d)} tables={tables} aiModels={editor.aiModels}
              fieldsByTable={fieldsByTable} vars={formulaVars} workflowId={editor.workflowId}
              listSources={editor.listSourcesFor(node.id)} fileSources={editor.fileSourcesFor(node.id)}
              busy={busy} onRetry={editor.saveRetry} />
            {kind === 'iter' && (
              <p className="text-2xs text-fg-faint">{iterKids.length} step{iterKids.length === 1 ? '' : 's'} inside the loop — on the canvas.</p>
            )}
          </div>
        )}
      </div>

      {run ? (
        <div className="px-3 py-3 border-t border-line space-y-2">
          <div className="text-2xs uppercase tracking-wide text-fg-faint">This run</div>
          {hist.length === 0 ? (
            <p className="text-2xs text-fg-faint">This step did not execute in the selected run.</p>
          ) : hist.map(h => {
            const st = normTraceStatus(h.status);
            return (
              <div key={h.id} className="space-y-1">
                <div className="flex items-center gap-1.5 text-2xs text-fg-2">
                  <span className="inline-block w-2 h-2 rounded-full shrink-0" style={{ background: traceStatusColor(st) }} />
                  <span className="capitalize">{st}</span>
                  {h.message ? <span className="text-fg-faint truncate">— {h.message}</span> : null}
                </div>
                {h.result ? (
                  <pre className="text-2xs bg-surface-2 border border-line rounded-lg p-1.5 overflow-auto max-h-44 whitespace-pre-wrap break-all">{trunc(h.result, 2000)}</pre>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

export default function GraphView({ nodes, graph, tables, fieldsByTable, trace, run, editor, fill }) {
  const [selId, setSelId] = useState(null);
  // 'top' | 'b:<uid>' | 'else' (append to a lane / the spine)
  // | {refId, output}          (insert between two nodes — a + on an edge)
  const [menuFor, setMenuFor] = useState(null);
  const editable = !!editor;
  const tableName = useCallback((id) => {
    const t = (tables || []).find(x => x.id === Number(id));
    return t ? t.name : (id != null ? '#' + id : '');
  }, [tables]);
  const byId = useMemo(() => Object.fromEntries((nodes || []).map(n => [String(n.id), n])), [nodes]);

  const { rfNodes, rfEdges } = useMemo(() => {
    const base = buildFlow(nodes, graph);
    const pos = Object.fromEntries(base.rfNodes.map(n => [n.id, { ...n.position, next: n.after ?? n.position.y + ROW_H }]));
    const rfN = [];
    const rfE = [];
    for (const n of base.rfNodes) {
      if (n.ghost) {
        if (editable) {
          // empty lane in edit mode -> the "+" IS the slot (Baserow-style stub).
          // T144 S7: 'ghost-iter-<id>' = an empty loop body.
          // T1056 S2: an else ghost is 'ghost-else-<routerId>' — the router id
          // is part of it because a workflow can hold several routers, and
          // "the else lane" is no longer a unique thing to point at.
          const target = n.iterGhost
            ? 'it:' + n.id.slice('ghost-iter-'.length)
            : (n.elseGhost ? 'else:' + n.id.slice('ghost-else-'.length)
                           : 'b:' + n.id.slice('ghost-'.length));
          rfN.push({ id: n.id, position: n.position, type: 'step', selectable: false,
            data: { plus: true, target } });
        } else {
          rfN.push({ id: n.id, position: n.position, type: 'step', selectable: false, data: { ghost: true } });
        }
        continue;
      }
      const meta = nodeMeta(byId[n.id], tableName);
      rfN.push({
        id: n.id, position: n.position, type: 'step',
        data: { ...meta, status: trace ? trace.byNode[n.id] : undefined },
      });
    }
    // Which lane does a router-source edge open? branchChains[uid][0] is that
    // lane's first node — match it against the edge target to recover the uid.
    const laneUidByFirstNode = {};
    if (editable && editor.routerId != null) {
      for (const e of editor.routerEdges) {
        const chain = editor.branchChains[e.uid] || [];
        if (chain.length) laneUidByFirstNode[String(chain[0])] = String(e.uid);
      }
    }
    for (const e of base.rfEdges) {
      const taken = !!(trace && trace.takenEdges && trace.takenEdges.has(e.id));
      // + between two REAL nodes only (ghosts already render as the + slot).
      // A 'for each' edge (iterator -> its first loop step) inserts AT THE TOP
      // of the loop: reference the ITERATOR with position 'child'.
      let insert = null;
      if (editable && byId[e.source] && byId[e.target]) {
        if (e.isIter) {
          insert = { refId: e.source, position: 'child' };
        } else {
          const srcIsRouter = editor.routerId != null && String(e.source) === String(editor.routerId);
          insert = { refId: e.source, output: srcIsRouter ? laneUidByFirstNode[e.target] : undefined };
        }
      }
      rfE.push({
        id: e.id, source: e.source, target: e.target, type: 'plus',
        label: e.label || undefined, animated: taken,
        data: insert ? { insert, onInsert: (t) => { setSelId(null); setMenuFor(t); } } : undefined,
        style: {
          ...((e.isElse || e.isIter) ? { strokeDasharray: '5 4' } : null),
          ...(taken ? { stroke: ACCENT, strokeWidth: 2.5 } : (trace ? { opacity: 0.35 } : null)),
        },
        markerEnd: { type: MarkerType.ArrowClosed, ...(taken ? { color: ACCENT } : {}) },
      });
    }

    // T144 — "+" slots under the growing ends: the spine (while no router
    // exists) and the last node of every non-empty lane. Empty lanes were
    // handled above (their ghost became the +).
    if (editable) {
      const ed = editor;
      const plus = (id, afterId, target) => {
        const p = pos[String(afterId)];
        if (!p) return;
        rfN.push({ id, position: { x: p.x, y: p.next - ROW_H * 0.28 }, type: 'step', selectable: false,
          data: { plus: true, target } });
        rfE.push({ id: String(afterId) + '->' + id, source: String(afterId), target: id,
          type: 'smoothstep', style: { strokeDasharray: '3 4', opacity: 0.6 } });
      };
      if (ed.rootId != null && byId[String(ed.rootId)]) {
        if (!ed.routerId) {
          const last = ed.topActions.length ? ed.topActions[ed.topActions.length - 1] : ed.rootId;
          plus('plus-top', last, 'top');
        }
        // T1056 S2 — every router's non-empty lanes get their +, wherever the
        // router sits. Empty lanes already render their ghost AS the +, so they
        // are not repeated here.
        for (const info of Object.values(ed.routerOf || {})) {
          for (const e of info.edges) {
            const chain = info.branchChains[e.uid] || [];
            if (chain.length) plus('plus-b-' + e.uid, chain[chain.length - 1], 'b:' + e.uid);
          }
          if (info.elseChain.length) {
            plus('plus-else-' + info.id, info.elseChain[info.elseChain.length - 1], 'else:' + info.id);
          }
        }
        // T144 S7 — a + under the last step of every non-empty loop (empty
        // loops render their ghost AS the +, handled above). T1056 S2 — a lane
        // that ends in a router gets its + inside the router's branches, not
        // after it: a router closes its container, nothing chains past it.
        for (const [iterId, kids] of Object.entries(ed.iterLanes || {})) {
          const laneRouter = ed.laneRouterId ? ed.laneRouterId(iterId) : null;
          if (laneRouter) {
            const info = (ed.routerOf || {})[String(laneRouter)];
            for (const e of (info?.edges || [])) {
              const chain = info.branchChains[e.uid] || [];
              if (chain.length) plus('plus-b-' + e.uid, chain[chain.length - 1], 'b:' + e.uid);
            }
            continue;
          }
          if (kids.length) plus('plus-it-' + iterId, kids[kids.length - 1], 'it:' + iterId);
        }
      }
    }
    return { rfNodes: rfN, rfEdges: rfE };
  }, [nodes, graph, byId, tableName, trace, editable, editor]);

  const selNode = selId != null ? byId[selId] : null;

  function onNodeClick(_e, n) {
    const d = n.data || {};
    if (d.plus) { setSelId(null); setMenuFor(d.target); return; }
    if (byId[n.id]) { setMenuFor(null); setSelId(n.id); }
  }

  function pickAction(type) {
    const ed = editor;
    const t = menuFor;
    setMenuFor(null);
    if (t && typeof t === 'object') {               // insert between two nodes (edge +)
      ed.addAction(type, t.refId, t.output, t.position);
    } else if (t === 'top') {
      ed.addAction(type, ed.topActions.length ? ed.topActions[ed.topActions.length - 1] : ed.rootId, undefined);
    } else if (String(t || '').startsWith('else:')) {
      ed.addElseAction(Number(t.slice(5)), type);   // T1056 S2 — that router's else lane
    } else if (String(t || '').startsWith('it:')) {
      ed.addIterAction(t.slice(3), type);           // T144 S7 — into the loop
    } else if (String(t || '').startsWith('b:')) {
      const uid = t.slice(2);
      // T1056 S2 — the uid identifies the branch; find WHICH router owns it.
      for (const info of Object.values(ed.routerOf || {})) {
        const i = info.edges.findIndex(e => String(e.uid) === uid);
        if (i >= 0) { ed.addBranchAction(info.id, i, type); break; }
      }
    }
  }

  // No trigger yet: the canvas has nothing to anchor — offer the trigger picker
  // right here so the graph is a complete editor, not a view you must leave.
  if (!rfNodes.length) {
    if (!editable) {
      return (
        <div className="rounded-lg border border-dashed border-line p-8 text-center text-sm text-fg-faint">
          Nothing to draw yet — add a trigger in the Steps view.
        </div>
      );
    }
    return (
      <div className="rounded-lg border border-dashed border-line p-8 text-center">
        <p className="text-sm text-fg-2 mb-3">Start with a trigger</p>
        <div className="flex flex-col gap-1.5 max-w-sm mx-auto text-left">
          {TRIGGER_TYPES.map(t => {
            const I = t.Icon;
            return (
              <button key={t.type} onClick={() => editor.addTrigger(t.type)} disabled={editor.busy}
                className="px-3 py-2 rounded-lg border border-line hover:bg-surface-2 text-left">
                <span className="flex items-center gap-2 text-sm text-fg-2"><I size={14} style={{ color: ACCENT }} /> {t.label}</span>
                <span className="block text-2xs text-fg-faint pl-[22px]">{t.desc}</span>
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div className="edablo-flow relative rounded-lg border border-line overflow-hidden bg-surface"
      style={fill ? { height: '100%', minHeight: 420 } : { height: '62vh', minHeight: 420 }}>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.2, maxZoom: 1 }}
        minZoom={0.25}
        maxZoom={1.6}
        nodesDraggable={false}
        nodesConnectable={false}
        edgesFocusable={false}
        deleteKeyCode={null}
        zoomOnDoubleClick={false}
        onNodeClick={onNodeClick}
        onPaneClick={() => { setSelId(null); setMenuFor(null); }}
      >
        <Background gap={18} size={1} /> {/* edablo-lint-allow-icon-size (React Flow Background prop, not an icon) */}
        <Controls showInteractive={false} />
      </ReactFlow>

      {editable && menuFor != null && (
        <div className="absolute inset-0 z-20 flex items-center justify-center" style={{ background: 'rgba(0,0,0,0.15)' }}
          onClick={() => setMenuFor(null)}>
          <div className="bg-surface rounded-lg shadow-menu border border-line w-64 p-1" onClick={e => e.stopPropagation()}>
            <AddActionMenu open onCancel={() => setMenuFor(null)} busy={editor.busy}
              includeRouter={
                menuFor === 'top' ? !editor.routerId
                  : String(menuFor || '').startsWith('it:')
                    ? !editor.laneRouterId(String(menuFor).slice(3))
                    : false}
              onPick={pickAction}
              onRouter={() => {
                const t = menuFor;
                setMenuFor(null);
                // T1056 S2 — a router belongs to a container: the spine, or the
                // loop body whose + was clicked.
                editor.addRouter(String(t || '').startsWith('it:') ? String(t).slice(3) : undefined);
              }} />
          </div>
        </div>
      )}

      {selNode ? (
        editable ? (
          <NodePanel node={selNode} meta={nodeMeta(selNode, tableName)} editor={editor} run={run || null}
            tables={tables} fieldsByTable={fieldsByTable || {}} tableName={tableName}
            onClose={() => setSelId(null)} />
        ) : null
      ) : null}
    </div>
  );
}
