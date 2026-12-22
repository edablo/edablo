// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/MatrixDisplayCfg.jsx
// T1373 S3: the matrix as a VIEW of a data widget -- the same fields component the
// standalone widget's Data chapter renders (rows / columns / card label / detail, board
// toggles), minus the table picker, which the data widget owns.
import { MatrixFieldsCfg } from '../../../widgets/Matrix/Config';

export default function MatrixDisplayCfg({ c, ch }) {
  return (
    <div className="space-y-3">
      {c.tableId ? <MatrixFieldsCfg c={c} ch={ch} /> : <p className="text-xs text-fg-faint">Pick a table in the Data chapter first.</p>}
    </div>
  );
}
