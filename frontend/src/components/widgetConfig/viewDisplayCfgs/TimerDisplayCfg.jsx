// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/TimerDisplayCfg.jsx
// T1777: the timer's Display chapter, new with this ticket. See
// ScannerDisplayCfg for why these are four files rather than one.
//
// It holds ONE control -- the unit a duration reads in -- and that is on purpose:
// a chapter with one honest setting beats the same setting filed under "where do
// the rows come from". The control explains itself when it does not apply (a
// native Duration field carries its own unit), rather than vanishing.
import { TimerUnitCfg } from '../../../widgets/Timer/Config';

export default function TimerDisplayCfg({ c, ch }) {
  return <div className="space-y-3"><TimerUnitCfg c={c} ch={ch} /></div>;
}
