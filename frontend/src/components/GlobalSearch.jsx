// SPDX-License-Identifier: AGPL-3.0-or-later
// components/GlobalSearch.jsx
// Global search bar for the Topbar.
// Collapsed = Search icon (Ctrl+K opens). Expanded = 260px input + results dropdown.
// Escape (via useEscapeKey stack) + click-outside close.
// T230 "reveal in context": clicking a result no longer opens the record — it
// shows WHERE the record is visible (page -> section -> widget, role-gated
// server-side, config-level). "Open record" stays as an explicit button.
// Clicking a placement writes a reveal payload (utils/revealRow) and navigates;
// InterfacePage scrolls to the section and the target widget's TableBody
// scrolls to + flashes the row.

import { useState, useRef, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useTranslation, Trans } from 'react-i18next';
import { Search, X, Loader, ArrowLeft, ExternalLink, Crosshair, Filter } from 'lucide-react';
import { apiGet } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';
import { writeReveal } from '../utils/revealRow';
import useOpenRecord from '../hooks/useOpenRecord';   // T1484: through the hook like every other open. These render in the Topbar,
   // OUTSIDE any record surface, so useRecordModalDepth gives 0 -- the same value
   // the old util hard-coded. Behaviour is identical today, and stays correct if
   // this chrome ever moves inside a record surface.
import useRecordLayouts from '../hooks/useRecordLayouts';

import { Z } from '../constants';   // T1598: the layer scale
import RecordResults from './globalSearch/RecordResults';   // T1535 S1
import PaletteResults from './globalSearch/PaletteResults';
import usePalette from './globalSearch/usePalette';
import AskOperator from './globalSearch/AskOperator';   // T1755 S1b
import ShortcutsModal, { useShortcutsHotkey } from './ShortcutsModal';
function useDebounce(value, delay) {
  const [d, setD] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setD(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return d;
}

export default function GlobalSearch() {
  const openRec = useOpenRecord();
  const [open, setOpen]       = useState(false);
  const [query, setQuery]     = useState('');
  const [results, setResults] = useState(null); // null = no search yet
  const [loading, setLoading] = useState(false);
  const [picked, setPicked]   = useState(null); // T230: {table:{table_id,table_name}, row:{id,label}}
  const [occ, setOcc]         = useState(null); // T230: {status:'loading'|'ready'|'error', items:[]}
  // T1009 S5: what a hit can open. Nothing here declares a record view, so the
  // picked table's row-click pin is the whole answer -- no pin, no button.
  const { clickLayoutId: pickedClickPin } = useRecordLayouts(picked?.table?.table_id ?? null);
  const pickedRef             = useRef(null);   // stale-response guard for the occurrences fetch
  const occCacheRef           = useRef(new Map()); // table_id -> occurrences[] (row-agnostic, see PROMPT_T230)
  const inputRef              = useRef(null);
  const containerRef          = useRef(null);
  const debouncedQ            = useDebounce(query, 250);
  const { t }                 = useTranslation('common');
  // T1535 S1: pages + recent above the record hits, and the "?" sheet. Both keep
  // their own state elsewhere so this function stays under its size cap.
  // T1755 S1b: the Operator, asked from the palette. `asking` holds the question
  // as it stood when the row was run -- NOT a live read of `query`, because the
  // palette clears on close and the panel would lose the sentence it exists to
  // answer.
  const [asking, setAsking] = useState(null);
  const pal                   = usePalette({
    open, query, onDone: () => close(), t,
    onAsk: () => setAsking(query),
  });
  const [helpOpen, setHelpOpen] = useShortcutsHotkey();
  const navigate              = useNavigate();
  const location              = useLocation();

  // Escape closes (stacked — topmost handler wins)
  useEscapeKey(close, open);

  // Click outside closes
  useEffect(() => {
    if (!open) return;
    const h = e => { if (!containerRef.current?.contains(e.target)) close(); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, [open]);

  // Ctrl+K / Cmd+K opens from anywhere
  useEffect(() => {
    const h = e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener('keydown', h);
    return () => document.removeEventListener('keydown', h);
  }, []);

  // Focus input when expanding
  useEffect(() => { if (open) inputRef.current?.focus(); }, [open]);

  // Fetch results on debounced query (cancel on unmount / query change)
  useEffect(() => {
    if (!open || debouncedQ.trim().length < 2) { setResults(null); return; }
    let cancelled = false;
    setLoading(true);
    apiGet(`/api/search?q=${encodeURIComponent(debouncedQ.trim())}`)
      .then(d  => { if (!cancelled) setResults(d.results ?? []); })
      .catch(() => { if (!cancelled) setResults([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [debouncedQ, open]);

  function close() {
    setOpen(false);
    setQuery('');
    setResults(null);
    setPicked(null);
    setOcc(null);
    pickedRef.current = null;
  }

  function back() {
    setPicked(null);
    setOcc(null);
    pickedRef.current = null;
  }

  // T230: pick a search hit -> load (cached) placements for its table. The
  // occurrence list is config-level and row-agnostic, so one fetch serves
  // every row of the table for the lifetime of this search popover.
  function pick(tbl, row) {
    const next = { table: tbl, row };
    setPicked(next);
    pickedRef.current = next;
    const cached = occCacheRef.current.get(tbl.table_id);
    if (cached) { setOcc({ status: 'ready', items: cached }); return; }
    setOcc({ status: 'loading', items: [] });
    apiGet(`/api/search/occurrences?table_id=${tbl.table_id}`)
      .then(d => {
        const items = d?.occurrences ?? [];
        occCacheRef.current.set(tbl.table_id, items);
        if (pickedRef.current?.table?.table_id === tbl.table_id) {
          setOcc({ status: 'ready', items });
        }
      })
      .catch(() => {
        if (pickedRef.current?.table?.table_id === tbl.table_id) {
          setOcc({ status: 'error', items: [] });
        }
      });
  }

  // T1344: through utils/openRecord.js, the one door a non-table surface uses
  // (T1305). No widget context to declare here -- a search hit is not a widget --
  // so the host falls back to the table's row-click pin exactly as before; the
  // button is gated on that same pin above, so this never fires into the void.
  function openPickedRecord() {
    if (!picked || !pickedClickPin) return;
    openRec({ tableId: picked.table.table_id, rowId: picked.row.id });
    close();
  }

  function gotoOccurrence(o) {
    if (!picked) return;
    writeReveal({
      pageId: o.pageId,
      // T700: carry the page VIEW too. Without it InterfacePage cannot switch
      // to the view the section lives under (its T859 branch keys on
      // pageViewId), so a placement parked in a non-default view was reachable
      // only by luck -- the jump landed on view 1 and nothing scrolled.
      pageViewId: o.pageViewId || null,
      sectionId: o.sectionId || null,
      widgetId: o.widgetId,
      tableId: picked.table.table_id,
      rowId: picked.row.id,
    });
    const target = o.url || ('/' + o.pageId);
    if (location.pathname === target) {
      // Same page: no navigation happens, so poke the listeners directly.
      window.dispatchEvent(new CustomEvent('edablo:reveal-row'));
    } else {
      navigate(target);
    }
    close();
  }

  const showDrop  = open && (loading || results !== null || pal.sections.length > 0);
  const totalHits = results?.reduce((s, tb) => s + tb.rows.length, 0) ?? 0;

  return (
    <div ref={containerRef} className="relative flex-shrink-0">

      {/* Collapsed icon */}
      {!open && (
        <button
          onClick={() => setOpen(true)}
          title={t('globalSearch.title')} aria-label={t('chrome.search')}
          className="p-1.5 text-fg-muted hover:text-fg hover:bg-surface-2 rounded-lg flex items-center justify-center"
        >
          <Search size={16} />
        </button>
      )}

      {/* Expanded input */}
      {open && (
        <div
          className="flex items-center gap-1.5 border border-accent ring-1 ring-accent/20 rounded-lg px-2.5 py-1 bg-surface
                     max-md:fixed max-md:left-2 max-md:right-2 max-md:top-2 max-md:z-[1001] md:w-[260px]"
        >
          <Search size={14} className="text-accent flex-shrink-0" />
          <input
            ref={inputRef}
            value={query}
            onChange={e => { setQuery(e.target.value); if (pickedRef.current) back(); }}
            placeholder={t('globalSearch.placeholder')}
            onKeyDown={pal.onKeyDown}
            role="combobox" aria-expanded={showDrop} aria-controls="pal-listbox"
            aria-activedescendant={pal.activeId}
            className="flex-1 text-base md:text-sm outline-none bg-transparent text-fg placeholder-fg-muted min-w-0"
          />
          {loading
            ? <Loader size={14} className="text-accent animate-spin flex-shrink-0" />
            : query && (
                <button onClick={() => { setQuery(''); back(); }} className="text-fg-muted hover:text-fg flex-shrink-0">
                  <X size={14} />
                </button>
              )
          }
        </div>
      )}

      {/* Results dropdown */}
      {showDrop && (
        <div
          id="pal-listbox" role="listbox" aria-label={t('globalSearch.title')}
          className="absolute right-0 top-full mt-1.5 bg-popover border border-line rounded-xl shadow-menu overflow-y-auto
                     max-md:fixed max-md:left-2 max-md:right-2 max-md:top-14 max-md:max-h-[70dvh] md:w-[320px] md:max-h-[440px]"
          style={{ zIndex: Z.panel }}
        >

          {/* T230: placements panel for the picked hit */}
          {picked && (
            <div>
              <div className="flex items-center gap-1.5 px-2 py-2 border-b border-line bg-canvas">
                <button onClick={back} title={t('globalSearch.back')} className="p-1 text-fg-muted hover:text-fg rounded-lg flex-shrink-0">
                  <ArrowLeft size={14} />
                </button>
                <span className="flex-1 min-w-0 text-sm font-medium text-fg truncate">
                  {picked.row.label || `#${picked.row.id}`}
                </span>
                {/* T1009 S5: a search hit carries no widget setup, so the only
                    thing that can open it is the table's row-click pin. Without
                    one there is nothing to open, and the button is absent rather
                    than dead -- the placements list below is still the way in. */}
                {pickedClickPin && (
                  <button
                    onClick={openPickedRecord}
                    className="flex items-center gap-1 text-xs px-2 py-1 rounded-lg border border-line text-fg hover:bg-accent-bg hover:text-accent-strong flex-shrink-0"
                  >
                    <ExternalLink size={12} /> {t('globalSearch.openRecord')}
                  </button>
                )}
              </div>
              <div className="px-3 pt-2.5 pb-1 text-xs font-semibold text-fg-muted uppercase tracking-wide">
                {t('globalSearch.seenIn')}
              </div>
              {occ?.status === 'loading' && (
                <div className="flex items-center gap-2 px-3 py-5 text-sm text-fg-muted">
                  <Loader size={14} className="animate-spin" /> {t('globalSearch.occLoading')}
                </div>
              )}
              {occ?.status === 'error' && (
                <div className="px-3 py-5 text-sm text-fg-muted">{t('globalSearch.occError')}</div>
              )}
              {occ?.status === 'ready' && occ.items.length === 0 && (
                <div className="px-3 py-5 text-sm text-fg-muted">{t('globalSearch.noOccurrences')}</div>
              )}
              {occ?.status === 'ready' && occ.items.map((o, i) => (
                <button
                  key={String(o.pageId) + ':' + String(o.widgetId) + ':' + i}
                  onClick={() => gotoOccurrence(o)}
                  className="w-full text-left px-3 py-2 hover:bg-accent-bg transition-colors flex items-start gap-2"
                >
                  <Crosshair size={12} className="text-fg-muted flex-shrink-0 mt-1" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm text-fg truncate">
                      {o.pageLabel}
                      {o.sectionTitle ? <span className="text-fg-muted"> · {o.sectionTitle}</span> : null}
                    </span>
                    <span className="block text-xs text-fg-muted truncate">
                      {o.widgetLabel}
                      {o.viewTypes?.length ? ' · ' + o.viewTypes.join('/') : ''}
                      {o.menuSection ? ' · ' + o.menuSection : ''}
                    </span>
                  </span>
                  {o.hasFilter && (
                    <span
                      title={t('globalSearch.filteredHint')}
                      className="flex items-center gap-0.5 text-2xs px-1.5 py-0.5 mt-0.5 rounded-lg bg-canvas border border-line text-fg-muted flex-shrink-0"
                    >
                      <Filter size={12} /> {t('globalSearch.filtered')}
                    </span>
                  )}
                </button>
              ))}
              {occ?.status === 'ready' && occ.items.length > 0 && (
                <div className="px-3 py-2 text-xs text-fg-muted border-t border-line bg-canvas">
                  {t('globalSearch.occNote')}
                </div>
              )}
            </div>
          )}

          {/* Searching… skeleton */}
          {!picked && loading && !results && (
            <div className="flex items-center justify-center gap-2 py-8 text-sm text-fg-muted">
              <Loader size={14} className="animate-spin" /> {t('globalSearch.searching')}
            </div>
          )}

          {/* No results */}
          {!picked && results?.length === 0 && (
            <div className="py-8 text-center text-sm text-fg-muted">
              <Trans
                i18nKey="globalSearch.noResults"
                t={t}
                values={{ query }}
                components={{ q: <span className="font-medium text-fg" /> }}
              />
            </div>
          )}

          {/* T1535 S1: pages + recent sit ABOVE the record hits -- one listbox,
              one activedescendant, groups only for the eye (PaletteResults). */}
          {/* T1755 S1b: the Operator takes over the dropdown once asked --
              the palette's job (collect the sentence, pick the widget) is done
              and two lists at once would be a guessing game. */}
          {asking !== null
            ? <AskOperator query={asking} onClose={() => { setAsking(null); close(); }} />
            : (!picked && <PaletteResults {...pal} t={t} />)}
          {/* T1535: record hits live in their own file now -- see RecordResults
              for why (this function was at its size cap and the palette needed
              room for the groups above these rows). */}
          {!picked && results && results.length > 0 && (
            <RecordResults results={results} totalHits={totalHits} onPick={pick} t={t} />
          )}
        </div>
      )}

      {helpOpen && <ShortcutsModal onClose={() => setHelpOpen(false)} t={t} />}
    </div>
  );
}
