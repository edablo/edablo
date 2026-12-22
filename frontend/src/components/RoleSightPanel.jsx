// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RoleSightPanel.jsx — T2161 pt 4: "what a role sees".
//
// WHY THIS SCREEN EXISTS. The widget boundary (T2147) makes a list's designer
// filter the limit of what a role reads EVERYWHERE — and the first time it was
// measured on a real configuration it did two things nobody had asked for: a
// tile on a shared page cut a whole table for every role without their own
// list, and tables nobody put on a page stayed open. Both were invisible until
// somebody computed a role x table matrix by hand. The owner's decision was to
// hold the rule back until HE can see, for one role or one account, what it
// will do. This is that view; the switch sits on it so the look comes first.
//
// ONE SENTENCE the screen has to make true for the owner: people see
// everywhere what they see in their own lists — on pages and on record cards.
// So every table is shown with the lists that feed it, BY NAME, and a count
// "X of Y". Tiles, charts and pivots are listed apart: they are not lists, they
// count what the lists leave, so a figure that will drop is seen here first.
//
// It is a DRY RUN: the server measures what switching on would do whether the
// switch is on or off (backend/widget_scope_preview.py), counts only.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Eye, Loader2, ChevronRight, ChevronDown, ShieldCheck, ShieldOff, Info } from 'lucide-react';
import { apiGet, apiPut } from '../api/client';
import { showToast } from '../utils/toast';
import { collatorCompare } from '../utils/sortingFns';   // one shared Intl.Collator
import { ACCENT } from '../constants';
import { activeBusinessRoles, roleLabel } from '../utils/roles';

const MODE = {
  whole:  { label: 'Whole table',            hint: 'A list on a page shows this table without a filter.' },
  lists:  { label: 'Rows from lists',        hint: 'Only the rows the lists below show.' },
  cards:  { label: 'Rows from record cards', hint: 'On no page of this role — only rows a record card shows.' },
  none:   { label: 'Closed',                 hint: 'On no list and no record card of this role. A link picker still offers the rows by name.' },
  hidden: { label: 'Hidden for this role',   hint: 'The table access setting hides the whole table.' },
  // T2230: listed so the owner sees the table is shut, not skipped by the measurement.
  unreachable: { label: 'No access',         hint: 'No page, no record card and no link of this role leads to this table.' },
};
const CUT = (t) => t.mode === 'none' || t.mode === 'hidden' || t.mode === 'unreachable'
  || (t.total != null && t.admitted != null && t.admitted < t.total);

const pagePath = (x) => [x.menu, x.pageLabel || x.page].filter(Boolean).join(' › ');

function ListLine({ item }) {
  const notes = [];
  if (item.where === 'page') {
    if (item.addsNothing) notes.push('a condition of its filter no longer works — it adds no rows until it is fixed');
    else if (item.wholeTable) notes.push('its filter no longer matches a field — it shows every row');
    else notes.push(item.filtered ? 'filtered' : 'no filter');
    if (!item.addsNothing && item.dropped > 0) notes.push(item.dropped + (item.dropped === 1 ? ' condition ignored' : ' conditions ignored'));
  } else {
    notes.push(item.kind === 'field' ? 'link field' : 'list');
    if (item.filtered) notes.push('filtered');
    if (!item.usable) notes.push('adds nothing: this role cannot read that card');
  }
  return (
    <li className="text-2xs py-0.5" style={{ color: item.usable === false && item.where === 'card' ? 'var(--fg-faint)' : 'var(--fg-muted)' }}>
      {item.where === 'page'
        ? <><span style={{ color: 'var(--fg)' }}>{pagePath(item)}</span> — {item.title}</>
        : <>Card of <span style={{ color: 'var(--fg)' }}>{item.hostName || ('table ' + item.host)}</span>
            {item.section ? ' › ' + item.section : ''} — {item.field || 'linked records'}</>}
      <span style={{ color: 'var(--fg-faint)' }}> ({notes.join(', ')})</span>
    </li>
  );
}

function TableRow({ t }) {
  const [open, setOpen] = useState(false);
  const Chevron = open ? ChevronDown : ChevronRight;
  const cut = CUT(t);
  const m = MODE[t.mode] || { label: t.mode, hint: '' };
  const fewer = (t.numbers || []).filter((n) => n.admitted < n.total).length;
  return (
    <div className="border-b last:border-b-0" style={{ borderColor: 'var(--line)' }} data-sight-table={t.tableId} data-sight-mode={t.mode}>
      <button type="button" onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 w-full py-2 text-left"
        style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: '8px 0' }}>
        <Chevron size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
        <span className="text-xs font-medium truncate flex-1 min-w-0" style={{ color: 'var(--fg)' }}>
          {t.tableName || ('Table ' + t.tableId)}
        </span>
        {fewer > 0 && (
          <span className="text-2xs whitespace-nowrap" style={{ color: 'var(--warn)' }}>
            {fewer} {fewer === 1 ? 'figure' : 'figures'} will drop
          </span>
        )}
        <span className="text-2xs whitespace-nowrap rounded-full" title={m.hint}
          style={{ padding: '2px 9px', border: '1px solid ' + (cut ? 'var(--warn-line)' : 'var(--line)'),
                   background: cut ? 'var(--warn-bg)' : 'transparent', color: cut ? 'var(--warn)' : 'var(--fg-muted)' }}>
          {m.label}
        </span>
        <span className="text-2xs whitespace-nowrap text-right" data-sight-count
          style={{ minWidth: 84, color: cut ? 'var(--warn)' : 'var(--fg-muted)', fontVariantNumeric: 'tabular-nums' }}>
          {t.error ? 'could not count' : t.total == null ? '—' : `${t.admitted} of ${t.total}`}
        </span>
      </button>
      {open && (
        <div className="pb-3 pl-6">
          <p className="text-2xs mb-1" style={{ color: 'var(--fg-faint)' }}>{m.hint}</p>
          {(t.lists || []).length > 0 && (
            <ul className="mb-2" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {t.lists.map((x, i) => <ListLine key={i} item={x} />)}
            </ul>
          )}
          {(t.numbers || []).length > 0 && (
            <>
              <p className="text-2xs mt-2 mb-0.5" style={{ color: 'var(--fg-faint)' }}>
                Tiles and charts on this table — they count only the rows above:
              </p>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {t.numbers.map((n, i) => (
                  <li key={i} className="text-2xs py-0.5" style={{ color: 'var(--fg-muted)' }} data-sight-number={n.widget}>
                    <span style={{ color: 'var(--fg)' }}>{pagePath(n)}</span> — {n.title}:{' '}
                    <span style={{ color: n.admitted < n.total ? 'var(--warn)' : 'var(--fg-muted)', fontVariantNumeric: 'tabular-nums' }}>
                      counts {n.admitted} of {n.total} {n.total === 1 ? 'record' : 'records'}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  );
}

const NO_USERS = [];   // a stable default: a fresh [] each render would re-run the accounts memo

export default function RoleSightPanel({ users = NO_USERS }) {
  const roles = activeBusinessRoles();
  const [enforced, setEnforced] = useState(null);     // null = not loaded yet
  const [by, setBy] = useState('role');                // 'role' | 'account'
  const [picked, setPicked] = useState([]);            // role slots
  const [login, setLogin] = useState('');
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [onlyCut, setOnlyCut] = useState(false);
  const [confirmOn, setConfirmOn] = useState(false);

  useEffect(() => {
    let live = true;
    apiGet('/api/row-scope-widgets')
      .then((r) => { if (live) setEnforced(!!r?.panelEnforced); })
      .catch((e) => { if (live) setErr(e?.message || 'Failed to load the setting'); });
    return () => { live = false; };
  }, []);

  const accounts = useMemo(
    () => (users || []).filter((u) => u && u.email && !(u.roles || [u.role]).includes('owner'))
      .sort((a, b) => collatorCompare(String(a.name || a.email), String(b.name || b.email))),
    [users]);

  const canShow = by === 'role' ? picked.length > 0 : !!login;
  const show = useCallback(async () => {
    setBusy(true); setErr('');
    try {
      const q = by === 'role' ? 'roles=' + encodeURIComponent(picked.join(',')) : 'login=' + encodeURIComponent(login);
      // Up to a few dozen COUNT queries on the workspace's largest tables.
      const r = await apiGet('/api/row-scope-widgets?' + q, { timeoutMs: 60000 });
      setData(r); setEnforced(!!r?.panelEnforced);
    } catch (e) { setData(null); setErr(e?.message || 'Could not measure'); }
    finally { setBusy(false); }
  }, [by, picked, login]);

  const flip = async (want) => {
    setBusy(true); setErr('');
    try {
      const r = await apiPut('/api/row-scope-widgets', { panel: want });
      setEnforced(!!r?.panelEnforced); setConfirmOn(false);
      showToast(r?.panelEnforced ? 'Lists are now the limit of what each role reads' : 'Switched off — roles read whole tables again', 'success');
    } catch (e) { const msg = e?.message || 'Could not change the setting'; setErr(msg); showToast(msg); }
    finally { setBusy(false); }
  };

  const tables = useMemo(() => data?.tables || [], [data]);
  const shown = onlyCut ? tables.filter(CUT) : tables;
  const tally = useMemo(() => {
    const n = { whole: 0, lists: 0, cards: 0, none: 0, hidden: 0, unreachable: 0 };
    tables.forEach((t) => { if (n[t.mode] != null) n[t.mode] += 1; });
    return n;
  }, [tables]);
  const chip = (active) => (active
    ? { borderColor: ACCENT, color: ACCENT, background: 'var(--accent-bg)', cursor: 'pointer' }
    : { borderColor: 'var(--line)', color: 'var(--fg-muted)', background: 'transparent', cursor: 'pointer' });

  return (
    <div className="rounded-xl shadow-sm p-5" data-role-sight
      style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      <div className="flex items-center gap-2 mb-2">
        <Eye size={16} style={{ color: ACCENT }} />
        <h2 className="text-sm font-semibold" style={{ color: 'var(--fg)' }}>What a role sees</h2>
      </div>
      <p className="text-xs mb-3" style={{ color: 'var(--fg-muted)' }}>
        The rule in one sentence: <strong style={{ fontWeight: 600 }}>people see everywhere what they see in
        their own lists — on pages and on record cards.</strong> Search, exports, links and the assistant
        show the same rows and no more. Tiles and charts are not lists; they count what the lists leave.
        Pick a role or an account to see what that means, table by table, before you switch it on.
      </p>

      {/* The switch. Shown with the look, so the look comes first. */}
      <div className="flex items-start gap-2 rounded-lg p-3 mb-4" data-sight-switch={enforced == null ? 'loading' : enforced ? 'on' : 'off'}
        style={{ border: '1px solid var(--line)', background: 'var(--surface-2, transparent)' }}>
        {enforced
          ? <ShieldCheck size={16} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
          : <ShieldOff size={16} style={{ color: 'var(--fg-faint)', flexShrink: 0, marginTop: 1 }} />}
        <div className="flex-1 min-w-0">
          <p className="text-xs font-medium" style={{ color: 'var(--fg)' }}>
            {enforced == null ? 'Loading…' : enforced ? 'On — each role reads only what its lists show' : 'Off — every role reads whole tables, as before'}
          </p>
          <p className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
            {enforced
              ? 'What you measure below is what people get. The owner is never restricted.'
              : 'Nothing below is in force yet. It shows what switching on would do. The assistant already follows the lists.'}
          </p>
          {confirmOn && (
            <div className="flex items-start gap-2 mt-2 p-2 rounded-lg" style={{ background: 'var(--warn-bg)', border: '1px solid var(--warn-line)' }}>
              <span className="flex-1 text-2xs" style={{ color: 'var(--warn)' }}>
                From now on everyone except the owner reads only the rows their lists show — in the panel,
                in search, in exports and through API tokens. Have you looked at two or three accounts below?
              </span>
              <button type="button" onClick={() => setConfirmOn(false)} className="px-2 py-0.5 text-2xs rounded-lg"
                style={{ color: 'var(--warn)', background: 'transparent', border: 'none', cursor: 'pointer' }}>Cancel</button>
              <button type="button" disabled={busy} onClick={() => flip(true)} data-sight-confirm-on
                className="px-2 py-0.5 text-2xs font-medium rounded-lg text-accent-fg disabled:opacity-40"
                style={{ background: ACCENT, border: 'none', cursor: 'pointer' }}>Switch on</button>
            </div>
          )}
        </div>
        {enforced != null && !confirmOn && (
          <button type="button" disabled={busy} data-sight-toggle
            onClick={() => (enforced ? flip(false) : setConfirmOn(true))}
            className="px-2.5 py-1 text-2xs font-medium rounded-lg border disabled:opacity-40"
            style={{ borderColor: 'var(--line)', color: 'var(--fg)', background: 'transparent', cursor: 'pointer', flexShrink: 0 }}>
            {enforced ? 'Switch off' : 'Switch on…'}
          </button>
        )}
      </div>

      {/* Who to look as */}
      <div className="flex flex-wrap items-center gap-1 mb-2">
        <button type="button" onClick={() => setBy('role')} className="px-2.5 py-1 text-2xs font-medium rounded-lg border" style={chip(by === 'role')}>By role</button>
        <button type="button" onClick={() => setBy('account')} className="px-2.5 py-1 text-2xs font-medium rounded-lg border" style={chip(by === 'account')}>By account</button>
      </div>
      {by === 'role' ? (
        <div className="flex flex-wrap gap-1 mb-3">
          {roles.length === 0 && <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Activate a role above first.</span>}
          {roles.map((r) => (
            <button key={r} type="button" data-sight-role={r}
              onClick={() => setPicked((p) => (p.includes(r) ? p.filter((x) => x !== r) : [...p, r]))}
              className="px-2.5 py-1 text-2xs font-medium rounded-lg border" style={chip(picked.includes(r))}>
              {roleLabel(r)}
            </button>
          ))}
        </div>
      ) : (
        <select value={login} onChange={(e) => setLogin(e.target.value)} data-sight-account
          className="mb-3 px-2 py-1 text-xs rounded-lg border outline-none"
          style={{ borderColor: 'var(--line)', background: 'transparent', color: 'var(--fg)', maxWidth: '100%' }}>
          <option value="">Pick an account…</option>
          {accounts.map((u) => (
            <option key={u.email} value={u.email}>
              {(u.name || u.email) + ' — ' + ((u.roles || [u.role]).filter(Boolean).map(roleLabel).join(', ') || 'no role')}
            </option>
          ))}
        </select>
      )}
      <div className="flex items-center gap-3 mb-3">
        <button type="button" onClick={show} disabled={busy || !canShow} data-sight-show
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg text-accent-fg disabled:opacity-40"
          style={{ background: ACCENT, border: 'none', cursor: busy || !canShow ? 'default' : 'pointer' }}>
          {busy && <Loader2 size={14} className="animate-spin" />} {busy ? 'Measuring…' : 'Show what they see'}
        </button>
        {by === 'role' && picked.length > 1 && (
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Measured as one person holding all {picked.length} roles.</span>
        )}
      </div>
      {by === 'role' && (
        <p className="flex items-start gap-1 text-2xs mb-3" style={{ color: 'var(--fg-faint)' }}>
          <Info size={12} className="shrink-0" style={{ marginTop: 1 }} />
          <span>A role has no name of its own, so a list filtered to &ldquo;the current user&rdquo; counts as empty here. Measure an account to see it for a real person.</span>
        </p>
      )}
      {err && <p className="text-2xs text-danger mb-2">{err}</p>}

      {data && (data.unrestricted ? (
        <p className="text-2xs" style={{ color: 'var(--fg-faint)' }}>This account is an owner or a designer — it is never restricted.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mb-1" data-sight-tally>
            <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>
              {tables.length} tables: {tally.whole} whole, {tally.lists} from lists, {tally.cards} from record cards,{' '}
              {tally.none} closed{tally.hidden ? `, ${tally.hidden} hidden` : ''}, {tally.unreachable} no access
            </span>
            <label className="flex items-center gap-1 text-2xs" style={{ color: 'var(--fg-muted)', cursor: 'pointer' }}>
              <input type="checkbox" checked={onlyCut} onChange={(e) => setOnlyCut(e.target.checked)} />
              Only tables they do not see in full
            </label>
          </div>
          <div>{shown.map((t) => <TableRow key={t.tableId} t={t} />)}</div>
          {shown.length === 0 && <p className="text-2xs py-2" style={{ color: 'var(--fg-faint)' }}>Nothing to show.</p>}
        </>
      ))}
    </div>
  );
}
