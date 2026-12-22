// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Matrix/index.jsx
// T1309: Matrix -- a kanban across TWO axes at once: rows = the values of one
// field (a single select or a link), columns = the options of a single
// select. Region x status, urgency x importance. A card sits in the cell of
// its two values; dragging it to another cell writes both fields in one
// PATCH (T136: one undo step), a click opens the record (T1305).
//
// config keys: tableId, rowFieldId, colFieldId, labelFieldId, extraFieldId,
//   allowDragEdit, showEmpty (the "None" row / column), recordLayoutId,
//   filters, plus the CommonFields chrome.

import { useState, useMemo, useCallback, useContext } from 'react';
import { useScrollEdges } from '../../hooks/useScrollEdges';
import ScrollEdges from '../../components/ScrollEdges';
import { dropPayload } from './dropPayload';   // T1569: the two-axis write, testable
import usePrintState from '../../hooks/usePrintState';   // T1402: the grid is what this widget shows
import { Grid2x2, AlertTriangle, Loader2 } from 'lucide-react';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';   // T136: a move registers its inverse
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';   // T1373 S3: as a VIEW of a data widget the matrix carries the switcher itself
import { useAuth } from '../../context/AuthContext';   // T1404: Open record is per ROLE, gated like the tree (T1391)
import { canSeeByPerms } from '../../utils/roles';
import startPointerDrag from '../../utils/pointerDrag';   // T1577: one drag primitive, not four copies
import { showToast } from '../../utils/toast';
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import { collatorCompare } from '../../utils/sortingFns';
import WidgetHeader from '../../components/WidgetHeader';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';   // T1446: the table's Buttons chapter, same strip
import { HEADING_SIZE } from '../../utils/textSizes';
// T1404 step 2: the curated user-filter layer, same shared pieces the table,
// gallery and tree use -- hidden/role gating, runtime state and T270 persistence
// all live in the hooks; this widget only decides what to DO with the result.
import useLinkedLanes from '../../hooks/useLinkedLanes';   // T1474: every row of a linked table as a lane
import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1474: schema -> narrowed rows, with the generation guard
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1474: the block five widgets used to paste
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1474: the bar plus its show-condition, five widgets deep
import { evalNode } from '../../utils/conditionEval';
import { useTranslation } from 'react-i18next';   // T1447
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // KL-698: a literal [] / {} default loops the reload effect
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';   // T1404 step 4: the table's colour rules
import { printableColorRules } from '../../utils/printState';   // T1420: the same rules, onto paper
import { useTheme } from '../../context/ThemeContext';   // T1394: a background tint is theme-dependent
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { SetupIssueStrip } from '../../components/WidgetStates';   // T1491: four copies of this strip appeared in one week

const rid = row => row?.Id ?? row?.id;
const NONE = '__none__';
// T1404 step 3: same two sets the tree and the gallery already carry. Left local
// rather than merged: the copies across the tree stack differ in CONTENTS
// (ColumnSettings drops Rating/Duration, Timeline adds Rollup), so merging them
// is an audit of which set means what, not a move -- noted on T1404, not done here.
const NUM_UIDTS  = new Set(['Number','Decimal','Currency','Percent','FormulaNumber','Rating','Duration','AutoNumber','Count']);
const DATE_UIDTS = new Set(['Date','DateTime','FormulaDate','CreatedTime','LastModifiedTime']);
// Axis key(s) of a row value: single select -> its text; link -> one key per
// target (a record on two rows sits in both cells); empty -> [] (the None lane).
const keysOf = (v) => {
  if (v == null || v === '') return [];
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object') ? String(x.id) : String(x)).filter(Boolean);
  if (typeof v === 'object') return v.id != null ? [String(v.id)] : (v.value != null ? [String(v.value)] : []);
  return [String(v)];
};

export default function MatrixWidget({ config = {}, widgetId = null, actionWidgetId = null, extraFilters = '', onTypeConfigChange = null, viewNav = null, scopeRowIds = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, rowFieldId = '', colFieldId = '', labelFieldId = '', extraFieldId = '', filters,
    allowDragEdit = true, showEmpty = true,
    allowOpenRecord = true, allowOpenRecordPerms = null,   // T1404: Interactions chapter
    // T1404 step 2: same key names and same defaults as the tree (T1393), so a
    // designer's saved filter config means the same thing in either widget.
    colorRules = EMPTY_OBJECT,   // T1404 step 4: Colors chapter -- the table's rules, resolved per card/block
    sortFieldId = '', sortDir = 'asc',   // T1404 step 3: order of the CARDS INSIDE a cell
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null,
    buttons = EMPTY_LIST,   // T1446: page-level action buttons, the table's set (record-only kinds dropped by widgetActionButtons)
    filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { user } = useAuth();
  // T1404: an affordance, not visibility -- a viewer who may not open a card still sees (and prints) it.
  const canOpen = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)
    && !!config.recordLayoutId;
    // T1464: and a layout must be PICKED. Without this the widget still showed the
    // affordance, and the click ended on a modal written for the designer --
    // "No record layout selected. Pick one in the widget setup." -- shown to a user
    // who has no way into the setup. An affordance leading nowhere is worse than
    // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  const wid = actionWidgetId || widgetId;

  // T1469: opening a card had three call sites, all inside pointer handlers --
  // so the only way to a record was a mouse or a finger. Keyboard users tabbing
  // through the page did not see this widget at all, while Timer's rows,
  // AlertBoard, RouteMap's stop list and Tree have had Enter since they were
  // written. One callback, used by the pointer paths and by Enter/Space alike.
  const openRecord = useOpenRecord();
  const openCard = useCallback((rowId) => {
    if (!canOpen) return;
    openRecord({ tableId, rowId, pageId, widgetId: wid, layoutId: config.recordLayoutId || null });
  }, [openRecord, canOpen, tableId, pageId, wid, config.recordLayoutId]);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const [schema, setSchema] = useState([]);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [moves, setMoves] = useState({});
  const [drag, setDrag] = useState(null);   // {id, overKey}

  const field = useCallback(id => (id && schema.find(f => String(f.id) === String(id))) || null, [schema]);
  const rowF = field(rowFieldId), colF = field(colFieldId), labelF = field(labelFieldId) || schema.find(f => f.primary) || null, extraF = field(extraFieldId);
  const rowIsLink = rowF?.uidt === 'LinkToAnotherRecord';
  const setupIssue = !tableId ? t('matrix.setupTable')
    : !rowF ? t('matrix.setupRowField')
    : !colF ? t('matrix.setupColField')
    : null;
  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  // T1404 step 2: curated user filters. Hidden/role gating (T1012/T1014), runtime
  // state and T270 per-widget persistence all come from the shared hooks -- this
  // widget only decides what to DO with the conditions, and it does it CLIENT-side
  // (like the tree, T1393) rather than folding them into the fetch WHERE: the
  // print publisher below has to close over the SAME rows the screen shows, and a
  // server-side narrowing would leave the paper agreeing with the fetch instead.
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, colorFieldIds, saved,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, colorRules, allowSavedFilters,
  });
  // T1404 step 4: a colour rule reads a field, and this widget narrows columns
  // (T1378) -- so the rule's fields must be asked for too, or the rule silently
  // never matches. Same reasoning as the filter fields above.

  // T1474: schema first, then rows narrowed from it -- the shape Scheduler,
  // Matrix and Tree each wrote out. Every id read anywhere (filters, colour
  // rules) has to be in this list or it evaluates against data that never
  // arrived, with no error at all (T1381 / KL-684).
  const wantFieldIds = useMemo(
    () => [rowFieldId, colFieldId, labelFieldId, extraFieldId, ...userFilterFieldIds, ...colorFieldIds, sortFieldId],
    [rowFieldId, colFieldId, labelFieldId, extraFieldId, userFilterFieldIds, colorFieldIds, sortFieldId]);
  useSchemaThenRows({
    tableId, pageId, wid, wantFieldIds, where: devWhere, lastEvent,
    setSchema, setRows, setErr,
    onRows: () => setMoves({}),
    scopeRowIds,   // T1436: see the Scheduler -- the host's scope was arriving and being dropped
  });

  // T1474: lanes come from the LINKED table, so a resource with nothing
  // booked still gets a row -- deriving them from the visible rows would
  // hide every empty one and look like correct output.
  const targets = useLinkedLanes(rowIsLink ? rowF?.link_row_table_id : null);

  const optionLanes = (f) => (f?.options ?? []).map(o => ({ key: String(o.value ?? o.title ?? o.id), label: String(o.value ?? o.title ?? o.id), color: o.color }));
  const rowLanes = useMemo(() => {
    if (!rowF) return [];
    let list = rowIsLink ? (targets ?? []) : optionLanes(rowF);
    // T1404 step 2: this fallback (a LINK axis, whose lanes are not options but
    // whatever the data references) reads the UNFILTERED rows on purpose. The
    // axes are the grid's frame: filtering them too would make lanes appear and
    // disappear as the user picks a tab, so cards would seem to move rather than
    // to be hidden. Cards are filtered; the frame they sit in is not.
    if (!list.length && rows) { const seen = new Map(); rows.forEach(r => keysOf(r[rowF.title]).forEach(k => seen.set(k, { key: k, label: k }))); list = [...seen.values()].sort((a, b) => collatorCompare(a.label, b.label)); }
    return showEmpty ? [...list, { key: NONE, label: 'None', none: true }] : list;
  }, [rowF, rowIsLink, targets, rows, showEmpty]);
  const colLanes = useMemo(() => {
    if (!colF) return [];
    const list = optionLanes(colF);
    return showEmpty ? [...list, { key: NONE, label: 'None', none: true }] : list;
  }, [colF, showEmpty]);

  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  // Dropdown option swatches, from the schema this widget already fetched -- the
  // filter hook is schema-agnostic by contract, so the renderer supplies these.
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  // T1081 guard, via leafOverride: a condition on a field ABSENT from THIS
  // viewer's schema (role-masked, stripped server-side) yields null, which
  // evalNode DROPS -- so "don't know" never becomes "false" and a card does not
  // vanish for one role while staying for another.
  const leafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  // T1404 step 4: one paint per CARD, the table's channels (T1394) -- background
  // tint + left border, blink kept. Returns null when no rule matches, so an
  // unpainted card keeps exactly the classes it has today.
  const paintCard = useCallback((raw) => {
    if (!raw || !colorRules || (!colorRules.background && !colorRules.leftBorder && !colorRules.backgroundField && !colorRules.leftBorderField)) return null;
    const { border: _border, bg: _bg, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, raw, schemaMap, _isDark);
    if (!_border && !_bgColor) return null;
    return { ...(_bgColor ? { backgroundColor: _bgColor } : {}), ...(_ink ?? {}), ...(channelBlinkStyle(_bg, _bgColor, null) ?? {}),
             ...(_border ? { boxShadow: `inset 3px 0 0 ${_border.hue}` } : {}), ...(_border ? (channelBlinkStyle(null, null, _border) ?? {}) : {}) };
  }, [colorRules, schemaMap, _isDark]);
  // The rows the user actually asked to see. Everything downstream -- cards,
  // cells, and the print publisher -- is built from THIS, so the paper closes
  // over the filtered set and agrees with the screen.
  const visibleRows = useMemo(() => {
    if (!rows) return rows;
    if (!userFilterTree) return rows;
    return rows.filter(r => evalNode(userFilterTree, r, schemaMap, { leafOverride }) !== false);
  }, [rows, userFilterTree, schemaMap, leafOverride]);

  const cards = useMemo(() => {
    if (!visibleRows || !rowF || !colF) return [];
    const out = [];
    visibleRows.forEach(r => {
      const id = rid(r), mv = moves[id];
      const rk = mv?.row !== undefined ? (mv.row ? [mv.row] : []) : keysOf(r[rowF.title]);
      const ck = mv?.col !== undefined ? (mv.col ? [mv.col] : []) : keysOf(r[colF.title]);
      const label = cellText(labelF ? r[labelF.title] : '') || ('#' + id);
      const extra = extraF ? cellText(r[extraF.title]) : '';
      (rk.length ? rk : [NONE]).forEach(rr => (ck.length ? ck : [NONE]).forEach(cc => out.push({ id, rowKey: rr, colKey: cc, label, extra, raw: r })));
    });
    return out;
  }, [visibleRows, moves, rowF, colF, labelF, extraF]);
  // T1404 step 3: SORT ORDERS THE CARDS INSIDE A CELL, not the axes. The axes are
  // the options of their field, and their order is the designer's decision in the
  // FIELD -- a second switch here would duplicate that setting and let the two
  // disagree. What had no order at all was the stack within one cell: it came out
  // in whatever order the fetch returned (`order ASC`), which is not a statement
  // about anything. Same comparator the tree uses: numbers and dates compare as
  // themselves, text through the shared collation, empties last in BOTH
  // directions (an empty is not "smallest", it is absent).
  const sortF = field(sortFieldId);
  const sortKeyOf = useCallback(r => {
    if (!sortF) return null;
    const v = r?.[sortF.title];
    if (NUM_UIDTS.has(sortF.uidt)) { const n = Number(v); return Number.isFinite(n) ? n : null; }
    if (DATE_UIDTS.has(sortF.uidt)) { const t = Date.parse(v); return Number.isFinite(t) ? t : null; }
    const t = cellText(v); return t === '' ? null : t;
  }, [sortF]);
  const byCell = useMemo(() => {
    const m = new Map();
    cards.forEach(c => { const k = c.rowKey + '|' + c.colKey; if (!m.has(k)) m.set(k, []); m.get(k).push(c); });
    if (sortF) {
      const s = sortDir === 'desc' ? -1 : 1;
      for (const list of m.values()) {
        list.sort((x, y) => {
          const a = sortKeyOf(x.raw), b = sortKeyOf(y.raw);
          if (a == null && b == null) return 0;
          if (a == null) return 1;          // empties last whatever the direction
          if (b == null) return -1;
          return s * (typeof a === 'number' && typeof b === 'number' ? (a - b) : collatorCompare(String(a), String(b)));
        });
      }
    }
    return m;
  }, [cards, sortF, sortDir, sortKeyOf]);

  // T1402: a matrix cell holds table ROWS, so this is the data half of the print
  // contract: publish WHICH rows and in what order, let the server re-fetch them
  // role-gated, and carry only the placement -- which row lane, which column
  // lane -- as shape. A card can sit in several cells at once (a multi-select
  // axis), so `cells` is a list of PLACEMENTS while scopeRowIds is deduplicated:
  // the row is fetched once and drawn wherever the screen draws it.
  //
  // scopeRowIds is always an array when we print, even empty -- an absent key
  // means "no restriction" downstream and would print the whole table (KL-686).
  // An empty grid is a real state (the axes are on screen), so it prints.
  usePrintState(wid, () => {
    // T1404 step 2: `rows` is the LOAD guard (null = not fetched yet), while the
    // payload below is built from `cards`, which comes from the user-FILTERED
    // rows. So the paper prints what the screen shows, filter included.
    if (!tableId || !rowF || !colF || !rows || !rowLanes.length || !colLanes.length) return null;
    const ids = [...new Set(cards.map(c => c.id).filter(v => v != null))];
    return {
      kind: 'matrix',
      tableId,
      filters: devWhere || '',
      // T1420: see the Scheduler -- the rules' own columns ride along, or a
      // card coloured on screen prints plain. `colorFieldIds` is the set the
      // fetch already narrows to, reused rather than rebuilt.
      fieldIds: [...new Set([...[labelF, extraF, rowF, colF].filter(Boolean).map(f => f.id),
                             ...colorFieldIds])],
      colorRules: printableColorRules(colorRules),
      scopeRowIds: ids,
      rowOrder: ids,
      matrix: {
        rows: rowLanes.map(l => ({ key: l.key, label: l.label, none: !!l.none })),
        cols: colLanes.map(l => ({ key: l.key, label: l.label, none: !!l.none })),
        cells: cards.map(c => ({ rowid: c.id, row: c.rowKey, col: c.colKey })),
      },
    };
  });

  // ── Drag ─────────────────────────────────────────────────────────────────
  const beginDrag = (e, card) => {
    if (e.button !== 0) return;
    if (!allowDragEdit) { if (canOpen) { e.stopPropagation(); openCard(card.id); } return; }   // T1404: drag off no longer swallows the click
    // T711: touch = open the record (see Scheduler); a scroll-cancelled finger drag
    // would otherwise be committed by the next tap.
    if (e.pointerType === 'touch') { e.stopPropagation(); if (canOpen) openCard(card.id); return; }
    e.preventDefault(); e.stopPropagation();
    const d = { card, startX: e.clientX, startY: e.clientY, moved: false, over: null };
    const onMove = (ev) => {
      if (Math.abs(ev.clientX - d.startX) > 3 || Math.abs(ev.clientY - d.startY) > 3) d.moved = true;
      const el = document.elementFromPoint(ev.clientX, ev.clientY)?.closest?.('[data-matrix-cell]');
      d.over = el ? el.getAttribute('data-matrix-cell') : null;
      setDrag({ id: card.id, over: d.over });
    };
    // T1577: the window listeners and their teardown come from startPointerDrag.
    // `pointercancel` and `pointerup` arrive through the same onEnd, so the T711
    // distinction is read off the event: the browser taking the gesture must NOT
    // commit a move, or a scroll-cancelled finger drag lands on the next tap.
    startPointerDrag(e, {
      onMove,
      onEnd: (ev) => {
        setDrag(null);
        if (ev?.type === 'pointercancel') return;   // T711: nothing is committed
        if (!d.moved) { if (canOpen) openCard(card.id); return; }
        if (d.over) commitMove(card, d.over);
      },
    });
  };

  const commitMove = async (card, cellKey) => {
    // T1569: the payload is built in dropPayload.js so it can be tested. `moved`
    // is false for a drop into the SAME cell -- nothing is sent at all, which is
    // not the same as sending the values it already has.
    const { moved, payload, items } = dropPayload({ card, cellKey, rowF, colF, rowIsLink, tableId, none: NONE });
    if (!moved) return;
    const [toRow, toCol] = cellKey.split('|');
    setMoves(m => ({ ...m, [card.id]: { row: toRow === NONE ? '' : toRow, col: toCol === NONE ? '' : toCol } }));
    try {
      await patchBrRecord(tableId, card.id, payload, pageId, wid);
      undoStore.record(items, t('matrix.undoMove'), { ctx: { pageId, widgetId: wid } });
    } catch (e) {
      setMoves(m => { const n = { ...m }; delete n[card.id]; return n; });
      showToast(e?.fieldErrors ? Object.values(e.fieldErrors).join('; ') : (e?.message || t('matrix.moveFailed')));
    }
  };

  const actionButtons = widgetActionButtons(buttons);   // T1446
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
    // T1589: the case measured in the ticket is THIS widget -- 694 px of board in a
  // 348 px window on a 390 px phone, with nothing saying the rest exists.
  const { ref: mxScrollRef, edges: mxEdges } = useScrollEdges();

  return (
    <div className="h-full flex flex-col overflow-hidden bg-surface" data-matrix="1">
      {/* T1457: the header below carries data-toolbar -- it holds the view
          switcher, and every other view type of this envelope already has it. */}
      {(hasHeader || actionButtons.length > 0 || (viewNav && viewNav.canSwitch)) && (
        <div data-toolbar className="px-2.5 pt-2 shrink-0 flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {hasHeader && (
              <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
                description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
                align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
            )}
          </div>
          {/* T1446 (the maintainer, 2026-09-06): the same strip the table puts beside its title. */}
          {actionButtons.length > 0 && (
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} className="shrink-0 pt-0.5" />
          )}
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
        </div>
      )}
      <WidgetUserFilterBar
        visibleUserTabs={visibleUserTabs} visibleUserDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
        allTab={allTab} onReorderTabs={onReorderTabs} onReorderDropdowns={onReorderDropdowns}
        activeTabId={activeTabId} setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues} fieldOptions={userFilterFieldOptions}
        tableId={tableId} pageId={pageId} wid={wid} saved={saved} />
      {(setupIssue || err) && (
        <SetupIssueStrip issue={setupIssue} error={err} icon={AlertTriangle} />
      )}
      {rows == null && tableId && <div className="px-3 py-2 text-xs text-fg-faint flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" />{t('matrix.loading')}</div>}
      {!tableId && <div className="px-3 py-6 text-center text-xs text-fg-faint"><Grid2x2 size={26} className="mx-auto mb-2" />{t('matrix.setupEmpty')}</div>}
      {rows && !setupIssue && (
        <div className="relative flex-1 min-h-0 flex flex-col">
        <div ref={mxScrollRef} className="flex-1 min-h-0 overflow-auto">
          <table className="border-separate border-spacing-0 text-xs min-w-full">
            <thead className="sticky top-0 z-10 bg-surface">
              <tr>
                <th className="sticky left-0 z-20 bg-surface border-b border-r border-line px-2 py-1 text-left text-2xs font-medium text-fg-muted uppercase tracking-wide whitespace-nowrap">{rowF.title} × {colF.title}</th>{/* T1468: a backslash in JSX TEXT is not an escape -- two characters reached the DOM and read as a broken escape. The axes cross, so the crossing sign says it. */}
                {/* T1458: 160px columns leave a 390px phone showing one column and a
                    sliver of the next, which reads as an empty board; 120px below md
                    fits nearly two. Pure sizing, so Tailwind rather than the narrow
                    hook (DOCS_mobile) -- and the comment sits ABOVE the map, because a
                    JSX comment beside the element a map returns is a second root. */}
                {colLanes.map(c => (
                  <th key={c.key} className={'border-b border-r border-line px-2 py-1 text-left text-2xs font-medium uppercase tracking-wide whitespace-nowrap min-w-[120px] md:min-w-[160px] ' + (c.none ? 'text-fg-faint italic' : 'text-fg-muted')}>
                    {c.label} <span className="tabular-nums text-fg-faint" data-matrix-col-count={c.key}>{cards.filter(x => x.colKey === c.key).length}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rowLanes.map(r => (
                <tr key={r.key}>
                  <th className={'sticky left-0 z-10 bg-surface border-b border-r border-line px-2 py-1 text-left align-top whitespace-nowrap font-medium ' + (r.none ? 'text-fg-faint italic' : 'text-fg')}>
                    {r.label} <span className="tabular-nums text-2xs text-fg-faint font-normal" data-matrix-row-count={r.key}>{cards.filter(x => x.rowKey === r.key).length}</span>
                  </th>
                  {colLanes.map(c => {
                    const k = r.key + '|' + c.key, list = byCell.get(k) ?? [];
                    const over = drag && drag.over === k;
                    return (
                      <td key={c.key} data-matrix-cell={k} className={'border-b border-r border-line align-top p-1 min-w-[120px] md:min-w-[160px] ' + (over ? 'bg-accent-tint/20' : '')}>
                        <div className="flex flex-col gap-1 min-h-[32px]">
                          {/* T1469: reachable by Tab and openable with Enter, the way Timer's
                              rows, AlertBoard, RouteMap's stops and Tree already are. Focusable
                              only when there IS a keyboard action -- a card that opens nothing
                              would be a stop on the tab order that answers nothing when pressed,
                              which is worse than being skipped. Space as well: an element with
                              role=button is expected to answer both keys. */}
                          {list.map(card => (
                            <div key={card.id + ':' + k} data-matrix-card={card.id}
                              onPointerDown={e => beginDrag(e, card)} onMouseDown={e => e.stopPropagation()}
                              title={card.label} style={paintCard(card.raw) ?? undefined}
                              role={canOpen ? 'button' : undefined} tabIndex={canOpen ? 0 : undefined}
                              onKeyDown={canOpen ? (e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openCard(card.id); } }) : undefined}
                              className={'rounded-lg border border-line px-2 py-1 select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ' + (paintCard(card.raw) ? '' : 'bg-surface ') + (allowDragEdit ? 'cursor-grab ' : canOpen ? 'cursor-pointer ' : 'cursor-default ') + (drag && drag.id === card.id ? 'opacity-50' : (allowDragEdit || canOpen) ? 'hover:border-accent/60' : '')}>
                              <div className="truncate text-fg">{card.label}</div>
                              {card.extra && <div className="truncate text-2xs text-fg-faint">{card.extra}</div>}
                            </div>
                          ))}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {/* T1589: sibling of the scroll box -- a child scrolls away with the board. */}
        <ScrollEdges edges={mxEdges} />
        </div>
      )}
    </div>
  );
}
