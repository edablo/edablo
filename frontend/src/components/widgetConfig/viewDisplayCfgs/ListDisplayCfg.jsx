// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ListDisplayCfg.jsx
// E7 S4 -- per-view "View display" config for the `list` view type. The card
// content (Photo / Row 1 / Rows 2-3) is the SAME shared CardContentCfg the
// Miniatures config uses; a list has NO Max-height control (it fills its pane
// and scrolls), which is the only difference -- so this is just the shared
// block with no extra children.
//
// T1130: the Levels (tree) builder is NOT here any more, and neither is the
// `enableLevels` prop that used to decide whether it rendered live (page panel,
// LinkedWidgetConfig) or greyed with a reason (master-detail left lists, T1123).
// Levels is its own chapter in the setup rail now -- own stored key, own
// per-level filters, own card editor per level -- so the host question it used
// to ask is answered one level up, by which hosts list `levels` in their
// per-view nav (WidgetConfigPanel.NAV_VIEW_ITEMS, LinkedWidgetConfig.VIEW_NAV).
// A master-detail left list lists neither, so the rail greys the item, which is
// how every other unavailable chapter reads.
//
// T962: `hideHeightMode` -- the linked master-detail view reuses this cfg for
// its LEFT list's card look, but the autoHeight/heightCap pair belongs to the
// SHELL there (a fixed-height box both panes scroll inside; heightCap is set by
// the shell's own Height field + the composer drag). Mounting the Auto/Fixed
// toggle would put two owners on one key.
import CardContentCfg from "./CardContentCfg";
import HeightModeControl from "../HeightModeControl";

function ListDisplayCfg({ c, ch, fullBleed = false, hideHeightMode = false }) {
  return (
    <CardContentCfg c={c} ch={ch}>
      {!hideHeightMode && <HeightModeControl c={c} ch={ch} defaultAuto fullBleed={fullBleed} />}
    </CardContentCfg>
  );
}

export default ListDisplayCfg;
