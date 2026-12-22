// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calculator/Config.jsx -- T1310: inputs and formulas of the What-if calculator.
import { useEffect, useRef, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { apiPost } from '../../api/client';
import { Select } from '../../components/FieldPrimitives';
import { NUMBER_SEPARATORS } from '../../components/fieldEditor/catalog';   // T2396: one list of number formats
import { SetupGroup } from '../../components/widgetConfig/PanelPrimitives';
import { startResultFormat } from '../../utils/numberLocale';   // T2505
import FormulaBar from './FormulaBar';   // T2195: chips, operators, live check
import { nameOf, sampleInputs, isFormulaError } from './formulaHelper';

const KINDS = [{ value: 'number', label: 'Number' }, { value: 'select', label: 'Choice' }];
const inp = 'h-7 rounded-lg border border-line bg-surface px-2 text-xs text-fg focus:border-accent focus:outline-none';
const keyOf = (label, taken) => {
  let k = (label || 'x').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'x';
  let n = 1; const base = k; while (taken.has(k)) k = base + '_' + (++n);
  return k;
};
const CHECK_MS = 400;

// T2195: every formula through the SAME evaluator the widget calls, at sample
// values, in order -- so a later result sees the earlier ones by label exactly
// as router_calc.evaluate feeds them at run time. Returns {key: {error, checked}}.
// Nothing is written: the formula is saved as typed (no format change), the
// message under the box is the warning.
function useFormulaCheck(inputs, outputs) {
  const [res, setRes] = useState({});
  const gen = useRef(0);
  const sig = JSON.stringify([inputs.map(i => [nameOf(i), i.kind, i.default, i.options?.[0]?.value]), outputs.map(o => [o.key, o.label, o.formula])]);
  useEffect(() => {
    const g = ++gen.current;
    const formulas = outputs.filter(o => o.key).map(o => ({ key: o.key, formula: o.formula || '', label: o.label || '' }));
    if (!formulas.length) { setRes({}); return undefined; }
    const tm = setTimeout(() => {
      apiPost('/api/calc/eval', { inputs: sampleInputs(inputs), formulas })
        .then(r => {
          if (g !== gen.current) return;
          const out = {};
          for (const f of formulas) {
            const e = r?.results?.[f.key]?.error;
            out[f.key] = { error: isFormulaError(e) ? e : null, checked: true };
          }
          setRes(out);
        })
        .catch(() => { if (g === gen.current) setRes({}); });   // no answer = no verdict, never a false error
    }, CHECK_MS);
    return () => clearTimeout(tm);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- sig is the content of inputs/outputs
  }, [sig]);
  return res;
}

function FormulaBox({ o, setOut, names, earlier, check }) {
  const boxRef = useRef(null);
  const set = (formula) => setOut(o.key, { formula });
  const bad = !!check?.error;
  return (
    <>
      <textarea ref={boxRef} value={o.formula ?? ''} onChange={e => set(e.target.value)} rows={2} placeholder="field('Price') * field('Qty')" spellCheck={false}
        onSelect={e => { e.currentTarget.dataset.caret = String(e.currentTarget.selectionStart); e.currentTarget.dataset.caretEnd = String(e.currentTarget.selectionEnd); }}
        aria-invalid={bad || undefined} data-calc-formula={o.key}
        className={'w-full rounded-lg border bg-surface px-2 py-1 font-mono text-xs text-fg focus:outline-none ' + (bad ? 'border-danger focus:border-danger' : 'border-line focus:border-accent')} />
      <FormulaBar value={o.formula ?? ''} onChange={set} boxRef={boxRef} names={names} earlier={earlier} check={check} />
    </>
  );
}

export default function CalculatorConfig({ c, ch }) {
  const inputs = Array.isArray(c.inputs) ? c.inputs : [];
  const outputs = Array.isArray(c.outputs) ? c.outputs : [];
  const setIn = (k, patch) => ch({ inputs: inputs.map(i => i.key === k ? { ...i, ...patch } : i) });
  const setOut = (k, patch) => ch({ outputs: outputs.map(o => o.key === k ? { ...o, ...patch } : o) });
  const taken = new Set([...inputs.map(i => i.key), ...outputs.map(o => o.key)]);
  const checks = useFormulaCheck(inputs, outputs);
  const inputNames = [...new Set(inputs.map(nameOf).filter(Boolean))];
  return (
    <div className="space-y-3">
      <SetupGroup label="Inputs" aux={<button type="button" onClick={() => ch({ inputs: [...inputs, { key: keyOf('input', taken), label: 'Input ' + (inputs.length + 1), kind: 'number', default: 0 }] })} className="inline-flex items-center gap-1 text-xs text-accent"><Plus size={12} />Add</button>}>
        {inputs.length === 0 && <p className="text-2xs text-fg-faint">What the viewer types: a price, a quantity, a rate.</p>}
        {inputs.map(i => (
          <div key={i.key} className="rounded-lg border border-line p-2 space-y-1.5">
            <div className="flex items-center gap-1.5">
              <input value={i.label ?? ''} onChange={e => setIn(i.key, { label: e.target.value })} placeholder="Label" className={inp + ' flex-1'} />
              <Select density="inline" value={i.kind ?? 'number'} onChange={v => setIn(i.key, { kind: v })} options={KINDS} />
              <button type="button" onClick={() => ch({ inputs: inputs.filter(x => x.key !== i.key) })} title="Remove" className="rounded-lg p-1 text-fg-faint hover:text-danger"><Trash2 size={14} /></button>
            </div>
            {i.kind === 'select'
              ? <input value={(i.options || []).map(o => o.value).join(', ')} onChange={e => setIn(i.key, { options: e.target.value.split(',').map(s => s.trim()).filter(Boolean).map(v => ({ value: v, label: v })) })}
                  placeholder="Choices, comma-separated (numbers or words)" className={inp + ' w-full'} />
              : <div className="flex items-center gap-1.5">
                  <input type="number" value={i.default ?? ''} onChange={e => setIn(i.key, { default: e.target.value === '' ? '' : Number(e.target.value) })} placeholder="Default" className={inp + ' w-0 min-w-0 flex-1'} />
                  <input type="number" value={i.min ?? ''} onChange={e => setIn(i.key, { min: e.target.value === '' ? null : Number(e.target.value) })} placeholder="Min" className={inp + ' w-0 min-w-0 flex-1'} />
                  <input type="number" value={i.max ?? ''} onChange={e => setIn(i.key, { max: e.target.value === '' ? null : Number(e.target.value) })} placeholder="Max" className={inp + ' w-0 min-w-0 flex-1'} />
                  <input type="number" value={i.step ?? ''} onChange={e => setIn(i.key, { step: e.target.value === '' ? null : Number(e.target.value) })} placeholder="Step" className={inp + ' w-0 min-w-0 flex-1'} />
                </div>}
            <div className="text-2xs text-fg-faint">In formulas: <code className="font-mono">field('{i.label || i.key}')</code></div>
          </div>
        ))}
      </SetupGroup>
      <SetupGroup label="Results" help="calculator.formulas" aux={<button type="button" onClick={() => ch({ outputs: [...outputs, { key: keyOf('result', taken), label: 'Result ' + (outputs.length + 1), formula: '', ...startResultFormat() }] })} className="inline-flex items-center gap-1 text-xs text-accent"><Plus size={12} />Add</button>}>
        {outputs.length === 0 && <p className="text-2xs text-fg-faint">Formulas over the inputs, e.g. <code className="font-mono">field('Price') * field('Qty')</code>. A result may use an earlier result by its label.</p>}
        {outputs.map((o, n) => (
          <div key={o.key} className="rounded-lg border border-line p-2 space-y-1.5">
            <div className="flex items-center gap-1.5">
              <input value={o.label ?? ''} onChange={e => setOut(o.key, { label: e.target.value })} placeholder="Label" className={inp + ' flex-1'} />
              <button type="button" onClick={() => ch({ outputs: outputs.filter(x => x.key !== o.key) })} title="Remove" className="rounded-lg p-1 text-fg-faint hover:text-danger"><Trash2 size={14} /></button>
            </div>
            <FormulaBox o={o} setOut={setOut} names={inputNames} check={checks[o.key]}
              earlier={[...new Set(outputs.slice(0, n).map(nameOf).filter(Boolean))]} />
            <div className="flex items-center gap-1.5">
              <input value={o.prefix ?? ''} onChange={e => setOut(o.key, { prefix: e.target.value })} placeholder="Prefix" className={inp + ' w-20'} />
              <input value={o.suffix ?? ''} onChange={e => setOut(o.key, { suffix: e.target.value })} placeholder="Suffix (PLN, %)" className={inp + ' w-28'} />
              <input type="number" min={0} max={6} value={o.decimals ?? ''} onChange={e => setOut(o.key, { decimals: e.target.value === '' ? null : Number(e.target.value) })} placeholder="Decimals" className={inp + ' w-20'} />
              <select value={o.separator ?? 'SPACE_COMMA'} onChange={e => setOut(o.key, { separator: e.target.value })} title="Number format" className={inp + ' flex-1 min-w-0'}>
                {NUMBER_SEPARATORS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
          </div>
        ))}
      </SetupGroup>
    </div>
  );
}
