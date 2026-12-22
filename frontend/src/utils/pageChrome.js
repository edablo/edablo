// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * utils/pageChrome.js -- T1670
 *
 * Which pieces of a page's own chrome are VISIBLE and ALLOWED for this viewer:
 * the view tabs, the copy-link and PDF actions, and the row that holds them.
 *
 * ⚠ WHY IT IS A FILE AND NOT EIGHT LINES IN THE PAGE. `InterfacePage.jsx` stood at
 * 900 of a 900-line cap and its component at 841 of 841, and those are the ONLY TWO
 * PLACES THAT SEE A PAGE'S CONFIG -- so every future page property (the kiosk flag
 * of T1534 S3 among them) had nowhere to be read. T1534 S3 shipped WITHOUT the
 * producer of its own flag for exactly this reason and sits idle (45a9b80c).
 *
 * This block was chosen by MEASUREMENT, not by eye, and the measurement is the
 * point: the gate itself warns that "a size cap is NECESSARY, not sufficient: it
 * stops regrowth, it cannot tell a real seam from one that only moves lines."
 * Scanned every 40/60/80-line window of the component for two properties -- reads
 * nothing defined BELOW it (that cannot be passed at all), and few inbound names
 * (each one costs a parameter, and enough of them turn a seam into relocation).
 * The editors block another session proposed is 63 lines with TWENTY-TWO inbound
 * names; this one is 43 lines with FOUR locals and three imports, and produces
 * eight values. Eight lines of code; the other thirty-five are the decisions.
 *
 * Pure on purpose: no React, no context, so the rules below can be asserted
 * without a browser -- which is what test_page_chrome.cjs does.
 */
import { canSeeByPerms, canSeeView } from './roles';
import { pdfFromView } from './pdfConfig';

export function pageChrome({ config, activeView, user, editMode }) {
  const allViews = config?.views ?? [];
  // T861: role visibility is authored per view (the WCP Visibility tab) and was
  // read NOWHERE -- this filter honoured `hidden` and nothing else, so setting a
  // view to "Office only" left it in front of every other role. canSeeView is
  // the same predicate usePageEditor clamps the SELECTION with, which is the
  // half that matters: a filtered tab strip alone still let a restricted view
  // render as views[0]. Owner and designer keep seeing everything (canSeeByPerms
  // god-mode / editMode), and View-As previews the gated state honestly.
  const views = allViews.filter(v => canSeeView(v, user, editMode));
  // T63: the page view-tabs bar is chrome only when there's a choice to make. In
  // Live, a single visible view renders no tab bar at all (parity with SectionNav
  // hiding itself at <=1 section) -- a lone "View 1" tab is pure noise for the end
  // user. Designer ALWAYS keeps it: that bar hosts "+ Add view" and the per-view
  // settings, so hiding it at one view would strand the designer with no way to add
  // a second. Per-view `hidden` composes with this -- hide all-but-one from Live and
  // `views` drops to 1, so the bar disappears there too.
  const showViewTabs = editMode || views.length > 1;

  // T261: page-level document actions (copy-link / print / PDF) live HERE, in the
  // page's own header row, not in the Topbar. The Topbar is APP chrome (undo,
  // search, theme, mode pill, Publish); these three act on the DOCUMENT on screen,
  // so they belong to the page the same way the record modal's copy-link/print
  // belong to the record toolbar (T113 S1/S2) -- one pattern across all three
  // surfaces. Flags come straight from the active view (same source the store
  // publishes to; `!== false` mirrors setPageActions' default-on normalisation).
  const allowCopyLink = activeView?.allowCopyLink !== false;
  // T755 S1: the export flag is resolved by utils/pdfConfig, the one reader that
  // knows a page defaults to ON while a section and the record toolbar are opt-in.
  // T824: the button is also role-gated -- the resolved config carries the
  // {visibleTo, ownerOnly} perms keys, so canSeeByPerms reads it directly, the
  // same predicate every widget/section gate uses. Owner always passes; View-As
  // previews the gated state honestly (rolesOf reads the previewed slot).
  const pagePdf       = pdfFromView(activeView);
  const allowPdf      = pagePdf.enabled && canSeeByPerms(pagePdf, user);
  const hasPageActions = allowCopyLink || allowPdf;
  // The ROW and the TABS are gated separately on purpose. T63 hides a lone
  // "View 1" tab from Live as noise -- but the actions must survive that, since a
  // single-view page in Live is exactly where the export matters most. So the row
  // renders whenever there are tabs OR any action; <ViewTabs> inside keeps its own
  // condition. Result at one view in Live: a thin right-aligned action strip, no
  // tab. It never reaches paper either way: the document is rendered server-side
  // from the layout, not scraped off the screen (T782).
  const showActionRow = showViewTabs || hasPageActions;
  return { allViews, views, showViewTabs, allowCopyLink, pagePdf, allowPdf, hasPageActions, showActionRow };
}

// T1749: the tab's OWN condition, applied after the role filter above.
//
// It lives here, beside canSeeView, because it is the second half of one
// question -- which tabs does this reader get -- and because the decision is
// pure once the verdicts are in hand. The ASKING is a hook
// (useSectionStatVisibility, which has to hit the server); the RULING is these
// nine lines, and keeping them here is what lets them be asserted without a
// browser, exactly like the rest of this file.
//
// `verdicts` is the hook's map, keyed by view id:
//   absent    -- no rule, or the rule passed          -> show
//   'pending' -- asked, no answer yet                 -> do not show
//   false     -- asked, answered no                   -> do not show
//
// Two refusals are deliberate and both are T1123:
//   * editMode shows EVERY tab. A tab that hid itself while you were configuring
//     it could not be configured back into view.
//   * if every rule says no, the FIRST tab stands anyway. A page with no tabs is
//     a blank screen with no reason given, which is worse than one unexpected
//     tab.
export function visibleTabs(views, verdicts = {}, editMode = false) {
  const all = Array.isArray(views) ? views : [];
  if (editMode) return all;
  const shown = all.filter(v => {
    const verdict = verdicts[v?.id];
    return verdict !== false && verdict !== 'pending';
  });
  return shown.length ? shown : all.slice(0, 1);
}
