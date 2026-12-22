// SPDX-License-Identifier: AGPL-3.0-or-later
// components/IconPicker/index.jsx
// Popover icon picker for lucide-react icons.
// Uses `icons` named export from lucide-react — tree-shaking-proof (full object, not namespace).
// Usage: <IconPickerButton onSelect={iconName => ...} currentIcon="Truck" />
// Desktop only — no touch support.

import { useState, useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { Search, X, Smile } from "lucide-react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { getIconComponent } from './icons';
import { getIconLib, subscribeIconLib, loadIconLib } from './iconStore';
// T1448: 190 kB of search tags. They matter only while the picker is OPEN, and it
// opens on a click -- so they load then. Until they arrive, matching by icon NAME
// still works, which is how most searches end anyway; a tag-only query simply
// finds nothing for the moment the fetch takes. That is the honest trade and it is
// written down rather than left for someone to discover.
const ICON_TAGS_EMPTY = {};
// T2241: the grid geometry the windowing relies on -- an 8-column grid of
// w-8 h-8 (32 px) cells with gap-0.5 (2 px) between rows.
const GRID_COLS = 8;
const GRID_ROW_PX = 34;
import SmartPortal from '../SmartPortal';
import useEscapeKey from '../../hooks/useEscapeKey';

function IconGrid({ onSelect }) {
  const lib = useSyncExternalStore(subscribeIconLib, getIconLib);
  const [search, setSearch] = useState("");
  const inputRef = useRef(null);

  useEffect(() => { loadIconLib(); }, []);
  useEffect(() => { inputRef.current?.focus(); }, [lib]);

  // T1448: the tag table arrives with the grid, not with the app. The `?? {}` is
  // the whole failure mode: before it lands, a tag-only query finds nothing for a
  // moment, and name matching -- which is how most searches end -- is unaffected.
  const [iconTags, setIconTags] = useState(ICON_TAGS_EMPTY);
  useEffect(() => {
    let alive = true;
    import('./iconTags.js').then(m => { if (alive) setIconTags(m.default ?? ICON_TAGS_EMPTY); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  // Sorted list of all lucide icon names -- available once the async icon
  // library (AUD-06) has landed; [] keeps the loading state below.
  const ALL_ICON_NAMES = useMemo(
    () => (lib ? Object.keys(lib.icons).sort() : []),
    [lib]
  );

  // T2241: memoised -- the grid below re-renders on every scroll frame now.
  const filtered = useMemo(() => {
    if (!search) return ALL_ICON_NAMES;
    const q = search.toLowerCase();
    // Primary: name match (starts-with ranks higher)
    const nameMatch = ALL_ICON_NAMES.filter(n => n.toLowerCase().includes(q));
    const nameMatchSet = new Set(nameMatch);
    // Secondary: tag match
    const tagMatch = ALL_ICON_NAMES.filter(n => {
      if (nameMatchSet.has(n)) return false;
      return (iconTags[n] || []).some(t => t.toLowerCase().includes(q));
    });
    return [...nameMatch, ...tagMatch];
  }, [search, ALL_ICON_NAMES, iconTags]);

  // T2241: the grid is WINDOWED. It used to mount every lucide icon at once
  // (1764 icons -> 1802 SVGs): measured on beta with a devtools.timeline trace,
  // opening the picker cost a 460-600 ms task and 1.3-1.4 s of blocked main
  // thread in 4 s (CPU 2x: ~1.1 s and ~4.1 s) -- GlitchTip 115's ui-longtask
  // train. Only the rows in view (+ overscan) are rendered now.
  const scrollRef = useRef(null);
  const rowCount = Math.ceil(filtered.length / GRID_COLS);
  const rowVirtualizer = useVirtualizer({
    count: rowCount,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => GRID_ROW_PX,
    overscan: 4,
  });
  // A new query starts at the top of its results, not at the old scroll offset.
  useEffect(() => { scrollRef.current?.scrollTo?.(0, 0); }, [search]);

  if (!lib) {
    return (
      <div className="flex items-center justify-center text-xs text-fg-faint" style={{ height: "100%" }}>
        Loading icons...
      </div>
    );
  }

  return (
    <div className="flex flex-col" style={{ height: "100%" }}>
      {/* Search bar */}
      <div className="p-2 border-b border-line shrink-0">
        <div className="relative">
          <Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint" />
          <input
            ref={inputRef}
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search icons…"
            className="w-full pl-7 pr-6 py-1.5 text-xs border border-line rounded-lg focus:outline-none focus:border-accent"
          />
          {search && (
            <button
              onClick={() => setSearch("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-fg-faint hover:text-fg-2"
            >
              <X size={12} />
            </button>
          )}
        </div>
        <p className="text-2xs text-fg-faint mt-1">{filtered.length} icons</p>
      </div>

      {/* Icon grid -- windowed rows of GRID_COLS (T2241) */}
      <div ref={scrollRef} className="overflow-y-auto flex-1 p-1.5">
        <div style={{ height: rowVirtualizer.getTotalSize(), position: "relative" }}>
          {rowVirtualizer.getVirtualItems().map(vr => (
            <div
              key={vr.key}
              className="grid gap-0.5"
              style={{
                gridTemplateColumns: `repeat(${GRID_COLS}, 1fr)`,
                position: "absolute", top: 0, left: 0, right: 0,
                transform: `translateY(${vr.start}px)`,
              }}
            >
              {filtered.slice(vr.index * GRID_COLS, (vr.index + 1) * GRID_COLS).map(name => {
                const Icon = lib.icons[name];
                return (
                  <div
                    key={name}
                    onClick={() => onSelect(name)}
                    className="group relative flex items-center justify-center w-8 h-8 rounded-lg hover:bg-accent-bg cursor-pointer transition-colors"
                    title={name}
                  >
                    <Icon
                      size={16}
                      className="text-fg-muted group-hover:text-accent transition-colors"
                    />
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        {filtered.length === 0 && (
          <p className="text-xs text-fg-faint text-center py-6">No icons match</p>
        )}
      </div>
    </div>
  );
}

/**
 * IconPickerButton — trigger button + popover combo.
 * Place next to any name input field.
 *
 * Props:
 *   onSelect(iconName: string) — called when user picks an icon
 *   currentIcon?: string       — if a valid lucide name, shown as preview in button
 *   size?: number              — icon size in button (default 14)
 */
export default function IconPickerButton({ onSelect, currentIcon, size = 14 }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);

  const CurrentIcon = currentIcon ? getIconComponent(currentIcon) : null;

  // Close on Escape. T1345: on the shared stack -- this picker opens from inside
  // other popovers (sidebar setup, widget config), and a private listener closed the
  // host along with it. The audit's list missed this one; the scan added by this
  // ticket is what found it.
  useEscapeKey(() => setOpen(false), open);


  function handleSelect(iconName) {
    onSelect(iconName);
    setOpen(false);
  }

  return (
    <>
      <button
        ref={btnRef}
        onClick={() => setOpen(true)}
        title={CurrentIcon ? `Pick icon | ${currentIcon}` : "Pick icon"}
        className={
          "flex items-center justify-center w-8 h-8 rounded-lg border transition-colors flex-shrink-0 " +
          (open
            ? "border-accent bg-accent-bg text-accent"
            : "border-line text-fg-faint hover:border-accent/60 hover:text-accent"
          )
        }
      >
        {CurrentIcon
          ? <CurrentIcon size={size} />
          : <Smile size={size} className="opacity-50" />
        }
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-end" onClose={() => setOpen(false)} zIndex={10100}>
          <div
            data-portal="true"
            className="bg-popover rounded-xl shadow-menu border border-line overflow-hidden"
            style={{ width: 288, height: 380 }}
          >
            <IconGrid onSelect={handleSelect} />
          </div>
        </SmartPortal>
      )}
    </>
  );
}
