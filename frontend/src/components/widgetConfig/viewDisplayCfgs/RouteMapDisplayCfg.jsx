// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/RouteMapDisplayCfg.jsx
// T1373 S4: the route map as a VIEW of a data widget -- the same fields component the
// standalone widget's Data chapter renders (address field, pin label, the run's start /
// end / strategy), minus the table picker, which the data widget owns.
import { RouteMapFieldsCfg } from '../../../widgets/RouteMap/Config';

export default function RouteMapDisplayCfg({ c, ch }) {
  return (
    <div className="space-y-3">
      {c.tableId ? <RouteMapFieldsCfg c={c} ch={ch} /> : <p className="text-xs text-fg-faint">Pick a table in the Data chapter first.</p>}
    </div>
  );
}
