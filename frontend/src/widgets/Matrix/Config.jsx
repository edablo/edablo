// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Matrix/Config.jsx -- T1309: the two axes of the matrix.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup, ToggleRow as Toggle, RolePicker } from '../../components/widgetConfig/PanelPrimitives';
import { HelpNote } from '../../help/HelpText';   // T1349: registry help on the load-bearing settings
import { F, EMPTY_OPTION as EMPTY } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven
import { labelFieldOptions } from '../../components/widgetConfig/labelFieldOptions';

function S({ v, o, opts = [] }) { return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />; }

// T1373 S3: everything below the table picker is shared with the VIEW case
// (viewDisplayCfgs/MatrixDisplayCfg), where the data widget owns the table.
export function MatrixFieldsCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const opt = f => ({ value: f.id, label: f.title });
  const rowOpts = [EMPTY, ...fields.filter(f => f.uidt === 'SingleSelect' || f.uidt === 'LinkToAnotherRecord').map(opt)];
  const colOpts = [EMPTY, ...fields.filter(f => f.uidt === 'SingleSelect').map(opt)];
  const labelOpts = labelFieldOptions(fields);
  const extraOpts = labelFieldOptions(fields, '— none —');
  return (
    <>
        <F label="Rows" children={<S v={c.rowFieldId} o={v => ch({ rowFieldId: v })} opts={rowOpts} />} hint="A single select (one row per option) or a link (one row per linked record)." />
        <F label="Columns" children={<S v={c.colFieldId} o={v => ch({ colFieldId: v })} opts={colOpts} />} hint="A single select: one column per option." />
        <F label="Card label" children={<S v={c.labelFieldId} o={v => ch({ labelFieldId: v })} opts={labelOpts} />} />
        <F label="Card detail" children={<S v={c.extraFieldId} o={v => ch({ extraFieldId: v })} opts={extraOpts} />} />
        <SetupGroup label="Board">
          {/* T1751: dragging a card REWRITES two fields (the row axis and the
              column axis), so the designer gets the same per-role badge every
              other write operation carries. Enforced by applyOpRoleGates -- in
              ViewRouter for the matrix VIEW, in InterfaceCanvas for the
              standalone WIDGET, which never passes through that router. */}
          <Toggle label="Cards can be dragged between cells" on={c.allowDragEdit !== false} set={v => ch({ allowDragEdit: v })}
            aux={c.allowDragEdit !== false && <RolePicker title="Roles that can drag cards" value={c.allowDragEditPerms}
              onChange={np => ch({ allowDragEditPerms: np })} />} />
          {c.allowDragEdit !== false && <HelpNote id="matrix.dragEdit" />}
          <Toggle label='Show a "None" row and column' on={c.showEmpty !== false} set={v => ch({ showEmpty: v })} hint="Records with one of the two values missing." />
        </SetupGroup>
    </>
  );
}

// T1776: the Data chapter is the TABLE and nothing else. MatrixFieldsCfg used to render
// here as well as in the Display chapter of the same widget viewed as a view --
// one component, two chapters, depending only on how it was mounted. It now
// renders in Display for both (viewDisplayCfgs/index.js), so "where do I set the
// axes" has one answer.
export default function MatrixConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, rowFieldId: '', colFieldId: '', labelFieldId: '', extraFieldId: '' })} opts={tableOpts} />} />
    </div>
  );
}
