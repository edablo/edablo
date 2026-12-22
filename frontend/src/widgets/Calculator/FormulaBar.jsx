// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calculator/FormulaBar.jsx -- T2195: the helper bar under a result's
// formula box. Chips for the inputs (and the results above this one), operator
// and bracket buttons, a digit row, the functions formula_eval already knows,
// and the live check's message. A click inserts at the caret and gives the
// focus back to the box, so a formula can be built without typing.
//
// The pure parts (spacing, error wording) live in formulaHelper.js; the check
// itself is the server's evaluator, run by Config.jsx (one call for every
// result, the same POST /api/calc/eval the widget makes).

import { AlertTriangle, Check } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { HelpTip } from '../../help/HelpText';
import { isTouchUI } from '../../utils/touchUI';
import { OPERATORS, COMPARISONS, OP_GLYPH, FUNCTIONS, fieldRef, insertToken, explainError, parenBalance } from './formulaHelper';

const chip = 'inline-flex h-6 items-center rounded-lg border border-line bg-surface px-1.5 text-2xs text-fg hover:border-accent hover:text-accent focus:outline-none focus-visible:border-accent focus-visible:ring-1 focus-visible:ring-accent';
const key = chip + ' min-w-6 justify-center font-mono';
const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0', '.'];

export default function FormulaBar({ value, onChange, boxRef, names, earlier, check }) {
  const { t } = useTranslation('common');
  const put = (token, kind) => {
    const el = boxRef.current;
    const cur = value ?? '';
    // The box remembers its selection in data-caret / data-caret-end, so a button
    // reached with Tab still works on what was selected before the focus left (T2192).
    const inBox = !!el && document.activeElement === el;
    const s = inBox ? el.selectionStart : (el?.dataset.caret != null ? Number(el.dataset.caret) : cur.length);
    const e = inBox ? el.selectionEnd : (el?.dataset.caretEnd != null ? Number(el.dataset.caretEnd) : s);
    // On a phone, focusing the box opens the keyboard over these very buttons:
    // a tap leaves the box alone unless the person was already typing in it.
    const refocus = inBox || !isTouchUI();
    const { text, caret } = insertToken(cur, s, e, token, kind);
    onChange(text);
    // after React writes the new value: caret behind the token, focus back
    requestAnimationFrame(() => {
      const box = boxRef.current;
      if (!box) return;
      if (refocus) {
        box.focus();
        try { box.setSelectionRange(caret, caret); } catch { /* not a text box */ }
      }
      box.dataset.caret = box.dataset.caretEnd = String(caret);
    });
  };
  // mousedown would move the focus off the box before the click lands and
  // lose the selection; keeping it where it is makes the caret the target.
  const keep = (e) => e.preventDefault();
  const btn = (label, token, kind, title, cls = key, extra = {}) => (
    <button type="button" key={kind + ':' + token} onMouseDown={keep} onClick={() => put(token, kind)} title={title} data-tap className={cls} {...extra}>{label}</button>
  );

  const msgs = [];
  if (check && check.error) {
    const ex = explainError(check.error, [...names, ...earlier]);
    msgs.push(t('calculator.helper.' + ex.key, ex.values));
    if (ex.key !== 'unclosed') {
      const bal = parenBalance(value);
      if (bal > 0) msgs.push(t('calculator.helper.unclosed'));
      else if (bal < 0) msgs.push(t('calculator.helper.extraClose'));
    }
  }
  const ok = check && !check.error && check.checked && String(value ?? '').trim() !== '';

  return (
    <div className="space-y-1" data-calc-formula-bar>
      {(names.length > 0 || earlier.length > 0) && (
        <div className="flex flex-wrap items-center gap-1">
          {names.map(n => btn(n, fieldRef(n), 'value', t('calculator.helper.insertInput', { ref: fieldRef(n) }), chip + ' font-medium', { 'data-calc-chip': n }))}
          {earlier.map(n => btn(n, fieldRef(n), 'value', t('calculator.helper.insertResult', { ref: fieldRef(n) }), chip + ' italic', { 'data-calc-chip': n }))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1">
        {OPERATORS.map(op => btn(OP_GLYPH[op], op, 'op', op, key, { 'data-calc-op': op }))}
        {btn('(', '(', 'open', '(', key, { 'data-calc-op': '(' })}
        {btn(')', ')', 'close', ')', key, { 'data-calc-op': ')' })}
        {btn(',', ',', 'comma', ',', key, { 'data-calc-op': ',' })}
        <span className="mx-0.5 h-4 w-px bg-line" aria-hidden />
        {COMPARISONS.map(op => btn(OP_GLYPH[op], op, 'op', op, key, { 'data-calc-op': op }))}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {DIGITS.map(d => btn(d, d, 'digit', d, key, { 'data-calc-digit': d }))}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {FUNCTIONS.map(f => btn(f + '()', f + '(', 'func', t('calculator.helper.fn.' + f), chip + ' font-mono', { 'data-calc-fn': f }))}
        <span className="ml-auto inline-flex items-center text-2xs text-fg-faint">{t('calculator.helper.syntax')}<HelpTip id="calculator.syntax" className="[@media(pointer:coarse)]:min-h-10 [@media(pointer:coarse)]:min-w-10" /></span>
      </div>
      {msgs.length > 0 && (
        <div className="space-y-0.5" role="alert" data-calc-formula-error>
          {msgs.map((m, k) => (
            <div key={k} className="flex items-start gap-1 text-2xs text-danger"><AlertTriangle size={12} className="mt-px shrink-0" /><span>{m}</span></div>
          ))}
        </div>
      )}
      {ok && <div className="flex items-center gap-1 text-2xs text-fg-faint" data-calc-formula-ok><Check size={12} className="text-success" />{t('calculator.helper.ok')}</div>}
    </div>
  );
}
