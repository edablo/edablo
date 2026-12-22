// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ConfigNavRail.jsx
// T1083: THE setup rail. One component, one markup; every panel that shows a
// left nav inside the widget setup renders this -- WidgetConfigPanel for every
// widget type, MasterDetailConfig for the full-bleed master detail.
//
// It existed TWICE before this ticket. MasterDetailConfig carried a hand copy
// introduced with the words "Markup mirrors the WCP body 1:1", and it went
// stale the way a copy always does: it kept the pre-T796 colorMap chips (a pale
// blue/purple tile on the active item and no lightness gap saying what is
// clickable), it kept `bg-canvas` after T1051 S3 moved the rails to surface-2,
// and -- the one that mattered -- it dropped the disabled branch, "every item
// is always enabled here". So T1077's rule (show every tab, grey the ones that
// do not apply) was quietly untrue in exactly one panel, and a master-detail-
// only tab could exist there that no other rail had ever heard of.
//
// Availability is the CALLER's answer, never the rail's: pass `available` and
// the rail greys everything outside it, no-ops the click, and says why in the
// collapsed tooltip. The rail knows how a nav item looks, not which ones this
// widget has -- that lives in navConfig.NAV_AVAILABLE.
import { ChevronsLeft, ChevronsRight } from 'lucide-react';
import { chapterIssueText } from '../../utils/setupIssueRefs';   // T1276: one sentence for both rails
import { NAV_ICONS, NAV_LABELS } from './navConfig';
import { HelpAnchor } from '../../help/HelpText';   // T1112 S5: the rail explains itself

export default function ConfigNavRail({
  sections,                 // [{ id, label, color, items: [itemId] }] -- the full list, greying included
  available,                // itemIds enabled for the current object; everything else renders greyed
  active,                   // active itemId
  onSelect,                 // (itemId) => void, called only for enabled items
  collapsed,                // icons-only rail
  onToggleCollapse,
  groupLabel,               // optional (section) => string, e.g. the active view type as the purple header
  issues,                   // T1276: { itemId: [issue] } -- chapters holding a broken reference
  side = 'left',            // T1296: which side of the panel the rail hugs
}) {
  // T1296: the rail belongs against the SCREEN edge the setup window is docked
  // to, so collapsing and expanding does not fling the icons across the panel.
  // Three things mirror, and all three are directional statements about where
  // the content is: the divider, the collapse chevron, and the active marker
  // (T239's 2px bar, which points AT the content it selects).
  const right = side === 'right';
  return (
    <div className={`flex flex-col shrink-0 bg-surface-2 ${right?'border-l':'border-r'} border-line transition-all duration-150 ${collapsed?"w-12":"w-44"}`}>
      {/* Toggle collapse button */}
      <div className="shrink-0 p-1.5 border-b border-line flex justify-center">
        <button onClick={onToggleCollapse} title={collapsed?'Expand':'Collapse'}
          className="rounded-lg p-1.5 transition-colors flex-shrink-0 flex items-center justify-center"
          style={{color:'var(--fg-faint)'}}
          onMouseEnter={e=>{e.currentTarget.style.background='var(--surface-2)';e.currentTarget.style.color='var(--fg-muted)';}}
          onMouseLeave={e=>{e.currentTarget.style.background='transparent';e.currentTarget.style.color='var(--fg-faint)';}}>
          {/* The chevron points where the PANEL will grow, which flips with the
              rail's side: a left rail opens rightwards, a right rail leftwards. */}
          {(collapsed !== right) ? <ChevronsRight size={16}/> : <ChevronsLeft size={16}/>}
        </button>
      </div>
      <div className="py-1.5 px-1 flex flex-col overflow-y-auto overflow-x-hidden flex-1">
        {sections.map((section,si)=>(
          <div key={section.id ?? si}>
            <div className={`relative px-2 pb-0.5 ${si===0?"pt-1":"pt-2"}`}>
              <p className={`text-xs font-semibold uppercase tracking-wide truncate ${collapsed?"opacity-0":"text-fg-faint"}`}>{groupLabel?.(section) ?? section.label}</p>
              {collapsed&&si>0&&<div className="absolute inset-0 flex items-center"><div className="flex-1 h-px bg-surface-2"/></div>}
            </div>
            {section.items.map(itemId=>{
              const isEnabled = available.includes(itemId);
              const isActive  = active===itemId;
              // [T796] Two questions were riding one signal here. WHICH section is
              // open is positional: the 3px accent bar plus the accent-bg tint on the
              // button already say it, so the glyph needs no fill of its own. WHAT IS
              // CLICKABLE is the question the icons themselves must answer, and that
              // one wants a LIGHTNESS gap, not a hue swap: enabled icons ride
              // full-strength fg-2, unavailable ones drop to fg-faint at 40%. The old
              // rail did the reverse -- a pale blue-100 chip on the active item while
              // every other icon sat at the same mid grey, so nothing told you what
              // you could not click. (Hue was decorative anyway: only the ACTIVE entry
              // was ever coloured, so no two colours were ever side by side. colorMap
              // and its long-dead off/dis entries went with it.) Hover pulls an
              // enabled icon to accent as the affordance cue.
              const iconBg    = isActive?'text-accent':isEnabled?'text-fg-2 group-hover:text-accent':'text-fg-faint opacity-40';
              // T1276: how many broken references this chapter holds, and the
              // sentence that says WHICH setting -- a dot that only says "something"
              // sends the reader back to hunting inside the tab.
              const chIssues  = (issues && issues[itemId]) || [];
              const nIssues   = chIssues.length;
              const issueText = chapterIssueText(NAV_LABELS[itemId], chIssues);
              const labelCls  = isActive?'font-semibold text-accent-strong':isEnabled?'font-medium text-fg-2':'font-normal text-fg-faint opacity-50';
              // T1237: the cursor branch below is SEPARATE from the background
              // branch on purpose. Merged, an item that is active AND unavailable
              // took the `bg-accent-bg` arm and lost `cursor-default` -- harmless
              // while a button's default cursor was an arrow anyway, but T1237
              // gives enabled buttons a hand at the base layer, so the miss would
              // now PROMISE a click that `onClick` refuses (it early-returns on
              // !isEnabled). Four guards in WidgetConfigPanel keep `active` inside
              // the available set, so that state was not reachable when measured --
              // this drops the dependency on all four staying correct.
              return(
                <HelpAnchor key={itemId} id={`nav.${itemId}`} disabled={!isEnabled}>
                <button
                  title={issueText || (collapsed?(isEnabled?NAV_LABELS[itemId]:`${NAV_LABELS[itemId]} — not available`):undefined)}
                  onClick={()=>{if(isEnabled)onSelect(itemId);}}
                  className={`group relative flex items-center rounded-lg transition-colors w-full text-left mb-0.5
                    ${collapsed?'justify-center p-1':'px-2 py-1 gap-2'}
                    ${isEnabled?'':'cursor-default'} ${isActive?'':(isEnabled?'hover:bg-surface-2':'')}
                  `}>
                  {/* T1496: the active chapter is the STRIPE, not a background (DESIGN_style,
                      norm T237: 2px rule in var(--accent), accent text, ZERO background --
                      `bg-accent/10` on an active list row is explicitly called obsolete).
                      This rail carried the pre-T237 norm and new panels copy it, which is
                      why it mattered more here than the two pixels suggest. The stripe is
                      rendered in BOTH states, transparent when inactive, so selecting a
                      chapter never changes what else is on the line. */}
                  <span aria-hidden="true"
                    className={`absolute ${right?'right-0 rounded-l-full':'left-0 rounded-r-full'} top-1.5 bottom-1.5 w-0.5 ${isActive?'bg-accent':'bg-transparent'}`}/>
                  <span className={`flex items-center justify-center w-6 h-6 rounded-lg shrink-0 ${isActive?iconBg:'group-hover:bg-surface-2 '+iconBg}`}>
                    {NAV_ICONS[itemId]}
                    {/* T1276 (the maintainer): a chapter holding a reference to a deleted
                        field says so from OUTSIDE, so nobody has to open every tab
                        to find it -- which is exactly the half-hour he lost on a
                        pivot. On the ICON, not next to the label, because the rail
                        collapses to icons and a marker that disappears when the
                        rail narrows is missing whenever space is tight. */}
                    {nIssues>0&&(
                      <span aria-hidden="true"
                        className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-amber-500 ring-2 ring-surface-2"/>
                    )}
                  </span>
                  {!collapsed&&<span className={`text-2xs leading-tight ${labelCls}`}>{NAV_LABELS[itemId]}</span>}
                </button>
                </HelpAnchor>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
