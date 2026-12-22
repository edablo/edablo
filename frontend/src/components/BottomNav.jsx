// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BottomNav.jsx — T1534: the phone's bottom tab bar.
//
// WHY IT EXISTS. Below md the only way to another page is the drawer behind the
// hamburger, top-left — the far corner from a thumb holding the phone. The
// Northwind worker panel is three to five pages used one-handed, so every move
// between "My tasks" and "Timer" costs hamburger -> list -> tap.
//
// WHAT IT SHOWS: the nav entries the owner flagged `thumbBar` in the existing nav
// editor, in nav order. Nothing new decides membership, order or visibility:
//   * the entry already carries an ICON, and a bottom bar without icons does not exist;
//   * the entry already carries ROLES, so a fitter and a foreman get different
//     bars with no second configuration;
//   * order is the nav order, already draggable in the editor.
// The role filter is the SERVER's: /api/config/menu drops what the caller may
// not see, so this component cannot show a page its viewer cannot open.
//
// ⚠ THE FOUR-ENTRY LIMIT IS ENFORCED IN THE EDITOR, NOT HERE (the maintainer, T1534):
// the editor shows "3/4" and REFUSES the fifth with a reason. Truncating here
// instead would hide a configuration the owner made and could not see fail --
// the same silence this backlog keeps closing. So this renders what it is given;
// if five ever arrive (a hand-edited config), they will look wrong, and looking
// wrong is the honest outcome of a refusal that was bypassed.
//
// HEIGHT: it costs ~46px permanently, i.e. one card fewer in a list. That is the
// trade the maintainer accepted, and it is why the bar is phone-only.
import { useMemo } from 'react';
import { NavLink } from 'react-router-dom';
import SvgIcon from './IconPicker/SvgIcon';

// Entries -> tabs, flattened across sections: a bar has no sections, and the
// entry's own icon/label/url is everything a tab needs.
export function thumbTabs(menu) {
  const out = [];
  for (const sec of Array.isArray(menu) ? menu : []) {
    for (const sub of (sec && Array.isArray(sec.subsections) ? sec.subsections : [])) {
      if (!sub || !sub.thumbBar || !sub.id) continue;
      out.push({ id: sub.id, label: sub.label || String(sub.id),
                 url: sub.url || ('/' + sub.id), icon: sub.icon || '' });
    }
  }
  return out;
}

export default function BottomNav({ menu }) {
  const tabs = useMemo(() => thumbTabs(menu), [menu]);
  if (!tabs.length) return null;
  return (
    // data-app-bottomnav: the 40px touch-target rule in index.css keys off this
    // attribute, like [data-app-topbar] and [data-app-sidebar]. One CSS rule for
    // the whole chrome, not a per-component fix (T711).
    // paddingBottom carries the home-indicator inset so the last row of tabs is
    // not under it on a gesture-navigation phone.
    <nav data-app-bottomnav="1" aria-label="Primary"
      className="md:hidden flex-shrink-0 flex items-stretch border-t border-line bg-surface"
      style={{ paddingBottom: 'env(safe-area-inset-bottom, 0px)' }}>
      {tabs.map((tabItem) => (
        <NavLink key={tabItem.id} to={tabItem.url} end
          className={({ isActive }) =>
            'flex-1 min-w-0 flex flex-col items-center justify-center gap-0.5 px-1 py-1.5 transition-colors '
            + (isActive ? 'text-accent-strong' : 'text-fg-muted')}>
          {({ isActive }) => (<>
            {/* T1496/DESIGN_style: the active tab is a MARK, not a filled tile --
                the same rule the nav rows follow. */}
            <span aria-hidden="true"
              className={'h-0.5 w-6 rounded-full ' + (isActive ? 'bg-accent' : 'bg-transparent')} />
            {tabItem.icon ? <SvgIcon id={tabItem.icon} size={18} /> : <span className="h-[18px]" />}
            {/* text-xs (12px), not the 11px text-2xs this chrome would otherwise
                use. MEASURED: at 11px the bar added three sub-12px texts to
                mobile_measure's count, which is a number T711 treats as a mobile
                defect and reports on every run. The labels truncate at four tabs
                either way (390px / 4 = ~97px), so the smaller size bought
                nothing legible and cost a rule the panel measures itself by. */}
            <span className="text-xs leading-none truncate max-w-full">{tabItem.label}</span>
          </>)}
        </NavLink>
      ))}
    </nav>
  );
}
