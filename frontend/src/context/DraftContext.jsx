// SPDX-License-Identifier: AGPL-3.0-or-later
// context/DraftContext.jsx — global state of pages with unpublished layout changes.
// usePageEditor registers a page here whenever its config is saved on DEV.
// Topbar reads hasPending → shows the orange Publish button.
// PublishModal lists pendingPages so the owner can deploy them DEV→LIVE.
import { createContext, useContext, useState, useCallback } from "react";

const Ctx = createContext(null);

export function DraftProvider({ children }) {
  // { pageId: { label, hasChanges } }
  const [pages, setPages] = useState({});

  const registerPage = useCallback((pageId, label, hasChanges) => {
    setPages(p => ({ ...p, [pageId]: { label: label ?? pageId, hasChanges } }));
  }, []);

  const unregisterPage = useCallback((pageId) => {
    setPages(p => { const n = { ...p }; delete n[pageId]; return n; });
  }, []);

  const markPublished = useCallback((pageIds) => {
    setPages(p => {
      const n = { ...p };
      pageIds.forEach(id => { if (n[id]) n[id] = { ...n[id], hasChanges: false }; });
      return n;
    });
  }, []);

  // [{ pageId, label }] — only pages with unpublished changes
  const pendingPages = Object.entries(pages)
    .filter(([, v]) => v.hasChanges)
    .map(([pageId, { label }]) => ({ pageId, label }));

  return (
    <Ctx.Provider value={{
      registerPage, unregisterPage, markPublished,
      pendingPages,
      hasPending: pendingPages.length > 0,
    }}>
      {children}
    </Ctx.Provider>
  );
}

export const useDraft = () => useContext(Ctx);
