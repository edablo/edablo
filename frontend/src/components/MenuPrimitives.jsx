// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MenuPrimitives.jsx — ONE menu, not seven copies (T960)
//
// Before this file every floating action list was written from scratch, and the
// copies had drifted on every axis at once:
//
//   row padding   px-3.5 py-2   (ViewTabs, SidebarNavMenu)
//                 px-3   py-2   (ButtonDropdown)
//                 px-3   py-1.5 (ViewSwitcher, ExportMenu, UndoHistoryMenu)
//                 px-2   py-1   (TableToolbar row-height)
//   row text      text-xs everywhere EXCEPT UndoHistoryMenu, on text-sm
//   eyebrow       text-[11px] (UndoHistoryMenu) vs text-2xs (ExportMenu)
//   hover         hover:bg-canvas (most) vs hover:bg-surface-2 (UndoHistoryMenu)
//   icon          size 13 (most) vs 14 (ViewSwitcher)
//   surface       bg-popover + rounded-xl (most), but ButtonDropdown drew its own
//                 in INLINE STYLE at calc(8px * var(--radius-factor)) -- 8px where
//                 the menu scale says 12, and invisible to the T958 radius gate,
//                 which keys on the `bg-popover` CLASS.
//
// ViewTabs and SidebarNavMenu had reached the point of holding character-identical
// className strings in two files, which is the signal from INSTRUKCJA's opening
// rule: two copies of the same thing are debt, merge them into one source.
//
// The canonical values below are the PLURALITY of what was already there, not new
// taste. Row = px-3 py-1.5 + text-xs, so a row is 28px -- the same hit area as the
// icon buttons in the toolbars these menus hang off.
//
// Two app norms are encoded here so no call site can miss them again:
//   * T956 icon scale -- a menu item is an in-row action, so its icon is 14.
//   * T239 active-row norm -- an active list/nav row is a 2px LEFT RULE and accent
//     text, never a tinted background. INSTRUKCJA names "menu" in that rule
//     explicitly, and ViewSwitcher was still painting `bg-accent-bg` on the
//     current view. The rule is present in BOTH states (transparent when
//     inactive) so selecting a row never shifts its content sideways.

import { forwardRef } from 'react';

/** The floating box every menu sits in. Radius/shadow/padding live here only. */
export const MenuSurface = forwardRef(function MenuSurface(
  { className = '', style, children, ...rest }, ref) {
  return (
    <div
      ref={ref}
      className={'bg-popover border border-line rounded-xl shadow-menu py-1 overflow-hidden ' + className}
      style={style}
      {...rest}
    >
      {children}
    </div>
  );
});

/** Uppercase eyebrow above a group of items ("History", "Export view"). */
export function MenuLabel({ className = '', children }) {
  return (
    <div className={'px-3 py-1 text-2xs font-medium uppercase tracking-wide text-fg-faint ' + className}>
      {children}
    </div>
  );
}

/** Hairline between groups. */
export function MenuSeparator({ className = '' }) {
  return <div className={'h-px my-1 ' + className} style={{ background: 'var(--line)' }} />;
}

/** A non-actionable row: empty states, "Nothing to undo yet." */
export function MenuNote({ className = '', children }) {
  return (
    <div className={'px-3 py-1.5 text-xs text-fg-faint ' + className}>{children}</div>
  );
}

/**
 * One row of a menu.
 *
 * icon        lucide component -- rendered at the T956 in-row size (14)
 * iconNode    pre-built node when the icon is not a plain lucide component
 *             (IconDisplay, SvgIcon, a coloured dot); wins over `icon`
 * right       trailing meta slot -- timestamp, shortcut, chevron
 * description second line under the label, at meta size
 * active      T239: 2px left rule + accent text, NO background fill
 * danger      destructive action -- red text, danger hover wash
 * disabled    non-actionable, keeps its space
 * indent      nested row (submenu target); replaces the left padding
 */
export const MenuItem = forwardRef(function MenuItem({
  icon: Icon, iconNode, right, description, active = false, disabled = false,
  danger = false, indent = false, className = '', style, children, ...rest
}, ref) {
  const tone = disabled ? 'text-fg-faint cursor-default'
    : danger ? 'text-red-500 hover:bg-danger-bg'
    : active ? 'text-accent'
    : 'text-fg-2 hover:bg-canvas';
  const pad = indent ? 'pl-9 pr-3' : 'px-3';
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled}
      className={`edablo-menu-item w-full flex items-center gap-2 ${pad} py-1.5 text-left text-xs transition-colors ${tone} ${className}`}
      // The rule is drawn in BOTH states so activating a row does not move it.
      style={{ borderLeft: '2px solid ' + (active ? 'var(--accent)' : 'transparent'), ...style }}
      {...rest}
    >
      {iconNode || (Icon && <Icon size={14} className="flex-shrink-0" />)}
      {description ? (
        <span className="flex-1 min-w-0 flex flex-col gap-0.5">
          <span className="truncate font-medium">{children}</span>
          <span className="truncate text-2xs text-fg-faint leading-none">{description}</span>
        </span>
      ) : (
        <span className="flex-1 min-w-0 truncate">{children}</span>
      )}
      {right && <span className="flex-shrink-0 text-2xs text-fg-faint">{right}</span>}
    </button>
  );
});
