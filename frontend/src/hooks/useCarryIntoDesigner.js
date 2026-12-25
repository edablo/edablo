// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useCarryIntoDesigner.js — T1765: a builder surface reached from Live.
//
// THE PROBLEM IT REPLACES. Raw Data is Designer-only (useRawAccess ->
// canEditInterface), and the panel starts every session in Live (T63). So an
// owner who clicked Workspace -> Databases was redirected to /home with no word
// at all: the entry was offered, the click did nothing visible, and nothing said
// why. Measured 2026-09-19 on a fresh tenant: of the EIGHT Workspace entries
// exactly one behaved this way -- Snapshots, Recovery, Automations, Webhooks,
// API access, Users and Roles all open in Live. So this is a property of the
// PAGE, not of the group, and it is fixed at the destination rather than on the
// link: every route in (the sidebar, the Start screen's tile, a bookmark, a
// deep link from a notification) then gets the same answer.
//
// WHAT IT DOES NOT CHANGE: the capability. Raw Data stays Designer-only (T1151,
// the coordinator's decision on this ticket was explicit about it). A reader
// WITHOUT `designer` is still redirected exactly as before. What changes is only
// that someone who ALREADY HOLDS the capability is carried into the mode where
// it applies instead of being bounced out of a door they are entitled to open.
//
// WHY IN PLACE and not switchInterfaceMode: that function ends in a reload,
// which would discard the destination we are already standing on. This is the
// shape HealthPill.goTo documents (T1278) -- flip the marker and the preview
// flag that syncInterfaceMode reads back, and stay.
import { useEffect } from 'react';
import { usePreview } from '../context/PreviewContext';
import { canDesign } from '../utils/roles';
import { getInterfaceMode, setInterfaceMode, isModeSwitching } from '../state/interfaceView';
import { isDeviceFrame } from '../state/deviceFrame';
import { showToast } from '../utils/toast';

/** THE SWITCH IS ANNOUNCED, and that is not decoration: the panel has just
 *  changed mode under the reader, and a mode that changes by itself is its own
 *  small surprise -- the pill in the corner now says Designer and nobody said
 *  why. One sentence, at the moment it happens, is the whole of the fix's
 *  honesty. A toast rather than a banner because the fact is momentary: it is
 *  about the transition, not about the page they are now on. */
export default function useCarryIntoDesigner({ user, ready, allowed, onDenied }) {
  const { previewMode, setPreviewMode } = usePreview() ?? {};
  useEffect(() => {
    if (!user || !ready || allowed || isModeSwitching()) return;   // T1883: never undo a pill switch in flight
    // T2591: the device preview cannot become a Designer; go back to the page before.
    if (isDeviceFrame()) { showToast('Databases open in Designer. Close the preview to use them.'); window.history.back(); return; }
    if (!canDesign(user)) { onDenied?.(); return; }
    if (getInterfaceMode() !== 'design') setInterfaceMode('design');
    setPreviewMode?.(false);
    showToast('Databases open in Designer — switched for you.');
    // previewMode is read by the caller's own gate, so a change to it must
    // re-run this: that is the value that turns `allowed` true and ends the loop.
  }, [user, ready, allowed, previewMode]);   // eslint-disable-line react-hooks/exhaustive-deps
}

/** T2018: where a reader WITHOUT Designer goes instead of Raw Data. An OWNER is
 *  sent to Users -- the page where they grant Designer to themselves -- and told
 *  why; a silent bounce to an empty /home was what the management tenant's owner
 *  met (measured 2026-10-24). Everyone else keeps the old redirect. */
export function leaveRawData(navigate, isOwner) {
  if (!isOwner) { navigate('/', { replace: true }); return; }
  showToast('Databases open in Designer. Turn on Designer for your account here first.');
  navigate('/workspace/users', { replace: true });
}
