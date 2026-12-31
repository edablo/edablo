// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * recordWidgets/StepperWidget.jsx -- T1531
 *
 * The record's stage path: where this record stands, what came before, what comes
 * after, and the ONE move this viewer is allowed to make from here.
 *
 * the maintainer, 2026-09-12: the WHOLE path is shown -- past, current and future. He
 * rejected "current and next only" AND the collapsible variant, which is the
 * compromise a reader reaches for once a path has eight stages. So the strip is
 * always complete and the answer to "it gets long" is scrolling, not hiding.
 *
 * The strip itself is StepBar -- the same component the multi-step form uses. It
 * was already there before this widget existed (T711) and the audit missed it by
 * grepping for the NAME (`stepper`, `approval`) instead of the mechanism. One
 * component, two meanings: a form's pages there, a record's status path here.
 */
import { useMemo, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useTranslation } from 'react-i18next';   // T1758: the greyed stage says WHY, and the reason is translated
import { rolesOf } from '../../utils/roles';
import { useGrowToContent } from './useGrowToContent';   // T2396
import StepBar from '../../components/StepBar';
import { SetupIssueStrip, ViewState } from '../../components/WidgetStates';
import { pathSteps, currentIndex, allowedTargets, transitionPatch, resolveStamp, transitionsFor, reachableTargets } from './stepperModel';

export default function StepperWidget({
  config = {}, record = null, schemaMap = {}, rowId = null, onCommitField = null, onAutoHeight = null, gridH = null,
}) {
  const { user } = useAuth();
  const { t } = useTranslation('common');
  const growRef = useGrowToContent(onAutoHeight, gridH);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);   // {rowId, lines}: the widget is not remounted when the card moves to another record

  const { fieldId = '', transitions: legacyTransitions = null, stamp = null, pathOnly = false } = config;
  const field = fieldId ? schemaMap[String(fieldId)] : null;
  const steps = useMemo(() => pathSteps(field), [field]);
  const index = useMemo(() => currentIndex(steps, record ? record[field?.title] : null), [steps, record, field]);
  // T1756: the rules come from the FIELD now (config is the pre-migration
  // fallback, resolved inside transitionsFor). Reading `config.transitions`
  // directly here is what made this widget the only place the rule existed.
  const transitions = useMemo(() => transitionsFor(field, legacyTransitions), [field, legacyTransitions]);
  // T1758: every stage, annotated -- so the widget can OFFER the reachable ones
  // and SHOW the rest greyed with the reason. `targets` (allowedTargets) stays
  // the permission answer; this is the presentation one, and it is built on that
  // so the two cannot disagree.
  const stages = useMemo(
    () => reachableTargets({ steps, value: record ? record[field?.title] : null, roles: rolesOf(user), rules: transitions }),
    [steps, record, field, user, transitions]);
  const targets = useMemo(
    () => allowedTargets({ steps, index, roles: rolesOf(user), rules: transitions }),
    [steps, index, user, transitions]);

  // Setup problems are named, never silent: a chapter that saves into nothing is
  // the failure T1437/T1463 were opened for.
  if (!fieldId) return <SetupIssueStrip issue="Pick the single-select field that holds the stage path." />;
  if (!field) return <SetupIssueStrip issue="The configured field is gone from this table." />;
  if (!steps.length) return <SetupIssueStrip issue="That field is not a single-select, or has no options — a path needs options." />;

  const move = async (to) => {
    if (!onCommitField || busy) return;
    const st = resolveStamp(stamp, schemaMap);   // T2543: ids -> live titles; T2063: a date-only column
    const patch = transitionPatch({ fieldTitle: field.title, to, stamp: st, user, atIsDate: st.atIsDate });
    if (!patch) return;
    setBusy(true); setErr(null);
    try {
      // The record surface's OWN write path, not a second one: commitField is what
      // a cell edit uses, so this keeps its field-level write gate, its audit diff
      // and its SSE fan-out.
      // ⚠ KNOWN GAP, named rather than hidden: commitField writes ONE field, so a
      // configured stamp costs extra calls and the three writes are not atomic --
      // a refused stamp leaves the stage already moved. The action path (T1528
      // `setValues`) refuses WHOLLY and is the shape this wants; it needs a
      // multi-field commit on this surface, which does not exist yet.
      // T2543: commitField does not throw, it RETURNS the reason of a refusal.
      const lines = [];
      let moved = true;
      for (const [title, value] of Object.entries(patch)) {
        const refused = await onCommitField(title, value);
        if (refused) lines.push(t('recordLayout.saveFailedWith', { reason: title + ': ' + refused }));
        if (refused && title === field.title) { moved = false; break; }   // no move, so nothing to stamp
      }
      if (moved) st.missing.forEach((label) => lines.push(t('errors.stamp_field_missing', { label })));
      if (lines.length) setErr({ rowId, lines });
    } catch (e) {
      setErr({ rowId, lines: [String(e?.message || e)] });
    } finally { setBusy(false); }
  };

  return (
    <div ref={growRef} className="flex flex-col gap-2 min-w-0">
      <StepBar steps={steps.map((s) => s.label)} index={index} label="Record stage" />
      {index < 0 && (
        <ViewState className="text-2xs">
          {/* T2494: a NEW record has no stage yet; nothing was renamed or removed */}
          {record?.[field.title] == null || record[field.title] === ''
            ? 'No stage chosen yet.'
            : 'This record\'s value is not one of the stages — it was renamed or removed.'}
        </ViewState>
      )}
      {/* T2742: `pathOnly`: no rule at all = no move from here, so no row of buttons that can never be pressed */}
      {!(pathOnly && !transitions.length) && stages.length > 0 && (
        <div className="flex items-center gap-1.5 flex-wrap" data-toolbar>
          {stages.map((s) => {
            // The stage the record is ON is not a button (moving there is not a
            // move); every OTHER stage appears either as an action or greyed with
            // the reason. Absent = indistinguishable from a stage the field does
            // not have, which is the reading the maintainer's decision removes.
            if (s.value === (record ? record[field?.title] : null)) return null;
            const can = s.reachable && targets.some((t) => t.value === s.value);
            const why = can ? undefined
              : (s.from ? t('errors.transition_unavailable_from', { from: s.from })
                        : t('errors.transition_unavailable'));
            return (
              <button key={s.value} type="button" disabled={busy || !can} title={why}
                      onClick={can ? () => move(s.value) : undefined} data-tap
                      className={'inline-flex items-center gap-1 px-2 h-7 rounded-lg text-xs disabled:opacity-40 '
                        + (can ? 'bg-accent text-accent-fg' : 'border border-line text-fg-faint cursor-not-allowed')}>
                {s.label}
              </button>
            );
          })}
        </div>
      )}
      {err && err.rowId === rowId && (
        <div role="alert" data-stage-error="" className="text-2xs text-danger leading-snug">
          {err.lines.map((l) => <div key={l}>{l}</div>)}
        </div>
      )}
    </div>
  );
}
