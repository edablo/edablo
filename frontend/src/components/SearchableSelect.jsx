// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SearchableSelect.jsx
// Shared searchable dropdown. Uses fixed positioning to escape overflow:hidden parents.
// Props: value, onChange(value), options [{value, label, icon?}], placeholder, className, size ('sm'|'md')
// icon (optional, per-option): a small React node (e.g. <FieldTypeIcon uidt=.../>)
// rendered before the label, both in the closed button and in the open list.
//
// T963 S2: the open list is MenuPrimitives now -- rows are MenuItem (which fixes
// a T239 violation: the current option was painted with bg-accent-bg instead of
// the left rule), group headers are MenuLabel, empty state is MenuNote. Rows are
// therefore text-xs at BOTH sizes; `size` keeps styling the TRIGGER only, which
// is a form control and takes its metrics from the T968 density map instead of
// the old px-3 py-2 recipe: sm -> inline (28px), md -> form (36px).
//
// T1170: this control became the DEFAULT for any list past FieldPrimitives'
// SEARCH_MIN, so three things it could skip while it was opt-in are now
// obligatory -- a native <select> has all three and losing them would be a
// regression, not a redesign:
//   * keyboard: arrows move, Enter picks, Escape closes. Typing narrowed the
//     list but the reader still had to reach for the mouse.
//   * `invalid`: the T935 orphan guard lives in <Select>; the searchable path
//     gets the same red frame + tooltip instead of showing a blank trigger for
//     a value that is no longer in the list.
//   * matching folds diacritics and splits the query on spaces, because the
//     names it filters are the tenant's ("Zamowienia przychodzace") and a
//     reader typing without Polish marks is not making a typo.
// T1192 is the fourth item on that same list: the list must SIZE to its
// content, because the control it now replaces did.
import { useState, useEffect, useRef } from 'react';
import useEscapeKey from '../hooks/useEscapeKey';
import { ChevronDown, X } from 'lucide-react';
import SmartPortal from './SmartPortal';
import { MenuSurface, MenuItem, MenuLabel, MenuNote, MenuSeparator } from './MenuPrimitives';
import { inputCls } from './fieldDensity';
// T1248: the matcher moved to utils/textFold, unchanged in behaviour except
// that stroke letters now fold too ('lukasz' finds 'Łukasz'). `matches` still
// takes a STRING label -- option.icon is a React element and must never reach it.
import { matches } from '../utils/textFold';


export default function SearchableSelect({ value, onChange, options = [], placeholder = '— select —', className = '', size = 'md', clearable = false, invalid = false, title, disabled = false, ...rest }) {
  const [open, setOpen]   = useState(false);
  const [query, setQuery] = useState('');
  const [menuW, setMenuW] = useState(undefined);
  const [cursor, setCursor] = useState(0);
  useEscapeKey(() => setOpen(false), open);
  const btnRef   = useRef(null);
  const inputRef = useRef(null);
  const rowsRef  = useRef([]);

  useEffect(() => {
    if (open) {
      setQuery('');
      setCursor(0);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [open]);

  const density   = size === 'sm' ? 'inline' : 'form';
  const filtered  = options.filter(o => o.value !== '' && matches(o.label, query));
  const selected  = options.find(o => o.value === value);
  const showClear = clearable && !query && value !== '' && value != null;
  // T38-S4: when options carry a `group` label (table picker grouped by base
  // for multi-base tenants) render them under group headers. No group for a
  // single-base tenant -> flat list, unchanged.
  const groupNames = [...new Set(filtered.map(o => o.group).filter(Boolean))];
  // Keyboard order must be RENDER order, so the flat list is built the same way
  // the JSX below walks it: ungrouped rows first, then each group in turn.
  const ordered = groupNames.length === 0
    ? filtered
    : [...filtered.filter(o => !o.group), ...groupNames.flatMap(g => filtered.filter(o => o.group === g))];
  rowsRef.current.length = ordered.length;

  const move = (delta) => {
    if (!ordered.length) return;
    const next = Math.min(ordered.length - 1, Math.max(0, cursor + delta));
    setCursor(next);
    rowsRef.current[next]?.scrollIntoView({ block: 'nearest' });
  };
  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown')      { e.preventDefault(); move(1); }
    else if (e.key === 'ArrowUp')   { e.preventDefault(); move(-1); }
    else if (e.key === 'Home')      { e.preventDefault(); setCursor(0); rowsRef.current[0]?.scrollIntoView({ block: 'nearest' }); }
    else if (e.key === 'End')       { e.preventDefault(); move(ordered.length); }
    else if (e.key === 'Enter')     {
      e.preventDefault();
      const pick = ordered[cursor];
      if (pick) { onChange(pick.value); setOpen(false); }
    }
  };

  const opt = (o) => {
    const i = ordered.indexOf(o);
    return (
      <MenuItem key={o.value} active={o.value === value}
        ref={el => { rowsRef.current[i] = el; }}
        className={i === cursor ? 'bg-canvas' : ''}
        iconNode={o.icon ? <span className="shrink-0 flex items-center">{o.icon}</span> : undefined}
        onMouseEnter={() => setCursor(i)}
        onClick={() => { onChange(o.value); setOpen(false); }}>
        {o.label}
      </MenuItem>
    );
  };

  // `className` reaches this control the way it reaches a native <select>: as
  // classes for the CONTROL. So it lands on the trigger (a conditional border,
  // a text tone) AND on the wrapper (which is the flex child, so `shrink-0` and
  // a fixed width have to be there too). `w-full` is the default, but a caller
  // that already states a width (MiniSelect's fixed w-[150px]) must not get
  // both -- two width utilities on one element resolve by CSS order, not by the
  // order they were written in, so the fixed width would win or lose at random
  // depending on how Tailwind happened to emit them.
  const hasWidth = /(^|\s)(w-|min-w-|max-w-|flex-1)/.test(className);
  const sizing = (hasWidth ? '' : 'w-full ') + className;
  // T2494: `flex-1` sizes the wrapper only; its button sits in a plain block and shrank to its text.
  const trigger = /(^|\s)flex-1/.test(className) && !/(^|\s)w-/.test(className) ? 'w-full ' + className : sizing;
  return (
    <div className={'relative ' + sizing} data-ss="1">
      <button
        ref={btnRef}
        type="button"
        disabled={disabled}
        title={title || (selected?.label ?? '')}
        onClick={() => { setMenuW(btnRef.current?.offsetWidth); setOpen(v => !v); }}
        {...rest}
        className={inputCls(density, trigger + ' text-left flex items-center justify-between gap-2 cursor-pointer disabled:opacity-50'
          + (invalid ? ' border-red-400 text-red-600' : ''))}>
        <span className={(invalid ? 'text-red-600' : selected?.value ? 'text-fg' : 'text-fg-faint') + ' truncate flex items-center gap-1.5 min-w-0 flex-1'}>
          {selected?.icon && <span className="shrink-0 flex items-center">{selected.icon}</span>}
          <span className="truncate">{selected?.value ? selected.label : placeholder}</span>
        </span>
        <ChevronDown size={16} className="text-fg-faint shrink-0" />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
        {/* T1192: the menu is at LEAST as wide as its trigger and otherwise as
            wide as its longest label -- never pinned to the trigger. `width:
            menuW` was invisible while this control was opt-in (only the field
            and table pickers used it, and both are wide), but T1170 made it the
            default past SEARCH_MIN, and the operator column of a filter row is
            a few dozen pixels: every option rendered as one letter plus an
            ellipsis, and the search box read "Se". A native <select>, which is
            what those call sites had before, always sized its list to the
            content. `--sp-max-w` is the real room to the viewport edge that
            SmartPortal's size() middleware publishes -- the same opt-in
            `--sp-max-h` has used since T316 -- so the longest label widens the
            menu but cannot push it off screen. SelectPill already had this
            shape (minWidth, not width); this makes the two agree. */}
        <MenuSurface style={{ minWidth: menuW, width: 'max-content', maxWidth: 'var(--sp-max-w, 22rem)' }}>
          <div className="px-1.5 pb-1.5 border-b border-line">
            <input
              ref={inputRef}
              value={query}
              onChange={e => { setQuery(e.target.value); setCursor(0); }}
              onKeyDown={onKeyDown}
              placeholder="Search..."
              className={inputCls('inline', 'w-full')}
            />
          </div>
          <div className="max-h-52 overflow-y-auto">
            {showClear && (
              <>
                <MenuItem icon={X} className="hover:text-red-500"
                  onClick={() => { onChange(''); setOpen(false); }}>
                  Clear selection
                </MenuItem>
                <MenuSeparator />
              </>
            )}
            {ordered.length === 0
              ? <MenuNote className="text-center">No results</MenuNote>
              : groupNames.length === 0
                ? ordered.map(opt)
                : <>
                    {filtered.filter(o => !o.group).map(opt)}
                    {groupNames.map(g => (
                      <div key={g}>
                        <MenuLabel className="pt-2">{g}</MenuLabel>
                        {filtered.filter(o => o.group === g).map(opt)}
                      </div>
                    ))}
                  </>
            }
          </div>
        </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
