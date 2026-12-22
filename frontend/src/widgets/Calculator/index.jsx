// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calculator/index.jsx
// T1310: What-if calculator -- named inputs, formulas, results, nothing
// persisted. The designer defines the inputs (number or a choice) and the
// formulas in the panel's formula language (`field('Price') * field('Qty')`,
// the same evaluator as the Raw Data preview); the viewer types numbers and
// reads the answers. Quotes, margins, instalments -- the sheet people keep
// next to the panel, without leaving it.
//
// config keys: inputs [{key, label, kind 'number'|'select', default, min, max,
//   step, options [{value,label}]}], outputs [{key, label, formula, prefix,
//   suffix, decimals}], plus the CommonFields chrome. Evaluation happens on
//   the server (POST /api/calc/eval) so the formula language has one home.

import { useState, useEffect, useMemo, useRef, useContext } from 'react';
import { Calculator, AlertTriangle, RotateCcw, Loader2 } from 'lucide-react';
import { apiPost } from '../../api/client';
import { PageIdContext } from '../../context/PageIdContext';
import WidgetHeader from '../../components/WidgetHeader';
import { HEADING_SIZE } from '../../utils/textSizes';
import { useTranslation } from 'react-i18next';   // T1447
import { fmtNumber } from '../../components/table/columnHelpers';   // the grid's own number rendering
import usePrintState from '../../hooks/usePrintState';   // T1399: paper reproduces this screen
import { useHeightCap } from '../useHeightCap';   // T1465: the same height channel the tree uses
import { EMPTY_LIST } from '../../utils/stableEmpty';   // T1419 / KL-698: a literal [] default is a new reference per render -> the effect loops
import { btnCls } from '../../components/fieldDensity';   // T1491: the ghost button, from the same density map as the boxes beside it

const DEBOUNCE_MS = 250;

// The row the evaluator sees: keyed by LABEL, because that is what field('...')
// reads. Built in one place so the print state cannot answer a different
// question than the screen did (T1399).
function evalRow(inputs, values) {
  const row = {};
  for (const i of inputs) {
    const raw = values[i.key];
    row[i.label || i.key] = i.kind === 'select'
      ? (isNaN(Number(raw)) || raw === '' ? raw : Number(raw))
      : (raw === '' || raw == null ? 0 : Number(raw));
  }
  return row;
}

// T2174: the browser's own min/max on <input type=number> only steer the
// spinner arrows -- a typed 15 in a 0..10 box went straight into the formula.
// One check, used by the field (message) and the evaluation (skip), so the two
// cannot disagree about what "out of range" means. Empty is not out of range:
// it already reads as 0 in evalRow and has no number to compare.
function rangeIssue(i, raw) {
  if (i.kind === 'select' || raw === '' || raw == null) return null;
  const n = Number(raw);
  if (!Number.isFinite(n)) return null;
  if (i.min != null && i.min !== '' && n < Number(i.min)) return { kind: 'belowMin', min: i.min };
  if (i.max != null && i.max !== '' && n > Number(i.max)) return { kind: 'aboveMax', max: i.max };
  return null;
}

function fmtResult(v, o) {
  if (v == null || v === '') return '—';
  const n = Number(String(v).replace(/\s/g, '').replace(',', '.'));
  const body = Number.isFinite(n) && String(v).trim() !== '' && /^[\s\d.,-]+$/.test(String(v))
    ? fmtNumber(n, o.decimals == null ? (Number.isInteger(n) ? 0 : 2) : Number(o.decimals), o.separator ?? 'SPACE_COMMA')
    : String(v);
  return (o.prefix ? o.prefix + ' ' : '') + body + (o.suffix ? ' ' + o.suffix : '');
}

export default function CalculatorWidget({ config = {}, widgetId = null, actionWidgetId = null, onHeightChange = null, fullBleed = false }) {
  const { t } = useTranslation('common');   // T1447
  const {
    inputs = EMPTY_LIST, outputs = EMPTY_LIST,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  useContext(PageIdContext);
  const defaults = useMemo(() => Object.fromEntries(inputs.map(i => [i.key, i.default ?? (i.kind === 'select' ? (i.options?.[0]?.value ?? '') : 0)])), [inputs]);
  const [values, setValues] = useState(defaults);
  const [results, setResults] = useState({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const gen = useRef(0);
  const rootRef = useRef(null);
  const scrollRef = useRef(null);
  useEffect(() => { setValues(defaults); }, [defaults]);

  const issues = useMemo(() => Object.fromEntries(inputs.map(i => [i.key, rangeIssue(i, values[i.key])]).filter(([, v]) => v)), [inputs, values]);
  const outOfRange = Object.keys(issues).length > 0;

  useEffect(() => {
    if (!outputs.length) { setResults({}); return undefined; }
    const g = ++gen.current;
    // T2174: a result computed from a value outside its range is a wrong
    // answer that looks right -- show none until the input is fixed.
    if (outOfRange) { setResults({}); setBusy(false); setErr(null); return undefined; }
    const t = setTimeout(() => {
      setBusy(true);
      const numeric = evalRow(inputs, values);
      apiPost('/api/calc/eval', { inputs: numeric, formulas: outputs.filter(o => o.key).map(o => ({ key: o.key, formula: o.formula || '', label: o.label || '' })) })
        .then(r => { if (g === gen.current) { setResults(r?.results ?? {}); setErr(null); } })
        .catch(e => { if (g === gen.current) setErr(e?.message || t('calculator.failed')); })
        .finally(() => { if (g === gen.current) setBusy(false); });
    }, DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [values, inputs, outputs, outOfRange]);

  usePrintState(actionWidgetId || widgetId, () => (
    (inputs.length || outputs.length) ? { kind: 'calculator', values: evalRow(inputs, values) } : null
  ));

  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  const dirty = inputs.some(i => String(values[i.key] ?? '') !== String(defaults[i.key] ?? ''));

  // T1465: this widget's RESULTS are the reason it exists, and in a fixed box
  // they sat below the fold -- on a phone the viewport held the inputs and not a
  // single answer, with nothing on screen saying there was more. It reports its
  // content height like the tree (T1386) and pivot (T1031 S9) do, so the box
  // grows to fit; `defaultAuto` because a calculator that hides its answers by
  // default is not a smaller version of the feature, it is the feature missing.
  // A designer who wants a fixed box still gets one -- HeightModeControl in the
  // Display chapter writes autoHeight:false and this hook honours it.
  // contentKey counts inputs AND outputs: adding either changes the height, and
  // a result appearing (or an error replacing it) changes it too.
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    // T2181: +1 -- contentKey 0 tells the hook "nothing to measure yet" and it
    // reports a 40 px placeholder, which is right for a cell-FILLING spinner but
    // not for this widget: its empty state ("add inputs and formulas") is
    // intrinsic, so measuring it is correct. With 0 the empty calculator was
    // pinned at ~5 rows and its own message was cut off (tester row #43).
    contentKey: 1 + inputs.length + outputs.length + Object.keys(results).length,
    defaultAuto: true, fullBleed,
  });

  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden bg-surface">
      {hasHeader && (
        <div className="px-2.5 pt-2 shrink-0">
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
            description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
            align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
        </div>
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 p-3 text-xs" style={{ maxHeight: scrollCapPx ?? undefined, overflowY: overflowY ?? 'auto' }}>
        {inputs.length === 0 && outputs.length === 0 && (
          <div className="py-6 text-center text-fg-faint"><Calculator size={26} className="mx-auto mb-2" />{t('calculator.setupEmpty')}</div>
        )}
        {inputs.length > 0 && (
          <div className="grid gap-2" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))' }}>
            {inputs.map(i => (
              <label key={i.key} className="block">
                <span className="block text-2xs font-medium text-fg-faint uppercase tracking-wide mb-1">{i.label || i.key}</span>
                {i.kind === 'select' ? (
                  /* T1461: the fields this widget EXISTS for. h-9 is 36 px, four
                     short of the touch floor, and the grid gives every cell at
                     least 160 px, so there is room to take it. */
                  <select value={values[i.key] ?? ''} onChange={e => setValues(v => ({ ...v, [i.key]: e.target.value }))} data-calc-input={i.key} data-tap
                    className="w-full h-9 rounded-lg border border-line bg-surface px-2 text-sm text-fg focus:border-accent focus:outline-none">
                    {(i.options || []).map(o => <option key={String(o.value)} value={o.value}>{o.label ?? o.value}</option>)}
                  </select>
                ) : (
                  <input type="number" inputMode="decimal" value={values[i.key] ?? ''} min={i.min ?? undefined} max={i.max ?? undefined} step={i.step ?? 'any'} data-calc-input={i.key} data-tap
                    onChange={e => setValues(v => ({ ...v, [i.key]: e.target.value }))}
                    aria-invalid={issues[i.key] ? true : undefined}
                    className={'w-full h-9 rounded-lg border bg-surface px-3 text-sm text-fg tabular-nums focus:outline-none ' + (issues[i.key] ? 'border-danger focus:border-danger' : 'border-line focus:border-accent')} />
                )}
                {issues[i.key] && (
                  <span className="mt-1 flex items-center gap-1 text-2xs text-danger" data-calc-range-error={i.key} role="alert">
                    <AlertTriangle size={12} />{t('calculator.' + issues[i.key].kind, issues[i.key])}
                  </span>
                )}
              </label>
            ))}
          </div>
        )}
        {outputs.length > 0 && outOfRange && (
          <div className="mt-3 text-2xs text-danger" data-calc-out-of-range>{t('calculator.outOfRange')}</div>
        )}
        {outputs.length > 0 && (
          <div className="mt-3 rounded-lg border border-line divide-y divide-line">
            {outputs.map(o => {
              const r = results[o.key];
              return (
                <div key={o.key} className="flex items-center justify-between gap-3 px-3 py-2" data-calc-output={o.key}>
                  <span className="text-fg-2 truncate">{o.label || o.key}</span>
                  {outOfRange
                    ? <span className="font-semibold text-fg-faint tabular-nums text-sm" data-calc-value={o.key}>—</span>
                    : r?.error
                    ? <span className="inline-flex items-center gap-1 text-2xs text-fg-faint" title={r.error}><AlertTriangle size={12} className="text-danger" />{r.error}</span>
                    : <span className="font-semibold text-fg tabular-nums text-sm" data-calc-value={o.key}>{fmtResult(r?.value, o)}</span>}
                </div>
              );
            })}
          </div>
        )}
        <div className="mt-2 flex items-center gap-2 text-2xs text-fg-faint">
          {busy && <Loader2 size={12} className="animate-spin" />}
          {err && <span className="text-danger">{err}</span>}
          {dirty && <button type="button" data-tap onClick={() => setValues(defaults)} className={btnCls('inline', 'ml-auto')}><RotateCcw size={12} />{t('calculator.reset')}</button>}
        </div>
      </div>
    </div>
  );
}
