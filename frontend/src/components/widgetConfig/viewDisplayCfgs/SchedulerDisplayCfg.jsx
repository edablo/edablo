// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/SchedulerDisplayCfg.jsx
// T1373 S2: the scheduler as a VIEW of a data widget. The widget owns the table and
// the developer filter; the view's typeConfig holds what the standalone widget keeps
// under Data (resource / start / end / label, board scale and hours, drag, unassigned)
// -- the same component the widget's Data chapter renders, so the two cannot drift.
import { SchedulerFieldsCfg } from '../../../widgets/Scheduler/Config';

export default function SchedulerDisplayCfg({ c, ch }) {
  return (
    <div className="space-y-3">
      {c.tableId ? <SchedulerFieldsCfg c={c} ch={ch} /> : <p className="text-xs text-fg-faint">Pick a table in the Data chapter first.</p>}
    </div>
  );
}
