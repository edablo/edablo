// SPDX-License-Identifier: AGPL-3.0-or-later
// context/PreviewContext.jsx
import { createContext, useContext, useState } from 'react';
import { isDeviceFrame } from '../state/deviceFrame';   // T2591

const PreviewContext = createContext(null);

// previewMode must survive a reload: entering Owner-preview re-routes through
// setViewAs('owner') + window.location.reload(), which would otherwise wipe the
// in-memory flag and drop the owner back into edit mode. Role previews (technik..
// hr) are carried by the persisted view_as, but owner==owner needs this flag.
const PREVIEW_KEY = '_preview';

export function PreviewProvider({ children }) {
  // T63: LIVE is the default for EVERYONE on a fresh load. Preview is ON unless
  // the user EXPLICITLY chose Designer/Developer (stored '0'). An absent key
  // (fresh login, post-logout) => true => Live (read-only). The pill's "Designer"
  // segment writes '0'; "Live"/"View-As" write '1'. So a Designer choice survives
  // reload, while a brand-new session always starts in Live.
  const [previewMode, setPreviewModeState] = useState(() => {
    try { return sessionStorage.getItem(PREVIEW_KEY) !== '0'; } catch { return true; }
  });
  const setPreviewMode = (next) => {
    const v = next || isDeviceFrame();   // T2591: no edit chrome inside the device preview
    try { sessionStorage.setItem(PREVIEW_KEY, v ? '1' : '0'); } catch {}
    setPreviewModeState(!!v);
  };
  return (
    <PreviewContext.Provider value={{ previewMode, setPreviewMode }}>
      {children}
    </PreviewContext.Provider>
  );
}

export function usePreview() {
  return useContext(PreviewContext);
}
