// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timer/index.jsx
// T1304: Timer / time tracking -- a start-stop control that writes ONE row of
// a table per stretch of work: start time on Start, end time (and optionally
// a duration) on Stop, with a note and an optional link to what was worked on.
//
// The row is created on Start, not on Stop: a stretch that is running is
// visible to everyone at once, and a closed tab or a dead battery loses
// nothing but the end time, which the next person can type. What the browser
// remembers (localStorage, per widget) is only WHICH row is running, so a
// reload picks the clock back up. Every write registers its inverse on the
// global undo stack (T136).
//
// config keys: tableId, startFieldId (date with time, required), endFieldId
//   (date with time), durationFieldId (Duration or Number) + durationUnit
//   'minutes'|'hours' for a Number column, noteFieldId (text), linkFieldId
//   (link_row: "working on") + linkFilter (T1376: conditions on the LINKED
//   table, narrowing what the picker OFFERS -- not the entries already logged),
//   personFieldId (T2628: who made the entry -- written by the SERVER from the
//   session on every row this widget adds, backend/timer_person.py; read here to keep
//   the entries of different people apart in today's list),
//   showToday (list today's entries), plus the CommonFields chrome.
//
// T1376: Start while a stretch is running SWITCHES -- the running row is closed
// with the same write Stop performs, and the new one opens at the same instant,
// so the two stretches meet with no gap and no overlap. It is one gesture, so it
// is one undo entry ("Switched task"), not two.

import { useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import { Play, Square, Trash2, Loader2, AlertTriangle, Plus, X } from 'lucide-react';
import { getBrFields, getBrTableData } from '../../api/baserow';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import { useAuth } from '../../context/AuthContext';   // T1404: Open record is per ROLE
import { canSeeByPerms } from '../../utils/roles';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import SearchableSelect from '../../components/SearchableSelect';
import WidgetHeader from '../../components/WidgetHeader';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';   // T1446: the table's Buttons chapter, same strip
import { HEADING_SIZE } from '../../utils/textSizes';
import { fmtElapsed, fmtSpan, spanSeconds, durationValue, totalSeconds, groupEntries, personOf } from './timerModel';
import useTimerEntries from './useTimerEntries';   // T1478: the write side
import EntryList from './EntryList';   // T1377: grouping, inline time editing, per-row delete
import RunningClock from './RunningClock';   // T1454: the per-second tick, alone in the leaf that draws it
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import usePrintState from '../../hooks/usePrintState';   // T1398: what the clock is showing, for the page PDF
import { rowFieldsParam } from '../../utils/rowFieldsParam';   // T1382: one place that builds the narrowing param
import { rowPaint, channelBlinkStyle, colorRuleFieldIds } from '../../components/table/tableHelpers';   // T1404: the table's colour rules on entries
// T1404 step 2: the curated user-filter layer, same shared pieces as the table,
// gallery, tree, matrix and scheduler -- this widget only decides what to DO.
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1474: the block five widgets used to paste
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1474: the bar plus its show-condition, five widgets deep
import { evalNode } from '../../utils/conditionEval';
import { printableColorRules } from '../../utils/printState';   // T1413: the same rules, onto paper
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1404 / KL-698: a stable default, or the reload effect loops
import { useTheme } from '../../context/ThemeContext';
import { useTranslation } from 'react-i18next';   // T1447
import useLinkedLanes from '../../hooks/useLinkedLanes';   // T1449: one copy of "every row of the linked table"
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { hhmm } from '../../utils/timeOfDay';   // T1487: one reading of time-of-day

const rid = row => row?.Id ?? row?.id;

// T1645: the per-role gate on "Save own filters" is applied INSIDE this widget
// (`canSaveFilters`), not by ViewRouter.applyOpRoleGates. The Timer is a
// standalone widget and never routes through ViewRouter, so a key added to that
// list would not reach it -- the same reason StatTile gates onClickPerms /
// statJumpPerms itself. The other five consumers of saved sets (scheduler,
// matrix, tree, route, timeline) ARE view types and the ViewRouter list covers
// them. Before this, the designer could restrict the feature to chosen roles,
// the setting saved, the chips echoed it back, and nothing read it.
export default function TimerWidget({ config = {}, widgetId = null, actionWidgetId = null, extraFilters = '', onTypeConfigChange = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, startFieldId = '', endFieldId = '', durationFieldId = '', durationUnit = 'minutes',
    noteFieldId = '', linkFieldId = '', personFieldId = '', linkFilter = null, linkStart = null, filters, showToday = true,
    allowOpenRecord = true, allowOpenRecordPerms = null,   // T1404: Interactions chapter, per role
    colorRules = EMPTY_OBJECT,   // T1404: Colors chapter -- the table's rules, resolved per entry row
    // T1404 step 2: EMPTY_LIST, never a literal [] -- KL-698.
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null,
    buttons = EMPTY_LIST,   // T1446: page-level action buttons, the table's set (record-only kinds dropped by widgetActionButtons)
    filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, allowSavedFiltersPerms = null, userDropdownsEnabled = true,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { user } = useAuth();
  const canOpen = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)   // T1404
    && !!config.recordLayoutId;
   // T1464: and a layout must be PICKED. Without this the widget still showed the
   // affordance, and the click ended on a modal written for the designer --
   // "No record layout selected. Pick one in the widget setup." -- shown to a user
   // who has no way into the setup. An affordance leading nowhere is worse than
   // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);

  const [schema, setSchema] = useState([]);
  const [entries, setEntries] = useState(null);
  // T1431: ONE error channel for the widget, declared here rather than inside
  // useTimerEntries. The writes are not the only thing that can fail -- the two
  // fetches below can too, and until now they answered a network failure with a
  // sentence about the SETUP ('choose the start time field'), sending the reader
  // to a panel that was correct. Scheduler and Matrix already work this way:
  // one `err`, owned by the widget, written by whatever failed.
  const [err, setErr] = useState(null);
  // readJSON, not readRaw: the running entry is an object, and the raw pair
  // would hand back "[object Object]" after a reload (measured on the sandbox:
  // clock at 0:00, Stop patching row "undefined" -> 422).
  const gen = useRef(0);

  const field = useCallback(id => (id && schema.find(f => String(f.id) === String(id))) || null, [schema]);
  const startF = field(startFieldId), endF = field(endFieldId), durF = field(durationFieldId), noteF = field(noteFieldId), linkF = field(linkFieldId), personF = field(personFieldId);
  const primaryF = schema.find(f => f.primary) || null;
  const setupIssue = !tableId ? 'Choose a table in the widget setup.'
    : !startF ? 'Choose the start time field in the widget setup.'
    : (!endF && !durF) ? 'Choose an end time or a duration field in the widget setup.'
    : null;

  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  useEffect(() => {
    if (!tableId) { setSchema([]); return; }
    // T1431: on failure the schema is LEFT ALONE. Emptying it made every field
    // lookup miss, which made setupIssue say 'Choose the start time field in the
    // widget setup.' -- a lie about a correctly configured widget. Keeping the
    // previous fields means a reconnect finds the timer where the user left it.
    getBrFields(tableId, pageId, wid)
      .then(r => { setSchema(r?.fields ?? []); setErr(null); })
      .catch(() => setErr(t('timer.fieldsFailed')));
  }, [tableId, pageId, wid]);

  // "Working on": the linked table's rows, labelled by its primary field.
  // T1376: narrowed by linkFilter -- conditions compiled against the TARGET
  // table, the same shape the chart and the pivot send (T1109).
  // T1449: the 200-row cap is GONE, and with it the sentence that used to stand
  // here saying the filter was "what makes the right record reachable at all".
  // That was true of the cap, not of the filter: past row 200 the picker simply
  // did not list the record somebody wanted to log time against, and said
  // nothing about it. The filter is now what it looks like -- a convenience for
  // shortening a long list -- and the list is complete without it.
  // The fetch itself is useLinkedLanes: the same schema-then-narrowed-rows
  // request the Scheduler and the Matrix make, so there is one copy of it
  // rather than three (T1474 merged the other two).
  const linkWhere = useMemo(() => toWhereString(linkFilter || null), [linkFilter]);
  const linkLanes = useLinkedLanes(linkF?.link_row_table_id || null, linkWhere);
  // The picker speaks {value,label}; the hook speaks {key,label} because a lane
  // is what the Scheduler and the Matrix call it. One rename, not one copy.
  const linkOpts = useMemo(() => (linkLanes ?? []).map(l => ({ value: l.key, label: l.label })), [linkLanes]);

  // T1404 step 2: curated user filters over TODAY'S ENTRIES. Client-side
  // (evalNode) like the tree, matrix and scheduler: the print publisher below
  // has to close over the SAME entries the screen lists, and a server-side
  // narrowing would make the paper agree with the request instead.
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, saved,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, colorRules,   // T1645: gate applied here, see header
    allowSavedFilters: !!allowSavedFilters && canSeeByPerms(allowSavedFiltersPerms, user) });

  const reload = useCallback(() => {
    if (!tableId || !startF || !showToday) { setEntries([]); return; }
    const g = ++gen.current;
    const today = { logicalOperator: 'and', conditions: [{ id: 'tmr', type: 'condition', field: startF.id, fieldUidt: startF.uidt, operator: 'date_is', value: 'today' }] };
    // T1380 narrowed this by hand; T1382 hands the job to the shared helper,
    // which also normalises the id shape (a doubled `field_` prefix, or a bare
    // number, would otherwise be dropped and narrow the request to the primary
    // column alone -- data missing, no error). It de-duplicates and adds the
    // primary itself, so the note being the primary field is not a special case.
    // T1404: a colour rule's fields ride the same narrowed request (the T1378/T1381 class: a field the
    // rule reads but the fetch omits evaluates as empty, silently -- KL-684).
    const cols = rowFieldsParam(schema, [startFieldId, endFieldId, durationFieldId, noteFieldId, linkFieldId, personFieldId,
      ...colorRuleFieldIds(colorRules), colorRules?.backgroundField, colorRules?.leftBorderField,
      ...userFilterFieldIds]);   // T1404 step 2: a filtered field the fetch omits evaluates as empty, silently
    getBrTableData(tableId, 200, cols, andWhereStrings([toWhereString(today), devWhere]), pageId, wid).then(res => {
      if (g !== gen.current) return;
      const list = (res?.list ?? []).map(r => {
        const start = r[startF.title], end = endF ? r[endF.title] : null;
        const secs = spanSeconds(start, end) ?? (durF && durF.uidt === 'Duration' && typeof r[durF.title] === 'number' ? r[durF.title] : null);
        // T1376: the project used to be the SECOND fallback of one label, so an
        // entry that had a note showed the note and lost the link entirely --
        // the running line above the list said "Delivery van - cleaning"
        // and the row under it only "czyszczenie". They are two facts, so they
        // get two slots; `link` is blanked when the label already fell back to
        // it, so a note-less entry is not printed twice.
        const linkText = cellText(linkF ? r[linkF.title] : '');
        const label = cellText(noteF ? r[noteF.title] : '') || linkText || cellText(primaryF ? r[primaryF.title] : '') || ('#' + rid(r));
        const linkIds = (Array.isArray(r[linkF?.title]) ? r[linkF.title] : []).map(x => (x && typeof x === 'object' ? x.id : x)).filter(v => v != null);
        return { id: rid(r), start, end, seconds: secs, label, link: linkText,
                 note: cellText(noteF ? r[noteF.title] : ''), linkIds, raw: r, ...personOf(personF ? r[personF.title] : null) };   // T1404: raw row for the colour rules
      }).sort((a, b) => Date.parse(b.start || 0) - Date.parse(a.start || 0));
      setEntries(list);
      setErr(null);
    // T1431: an empty list and a failed request looked identical -- in a widget
    // that counts someone's working hours, 'nothing today' and 'could not read
    // today' are not the same answer.
    }).catch(() => { if (g === gen.current) { setEntries([]); setErr(t('timer.entriesFailed')); } });
  }, [tableId, schema, startFieldId, endFieldId, durationFieldId, noteFieldId, linkFieldId, personFieldId,
      startF, endF, durF, noteF, linkF, personF, primaryF, showToday, devWhere, pageId, wid, colorRules]);
  useEffect(() => { reload(); }, [reload]);

  // T1478: every write the timer makes, and the state those writes own, live in
  // useTimerEntries -- one subject (a stretch of work becoming a row) that was
  // interleaved with fetching, filtering, printing and rendering.
  const {
    running, note, setNote, linkId, setLinkId, nextMode, setNextMode,
    manual, setManual, busy,
    persist, start, resume, stop, discard,
    removeEntry, addManual, editTimes, commitRunningNote, commitRunningLink,
  } = useTimerEntries({
    tableId, pageId, wid, startF, endF, durF, noteF, linkF,
    durationUnit, durationValue, linkOpts, linkStart, setupIssue, reload, setErr,
  });
  useEffect(() => { if (lastEvent && Number(lastEvent.table) === Number(tableId)) reload(); }, [lastEvent]);   // eslint-disable-line react-hooks/exhaustive-deps

  const openRec = useOpenRecord();
  const openRecord = (id) => { if (!canOpen) return; openRec({ tableId, rowId: id, pageId, widgetId: wid, layoutId: config.recordLayoutId || null }); };   // T1404: per role

  // T1377: the inputs edit the running stretch unless the user has explicitly
  // said "I am about to start something else".
  // ...and neither does the hand-written entry: `manual` takes the boxes over
  // exactly as `nextMode` does. Measured before this guard existed: pressing
  // Add while a stretch ran silently stamped the RUNNING task's name on the
  // entry being typed, because both were reading the same `note`.
  const editingRunning = !!running && !nextMode && !manual;
  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  const _ufLeafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  // Everything downstream -- the grouped list, the total, and the print
  // publisher -- reads THIS, so the paper prints the filtered day.
  const visibleEntries = useMemo(() => {
    if (!entries || !userFilterTree) return entries;
    return entries.filter(e => evalNode(userFilterTree, e.raw, schemaMap, { leafOverride: _ufLeafOverride }) !== false);
  }, [entries, userFilterTree, schemaMap, _ufLeafOverride]);
  const groups = useMemo(() => groupEntries(visibleEntries || []), [visibleEntries]);
  // T1404: one paint per entry, the tree's channels (T1394): background tint + left border, blink kept.
  const paintEntry = useCallback((e) => {
    if (!e?.raw || !colorRules || (!colorRules.background && !colorRules.leftBorder && !colorRules.backgroundField && !colorRules.leftBorderField)) return null;
    const { border: _border, bg: _bg, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, e.raw, schemaMap, _isDark, true);   // T2479: option colour dimmed in dark
    if (!_border && !_bgColor) return null;
    return { ...(_bgColor ? { backgroundColor: _bgColor } : {}), ...(_ink ?? {}), ...(channelBlinkStyle(_bg, _bgColor, null) ?? {}),
             ...(_border ? { boxShadow: `inset 3px 0 0 ${_border.hue}` } : {}), ...(_border ? (channelBlinkStyle(null, null, _border) ?? {}) : {}) };
  }, [colorRules, schemaMap, _isDark]);

  // T1454: the BANKED seconds, and nothing else. The stretch on the clock is
  // added where it is DRAWN (RunningClock), so this number changes when an entry
  // does -- not once a second. It used to be derived from a ticking `now` held
  // in the widget root, which is what made the whole widget re-render at 1 Hz.
  const closedTotal = useMemo(() => totalSeconds((visibleEntries || []).filter(e => !running || e.id !== running.rowId), null, 0),
    [visibleEntries, running]);
  const actionButtons = widgetActionButtons(buttons);   // T1446
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  // T1398: paper shows WHAT IS ON SCREEN (the maintainer, 2026-09-04) -- today's stretches
  // as the clock lists them. Three rules the contract imposes, none optional:
  //  * no state -> null -> the server prints a placeholder. A time sheet that
  //    quietly printed the whole table would be worse than printing nothing.
  //  * scopeRowIds is ALWAYS sent, empty included: an ABSENT key means "the whole
  //    table" to router_export, so an empty day would print every stretch ever
  //    logged (KL-686). Same shape as the narrowing trap in KL-684.
  //  * the INDIVIDUAL stretches go to paper, never the collapsed groups. Grouping
  //    is a view (T1377); print the rows and the day total reconciles with the
  //    table, print the groups and it stops.
  usePrintState(wid, () => {
    if (setupIssue || !startF) return null;
    // T1404 step 2: the FILTERED list -- the paper prints the day the viewer is
    // looking at, not the day before they picked a tab.
    const list = visibleEntries || [];
    const ids = list.map(e => e.id);
    return {
      // T1444: `kind` is the INSTRUMENT NAME here, matching the six other
      // instruments -- the Timer was the one publishing kind 'view' and
      // relying on viewType to be recognised. That worked only because the
      // dispatcher happens to try viewType as a second candidate; the day
      // timer became a view type as well, a data widget in a timer view would
      // have fallen through to the default table renderer and printed the
      // wrong thing without a word (KL-700). viewType stays: it is what the
      // widget is BEING, kind is what paints it.
      kind: 'timer', viewType: 'timer', tableId,
      scopeRowIds: ids, rowOrder: ids,
      // T1413: the same field set reload() asks for at l.151. LOAD-BEARING are
      // the two direct channels: `backgroundField` / `leftBorderField` colour a
      // row from its CHIP, so the column has to be in the printed row or the
      // chip is simply absent and every entry prints plain -- correct-looking
      // and wrong. The Timer was the only publisher missing them; the other six
      // (list, gallery, kanban, calendar, timeline, tree) already carry both.
      // The rule CONDITIONS are belt-and-braces, added for parity with the tree:
      // the server resolves those with its own id-only query per rule
      // (pdf_paint._color_rule_sets), so they need no column of their own.
      fieldIds: [...new Set([startF, endF, durF, noteF, linkF, primaryF].filter(Boolean).map(f => f.id)
        .concat(colorRuleFieldIds(colorRules), [colorRules?.backgroundField, colorRules?.leftBorderField])
        .filter(Boolean))],
      colorRules: printableColorRules(colorRules),
      filters: devWhere || '',
      timer: {
        // shape the server cannot re-derive from a query: which column means what,
        // the day total the header shows, and whether a stretch is still open.
        cols: { start: startF.id, end: endF?.id || null, dur: durF?.id || null,
                note: noteF?.id || null, link: linkF?.id || null },
        durationUnit: durF && durF.uidt !== 'Duration' ? durationUnit : null,
        // T1454: the day total READ AT PUBLISH TIME. It was a ticking value in
        // the root, and the paper wants the total at the moment the PDF is made
        // -- which is what Date.now() here says, without a per-second render.
        totalSeconds: totalSeconds(list.filter(e => !running || e.id !== running.rowId), running?.startedAt, Date.now()),
        runningRowId: running ? running.rowId : null,
      },
    };
  });


  return (
    <div className="h-full flex flex-col overflow-hidden bg-surface">
      {/* T1446 (the maintainer, 2026-09-06): the same strip the table puts beside its
          title. The header becomes a flex row so the buttons stand next to the
          title, and it now renders when there are buttons but no title -- which
          the `hasHeader` gate alone would have swallowed. */}
      {(hasHeader || actionButtons.length > 0) && (
        <div className="px-2.5 pt-2 shrink-0 flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {hasHeader && (
              <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
                description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
                align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
            )}
          </div>
          {actionButtons.length > 0 && (
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} className="shrink-0 pt-0.5" />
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
      <div data-toolbar className="px-3 py-3 border-b border-line shrink-0" data-timer-panel="1">
        <div className="flex items-center gap-3">
          <div className={'font-mono tabular-nums text-2xl leading-none ' + (running ? 'text-accent' : 'text-fg-faint')} data-timer-clock="1"><RunningClock startedAt={running?.startedAt ?? null} fmt={fmtElapsed} /></div>
          <div className="min-w-0 flex-1 text-xs text-fg-muted truncate">
            {running ? (t('timer.runningSince', { at: hhmm(running.startedAt) }) + (running.linkLabel ? ' · ' + running.linkLabel : '') + (running.note ? ' · ' + running.note : '')) : t('timer.notRunning')}
          </div>
          {running ? (<>
            <button type="button" onClick={stop} disabled={busy} title={t('timer.stopTitle')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 h-8 text-xs font-medium text-accent-fg hover:bg-accent-strong disabled:opacity-50">
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Square size={14} />}{t('timer.stop')}
            </button>
            <button type="button" onClick={discard} disabled={busy} title={t('timer.discardTitle')}
              className="inline-flex items-center gap-1 rounded-lg border border-line px-2 h-8 text-xs text-fg-2 hover:bg-surface-2 disabled:opacity-50">
              <Trash2 size={14} />
            </button>
          </>) : (
            <button type="button" onClick={start} disabled={busy || !!setupIssue} title={setupIssue ?? t('timer.startTitle')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 h-8 text-xs font-medium text-accent-fg hover:bg-accent-strong disabled:opacity-50">
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}{t('timer.start')}
            </button>
          )}
        </div>
        {/* T1376 opened this row while the clock ran; T1377 says WHOSE stretch
            it describes. Running and not in `nextMode`: it is the stretch on the
            clock, and editing it patches that row live. In `nextMode` (or idle)
            it is the stretch about to start. One pair of boxes, one meaning at a
            time -- before this, typing while running looked like it changed the
            running entry and silently did nothing. */}
        {!setupIssue && (noteF || linkF || running) && (
          <div className="mt-2 flex flex-col sm:flex-row gap-2">
            {linkF && <SearchableSelect value={linkId}
              onChange={editingRunning ? commitRunningLink : (v => setLinkId(v ?? ''))}
              options={linkOpts} placeholder={t('timer.workingOn')} clearable className="sm:w-56" />}
            {noteF && <input value={note} onChange={e => setNote(e.target.value)}
              onBlur={editingRunning ? commitRunningNote : undefined}
              onKeyDown={e => {
                if (e.key !== 'Enter') return;
                if (editingRunning) { commitRunningNote(); e.currentTarget.blur(); } else start();
              }}
              placeholder={editingRunning ? t('timer.notePlaceholder') : t('timer.notePlaceholderOptional')} data-timer-note="1"
              // T1457: sm:flex-1, not flex-1 -- below sm this row is a COLUMN, and
              // flex-1's `flex-basis:0%` wins over h-9 on the main axis, so the note
              // field collapsed to the height of its own text (22 px on an iPhone,
              // 36 everywhere else). The select beside it already says sm:w-56.
              className="sm:flex-1 min-w-0 h-9 rounded-lg border border-line bg-surface px-3 text-sm text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none" />}
            {running && !nextMode && (
              <button type="button" onClick={() => { setNextMode(true); setNote(''); setLinkId(''); }} disabled={busy}
                data-timer-switch="1" title={t('timer.startNextTitle')}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-accent px-3 h-9 text-xs font-medium text-accent hover:bg-accent-tint/10 disabled:opacity-50 shrink-0">
                <Play size={14} />{t('timer.startNext')}
              </button>
            )}
            {running && nextMode && (<>
              <button type="button" onClick={start} disabled={busy} data-timer-startnext="1"
                title={t('timer.startAndCloseTitle')}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 h-9 text-xs font-medium text-accent-fg hover:bg-accent-strong disabled:opacity-50 shrink-0">
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}{t('timer.start')}
              </button>
              <button type="button" onClick={() => persist(running)} disabled={busy}
                title={t('timer.keepRunningTitle')} className="rounded-lg border border-line px-2 h-9 text-fg-2 hover:bg-surface-2 shrink-0"><X size={14} /></button>
            </>)}
          </div>
        )}
        {/* T1377: time entered without the clock; the boxes above belong to it. T2547: the row wraps. */}
        {manual && !setupIssue && (
          <div className="mt-2 flex flex-wrap items-center gap-2" data-timer-manual="1">
            <span className="text-2xs text-fg-faint uppercase tracking-wide shrink-0">Add</span>
            <input type="time" value={manual.from} onChange={e => setManual({ ...manual, from: e.target.value })}
              className="h-9 rounded-lg border border-line bg-surface px-2 text-sm tabular-nums text-fg" />
            <span className="text-fg-faint">–</span>
            <input type="time" value={manual.to} onChange={e => setManual({ ...manual, to: e.target.value })}
              className="h-9 rounded-lg border border-line bg-surface px-2 text-sm tabular-nums text-fg" />
            <div className="flex items-center gap-2 shrink-0">
              <button type="button" onClick={addManual} disabled={busy} data-timer-addsave="1"
                className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 h-9 text-xs font-medium text-accent-fg hover:bg-accent-strong disabled:opacity-50">
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}Add
              </button>
              <button type="button" onClick={() => { setManual(null); if (running) persist(running); else { setNote(''); setLinkId(''); } }}
                disabled={busy} title={t('timer.nevermind')} className="rounded-lg border border-line px-2 h-9 text-fg-2 hover:bg-surface-2"><X size={14} /></button>
            </div>
          </div>
        )}
        {(setupIssue || err) && (
          <div className="mt-1.5 flex items-center gap-1.5 text-2xs text-fg-faint"><AlertTriangle size={12} className={err ? 'text-danger' : ''} /><span className="truncate">{err ?? setupIssue}</span></div>
        )}
      </div>
      {showToday && (
        <div className="flex-1 min-h-0 overflow-auto text-xs">
          <div className="flex items-center justify-between px-3 pt-2 pb-1">
            <span className="text-2xs font-medium text-fg-muted uppercase tracking-wide">{t('timer.today')}</span>
            <div className="flex items-center gap-2">
              {!setupIssue && !manual && (
                <button type="button" data-timer-add="1" data-tap
                  onClick={() => { setManual({ from: '', to: '' }); setNote(''); setLinkId(''); }}
                  title={t('timer.addEntryTitle')}
                  className="inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-2xs text-fg-muted hover:bg-surface-2 hover:text-accent">
                  <Plus size={12} />{t('timer.addEntry')}
                </button>
              )}
              <span className="text-2xs tabular-nums text-fg-muted" data-timer-total="1">
                <RunningClock startedAt={running?.startedAt ?? null} base={closedTotal} fmt={fmtSpan} />
              </span>
            </div>
          </div>
          {entries == null && tableId && <div className="px-3 py-2 text-fg-faint">{t('timer.loading')}</div>}
          {entries && entries.length === 0 && <div className="px-3 py-3 text-fg-faint">{t('timer.nothingToday')}</div>}
          <EntryList groups={groups} runningId={running?.rowId ?? null} runningStartedAt={running?.startedAt ?? null} busy={busy} paint={paintEntry}
            onOpen={openRecord} onResume={resume} onDelete={removeEntry} onEditTimes={editTimes} />
        </div>
      )}
    </div>
  );
}
