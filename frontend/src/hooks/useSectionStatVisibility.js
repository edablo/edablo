// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSectionStatVisibility.js
// T1076 S1: the STAT arm of conditional section visibility.
//
// The record arm (T1073) answers synchronously -- the row is already in memory,
// so `evalNode` returns a verdict during render and a section is never briefly
// wrong. This arm has to ASK, which introduces the only genuinely new problem in
// the feature: for a moment there is no answer, and something has to be on
// screen anyway.
//
// THE POLICY, and why it is this way round:
//
//   1. NO ANSWER YET -> DO NOT RENDER (T1081, the maintainer). The earlier policy was the
//      opposite -- show until told otherwise -- and it was reasoned about the
//      wrong object. For a BADGE, appearing and vanishing costs one pill in the
//      corner of a header. For a SECTION it costs half a screen and shoves
//      everything below it, so the identical choice produces a page that visibly
//      twitches on every load. The condition is answered first and the section
//      renders after, which is what a reader expects of something that either
//      belongs on the page or does not.
//
//      A section carrying NO stat rule is untouched: it renders at once, as it
//      always did. Only a section that asked a question waits for the answer.
//
//   1b. ...BUT NOT FOREVER. PENDING_GRACE_MS after the question is asked, an
//      unanswered section is shown anyway. Waiting is a nicety; hiding content
//      because a request got lost is a lie about the data, and this mechanism is
//      explicitly NOT a permission. The batch normally returns in one round trip,
//      so the timer is a backstop, not a schedule.
//
//   2. ANSWER, THEN A FAILED REFETCH -> KEEP THE OLD ANSWER. Deliberately NOT
//      fail-open. Fail-open is about never having been told; this is about
//      losing contact with something already known. Reverting to `show` on every
//      dropped request would make a section blink on each hiccup, and a blinking
//      section is worse than a stale one -- the reader learns to distrust the
//      whole page rather than one number.
//
// Everything else is the badge's machinery on purpose: batchedAggregateGet
// coalesces every section, badge and tile in one flush window into a single
// POST /batch (T984 S5), so a page with a dozen conditional sections costs one
// request, and usePageSSE makes the answer live instead of merely correct.
import { useEffect, useMemo, useRef, useState } from 'react';
import { batchedAggregateGet } from '../state/aggregateBatch';
import { usePageSSE } from '../hooks/usePageSSE';
import { toWhereString } from '../components/FilterControl/utils';

// One aggregate compared to one threshold. Mirrors STAT_RULE_OPS in
// backend/form_visibility.py -- the same subset, so a rule that normalize
// accepted cannot be one this cannot run. An operator from a newer build falls
// through to `true`: unknown means unanswerable, and unanswerable means show.
export function evalStatRule(value, rule) {
  const op = rule?.operator;
  if (!op) return true;
  if (op === 'empty') return value == null || value === 0;
  if (op === 'not_empty') return value != null && value !== 0;
  const a = Number(value);
  const b = Number(rule.value);
  if (!Number.isFinite(a) || !Number.isFinite(b)) return true;
  switch (op) {
    case 'equal':                 return a === b;
    case 'not_equal':             return a !== b;
    case 'higher_than':           return a > b;
    case 'higher_than_or_equal':  return a >= b;
    case 'lower_than':            return a < b;
    case 'lower_than_or_equal':   return a <= b;
    default:                      return true;
  }
}

function statQuery(vw, { pageId, sectionId, hostTable, hostRow }) {
  const stat = vw?.stat ?? {};
  const tableId = stat.tableId ?? null;
  if (tableId == null) return null;
  const linkField = stat.linkField || '';
  const scoped = hostTable != null && hostRow != null && !!linkField;
  // A link-scoped rule with nothing to scope TO must not fall back to counting
  // the whole table -- that answers a different, much larger question. It simply
  // does not ask, and the section stays visible by policy 1.
  if (linkField && !scoped) return null;
  const q = { tableId, aggregation: stat.aggregation || 'count_records', pageId, widgetId: sectionId };
  if (stat.field) q.field = stat.field;
  const where = stat.filters?.conditions?.length ? toWhereString(stat.filters) : '';
  if (where) q.where = where;
  if (stat.filters) q.filters = JSON.stringify(stat.filters);
  if (scoped) { q.hostTable = hostTable; q.hostRow = hostRow; q.linkField = linkField; }
  return q;
}

/**
 * sections: [{ id, header }] OR [{ id, config }] -- T1141 S10, either shape. A
 * section keeps its rule on the header, a widget on its config; the hook reads
 * whichever is present, so a caller can pass sections, widgets, or a list it
 * built from both.
 * Returns a map of id -> verdict, with THREE meanings:
 *   absent    - visible (no rule, rule says yes, or the grace timer expired)
 *   false     - the rule says no
 *   'pending' - asked, not answered yet: render nothing at all
 * Absent stays the "nothing to do here" case, so a caller that only knows about
 * `false` still behaves sanely for every section without a rule.
 */
const PENDING_GRACE_MS = 1500;

function useSectionStatVisibility(sections, { pageId = null, hostTable = null, hostRow = null, enabled = true } = {}) {
  const [verdicts, setVerdicts] = useState({});
  // The rules, reduced to what actually changes the QUESTION. Keyed by section so
  // a re-render that only moves a widget cannot restart every aggregate.
  const rules = useMemo(() => {
    const out = [];
    for (const item of (sections || [])) {
      // T1141 S10: read BOTH shapes. A section carries the rule on its header, a
      // widget on its config; everything after this line is identical, because
      // the question a stat rule asks does not depend on what is asking it.
      // Keeping one hook rather than cloning it for widgets is the same call
      // T1073 made about evalNode -- a second copy is a second thing to keep in
      // step with backend/form_visibility.py's STAT_RULE_OPS.
      // T1749 adds the THIRD shape: a page view (tab) carries the rule on itself,
      // because WidgetConfigPanel patches the view object directly. Same argument
      // as T1141 S10 above -- the question a stat rule asks does not depend on
      // what is asking it, so a third read beats a third copy of this hook.
      const vw = item?.header?.visibleWhen ?? item?.config?.visibleWhen ?? item?.visibleWhen;
      if (vw?.source !== 'stat') continue;
      const q = statQuery(vw, { pageId, sectionId: item.id, hostTable, hostRow });
      // S0 GUARD, inherited from SectionBadges and NOT to be softened:
      // is_widget_accessible opens `if not page_id or not widget_id: return True`,
      // so a request missing either value SKIPS the permission gate entirely. A
      // rule that cannot name its page and its section must issue no request at
      // all rather than fall back to an unscoped read.
      if (!q || !pageId || !item.id) continue;
      out.push({ id: item.id, q, rule: vw.rule });
    }
    return out;
  }, [sections, pageId, hostTable, hostRow]);
  const sig = useMemo(() => JSON.stringify(rules.map(r => [r.id, r.q, r.rule])), [rules]);
  const rulesRef = useRef(rules);
  useEffect(() => { rulesRef.current = rules; }, [rules]);

  useEffect(() => {
    if (!enabled || !rulesRef.current.length) { setVerdicts({}); return; }
    let alive = true;
    // Every ruled section starts PENDING, so nothing with a question on it
    // reaches the screen before its answer. Only ids we are actually about to
    // ask about -- a section already answered keeps its verdict across a
    // re-render instead of blinking back to pending.
    setVerdicts(p => {
      const n = { ...p };
      for (const r of rulesRef.current) if (!(r.id in n)) n[r.id] = 'pending';
      return n;
    });
    const grace = setTimeout(() => {
      if (!alive) return;
      setVerdicts(p => {
        const n = { ...p };
        let touched = false;
        for (const k of Object.keys(n)) if (n[k] === 'pending') { delete n[k]; touched = true; }
        return touched ? n : p;
      });
    }, PENDING_GRACE_MS);
    const run = () => {
      if (document.visibilityState === 'hidden') return;
      for (const r of rulesRef.current) {
        batchedAggregateGet(r.q)
          .then(res => {
            if (!alive) return;
            const ok = evalStatRule(res?.value ?? null, r.rule);
            // Policy 1 in one line: only a NO is recorded. A yes removes the
            // entry rather than storing `true`, so "visible" has exactly one
            // representation and no caller has to know which one it got.
            setVerdicts(p => {
              if (ok) { if (!(r.id in p)) return p; const n = { ...p }; delete n[r.id]; return n; }
              return p[r.id] === false ? p : { ...p, [r.id]: false };
            });
          })
          // Policy 2: a failed refetch changes nothing. No catch body, on purpose.
          .catch(() => {});
      }
    };
    const t = setTimeout(run, 200 + Math.floor(Math.random() * 600));
    const poll = setInterval(run, 20000);
    document.addEventListener('visibilitychange', run);
    return () => { alive = false; clearTimeout(t); clearTimeout(grace); clearInterval(poll);
                   document.removeEventListener('visibilitychange', run); };
  }, [sig, enabled]);

  // Live, not merely correct. Watch every target table, plus the host table when
  // anything is record-scoped: target rows move the aggregate, and an edit to the
  // host row changes which rows are even linked. String() on both sides -- SSE
  // table ids arrive as number OR string (the T1017 trap, and the reason a plain
  // === would silently never match).
  const watchIds = useMemo(() => {
    const s = new Set();
    for (const r of rules) if (r.q.tableId != null) s.add(String(r.q.tableId));
    if (hostTable != null && hostTable !== '') s.add(String(hostTable));
    return [...s];
  }, [rules, hostTable]);
  const { lastEvent } = usePageSSE(pageId, watchIds);
  useEffect(() => {
    if (!lastEvent || !enabled) return;
    if (!watchIds.some(t => t === String(lastEvent.table))) return;
    let alive = true;
    for (const r of rulesRef.current) {
      batchedAggregateGet(r.q)
        .then(res => {
          if (!alive) return;
          const ok = evalStatRule(res?.value ?? null, r.rule);
          setVerdicts(p => {
            if (ok) { if (!(r.id in p)) return p; const n = { ...p }; delete n[r.id]; return n; }
            return p[r.id] === false ? p : { ...p, [r.id]: false };
          });
        })
        .catch(() => {});
    }
    return () => { alive = false; };
    // lastEvent ALONE, same posture as the badge and the tile: this effect reacts
    // to an event, it does not track state. Adding the other values would refire
    // it on unrelated re-renders and turn one push into a burst of requests.
  }, [lastEvent]);

  return verdicts;
}

/** Whether the answer takes the section off the screen: not answered yet, or "no" with the outcome Hide. */
export const statHidesSection = (sec, verdicts) => verdicts?.[sec?.id] === 'pending'
  || (verdicts?.[sec?.id] === false && sec?.header?.visibleWhenMode !== 'collapse');

// T1500: the named export beside this default had no importer -- every caller
// takes the default. Two ways in for one function meant two styles in the tree
// and a false "unused" in every dead-code scan. T1348 removed sixteen of these;
// five survived because the hook NAMES appear in docs, so a repo-wide grep
// found them and the scan could not tell a doc mention from a call.
export default useSectionStatVisibility;
