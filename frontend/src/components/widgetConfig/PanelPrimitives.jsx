// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/PanelPrimitives.jsx
// Shared form primitives, table hook, and small UI atoms used across
// WidgetConfigPanel tabs. Extracted from WidgetConfigPanel.jsx (WCP slice 1).
import { useState, useEffect, useRef, useCallback } from "react";
import { getBrTables } from "../../api/baserow";
import { baseGroupLabels } from "../../utils/tableGroups";  // T38-S4: tag table options by base
import { Eye, Info, EyeOff, AlignLeft, AlignCenter, AlignRight, Copy, Trash2, Lock, Users, Check, ChevronDown } from "lucide-react";
import { permsSelection, roleLabel, activeRoles } from "../../utils/roles";   // T1107: roles have no colour
import { Select, inputCls, withOrphanOption } from "../FieldPrimitives";
import { selectCls } from "../fieldDensity";   // T1252: the filter trigger stands level with a form input
import SmartPortal from "../SmartPortal";
import Segmented from "../Segmented";   // T1472: one segmented control, re-exported here as Seg                                   // T1099: the RolePicker popover
import { MenuSurface, MenuItem, MenuSeparator, MenuNote } from "../MenuPrimitives";   // T1099: its rows (T963)
import useEscapeKey from "../../hooks/useEscapeKey";
import { HelpTip, HelpAnchor, HelpLong } from "../../help/HelpText";  // T1112: shared help registry

// T968 S2: the T935 orphan guard moved to FieldPrimitives (one-way dependency:
// this file -> FieldPrimitives -> fieldDensity). Re-exported so any historical
// import path keeps working.
export { withOrphanOption };

// T65: role ids/labels now come from utils/roles (tenant-aware, active-only).
// ALL_ROLES/ROLE_COLORS removed — import { activeRoles, activeBusinessRoles,
// roleLabel } from utils/roles instead. T1107: roles have no colour at all.

export const Ico = {
  eye:    <Eye    size={16} />,
  info:   <Info   size={16} />,
  off:    <EyeOff size={16} />,
  alignL: <AlignLeft   size={16} />,
  alignC: <AlignCenter size={16} />,
  alignR: <AlignRight  size={16} />,
  copy:   <Copy   size={16} />,
  trash:  <Trash2 size={16} />,
};

export function useTables(){
  const [t,setT]=useState([]);
  useEffect(()=>{getBrTables().then(r=>{
    const raw=r?.tables??r?.list??[];
    const grp=baseGroupLabels(raw);   // {} unless the tenant spans >1 base
    setT(raw.map(x=>({value:x.id,label:x.title??x.id,group:grp[x.id]})));
  }).catch(()=>{});},[]);
  return [{value:'',label:'— select —'},...t];
}

// T902: `aux` = optional right-hand affordance on the label line (a manage/gear
// button), the stacked-field counterpart of PickerRow's aux. When it is absent
// the markup is byte-identical to before, so no existing caller shifts.
// T1220 S1: a source row the host FIXES -- shown, greyed, with the reason
// spelled out under it. Same decision as T1123 one level down: absence carries
// two meanings at once ("this does not exist" / "this cannot be changed here"),
// and a Data Source tab that shows only the ONE picker you may touch never says
// what the value is bound to. The reason is a visible caption rather than a
// tooltip, because unlike a greyed nav item this row has no second state
// somewhere else that would explain it by lighting up.
export function LockedSourceRow({label,value,reason}){
  return (
    <F label={label}>
      <div className="text-xs text-fg-faint px-2 py-1.5 border border-line rounded-lg bg-canvas opacity-70 select-none truncate" title={typeof value==='string'?value:undefined}>{value || '\u2014'}</div>
      {reason && <p className="text-2xs text-fg-faint leading-snug px-0.5 mt-1">{reason}</p>}
    </F>
  );
}
// T1220 S1: the same locked row, resolving the table NAME itself. Kept a
// component rather than a helper so `useTables` only fires where a locked row is
// actually rendered -- StatTileConfig deliberately skips its own table fetch
// when the source is locked, and that saving should survive this row.
export function LockedTableRow({tableId,label='Table',reason}){
  const tables=useTables();
  const name=tableId==null?null:(tables.find(t=>String(t.value)===String(tableId))?.label||`#${tableId}`);
  return <LockedSourceRow label={label} value={name} reason={reason}/>;
}
// T1349: `help` names a help/registry.js entry -- the (i) trigger sits on the caption
// itself, so a group or a field explains itself without a hand-written hint paragraph.
//
// T1475: `hint` is the paragraph under the control, which eleven private copies of
// this component carried and this one did not -- which is a large part of why they
// stayed private. The caption is `text-fg-faint`, not the `text-fg-muted` it used to
// be: measured across widgetConfig, faint was 14 sites to muted's 6, and every one
// of those eleven copies already rendered faint. The maintainer picked the majority, so the
// widget panels do not move and the six older callers here follow the primitive.
export function F({label,aux,children,help=null,hint=null}){
  const lbl = <label className="text-xs font-medium text-fg-faint uppercase tracking-wide">{label}{help && <HelpTip id={help} />}</label>;
  return <div className="space-y-1">{aux ? <div className="flex items-center justify-between gap-2">{lbl}{aux}</div> : lbl}{children}{hint && <p className="text-2xs text-fg-faint leading-relaxed">{hint}</p>}</div>;
}
// T1051 S1: the ONE grouping primitive for setup/inspector panels. It does not
// invent a look -- it promotes the idiom that already reads best in the product
// (BadgesTab and StatTile/Config: a rule, an uppercase micro-caption, then the
// controls) and retires the three weaker ones it competes with:
//   - the bare `<div className="h-px bg-surface-2"/>` hairline, which separates
//     concerns without ever naming them;
//   - a block's own private caption at a different size (SectionFiltersEditor
//     used text-xs font-semibold where the pattern uses text-2xs font-medium);
//   - nothing at all, i.e. the flat `<F label>` run this ticket is about.
//
// A group is a RULE, not a BOX. That is the entire nesting answer: a card draws
// a frame, a group draws one line, so a group inside a card inside a docked
// panel is still ONE frame deep. "Card or group, never both" stops being a
// convention someone has to police and becomes something the markup cannot get
// wrong.
//
// The leading rule is dropped by :first-child, not by a prop, so a group that
// opens its tab cannot show a stray line under the panel header and no caller
// has to remember which of its groups is first. Conditional siblings that render
// nothing do not count, because :first-child is DOM-based.
//
// `aux` mirrors F's (T902): a caption line that carries an action, e.g. the
// "Add filter" button that used to live in SectionFiltersEditor's private
// header. Without it, every self-captioned block would have stayed a separate
// idiom forever. Markup is identical to the plain case when aux is absent.
//
// Naming rule that travels with it: a group is named for what separates it from
// its SIBLINGS, never for the tab that holds it -- a group called "Filters"
// inside the Filters tab tells the eye nothing. A tab with only ONE concern
// therefore gets no group at all: a boundary marker with nothing to bound is
// noise, which is also why the trigger is the number of concerns and not the
// number of controls.
export function SetupGroup({label,aux,children,help=null}){
  const cap = <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">{label}{help && <HelpTip id={help} />}</div>;
  return (
    <div className="pt-2 border-t border-line space-y-2 first:pt-0 first:border-t-0">
      {aux ? <div className="flex items-center justify-between gap-2">{cap}{aux}</div> : cap}
      {children}
    </div>
  );
}

// T1123 (the maintainer 2026-08-22): the ONE way a setup section says "not here".
//
// House rule this implements: a section the current host cannot use is PRESENT
// and greyed, never absent. ConfigNavRail has done this since T1083 -- an item
// a widget cannot use renders disabled (icon opacity-40, label opacity-50) and
// the file carries the scar of the one time that branch was deleted. Sections
// INSIDE a tab were still dropping out of the tree, so the Display tab had a
// different shape depending on which host opened it, and absence carried two
// meanings at once: "this does not exist" and "this cannot be used here".
//
// the maintainer's decision, verbatim in intent: grey the header, nothing more. No badge,
// no "configured" marker, no expanded dead controls. A section that does not
// apply to the current view is not this view's business -- and if the widget is
// later moved somewhere it DOES apply, the designer goes and looks and finds the
// earlier configuration still there. Config is remembered; it is just not
// advertised where it cannot be used.
//
// The caption keeps the live section's typography and its place in the run
// (`pt-3 border-t border-line`, same uppercase micro-caption) so the tab does not
// resize or reorder between hosts -- that stability IS the feature. Only the ink
// changes, mirroring the rail's disabled label.
//
// `helpId` is required in practice: grey WITHOUT a reason is a dead control, and
// the reason is the half of this that a designer actually needs. HelpAnchor wraps
// the whole header, so hovering anywhere on the row says why -- deliberately NOT
// the rail's `disabled` arm, which SUPPRESSES the tooltip on disabled items. A
// nav item that lights up elsewhere explains itself by lighting up; a section
// header has no such second state to be seen in.
// T1130: its only consumer (the Levels section inside the list Display tab) went
// to the setup rail as a chapter of its own, so nothing calls this right now.
// It stays because the RULE it carries is the maintainer's, not this ticket's: a setup
// section the host cannot use is present and greyed with a reason from
// help/registry.js, never absent. The next section in that position gets the
// primitive rather than a fourth hand-rolled variant of it.
export function SetupSectionUnavailable({ label, helpId, helpParams }) {
  return (
    <div className="pt-3 border-t border-line">
      <HelpAnchor id={helpId} params={helpParams}>
        <span className="text-xs font-medium text-fg-faint opacity-50 uppercase tracking-wide">{label}</span>
      </HelpAnchor>
    </div>
  );
}

// T1051 S2 (the maintainer 2026-08-17): the ONE expandable tile for setup panels. It was
// hand-written five times in four files (BadgesTab, ButtonsTab, UserFiltersTab
// twice, TableColorRulesEditor), and one afternoon of surface work had to sweep
// all of them THREE times over -- white vs canvas on the header, hover, the lift
// while open. The fifth sweep is this component instead.
//
// The recipe, in one place:
//   border on the wrapper, and the wrapper alone -- so a tile inside a card is
//   still one frame deep;
//   bg-surface on the header row, because white marks the object you grab and
//   open, not merely the box you type in;
//   hover:bg-surface-2, NOT hover:bg-canvas -- against a canvas panel a canvas
//   hover makes the tile dissolve into the background instead of reading as
//   feedback;
//   bg-surface-2 on the open body, plus shadow-sm on the wrapper, because an
//   open tile has to outweigh the bordered controls inside it and neither cue
//   carries every theme alone (the colour step is real in the dark themes and
//   ~2% in the light ones).
//
// Padding is deliberately NOT a prop. The five sites had drifted to px-2 / px-2.5
// / px-3 with no reason behind any of them, and a primitive that lets each caller
// keep its own spacing would preserve exactly the drift it exists to end.
//
// `innerRef` and `style` carry dnd-kit's setNodeRef and transform; every caller
// is sortable. `dim` is the caller's opacity class for a hidden/disabled entry.
// T1051 (the maintainer 2026-08-17): the ONE inline rename for setup panels. It existed as
// three private copies (SidebarSetupSection, UserFiltersTab, SectionFiltersEditor)
// which had already drifted apart on the thing that matters most -- what happens
// to an EMPTY name. Two of them silently refused it and snapped the old name back,
// one accepted it, and nothing said which was intended.
//
// Settled: an empty name COMMITS. Refusing it was a bug, not a safeguard -- every
// entry that can be renamed this way is identified by an icon and its position as
// well as its text, so a blank label is a legitimate choice and not a broken row.
//
// Visible by default: border-line + bg-surface, not the old border-transparent /
// bg-transparent, which made a field indistinguishable from a label until you
// happened to hover it.
//
// `dirty` guards the controlled-value sync: without it, a re-render mid-typing
// would snap the input back to the committed value.
//
// T1119 `selectDefaults` (string | string[], opt-in): focusing the field while it
// still holds one of those labels selects the whole value, so the next keystroke
// replaces it. Only DEFAULT labels belong here -- a name the designer chose keeps
// the plain caret, because select-all on real work turns one keypress into a wipe.
// Two mechanics, both required: select() runs on focus (mousedown has already
// placed the caret by then), and the mouseup that follows THAT focus is prevented
// once, or the browser collapses the selection back to the click point. The guard
// is armed only by focus, so a deliberate drag-select inside an already-focused
// field is never eaten.
export function InlineRename({value,onCommit,placeholder,className='',selectDefaults=null}){
  const [v,setV] = useState(value ?? '');
  const dirty = useRef(false);
  const selectedOnFocus = useRef(false);
  useEffect(() => { if (!dirty.current) setV(value ?? ''); }, [value]);
  const commit = () => {
    dirty.current = false;
    const t = v.trim();
    if (t !== (value ?? '')) onCommit(t);
  };
  const isStillDefault = () => {
    if (selectDefaults == null) return false;
    const list = Array.isArray(selectDefaults) ? selectDefaults : [selectDefaults];
    return list.includes((v ?? '').trim());
  };
  return (
    <input value={v} placeholder={placeholder}
      onChange={e => { dirty.current = true; setV(e.target.value); }}
      onFocus={e => { if (isStillDefault()) { e.currentTarget.select(); selectedOnFocus.current = true; } }}
      onMouseUp={e => { if (selectedOnFocus.current) { e.preventDefault(); selectedOnFocus.current = false; } }}
      onBlur={() => { selectedOnFocus.current = false; commit(); }}
      onKeyDown={e => { if (e.key === 'Enter') { commit(); e.currentTarget.blur(); } }}
      className={'flex-1 min-w-0 text-xs px-1.5 py-1 rounded-lg border border-line bg-surface focus:border-accent focus:outline-none ' + className} />
  );
}

// T2539: `wrap` lets a crowded header put its controls on a second line, so the name stays readable.
export function SetupTile({expanded=false,header,dim='',innerRef,style,children,wrap=false}){
  return (
    <div ref={innerRef} style={style}
      className={'border border-line rounded-lg overflow-hidden ' + (expanded ? 'shadow-sm' : '')}>
      <div className={'flex items-center gap-2 px-2 py-1.5 bg-surface hover:bg-surface-2 transition-colors ' + (wrap ? 'flex-wrap ' : '') + dim}>
        {header}
      </div>
      {expanded && children != null && (
        <div className="px-2.5 py-2.5 border-t border-line bg-surface-2">{children}</div>
      )}
    </div>
  );
}

export function FI({value,onChange,placeholder,type='text'}){
  // T968 S2: metrics from the DENSITY map (inline, 28px) -- was a private
  // px-2.5 py-1.5 recipe at ~30px. Rides with FS so mixed rows stay level.
  return <input type={type} value={value??''} onChange={e=>onChange(e.target.value)} placeholder={placeholder}
    className={inputCls('inline','w-full')}/>;
}
export function FTA({value,onChange,placeholder,rows=2}){
  // Deliberately NOT on the density map: a textarea is multi-line, so a fixed
  // h-7 would break `rows`. Keeps the py recipe; only controls with ONE line
  // of text take their height from DENSITY.
  // T1051: bg-surface added. It had none, which was invisible while the panel
  // was white and would have left the only multi-line input in the panel sitting
  // grey-on-grey once the body became canvas.
  return <textarea rows={rows} value={value??''}  onChange={e=>onChange(e.target.value)} placeholder={placeholder}
    className="w-full text-xs px-2.5 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent resize-none placeholder:text-fg-faint"/>;
}
// T935 lives in FieldPrimitives now (see re-export above); both selects below
// are thin wrappers over <Select>, which carries the orphan guard and the
// T38-S4 optgroups. One source for the invariants AND for the metrics.

export function FS({value,onChange,options=[],settled=false}){
  // T968 S2: was a private ~30px recipe (text-xs px-2.5 py-1.5); now the
  // inline density (28px) shared with the filter rows and MiniSelect. Select's
  // options-mode also sets text-fg-2 and a label tooltip, which FS never had.
  return <Select density="inline" className="w-full" value={value} onChange={onChange}
    options={options} settled={settled}/>;
}
// T312: the ONE inline dropdown for config rows that need a small right-hand
// picker (record layout, open-at section, manual order, create-record form).
// FIXED width on purpose -- content-sized selects made every picker a different
// length, so stacked rows never lined up. Long labels clip; `title` + the open
// list carry the full text.
export function MiniSelect({value,onChange,options=[],title,disabled,settled=false}){
  // T968 S2: was ~26px (px-2 py-1); now the shared inline density (28px).
  // FIXED width and the mousedown stop survive; the T935 guard and the orphan
  // tooltip come from <Select> itself.
  return <Select density="inline" className="w-[150px] shrink-0" value={value}
    onChange={onChange} options={options} settled={settled}
    title={title} disabled={disabled} onMouseDown={e=>e.stopPropagation()}/>;
}

// T910: shared by every form/layout picker in the panel. There are no "default"
// entries any more: an unset picker shows PLACEHOLDER (which disappears once a
// choice is made) and NEW_PICK opens the relevant manager instead of writing a
// value, so "no forms yet" leads to creating one rather than to a phantom.
export const NEW_PICK = '__new__';
export const PLACEHOLDER = '\u2014 select \u2014';

// T1475: the empty OPTION, as opposed to the placeholder STRING. Four Config
// panels each declared `const EMPTY = { value: '', label: '— select —' }` beside
// a PLACEHOLDER they never imported. `emptyOption()` takes the word so the Timer
// can keep saying "none" (nothing is being selected there -- the entry simply has
// no link), without that being a second spelling of the same idea.
export const EMPTY_OPTION = { value: '', label: PLACEHOLDER };
export const emptyOption = (label = PLACEHOLDER) => ({ value: '', label });

// T1475: a toggle ROW -- caption, switch and the small line under it -- which is
// what three panels actually pasted. The `Toggle` below is only the switch, which
// is why importing it did not help them and they wrote their own instead. Same
// markup as those three copies, so nothing moves on screen.
// T1751: `aux` is the right-hand slot the per-role badge sits in, for the rows
// that switch on an OPERATION rather than a look. It holds a button, and a
// <label> around the whole row would make every click on that button flip the
// switch underneath it -- the trade-off OpRow already made -- so with `aux` the
// <label> shrinks to the caption and the row becomes a flex container.
export function ToggleRow({ label, on, set, hint = null, aux = null }) {
  const body = (
    <>
      <input type="checkbox" checked={!!on} onChange={e => set(e.target.checked)} className="mt-0.5" />
      <span><span className="font-medium text-fg">{label}</span>{hint && <span className="block text-2xs text-fg-faint">{hint}</span>}</span>
    </>
  );
  if (!aux) return <label className="flex items-start gap-2 text-xs text-fg-2 cursor-pointer">{body}</label>;
  return (
    <div className="flex items-start justify-between gap-2 text-xs text-fg-2">
      <label className="flex items-start gap-2 cursor-pointer">{body}</label>
      <div className="flex items-center shrink-0">{aux}</div>
    </div>
  );
}

// T1475: the text-ish field types a label or note picker offers. Two panels had
// this set under two names (TEXT_UIDTS, TEXT) with identical contents.
export const TEXT_UIDTS = new Set(['SingleLineText', 'LongText', 'Text']);

// T312: sub-row that carries a MiniSelect under its toggle row. Right-aligned
// so every picker in the panel shares one column; `aux` (a manage/gear button)
// sits LEFT of the select so the select's right edge never moves.
export function PickerRow({label,aux,children}){
  return(
    <div className="flex items-center justify-end gap-2 pb-1.5">
      <span className="text-xs text-fg-faint truncate">{label}</span>
      {aux}
      {children}
    </div>
  );
}

// T1472: the implementation moved to components/Segmented.jsx so a widget
// toolbar can use it without pulling this 700-line module (and the Baserow
// client with it) into its chunk. Re-exported under the old name: the ten
// callers here keep working, and there is still exactly one implementation.
export function Seg({ value, onChange, options = [] }) {
  return <Segmented value={value} onChange={onChange} options={options} />;
}

export function IcoBtn({ico,active,onClick,title,sq}){
  return <button title={title} onClick={onClick}
    className={'flex items-center justify-center rounded-lg border transition-colors '+( sq?'w-7 h-7 ':'flex-1 py-1 ')+(active?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60 hover:text-fg-2')}>{ ico}</button>;
}

// T1492: `title` and `disabled` are additive and default to the old behaviour,
// so the 36 existing call sites are untouched. They exist because five places
// were drawing their own switch rather than use this one, and two of the five
// needed exactly these: a hover explanation ("This colour pulses"), and the
// greyed-out state on a token permission the caller may not change. Without
// them, replacing those copies would have SILENTLY DROPPED a tooltip and an
// access rule -- i.e. the de-duplication would have cost behaviour, which is
// the usual reason a copy gets written in the first place.
export function Toggle({ checked, onChange, title = undefined, disabled = false }) {
  // T1051: the OFF track keeps bg-surface-2 but gains an inset ring. In light
  // mode surface-2 (#f3f4f6) against a canvas panel (#f9fafb) is a 2% step --
  // effectively invisible -- so without the ring an unchecked toggle would have
  // read as empty space. Inset ring rather than a border, so the 20x36 geometry
  // does not shift. Dark mode has real contrast already; the ring is harmless there.
  return (
    <button role="switch" aria-checked={checked} title={title} disabled={disabled}
      onClick={() => onChange(!checked)}
      className={'relative inline-flex h-5 w-9 items-center rounded-full transition-colors flex-shrink-0 '
        + (disabled ? 'opacity-55 cursor-not-allowed ' : '')
        + (checked ? 'bg-accent' : 'bg-surface-2 ring-1 ring-inset ring-line')}>
      <span className={'inline-block h-3.5 w-3.5 transform rounded-full bg-surface shadow-sm transition-transform ' + (checked ? 'translate-x-[1.25rem]' : 'translate-x-0.5')} />
    </button>
  );
}

// T1099: the ONE "label on the left, control on the right" row for setup and
// inspector panels -- the shape every toggle row in InteractionsTab already has
// (label · [badge] · toggle). It exists because the RolePicker badge below has
// to sit NEXT TO its label in four files that used to stack a caption over a
// chip strip, and four private copies of `flex items-center justify-between`
// is exactly the drift T1051 cleaned up for tiles and renames. `hint` is the
// optional meta line under the row, at the meta size (T971).
export function SetupRow({label,hint,helpId,helpParams,children}){
  return (
    <div className="py-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-fg-2">{label}{helpId && <HelpTip id={helpId} params={helpParams} />}</span>
        {children}
      </div>
      {/* T1112: `helpId` is the way forward -- one registry entry, reused
          wherever the same setting appears. The literal `hint` stays for rows
          not yet migrated; it is not a second mechanism to reach for. */}
      {!helpId && hint && <p className="text-2xs text-fg-faint leading-snug mt-1">{hint}</p>}
    </div>
  );
}

// T1099 (the maintainer 2026-08-22): the ONE role-gate control for {visibleTo, ownerOnly}
// perms objects, everywhere a role gate is authored -- widget / section / view
// visibility, per-operation gates, action buttons, user-filter tabs and
// dropdowns, pivot metrics, PDF export, sidebar sections and (through the
// permsFromRoleList / roleListFromPerms adapters in utils/roles) the field
// editor's three allowlists. It replaces RolePermsChips (T244/T920), the
// sidebar's private RoleSelector (T918) and the InteractionsTab button+strip
// pair (T244/T853): three presentations of one model, and the inline chip strip
// among them painted every role colour into panels that were otherwise quiet.
//
// T1916 replaced the collapsed `X/Y` badge with role NAMES (see roleSummary):
// variant 'badge' (default, dense lists) and 'field' (a full-width form field
// under its label, which keeps the `X/Y` count on its right). What follows
// describes the pre-T1916 badge and still holds for its colours. Collapsed it
// was a badge: Users icon + `X/Y` (roles with access / all active
// roles, owner counted on both sides -- the sidebar's convention, kept). Neutral
// ink while everyone has access, accent once a restriction is in force; the
// tooltip names the roles. h-5 is the Toggle's height, so a "label · badge ·
// toggle" row does not grow by a pixel when the badge appears.
//
// Open it is a menu (MenuPrimitives, T963): the two ways OUT of the list on
// top -- "All roles" and, since T1365, "Owner only" (T239 active rule, no
// fill) -- then Owner -- locked, every gate bypasses it, a clickable owner row
// could only lie -- then the business roles ONE PER LINE with a check in a
// fixed slot, the label in the role's colour when on. Escape AND click-away
// close it (useEscapeKey + SmartPortal), per the picker rule.
//
// T1118: the menu is sized by the ROLE ROWS and by nothing else. It used to be
// shrink-to-fit between 180 and 260, and the widest thing in it was the footer
// -- whose sentence changes with the gate state ("Everyone. Uncheck a role to
// take it away." is 8 characters longer than "The checked roles, and the
// owner."). So the popover changed width on the very click that changed the
// state, and the row the cursor was aiming at moved. `w-max` takes the width
// from the widest row at max-content, so a long role label is shown in full
// instead of being truncated by a ceiling; the floor is the OLD ceiling, so no
// help note wraps tighter than it did; and the note is w-0/min-w-full, which
// paints it at the menu's full width while contributing zero to that width.
//
// Model unchanged (T238 S2/S3), byte-for-byte what canSeeByPerms /
// can_access_widget read:
//   ownerOnly            -> owner only
//   visibleTo []/absent  -> everyone
//   visibleTo [a,b]      -> those roles (and owner)
// Unchecking the LAST role writes ownerOnly ("nobody" is unexpressable and
// self-lockout would be worse); checking any role clears it; the full set
// normalises back to [] (= everyone). `ownerOnlyAllowed={false}` is for gates
// whose reader never looks at ownerOnly (a pivot column): the last role then
// simply cannot be unchecked, instead of the old adapter's silent "nobody ->
// everyone" flip, and the T1365 "Owner only" row is not drawn at all -- hidden
// rather than greyed, because there the state does not EXIST (the T1123
// boundary: a control for a property the host has no notion of would be
// promising a stop that isn't there). `title` names the gate in the tooltip;
// `hint` is a surface-specific caveat shown at the bottom of the menu, i.e.
// where the decision is being made.
// T1112: `helpId` supersedes `hint` -- the caveat is the same fact wherever the
// same gate appears, so it comes from help/registry.js and cannot drift between
// two rows that mean the same thing. The popover IS the disclosure surface here:
// a repeating collapsed row must not carry a visible warn line per instance, so
// the note shows the FULL registry text rather than a short line plus a nested
// trigger.
// T924: selection derived ONCE in roles.js and sanitised there against the
// active business slots, so a stored allowlist that still carries 'owner'
// (pre-T920 configs) or a deactivated slot neither counts toward X nor trips
// the "full set -> everyone" normalisation one role early.
function RoleCheckSlot({ on }) {
  return <span className="w-3.5 flex-shrink-0 flex justify-center">{on && <Check size={14} />}</span>;
}

// T1143: the badge + popover CHROME of a role control, with no model in it --
// open/close state, the Users-icon trigger, the escape/click-away contract and
// the menu geometry (T1118 w-max sizing). Extracted because a SECOND role
// control now exists (RoleSetPicker below, for role ASSIGNMENT rather than a
// role GATE) and copy-pasting this trigger into it is the T861 trap: two
// hand-kept copies of one presentation, drifting the moment either is touched.
// `accent` is the caller's word for "this control is in a non-default state" --
// a gate says that when it restricts; an assignment has no such state, so it
// simply never asks for it.
// `label` (T1847): a labelled, bordered trigger instead of the 20 px count badge,
// for the one place where picking roles is the point of the screen (Edit user)
// and a bare "7/9" read as a counter, not a control. Absent everywhere else.
// T1916 (the maintainer 2026-10-17, variant A, approved mock-ups): the gate's collapsed
// state reads as ROLE NAMES, never as an "x/y" counter that has to be decoded.
// One function writes that text for both shapes below, so the field and the
// badge can never describe the same gate in two different words:
//   everyone          -> "All roles" (badge: muted "All")
//   owner only        -> "Owner only"
//   1-2 roles missing -> "All except Technician[, Driver]"
//   otherwise         -> Owner first, then the checked roles; what does not fit
//                        becomes "+N" (3 names in the field, 2 on the badge)
// The full list stays in the tooltip.
function roleSummary({ roles, all, ownerOnly, selected }, compact = false) {
  if (all) return { text: compact ? 'All' : 'All roles', more: 0 };
  if (ownerOnly) return { text: 'Owner only', more: 0 };
  const missing = roles.filter(r => !selected.includes(r));
  if (missing.length > 0 && missing.length <= 2) return { text: `All except ${missing.map(roleLabel).join(', ')}`, more: 0 };
  const names = [roleLabel('owner'), ...selected.map(roleLabel)];
  const shown = names.slice(0, compact ? 2 : 3);
  return { text: shown.join(', '), more: names.length - shown.length };
}

function RoleMenuShell({ title, names, count, accent = false, label = null, variant = null, summary = null, children }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useEscapeKey(close, open);
  return (
    <>
      {label ? (
        <button ref={ref} type="button" onClick={() => setOpen(o => !o)}
          title={`${title}: ${names}`} aria-haspopup="menu" aria-expanded={open}
          className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-lg border border-line bg-surface text-xs font-medium text-fg-2 flex-shrink-0 transition-colors hover:border-accent/60 hover:text-accent">
          <Users size={14} />{label}<span className="text-fg-faint font-normal">{count}</span>
        </button>
      ) : variant === 'field' && summary ? (
        // T1916: a form field under its label -- border, control height, icon,
        // the names, the count and a chevron. Accent border once it restricts.
        <button ref={ref} type="button" onClick={() => setOpen(o => !o)}
          title={`${title}: ${names}`} aria-haspopup="menu" aria-expanded={open}
          className={'flex w-full min-w-0 items-center gap-2 h-8 px-2.5 rounded-lg border bg-surface text-xs text-fg-2 transition-colors '
            + (accent ? 'border-accent' : 'border-line hover:border-accent/60')}>
          <Users size={14} className={'flex-shrink-0 ' + (accent ? 'text-accent' : 'text-fg-muted')} />
          <span className="flex-1 min-w-0 truncate text-left">{summary.text}</span>
          {summary.more > 0 && <span className="flex-shrink-0 px-1.5 rounded-lg bg-surface-2 text-2xs text-fg-muted">+{summary.more}</span>}
          <span className="flex-shrink-0 text-2xs text-fg-faint">{count}</span>
          <ChevronDown size={14} className="flex-shrink-0 text-fg-faint" />
        </button>
      ) : summary ? (
        // T1916: the compact badge for dense lists -- one line of names instead
        // of "x/y". Muted text while everyone has access, an accent chip once it
        // restricts, a lock on "Owner only". It never takes more than 60% of its
        // row, so the row stays one line and the label next to it keeps its room.
        <button ref={ref} type="button" onClick={() => setOpen(o => !o)}
          title={`${title}: ${names}`} aria-haspopup="menu" aria-expanded={open}
          style={{ maxWidth: '60%' }}
          className={'inline-flex min-w-[2.75rem] items-center gap-1 h-5 px-1.5 rounded-lg text-2xs font-medium flex-shrink transition-colors '
            + (accent ? 'bg-accent-bg text-accent hover:bg-accent-tint/30' : 'text-fg-muted hover:text-fg-2 hover:bg-surface-2')}>
          {summary.text === 'Owner only' && <Lock size={12} className="flex-shrink-0" />}
          <span className="min-w-0 truncate">{summary.text}</span>
          {summary.more > 0 && <span className="flex-shrink-0">+{summary.more}</span>}
        </button>
      ) : (
      <button ref={ref} type="button" onClick={() => setOpen(o => !o)}
        title={`${title}: ${names}`} aria-haspopup="menu" aria-expanded={open}
        className={'inline-flex items-center gap-1 h-5 px-1.5 rounded-lg text-2xs font-medium flex-shrink-0 transition-colors '
          + (accent ? 'text-accent hover:bg-accent-bg' : 'text-fg-muted hover:text-fg-2 hover:bg-surface-2')}>
        <Users size={12} />{count}
      </button>
      )}
      {open && (
        <SmartPortal anchor={ref} onClose={close} placement="bottom-end">
          <MenuSurface className="w-max min-w-[260px] max-w-[340px]" role="menu">
            {children}
          </MenuSurface>
        </SmartPortal>
      )}
    </>
  );
}

export function RolePicker({ value, onChange, title = 'Visible to roles', hint, helpId, ownerOnlyAllowed = true, variant = 'badge' }) {
  const sel = permsSelection(value);
  const { roles: aNO, all, ownerOnly, selected } = sel;
  const summary = roleSummary(sel, variant !== 'field');
  const restricted = !all;
  const count = `${selected.length + 1}/${aNO.length + 1}`;
  const names = [roleLabel('owner'), ...selected.map(roleLabel)].join(', ');
  const write = (nx) => {
    if (nx.length === 0) {
      if (!ownerOnlyAllowed) return;
      onChange({ visibleTo: [], ownerOnly: true });
      return;
    }
    onChange({ visibleTo: nx.length === aNO.length ? [] : nx, ownerOnly: false });
  };
  const toggle = (r) => {
    const cur = all ? aNO : selected;
    write(cur.includes(r) ? cur.filter(x => x !== r) : aNO.filter(x => cur.includes(x) || x === r));
  };
  const state = ownerOnly
    ? 'Owner only. Check a role to share.'
    : (all ? 'Everyone. Uncheck a role to take it away.' : 'The checked roles, and the owner.');
  return (
    <RoleMenuShell title={title} names={names} count={count} accent={restricted} variant={variant} summary={summary}>
      <MenuItem active={all} iconNode={<RoleCheckSlot on={all} />}
        onClick={() => { if (!all) onChange({ visibleTo: [], ownerOnly: false }); }}>
        All roles
      </MenuItem>
      {/* T1365: the OTHER way out of the list, which is why it sits up here
          next to "All roles" rather than pretending to be one more checkbox
          below the separator. The state was always reachable -- unchecking the
          LAST role writes it -- but only by clicking off every role the tenant
          has, nine of them on northwind, and the maintainer reports closing a section down to
          the owner is a common edit. Named for the state the footer already
          names, NOT "Clear all": nothing is being cleared, and "clear" would
          suggest a gate nobody passes, which this model deliberately cannot
          express. Writes through `write([])` so the "empty list means owner
          only" rule keeps living in exactly one place.
          Not in tension with the locked Owner row below the separator: that row
          is inert because every gate bypasses the owner, so a checkbox on it
          could only lie. This row does not claim the owner can be switched off
          -- it switches off everyone ELSE, which is the one thing about the
          owner's access a gate is actually allowed to say. For the field-editor
          axes it reaches the same place through the utils/roles adapters, where
          ownerOnly round-trips to the explicit list ['owner'] -- non-empty on
          purpose, since an EMPTY roleAccess/editRoles means everyone. */}
      {ownerOnlyAllowed && (
        <MenuItem active={ownerOnly} iconNode={<RoleCheckSlot on={ownerOnly} />}
          onClick={() => { if (!ownerOnly) write([]); }}>
          Owner only
        </MenuItem>
      )}
      <MenuSeparator />
      <MenuItem disabled iconNode={<Lock size={14} className="flex-shrink-0" />} right="always">
        {roleLabel('owner')}
      </MenuItem>
      {aNO.map(r => {
        const on = selected.includes(r);
        return (
          <MenuItem key={r} iconNode={<RoleCheckSlot on={on} />} onClick={() => toggle(r)}
            className={on ? 'font-medium' : ''}>
            {roleLabel(r)}
          </MenuItem>
        );
      })}
      <MenuSeparator />
      {/* w-0 + min-w-full: renders at the menu's full width, contributes
          nothing to it (T1118). */}
      <MenuNote className="leading-snug w-0 min-w-full">{state}{helpId ? <> <HelpLong id={helpId} /></> : (hint ? ` ${hint}` : '')}</MenuNote>
    </RoleMenuShell>
  );
}

// T1143: role ASSIGNMENT -- the set of roles a USER holds. Same control as the
// gate above (Users icon + X/Y, popover checklist), deliberately, because the maintainer
// looks for role selection in one shape everywhere; the Add/Edit user modal was
// the last surface still painting a wrap-around strip of accent-filled chips,
// which is exactly the presentation T1099 retired from every gate.
//
// The MODEL is NOT the gate's and must not be adapted into it. A gate reads
// {visibleTo, ownerOnly} where an empty list means EVERYONE and owner is a
// locked row every gate bypasses. Here the list is flat and literal: it is the
// user's roles, owner is an ordinary (if powerful) choice, and an empty list
// would mean a user who can reach nothing -- so the last remaining role is not
// unchecked but disabled, which is the same guard the chip strip enforced by
// ignoring the click, only now visible instead of inert.
//
// Counting follows the T924 rule: only ACTIVE slots are shown and counted, so a
// role the owner has since deactivated cannot inflate X/Y next to a menu that
// never draws it. Writing, however, works off the RAW list, byte-for-byte what
// the chip strip did, so this is a presentation change and nothing else: the
// unchecking branch keeps a stale slot, and the checking branch drops it in the
// same canonical reorder it always did. No accent state: every user is some
// subset of the roles, so "restricted" would be true always and would say
// nothing.
export function RoleSetPicker({ value, onChange, title = 'Roles', label = null }) {
  const all = activeRoles();
  const raw = Array.isArray(value) ? value : (value ? [value] : []);
  const selected = all.filter(r => raw.includes(r));
  const count = `${selected.length}/${all.length}`;
  const names = selected.length ? selected.map(roleLabel).join(', ') : 'none';
  const toggle = (r) => {
    if (raw.includes(r)) {
      if (raw.length <= 1) return;                                  // keep at least one role
      onChange(raw.filter(x => x !== r));
    } else {
      onChange(all.filter(x => raw.includes(x) || x === r));         // canonical order
    }
  };
  const last = raw.length <= 1;
  return (
    <RoleMenuShell title={title} names={names} count={count} label={label}>
      {all.map(r => {
        const on = selected.includes(r);
        return (
          <MenuItem key={r} iconNode={<RoleCheckSlot on={on} />} disabled={on && last}
            onClick={() => toggle(r)} className={on ? 'font-medium' : ''}>
            {roleLabel(r)}
          </MenuItem>
        );
      })}
      <MenuSeparator />
      <MenuNote className="leading-snug w-0 min-w-full">
        {last ? 'A user needs at least one role, so the last one cannot be unchecked.'
              : 'The checked roles are what this user signs in with.'}
      </MenuNote>
    </RoleMenuShell>
  );
}

// T1252: the THIRD role control, and the first that is a FILTER -- neither a
// gate (RolePicker: who MAY) nor an assignment (RoleSetPicker: who IS). Three
// differences follow from that and none of them are cosmetic:
//   * empty means NO filter, so unlike an assignment it must be emptiable --
//     RoleSetPicker deliberately refuses to uncheck the last role;
//   * several roles may be checked at once and the answer is OR: a person is
//     shown if they hold ANY of them, which is how every other role test in
//     this platform reads (any-overlap, T56);
//   * the trigger is input-sized, because it stands in a toolbar next to a
//     search box rather than at the end of a settings row.
// Order comes from activeRoles(), the owner-set order the Roles page writes by
// dragging (T879) -- NOT alphabetical. Sorting the labels here was the first cut
// of this control and it was wrong: the owner arranged those roles in the order
// they think about their business, and a picker that re-sorts them silently
// overrules that on the one screen where both are visible at once.
export function RoleFilterPicker({ value = [], onChange, density = 'form', className = '' }) {
  const all = activeRoles();
  // Canonical order, and unknown/retired slots in the URL simply drop out.
  const sel = all.filter(r => (value || []).includes(r));
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  const label = !sel.length ? 'All roles'
    : sel.length === 1 ? roleLabel(sel[0])
    : `${sel.length} roles`;
  const toggle = (r) => onChange(sel.includes(r)
    ? sel.filter(x => x !== r)
    : all.filter(x => sel.includes(x) || x === r));
  return (
    <>
      <button ref={ref} type="button" onClick={() => setOpen(o => !o)}
        title={sel.length ? `Roles: ${sel.map(roleLabel).join(', ')}` : 'Filter by role'}
        aria-haspopup="menu" aria-expanded={open} aria-label="Filter by role"
        className={selectCls(density, `flex items-center gap-1.5 text-left ${className}`)}>
        <Users size={14} className="flex-shrink-0" style={{ color: 'var(--fg-faint)' }} />
        <span className="truncate flex-1 min-w-0">{label}</span>
        <ChevronDown size={14} className="flex-shrink-0" style={{ color: 'var(--fg-faint)' }} />
      </button>
      {open && (
        <SmartPortal anchor={ref} onClose={() => setOpen(false)} placement="bottom-end">
          <MenuSurface className="w-max min-w-[200px] max-w-[320px]" role="menu">
            {/* Not a role: the way OUT of the filter, which is why it sits above
                the separator rather than pretending to be one more checkbox. */}
            <MenuItem active={!sel.length} iconNode={<RoleCheckSlot on={!sel.length} />}
              onClick={() => onChange([])}>
              All roles
            </MenuItem>
            <MenuSeparator />
            {all.map(r => (
              <MenuItem key={r} iconNode={<RoleCheckSlot on={sel.includes(r)} />}
                onClick={() => toggle(r)} className={sel.includes(r) ? 'font-medium' : ''}>
                {roleLabel(r)}
              </MenuItem>
            ))}
            {sel.length > 1 && (
              <>
                <MenuSeparator />
                <MenuNote className="leading-snug w-0 min-w-full">
                  Anyone holding at least one of the checked roles.
                </MenuNote>
              </>
            )}
          </MenuSurface>
        </SmartPortal>
      )}
    </>
  );
}
