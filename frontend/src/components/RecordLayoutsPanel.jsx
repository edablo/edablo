// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLayoutsPanel.jsx
// Shared working surface for a table's record-detail LAYOUTS and create-FORMS.
// ONE source of the list + per-item actions (rename / duplicate / delete /
// set-default / Design) + the data load + save, used by TWO
// surfaces:
//   - variant="modal"  -> RecordLayoutsManager (opened from a table widget's
//                          "Manage layouts" via the edablo:open-record-layouts
//                          event). Internal Layouts|Forms tabs + explicit
//                          Save/Cancel with discard-confirm.
//   - variant="inline" -> RawDataPage right panel (Layouts / Forms modes). The
//                          `kind` is driven by the page's Records/Layouts/Forms
//                          switch (no internal tabs); every action persists
//                          immediately (a passive "Saving…/All changes saved"
//                          status, no Save button) so nothing is lost on switch.
//
// The modal persists the whole {_v,tableId,layouts[]} / {forms[]} envelope on
// Save (only dirty collections written); the inline surface PUTs the affected
// collection per action. Both broadcast edablo:record-layouts-changed /
// edablo:record-forms-changed so hosts drop their session cache.
//
// MAX REUSE: useEscapeKey, lucide-react, getRecordLayouts/putRecordLayouts +
// getRecordForms/putRecordForms, RecordLayoutDesigner (forms pass a layoutId
// shim = formId, the only id the Designer reads). No new libs, no mobile/touch.

import { useState, useEffect, useRef, useCallback } from 'react';
import { X, Plus, Trash2, Copy, Pencil, FilePlus, MousePointerClick } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import { getRecordLayouts, putRecordLayouts, getRecordForms, putRecordForms } from '../api/builder';
import { clickLayoutIdOf } from '../utils/recordLayouts';
import { apiGet } from '../api/client';
import AssetUsagesModal from './AssetUsagesModal';
import RecordLayoutDesigner from './RecordLayoutDesigner';
import StandingFormLinkModal from './StandingFormLinkModal';
import { Link2 } from 'lucide-react';
import RecordFormModal from './RecordFormModal';
import { rid, freshSection, freshZone } from '../utils/recordInnerIds';

// T44 S6d/S6e: a fresh sections-mode record layout/form starts with one
// (invisible) root section. New layouts AND forms seed in sections mode; the
// Designer and the form runtime both key off `sections` to pick the sections vs
// legacy flat path.
const newLayoutSection = () => ({
  id: 'sec_' + Math.random().toString(16).slice(2, 10),
  header: { visible: false, title: '', frameStyle: 'border', bgColor: 'none', buttons: [], print: true },
  body: { kind: 'composer', grid: [], widgets: {} },
});

const withFreshInnerIds = (item) => {
  const out = { ...item };
  if (out.headerGrid || out.headerWidgets) {
    const [hg, hw] = freshZone(out.headerGrid, out.headerWidgets);
    out.headerGrid = hg; out.headerWidgets = hw;
  }
  if (Array.isArray(out.sections)) {
    out.sections = out.sections.map(freshSection);   // viewId stays: the copy carries the same tabs (T684)
  } else if (out.grid || out.widgets) {          // legacy flat shape
    const [fg, fw] = freshZone(out.grid, out.widgets);
    out.grid = fg; out.widgets = fw;
  }
  return out;
};

export const KINDS = {
  layouts: {
    idKey: 'layoutId', coll: 'layouts', prefix: 'rl_',
    get: getRecordLayouts, put: putRecordLayouts, changed: 'edablo:record-layouts-changed',
    tab: 'Layouts', addLabel: 'Add layout', namePh: 'Layout name', newName: 'New layout',
    // T927 retired the implicit fallback this line described (there is no side
    // drawer standing in any more), and T1009 named what replaces it: a layout
    // exists first, then it is pinned to the row click.
    empty: 'No layouts yet. Add a layout to design a record view, then pin it to the row click.',
  },
  forms: {
    idKey: 'formId', coll: 'forms', prefix: 'fm_',
    get: getRecordForms, put: putRecordForms, changed: 'edablo:record-forms-changed',
    tab: 'Forms', addLabel: 'Add form', namePh: 'Form name', newName: 'New form',
    empty: 'No forms yet. A form designs how a NEW record is created (and can be attached to a button or a linked +New). Add a form to build one.',
  },
};

// ── Shared per-table data + save state (used by both surfaces) ──────
export function useRecordCollections(tableId) {
  // T897: data[kind] is a THREE-state value -- array (loaded), null (not loaded
  // yet OR failed). loadErr[kind] tells the two nulls apart. It is deliberately
  // NOT collapsed to [] on failure: an empty array is indistinguishable from "the
  // table really has none", and every save below derives the next list from this
  // one, so a collapsed error would be persisted over the real file the moment
  // the user touched anything (the 2026-08-06 wipe, arriving by a second door).
  const [data, setData]     = useState({ layouts: null, forms: null }); // null = loading/failed
  const [loadErr, setLoadErr] = useState({ layouts: null, forms: null });
  // T1009 S3: the table's ROW-CLICK pin -- a root key of the layouts envelope,
  // not an item flag, so it lives beside `data` rather than inside it. null =
  // no pin (the affordance is off); unknown-while-loading is `data.layouts ===
  // null`, which every reader already checks.
  const [clickPin, setClickPin] = useState(null);
  const [dirty, setDirty]   = useState({ layouts: false, forms: false });
  const [saving, setSaving] = useState(false);
  const [err, setErr]       = useState(null);

  // Refs mirror the latest state so save callbacks (and unmount/table-change
  // flushes) never read a stale closure.
  const dataRef  = useRef(data);  dataRef.current  = data;
  const dirtyRef = useRef(dirty); dirtyRef.current = dirty;
  const pinRef   = useRef(clickPin); pinRef.current = clickPin;
  // T1025 S2: the collection revision each list was READ at, refreshed from every
  // successful write. A ref, not state: it must be current inside a save callback
  // and it never renders. null = unknown (a failed load, or a server that does not
  // stamp revisions yet) and the server then treats the write as unverifiable and
  // lets it through, exactly as before this ticket.
  const revRef = useRef({ layouts: null, forms: null });
  const takeRev = (kind, r) => {
    const v = r?._rev ?? r?.rev;
    if (Number.isInteger(v)) revRef.current[kind] = v;
  };
  // The server owns the sentence about WHAT happened; this adds what to do now.
  // The user's edit is deliberately left on screen -- refusing the write must not
  // also throw away the work that prompted it.
  const saveErrText = (e) => (e?.isStaleCollection
    ? `${e.message} Your change is still on screen but was NOT saved -- reopen this table to load the current list, then apply it again.`
    : (e?.message || 'Save failed'));

  useEffect(() => {
    let alive = true;
    setData({ layouts: null, forms: null });
    setLoadErr({ layouts: null, forms: null });
    setDirty({ layouts: false, forms: false });
    setClickPin(null);
    revRef.current = { layouts: null, forms: null };   // T1025 S2: new table, new base
    // A response without the expected array counts as a FAILED load, not an empty
    // one -- same reason as the catch: only a real list may become state.
    // T1082: this hook is the manager's EDIT state, and every save below PUTs the
    // DRAFT with the `_rev` read here as baseRev -- so the read must come from the
    // draft too, whatever namespace the UI is in. Before this, opening the manager
    // in Live / View-As read the live snapshot (rev 2) and every save on a tenant
    // whose draft had moved on (rev 6) was refused as stale_collection.
    const load = (kind) => KINDS[kind].get(tableId, { draft: true })
      .then(r => {
        if (!alive) return;
        const list = r?.[KINDS[kind].coll];
        if (Array.isArray(list)) {
          takeRev(kind, r);
          if (kind === 'layouts') setClickPin(clickLayoutIdOf(r));
          setData(d => ({ ...d, [kind]: list }));
        }
        else setLoadErr(le => ({ ...le, [kind]: 'the server did not return a usable list' }));
      })
      .catch(e => { if (alive) setLoadErr(le => ({ ...le, [kind]: e?.message || 'the request failed' })); });
    load('layouts');
    load('forms');
    return () => { alive = false; };
  }, [tableId]);

  // T897: every mutation path starts from a LOADED list or refuses. `|| []` here
  // is exactly the substitution that makes a failed read look like data.
  const notLoaded = (kind) => {
    setErr('Nothing was saved -- the current list has not loaded yet');
    return false;
  };

  const mutate = useCallback((kind, fn) => {
    if (!Array.isArray(dataRef.current[kind])) return notLoaded(kind);
    setData(d => ({ ...d, [kind]: fn(d[kind]) }));
    setDirty(dd => ({ ...dd, [kind]: true }));
    return true;
  }, []);

  const saveKind = useCallback(async (kind) => {
    const K = KINDS[kind];
    if (!Array.isArray(dataRef.current[kind])) return notLoaded(kind);
    const list = dataRef.current[kind];
    setSaving(true); setErr(null);
    try {
      const r = await K.put(tableId, { [K.coll]: list }, { baseRev: revRef.current[kind] });
      takeRev(kind, r);
      setData(d => ({ ...d, [kind]: Array.isArray(r?.[K.coll]) ? r[K.coll] : d[kind] }));
      setDirty(dd => ({ ...dd, [kind]: false }));
      window.dispatchEvent(new CustomEvent(K.changed, { detail: { tableId } }));
      return true;
    } catch (e) {
      setErr(saveErrText(e));
      return false;
    } finally {
      setSaving(false);
    }
  }, [tableId]);

  const saveAllDirty = useCallback(async () => {
    let ok = true;
    if (dirtyRef.current.layouts) ok = (await saveKind('layouts')) && ok;
    if (dirtyRef.current.forms)   ok = (await saveKind('forms'))   && ok;
    return ok;
  }, [saveKind]);

  // Persist an explicit next-list immediately (inline surface). Race-free: the
  // next list is computed by the caller from dataRef, and the PUT targets the
  // tableId captured here — so there is never any unsaved state to lose on a
  // table/mode switch.
  const persist = useCallback(async (kind, nextList, opts = {}) => {
    const K = KINDS[kind];
    if (!Array.isArray(nextList)) return notLoaded(kind);
    setSaving(true); setErr(null);
    try {
      // T1009 S3: the root row-click pin rides along ONLY when this write is the
      // one CHANGING it. Sending it on every save would be harmless today but
      // makes this client the authority on a key it does not otherwise model --
      // absent means inherit on the server, which is what keeps a rename or a
      // designer autosave from clearing somebody's pin.
      const body = { [K.coll]: nextList, ...(opts.root || {}) };
      // allowEmpty travels ONLY from an explicit delete (see `remove`): the server
      // refuses an emptying whole-envelope write without it (T897).
      const r = await K.put(tableId, body,
                            { allowEmpty: !!opts.allowEmpty, baseRev: revRef.current[kind] });
      takeRev(kind, r);
      // The echo is the only place the pin storage KEPT can be read (the request
      // carries it only on a change), so take it whether or not this was one.
      if (kind === 'layouts' && r && 'clickLayoutId' in r) setClickPin(clickLayoutIdOf(r));
      setData(d => ({ ...d, [kind]: Array.isArray(r?.[K.coll]) ? r[K.coll] : nextList }));
      window.dispatchEvent(new CustomEvent(K.changed, { detail: { tableId } }));
      return true;
    } catch (e) {
      setErr(saveErrText(e));
      return false;
    } finally {
      setSaving(false);
    }
  }, [tableId]);

  // T1009 S3: pin / unpin the layout a ROW CLICK opens. The pin IS the switch --
  // there is no separate "record click on/off" setting, because a toggle that can
  // sit ON with nothing picked is precisely the nagging modal this replaced.
  // Optimistic, then reconciled from the echo; a refused write puts the old value
  // back rather than leaving the UI claiming a pin storage never took.
  const setPin = useCallback(async (layoutId) => {
    const cur = dataRef.current.layouts;
    if (!Array.isArray(cur)) return notLoaded('layouts');
    const prev = pinRef.current;
    const next = layoutId || null;
    setClickPin(next);
    const ok = await persist('layouts', cur, { root: { clickLayoutId: next } });
    if (!ok) setClickPin(prev);
    return ok;
  }, [persist]);

  const mutateSave = useCallback((kind, fn, opts) => {
    const cur = dataRef.current[kind];
    if (!Array.isArray(cur)) return Promise.resolve(notLoaded(kind));
    const next = fn(cur);
    setData(d => ({ ...d, [kind]: next }));
    return persist(kind, next, opts);
  }, [persist]);

  return { data, loadErr, dirty, saving, err, mutate, mutateSave, saveKind, saveAllDirty, dirtyRef,
           clickPin, setPin };
}

// T944: one confirm line per usage -- same reading order as ConfigRow's
// breadcrumb (page: sidebar path; table-bound sources: table + item), with the
// in-item locations ("Section › Widget") appended.
function usageLine(u) {
  const head = u.source === 'page'
    ? (u.in_menu === false
        ? `${u.label} (not in the menu)`
        : ([u.section, u.subsection].filter(Boolean).join(' › ') || u.label))
    : [u.table_name || (u.table_id != null ? `Table ${u.table_id}` : ''), u.label]
        .filter(Boolean).join(' · ');
  const locs = Array.isArray(u.locations) ? u.locations.filter(Boolean) : [];
  const pages = Array.isArray(u.rendered_on) ? u.rendered_on.filter(Boolean) : [];
  const on = pages.length
    ? ` (on: ${pages.slice(0, 3).join(', ')}${pages.length > 3 ? ` +${pages.length - 3} more` : ''})`
    : '';
  return [head, ...locs].filter(Boolean).join(' › ') + on;
}

// ── One collection item row (rename / roles / use / design / dup / del) ──
function ItemRow({ item, namePh, usage, onShowUsage, onRename, onDuplicate, onDelete, onDesign, onUse, onShare, pinned = false, onTogglePin = null }) {
  const [name, setName] = useState(item.name || '');
  const [armed, setArmed] = useState(false); // 2-click delete
  const dirty = useRef(false);
  useEffect(() => { if (!dirty.current) setName(item.name || ''); }, [item.name]);
  const commit = () => {
    dirty.current = false;
    const v = name.trim();
    if (v && v !== (item.name || '')) onRename(v);
    else if (!v) setName(item.name || '');
  };
  return (
    <div className='flex items-center gap-1.5 px-2 py-1.5 rounded-lg border border-line bg-surface hover:bg-canvas'>
      <input value={name}
        onChange={e => { dirty.current = true; setName(e.target.value); }}
        onBlur={commit}
        // T1025: Enter BLURS and lets onBlur commit -- it must not commit itself.
        // Committing here and then blurring fired the rename TWICE: at the second
        // call `item.name` still held the old value (the parent only updates when
        // the PUT returns), so the guard `v !== item.name` was still true. Both
        // writes carried the SAME baseRev, and the collection guard refused the
        // redundant one -- measured on the layouts list, 6 renames out of 6 sent
        // two identical PUTs and one came back 409, telling a single-tab user
        // that "someone saved these layouts after you loaded them". The forms
        // list sent the same pair and only escaped because its second write
        // happened to leave after the first response had bumped the revision.
        onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }}
        className='flex-1 min-w-0 text-sm px-2 py-1 rounded-lg border border-transparent hover:border-line focus:border-accent focus:outline-none bg-transparent text-fg'
        placeholder={namePh} />
      {usage && usage.count > 0 && (
        // T944: where-used badge. Rendered ONLY when usages are known and
        // non-zero -- a failed/pending fetch shows nothing rather than a
        // confident "unused" (a failed read is UNKNOWN, not empty; T897).
        <button onClick={onShowUsage} title='Where this is used'
          className='shrink-0 text-2xs px-1.5 py-0.5 rounded-full border border-line text-fg-muted hover:text-accent hover:border-accent whitespace-nowrap'>
          used in {usage.count}
        </button>
      )}
      {usage?.shared_id && !(usage.count > 0) && (
        // Sentinel id with nothing attributable to this table: keep a way in
        // to the explanation, otherwise the missing badge looks arbitrary.
        <button onClick={onShowUsage} title='Why there is no usage count'
          className='shrink-0 text-2xs px-1.5 py-0.5 rounded-full border border-dashed border-line text-fg-faint hover:text-accent hover:border-accent whitespace-nowrap'>
          default
        </button>
      )}
      {onTogglePin && (
        // T1009 S3: the ROW-CLICK pin. One layout per table, at most -- clicking
        // the pinned entry again clears it and the row-click affordance goes with
        // it (no expand icon, no "Open record" in the row menu). Rendered in BOTH
        // states so the row does not change width when it is picked, and so the
        // control is discoverable on a table that has no pin at all.
        <button onClick={onTogglePin}
          title={pinned
            ? 'Rows open this layout when clicked — click to turn row click off'
            : 'Open this layout when a row is clicked'}
          aria-pressed={pinned}
          className={'flex items-center justify-center w-7 h-7 rounded-lg hover:bg-surface-2 '
            + (pinned ? 'text-accent' : 'text-fg-faint hover:text-accent')}>
          <MousePointerClick size={14} />
        </button>
      )}
      {onUse && <button onClick={onUse} title='Create a record with this form'
        className='flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-green-600 hover:bg-surface-2'><FilePlus size={14} /></button>}
      {onShare && <button onClick={onShare} title='Public link'
        className='flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-accent hover:bg-surface-2'><Link2 size={14} /></button>}
      <button onClick={onDesign} title='Design'
        className='flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-accent hover:bg-surface-2'><Pencil size={14} /></button>
      <button onClick={onDuplicate} title='Duplicate'
        className='flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2'><Copy size={14} /></button>
      <button onClick={() => { if (armed) onDelete(); else setArmed(true); }}
        onMouseLeave={() => setArmed(false)}
        title={armed ? 'Click again to delete' : 'Delete'}
        className={'flex items-center justify-center w-7 h-7 rounded-lg ' + (armed ? 'text-white bg-red-500' : 'text-fg-faint hover:text-red-500 hover:bg-surface-2')}><Trash2 size={14} /></button>
    </div>
  );
}

// ── Shared working surface ──────────────────────────────────────────
export default function RecordLayoutsPanel({
  variant = 'inline',
  tableId, tableName = null,
  kind: kindProp = null,        // inline: driven by the page mode switch
  initialKind = null,           // modal: which tab opens first
  initialDesignId = null,       // auto-open the Designer for this id
  initialRevealSectionId = null, // T944: section inside THAT design to expand + scroll to (T248)
  onClose,                      // modal only
}) {
  const isModal = variant === 'modal';
  const [tabKind, setTabKind] = useState(initialKind && KINDS[initialKind] ? initialKind : 'layouts');
  const kind = isModal ? tabKind : (kindProp && KINDS[kindProp] ? kindProp : 'layouts');

  const { data, loadErr, dirty, saving, err, mutateSave, clickPin, setPin } = useRecordCollections(tableId);
  // Every edit — designer changes AND list ops (add / rename / duplicate /
  // remove) — persists immediately to the draft namespace; there is no explicit
  // Save in either surface. End-users keep seeing live until the owner Publishes.
  const mutate = mutateSave;
  const [designingId, setDesigningId] = useState(null);
  const [sharingId, setSharingId] = useState(null);   // T851: standing form link modal
  const [usingId, setUsingId] = useState(null);
  const [usageId, setUsageId] = useState(null);       // T944: where-used drill-in

  // T944: where-used ("used in N") for every layout/form of this table, one
  // fetch per table. Unknown (still loading / failed / non-designer 403) stays
  // null: badges absent and the delete confirm falls back to today's plain
  // two-click -- a failed read is UNKNOWN, never "confidently unused" (T897).
  const [assetUsages, setAssetUsages] = useState(null);
  useEffect(() => {
    let alive = true;
    setAssetUsages(null);
    if (!tableId) return () => { alive = false; };
    apiGet(`/api/raw/tables/${tableId}/assets/usages`)
      .then(r => { if (alive && r && typeof r.assets === 'object') setAssetUsages(r.assets); })
      .catch(() => {});
    return () => { alive = false; };
  }, [tableId]);

  // Auto-open the Designer once the target collection has loaded.
  const _autoOpenedRef = useRef(false);
  useEffect(() => {
    if (_autoOpenedRef.current || !initialDesignId) return;
    const k = (initialKind && KINDS[initialKind]) ? initialKind : 'layouts';
    const list = data[k];
    if (Array.isArray(list) && list.some((it) => it[KINDS[k].idKey] === initialDesignId)) {
      _autoOpenedRef.current = true;
      if (isModal) setTabKind(k);
      setDesigningId(initialDesignId);
    }
  }, [data, initialDesignId, initialKind, isModal]);

  const K = KINDS[kind];
  const items = data[kind];
  const idOf = (it) => it[K.idKey];

  // T925: naming is part of creating. This used to append an item called "New
  // layout" / "New form" on click and leave naming to the row's rename input, so
  // a stray click left a junk-named artifact in a collection end-user panels
  // read -- and since T910 the "+ New form" picker entry makes this a normal way
  // in, not a rare one. `adding` holds the pending name; nothing is written
  // until it is confirmed non-empty.
  const [adding, setAdding] = useState(false);
  const [addName, setAddName] = useState('');
  const cancelAdd = () => { setAdding(false); setAddName(''); };
  const commitAdd = () => {
    const name = addName.trim();
    if (!name) return;
    mutate(kind, ls => [...ls,
      { [K.idKey]: rid(K.prefix), name, sections: [newLayoutSection()], headerGrid: [], headerWidgets: {} }]);
    cancelAdd();
  };
  const rename = (id, name) => mutate(kind, ls => ls.map(l => idOf(l) === id ? { ...l, name } : l));
  const duplicate = (id) => mutate(kind, ls => {
    const src = ls.find(l => idOf(l) === id); if (!src) return ls;
    const copy = { ...withFreshInnerIds(JSON.parse(JSON.stringify(src))),
      [K.idKey]: rid(K.prefix), name: (src.name || 'Item') + ' copy', default: false };
    const at = ls.findIndex(l => idOf(l) === id);
    const nl = [...ls]; nl.splice(at + 1, 0, copy); return nl;
  });
  // The one path allowed to end at an empty collection: the user deleting items.
  // T944: a pinned item never deletes silently -- the confirm names the places
  // (page › section › widget). Unknown usages keep the plain two-click delete.
  const remove = (id) => {
    const u = assetUsages ? assetUsages[id] : null;
    const noun = kind === 'forms' ? 'form' : 'layout';
    if (u && u.count > 0) {
      const lines = (u.usages || []).slice(0, 8).map(x => '\u2022 ' + usageLine(x));
      if (u.count > 8) lines.push(`\u2026and ${u.count - 8} more`);
      // Sentinel id: the places listed are the ones whose widget shows THIS
      // table, so they are exactly what breaks -- but say it is the default,
      // since nothing re-picks it automatically (T927).
      const defNote = u.shared_id
        ? `\n\n(This is the table's default ${noun}; the places listed are the widgets showing this table.)`
        : '';
      const ok = window.confirm(
        `This ${noun} is used in ${u.count} place${u.count === 1 ? '' : 's'}:\n`
        + lines.join('\n')
        + defNote
        + `\n\nDelete anyway? Those pins will stop opening anything until re-picked in setup.`);
      if (!ok) return;
    }
    mutate(kind, ls => ls.filter(l => idOf(l) !== id), { allowEmpty: true });
  };
  const applyDesign = (id, p) => {
    // Designer autosaves: persist straight to the draft namespace (mutateSave =
    // immediate, race-free) and DO NOT close — closing is the Close button's job.
    // End-users keep seeing live until the owner hits Publish (draft -> live).
    mutateSave(kind, ls => ls.map(l => idOf(l) === id ? { ...l, ...p } : l));
  };

  // T746: the item name input is `flex-1` in a row that also carries the role
  // badges + action icons, so at the old 560px default it collapsed to ~110px
  // and longer layout names were unreadable while editing. Wider default +
  // corner resize (shared hook) instead of resizing the input itself -- CSS
  // `resize` is a no-op on <input>.
  const { boxRef: modalRef, sizeStyle, startResize } = useModalResize({ minW: 420, minH: 260 });

  const anyDirty = dirty.layouts || dirty.forms;
  const tryClose = useCallback(() => {
    if (anyDirty && !window.confirm('Discard unsaved changes?')) return;
    onClose?.();
  }, [anyDirty, onClose]);
  useEscapeKey(tryClose, isModal);

  // Shared list block (loading / empty / items + add).
  const list = (
    <>
      {items === null ? (
        <p className={'text-xs italic px-1 py-6 text-center ' + (loadErr[kind] ? 'text-red-500' : 'text-fg-faint')}>
          {loadErr[kind]
            ? `Could not load the ${K.tab.toLowerCase()} \u2014 ${loadErr[kind]}. Nothing can be saved until it loads; reload the page.`
            : 'Loading...'}
        </p>
      ) : items.length === 0 ? (
        <p className='text-xs text-fg-faint italic px-1 py-6 text-center'>{K.empty}</p>
      ) : (
        items.map(l => (
          <ItemRow key={idOf(l)} item={l} namePh={K.namePh}
            usage={assetUsages ? assetUsages[idOf(l)] : null}
            onShowUsage={() => setUsageId(idOf(l))}
            onRename={(n) => rename(idOf(l), n)}
            onDuplicate={() => duplicate(idOf(l))}
            onDesign={() => setDesigningId(idOf(l))}
            onUse={kind === 'forms' ? () => setUsingId(idOf(l)) : undefined}
            onShare={kind === 'forms' ? () => setSharingId(idOf(l)) : undefined}
            pinned={kind === 'layouts' && clickPin === idOf(l)}
            onTogglePin={kind === 'layouts' ? () => setPin(clickPin === idOf(l) ? null : idOf(l)) : null}
            onDelete={() => remove(idOf(l))} />
        ))
      )}
      {sharingId != null && (
        <StandingFormLinkModal tableId={tableId} formId={sharingId}
          formName={(data.forms || []).find(f => f.formId === sharingId)?.name || ''}
          onClose={() => setSharingId(null)} />
      )}
      {items !== null && (adding ? (
        <div className='flex items-center gap-1.5 px-1.5 py-1.5'>
          <input autoFocus value={addName} onChange={e => setAddName(e.target.value)}
            // T925: stopPropagation is what makes Escape mean "drop this name"
            // instead of "close the manager". The modal registers
            // useEscapeKey(tryClose) on a DOCUMENT listener, and this input never
            // blocked the key from reaching it -- so both fired and the whole
            // manager closed while Cancel, one button away, only dropped the name.
            // Scoped to this branch on purpose: Escape with no pending name still
            // closes the manager, which is what every other modal does.
            onKeyDown={e => { if (e.key === 'Enter') commitAdd(); else if (e.key === 'Escape') { e.stopPropagation(); cancelAdd(); } }}
            placeholder={K.namePh}
            className='flex-1 text-xs px-2 py-1 rounded-lg border border-line bg-surface text-fg focus:outline-none focus:border-accent' />
          <button onClick={commitAdd} disabled={!addName.trim()}
            className='text-xs px-2 py-1 rounded-lg border border-line text-accent hover:bg-surface-2 disabled:opacity-40 disabled:hover:bg-transparent'>Add</button>
          <button onClick={cancelAdd} className='text-xs px-2 py-1 rounded-lg border border-line text-fg-muted hover:bg-surface-2'>Cancel</button>
        </div>
      ) : (
        <button onClick={() => setAdding(true)} className='flex items-center gap-1.5 text-xs text-accent hover:text-accent-strong px-1.5 py-1.5'>
          <Plus size={14} /> {K.addLabel}
        </button>
      ))}
      {kind === 'layouts' && Array.isArray(items) && items.length > 0 && (
        // T1009 S3: the pin has no other surface, so its state is spelled out
        // here rather than left to be inferred from one highlighted icon. Says
        // what a row click does TODAY, including when the answer is "nothing" --
        // that is a deliberate setting, not a gap waiting to be filled.
        <p className='flex items-start gap-1.5 text-2xs text-fg-faint px-1.5 pt-1'>
          <MousePointerClick size={12} className='shrink-0 mt-0.5' />
          <span>
            {clickPin
              ? <>Clicking a row opens <span className='text-fg-muted'>{
                  (items.find(l => l[K.idKey] === clickPin) || {}).name || clickPin
                }</span> — everywhere this table is opened without a widget behind it (Raw Data, search, links).</>
              : 'No layout opens on row click. Pick one with the pointer icon to switch it on.'}
          </span>
        </p>
      )}
    </>
  );

  // Designer + form-create modals, rendered for both surfaces.
  const overlays = (
    <>
      {designingId && (() => {
        const dl = (items || []).find(l => idOf(l) === designingId);
        if (!dl) return null;
        const shim = kind === 'forms' ? { ...dl, layoutId: dl.formId } : dl;
        // T944: the reveal target only rides with the design it was addressed
        // to -- a manually opened designer for another item must not chase a
        // foreign section id (T248 fail-opens on a miss anyway; this keeps the
        // intent explicit).
        const reveal = designingId === initialDesignId ? initialRevealSectionId : null;
        return (
          <RecordLayoutDesigner tableId={tableId} tableName={tableName} layout={shim} initialSectionId={reveal} onApply={applyDesign} onClose={() => setDesigningId(null)} isForm={kind === 'forms'} autoSave />
        );
      })()}
      {usingId && (() => {
        const fm = (data.forms || []).find(f => f.formId === usingId);
        if (!fm) return null;
        // T1639: this preview creates a REAL row -> Raw Data's own '__raw' sentinel (re-checked server-side), not a new one.
        return <RecordFormModal tableId={tableId} tableName={tableName} form={fm} pageId="__raw" widgetId="__raw" onClose={() => setUsingId(null)} onCreated={() => setUsingId(null)} />;
      })()}
      {usageId != null && (() => {
        // T944: drill-in list of everything pinning this item. The section-id
        // -> title map comes from the item itself (a layout pin can name one of
        // ITS OWN sections via recordSectionId); forms carry none.
        const it = (items || []).find(l => idOf(l) === usageId);
        const u = assetUsages ? assetUsages[usageId] : null;
        if (!it || !u) return null;
        const secTitles = {};
        for (const s of (it.sections || [])) {
          if (s && s.id) secTitles[s.id] = (s.header && s.header.title) || s.id;
        }
        return <AssetUsagesModal assetName={it.name || usageId}
          kindLabel={kind === 'forms' ? 'form' : 'record layout'}
          usages={u.usages} shared={u.shared_id || null}
          unattributed={u.unattributed || 0} sectionTitles={secTitles}
          onClose={() => setUsageId(null)} />;
      })()}
    </>
  );

  if (isModal) {
    return (
      <>
        <div className='fixed inset-0 z-[70] flex items-center justify-center'>
          <div className='absolute inset-0 bg-backdrop' onMouseDown={e => { if (e.target === e.currentTarget) tryClose(); }} />
          <div ref={modalRef}
               className='relative bg-popover rounded-2xl shadow-modal flex flex-col overflow-hidden'
               style={sizeStyle || { width: 'min(720px, var(--overlay-max-w))', maxHeight: '80vh' }}>
            <div className='flex items-center gap-2 px-5 py-3.5 border-b border-line shrink-0'>
              <h2 className='text-sm font-semibold text-fg flex-1 truncate'>
                Record layouts and forms{tableName ? ' - ' + tableName : ''}
              </h2>
              <button onClick={tryClose} aria-label='Close' className='p-1.5 rounded-lg hover:bg-surface-2 text-fg-muted'><X size={16} /></button>
            </div>
            <div className='flex items-center gap-1 px-4 pt-3 shrink-0'>
              {['layouts', 'forms'].map(k => (
                <button key={k} onClick={() => { setTabKind(k); setDesigningId(null); cancelAdd(); }}
                  className={'text-xs px-3 py-1.5 rounded-t-lg border-b-2 transition-colors ' + (kind === k ? 'border-accent text-accent font-medium' : 'border-transparent text-fg-muted hover:text-fg')}>
                  {KINDS[k].tab}{dirty[k] ? ' \u2022' : ''}
                </button>
              ))}
            </div>
            <div className='flex-1 overflow-y-auto p-4 space-y-2'>
              {list}
            </div>
            <div className='flex items-center gap-2 px-5 py-3 border-t border-line shrink-0'>
              <span className='flex-1 truncate text-xs'>
                {err ? <span className='text-red-500'>{err}</span>
                     : <span className='text-fg-faint'>{saving ? 'Saving…' : 'All changes saved'}</span>}
              </span>
              <button onClick={onClose} className='px-3 py-1.5 text-xs rounded-lg text-fg-muted hover:bg-surface-2'>Close</button>
            </div>
            <ResizeHandle onPointerDown={startResize} />
          </div>
        </div>
        {overlays}
      </>
    );
  }

  // Inline (RawDataPage): bare panel that persists every action immediately
  // (passive status, no Save button). Stays in place — no close, no discard.
  return (
    <>
      <div className='h-full flex flex-col bg-surface rounded-xl shadow-sm overflow-hidden'>
        <div className='flex items-center gap-2 px-4 py-2 border-b border-line shrink-0'>
          <span className='text-xs font-semibold text-fg-2 flex-1'>
            {K.tab}{tableName ? ' — ' + tableName : ''}
          </span>
          {err
            ? <span className='text-xs text-red-500 truncate max-w-[60%]'>{err}</span>
            : <span className='text-xs text-fg-faint'>{saving ? 'Saving…' : 'All changes saved'}</span>}
        </div>
        <div className='flex-1 overflow-y-auto p-4 space-y-2'>
          {list}
        </div>
      </div>
      {overlays}
    </>
  );
}
