// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/rawData/useRawDataOverlays.js
// T1562: WHICH floating surface of the Raw Data page is open, and what it is
// anchored to. One subject, one hook, one prop.
//
// T1482 lifted every portal and modal out of the page into RawDataOverlays.jsx
// and was honest that the result -- forty-nine props -- was the measure of the
// problem, not its fix. Those forty-nine came from a FLAT page: every overlay
// kept its own `[x, setX]` pair in the component above, so the interface had to
// name both halves of each pair. Eleven of them live here now, and the page
// hands the component ONE object.
//
// ⚠ THE PROPERTY THIS CHANGE COULD HAVE COST, and why it did not:
// T1482's prop list was not hand-written -- it was the free-variable set of the
// moved JSX, computed with espree, so a forgotten prop was IMPOSSIBLE rather
// than merely unlikely. And a forgotten one would not have crashed: it would
// have quietly stopped opening a modal. Collapsing the pairs into an object
// normally trades that guarantee for care, because `ov.setDepsOpen` typo'd is
// `undefined` at call time, not a build error. So the same computation is done
// again, as a guard: test_raw_overlays_props.cjs parses RawDataOverlays.jsx,
// takes the names it READS but does not BIND, and requires every one of them to
// be either a key this hook returns or one of the props still passed by name.
// The impossibility is reconstructed on the new shape, not replaced by care.
//
// WHAT IS NOT HERE, and why the line is where it is:
//  * `menuState` / `dbMenuState` / `cloneJob` stayed in useRawAdminOps (T1479).
//    They look like overlay state -- they are anchors for two menus -- but they
//    are DRIVEN by the admin actions, every one of which begins by closing its
//    own menu. Their owner is the action, not the surface.
//  * `xrayMode` / `xrayNavIdx` stayed on the page. The legend is a floating
//    surface and belongs here; the type TINT it explains is not one, and it
//    stays on whether the legend is open or shut.
//  * `editViewId` stayed on the page: it is a selection in the view bar that
//    happens to gate a modal, and sixteen call sites read it as a selection.
//
// TWO PAIRS THAT MUST MOVE TOGETHER get a closer rather than two setters, and
// that is the one behaviour this hook adds: an open section without its anchor
// renders a popover at the top-left corner of the window, and an anchor left
// behind after the section closes pins the NEXT popover under the wrong button.
// Four sites used to null both by hand; nothing said they had to.

import { useState, useCallback } from 'react';

export default function useRawDataOverlays() {
  // S3/T11/T72: modal-or-not, one flag each
  const [deleteTarget, setDeleteTarget] = useState(null);   // table for the delete modal
  const [depsOpen,     setDepsOpen]     = useState(false);  // EDEP: table-level Dependencies modal
  const [fieldDepsId,  setFieldDepsId]  = useState(null);   // T202: per-field Dependencies modal (from the Columns picker)
  const [defaultsOpen, setDefaultsOpen] = useState(false);  // T11: Default values overview panel
  const [notifOpen,    setNotifOpen]    = useState(false);  // T1745: due-date reminders for this table
  const [editFieldId,  setEditFieldId]  = useState(null);   // T11: FieldEditorModal opened from DefaultValuesPanel (edit mode)
  const [importOpen,   setImportOpen]   = useState(false);  // T72: Import-from-Excel modal (owner-only, active table)
  const [showAddDb,    setShowAddDb]    = useState(false);  // T38-S5: owner Add-database modal open
  const [fromFileBase, setFromFileBase] = useState(null);   // T2440: New table -> From file ({appId}) while open

  // View settings split into per-section toolbar icons (Columns / Filter /
  // Grouping / Sort / Colors). openSection = which section's popover is open;
  // cfgAnchor = the clicked icon button element (SmartPortal anchors under it).
  const [openSection, setOpenSection] = useState(null);
  const [cfgAnchor,   setCfgAnchor]   = useState(null);

  // Type X-ray legend: opens independently of the tint it explains, anchored on
  // the Highlighter button itself -- no separate caret.
  const [xrayLegendOpen, setXrayLegendOpen] = useState(false);
  const [xrayAnchor,     setXrayAnchor]     = useState(null);

  // A section and its anchor are one fact stored in two places, and the anchor is
  // produced BY THE CLICK (`setCfgAnchor(el)` in RawViewToolbar). Closing one and
  // not the other is not a smaller close -- it is a popover with no anchor
  // (top-left corner) or an anchor with no popover (the next section opens under
  // the previous button).
  const closeSection = useCallback(() => { setOpenSection(null); setCfgAnchor(null); }, []);

  // ⚠ THE LEGEND IS NOT SYMMETRIC WITH THE SECTION, and the symmetry is a trap I
  // walked into and a click-through caught. `xrayAnchor` is not produced by the
  // click -- it is `ref={setXrayAnchor}` on the Highlighter button, so React
  // hands it over once at MOUNT and never again while the button lives. Nulling
  // it on close therefore does not reset a per-open value; it destroys the only
  // copy, and the legend opens exactly once per page load and then silently
  // never again (`xrayLegendOpen && xrayAnchor` is false forever after).
  // Measured on beta before this comment existed: legend opened, Escape, second
  // click -> nothing, no error. So this closer closes the legend and LEAVES the
  // anchor alone. An anchor owned by a ref callback outlives every open/close.
  const closeXrayLegend = useCallback(() => { setXrayLegendOpen(false); }, []);

  return {
    deleteTarget, setDeleteTarget,
    depsOpen, setDepsOpen,
    fieldDepsId, setFieldDepsId,
    defaultsOpen, setDefaultsOpen,
    notifOpen, setNotifOpen,
    editFieldId, setEditFieldId,
    importOpen, setImportOpen,
    showAddDb, setShowAddDb,
    fromFileBase, setFromFileBase,
    openSection, setOpenSection,
    cfgAnchor, setCfgAnchor,
    xrayLegendOpen, setXrayLegendOpen,
    xrayAnchor, setXrayAnchor,
    closeSection, closeXrayLegend,
  };
}
