// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PickerFilterBody.jsx
// Shared body for picker-field filtering (SingleSelect / MultiSelect / LinkToAnotherRecord):
// 4 pills (any of / none of / empty / not empty) + a multi-select options list.
//
// Single source of truth for the picker user-filter vocabulary. Consumed by BOTH the
// runtime bar (UserDropdownBar -> PickerPopover) and the setup editor
// (widgetConfig/UserFiltersTab -> SortableDropItem "Default condition & value"), so an
// owner-set default and what the end user actually sees are drawn from the SAME operator
// set. Previously the setup used the full getOperators() vocabulary (is exactly / contains
// / ...) which the runtime pills could not represent, so e.g. link_row_is_exactly silently
// collapsed to "any of" for the user. One control keeps both sides in lock-step.
//
// Value contract (bug fix 2026-07-03): SingleSelect/MultiSelect store a comma-
// joined list of option LABELS (backend resolves them to option ids via
// database_selectoption text match). LinkToAnotherRecord instead stores a JSON
// array of {id,label} pairs -- the SAME shape LinkedRecordPicker/ConditionRow
// already use for the ad-hoc Filter button -- because
// filters_sql._build_where_from_br_filters requires real linked-row ids for
// link_row_has/link_row_has_not/link_row_is_exactly (it EXISTS-joins the
// junction table on id; it cannot resolve free-text labels). Before this fix
// the picker stored comma-joined labels for links too, which silently produced
// a no-op WHERE clause (invalid JSON -> ids=[] -> condition dropped): the chip
// looked "selected" but the table stayed unfiltered.

import { useState, useRef, useEffect, useMemo, useContext } from 'react';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { Check } from 'lucide-react';
import { getBrLinkOptionIndex } from '../api/baserow';
import { PageIdContext } from '../context/PageIdContext';   // T868: pageId fallback for the options ctx
import { isReadDraft } from '../state/interfaceView';   // T873: which namespace this page's config was read from
import { brHex, textOnBg } from './table/columnHelpers';
import { useAuth } from '../context/AuthContext';
import { CURRENT_USER, hasUserToken } from '../utils/userTokens';

// T2271: "Me" on a link to the tenant's PEOPLE table (Row visibility > people table, T1762).
// It stores the {{currentUser}} token, not an id: the server turns it into the viewer's own
// row id (row_scope.resolve_identity_leaves, matched on the login e-mail), so one saved
// default ("Mine") is right for every viewer. Exclusive with picked people -- a token and ids
// cannot share one value. Offered only when the link points at the people table.
export const ME_KEY = '__me__';

export const PICKER_UIDT = new Set(['SingleSelect', 'MultiSelect', 'LinkToAnotherRecord']);

export const PICKER_OP_MAP = {
  SingleSelect:        { any_of: 'single_select_is_any_of', none_of: 'single_select_is_none_of', empty: 'empty', not_empty: 'not_empty' },
  MultiSelect:         { any_of: 'multiple_select_has',     none_of: 'multiple_select_has_not',  empty: 'empty', not_empty: 'not_empty' },
  LinkToAnotherRecord: { any_of: 'link_row_has',            none_of: 'link_row_has_not',          empty: 'empty', not_empty: 'not_empty' },
};

// Map a stored condition back to a pill. Operators outside the 4-pill set (is exactly,
// contains, ...) intentionally fall back to "any of" so a legacy/owner default degrades
// gracefully; the first interaction re-normalizes it to a pill-backed condition.
export const COND_TO_PILL = {
  single_select_is_any_of: 'any_of',  single_select_is_none_of: 'none_of',
  multiple_select_has: 'any_of',       multiple_select_has_not: 'none_of',
  link_row_has: 'any_of',             link_row_has_not: 'none_of',
  empty: 'empty', not_empty: 'not_empty',
  equal: 'any_of', contains: 'any_of', contains_not: 'none_of',
};

const PILLS = [
  { id: 'any_of',    label: 'any of' },
  { id: 'none_of',   label: 'none of' },
  { id: 'empty',     label: 'empty' },
  { id: 'not_empty', label: 'not empty' },
];

// Parse a LinkToAnotherRecord filter value (JSON [{id,label}], LinkedRecordPicker
// shape) into a clean list -- tolerant of empty/legacy/malformed input (an older
// build could have written a free-text value here; that just yields []).
function parseLinkValue(v) {
  if (!v) return [];
  try {
    const arr = JSON.parse(v);
    return Array.isArray(arr) ? arr.filter(x => x && x.id != null) : [];
  } catch { return []; }
}

export default function PickerFilterBody({
  fieldUidt, fieldId, options = [], linkRowTableId = null, tableId,
  condition, value, onChange, autoFocus = true,
  // T868: {pageId?, widgetId?, layoutId?, recordWidgetId?, dropId} -- identifies
  // ONE runtime filter-dropdown so the option fetch can carry its designer-set
  // options filter (server reads the filter from STORED config; ids only).
  optionsCtx = null,
}) {
  const isLink   = fieldUidt === 'LinkToAnotherRecord';
  const { user: authUser } = useAuth() || {};
  const personTid = authUser?.person?.tableId ?? null;
  const meOffered = isLink && personTid != null && linkRowTableId != null && String(personTid) === String(linkRowTableId);
  const ctxPageId = useContext(PageIdContext);   // T868: callers on a page canvas need not thread pageId
  const opMap    = PICKER_OP_MAP[fieldUidt] ?? PICKER_OP_MAP.SingleSelect;
  const initPill = COND_TO_PILL[condition] ?? 'any_of';
  const initLinked = isLink ? parseLinkValue(value) : [];
  // Link fields select by id (rename-safe, and the only shape the backend's
  // EXISTS-junction WHERE can use); select fields keep selecting by label text
  // (backend resolves those via database_selectoption).
  const initSel  = isLink
    ? (hasUserToken(value) ? [ME_KEY] : initLinked.map(x => String(x.id)))
    : (value ? value.split(',').map(s => s.trim()).filter(Boolean) : []);
  // Selection snapshot for selected-to-top ordering, frozen at open so toggling a row
  // never reflows the list under the cursor. Same freeze pattern as LinkedRecordPicker.
  const sortSnapRef = useRef(new Set(initSel));

  const [pill,     setPill]     = useState(initPill);
  const [selected, setSelected] = useState(initSel);
  const [search,   setSearch]   = useState('');
  const [opts,     setOpts]     = useState(() => {
    if (isLink) {
      // Seed with the {id,label} pairs already carried in the stored value so a
      // saved selection renders immediately, before the async option fetch
      // resolves (and survives if the row later drops off the candidate list).
      return initLinked.map(x => ({ id: x.id, label: x.label || `#${x.id}`, color: null }));
    }
    return (options ?? []).map(o => typeof o === 'object'
      ? { label: o.title ?? o.label ?? '', color: o.color ?? null }
      : { label: String(o), color: null });
  });
  const [loading,  setLoading]  = useState(false);

  // Link-row fields: fetch every candidate via the shared link-options-index
  // endpoint (same one the Excel importer / ad-hoc LinkedRecordPicker use) --
  // one call, role-gated, honours the field's GLOBAL/LOCAL link picker filter
  // (T101) and "limit rows to view", and returns real {id,label} pairs.
  // T871: refetch when the ctx changes. In the DESIGNER the options filter can
  // be edited while this list is on screen, so the ctx carries a `rev` stamp of
  // the filter -- the server reads the filter from the SAVED config, hence the
  // delay on non-initial runs: it lets the config autosave land first. `rev` is
  // a cache key only; getBrLinkOptionIndex forwards ids and ignores it.
  const ctxKey = optionsCtx ? JSON.stringify(optionsCtx) : '';
  const firstFetch = useRef(true);
  useEffect(() => {
    if (!isLink) return;
    if (!tableId || !fieldId) { setLoading(false); return; }
    setLoading(true);
    // T873: the options fetch must read the SAME page-config namespace the page
    // itself was loaded from, or a designer's unpublished options filter is
    // invisible in the runtime dropdowns until Publish (isReadDraft mirrors the
    // interface-mode pill: design & view-as -> draft, live -> live; the server
    // re-gates via interface_namespace, so this is WYSIWYG only, never access).
    // An explicit caller draft (the config-panel editor) wins over the mirror.
    const _ctx = optionsCtx
      ? { ...(isReadDraft() ? { draft: 1 } : {}), ...optionsCtx, pageId: optionsCtx.pageId ?? ctxPageId ?? undefined }
      : null;   // T868
    const delay = firstFetch.current ? 0 : 900;
    firstFetch.current = false;
    const timer = setTimeout(() => {
    getBrLinkOptionIndex(tableId, fieldId, _ctx)
      .then(rows => {
        const fetched = Array.isArray(rows) ? rows : [];
        const seen = new Set(fetched.map(r => String(r.id)));
        // Keep an already-selected row visible with its last-known label even
        // if it fell out of the candidate list (deleted, or narrowed by a
        // link filter) -- same tombstone principle as elsewhere in the app.
        const missing = initLinked.filter(x => !seen.has(String(x.id)));
        setOpts([
          ...fetched.map(r => ({ id: r.id, label: r.label || `#${r.id}`, color: null })),
          ...missing.map(x => ({ id: x.id, label: x.label || `#${x.id}`, color: null })),
        ]);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
    }, delay);
    return () => clearTimeout(timer);
  }, [ctxKey]); // eslint-disable-line

  // Selection identity: id for links (rename-safe), label text for selects.
  const keyOf = opt => (isLink ? String(opt.id) : opt.label);   // ME_KEY is its own id

  const sortedOpts = useMemo(() => {
    if (!opts.length) return opts;
    const snap  = sortSnapRef.current;
    const alpha = (a, b) => collatorCompare(a.label, b.label);
    return [
      ...opts.filter(o =>  snap.has(keyOf(o))).sort(alpha),
      ...opts.filter(o => !snap.has(keyOf(o))).sort(alpha),
    ];
  }, [opts]); // eslint-disable-line

  const commit = (p, sel) => {
    const cond = opMap[p] ?? opMap.any_of;
    let val;
    if (p === 'empty' || p === 'not_empty') {
      val = '';
    } else if (isLink && sel.includes(ME_KEY)) {
      val = CURRENT_USER;
    } else if (isLink) {
      const byKey = {};
      opts.forEach(o => { byKey[keyOf(o)] = o.label; });
      val = sel.length ? JSON.stringify(sel.map(k => ({ id: Number(k), label: byKey[k] || `#${k}` }))) : '';
    } else {
      val = sel.join(',');
    }
    onChange({ condition: cond, value: val });
  };

  const toggleOpt = optKey => {
    const on = selected.includes(optKey);
    // Me excludes picked people and the other way round (one value carries a token OR ids).
    const next = on ? selected.filter(s => s !== optKey) : optKey === ME_KEY ? [ME_KEY] : [...selected.filter(s => s !== ME_KEY), optKey];
    setSelected(next);
    const p = (pill === 'empty' || pill === 'not_empty') ? 'any_of' : pill;
    if (p !== pill) setPill('any_of');
    commit(p, next);
  };

  const selectPill = p => { setPill(p); commit(p, selected); };
  const clearAll   = () => { setSelected([]); commit('any_of', []); setPill(prev => (prev === 'empty' || prev === 'not_empty') ? 'any_of' : prev); };

  const noValue  = pill === 'empty' || pill === 'not_empty';
  const filtered = sortedOpts.filter(o => o.label.toLowerCase().includes(search.toLowerCase()));
  const selFiltered   = filtered.filter(o =>  sortSnapRef.current.has(keyOf(o)));
  const unselFiltered = filtered.filter(o => !sortSnapRef.current.has(keyOf(o)));

  const renderOpt = opt => {
    const k = keyOf(opt);
    const on = selected.includes(k);
    const hex = brHex(opt.color);
    const txtCol = hex ? textOnBg(hex) : undefined;
    return (
      <button key={k} onClick={() => toggleOpt(k)}
        className="w-full text-left px-3 py-1.5 text-xs flex items-center gap-2 hover:bg-accent-bg transition-colors">
        <span className={on ? 'w-3.5 h-3.5 rounded-lg border flex items-center justify-center shrink-0 bg-accent border-accent' : 'w-3.5 h-3.5 rounded-lg border border-line-2 flex items-center justify-center shrink-0'}>
          {on && <Check size={8} className="text-accent-fg"/>} {/* edablo-lint-allow-icon-size (checkbox glyph, box-fitted) */}
        </span>
        {hex
          ? <span className="truncate max-w-[220px] edablo-chip font-medium text-xs" style={{ background: hex, color: txtCol }}>{opt.label}</span>
          : <span className="truncate">{opt.label}</span>
        }
      </button>
    );
  };

  return (
    <>
      <div className="px-2 pt-2 pb-1 flex items-center gap-1">
        <input autoFocus={autoFocus} value={search} onChange={e => setSearch(e.target.value)}
          placeholder="Find an option..."
          className="flex-1 text-xs px-2 py-1.5 border border-line rounded-lg outline-none focus:border-accent/60"/>
        {selected.length > 0 && !noValue && (
          <button onClick={clearAll} className="text-2xs text-fg-faint hover:text-accent px-1.5 shrink-0">Clear</button>
        )}
      </div>
      <div className={`py-1 max-h-52 overflow-y-auto${noValue ? ' opacity-40 pointer-events-none' : ''}`}>
        {loading && <p className="px-3 py-2 text-xs text-fg-faint">Loading...</p>}
        {!loading && selFiltered.length === 0 && unselFiltered.length === 0 && (
          <p className="px-3 py-2 text-xs text-fg-faint italic">No options</p>
        )}
        {meOffered && !search && renderOpt({ id: ME_KEY, label: 'Me (the person viewing)', color: null })}
        {!loading && selFiltered.map(renderOpt)}
        {!loading && selFiltered.length > 0 && unselFiltered.length > 0 && (
          <div className="border-t border-line my-0.5 mx-2"/>
        )}
        {!loading && unselFiltered.map(renderOpt)}
      </div>
      <div className="flex items-center gap-3 px-3 pb-2 pt-1.5 border-t border-line">
        {PILLS.map(p => (
          <span key={p.id} onClick={() => selectPill(p.id)}
            className={`text-2xs cursor-pointer select-none flex items-center gap-1 ${pill === p.id ? 'text-accent font-semibold' : 'text-fg-faint hover:text-fg-2'}`}>
            {pill === p.id && <span className="w-1.5 h-1.5 rounded-full bg-accent inline-block shrink-0"/>}
            {p.label}
          </span>
        ))}
      </div>
    </>
  );
}
