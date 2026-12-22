// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useRef, useEffect, useCallback } from 'react';
import useEscapeKey from './useEscapeKey';
import { readRaw, writeRaw, removeKey } from '../utils/storage';

// Toolbar panel-management cluster extracted from TableGrid (S8 slice 1).
// Owns filter/group/sort/row-height panel state, search state, toolbar + button refs,
// and 3 effects (overhead ResizeObserver, search-focus, Escape-closes-panels).
// Panel click-outside is delegated to GroupPanel/SortPanel (internal) and SmartPortal.
//
// T1995: `searchKey` (localStorage) makes the search text survive leaving the page,
// like the sort and the curated filters already do -- per browser, per widget and
// view (the caller builds it with tableStateKey, same scope as the sort). A restored
// non-empty term reopens the box, so a narrowed table always SHOWS why it is
// narrowed; that reopen does not grab focus. Clearing the box forgets the term.
// null = session-only, the pre-T1995 behaviour.
export default function useTablePanels({ onOverheadChange, searchKey = null } = {}) {
  const [filterPanelOpen, setFilterPanelOpen] = useState(false);
  const [groupPanelOpen,  setGroupPanelOpen]  = useState(false);
  const [sortPanelOpen,   setSortPanelOpen]   = useState(false);
  const [rhPanelOpen,     setRhPanelOpen]     = useState(false);
  const readStored = (k) => (k ? String(readRaw(k, '') || '') : '');
  const [internalSearch,  setSearchState]     = useState(() => readStored(searchKey));
  const [searchOpen,      setSearchOpen]      = useState(() => readStored(searchKey) !== '');
  const searchRef        = useRef(internalSearch);   // synchronous mirror for functional updates
  const skipFocusRef     = useRef(searchOpen);       // a restored box opens without stealing focus
  const loadedKeyRef     = useRef(searchKey);
  const openRef          = useRef(searchOpen);
  openRef.current = searchOpen;

  // The key can arrive or change after mount (active view switch, scope resolving
  // late) -- load what that representation has stored. A deliberate edit since
  // mount is not overwritten by an unrelated empty key.
  useEffect(() => {
    if (loadedKeyRef.current === searchKey) return;
    loadedKeyRef.current = searchKey;
    const s = readStored(searchKey);
    searchRef.current = s;
    setSearchState(s);
    if (s && !openRef.current) { skipFocusRef.current = true; setSearchOpen(true); }
  }, [searchKey]);

  const setInternalSearch = useCallback((v) => {
    const next = String((typeof v === 'function' ? v(searchRef.current) : v) ?? '');
    searchRef.current = next;
    setSearchState(next);
    if (!searchKey) return;
    if (next) writeRaw(searchKey, next);
    else removeKey(searchKey);
  }, [searchKey]);

  const toolbarRef     = useRef(null);
  const groupBtnRef    = useRef(null);
  const sortBtnRef     = useRef(null);
  const rhBtnRef       = useRef(null);
  const filterBtnRef   = useRef(null);
  const searchInputRef = useRef(null);

  useEffect(() => {
    if (!onOverheadChange || !toolbarRef.current) return;
    const ro = new ResizeObserver(entries => {
      const h = entries[0]?.contentRect?.height ?? 0;
      onOverheadChange(h);
    });
    ro.observe(toolbarRef.current);
    return () => ro.disconnect();
  }, [onOverheadChange]);

  useEffect(() => {
    if (searchOpen && skipFocusRef.current) { skipFocusRef.current = false; return; }
    if (searchOpen && searchInputRef.current) searchInputRef.current.focus();
  }, [searchOpen]);

  // Escape closes sort / filter / group / row-height panels. T1345: on the shared
  // stack -- these panels host their own pickers, and a private document listener
  // closed the panel together with the picker standing on it.
  useEscapeKey(
    () => { setSortPanelOpen(false); setFilterPanelOpen(false); setGroupPanelOpen(false); setRhPanelOpen(false); },
    sortPanelOpen || filterPanelOpen || groupPanelOpen || rhPanelOpen,
  );

  return {
    filterPanelOpen, setFilterPanelOpen,
    groupPanelOpen, setGroupPanelOpen,
    sortPanelOpen, setSortPanelOpen,
    rhPanelOpen, setRhPanelOpen,
    searchOpen, setSearchOpen,
    internalSearch, setInternalSearch,
    toolbarRef, groupBtnRef, sortBtnRef, rhBtnRef, filterBtnRef, searchInputRef,
  };
}
