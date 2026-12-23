// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/AlertBoard/index.jsx
// T1311: Alert board -- not another chart: a list of things that need a
// reaction. Each RULE names a table, a filter, a number over the matching
// rows (count, sum, ...) and a threshold; the board shows the rules whose
// number crosses their threshold at the top, in red or amber, with the
// number itself, and a click opens the very rows behind it (the same
// filtered list a stat tile opens). Rules that are quiet sit below, greyed,
// so "nothing is wrong" is visible rather than silent. Values come from the
// stat tile's aggregate, and every rule on the board rides ONE batched POST
// per evaluation rather than a request of its own (T1451).
//
// config keys: rules [{key, label, tableId, aggregation, field, filters,
//   op, threshold, severity, quietLabel}], refreshSec, showQuiet, plus the
//   CommonFields chrome.

import { useState, useEffect, useMemo, useRef, useContext, useCallback } from 'react';
import usePrintState from '../../hooks/usePrintState';   // T1403: the board is what this widget shows
import { BellRing, Bell, CheckCircle2, Loader2, AlertTriangle, ExternalLink, RefreshCw } from 'lucide-react';   // T1468: refresh is an action, so it gets an icon
import { batchedAggregateGet } from '../../state/aggregateBatch';   // T1451: N rules ride ONE POST, not N GETs
import { PageIdContext } from '../../context/PageIdContext';
import { usePageSSE } from '../../hooks/usePageSSE';
import WidgetHeader from '../../components/WidgetHeader';
import { HEADING_SIZE } from '../../utils/textSizes';
import { fmtNumber } from '../../components/table/columnHelpers';
import { useTranslation } from 'react-i18next';   // T1447
import { ruleState, boardSummary, OPS } from './alertModel';   // T1468: OPS carries the sentence form of each operator
import { EMPTY_LIST } from '../../utils/stableEmpty';   // T1419 / KL-698: a literal [] default is a new reference per render -> the effect loops

const SEV = {
  red:   { row: 'border-l-red-500 bg-red-500/5', icon: 'text-red-500', pill: 'bg-red-500 text-white', label: 'Action' },   /* edablo-lint-allow-literal: alert semantics, not chrome */
  amber: { row: 'border-l-amber-500 bg-amber-500/5', icon: 'text-amber-500', pill: 'bg-amber-500 text-white', label: 'Watch' },
  info:  { row: 'border-l-accent bg-accent-tint/10', icon: 'text-accent', pill: 'bg-accent text-accent-fg', label: 'Note' },
};
// T1468: the rule's second line used to read "Threshold gt 0" -- `r.op` is the
// stored KEY, and alertModel already carries the sentence form for the config
// editor. With the label the line reads "10 is more than 0": the value, the
// comparison and the threshold, in the order a person says them.
// T1447: translated ON TOP of alertModel, not instead of it. OPS stays the English
// source of the sentence (T1468 and test_ui_wording both depend on that), and it is
// handed to t() as the defaultValue -- so a locale missing an operator renders the
// English SENTENCE rather than a raw key.
const opLabel = (op) => (OPS.find(o => o.value === (op || 'gt'))?.label ?? String(op || '>'));
const opText = (t, op) => t('alertBoard.op.' + (op || 'gt'), { defaultValue: opLabel(op) });

const fmtVal = v => (typeof v === 'number' && isFinite(v)) ? fmtNumber(v, Number.isInteger(v) ? 0 : 2, 'space_comma') : (v == null ? '—' : String(v));

export default function AlertBoardWidget({ config = {}, widgetId = null, actionWidgetId = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    rules = EMPTY_LIST, refreshSec = 60, showQuiet = true,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const tables = useMemo(() => [...new Set(rules.map(r => r.tableId).filter(Boolean).map(Number))], [rules]);
  const { lastEvent } = usePageSSE(pageId, tables);
  const [values, setValues] = useState({});   // key -> {value, error, at}
  const [busy, setBusy] = useState(false);
  const gen = useRef(0);

  const evaluate = useCallback(async () => {
    const live = rules.filter(r => r.key && r.tableId);
    if (!live.length) { setValues({}); return; }
    const g = ++gen.current; setBusy(true);
    const out = {};
    await Promise.all(live.map(async r => {
      try {
        const q = { tableId: String(r.tableId), aggregation: r.aggregation || 'count_records', field: r.field || '', filters: r.filters ? JSON.stringify(r.filters) : '' };
        if (pageId) q.pageId = pageId;
        if (wid) q.widgetId = wid;
        // T1451: ten rules used to be ten parallel GETs on every mount and on
        // every poll -- the 2026-08-10 incident class (22 aggregate GETs in
        // 80s from one browser) with a newer widget. The batcher folds them
        // into one POST /api/widget-aggregate/batch, which calls the SAME
        // get_stat() per item with the rule's own pageId/widgetId, so role
        // gating is untouched. `/api/stat` and `/api/widget-aggregate` are two
        // decorators on that one function, so this is a transport change only.
        // Two rules with an identical query share one slot and one answer.
        // A soft `{value, error}` (e.g. "field required") arrives as a
        // REJECTION here rather than a resolved body -- the catch below builds
        // the same {value:null, error} the resolved branch used to.
        const res = await batchedAggregateGet(q, { noOfflineReport: true });
        out[r.key] = { value: res?.value ?? null, error: res?.error ?? null, at: Date.now() };
      } catch (e) {
        out[r.key] = { value: null, error: e?.message || t('alertBoard.evalFailed'), at: Date.now() };
      }
    }));
    if (g === gen.current) { setValues(out); setBusy(false); }
  }, [rules, pageId, wid, t]);
  useEffect(() => { evaluate(); }, [evaluate]);
  useEffect(() => {
    const s = Math.max(15, Number(refreshSec) || 60);
    const t = setInterval(evaluate, s * 1000);
    return () => clearInterval(t);
  }, [evaluate, refreshSec]);
  useEffect(() => { if (lastEvent && tables.includes(Number(lastEvent.table))) evaluate(); }, [lastEvent]);   // eslint-disable-line react-hooks/exhaustive-deps

  // T1468: "checked 12:41" answers the question the re-check button raises. The
  // timestamp is already stored per rule (values[key].at); the newest one is when
  // this board last learned anything.
  const lastChecked = useMemo(() => {
    const ats = Object.values(values).map(v => v?.at).filter(Boolean);
    if (!ats.length) return null;
    const d = new Date(Math.max(...ats));
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }, [values]);

  const items = useMemo(() => {
    const order = { red: 0, amber: 1, info: 2 };
    return rules.filter(r => r.key).map(r => {
      const v = r.tableId ? values[r.key] : undefined;   // the table was taken away: an old answer is not this rule's
      const state = ruleState(r, v);
      return { rule: r, v, state, firing: state === 'firing', unchecked: state === 'unset' || state === 'error' };
    }).sort((a, b) => {
      const rank = (i) => (i.firing ? 0 : i.unchecked ? 1 : 2);   // T2549: a rule that checks nothing stands above the quiet ones
      const fa = rank(a), fb = rank(b);
      if (fa !== fb) return fa - fb;
      return (order[a.rule.severity] ?? 2) - (order[b.rule.severity] ?? 2);
    });
  }, [rules, values]);
  const sum = boardSummary(items.map(i => i.state));
  const firingCount = sum.firing;
  // T2549: what a rule without an answer says instead of "Within limits".
  const noAnswer = (r, v, state) => (state === 'unset' ? t('alertBoard.chooseTable') : (v?.error || ''));

  // T1403: an alert board is not a view over rows -- it is a set of OBSERVATIONS.
  // Each rule's number came from an aggregate this viewer ran at a moment in
  // time, so the sub-object IS the state (the scanner's shape, not the
  // scheduler's ids).
  //
  // The values travel, and that is deliberate rather than a shortcut. The
  // calculator can re-run its formulas server-side because they are PURE; an
  // alert's number is a live query whose answer moves. Re-running it at print
  // time would put a different figure on paper from the one the reader reacted
  // to, which breaks the rule the print is for ("what I see on screen"). What
  // is printed is the observation, not a fresh one.
  //
  // `showQuiet` is honoured here so paper carries the rows the screen carries;
  // no rules configured at all -> null -> placeholder.
  usePrintState(wid, () => {
    if (!items.length) return null;
    return {
      kind: 'alerts',
      alerts: {
        firing: firingCount,
        total: items.length,
        unchecked: sum.unchecked,
        rules: items.filter(({ firing, unchecked }) => firing || unchecked || showQuiet).map(({ rule: r, v, firing, state }) => ({
          key: r.key,
          label: r.label || r.key,
          severity: r.severity || 'info',
          firing: !!firing,
          value: v && v.error == null ? v.value : null,
          error: noAnswer(r, v, state),
          op: r.op || '>',
          threshold: r.threshold,
          quietLabel: r.quietLabel || '',
        })),
      },
    };
  });

  const open = (r) => {
    window.dispatchEvent(new CustomEvent('edablo:stat-click', { detail: {
      // T1344: deliberately NO widgetId. It used to send `<board>:<ruleKey>`,
      // which names no widget anywhere: on any reload the /sp/ segment stayed
      // `resolving` (blank panel, stuck URL) and the panel's PDF export asked the
      // server for a widget that does not exist. Naming the BOARD here would be
      // worse still -- /sp/<board> would reopen cold onto the board's own config
      // (a rules array, not a stat config). A rule drill is per-RULE state that
      // lives only in memory, so the host mints a throwaway URL id for it.
      // The board travels separately, as what AUTHORISES this list server-side.
      ownerWidgetId: wid || null,
      ruleKey: r.key,
      config: { tableId: String(r.tableId), filters: r.filters ?? null, aggregation: r.aggregation || 'count_records', field: r.field || '', title: r.label || t('alertBoard.defaultTitle'), titleMode: 'visible', listTable: r.listTable ?? undefined },
    } }));
  };

  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  return (
    <div className="h-full flex flex-col overflow-hidden bg-surface" data-alert-board="1">
      {hasHeader && (
        <div className="px-2.5 pt-2 shrink-0">
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
            description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
            align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
        </div>
      )}
      <div data-toolbar className="flex items-center gap-2 px-2.5 py-1.5 border-b border-line shrink-0 text-xs">
        {firingCount > 0
          ? <><BellRing size={14} className="text-danger" /><span className="font-medium text-fg" data-alert-summary="1">{t('alertBoard.needReaction', { count: firingCount, total: items.length })}</span></>
          : sum.kind === 'unchecked'
            ? <><AlertTriangle size={14} className="text-fg-faint" /><span className="text-fg-muted" data-alert-summary="1">{t('alertBoard.notChecked', { count: sum.unchecked, total: sum.total })}</span></>
            : <><CheckCircle2 size={14} className="text-fg-faint" /><span className="text-fg-muted" data-alert-summary="1">{sum.kind === 'none' ? t('alertBoard.noRules') : sum.kind === 'pending' ? '…' : t('alertBoard.allQuiet')}</span></>}
        {busy && <Loader2 size={12} className="animate-spin text-fg-faint ml-1" />}
        {/* T1468: an action, dressed as one. Grey 10px lowercase text reads as a
            status line, not as a button -- it was the only text-link control among
            the new widgets, where every other toolbar action is an icon with a
            title (Tree's ChevronsUpDown, Timeline's Maximize2). The timestamp next
            to it answers the question the button raises: "checked when?" */}
        {lastChecked && <span className="ml-auto text-2xs text-fg-faint tabular-nums" data-alert-checked="1">{t('alertBoard.checkedAt', { at: lastChecked })}</span>}
        <button type="button" onClick={evaluate} data-tap=""
          className={'inline-flex items-center justify-center h-7 w-7 rounded-lg border border-line text-fg-2 hover:bg-surface-2 ' + (lastChecked ? '' : 'ml-auto ')}
          title={t('alertBoard.recheck')} aria-label={t('alertBoard.recheck')}>
          <RefreshCw size={14} />
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-auto text-xs">
        {items.length === 0 && <div className="px-3 py-6 text-center text-fg-faint"><Bell size={26} className="mx-auto mb-2" />{t('alertBoard.setupEmpty')}</div>}
        {items.map(({ rule: r, v, firing, unchecked, state }) => {
          if (!firing && !unchecked && !showQuiet) return null;
          const canOpen = state !== 'unset';   // T2549: no table, no rows behind it
          const sev = SEV[r.severity] || SEV.info;
          return (
            <div key={r.key} {...(canOpen ? { role: 'button', tabIndex: 0, onClick: () => open(r), onKeyDown: e => { if (e.key === 'Enter') open(r); }, title: t('alertBoard.openRows') } : {})}
              data-alert-rule={r.key} data-alert-firing={firing ? '1' : '0'} data-alert-state={state}
              className={'flex items-center gap-2 px-2.5 py-2 border-b border-line border-l-2 ' + (canOpen ? 'cursor-pointer hover:bg-surface-2 ' : '') + (firing ? sev.row : 'border-l-transparent')}>
              {firing ? <BellRing size={14} className={'shrink-0 ' + sev.icon} /> : unchecked ? <AlertTriangle size={14} className="shrink-0 text-fg-faint" /> : <CheckCircle2 size={14} className="shrink-0 text-fg-faint" />}
              <div className="min-w-0 flex-1">
                <div className={'truncate ' + (firing ? 'font-medium text-fg' : 'text-fg-2')}>{r.label || r.key}</div>
                <div className="text-2xs text-fg-faint truncate">{unchecked ? noAnswer(r, v, state) : state === 'pending' ? '…' : (firing ? fmtVal(v?.value) + ' ' + opText(t, r.op) + ' ' + fmtVal(r.threshold) : (r.quietLabel || t('alertBoard.withinLimits')))}</div>
              </div>
              <span className={'shrink-0 rounded-lg px-2 h-6 inline-flex items-center text-2xs font-semibold tabular-nums ' + (firing ? sev.pill : 'bg-surface-2 text-fg-2')} data-alert-value={r.key}>{state === 'unset' ? '—' : v ? fmtVal(v.value) : '…'}</span>
              {canOpen && <ExternalLink size={12} className="shrink-0 text-fg-faint" />}
            </div>
          );
        })}
      </div>
    </div>
  );
}
