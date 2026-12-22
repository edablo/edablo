// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Wizard/Config.jsx -- T1306: table + form of the multi-step form.
import { useEffect, useState } from 'react';
import { useBrMeta } from '../../hooks/useBrMeta';
import { getRecordForms } from '../../api/builder';
import { Select } from '../../components/FieldPrimitives';
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven


export default function WizardConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  const [forms, setForms] = useState([]);
  useEffect(() => {
    if (!c.tableId) { setForms([]); return; }
    let live = true;
    getRecordForms(c.tableId).then(r => { if (live) setForms(Array.isArray(r?.forms) ? r.forms : []); }).catch(() => { if (live) setForms([]); });
    return () => { live = false; };
  }, [c.tableId]);
  const formOpts = [{ value: '', label: forms.length ? 'Default form' : '— no forms yet —' }, ...forms.map(f => ({ value: f.formId, label: f.name || f.formId }))];
  return (
    <div className="space-y-3">
      <F label="Table" children={<Select density="form" className="w-full" value={c.tableId ?? ''} onChange={v => ch({ tableId: v, formId: '' })} options={tableOpts} />}
        hint="Submitting creates a row in this table." />
      {c.tableId && (
        <F label="Form" children={<Select density="form" className="w-full" value={c.formId ?? ''} onChange={v => ch({ formId: v })} options={formOpts} />} help="wizard.form" />
      )}
    </div>
  );
}
