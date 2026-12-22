// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/ConditionRow.jsx
import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { getBrWorkspaceUsers } from '../../api/baserow';
import SearchableSelect from '../SearchableSelect';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { getOperators, getFieldKind, DATE_SUB_OPTIONS, parseSubValue, buildSubValue, formulaSafeOperators, FORMULA_SAFE_DATE_TOKENS, resolveDateRange, resolveWithinRange } from './utils';
import { visibilitySafeOperators } from './visibilityOps';
import { GripVertical, Trash2, AlertTriangle, Info, UserCheck } from 'lucide-react';
import { CURRENT_USER, TOKENS as USER_TOKENS, hasUserToken } from '../../utils/userTokens';
import SelectPill from './SelectPill';
import LinkedRecordPicker from './LinkedRecordPicker';
import { selectCls, inputCls, boxCls, Select } from '../FieldPrimitives';

// T968: the row's control metrics come from FieldPrimitives (inline density,
// 28px -- the height of the icon buttons and MenuItem rows these filters sit
// next to). Was a local `py-1.5` recipe at ~30px, one of four such copies in
// the app. The old 11px crams below ride text-2xs since T971 (same 11px):
// they are a deliberate cram for token-length labels, tracked as debt.
const SEL = selectCls('inline', 'flex-shrink-0');
const INP = inputCls('inline');

const DragHandle = (props) => <div {...props} className="flex items-center justify-center w-5 shrink-0 text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing touch-none" style={{height:'28px'}}><GripVertical size={14} /></div>;

const TrashIcon  = () => <Trash2 size={14} />;

function DateSubPicker({ value, onChange, formulaSafe = false, exactOnly = false, operator = 'date_is' }) {
  // T158: in a rollup filter only the tokens the formula compiler can express
  // (exact_date / today / this_month / this_year) are offered.
  const opts = formulaSafe
    ? DATE_SUB_OPTIONS.filter(o => FORMULA_SAFE_DATE_TOKENS.has(o.value))
    : exactOnly ? DATE_SUB_OPTIONS.filter(o => o.isExact)   // T953: a form rule reads no clock
    : DATE_SUB_OPTIONS;
  const [sub, extra] = parseSubValue(value || (exactOnly ? 'exact_date' : 'today'));
  const subOpt = opts.find(o => o.value === sub) || opts[0];

  // T886: a token name states an INTENTION; this states the BEHAVIOUR. The
  // tooltip is computed from the same resolvers that build the WHERE clause, so
  // it cannot drift from what the filter actually matches (which is exactly how
  // `one month ago` managed to read as "last month" for so long). The operator
  // matters: only `is within` stretches duration tokens into a span (the lookup
  // variants are named has_date_*_within, hence the suffix test).
  let hint = '';
  try {
    const [s, e] = String(operator || '').endsWith('_within')
      ? resolveWithinRange(value || 'today')
      : resolveDateRange(value || 'today');
    if (s && e) hint = s === e ? s + ' (single day)' : s + '  \u2192  ' + e;
  } catch { /* a half-typed exact_date resolves to nothing — no tooltip, no crash */ }

  function handleSub(newSub) {
    const opt = opts.find(o => o.value === newSub) || opts[0];
    if (opt.needsN)   { onChange(buildSubValue(newSub, extra || '1')); return; }
    if (opt.isExact)  { onChange(buildSubValue(newSub, extra || ''));  return; }
    onChange(newSub);
  }

  function handleExtra(v) { onChange(buildSubValue(sub, v)); }

  return (
    <div className="flex gap-1 w-full min-w-0" title={hint || undefined}>
      <select value={sub} onChange={e => handleSub(e.target.value)} className={SEL + ' flex-1 min-w-0 text-2xs'}
        title={hint || undefined}>
        {opts.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {subOpt.needsN && (
        <input type="number" value={extra || '1'} min="1"
          onChange={e => handleExtra(e.target.value)}
          className={INP + ' w-14 text-2xs'}/>
      )}
      {subOpt.isExact && (
        <input type="date" value={extra || '' }
          onChange={e => handleExtra(e.target.value)}
          className={INP + ' w-32 text-2xs'}/>
      )}
    </div>
  );
}

function UserSelectPill({ value, onChange, multi }) {
  const [users, setUsers] = useState([]);
  useEffect(() => {
    getBrWorkspaceUsers().then(res => {
      const list = Array.isArray(res) ? res : (res?.users ?? []);
      setUsers(list.map(u => ({ title: u.name ?? u.email ?? String(u.id), color: '' })));
    }).catch(() => {});
  }, []);
  // T1744: the token is the FIRST option, above the people. "Assigned to me" is
  // the rule somebody actually wants to write, and naming a person instead is
  // the mistake this option exists to prevent -- a rule that names Jan stops
  // being true the day Jan leaves. It rides the same list rather than a
  // separate control because it is an operand like any other; the pill stores
  // and shows the token literally, which is also what the server reads.
  const opts = [{ title: CURRENT_USER, color: '' }, ...users];
  if (!users.length) return <input value={value || ''} onChange={e => onChange(e.target.value)} placeholder="user name" className={INP + ' w-full'}/>;
  return <SelectPill value={value || ''} options={opts} onChange={onChange} multi={!!multi}/>;
}

// T1744: a text operand may be the person asking rather than a constant --
// "Owner is {{currentUser}}". Offered on TEXT only: the token resolves to a
// name or an address and means nothing in a number box. The token stays
// VISIBLE in the input, because it is exactly what gets stored and exactly
// what the server reads; a resolved name shown here would be a second answer
// to a question only the server answers (see utils/userTokens.js).
// Module-level, not an inline closure: a component re-created on every render
// remounts, and a remounted input loses focus mid-keystroke.
function ValueInput({ kind, value, onChange }) {
  const numeric = kind === 'number' || kind === 'rating' || kind === 'autonumber';
  const isToken = !numeric && hasUserToken(value);
  const input = (
    <input type={numeric ? 'number' : 'text'} value={value != null ? value : ''}
      onChange={e => onChange(e.target.value)}
      placeholder="value" className={INP + (numeric ? ' w-full' : ' flex-1 min-w-0')}/>
  );
  if (numeric) return input;
  return (
    <div className="flex gap-1 w-full min-w-0">
      {input}
      <button type="button" aria-pressed={isToken}
        onClick={() => onChange(isToken ? '' : CURRENT_USER)}
        title={isToken ? 'Stop matching the current user'
                       : USER_TOKENS[0].label + ' \u2014 ' + USER_TOKENS[0].hint}
        className={'shrink-0 flex items-center justify-center w-7 rounded-lg border transition-colors '
          + (isToken ? 'border-accent bg-accent-tint/60 text-accent-strong'
                     : 'border-line text-fg-faint hover:text-fg-muted')}
        style={{ height: '28px' }}>
        <UserCheck size={14} />
      </button>
    </div>
  );
}

// T111-S2 / T158: the linked-record value editor, lifted out of ConditionRow
// (function-size ratchet, T2212). Same markup and behaviour as when it was inline.
// T2419: a list long enough to become a SearchableSelect (the 15 link operators)
// puts these classes on a wrapper AND on its button. Without w-full the button
// keeps the width of its text and runs over the help icon and the trash in a
// narrow setup panel; with it the button fills its slot and the label truncates.
const FILL = 'flex-1 min-w-0 w-full';
// T2419: the smallest a field / operator / value control may get before the row
// wraps instead -- 8rem shows "has any of" or a field name's first word, and
// min(..,100%) keeps it inside a nested group that is narrower than that.
const MINW = 'min-w-[min(8rem,100%)]';

function LinkedValue({ condition, onChange, field, tableId, formulaSafe, sourceFields, sourceTableId }) {
  const { t } = useTranslation('wcp');   // T2423
  // T158: a rollup filter matches links by their primary NAME, so only the
  // literal record picker is offered — the dynamic "from field" / "this
  // record" modes have no source record to resolve against in a formula.
  if (formulaSafe) {
    return (
      <div className="flex-1 min-w-0">
        <LinkedRecordPicker
          tableId={tableId}
          fieldId={field ? field.id : undefined}
          value={typeof condition.value === 'string' ? condition.value : '[]'}
          onChange={v => onChange(Object.assign({}, condition, { value: v }))}
        />
        <div className="mt-1 flex items-center gap-1 text-2xs leading-tight text-fg-faint">
          <Info size={12} className="shrink-0" />
          <span className="underline decoration-dotted cursor-help"
            title={"Links are matched by NAME, not by record ID:\n- has = has ANY of the picked records; doesn't have = has NONE (exact name, one or many).\n- contains / doesn't contain = partial text, so 'Northwind' also matches 'EDABLO2'.\n- 'is exactly' is not available in rollup filters.\n- Renaming a linked record needs the rollup re-saved; identical names collide."}>
            Matching limitations
          </span>
        </div>
      </div>
    );
  }
  const dyn  = (condition.value && typeof condition.value === 'object') ? condition.value : null;
  const mode = dyn ? (dyn.kind === 'self' ? 'self' : 'field') : 'literal';
  const tgtKind = field ? getFieldKind(field.uidt) : 'links';
  // same type only (the maintainer 2026-07-03): source fields of the same kind,
  // narrowed to the same target table when both descriptors expose it.
  const eligible = (sourceFields || []).filter(f =>
    getFieldKind(f.uidt) === tgtKind &&
    (!field || !field.link_row_table_id || !f.link_row_table_id
      || f.link_row_table_id === field.link_row_table_id));
  const selfAllowed = sourceTableId != null && String(sourceTableId) === String(tableId);
  // T2423: "from field" reads a field of the SOURCE record (a record page, a
  // link picker). A widget on a page has none, so the backend drops such a
  // condition and the widget shows unfiltered data -- offer it only where a
  // source exists; a stored one elsewhere stays visible, with a warning.
  const hasSource = sourceTableId != null;
  const setMode = (m) => {
    if (m === 'literal') onChange(Object.assign({}, condition, { value: '[]' }));
    else if (m === 'self') onChange(Object.assign({}, condition, { value: Object.assign({ kind: 'self' }, dyn && dyn.onEmpty ? { onEmpty: dyn.onEmpty } : {}) }));
    else onChange(Object.assign({}, condition, { value: Object.assign({ kind: 'field', fieldId: eligible[0] ? eligible[0].id : '' }, dyn && dyn.onEmpty ? { onEmpty: dyn.onEmpty } : {}) }));
  };
  // T111-S4: what happens when the referenced source field is EMPTY on the
  // current record. skip (default) = drop the condition, so the picker shows
  // MORE rather than going mysteriously blank; strict = enforce it anyway, so
  // a positive condition with nothing to match against yields no candidates.
  const setOnEmpty = (oe) => {
    const nv = Object.assign({}, dyn);
    if (oe === 'strict') nv.onEmpty = 'strict'; else delete nv.onEmpty;
    onChange(Object.assign({}, condition, { value: nv }));
  };
  return (
    <div className="flex flex-wrap gap-1 w-full min-w-0">
      <select value={mode} onChange={e => setMode(e.target.value)} className={SEL + ' shrink-0 text-2xs'} style={{ width: '92px', maxWidth: '100%' }}>
        <option value="literal">value</option>
        {(hasSource || mode === 'field') && <option value="field">from field</option>}
        {selfAllowed && <option value="self">this record</option>}
      </select>
      {mode === 'literal' && (
        <div className="flex-1 min-w-[4rem]">
          <LinkedRecordPicker
            tableId={tableId}
            fieldId={field ? field.id : undefined}
            value={typeof condition.value === 'string' ? condition.value : '[]'}
            onChange={v => onChange(Object.assign({}, condition, { value: v }))}
          />
        </div>
      )}
      {mode === 'field' && (
        <Select density="inline" className={'flex-1 w-full ' + MINW}
          value={dyn && dyn.fieldId ? dyn.fieldId : ''}
          onChange={v => onChange(Object.assign({}, condition, { value: { kind: 'field', fieldId: v } }))}
          options={[{ value: '', label: eligible.length ? 'Select field...' : 'No matching field' },
            ...eligible.map(f => ({ value: f.id, label: f.title }))]} />
      )}
      {mode === 'self' && (
        <div className={boxCls('inline', 'flex-1 text-fg-muted bg-surface')}>this record</div>
      )}
      {mode !== 'literal' && !hasSource && (
        <div className="basis-full flex items-start gap-1 text-2xs leading-tight text-warn">
          <AlertTriangle size={12} className="shrink-0 mt-px" />
          <span>{t('filterCond.noSourceRecord')}</span>
        </div>
      )}
      {dyn && (
        <select
          value={dyn.onEmpty === 'strict' ? 'strict' : 'skip'}
          onChange={e => setOnEmpty(e.target.value)}
          className={SEL + ' shrink-0 text-2xs'}
          style={{ width: '128px', maxWidth: '100%' }}
          title="When the source value is empty: skip this condition (wider list) or enforce it (no candidates).">
          <option value="skip">if empty: skip</option>
          <option value="strict">if empty: strict</option>
        </select>
      )}
    </div>
  );
}

export default function ConditionRow(
{ condition, fields, tableId, onChange, onDelete, dragHandleProps, issue, sourceFields = [], sourceTableId = null, variables = [], formulaSafe = false, visibilitySafe = false }) {
  const field  = fields.find(f => f.id === condition.field) || fields.find(f => f.title === condition.field);
  // ONE place decides the vocabulary for this target -- the row that offers an
  // operator and the row that seeds one on a field change must not disagree.
  const opsFor = (uidt, f = null) => (formulaSafe ? formulaSafeOperators(uidt)
    : visibilitySafe ? visibilitySafeOperators(uidt, visibilitySafe === 'section')
    : getOperators(uidt, f));   // T985: field -> select vocabulary for a selectStyle formula
  const ops    = field ? opsFor(field.uidt, field) : [{ value: 'equal', label: 'is' }];
  const curOp  = ops.find(o => o.value === condition.operator) || ops[0];
  const noValue = !!(curOp && curOp.noValue);
  const vt      = curOp ? curOp.valueType : null;  // valueType shorthand
  const kind    = getFieldKind(field ? field.uidt : '');
  const wraps   = vt === 'linked' || kind === 'links';   // T2419: see the row below
  const exactOnly = visibilitySafe === true;   // T953: the FORM target; a section passes 'section'
  const dateSeed = exactOnly ? 'exact_date' : 'today';
  const [repoint, setRepoint] = useState(false);
  const [showHelp, setShowHelp] = useState(false);

  function handleField(fid) {
    const f       = fields.find(x => x.id === fid);
    const newOps  = f ? opsFor(f.uidt, f) : [{ value: 'equal', label: 'is' }];
    const newKind = getFieldKind(f ? f.uidt : '');
    const defVal  = newKind === 'date' ? dateSeed : newKind === 'boolean' ? 'true' : '';
    onChange(Object.assign({}, condition, {
      field:    fid,
      fieldUidt: f ? f.uidt : '',
      _fieldLabel: f ? f.title : '',
      operator: newOps[0] ? newOps[0].value : 'equal',
      value:    defVal,
    }));
  }

  function handleOp(op) {
    const newKind = kind;
    const defVal  = newKind === 'date' ? dateSeed : newKind === 'boolean' ? 'true' : '';
    onChange(Object.assign({}, condition, { operator: op, value: defVal }));
  }

  function renderValue() {
    if (noValue) return null;

    // T142 — automations: the right-hand side may be a VARIABLE instead of a
    // constant ("Status is <the Owner field>"). Only rendered when the caller
    // passes a variable catalogue (views / rollups pass none, so they are
    // untouched). Linked-record values already have their own dynamic mode.
    if (variables.length && vt !== 'linked') {
      const asVar = (condition.value && typeof condition.value === 'object' && condition.value.kind === 'var')
        ? condition.value : null;
      const setMode = (m) => {
        if (m === 'var') {
          const v = variables[0];
          onChange(Object.assign({}, condition, { value: { kind: 'var', expr: v ? v.expr : '' } }));
        } else {
          onChange(Object.assign({}, condition, { value: kind === 'boolean' ? 'true' : '' }));
        }
      };
      return (
        // T2494: wraps -- in the narrow step panel the value kept 38 px and "Won" showed as a green edge
        <div className="flex flex-wrap gap-1 w-full min-w-0">
          <select value={asVar ? 'var' : 'literal'} onChange={e => setMode(e.target.value)}
            className={SEL + ' shrink-0 text-2xs'} style={{ width: '88px' }}>
            <option value="literal">value</option>
            <option value="var">variable</option>
          </select>
          <div className="flex-1 min-w-[7rem]">
            {asVar ? (
              <Select density="inline" className="flex-shrink-0 w-full"
                value={asVar.expr}
                onChange={v => onChange(Object.assign({}, condition, { value: { kind: 'var', expr: v } }))}
                options={[
                  ...(variables.some(v => v.expr === asVar.expr) ? [] : [{ value: asVar.expr, label: '(unknown variable)' }]),
                  ...variables.map(v => ({ value: v.expr, label: v.group ? v.group + ' → ' + v.name : v.name })),
                ]} />
            ) : renderConstValue()}
          </div>
        </div>
      );
    }
    return renderConstValue();
  }

  function renderConstValue() {
    // T2423: only a LINK value may be an object ({kind:'field'|'self'}). One that
    // reaches any other editor -- the field was turned into text in the data
    // model, or a config came from the API / an assistant -- was rendered as a
    // React child and took the whole setup panel down (React #31). It shows as
    // empty here; the condition itself is untouched until the user edits it.
    const scalar = (condition.value && typeof condition.value === 'object') ? '' : condition.value;
    // boolean: is / is not checked
    if (vt === 'boolean') {
      return (
        <select value={scalar || 'true'}
          onChange={e => onChange(Object.assign({}, condition, { value: e.target.value }))}
          className={SEL + ' w-full'}>
          <option value="true">checked</option>
          <option value="false">not checked</option>
        </select>
      );
    }

    // date multistep sub-picker
    if (vt === 'date_sub') {
      return (
        <DateSubPicker
          value={scalar || dateSeed}
          onChange={v => onChange(Object.assign({}, condition, { value: v }))}
          formulaSafe={formulaSafe} exactOnly={exactOnly}
          operator={condition.operator}
        />
      );
    }

    // number input (for length_is_lower_than, day_of_month_is, etc.)
    if (vt === 'number') {
      return (
        <input type="number" value={scalar != null ? scalar : ''}
          onChange={e => onChange(Object.assign({}, condition, { value: e.target.value }))}
          placeholder="value" className={INP + ' w-full'}/>
      );
    }

    // single select pill (is / is not)
    if (vt === 'select_single' && field && field.options && field.options.length) {
      return (
        <SelectPill
          value={scalar || ''}
          options={field.options}
          onChange={v => onChange(Object.assign({}, condition, { value: v }))}
          multi={false}
        />
      );
    }

    // multi select pill (is any of / is none of / has any of / doesn't have any of)
    if (vt === 'select_multi' && field && field.options && field.options.length) {
      return (
        <SelectPill
          value={scalar || ''}
          options={field.options}
          onChange={v => onChange(Object.assign({}, condition, { value: v }))}
          multi={true}
        />
      );
    }

    // file type select (has file type operator)
    if (vt === 'file_type') {
      return (
        <select
          value={scalar || 'image'}
          onChange={e => onChange(Object.assign({}, condition, { value: e.target.value }))}
          className={SEL + ' w-full'}>
          <option value="image">image</option>
          <option value="document">document</option>
          <option value="video">video</option>
          <option value="audio">audio</option>
        </select>
      );
    }

    // collaborator/user picker
    if (vt === 'user') {
      return <UserSelectPill value={scalar || ''}
        onChange={v => onChange(Object.assign({}, condition, { value: v }))}
        multi={true}/>;
    }

    // linked record picker -- T111-S2: value is either a LITERAL (record ids,
    // stored as a JSON string) or a DYNAMIC reference to a SOURCE-record field
    // ({kind:'field',fieldId:'field_<n>'}) or the current source record itself
    // ({kind:'self'}). Mode is inferred from whether the stored value is an
    // object; the backend resolver (T111-S0/S1) keys on exactly this shape.
    if (vt === 'linked') {
      return <LinkedValue condition={condition} onChange={onChange} field={field} tableId={tableId}
        formulaSafe={formulaSafe} sourceFields={sourceFields} sourceTableId={sourceTableId} />;
    }

    // default: text or number input
    return <ValueInput kind={kind} value={scalar}
      onChange={v => onChange(Object.assign({}, condition, { value: v }))}/>;
  }

  // T68 S2 tombstone: the resolver flagged this condition (dead field / option /
  // out-of-domain value). Show the last-known context + reason instead of a
  // half-broken picker; Re-point reveals the normal editor, Remove drops the row.
  if (issue && !repoint) {
    const lastLabel = issue.lastKnownLabel || condition._fieldLabel || condition.field || '(unknown field)';
    const lkOps = getOperators(condition.fieldUidt || (field ? field.uidt : ''));
    const opLabel = (lkOps.find(o => o.value === (issue.operator || condition.operator)) || {}).label
      || issue.operator || condition.operator || '';
    let valText = '';
    if (condition.value != null && condition.value !== '') {
      let v = String(condition.value);
      if (v.startsWith('[')) {
        try { const a = JSON.parse(v); if (Array.isArray(a)) v = a.map(x => typeof x === 'string' ? x : (x.label || x.title || '')).filter(Boolean).join(', '); }
        catch { /* keep raw */ }
      }
      valText = v;
    }
    return (
      <div className="flex items-center gap-1">
        <div className="w-5 shrink-0" />
        <div className="flex-1 min-w-0 flex items-center gap-2 px-2 py-1.5 rounded-lg border border-amber-300 bg-amber-50">
          <AlertTriangle size={14} className="text-amber-600 shrink-0" />
          <div className="min-w-0 flex-1">
            <div className="text-xs text-amber-800 truncate">
              <span className="font-medium">{lastLabel}</span>
              {opLabel ? <span className="text-amber-700"> {opLabel}</span> : null}
              {valText ? <span className="text-amber-700"> {valText}</span> : null}
            </div>
            <div className="text-2xs text-amber-600 truncate">{issue.detail || 'this condition no longer matches the data model'}</div>
          </div>
          <div className="ml-auto flex items-center gap-1 shrink-0">
            <button onClick={() => setRepoint(true)}
              className="text-2xs font-medium px-1.5 py-0.5 rounded-lg border border-amber-300 text-amber-700 hover:bg-amber-100">
              Re-point
            </button>
            <button onClick={onDelete} title="Remove condition"
              className="p-1 text-amber-600 hover:text-red-500 transition-colors">
              <Trash2 size={14} />
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div>
    {/* T711: below md the three controls share ~340 px, so the VALUE editor takes
        its own line (basis-full) and the grip hides; md+ is the one-line row. */}
    {/* T2210: a linked value takes its own full line (basis-full). md:flex-nowrap
        is a VIEWPORT breakpoint, so in a narrow panel on a wide window that line
        swallowed the row and field/operator (basis 0) collapsed onto each other.
        Linked rows therefore always wrap; the trash keeps its place on line 1. */}
    {/* T2419: a row never squeezes a control below MINW -- in a narrow setup
        panel the next control moves to a new line instead of losing its label
        (field, operator and value had shrunk to 30-50 px and overlapped). A
        wide panel still fits the whole row on one line. Every condition on a
        LINK field (count / is empty too) also puts its value on its own line. */}
    <div className="flex flex-wrap items-center gap-1">
      <div className="hidden md:contents"><DragHandle {...(dragHandleProps || {})} /></div>
      <div className={'flex-[4] ' + MINW}>
        <SearchableSelect
          value={field ? field.id : (condition.field || '')}
          onChange={handleField}
          options={fields.map(f => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))}
          placeholder="Select field"
          size="sm"
        />
      </div>
      <div className={'flex-[3] flex items-center gap-1 ' + MINW}>
        <Select density="inline" className={FILL}
          value={curOp ? curOp.value : ''}
          onChange={handleOp}
          options={ops.map(o => ({ value: o.value, label: o.label }))} />
        {kind === 'links' && !formulaSafe && (
          <button type="button" onClick={() => setShowHelp(v => !v)}
            className={'shrink-0 p-0.5 transition-colors ' + (showHelp ? 'text-accent' : 'text-fg-faint hover:text-accent')}
            title="Operator examples">
            <Info size={14} />
          </button>
        )}
      </div>
      <button onClick={onDelete} title="Remove condition" aria-label="Remove condition"
        className={'p-1.5 text-fg-faint hover:text-red-400 transition-colors shrink-0' + (wraps ? '' : ' md:order-last')}>
        <TrashIcon />
      </button>
      <div className={wraps ? 'min-w-0 basis-full' : 'min-w-0 basis-full md:basis-0 md:flex-[4] md:min-w-[min(8rem,100%)]'}>{renderValue()}</div>
    </div>
    {showHelp && kind === 'links' && !formulaSafe && (
      <div className="mt-1 ml-6 mr-2 p-2 rounded-lg border border-line bg-canvas/60 text-2xs leading-snug text-fg-muted space-y-1">
        <div className="font-medium text-fg-2">Examples - you picked A and B; a row's linked records are shown as a list:</div>
        <div><span className="font-semibold">has any of</span> - at least one. Yes: A, A,C. No: C.</div>
        <div><span className="font-semibold">has all of</span> - has both (extras allowed). Yes: A,B and A,B,C. No: A.</div>
        <div><span className="font-semibold">has none of</span> - neither. Yes: C, empty. No: A.</div>
        <div><span className="font-semibold">is exactly</span> - exactly A and B, nothing else. Yes: A,B. No: A,B,C and A.</div>
        <div><span className="font-semibold">is not exactly</span> - anything but exactly A and B. Yes: A and A,B,C. No: A,B.</div>
        <div><span className="font-semibold">has only</span> - nobody outside the pick. Yes: A, A,B. No: A,C.</div>
        <div><span className="font-semibold">contains / doesn't contain</span> - text inside a linked name (e.g. type EDA).</div>
        <div><span className="font-semibold">count is / more than / fewer than / at least / at most</span> - by number of linked records.</div>
        <div><span className="font-semibold">is empty / is not empty</span> - no links / at least one.</div>
      </div>
    )}
    </div>
  );
}
