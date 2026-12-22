// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/AlertBoardDisplayCfg.jsx
// T1777: the alert board's Display chapter, new with this ticket.
//
// The Data chapter keeps the RULES, and that is not a leftover: each rule
// carries its own table and its own filter (decision T1404), so Data really is
// "where the numbers come from". What moved here is how the board draws them --
// whether quiet rules are shown at all, and how often it re-checks.
import { AlertBoardBoardCfg } from '../../../widgets/AlertBoard/Config';

export default function AlertBoardDisplayCfg({ c, ch }) {
  return <div className="space-y-3"><AlertBoardBoardCfg c={c} ch={ch} /></div>;
}
