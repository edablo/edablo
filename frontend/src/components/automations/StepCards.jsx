// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/StepCards.jsx
// T81 S4: the action-step editors relocated 1:1 from AutomationEditor.jsx --
// the shared field/label classes, the action-type metadata (actionLabel), the
// formula input + trigger-variable menu, the branch ConditionField, the
// AddActionMenu picker and the HTTP / row-mutation cards. All cards are pure
// props-driven components; state stays in the editor.
import { useEffect, useRef, useState } from 'react';
import {
  Zap, Plus, Trash2, Webhook, Pencil, GitBranch, Repeat, Mail, Sparkles,
  MessageSquare, Search, List, Sigma, Info, ChevronDown, CopyPlus, PencilLine, FileSpreadsheet, CirclePlay,
} from 'lucide-react';
import { ACCENT } from '../../constants';
import FilterControl from '../FilterControl';
import AutomationFormulaEditor from './AutomationFormulaEditor';
import { DENSITY } from '../fieldDensity';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import { compileTree, linkValueVariables, parseTree, parseTreeAny, numericFields, fieldNumId as dslFieldNumId } from './conditionTree';
import { EMAIL_URL_MARK, MAX_LIST_LIMIT } from './editorSerde';
import { mailValues } from './mailParts';

const HTTP_METHODS = ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'];
const BODY_TYPES = [
  { v: 'none', l: 'None' }, { v: 'json', l: 'JSON' }, { v: 'raw', l: 'Raw' }, { v: 'form', l: 'Form' },
];

// Field types Baserow computes/owns — never writable as a row-action target.
// We classify off the schema labels the panel emits (base_uidt keeps the family
// even when uidt is narrowed to a result type, e.g. a numeric rollup).
const RO_BASE = new Set(['Formula', 'Rollup', 'Lookup', 'Count']);
const RO_UIDT = new Set(['AutoNumber', 'UUID', 'CreatedBy', 'LastModifiedBy', 'CreatedTime', 'LastModifiedTime', 'Button']);
function isWritableField(f) {
  const b = String(f?.base_uidt || f?.uidt || '');
  if (RO_BASE.has(b) || b.startsWith('Formula')) return false;
  if (RO_UIDT.has(String(f?.uidt || ''))) return false;
  return true;
}
const fieldNumId = dslFieldNumId;   // one source of truth (conditionDsl)

// T2385: "Send email (edablo)" is an http_request underneath (T1746), so the type alone
// gave it the HTTP icon. The node's own URL says which one it is.
function nodeAction(n) {
  const u = n && n.service && n.service.url;
  const url = (u && typeof u === 'object') ? String(u.formula ?? '') : String(u ?? '');
  if (n && n.type === 'http_request' && url.includes(EMAIL_URL_MARK)) return { Icon: Mail, label: 'Send email (edablo)' };
  return actionLabel(n && n.type);
}

function actionLabel(type) {
  const t = String(type || '');
  // T1057 -- before the single-row tests: 'update_rows' contains 'update_row'.
  if (t.includes('update_rows')) return { Icon: PencilLine, label: 'Update many rows' };
  if (t.includes('create_rows')) return { Icon: CopyPlus, label: 'Create many rows' };
  if (t === 'csv_file_reader') return { Icon: FileSpreadsheet, label: 'Read a CSV file' };
  if (t === 'start_workflow') return { Icon: CirclePlay, label: 'Start automation' };
  if (t.includes('update_row')) return { Icon: Pencil, label: 'Update row' };
  if (t.includes('create_row')) return { Icon: Plus, label: 'Create row' };
  if (t.includes('delete_row')) return { Icon: Trash2, label: 'Delete row' };
  if (t.includes('get_row')) return { Icon: Search, label: 'Get row' };
  if (t.includes('list_rows')) return { Icon: List, label: 'List rows' };
  if (t.includes('aggregate')) return { Icon: Sigma, label: 'Aggregate rows' };
  if (t === 'http_request') return { Icon: Webhook, label: 'HTTP request' };
  if (t.includes('smtp') || t.includes('email')) return { Icon: Mail, label: 'Send email' };
  if (t === 'router') return { Icon: GitBranch, label: 'Router' };
  if (t === 'iterator') return { Icon: Repeat, label: 'Loop' };
  if (t.includes('ai')) return { Icon: Sparkles, label: 'AI agent' };
  if (t.includes('slack')) return { Icon: MessageSquare, label: 'Slack message' };
  return { Icon: Zap, label: t.replace(/_/g, ' ') };
}

// small UI atoms
// T968 S3: metrics from the DENSITY map (form: 36px, text-sm, px-3);
// bg-canvas is this card's own intent (field recessed against the card)
// and stays local. controlCls is for one-line controls; textareaCls keeps
// a padding-based height because a fixed h-9 would break multi-line rows.
const _d = DENSITY.form;
const controlCls  = `w-full ${_d.box} ${_d.text} ${_d.px} bg-canvas border border-line rounded-lg text-fg-2 outline-none focus:border-accent`;
const textareaCls = `w-full ${_d.text} ${_d.px} py-1.5 bg-canvas border border-line rounded-lg text-fg-2 outline-none focus:border-accent`;
const labelCls = 'text-2xs uppercase tracking-wide text-fg-faint mb-1 block';

// A value that Baserow stores as a RuntimeFormula ({text, advanced} on our side,
// see ./formula). T141: the two states are now an explicit Text | Formula toggle
// instead of an after-the-fact "advanced formula" warning — Text is a literal,
// Formula opens the real editor (highlighting, variable + function autocomplete,
// catalogue, Ask AI). `vars` = {variables, tableId, nodeId}; without it (no row
// trigger yet) only the Text side is offered.
function FormulaInput({ field, onChange, placeholder, textarea, vars }) {
  const Tag = textarea ? 'textarea' : 'input';
  const advanced = !!field?.advanced;
  const canFormula = !!(vars && Array.isArray(vars.variables) && vars.variables.length);

  const setMode = (adv) => onChange({ text: adv === advanced ? (field?.text || '') : '', advanced: adv });

  return (
    <div>
      {canFormula && (
        <div className="flex items-center gap-1.5 mb-1.5">
          {[{ v: false, l: 'Text' }, { v: true, l: 'Formula' }].map(m => (
            <button key={m.l} type="button" onClick={() => setMode(m.v)}
              className={'text-xs px-2 py-0.5 rounded-lg border ' +
                (advanced === m.v ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>
              {m.l}
            </button>
          ))}
        </div>
      )}
      {advanced && canFormula ? (
        <AutomationFormulaEditor value={field?.text || ''}
          onChange={text => onChange({ text, advanced: true })}
          variables={vars.variables} tableId={vars.tableId} triggerNodeId={vars.nodeId}
          minHeight={textarea ? 72 : 48}
          placeholder={"concat('Order ', " + (vars.variables[0]?.expr || '') + ')'} />
      ) : (
        <>
          <Tag className={textarea ? textareaCls + ' font-mono text-xs min-h-[64px]' : controlCls}
            value={field?.text || ''} placeholder={placeholder}
            onChange={e => onChange({ text: e.target.value, advanced: advanced && !canFormula })} />
          {advanced && !canFormula && (
            <div className="flex items-center gap-1 mt-1 text-2xs" style={{ color: '#b45309' }}>
              <Info size={12} /> Advanced formula — kept verbatim
              <button type="button" className="ml-auto underline hover:no-underline"
                onClick={() => onChange({ text: '', advanced: false })}>plain text</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

// A branch's condition. Baserow runs it as a raw formula ({mode:'simple',version,
// formula}; empty = the branch always matches) — T142 puts THE SAME FILTER BUILDER
// the tables use in front of it (components/FilterControl: groups, AND/OR,
// drag&drop, "describe a filter in your own words" AI). The tree is compiled to
// the formula on every edit and parsed back on load (./conditionTree), so there
// is no sidecar and Baserow's formula stays the single source of truth.
//
// Beyond a table filter, a condition's value can also be a VARIABLE (a field of
// the trigger row) instead of a constant — that is the `variables` prop.
//
// Three states:
//   no row trigger      -> raw textarea (nothing to reference yet)
//   trigger, no fields  -> formula editor + Ask AI (Row ID is the only variable)
//   trigger with fields -> the filter builder, with Formula as an escape hatch.
// A formula we did NOT emit (hand-written, AI-written, referencing another node)
// does not parse -> the row stays in Formula mode and is never rewritten.
// T142 / T1055 / T1056 — a router branch condition.
// Two modes over ONE stored value (Baserow keeps the formula, nothing else):
// Builder (the tables' FilterControl) and raw Formula. The mode is not stored
// either — parseTreeAny() recognises a formula we emitted and re-opens it in
// the builder; anything hand-written stays in Formula mode untouched.
// T1056: a condition may read ANY upstream producer, not just the trigger —
// the trigger row, a Get/Create/Update-row step, or the CURRENT ITEM of a loop
// (which the engine addresses by field TITLE, not by id). `sources` is that
// candidate list, in upstream order.
function ConditionField({ value, onChange, vars, sources }) {
  const [forceAdvanced, setForceAdvanced] = useState(false);
  const [pickedKey, setPickedKey] = useState(null);
  const triggerNodeId = vars?.nodeId ?? null;
  const variables = vars?.variables || [];
  const canFormula = triggerNodeId != null && variables.length > 0;
  const list = Array.isArray(sources) ? sources.filter(Boolean) : [];

  // Which producer is this formula written against? Nothing persists it, so it
  // is recognised. An explicit pick wins over the guess.
  const found = list.length ? parseTreeAny(value, list) : null;
  const active = list.find(s => s.key === pickedKey) || found?.source || list[0] || null;
  const canBuild = !!active;

  const derivedTree = !active ? null
    : (found && found.source === active) ? found.tree
      : parseTree(value, active);

  // T1055 — the rows the builder shows are LOCAL state, not a re-parse of the
  // compiled formula. They used to be derived on every render, so any
  // intermediate state that compiles to nothing disappeared in the frame it was
  // created in: "Add condition" makes a row with no field yet, compileTree drops
  // it, the formula comes back '', parseTree('') has no rows — the click looked
  // like it did nothing at all, and the Builder could never be started.
  // localTree is authoritative while the user is editing; it resyncs from
  // `value` only when the change came from OUTSIDE this component (the Formula
  // tab, a different branch, a reload), recognised by comparing against the last
  // formula we emitted ourselves.
  const [localTree, setLocalTree] = useState(null);
  const lastEmitted = useRef(null);
  const valueStr = String(value ?? '');
  useEffect(() => {
    if (lastEmitted.current !== null && valueStr === lastEmitted.current) return;
    lastEmitted.current = null;
    setLocalTree(null);
  }, [valueStr, active?.key]);

  const tree = localTree !== null ? localTree : derivedTree;
  // Ask AI describes ONE row to the model: the step this condition reads, or the trigger
  // (a loop item is read by title, which that prompt does not know).
  const aiStep = active?.kind === 'node' ? active : null;
  const simple = !forceAdvanced && tree != null;

  // uidt per field id — the compiler needs it to decide whether `is` compares as
  // text or as a number.
  const uidtById = {};
  for (const f of (active?.fields || [])) uidtById[String(f.id)] = String(f.base_uidt || f.uidt || '');

  const [unsupported, setUnsupported] = useState([]);
  // T1055 — which rows compile to a NUMBER comparison. add(x, 0) raises on a
  // blank / non-numeric cell and a raised formula aborts the whole run, so the
  // builder says it out loud; there is no formula-level guard to add (if() is
  // eager, measured).
  const numeric = simple ? numericFields(tree, uidtById) : [];
  const emit = (next) => {
    // Show the row first, compile second. The compiled formula is a side effect
    // travelling upwards; it must never come back down and overwrite the rows
    // in the same cycle (T1055).
    setLocalTree(next);
    const r = compileTree(next, active, uidtById);
    setUnsupported(r.unsupported);
    lastEmitted.current = r.formula;
    onChange(r.formula);
  };
  // Switching producer CLEARS the condition: the fields belong to another
  // table, so carrying the tree over would build conditions on ids that do not
  // exist there. Explicit control, explicit consequence — said in the title.
  const pickSource = (key) => {
    if (key === active?.key) return;
    setPickedKey(key);
    setForceAdvanced(false);
    // The rows go too — they name fields of the other table (T1055).
    setLocalTree(null);
    lastEmitted.current = null;
    if (valueStr.trim()) onChange('');
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <span className="text-2xs uppercase tracking-wide text-fg-faint">Condition</span>
        {canBuild && (
          <div className="flex items-center gap-1.5">
            <button type="button" onClick={() => setForceAdvanced(false)} disabled={tree == null}
              title={tree == null ? 'This formula was written by hand — clear it to use the builder' : 'Build the condition'}
              className={'text-2xs px-1.5 py-0.5 rounded-lg border disabled:opacity-40 ' +
                (simple ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>Builder</button>
            <button type="button" onClick={() => setForceAdvanced(true)}
              className={'text-2xs px-1.5 py-0.5 rounded-lg border ' +
                (!simple ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>Formula</button>
          </div>
        )}
      </div>

      {simple && list.length > 1 && (
        <div className="flex items-center gap-1.5 mb-1">
          <span className="text-2xs text-fg-faint shrink-0">Reads</span>
          <select className={controlCls + ' flex-1'} value={active?.key || ''}
            title="Which step's row this condition reads. Switching clears the condition — the fields belong to another table."
            onChange={(e) => pickSource(e.target.value)}>
            {list.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        </div>
      )}

      {simple ? (
        <>
          <FilterControl tableId={active?.tableId} value={tree} onChange={emit}
            variables={variables} formulaSafe showToolbar={false} />
          {unsupported.length > 0 && (
            <div className="flex items-center gap-1 mt-1 text-2xs" style={{ color: '#b45309' }}>
              <Info size={12} /> Not usable in an automation condition: {unsupported.join(', ')} — that condition is skipped.
            </div>
          )}
          {numeric.length > 0 && (
            <div className="flex items-center gap-1 mt-1 text-2xs" style={{ color: '#b45309' }}>
              <Info size={12} /> A number comparison errors the whole run on a row where that field is blank — keep it filled.
            </div>
          )}
        </>
      ) : canFormula ? (
        <AutomationFormulaEditor value={String(value ?? '')} onChange={onChange}
          variables={variables} tableId={aiStep?.tableId ?? vars?.tableId} triggerNodeId={aiStep?.id ?? triggerNodeId}
          rowIsList={aiStep ? !!aiStep.list : true} target="condition"
          minHeight={52} placeholder={"equal(concat(" + (variables[1]?.expr || variables[0]?.expr || '') + ", ''), 'Done')"} />
      ) : (
        <textarea className={textareaCls + ' font-mono text-xs min-h-[52px]'}
          value={String(value ?? '')} placeholder="e.g. get('previous_node.…field_123') = 'Done'"
          onChange={(e) => onChange(e.target.value)} />
      )}

      <p className="text-2xs text-fg-faint mt-1">
        Empty = always matches. {list.length > 1 ? 'Reads the step picked above.' : 'Reads the row that fired the trigger.'}
        {canFormula && !canBuild && ' Pick the trigger\u2019s table to build a condition from its fields.'}
      </p>
    </div>
  );
}

// The action-type picker, reused at the top level and inside each router branch.
// `includeRouter` adds the "add a condition" entry (only offered before a router
// exists, since a router is terminal in this MVP).
// T144 S4 — parity with Baserow's own "+" menu (minus Slack / AI prompt, by
// the maintainer's call). Two-line entries: title + what it does, same as Baserow.
const ACTION_CATALOG = [
  { type: 'local_baserow_create_row', label: 'Create a row', desc: 'Creates a new row in a table.', Icon: Plus },
  { type: 'local_baserow_update_row', label: 'Update a row', desc: 'Updates an existing row in a table.', Icon: Pencil },
  { type: 'local_baserow_delete_row', label: 'Delete a row', desc: 'Deletes a row from a table.', Icon: Trash2 },
  { type: 'local_baserow_create_rows', label: 'Create many rows', desc: 'Creates a list of rows in one step.', Icon: CopyPlus },
  { type: 'local_baserow_update_rows', label: 'Update many rows', desc: 'Updates a list of rows in one step.', Icon: PencilLine },
  { type: 'local_baserow_get_row', label: 'Get single row', desc: 'Reads a single row from a table.', Icon: Search },
  { type: 'local_baserow_list_rows', label: 'List multiple rows', desc: 'Reads multiple rows from a table.', Icon: List },
  { type: 'local_baserow_aggregate_rows', label: 'Summarize field', desc: 'Summarizes a field in a table.', Icon: Sigma },
  { type: 'http_request', label: 'Send an HTTP request', desc: 'Sends an HTTP request to a specified endpoint.', Icon: Webhook },
  // T1746 (the maintainer): mail from an automation goes through the EDABLO mail client
  // (mailer.py -> the n8n "EDABLO send email" webhook), which is the same path
  // every invite and reset already uses and which is actually configured.
  { type: 'edablo_email', label: 'Send email (edablo)', desc: 'Sends an email through the edablo mail client.', Icon: Mail },
  // Baserow's own SMTP action stays VISIBLE and DISABLED (T1123): there is no
  // EMAIL_SMTP* anywhere in the backend or the compose mirror, so picking it
  // built a step that failed at run time. Removing it would leave someone
  // hunting for an action they remember; greying it says what happened.
  { type: 'smtp_email', label: 'Send an email (SMTP)', desc: 'SMTP is not configured - use "Send email (edablo)".', Icon: Mail, disabled: true },
  // T1760: greyed when no generative-AI provider is configured (T1123: present
  // and disabled, never absent). `disabledWhen` is a KEY the menu resolves
  // against live flags, not a boolean baked in at module load -- the answer
  // changes the moment a key is pasted into the production .env and Baserow
  // restarts, with no panel deploy.
  { type: 'ai_agent', label: 'AI prompt', desc: 'Execute AI prompts using configured generative AI models.', Icon: Sparkles,
    disabledWhen: 'ai', disabledDesc: 'AI is not configured on this instance yet.' },
  { type: 'csv_file_reader', label: 'Read a CSV file', desc: 'Turns a CSV file into a list of rows.', Icon: FileSpreadsheet },
  { type: 'start_workflow', label: 'Start another automation', desc: 'Starts an automation with a Manual or Periodic trigger.', Icon: CirclePlay },
  { type: 'iterator', label: 'Iterate on items', desc: 'Runs the following steps for each item.', Icon: Repeat },
];

function AddActionMenu({ open, onOpen, onCancel, onPick, onRouter, includeRouter, busy, fullWidth, flags }) {
  if (!open) {
    return (
      <button type="button" onClick={onOpen} disabled={busy}
        className={'inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg-2 border border-dashed border-line rounded-lg px-3 py-2 justify-center' + (fullWidth ? ' w-full' : '')}>
        <Plus size={14} /> Add action
      </button>
    );
  }
  return (
    <div className="rounded-lg border border-line p-1 max-h-[70vh] overflow-y-auto">
      {ACTION_CATALOG.map(a => {
        const I = a.Icon;
        const off = !!a.disabled || (a.disabledWhen === 'ai' && flags?.aiAvailable === false);
        const why = (off && a.disabledWhen === 'ai' && !a.disabled) ? a.disabledDesc : a.desc;
        return (
          <button key={a.type} type="button" onClick={() => { if (!off) onPick(a.type); }}
            disabled={busy || off} title={off ? why : undefined}
            className={'block w-full text-left px-2 py-1.5 rounded-lg ' +
              (off ? 'opacity-50 cursor-not-allowed' : 'hover:bg-surface-2')}>
            <span className="flex items-center gap-2 text-sm text-fg-2"><I size={14} style={{ color: off ? undefined : ACCENT }} /> {a.label}</span>
            <span className="block text-2xs text-fg-faint pl-[22px]">{why}</span>
          </button>
        );
      })}
      {includeRouter && (
        <button type="button" onClick={onRouter} disabled={busy}
          className="block w-full text-left px-2 py-1.5 rounded-lg hover:bg-surface-2 border-t border-line mt-1 pt-2">
          <span className="flex items-center gap-2 text-sm text-fg-2"><GitBranch size={14} style={{ color: ACCENT }} /> Router</span>
          <span className="block text-2xs text-fg-faint pl-[22px]">Routes the workflow to the next branch based on a condition.</span>
        </button>
      )}
      <button type="button" onClick={onCancel} className="text-xs text-fg-faint px-2 py-1.5">Cancel</button>
    </div>
  );
}

function HttpCard({ draft, set, vars }) {
  return (
    <div className="space-y-2.5">
      <div className="flex gap-2">
        <div style={{ width: 110 }}>
          <label className={labelCls}>Method</label>
          <div className="relative">
            <select className={controlCls + ' appearance-none pr-7'} value={draft.method}
              onChange={e => set({ ...draft, method: e.target.value })}>
              {HTTP_METHODS.map(m => <option key={m} value={m}>{m}</option>)}
            </select>
            <ChevronDown size={14} className="absolute right-2 top-2.5 text-fg-faint pointer-events-none" />
          </div>
        </div>
        <div className="flex-1">
          <label className={labelCls}>URL</label>
          <FormulaInput field={draft.url} placeholder="https://n8n.example.com/webhook/…" vars={vars}
            onChange={url => set({ ...draft, url })} />
        </div>
      </div>

      <div>
        <label className={labelCls}>Headers</label>
        <div className="space-y-1.5">
          {(draft.headers || []).map((h, i) => (
            <div key={i} className="flex gap-1.5 items-start">
              <input className={controlCls + ' flex-1'} placeholder="Header" value={h.key}
                onChange={e => { const hs = [...draft.headers]; hs[i] = { ...hs[i], key: e.target.value }; set({ ...draft, headers: hs }); }} />
              <div className="flex-1">
                <FormulaInput field={h.value} placeholder="Value" vars={vars}
                  onChange={value => { const hs = [...draft.headers]; hs[i] = { ...hs[i], value }; set({ ...draft, headers: hs }); }} />
              </div>
              <button className="text-fg-faint hover:text-danger mt-1.5"
                onClick={() => { const hs = draft.headers.filter((_, j) => j !== i); set({ ...draft, headers: hs }); }}>
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          <button className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg-2"
            onClick={() => set({ ...draft, headers: [...(draft.headers || []), { key: '', value: { text: '', advanced: false } }] })}>
            <Plus size={12} /> Add header
          </button>
        </div>
      </div>

      <div>
        <label className={labelCls}>Body</label>
        <div className="flex items-center gap-1.5 mb-1.5">
          {BODY_TYPES.map(b => (
            <button key={b.v} onClick={() => set({ ...draft, bodyType: b.v })}
              className={'text-xs px-2 py-0.5 rounded-lg border ' + (draft.bodyType === b.v ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>
              {b.l}
            </button>
          ))}
        </div>
        {draft.bodyType !== 'none' && (
          <FormulaInput textarea field={draft.body} vars={vars}
            placeholder={draft.bodyType === 'json' ? '{ "status": "done" }' : 'Request body'}
            onChange={body => set({ ...draft, body })} />
        )}
        <p className="text-2xs text-fg-faint mt-1">
          Text is sent literally. Switch a value to Formula to read the trigger row (variables, functions, Ask AI).
        </p>
      </div>
    </div>
  );
}

// Update / Create / Delete row editor. `fields` are the target table's fields
// (null until loaded); `vars` ({variables, tableId, nodeId}) drives the formula
// mode of every value box — reading the trigger row, functions and Ask AI.
function RowActionCard({ draft, set, tables, fields, vars }) {
  const sub = draft.subtype;
  const targetFields = Array.isArray(fields) ? fields : null;
  const writable = (targetFields || []).filter(isWritableField);
  const used = new Set((draft.mappings || []).map(m => Number(m.fieldId)).filter(Boolean));
  const isLinkField = (id) => ['Links', 'LinkToAnotherRecord'].includes(writable.find(f => fieldNumId(f) === Number(id))?.uidt);

  const setMapping = (i, patch) => {
    const ms = [...(draft.mappings || [])];
    ms[i] = { ...ms[i], ...patch };
    set({ ...draft, mappings: ms });
  };

  return (
    <div className="space-y-2.5">
      {/* target table */}
      <div>
        <label className={labelCls}>{sub === 'create' ? 'Create in table' : 'Table'}</label>
        <div>
          <Select density="form" className="w-full" value={draft.tableId ?? ''}
            onChange={v0 => {
              const v = v0 || null;
              const sameTable = String(v) === String(draft.tableId);
              set({ ...draft, tableId: v, mappings: sameTable ? draft.mappings : [] });
            }}
            options={[{ value: '', label: 'Select a table…' },
              ...tables.map(tb => ({ value: String(tb.id), label: tb.name }))]} />
        </div>
      </div>

      {/* row id (update / delete) */}
      {(sub === 'update' || sub === 'delete') && (
        <div>
          <label className={labelCls}>Row ID</label>
          <FormulaInput field={draft.rowId} placeholder="e.g. the trigger row's ID" vars={vars}
            onChange={rowId => set({ ...draft, rowId })} />
        </div>
      )}

      {/* field values (update / create) */}
      {(sub === 'update' || sub === 'create') && (
        <div>
          <label className={labelCls}>Field values</label>
          {!targetFields ? (
            <p className="text-2xs text-fg-faint">Pick a table to choose fields.</p>
          ) : (
            <div className="space-y-2">
              {(draft.mappings || []).map((m, i) => (
                <div key={i} className="rounded-lg border border-line p-2 space-y-1.5">
                  <div className="flex items-center gap-1.5">
                    <div className="relative flex-1">
                      <Select density="form" className="w-full" value={m.fieldId || ''}
                        onChange={v => setMapping(i, { fieldId: v ? Number(v) : null })}
                        options={[{ value: '', label: 'Select a field…' },
                          ...writable
                            .filter(f => { const id = fieldNumId(f); return id === Number(m.fieldId) || !used.has(id); })
                            .map(f => ({ value: fieldNumId(f), label: f.title }))]} />
                    </div>
                    <button type="button" className="text-fg-faint hover:text-danger"
                      onClick={() => set({ ...draft, mappings: draft.mappings.filter((_, j) => j !== i) })}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                  <div>
                    <span className="text-2xs text-fg-faint block mb-1">Value</span>
                    <FormulaInput field={m.value} placeholder="Plain text, or switch to Formula"
                      vars={isLinkField(m.fieldId) ? { ...vars, variables: linkValueVariables(vars?.variables) } : vars}
                      onChange={value => setMapping(i, { value })} />
                  </div>
                </div>
              ))}
              <button type="button" disabled={writable.length === 0}
                onClick={() => set({ ...draft, mappings: [...(draft.mappings || []), { fieldId: null, value: { text: '', advanced: false }, enabled: true }] })}
                className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg-2 disabled:opacity-40">
                <Plus size={12} /> Add field
              </button>
            </div>
          )}
        </div>
      )}

      {sub === 'delete' && (
        <p className="text-2xs text-fg-faint">Permanently deletes the row identified above.</p>
      )}
    </div>
  );
}

// T144 S4 — Get single row / List multiple rows. `vars` powers the row-id
// formula (reading the trigger row). T144 S9: List rows carries the engine's
// FLAT service filters (rows combined with AND/OR — the service has no filter
// groups) + a search query; a filter's value is a literal or, toggled, a
// formula reading earlier steps.
const FILTER_TYPES = [
  { t: 'equal', l: 'is' }, { t: 'not_equal', l: 'is not' },
  { t: 'contains', l: 'contains' }, { t: 'contains_not', l: "doesn't contain" },
  { t: 'higher_than', l: '>' }, { t: 'higher_than_or_equal', l: '>=' },
  { t: 'lower_than', l: '<' }, { t: 'lower_than_or_equal', l: '<=' },
  { t: 'single_select_equal', l: 'select is' },
  { t: 'boolean', l: 'checkbox is' },
  { t: 'empty', l: 'is empty' }, { t: 'not_empty', l: 'is not empty' },
];
const NO_VALUE_FILTERS = new Set(['empty', 'not_empty']);

function ReadRowsCard({ draft, set, tables, fields, vars }) {
  const filters = Array.isArray(draft.filters) ? draft.filters : [];
  const setFilter = (i, patch) => {
    const next = filters.map((f, j) => (j === i ? { ...f, ...patch } : f));
    set({ ...draft, filters: next });
  };
  const isOption = (type) => type === 'single_select_equal';
  const optionsOf = (fieldId) => (fields || []).find(ff => fieldNumId(ff) === Number(fieldId))?.options || [];
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Table</label>
        <Select density="form" className="w-full" value={draft.tableId ?? ''}
          onChange={v => set({ ...draft, tableId: v || null, filters: [] })}
          options={[{ value: '', label: 'Select a table…' },
            ...tables.map(tb => ({ value: String(tb.id), label: tb.name }))]} />
      </div>
      {draft.subtype === 'get' && (
        <div>
          <label className={labelCls}>Row ID</label>
          <FormulaInput field={draft.rowId} placeholder="e.g. the trigger row's ID" vars={vars}
            onChange={rowId => set({ ...draft, rowId })} />
        </div>
      )}
      {draft.subtype === 'list' && (
        <>
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-2xs uppercase tracking-wide text-fg-faint">Filters</span>
              {filters.length > 1 && (
                <div className="flex items-center gap-1">
                  {['AND', 'OR'].map(ft => (
                    <button key={ft} type="button" onClick={() => set({ ...draft, filterType: ft })}
                      className={'text-2xs px-1.5 py-0.5 rounded-lg border ' +
                        ((draft.filterType || 'AND') === ft ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>
                      {ft}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="space-y-1.5">
              {filters.map((f, i) => {
                const noVal = NO_VALUE_FILTERS.has(f.type);
                return (
                  <div key={i} className="flex flex-wrap items-start gap-1.5">
                    <div className="relative" style={{ minWidth: 130, flex: '1 1 130px' }}>
                      <Select density="form" className="w-full" value={f.fieldId ?? ''}
                        onChange={v => setFilter(i, { fieldId: v ? Number(v) : null })}
                        options={[{ value: '', label: draft.tableId ? 'Field…' : 'Pick a table first' },
                          ...(fields || []).map(ff => ({ value: fieldNumId(ff), label: ff.title }))]} />
                    </div>
                    <div className="relative" style={{ width: 130 }}>
                      <select className={controlCls + ' appearance-none pr-7'} value={f.type}
                        onChange={e => setFilter(i, { type: e.target.value, ...(isOption(f.type) !== isOption(e.target.value) ? { value: { text: '', advanced: false } } : {}) })}>
                        {FILTER_TYPES.map(o => <option key={o.t} value={o.t}>{o.l}</option>)}
                      </select>
                      <ChevronDown size={14} className="absolute right-2 top-2.5 text-fg-faint pointer-events-none" />
                    </div>
                    {!noVal && (
                      <div style={{ minWidth: 140, flex: '2 1 140px' }}>
                        {isOption(f.type) && !f.value?.advanced ? (
                          // T2494: the engine compares the option's ID and ignores a filter with a name: a list, not a text box
                          <Select density="form" className="w-full" value={String(f.value?.text ?? '')}
                            onChange={v => setFilter(i, { value: { text: String(v ?? ''), advanced: false } })}
                            options={[{ value: '', label: 'Option…' }, ...optionsOf(f.fieldId).map(o => ({ value: String(o.id), label: o.title }))]} />
                        ) : <FormulaInput field={f.value} placeholder={f.type === 'boolean' ? 'true / false' : 'Value'}
                          vars={vars} onChange={value => setFilter(i, { value })} />}
                      </div>
                    )}
                    <button type="button" onClick={() => set({ ...draft, filters: filters.filter((_, j) => j !== i) })}
                      className="text-fg-faint hover:text-danger mt-2"><Trash2 size={14} /></button>
                  </div>
                );
              })}
            </div>
            <button type="button"
              onClick={() => set({ ...draft, filters: [...filters, { fieldId: null, type: 'equal', value: { text: '', advanced: false } }] })}
              className="mt-1.5 inline-flex items-center gap-1 text-2xs text-fg-muted hover:text-fg-2">
              <Plus size={12} /> Add filter
            </button>
          </div>
          <div style={{ width: 130 }}>
            <label className={labelCls}>Rows at most</label>
            <input type="number" min="1" max={MAX_LIST_LIMIT} className={controlCls} value={draft.limit ?? ''}
              onChange={e => set({ ...draft, limit: e.target.value })} />
          </div>
          <p className="text-2xs text-fg-faint">
            Up to {MAX_LIST_LIMIT} in one run. If more rows match, the rest waits: add a filter that leaves out finished rows, so the next run takes them.
          </p>
          <div>
            <label className={labelCls}>Search (optional)</label>
            <FormulaInput field={draft.searchQuery} placeholder="Full-text search across the rows" vars={vars}
              onChange={searchQuery => set({ ...draft, searchQuery })} />
          </div>
        </>
      )}
      <p className="text-2xs text-fg-faint">
        The {draft.subtype === 'get' ? 'row' : 'rows'} this step reads become available to later steps in Baserow’s runtime.
      </p>
    </div>
  );
}

// T144 S4 — Summarize field (aggregate_rows): table + field + aggregation.
const AGGREGATIONS = ['sum', 'average', 'min', 'max', 'median', 'count', 'unique_count', 'empty_count', 'not_empty_count'];
function AggregateCard({ draft, set, tables, fields }) {
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Table</label>
        <div className="relative">
          <Select density="form" className="w-full" value={draft.tableId ?? ''}
            onChange={v => set({ ...draft, tableId: v || null, fieldId: null })}
            options={[{ value: '', label: 'Select a table…' },
              ...tables.map(tb => ({ value: String(tb.id), label: tb.name }))]} />
        </div>
      </div>
      <div className="flex gap-2">
        <div className="flex-1">
          <label className={labelCls}>Field</label>
          <div className="relative">
            <Select density="form" className="w-full" value={draft.fieldId ?? ''}
              disabled={!draft.tableId}
              onChange={v => set({ ...draft, fieldId: v || null })}
              options={[{ value: '', label: draft.tableId ? 'Select a field…' : 'Pick a table first' },
                ...(fields || []).map(f => ({ value: fieldNumId(f), label: f.title }))]} />
          </div>
        </div>
        <div style={{ width: 150 }}>
          <label className={labelCls}>Aggregation</label>
          <div className="relative">
            <select className={controlCls + ' appearance-none pr-7'} value={draft.aggregationType || 'sum'}
              onChange={e => set({ ...draft, aggregationType: e.target.value })}>
              {AGGREGATIONS.map(a => <option key={a} value={a}>{a.replace(/_/g, ' ')}</option>)}
            </select>
            <ChevronDown size={14} className="absolute right-2 top-2.5 text-fg-faint pointer-events-none" />
          </div>
        </div>
      </div>
    </div>
  );
}

// T144 S4 — Send an email (smtp_email). Every address / text field is a
// FormulaInput (Text | Formula), so an address can come from the trigger row.
// SMTP credentials themselves live in Baserow's instance settings.
function EmailCard({ draft, set, vars }) {
  const F = (key, label, placeholder, textarea) => (
    <div>
      <label className={labelCls}>{label}</label>
      <FormulaInput field={draft[key]} placeholder={placeholder} vars={vars} textarea={textarea}
        onChange={v => set({ ...draft, [key]: v })} />
    </div>
  );
  return (
    <div className="space-y-2.5">
      {F('toEmails', 'To', 'a@example.com, b@example.com')}
      <div className="grid grid-cols-2 gap-2">
        {F('ccEmails', 'Cc', '')}
        {F('bccEmails', 'Bcc', '')}
      </div>
      <div className="grid grid-cols-2 gap-2">
        {F('fromEmail', 'From email', 'noreply@example.org')}
        {F('fromName', 'From name', 'edablo')}
      </div>
      {F('subject', 'Subject', 'e.g. New order received')}
      <div>
        <label className={labelCls}>Body</label>
        <div className="flex items-center gap-1.5 mb-1.5">
          {['plain', 'html'].map(bt => (
            <button key={bt} type="button" onClick={() => set({ ...draft, bodyType: bt })}
              className={'text-xs px-2 py-0.5 rounded-lg border ' +
                ((draft.bodyType || 'plain') === bt ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>
              {bt === 'plain' ? 'Plain text' : 'HTML'}
            </button>
          ))}
        </div>
        <FormulaInput textarea field={draft.body} placeholder="Email body" vars={vars}
          onChange={body => set({ ...draft, body })} />
      </div>
      <p className="text-2xs text-fg-faint">Sent through the instance’s SMTP settings.</p>
    </div>
  );
}


// T2677: what happens with the values of a mail in HTML mode, and the choice per value.
function MailValues({ draft, set, vars }) {
  const values = draft.body?.advanced ? mailValues(draft.body.text) : [];
  const asHtml = draft.asHtml || [];
  const nameOf = (v) => (vars?.variables || []).find(x => x.expr === v)?.name || v;
  return (
    <div className="space-y-1">
      <p className="text-2xs text-fg-faint">
        Values from records are inserted as text; choose HTML for a value that holds formatting, for example a rich text field.
      </p>
      {values.map(v => (
        <label key={v} className="flex items-center gap-1.5 text-xs text-fg-muted">
          <input type="checkbox" className="accent-accent" checked={asHtml.includes(v)}
            onChange={e => set({ ...draft, asHtml: e.target.checked ? [...asHtml, v] : asHtml.filter(x => x !== v) })} />
          <span className="shrink-0">Insert as HTML:</span>
          <span className="truncate" title={v}>{nameOf(v)}</span>
        </label>
      ))}
      {draft.olderHtml && (
        <p className="text-2xs text-fg-muted">
          This step was saved in an earlier version. When you save it, its values are inserted as text unless you choose HTML.
        </p>
      )}
    </div>
  );
}

// T1746 — Send email (EDABLO). The node underneath is an http_request pointed at
// /api/automations/email; this card hides that and offers the three things an
// author actually writes. url + headers are NOT shown and NOT editable here on
// purpose: they carry the node's mail credential, and a text box inviting
// someone to retype a key is a way to break the step, not to configure it.
// Someone who genuinely needs the raw request can still hand-edit the node —
// the editor then stops recognising it and falls back to the HTTP card.
function EdabloEmailCard({ draft, set, vars }) {
  const F = (key, label, placeholder, textarea) => (
    <div>
      <label className={labelCls}>{label}</label>
      <FormulaInput field={draft[key]} placeholder={placeholder} vars={vars} textarea={textarea}
        onChange={v => set({ ...draft, [key]: v })} />
    </div>
  );
  return (
    <div className="space-y-2.5">
      {F('to', 'To', 'a@example.com, b@example.com')}
      {F('subject', 'Subject', 'e.g. New order received')}
      <div>
        <label className={labelCls}>Body</label>
        <div className="flex items-center gap-1.5 mb-1.5">
          {[['plain', false], ['html', true]].map(([bt, isHtml]) => (
            <button key={bt} type="button" onClick={() => set({ ...draft, html: isHtml })}
              className={'text-xs px-2 py-0.5 rounded-lg border ' +
                (!!draft.html === isHtml ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-muted')}>
              {bt === 'plain' ? 'Plain text' : 'HTML'}
            </button>
          ))}
        </div>
        <FormulaInput textarea field={draft.body} placeholder="Email body" vars={vars}
          onChange={body => set({ ...draft, body })} />
      </div>
      {draft.html && <MailValues draft={draft} set={set} vars={vars} />}
      <p className="text-2xs text-fg-faint">
        Sent through the edablo mail client. Several addresses: separate them with commas.
        A value from a record gives one address; if it holds more, the mail is not sent and the run history says why.
      </p>
    </div>
  );
}

// T144 S7 — Iterate on items. The source is ALWAYS a formula (where the list
// comes from); the quick-pick fills it with an upstream list producer (a row
// trigger's payload or a List-multiple-rows step). The loop body lives on the
// canvas / in the indented Steps block, not in this card.
function IteratorCard({ draft, set, vars, listSources }) {
  const sources = Array.isArray(listSources) ? listSources : [];
  const matched = sources.find(s => s.expr === String(draft.source || '').trim());
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Source — the list to iterate</label>
        {sources.length > 0 && (
          <div className="relative mb-1.5">
            <Select density="form" className="w-full" value={matched ? matched.expr : ''}
              onChange={v => { if (v) set({ ...draft, source: v }); }}
              options={[{ value: '', label: matched ? 'Custom formula…' : (String(draft.source || '').trim() ? 'Custom formula (below)' : 'Pick a list…') },
                ...sources.map(s => ({ value: s.expr, label: s.label }))]} />
          </div>
        )}
        <AutomationFormulaEditor value={String(draft.source ?? '')}
          onChange={source => set({ ...draft, source })}
          variables={vars?.variables || []} tableId={vars?.tableId} triggerNodeId={vars?.nodeId}
          minHeight={48} placeholder="get('previous_node.12')" />
      </div>
      <p className="text-2xs text-fg-faint">Runs the steps inside once per item. Inside the loop, this step is the current item.</p>
    </div>
  );
}

export { controlCls, labelCls, actionLabel, nodeAction, FormulaInput, ConditionField, AddActionMenu, HttpCard, RowActionCard, ReadRowsCard, AggregateCard, EmailCard, EdabloEmailCard, IteratorCard };
