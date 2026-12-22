// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSeesPerms.js
// T697: does the CURRENT viewer get this section / widget on screen? The role
// gate (canSeeByPerms) plus the owner's own "hide from me in Live" (ownerHides),
// bound to the viewer and the mode, so every canvas asks one question.
// The mode is read HERE and not taken from a canvas prop: record canvases run
// with editMode={false} inside Designer (a linked pane, a full-bleed widget), and
// an item hidden there could not be found again by the person who hid it.
import { createContext, useCallback, useContext } from 'react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface, canSeeByPerms, ownerHides } from '../utils/roles';

// A form is off limits: a required field missing for one person is a form that person
// cannot send. The panel offers no switch there, but a config written by the API can carry it.
export const WholeFormContext = createContext(false);

export default function useSeesPerms() {
  const wholeForm = useContext(WholeFormContext);
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  const designing = canEditInterface(user, previewMode);
  return useCallback((perms) => canSeeByPerms(perms, user) && (wholeForm || !ownerHides(perms, user, designing)), [user, designing, wholeForm]);
}
