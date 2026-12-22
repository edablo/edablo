// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ScannerDisplayCfg.jsx
// T1777: the scanner's Display chapter, which did not exist before this ticket.
//
// FOUR SEPARATE FILES, not one shared panel with `if (type === ...)` inside
// (decision 2026-09-20). The dispatcher IS the map next door; a component that
// switched on the type would rebuild the ladder T1776 took out of
// WidgetConfigPanel, one floor down. Each of these files is one or two controls
// out of the existing form primitives -- no new primitive, no new density.
import { ScannerLabelCfg } from '../../../widgets/Scanner/Config';

export default function ScannerDisplayCfg({ c, ch }) {
  return <div className="space-y-3"><ScannerLabelCfg c={c} ch={ch} /></div>;
}
