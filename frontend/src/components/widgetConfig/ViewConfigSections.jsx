// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ViewConfigSections.jsx
// T1749: every chapter a PAGE VIEW (a tab) has, in one delegate.
//
// The same shape MasterDetailConfig already has one line above the call site:
// a widget type whose rail has several chapters answers for all of them in its
// own file, rather than growing a ladder of `if (id === …)` inside
// WidgetConfigPanel's dispatcher. That dispatcher sits on a function-size cap,
// and a type that gains a chapter should not have to spend the cap to get it --
// which is exactly what happened here: adding `visible_when` put the component
// one line over, and the cap was right to say so, because the ladder was the
// thing that did not belong.
//
// NAV_AVAILABLE.view lists three ids and this file answers all three. Anything
// else returns null deliberately: an id in the rail with no answer here is the
// empty-window bug T1749 fixed, so a NEW chapter must be added in BOTH places or
// it reproduces it.
import { ViewAppearanceTab, ViewVisibilityTab } from './DisplayTabs';
import ViewVisibleWhenCfg from './ViewVisibleWhenCfg';

export default function ViewConfigSections({ active, c, ch, viewId = null }) {
  if (active === 'display')      return <ViewAppearanceTab c={c} ch={ch} />;
  if (active === 'visibility')   return <ViewVisibilityTab c={c} ch={ch} />;
  if (active === 'visible_when') return <ViewVisibleWhenCfg c={c} ch={ch} viewId={viewId} />;
  return null;
}
