// SPDX-License-Identifier: AGPL-3.0-or-later
// components/GuardedConfigPanel.jsx
// T1433: WidgetConfigPanel with a render error boundary already around it.
//
// Widgets on the canvas have been isolated since T61 (WidgetWrapper ->
// WidgetErrorBoundary), but the panel that CONFIGURES them was not: it mounts as
// a sibling of the page, outside every boundary, so one `undefined.map` in any
// config chapter -- nine new Config.jsx arrived in a single week -- reached the
// root boundary in main.jsx and replaced the whole Designer with a Reload card,
// taking unsaved layout work with it.
//
// This module is a DOOR, not a wrapper the callers happen to use: the audit
// prescribed wrapping each mount site by hand, and the door gives the same
// protection plus one property the hand version cannot -- a mount site added
// later cannot forget the boundary, because there is no unguarded component left
// to import. test_config_panel_boundary.cjs pins exactly that.
//
// resetKeys hold the panel's IDENTITY only: configuring a different widget clears
// a held error (the next panel deserves its own chance), while re-rendering the
// same one does not, so a chapter that throws on every pass shows the card once
// instead of one GlitchTip capture per render.
import { guardPanel } from './WidgetErrorBoundary';
import WidgetConfigPanel from './WidgetConfigPanel';

export default guardPanel(
  WidgetConfigPanel,
  "This settings panel couldn't load",
  (p) => ({ id: p.widgetId, onClose: p.onClose }),
);
