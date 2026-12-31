// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/oferty/LinkedRecordPicker.jsx
// Dropdown picker for linked record fields.
// Uses createPortal + fixed positioning to avoid overflow clipping.
// AbortController cancels in-flight requests on new search / unmount.
import { Check, ChevronDown, Link2Off, List, LayoutGrid, Link2, Plus, Sparkles } from 'lucide-react';
import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import { useTranslation } from 'react-i18next';
import SmartPortal from "./SmartPortal";
import MiniatureCard from "./MiniatureCard";
import useLinkedMiniatures from "../hooks/useLinkedMiniatures";
import useEscapeKey from "../hooks/useEscapeKey";
import useModalResize, { ResizeHandle } from "../hooks/useModalResize";
import { useVirtualizer } from "@tanstack/react-virtual";
import { cellBox, CELL_INSET_Y, isCursorOnlyClick } from "./table/tableHelpers";
// T991: the candidate index is cached, single-flighted and scoped PER COLUMN in
// one module, so N visible rows of a linked column no longer mean N identical
// fetches. The picker just asks for its list.
import { loadLinkIndex, peekLinkIndex, dropLinkIndexCache } from "../api/linkOptionsIndex";
import { MAX_IDS } from "../api/baserow";
import { isScrolling } from "../state/scrollActivity";
import { fold } from "../utils/textFold";

// Resizable popover: persist the user's chosen picker size globally (one key,
// applies to every link field). localStorage so it survives reloads. Min clamp
// keeps it usable; max is computed live from the viewport at drag time.
const _SIZE_KEY = 'edablo.lrp.size';
const LRP_MIN_W = 260, LRP_MIN_H = 200;
function loadPickerSize() {
  try {
    const v = JSON.parse(localStorage.getItem(_SIZE_KEY) || 'null');
    if (v && typeof v.w === 'number' && typeof v.h === 'number') return v;
  } catch {}
  return null;
}
function savePickerSize(s) {
  try { localStorage.setItem(_SIZE_KEY, JSON.stringify({ w: Math.round(s.w), h: Math.round(s.h) })); } catch {}
}

// Linked section (multi only): the already-linked records live in a collapsible
// region at the TOP of the picker, so the current selection is visible in ONE place
// while linking (previously it was only readable as truncated "+N more" cell chips).
// Auto-collapse past a threshold so a huge selection (e.g. 200 links) doesn't bury
// the candidate list; once the user toggles it by hand, that choice is remembered
// per session (tab) via sessionStorage.
const LINKED_COLLAPSE_THRESHOLD = 8;
const _LINKED_OPEN_KEY = 'edablo.lrp.linkedOpen';
function loadLinkedPref() {
  try { const v = sessionStorage.getItem(_LINKED_OPEN_KEY); return v === null ? null : v === '1'; } catch { return null; }
}
function saveLinkedPref(open) {
  try { sessionStorage.setItem(_LINKED_OPEN_KEY, open ? '1' : '0'); } catch {}
}

// T1988: virtualizer size cache keyed by RECORD, not by position. With the default
// index key, narrowing the search moves a surviving row (same React key -> same DOM
// node) to a lower index; if its own height is unchanged neither the ref callback
// nor the ResizeObserver fires, so the new index keeps the size of whoever sat there
// before and the next row overlaps it (seen on the "Matched in other fields" divider
// row). Same pattern as TableBody.
const keyByRecord = (list, prefix) => (idx) => { const o = list[idx]; return o ? prefix + String(o.id) : idx; };

// T2139: a link into a table the caller's role may not see arrives from the
// server as ONE value-less marker ({id:null, value:"No access", noAccess:true}).
// No record name, no id -- so nothing to open, nothing to edit, nothing to pick
// (the picker's own option list would be refused for that table anyway). Checked
// here, in front of the picker, because every link surface mounts this component:
// grid cell, record-detail field, linked view, form.
export default function LinkedRecordPickerGate(props) {
  const { t } = useTranslation('table');
  const links = props.currentLinks || [];
  if (links.length && links.some(l => l && l.id == null)) {
    return (
      <div data-no-access title={t('controls.noAccessTitle')}
           className="text-xs text-fg-faint italic px-1.5 py-0.5 select-none" style={{ cursor: 'default' }}>
        {t('controls.noAccess')}
      </div>
    );
  }
  return <LinkedRecordPicker {...props} />;
}

// T1936: a "+ new" has no widget to name inside a form, so the submit names the
// link FIELD it came from and is judged by it (add_linked_gate.py).
// T2332: plus the PLACEMENT (ids only), so the server applies this placement's
// own "+ New" override from ITS copy of the config (T2334: viewId names the table view).
function viaLinkOf(brTableId, brFieldId, placement) {
  return (brTableId != null && brFieldId != null)
    ? { tableId: brTableId, fieldId: brFieldId, placement }
    : null;
}
function LinkedRecordPicker({ currentLinks = [], field, brTableId, brFieldId, multi = false, onSave, rowPx, allowAddLinked = false, linkTableId = null, addLinkedFormId = null, miniatureConfig = null, linkDisplayDefault = 'list', pageId = null, widgetId = null, viewId = null, layoutId = null, recordWidgetId = null, formId = null, draft = 0, parentRowId = null, ctxValues = null, triggerMode = 'field', addLabel = 'Link', isRowHovered = null, aiSuggest = false }) {
  const { t } = useTranslation('table'); const [open,    setOpen]   = useState(false);
  // T1259 S1: the designer's "Link picker" setting is a DEFAULT, and a default
  // has to be re-read at every OPENING -- not frozen at mount. It used to live
  // only in this state's initializer, and nothing ever re-derived it (the two
  // Browse buttons are the sole writers), so a designer flipping the setting
  // with the widget already mounted, or a linkTableId that resolves after mount
  // (schemaMap arrives async), kept opening the OLD shape until a full reload:
  // the panel said Cards, the picker showed List. The in-dialog toggle still
  // switches ad hoc -- for that opening.
  const defaultBrowse = () => (linkDisplayDefault === 'miniatures' && linkTableId) ? 'miniatures' : 'list';
  const [browse,  setBrowse] = useState(defaultBrowse);
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [search,  setSearch]  = useState("");
  const [pending, setPending] = useState(new Set());
  // Resizable popover: default width mirrors the initial browse mode (miniatures
  // wider); once the user drags the corner grip, the size persists globally.
  // T855: shared grip + shared drag (pointer events -> works on touch).
  // `centered: false` -- the popover hangs under its trigger, so it grows
  // right/down only; caps are read at drag time, straight off the viewport.
  // T995: off the VISUAL viewport. The search field autofocuses, so on a phone
  // the keyboard is up by the time anyone reaches for the grip, and innerHeight
  // still counts the strip the keyboard covers.
  const { boxRef: dropRef, size, startResize } = useModalResize({
    minW: LRP_MIN_W, minH: LRP_MIN_H, centered: false,
    maxW: () => Math.min((window.visualViewport?.width ?? window.innerWidth) - 16, 920),
    maxH: () => (window.visualViewport?.height ?? window.innerHeight) - 16,
    initial: () => loadPickerSize() ?? {
      w: (linkDisplayDefault === 'miniatures' && linkTableId) ? 460 : 360,
      h: 380,
    },
    onCommit: savePickerSize,
  });
  // Linked section open/collapsed. Default derives from the current link count
  // (small selection -> open); an explicit user toggle overrides and persists per tab.
  const [linkedOpen, setLinkedOpen] = useState(() => {
    const pref = loadLinkedPref();
    return pref !== null ? pref : currentLinks.length <= LINKED_COLLAPSE_THRESHOLD;
  });
  const toggleLinked = () => setLinkedOpen(o => { const n = !o; saveLinkedPref(n); return n; });
  // T74: AI parametric suggest (opt-in per widget, server re-checks the toggle).
  // Fires only when the LOCAL index search finds nothing -- the zero-cost signal
  // that substring matching failed; the endpoint's own exact path may still hit
  // literal parameter matches ("M6 40" -> "M6x40") with no LLM involved.
  const [ai, setAi] = useState({ status: 'idle', exact: [], suggestions: [], forQuery: '' });

  const containerRef = useRef(null);
  const debRef       = useRef(null);
  // T991: the index request is shared between rows now, so a single component
  // must not abort it on unmount -- it guards its own setState instead. `loadGen`
  // makes a late answer to a superseded request harmless.
  const mountedRef   = useRef(true);
  const loadGenRef   = useRef(0);
  const scrollRef    = useRef(null);
  const linkedScrollRef = useRef(null);
  const aiAbortRef   = useRef(null);
  const aiDebRef     = useRef(null);
  const prefetchTimerRef = useRef(null);

  const currentIds   = new Set(currentLinks.map(l => l.id));
  const keepKey      = currentLinks.map(l => l.id).filter(v => v != null).slice(0, MAX_IDS).join(",");  // already-linked ids kept visible even outside the developer filter
  // T253: source-record context for a DYNAMIC picker filter when the host record
  // is still being COMPOSED (create form -- no row id yet, so `parentRowId` is
  // null and the server has no row to resolve the filter against). Same contract
  // the minimal FilterControl picker already used: {field_<n>: value}, trusted
  // only for the ids the owner's filter references, never widening the candidate
  // set. Serialised ONCE so it doubles as a stable cache-key part and dep.
  const ctxSer       = (ctxValues && Object.keys(ctxValues).length) ? JSON.stringify(ctxValues) : '';

  const loadIndex = useCallback(async () => {
    // T99: fetch the FULL candidate set once (id+label+search); the search box then
    // filters locally (instant), no server round-trip per keystroke. The server still
    // enforces the same view / developer link-filter / keep visibility -- the client
    // only passes identifiers, never the filter itself.
    // T111-S3a / T253: rowId (saved host record) and ctx (a record still being
    // composed in a create form) are what a DYNAMIC filter resolves against. They
    // go to the module, which sends them only while they can change the answer.
    const req = {
      field, brTableId, brFieldId, linkTableId,   // T2532: linkTableId = whose edits make the list old
      pageId, widgetId, layoutId, recordWidgetId, formId, draft,
      keep: keepKey, rowId: parentRowId, ctx: ctxSer,
    };
    const warm = peekLinkIndex(req);
    if (warm) { setResults(warm); setLoading(false); return; }

    const gen = ++loadGenRef.current;
    setLoading(true);
    try {
      const data = await loadLinkIndex(req);
      if (!mountedRef.current || gen !== loadGenRef.current) return;
      setResults(data);
    } catch (err) {
      if (err?.unauthorized) return;          // already redirecting to login
      if (!mountedRef.current || gen !== loadGenRef.current) return;
      console.error("LinkedRecordPicker ["+field+"]:", err.message);
      setResults([]);
    } finally {
      if (mountedRef.current && gen === loadGenRef.current) setLoading(false);
    }
  }, [field, pageId, widgetId, layoutId, recordWidgetId, formId, draft, keepKey, brTableId, brFieldId, linkTableId, parentRowId, ctxSer]);

  const handleOpen = e => {
    // T988 S3: modifier+click only places the cell cursor. Both triggers below
    // (the button and the whole cell body) route through here, and this is the
    // path the first cut of the guard missed: the picker is opened by this
    // component, not by EditableCell's onClick.
    if (isCursorOnlyClick(e)) return;
    setSearch("");
    setBrowse(defaultBrowse());   // T1259 S1: honour the configured mode on every opening
    setOpen(true);
    loadIndex();
  };
  // T99: warm the index on hover/focus so opening is instant (cache hit on click).
  // T154: dwell-delay instead of firing on every mouseenter. A raw scroll or mouse
  // sweep down a linked-record column re-enters dozens of row containers within one
  // second; each used to fire an uncoalesced fetch (its own PG connection via
  // pg_connect), and a fast sweep across a wide table could burst past the pool's
  // PG_POOL_MAX in well under a second (GlitchTip EDABLO-BACKEND-O/Q, 2026-07-15..17,
  // table 854 field_11994 -- 66 requests in ~8s, root cause traced this session).
  // 180ms dwell is well under normal hover-then-click intent but filters out
  // fly-through hovers from scrolling/sweeping; cancelPrefetch drops the timer if
  // the pointer/focus leaves before it fires.
  const PREFETCH_DWELL_MS = 180;
  const prefetch = () => {
    if (open || loading) return;
    // T991: the dwell cannot tell a hover from a SCROLL. With the cursor parked
    // over a linked column and the wheel turning, the rows travel under it, so
    // each one gets a genuine mouseenter and sits there longer than the dwell --
    // that is how a scroll warmed dozens of pickers. A scroll is not an intent to
    // open, so it simply skips the warm-up; clicking still loads, and with the
    // shared per-column cache the second row onwards is instant anyway. Checked
    // twice because the scroll may start AFTER the pointer entered the row.
    if (isScrolling()) return;
    clearTimeout(prefetchTimerRef.current);
    prefetchTimerRef.current = setTimeout(() => {
      if (isScrolling()) return;
      loadIndex();
    }, PREFETCH_DWELL_MS);
  };
  const cancelPrefetch = () => clearTimeout(prefetchTimerRef.current);

  const handleSearchChange = e => {
    setSearch(e.target.value);
  };

  const handleSelect = async (opt) => {
    if (pending.has(opt.id)) return;
    if (!multi) {
      const oldId = currentLinks[0]?.id;
      if (opt.id === oldId) { setOpen(false); return; }
      setOpen(false);
      await onSave({ action: "replace", new: opt.id, label: opt.label, old: oldId });
    } else {
      const isSel = currentIds.has(opt.id);
      setPending(p => new Set([...p, opt.id]));
      await onSave(isSel
        ? { action: "remove", id: opt.id }
        : { action: "add",    id: opt.id, label: opt.label });
      setPending(p => { const n = new Set(p); n.delete(opt.id); return n; });
    }
  };

  // F8 Slice B: create a new record in the linked table from a form, then link it.
  const openNewForm = (typed = null) => {   // T2077: typed = search text when nothing matched
    if (!linkTableId) return;
    window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail: {
      tableId: linkTableId, pageId, widgetId, primarySeed: typedSeed(typed),   // T1639: the widget this create came from; T2077
      formId: addLinkedFormId, viaLink: viaLinkOf(brTableId, brFieldId, { pageId, widgetId, viewId, layoutId, recordWidgetId, formId, draft }),
      // T51 S3c: carry the host record as parent context so a link field in the
      // new-record form whose default is "parentRecord" can auto-link back here.
      // Only the host table id + row id + this link field id are needed.
      // T1167: the scope context travels WITH the parent, because a match the
      // picker's own filter excludes has to be refused -- and the server can
      // only reproduce this picker's candidate list if it is given the same
      // ids the options search sends. Without them it could still honour the
      // link field's limit view but would silently miss a per-widget link
      // filter, i.e. quietly link a record this list never offered. The
      // layoutId/recordWidgetId split mirrors the options call above: a form
      // surface resolves its filter from the form, not from a record layout.
      parentCtx: (parentRowId != null && brTableId != null)
        ? {
            tableId: brTableId, rowId: parentRowId, linkFieldId: brFieldId,
            pageId, widgetId, formId,
            layoutId: formId ? null : layoutId,
            recordWidgetId: formId ? null : recordWidgetId,
            draft,
            ...(ctxValues ? { ctx: JSON.stringify(ctxValues) } : {}),
          }
        : null,
      onCreated: (row, label) => {
        // T1167: rowId is the server's explicit answer and is present whether the
        // submit created a row or matched one; Id/id remain the fallback for a
        // table with no form (the plain-create path).
        const id = row?.rowId ?? row?.Id ?? row?.id;
        if (id == null) return;
        // T991: a brand-new record in the linked table IS a new candidate. The
        // per-row `keep` used to change the cache key and force a refetch by
        // accident; a shared per-column entry has no such side effect, so say it
        // out loud.
        dropLinkIndexCache();
        if (!multi) onSave({ action: 'replace', new: id, label: label ?? '', old: currentLinks[0]?.id });
        else onSave({ action: 'add', id, label: label ?? '' });
      },
    } }));
    setOpen(false);
  };

  // Close on Escape (topmost handler wins via global stack; click-outside via SmartPortal onClose)
  useEscapeKey(() => setOpen(false), open);

  // Cleanup on unmount
  useEffect(() => () => {
    // T991: the index fetch is shared with the other rows of this column, so it
    // is deliberately NOT aborted here -- it finishes and lands in the cache.
    // mountedRef is what keeps a late answer from touching a dead component.
    mountedRef.current = false;
    if (aiAbortRef.current) aiAbortRef.current.abort();
    clearTimeout(debRef.current);
    clearTimeout(aiDebRef.current);
    clearTimeout(prefetchTimerRef.current);
  }, []);

  // T982: top-aligned like every other grid cell; the 12px horizontal inset is
  // this picker's own (chips sit slightly wider than plain values).
  const cellH = cellBox({ height: rowPx, padding: `${CELL_INSET_Y}px 12px`,
    boxSizing: "border-box", overflow: "hidden" });

  // T99: local instant-search over the fetched index. `results` is the full
  // candidate set (id+label+search, where `search` is a lowercased label+text-fields
  // blob built server-side). Filtering runs here on every keystroke -- no server
  // round-trip. Zone A = the query hit the label; zone B = matched only in another
  // field (shown under a divider). Legacy callers without a `search` blob fall back
  // to label matching (zone B stays empty). Multi mode hides already-linked rows
  // (the picker is a pure "add" list; linked rows are managed in the table itself).
  const _qlc = search.trim().toLowerCase();
  const { zoneA, zoneB } = useMemo(() => splitZones(results, _qlc), [results, _qlc]);   // T2421: folded once, not per keystroke
  useEffect(() => prefoldInSlices(results), [results]);   // T2421: ...and ahead of the first key, in slices
  // Multi: already-linked records live in the collapsible Linked section above the
  // candidate list -- managed in one place, never duplicated in the candidates with a
  // checkmark. linkedFiltered shares the same search box as the candidate list.
  const linkedFiltered = _qlc ? currentLinks.filter(l => _hasAllWords(_folded(l).label, _wordsOf(_qlc))) : currentLinks;
  let zoneADisplay = zoneA;
  let zoneBDisplay = zoneB;
  if (multi) {
    zoneADisplay = zoneA.filter(o => !currentIds.has(o.id));
    zoneBDisplay = zoneB.filter(o => !currentIds.has(o.id));
  }
  const displayResults = [...zoneADisplay, ...zoneBDisplay];

  // T99: windowed render via @tanstack/react-virtual (v3, same lib as TableBody).
  // Only the visible rows + a generous overscan mount, so a 26-row and a 6000-row
  // target table cost the same. overscan = read-ahead: rows just past the viewport
  // mount BEFORE they scroll into view, so their card data + thumbnails are
  // fetched/cached ahead of time and never "pop in" while the user looks. Card data
  // is requested for ONLY the windowed ids; useLinkedMiniatures' per-id cache is
  // module-level and persists across scrolls, so scrolling back up is instant too.
  // Hook order: useVirtualizer MUST precede useLinkedMiniatures (windowIds derive
  // from virtualItems).
  const rowEstimate = browse === "miniatures" ? 76 : 34;
  const rowVirtualizer = useVirtualizer({
    count: displayResults.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => rowEstimate, getItemKey: keyByRecord(displayResults, 'c'), // T1988
    overscan: 10,
  });
  const virtualItems = rowVirtualizer.getVirtualItems();
  const _miniIds = virtualItems.map(vi => displayResults[vi.index]?.id).filter(v => v != null);
  const mini = useLinkedMiniatures(browse === 'miniatures' && linkTableId ? linkTableId : null, miniatureConfig, _miniIds);

  // Linked section: same window pattern as the candidate list (useVirtualizer BEFORE
  // useLinkedMiniatures, ids derived from the virtual items) so a 200-link selection
  // mounts only the visible cards/rows, never all at once. Cards in miniatures browse,
  // compact rows in list -- mirrors the candidate list so both regions read alike.
  const linkedRowEstimate = browse === "miniatures" ? 76 : 34;
  const linkedVirtualizer = useVirtualizer({
    count: linkedFiltered.length,
    getScrollElement: () => linkedScrollRef.current,
    estimateSize: () => linkedRowEstimate, getItemKey: keyByRecord(linkedFiltered, 'l'), // T1988
    overscan: 10,
  });
  const linkedVirtualItems = linkedVirtualizer.getVirtualItems();
  const _linkedMiniIds = linkedVirtualItems.map(vi => linkedFiltered[vi.index]?.id).filter(v => v != null);
  const linkedMini = useLinkedMiniatures(browse === 'miniatures' && linkTableId ? linkTableId : null, miniatureConfig, _linkedMiniIds);

  // T74: fire /api/ai/article-suggest (debounced) only while the picker is open,
  // the widget opted in AND the local search came up empty. 403/501 (toggle off
  // server-side / no API key) silently disable; other errors show a quiet line.
  const noLocalHits = _qlc.length >= 3 && !loading && displayResults.length === 0;
  useEffect(() => {
    if (!aiSuggest) return undefined;
    clearTimeout(aiDebRef.current);
    if (!open || !noLocalHits) {
      if (aiAbortRef.current) aiAbortRef.current.abort();
      setAi(a => (a.status === 'idle' ? a : { status: 'idle', exact: [], suggestions: [], forQuery: '' }));
      return undefined;
    }
    const q = search.trim();
    aiDebRef.current = setTimeout(async () => {
      if (aiAbortRef.current) aiAbortRef.current.abort();
      const ctrl = new AbortController();
      aiAbortRef.current = ctrl;
      setAi(a => ({ ...a, status: 'loading', forQuery: q }));
      try {
        const res = await fetch('/api/ai/article-suggest', {
          method: 'POST', credentials: 'include', signal: ctrl.signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            tableId: Number(brTableId), fieldId: String(brFieldId ?? field),
            // T948: the AI endpoint knows the canvas and record-detail surfaces
            // only, so a form's widget ids are deliberately NOT sent -- its
            // fail-closed gate (ai_suggest_enabled_for_request) cannot read a
            // form widget's aiSuggest flag and would answer for whatever else
            // that id matched. On a form this simply 403s and the block above
            // treats it as "off", which is the honest answer until the gate
            // learns the third surface.
            query: q, pageId, widgetId,
            layoutId: formId ? null : layoutId,
            recordWidgetId: formId ? null : recordWidgetId,
            rowId: parentRowId ?? null,
            excludeIds: currentLinks.map(l => l.id).filter(v => v != null),
          }),
        });
        if (ctrl.signal.aborted) return;
        if (!res.ok) {
          setAi({ status: (res.status === 403 || res.status === 501) ? 'idle' : 'error', exact: [], suggestions: [], forQuery: q });
          return;
        }
        const data = await res.json();
        if (!ctrl.signal.aborted) setAi({ status: 'done', exact: data.exact || [], suggestions: data.suggestions || [], forQuery: q });
      } catch (err) {
        if (err.name !== 'AbortError') setAi({ status: 'error', exact: [], suggestions: [], forQuery: q });
      }
    }, 600);
    return () => clearTimeout(aiDebRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aiSuggest, open, noLocalHits, search]);

  const _aiItems = (ai.status === 'done' && ai.forQuery === search.trim())
    ? [...ai.exact, ...ai.suggestions].filter(o => !(multi && currentIds.has(o.id)))
    : [];
  const _aiIds = _aiItems.map(o => o.id).filter(v => v != null);
  const aiMini = useLinkedMiniatures(browse === 'miniatures' && linkTableId ? linkTableId : null, miniatureConfig, _aiIds);
  const aiActive = aiSuggest && (ai.status === 'loading' || ai.status === 'error' || _aiItems.length > 0);

  const dropdown = open ? (
    <SmartPortal anchor={containerRef} placement="bottom-start" onClose={() => setOpen(false)} zIndex={99999} overlapAnchor>
      <div id="lrp-drop" ref={dropRef} style={{
        width: size.w,
        height: size.h,
        // T316: cap to the space SmartPortal actually has (CSS vars from its
        // size() middleware), so the footer with Done / Clear all can never end
        // up off-screen; the flex column inside shrinks the list, not the footer.
        // T995: with overlapAnchor those vars describe the SCREEN, not the gap
        // above/below the field, and SmartPortal slides the popover (over the
        // field if it must) to keep the footer in frame. The old
        // `min(85vh, ...)` half is gone on purpose: it was a second cap saying
        // the same thing in worse units, and two caps are how a drag ends up
        // feeling dead.
        maxWidth: "min(920px, var(--sp-max-w, var(--overlay-max-w)))",
        maxHeight: "var(--sp-max-h, 85vh)",
        display: "flex",
        flexDirection: "column",
        position: "relative",
        overflow: "hidden",
        background: "var(--popover)", border: "1px solid var(--line)", borderRadius: 'calc(12px * var(--radius-factor, 1))',
        boxShadow: "var(--shadow-menu)",
      }}>
      <div className="p-2 border-b border-line" style={{ flexShrink: 0 }}>
        <input autoFocus placeholder={t('controls.searchPlaceholder')}
          value={search} onChange={handleSearchChange}
          className="w-full text-xs px-2 py-1.5 border border-line rounded-lg focus:outline-none focus:ring-1 focus:ring-accent/60" />
        <AddTypedRow show={allowAddLinked && !!linkTableId && !loading} text={search} labels={[...results, ...currentLinks].map(o => o.label)} onAdd={openNewForm} /></div>
      {linkTableId && (
        <div className="px-2 py-1 border-b border-line flex items-center gap-1" style={{ flexShrink: 0 }}>
          <span className="text-2xs text-fg-faint mr-1">{t('controls.browse')}</span>
          <button onMouseDown={e=>e.preventDefault()} onClick={()=>setBrowse("list")} title={t('controls.list')} className={"p-1 rounded-lg " + (browse==="list"?"bg-accent-bg text-accent-strong":"text-fg-faint hover:text-fg")}><List size={14}/></button>
          <button onMouseDown={e=>e.preventDefault()} onClick={()=>setBrowse("miniatures")} title={t('controls.cards')} className={"p-1 rounded-lg " + (browse==="miniatures"?"bg-accent-bg text-accent-strong":"text-fg-faint hover:text-fg")}><LayoutGrid size={14}/></button>
          {allowAddLinked && (
            <button onMouseDown={e=>e.preventDefault()} onClick={() => openNewForm()} title={t('controls.newRecord')}
              className="ml-auto p-1 rounded-lg text-accent-strong hover:bg-accent-bg"><Plus size={14}/></button>
          )}
        </div>
      )}
      {multi && currentLinks.length > 0 && (
        <div className="border-b border-line" style={{ flexShrink: 0 }}>
          <button type="button" onClick={toggleLinked} onMouseDown={e => e.preventDefault()}
            className="w-full px-2 py-1.5 flex items-center gap-1.5 text-2xs font-medium text-fg-2 hover:bg-canvas transition-colors">
            <Link2 size={14} className="text-accent flex-shrink-0" />
            <span>{t('controls.linkedCount', { n: currentLinks.length })}</span>
            <ChevronDown size={14} className={"ml-auto text-fg-faint transition-transform " + (linkedOpen ? "" : "-rotate-90")} />
          </button>
          {linkedOpen && (
            <div ref={linkedScrollRef} style={{ maxHeight: browse === "miniatures" ? 260 : 150, overflowY: "auto" }} className="pb-1">
              {linkedFiltered.length === 0
                ? <div className="px-3 py-1.5 text-2xs text-fg-faint">{t('controls.noLinkedMatch')}</div>
                : (
                  <div style={{ height: linkedVirtualizer.getTotalSize(), position: "relative", width: "100%" }}>
                    {linkedVirtualItems.map((vi) => {
                      const l = linkedFiltered[vi.index];
                      if (!l) return null;
                      const isBusy = pending.has(l.id);
                      const unlink = async () => {
                        if (pending.has(l.id)) return;
                        setPending(p => new Set([...p, l.id]));
                        await onSave({ action: "remove", id: l.id });
                        setPending(p => { const n = new Set(p); n.delete(l.id); return n; });
                      };
                      return (
                        <div key={l.id} data-index={vi.index} ref={linkedVirtualizer.measureElement}
                          style={{ position: "absolute", top: 0, left: 0, width: "100%", transform: `translateY(${vi.start}px)` }}>
                          {browse === "miniatures" ? (
                            <div onClick={unlink} className={"px-2 py-1 " + (isBusy ? "cursor-wait opacity-50" : "cursor-pointer")}>
                              <MiniatureCard def={linkedMini.def} row={linkedMini.rowsById[l.id] ?? null} schemaMap={linkedMini.schemaMap} fallbackLabel={l.label} dense eager className="ring-2 ring-accent" />
                            </div>
                          ) : (
                            <div onClick={unlink}
                              className={"px-3 py-2 text-xs flex items-center gap-2 transition-colors " + (isBusy ? "opacity-50 cursor-wait " : "hover:bg-canvas cursor-pointer ")}>
                              <span className="w-4 h-4 flex-shrink-0 rounded-lg border-2 flex items-center justify-center border-accent bg-accent">
                                <Check size={12} color="white" strokeWidth={2} />
                              </span>
                              <span className="flex-1 truncate text-fg-2">{l.label || "\u2014"}</span>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
            </div>
          )}
        </div>
      )}
      <div ref={scrollRef} style={{ flex: "1 1 auto", minHeight: 0, overflowY: "auto" }}>
        {loading
          ? <div className="p-3 text-xs text-fg-faint">{t('controls.loading')}</div>
          : (displayResults.length === 0 && !aiActive)
          ? <PickerEmpty multi={multi} linked={currentLinks.length} results={results.length} search={search} />
          : (
            <div style={{ height: rowVirtualizer.getTotalSize(), position: "relative", width: "100%" }}>
              {virtualItems.map((vi) => {
                const o = displayResults[vi.index];
                if (!o) return null;
                const idx = vi.index;
                const isSel  = currentIds.has(o.id);
                const isBusy = pending.has(o.id);
                // T32: divider before the first zone-B row (zone B is contiguous at
                // the tail). The per-row "in: <field>" hint names the field that hit.
                const showDivider = o.matchedField && (idx === 0 || !displayResults[idx - 1].matchedField);
                const divider = showDivider ? (
                  <div className="px-3 py-1 border-t border-line text-2xs uppercase tracking-wide text-fg-faint bg-canvas/40 select-none">
                    Matched in other fields
                  </div>
                ) : null;
                return (
                  <div key={o.id} data-index={idx} ref={rowVirtualizer.measureElement}
                    style={{ position: "absolute", top: 0, left: 0, width: "100%", transform: `translateY(${vi.start}px)` }}>
                    {divider}
                    {browse === "miniatures" ? (
                      <div onClick={() => handleSelect(o)} className={"px-2 py-1 " + (isBusy ? "cursor-wait " : "cursor-pointer")}>
                        <MiniatureCard def={mini.def} row={mini.rowsById[o.id] ?? null} schemaMap={mini.schemaMap} fallbackLabel={o.label} dense eager className={isSel ? "ring-2 ring-accent" : ""} />
                      </div>
                    ) : (
                      <div onClick={() => handleSelect(o)}
                        className={"px-3 py-2 text-xs flex items-center gap-2 transition-colors " +
                          (isBusy ? "opacity-50 cursor-wait " : isSel
                            ? "bg-accent-bg text-accent-strong cursor-pointer "
                            : "hover:bg-canvas text-fg-2 cursor-pointer ")}>
                        {multi && (
                          <span className={"w-4 h-4 flex-shrink-0 rounded-lg border-2 flex items-center justify-center " +
                            (isSel ? "border-accent bg-accent" : "border-line-2")}>
                            {isSel && <Check size={12} color="white" strokeWidth={2} />}
                          </span>
                        )}
                        <span className="flex-1 truncate">{o.label}</span>
                        {typeof o.matchedField === "string" && (
                          <span className="text-2xs text-fg-faint flex-shrink-0 whitespace-nowrap">in: {o.matchedField}</span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        {aiActive && (
          <div className="border-t border-line">
            <div className="px-3 py-1 text-2xs uppercase tracking-wide text-fg-faint bg-canvas/40 select-none flex items-center gap-1">
              <Sparkles size={12} className="text-accent flex-shrink-0" />
              {ai.status === 'loading' ? 'Matching by parameters...' : ai.exact.length > 0 ? 'Matches by parameters' : 'No exact match - suggestions'}
            </div>
            {ai.status === 'error' && (
              <div className="px-3 py-1.5 text-2xs text-fg-faint">AI suggestions unavailable.</div>
            )}
            {_aiItems.map((o) => {
              const isBusy = pending.has(o.id);
              return browse === 'miniatures' ? (
                <div key={'ai' + o.id} onClick={() => handleSelect(o)} className={'px-2 py-1 ' + (isBusy ? 'cursor-wait opacity-50' : 'cursor-pointer')}>
                  <MiniatureCard def={aiMini.def} row={aiMini.rowsById[o.id] ?? null} schemaMap={aiMini.schemaMap} fallbackLabel={o.label} dense eager />
                  {o.reason && <div className="px-1 pt-0.5 text-2xs text-fg-faint leading-snug">{o.reason}</div>}
                </div>
              ) : (
                <div key={'ai' + o.id} onClick={() => handleSelect(o)}
                  className={'px-3 py-2 text-xs transition-colors ' + (isBusy ? 'opacity-50 cursor-wait ' : 'hover:bg-canvas text-fg-2 cursor-pointer ')}>
                  <div className="flex items-center gap-2"><span className="flex-1 truncate">{o.label}</span></div>
                  {o.reason && <div className="text-2xs text-fg-faint leading-snug pt-0.5">{o.reason}</div>}
                </div>
              );
            })}
          </div>
        )}
      </div>
      <div className="p-2 border-t border-line flex justify-between items-center" style={{ flexShrink: 0, paddingRight: 18 }}>
        {multi ? <span className="text-xs text-fg-faint">{currentLinks.length} selected</span> : <span />}
        <div className="flex items-center gap-3">
          {!multi && currentLinks.length > 0 && (
            <button onClick={async () => { const _id = currentLinks[0].id; await onSave({ action: "remove", id: _id }); setOpen(false); }}
              className="text-xs text-red-400 hover:text-red-600">
              Clear
            </button>
          )}
          {multi && currentLinks.length > 0 && (
            <button onClick={async () => { await onSave({ action: "clearAll", ids: currentLinks.map(_l => _l.id) }); setOpen(false); }}
              className="text-xs text-red-400 hover:text-red-600">
              Clear all
            </button>
          )}
          <button onClick={() => setOpen(false)}
            className="text-xs text-fg-faint hover:text-fg-2">
            {multi ? "Done" : "Cancel"}
          </button>
        </div>
      </div>
      <ResizeHandle onPointerDown={startResize} />
    </div>
    </SmartPortal>
  ) : null;

  return (
    <div ref={containerRef} onMouseEnter={prefetch} onMouseLeave={cancelPrefetch} onFocus={prefetch} onBlur={cancelPrefetch} style={{ position: "relative", height: triggerMode === 'button' ? undefined : rowPx }}>
      {triggerMode === 'button' ? (
        <button type="button" onClick={open ? undefined : handleOpen}
          className={'p-0.5 rounded-lg transition-colors inline-flex items-center justify-center ' + (open ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
          title={addLabel}>
          <Link2 size={14} strokeWidth={2} />
        </button>
      ) : (
      <div data-cell-open="" onClick={open ? undefined : handleOpen} style={cellH}
        className={"cursor-pointer transition-colors group/lrcell " + (open ? "bg-accent-bg/60" : "hover:bg-accent-bg/40")}>
        {currentLinks.length === 0
          ? <span className="text-sm text-fg-faint flex-1">&nbsp;</span>
          : (() => { const maxV = Math.max(1, Math.floor((rowPx - 4) / 22)); const vis = currentLinks.slice(0, maxV); const hidN = currentLinks.length - maxV; return <div style={{ display:'flex', flexDirection:'column', gap:2, flex:1, minWidth:0, overflow:'hidden', maxWidth:'100%' }}>{vis.map((l, i) => { const isLast = i === vis.length - 1 && hidN > 0; return <div key={l.id} className="text-xs group/lrchip" style={{ display:'flex', alignItems:'center', gap:0, minWidth:0, overflow:'hidden' }}><span style={{ background:'var(--surface-2)', padding:'2px 6px', borderRadius:'calc(8px * var(--radius-factor, 1))', whiteSpace:'nowrap', overflow:'hidden', textOverflow:'ellipsis', flex:'0 1 auto', minWidth:0 }}>{l.label}</span><button data-tap-pad className="opacity-0 w-0 overflow-hidden inline-flex items-center justify-center group-hover/lrchip:opacity-100 group-hover/lrchip:w-4 [@media(hover:none)]:opacity-100 [@media(hover:none)]:w-7 [@media(hover:none)]:ml-1.5 [@media(hover:none)]:self-stretch transition-all flex-shrink-0" style={{ lineHeight:0, padding:0, cursor:'pointer', color:'var(--fg-faint)', background:'none', border:'none' }} onMouseDown={e => e.stopPropagation()} onClick={async e => { e.stopPropagation(); await onSave({ action: 'remove', id: l.id }); }} title={t('controls.remove')}><Link2Off size={12} /></button>{isLast && <span className="text-2xs" style={{ color:'var(--fg-faint)', whiteSpace:'nowrap', flexShrink:0, marginLeft:4 }}>+{hidN}</span>}</div>; })}</div>; })()
        }
        {!open && (
          (!multi && currentLinks.length > 0)
            ? null
            : (
              // T758: named group -- a bare one bound to the canvas <section> and lit
              // the hint up in every cell. No touch fallback here on purpose: this is a
              // decorative hint (pointerEvents:none) and the whole cell opens the picker
              // anyway, so nothing is unreachable without hover.
              <span className={"flex-shrink-0 overflow-hidden inline-flex items-center justify-center transition-all " + (isRowHovered === null ? "w-0 opacity-0 group-hover/lrcell:w-4 group-hover/lrcell:opacity-100" : "")} style={{ pointerEvents:"none", ...(isRowHovered !== null ? { width: isRowHovered ? 16 : 0, opacity: isRowHovered ? 1 : 0 } : {}) }}><Link2 size={12} className="text-fg-faint" /></span>
            )
        )}
      </div>
      )}
      {dropdown}
    </div>
  );
}

// T2082: word-by-word search. The query is split into words and EVERY word must
// occur (AND), in any order -- "nakrętka M5" has to find "Nakrętka sześciokątna
// ... M5", where the two words are not adjacent (one whole-phrase substring
// found nothing). Diacritics fold on both sides, so "nakretka" finds "nakrętka"
// -- with the ONE shared fold (utils/textFold), not a private copy.
function _wordsOf(query) { return fold(query).split(/\s+/).filter(Boolean); }
function _hasAllWords(folded, words) { return words.every(w => folded.includes(w)); }
// The haystack: the server-built `search` blob (label + text fields, T99), or the
// label alone for legacy callers.
function _hay(o) { return typeof o.search === 'string' ? o.search : String(o.label ?? ''); }
// T2421: folding is the expensive half of a match (NFD + regex over the whole
// blob), and the blob can be huge -- northwind table 875 carries its mail history in
// text fields, ~16 MB over 1204 rows, so folding it on EVERY keystroke blocked
// the page ~160 ms per key (GlitchTip #115). The candidate objects are stable
// (linkOptionsIndex caches them per column), so each is folded once, here, and a
// keystroke is left with plain substring scans.
const _foldMemo = new WeakMap();
function _folded(o) {
  let f = _foldMemo.get(o);
  if (!f) { f = { hay: fold(_hay(o)), label: fold(o.label) }; _foldMemo.set(o, f); }
  return f;
}
// T2421: fold the index ahead of the first keystroke, a few ms at a time, so the
// one-time cost (seconds of CPU on a slow laptop for a multi-MB index) never
// lands as one long task -- neither on the keystroke nor right after the list
// arrives. A key pressed before it finishes folds the rest synchronously in
// splitZones, which is no worse than before. Returns the cancel for useEffect.
function prefoldInSlices(results) {
  if (!Array.isArray(results) || !results.length) return undefined;
  let i = 0, timer = null;
  const step = () => {
    const until = performance.now() + 8;
    while (i < results.length && performance.now() < until) _folded(results[i++]);
    if (i < results.length) timer = setTimeout(step, 0);
  };
  timer = setTimeout(step, 0);
  return () => clearTimeout(timer);
}
// Zone A = the query hit the label; zone B = matched only in another field.
function splitZones(results, query) {
  const words = _wordsOf(query);
  if (!words.length) return { zoneA: results, zoneB: [] };
  const zoneA = [], zoneB = [];
  for (const o of results) {
    const f = _folded(o);
    if (!_hasAllWords(f.hay, words)) continue;
    if (_hasAllWords(f.label, words)) zoneA.push(o); else zoneB.push({ ...o, matchedField: true });
  }
  return { zoneA, zoneB };
}

// T2077 (the maintainer 2026-10-28): a search that found nothing offers to create that
// record on the spot. Same gate as the toolbar "+" (allowAddLinked + a target
// table); the typed text becomes the new record's primary (utils/primarySeed).
// Its own function so LinkedRecordPicker stays under its frozen length cap.
function typedSeed(typed) {
  return typeof typed === 'string' && typed.trim() ? typed.trim() : null;
}

// T2077: the picker's empty state, lifted out of LinkedRecordPicker (frozen
// length cap) so its line stays under 300 chars.
function PickerEmpty({ multi, linked, results, search }) {
  const { t } = useTranslation('table');
  const allLinked = multi && linked > 0 && results > 0 && !String(search || '').trim();   // T2747: a search hides the others, so it says nothing about all
  return (
    <div className="p-3 text-xs text-fg-faint">
      {allLinked ? t('controls.allLinked') : (search ? t(multi && linked > 0 && results > 0 ? 'controls.foundLinked' : 'controls.noResults') : t('controls.noOptions'))}
    </div>
  );
}

// the maintainer 2026-10-28: shown whenever NO record offered or already linked carries
// exactly the typed name -- partial hits ("Węże" finds "Węże i złączki") do not
// hide it. "Exactly" ignores letter case and whitespace, the same rule the
// uniqueLoose constraint enforces on save, so the row never offers a name the
// server would refuse as a duplicate of something on screen.
const sameName = (s) => String(s ?? '').toLowerCase().replace(/\s+/g, '');

function AddTypedRow({ show, text, labels = [], onAdd }) {
  const { t: tr } = useTranslation('table');
  const t = typedSeed(text);
  if (!show || !t) return null;
  if (labels.some(l => sameName(l) === sameName(t))) return null;
  return (
    <button type="button" onMouseDown={e => e.preventDefault()} onClick={() => onAdd(t)}
      className="mt-2 w-full flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs font-medium text-accent-strong bg-accent-bg hover:bg-accent-bg/70 text-left">
      <Plus size={14} className="shrink-0" /><span className="truncate">{tr('controls.addTyped', { text: t })}</span>
    </button>
  );
}
