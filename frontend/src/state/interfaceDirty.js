// SPDX-License-Identifier: AGPL-3.0-or-later
// state/interfaceDirty.js
// One canonical signal that the tenant's DRAFT interface config just changed, so
// the Publish badge (InterfacePublishControls) re-queries /api/interface/status
// and lights up IMMEDIATELY — not only on mount or after a full page reload.
//
// Every interface-config WRITE calls this right after a successful save:
//   * page / widget config  -> usePageEditor.save()
//   * record-detail layouts  -> api/baserow.putRecordLayouts
//   * record create-forms    -> api/baserow.putRecordForms
// The sidebar editor already dispatches the sibling 'edablo:menu-changed' event,
// which InterfacePublishControls also listens for, so it does NOT call this.
//
// Keeping the event name in ONE place avoids the silent-typo failure mode: a
// mistyped event name is a save that never lights Publish — the exact class of
// bug this fixes (the badge only fired for sidebar edits before).

export function signalInterfaceDirty() {
  try {
    window.dispatchEvent(new CustomEvent('edablo:interface-draft-changed'));
  } catch { /* non-browser guard — never throw from a save path */ }
}
