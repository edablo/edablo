// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RowScopePanel.jsx — T1744: which ROWS a role may see.
//
// WHY THIS LIVES UNDER ROLES AND NOT UNDER THE TABLE.
// The rule is stored per (table, role), so either screen could host it. The
// question an owner actually asks is "what may Technik see", and they ask it
// about every table at once — so the answer has to be readable in one place.
// The same rules spread across twenty table-settings screens can only be
// audited by opening twenty screens, which is how a boundary quietly acquires
// a hole. One surface, picked deliberately; T1744 says not to build both.
//
// WHAT THE OWNER IS EDITING. A filter, in the same FilterControl the rest of
// the app uses — no second filter language to learn, and every operator the
// grid supports is available here by construction. The difference is where it
// runs: a widget's filter is presentation and the client can drop it; this one
// is compiled on the server and AND-ed into every read of that table, so it
// cannot be sent, seen or removed by the browser (backend/row_scope.py).
//
// THE SENTENCE THAT MATTERS ON THIS SCREEN is "no rule means every row". It is
// stated in the copy rather than implied by an empty list, because an empty
// list reads equally well as "nothing configured" and as "nothing allowed",
// and those are opposite answers.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { EyeOff, Loader2, Plus, Trash2, ChevronRight, ChevronDown, Info, Link2 } from 'lucide-react';
import FilterControl from './FilterControl';
import { apiGet, apiPut } from '../api/client';
import { getBrTables, getBrFields } from '../api/baserow';
import { showToast } from '../utils/toast';
import { collatorCompare } from '../utils/sortingFns';   // one shared Intl.Collator -- a bare compare files Polish L-with-stroke after Z
import { ACCENT } from '../constants';

const EMPTY_FILTER = { logicalOperator: 'and', conditions: [] };
const clone = (o) => JSON.parse(JSON.stringify(o));

// The stored tree may be either envelope the compiler accepts (FilterControl's
// {logicalOperator, conditions} or the saved-view {filter_type, filters}); the
// editor speaks the first, so normalise on the way in rather than teaching
// FilterControl a second shape.
function toEditor(tree) {
  if (!tree || typeof tree !== 'object') return clone(EMPTY_FILTER);
  if (Array.isArray(tree.conditions)) return clone(tree);
  if (Array.isArray(tree.filters)) {
    return { logicalOperator: String(tree.filter_type || 'AND').toLowerCase() === 'or' ? 'or' : 'and',
             conditions: clone(tree.filters) };
  }
  return clone(EMPTY_FILTER);
}

const countConditions = (tree) => {
  const walk = (n) => {
    if (!n || typeof n !== 'object') return 0;
    const kids = n.conditions || n.filters || [];
    return kids.reduce((sum, k) => sum + (k && k.type === 'group' ? walk(k) : 1), 0);
  };
  return walk(tree);
};

function RuleRow({ tableId, tableLabel, rule, onSave, onClear, busy }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(() => toEditor(rule));
  useEffect(() => { setDraft(toEditor(rule)); }, [rule]);

  const n = countConditions(draft);
  const dirty = JSON.stringify(toEditor(rule)) !== JSON.stringify(draft);
  const Chevron = open ? ChevronDown : ChevronRight;

  return (
    <div className="border-b last:border-b-0" style={{ borderColor: 'var(--line)' }}>
      <div className="flex items-center gap-2 py-2">
        <button type="button" onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-1.5 flex-1 min-w-0 text-left"
          style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: 0 }}>
          <Chevron size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
          <span className="text-xs font-medium truncate" style={{ color: 'var(--fg)' }}>{tableLabel}</span>
          <span className="text-2xs whitespace-nowrap" style={{ color: 'var(--fg-faint)' }}>
            {n === 0 ? 'no conditions — sees every row' : n + (n === 1 ? ' condition' : ' conditions')}
          </span>
        </button>
        {dirty && (
          <button type="button" disabled={busy} onClick={() => onSave(tableId, draft)}
            className="px-2 py-0.5 text-2xs font-medium rounded-lg text-accent-fg disabled:opacity-40"
            style={{ background: ACCENT, border: 'none', cursor: busy ? 'default' : 'pointer' }}>
            Save
          </button>
        )}
        <button type="button" disabled={busy} onClick={() => onClear(tableId)}
          title="Remove this rule — the role then sees every row of this table"
          className="w-6 h-6 flex items-center justify-center rounded-lg flex-shrink-0"
          style={{ color: 'var(--fg-faint)', background: 'transparent', border: 'none', cursor: 'pointer' }}>
          <Trash2 size={14} />
        </button>
      </div>
      {open && (
        <div className="pb-3 pl-5">
          <FilterControl tableId={tableId} value={draft} onChange={setDraft}
            aiAssist={false} toolbarLabel="Visible rows" />
          <p className="mt-2 flex items-start gap-1 text-2xs" style={{ color: 'var(--fg-faint)' }}>
            <Info size={12} className="shrink-0" style={{ marginTop: 1 }} />
            <span>
              Use the person button on a text value to insert <code>{'{{currentUser}}'}</code> — the rule then
              means &ldquo;theirs&rdquo; for whoever is asking, instead of naming one person who may leave.
            </span>
          </p>
        </div>
      )}
    </div>
  );
}

// T1762: the one declaration that makes "mine" expressible on the model most
// customers actually have -- a person is a ROW in their own table and a task
// points at it with a LINK, with nothing tying that row to a login.
//
// It is DECLARED, not detected, and that is the whole design. Finding the
// people table by looking for an e-mail column, or by its name, would be a
// guess -- and a wrong guess here does not fail, it scopes rows by the wrong
// person. So it sits at the top of this panel: without it, a link rule is
// refused, and the refusal points here.
function PeopleTableRow({ tables, identity, onSave, busy }) {
  const [tableId, setTableId] = useState(() => (identity?.tableId ? String(identity.tableId) : ''));
  const [fieldId, setFieldId] = useState(() => identity?.emailField || '');
  const [fields, setFields] = useState([]);

  useEffect(() => {
    setTableId(identity?.tableId ? String(identity.tableId) : '');
    setFieldId(identity?.emailField || '');
  }, [identity]);

  useEffect(() => {
    if (!tableId) { setFields([]); return; }
    let live = true;
    getBrFields(tableId)
      .then((r) => { if (live) setFields((r?.fields || [])); })
      .catch(() => { if (live) setFields([]); });
    return () => { live = false; };
  }, [tableId]);

  const dirty = String(identity?.tableId || '') !== String(tableId || '')
    || (identity?.emailField || '') !== (fieldId || '');

  return (
    <div className="rounded-lg p-3 mb-4" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
      <div className="flex items-center gap-1.5 mb-1">
        <Link2 size={14} style={{ color: 'var(--fg-muted)' }} />
        <span className="text-xs font-medium" style={{ color: 'var(--fg)' }}>People table</span>
      </div>
      <p className="text-2xs mb-2" style={{ color: 'var(--fg-muted)' }}>
        Which table holds the people in this workspace, and which column carries the
        e-mail they sign in with. Setting this lets a rule say &ldquo;rows linked to
        me&rdquo; and match on the row itself &mdash; without it, a rule on a link
        field is refused, because a name can be shared and a substring is not a boundary.
      </p>
      <div className="flex flex-wrap items-center gap-1.5">
        <select value={tableId} onChange={(e) => { setTableId(e.target.value); setFieldId(''); }}
          disabled={busy}
          className="px-2 py-1 text-xs rounded-lg border outline-none"
          style={{ borderColor: 'var(--line)', background: 'transparent', color: 'var(--fg)' }}>
          <option value="">Not set &mdash; link rules refused</option>
          {tables.map((t) => <option key={t.id} value={String(t.id)}>{t.title}</option>)}
        </select>
        <select value={fieldId} onChange={(e) => setFieldId(e.target.value)}
          disabled={busy || !tableId}
          className="px-2 py-1 text-xs rounded-lg border outline-none"
          style={{ borderColor: 'var(--line)', background: 'transparent', color: 'var(--fg)' }}>
          <option value="">Pick the e-mail column&hellip;</option>
          {fields.map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}
        </select>
        {dirty && (
          <button type="button" disabled={busy || (!!tableId && !fieldId)}
            onClick={() => onSave(tableId ? { tableId, emailField: fieldId } : { tableId: null })}
            className="px-2 py-1 text-2xs font-medium rounded-lg text-accent-fg disabled:opacity-40"
            style={{ background: ACCENT, border: 'none', cursor: busy ? 'default' : 'pointer' }}>
            Save
          </button>
        )}
      </div>
    </div>
  );
}

export default function RowScopePanel() {
  const [data, setData]   = useState(null);   // {tables, roles, roleLabels}
  const [tables, setTables] = useState([]);
  const [role, setRole]   = useState('');
  const [busy, setBusy]   = useState(false);
  const [err, setErr]     = useState('');
  const [adding, setAdding] = useState(false);
  // Tables the owner has just picked but has not written a condition for yet.
  // They live HERE and not on the server on purpose: an empty rule restricts
  // nothing, and the server refuses to store one (it would show in this list as
  // "a rule exists" while behaving as "no rule" -- the one ambiguity this
  // screen must not have). So an empty row is a draft, visible only to the tab
  // that opened it, until it has something to say.
  const [pending, setPending] = useState([]);

  const load = useCallback(async () => {
    try {
      const r = await apiGet('/api/row-scope');
      setData(r);
      setErr('');
      setRole((cur) => (cur && (r.roles || []).includes(cur) ? cur : (r.roles || [])[0] || ''));
    } catch (e) { setErr(e?.message || 'Failed to load row rules'); }
    try { const t = await getBrTables(); setTables(t?.tables || []); }
    catch { /* the table list only labels rows; a rule still shows by id */ }
  }, []);
  useEffect(() => { load(); }, [load]);

  const labelOf = useCallback(
    (tid) => (tables.find((t) => String(t.id) === String(tid)) || {}).title || ('Table ' + tid),
    [tables]);

  // Rules for the SELECTED role, as [tableId, tree] — the storage is keyed by
  // table, the screen is keyed by role, so this is the one transposition.
  const rows = useMemo(() => {
    if (!data || !role) return [];
    const stored = Object.entries(data.tables || {})
      .filter(([, perRole]) => perRole && Object.prototype.hasOwnProperty.call(perRole, role))
      .map(([tid, perRole]) => [tid, perRole[role]]);
    const have = new Set(stored.map(([tid]) => String(tid)));
    const drafts = pending.filter((tid) => !have.has(String(tid))).map((tid) => [tid, null]);
    return [...stored, ...drafts].sort((a, b) => collatorCompare(labelOf(a[0]), labelOf(b[0])));
  }, [data, role, labelOf, pending]);

  const unruled = useMemo(
    () => tables.filter((t) => !rows.some(([tid]) => String(tid) === String(t.id))),
    [tables, rows]);

  const put = async (tableId, rule) => {
    setBusy(true); setErr('');
    try {
      const res = await apiPut('/api/row-scope/' + tableId, { role, rule });
      setData(res);
      setPending((p) => p.filter((t) => String(t) !== String(tableId)));
      showToast(rule ? 'Row rule saved' : 'Row rule removed', 'success');
    } catch (e) {
      // The 422 from the server's dry run is the useful message here ("this
      // rule compiles to nothing"), so it is shown verbatim rather than
      // replaced with a generic failure.
      const msg = e?.message || 'Save failed';
      setErr(msg); showToast(msg);
    } finally { setBusy(false); }
  };

  const saveIdentity = async (cfg) => {
    setBusy(true); setErr('');
    try {
      const res = await apiPut('/api/row-scope-identity', {
        tableId: cfg.tableId ? Number(cfg.tableId) : null,
        emailField: cfg.emailField || null,
      });
      setData(res);
      showToast(cfg.tableId ? 'People table set' : 'People table cleared', 'success');
    } catch (e) {
      const msg = e?.message || 'Save failed';
      setErr(msg); showToast(msg);
    } finally { setBusy(false); }
  };

  if (err && !data) {
    return <p className="text-xs text-danger">{err}</p>;
  }
  if (!data) {
    return (
      <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--fg-faint)' }}>
        <Loader2 size={14} className="animate-spin" /> Loading&hellip;
      </div>
    );
  }

  const roles = data.roles || [];
  const isStored = (tid) => {
    const perRole = (data.tables || {})[String(tid)];
    return !!(perRole && Object.prototype.hasOwnProperty.call(perRole, role));
  };
  // Removing a DRAFT is a local discard; removing a stored rule is a request.
  // Same button, because to the owner it is the same act.
  const clear = (tid) => {
    if (!isStored(tid)) { setPending((p) => p.filter((t) => String(t) !== String(tid))); return; }
    put(tid, null);
  };

  return (
    <div className="rounded-xl shadow-sm p-5" style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      <div className="flex items-center gap-2 mb-2">
        <EyeOff size={16} style={{ color: ACCENT }} />
        <h2 className="text-sm font-semibold" style={{ color: 'var(--fg)' }}>Row visibility</h2>
      </div>
      <p className="text-xs mb-4" style={{ color: 'var(--fg-muted)' }}>
        Limit which ROWS of a table a role may see. The rule runs on the server and is added to
        every read of that table — the grid, search, exports, PDFs, charts, tiles and the
        linked-record pickers — so nothing in the browser can widen it.
        <strong style={{ fontWeight: 600 }}> A table with no rule here shows every row</strong>; the
        owner is never restricted.
      </p>

      <PeopleTableRow tables={tables} identity={data.identity} onSave={saveIdentity} busy={busy} />

      {roles.length === 0 ? (
        <p className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
          Activate a role above before giving it a row rule.
        </p>
      ) : (
        <>
          <div className="flex flex-wrap gap-1 mb-3">
            {roles.map((r) => (
              <button key={r} type="button" onClick={() => { setRole(r); setAdding(false); setPending([]); }}
                className="px-2.5 py-1 text-2xs font-medium rounded-lg border"
                style={r === role
                  ? { borderColor: ACCENT, color: ACCENT, background: 'var(--accent-bg)', cursor: 'pointer' }
                  : { borderColor: 'var(--line)', color: 'var(--fg-muted)', background: 'transparent', cursor: 'pointer' }}>
                {(data.roleLabels || {})[r] || r}
              </button>
            ))}
          </div>

          {rows.length === 0 ? (
            <p className="text-2xs py-2" style={{ color: 'var(--fg-faint)' }}>
              No row rules for this role — it sees every row of every table it can reach.
            </p>
          ) : (
            <div>
              {rows.map(([tid, rule]) => (
                <RuleRow key={tid} tableId={tid} tableLabel={labelOf(tid)} rule={rule}
                  busy={busy} onSave={put} onClear={clear} />
              ))}
            </div>
          )}

          {adding ? (
            <select autoFocus defaultValue="" disabled={busy}
              onChange={(e) => { if (e.target.value) setPending((p) => [...p, e.target.value]); setAdding(false); }}
              onBlur={() => setAdding(false)}
              className="mt-3 px-2 py-1 text-xs rounded-lg border outline-none"
              style={{ borderColor: 'var(--line)', background: 'transparent', color: 'var(--fg)' }}>
              <option value="" disabled>Pick a table&hellip;</option>
              {unruled.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
            </select>
          ) : (
            <button type="button" onClick={() => setAdding(true)} disabled={busy || unruled.length === 0}
              className="flex items-center gap-1.5 mt-3 px-2.5 py-1.5 text-xs rounded-lg border disabled:opacity-40"
              style={{ borderColor: 'var(--line)', color: 'var(--fg)', background: 'transparent',
                       cursor: busy || unruled.length === 0 ? 'default' : 'pointer' }}>
              <Plus size={14} /> Restrict a table
            </button>
          )}
          {err && <p className="mt-2 text-2xs text-danger">{err}</p>}
        </>
      )}
    </div>
  );
}
