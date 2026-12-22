// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FieldPrimitives.jsx — ONE place that says how tall a form control
// is (T968). Two densities, assigned by the row the control sits in:
//
//   inline  h-7 (28px)  text-xs  px-2   toolbars, filter rows, chip bars --
//                                        the height of an icon button and of a
//                                        MenuItem row (T963), so mixed rows
//                                        finally sit on one line
//   form    h-9 (36px)  text-sm  px-3   labelled fields in panels and dialogs
//
// Before this file the app had FOUR recipes for the same element, built from
// py-* + line-height instead of a height: py-0.5/xs (~22), py-1/xs (~26,
// MiniSelect), py-1.5/xs (~30, the filter rows below), py-2/sm (~36). Four
// numbers out of two intentions. Height + flex centring makes the intention the
// token: change the map here and every migrated control follows -- which is the
// literal answer to "if I ever decide on ONE size, is it easy?" (the maintainer,
// 2026-08-08): yes, it becomes a one-line edit in DENSITY, plus whatever the
// S4 ratchet still lists as unmigrated.
//
// Class helpers exist alongside the <Select> component on purpose: files like
// FilterControl/ConditionRow already centralise their controls through a local
// SEL/INP constant, and for them swapping the SOURCE of that constant is the
// whole migration -- no tag churn, no behaviour risk. The component is for call
// sites that also want the T935 orphan guard and T38-S4 optgroups.

// T1500: DENSITY left this list -- all four of its consumers import it straight
// from fieldDensity, so the re-export only offered a second answer to "where
// does the density map officially live", which check_select_metrics already
// answers. It was the only dead re-export in frontend/src.
export { selectCls, inputCls, boxCls } from './fieldDensity';
import { selectCls } from './fieldDensity';
import SearchableSelect from './SearchableSelect';

// T1170: past this many options a native <select> stops being usable -- typing
// into it only jumps to the first letter, so "projek" does nothing and the
// reader scrolls a list of 25 tables by eye (the maintainer, 2026-08-26). At or above
// SEARCH_MIN the SAME <Select> call renders SearchableSelect instead, which
// filters as you type; below it the native control stays, because a "Search..."
// box over three options (Auto / Fixed) is noise, not help. The threshold lives
// here so the decision is one number in one file, not a judgement call repeated
// at every call site -- the same shape as the DENSITY map next door.
export const SEARCH_MIN = 8;

// T935 (moved here from PanelPrimitives in T968 S2, so the dependency between
// the two files stays one-way): a native <select> whose `value` matches NO
// <option> renders the FIRST option's label instead of reading as unset. Every
// options-mode Select routes through this, so an orphan value always carries
// its OWN warning option. `settled` = the caller asserts its async list has
// arrived; only then is an orphan an ERROR rather than "not loaded yet".
export function withOrphanOption(value, options = [], settled = false) {
  const v = value ?? '';
  if (v === '' || options.some(o => String(o.value) === String(v))) return options;
  return [{ value: v, label: settled ? `\u26A0 Missing \u2014 ${v}` : '\u2026', orphan: settled }, ...options];
}
const _hasOrphan = (opts) => opts[0]?.orphan === true;

/**
 * The select. options-mode carries the invariants:
 *   - T935 orphan guard (via withOrphanOption): a stored id absent from the
 *     list renders its OWN warning option, never the first option's label;
 *   - T38-S4 optgroups when options carry a `group`.
 * children-mode (no `options`) is the mechanical-migration escape hatch: same
 * classes, caller keeps rendering its <option>s, no guard.
 */
export function Select({
  value, onChange, options, density = 'inline', settled = false,
  disabled, title, className = '', style, children, ...rest
}) {
  const handle = onChange ? (e => onChange(e.target.value)) : undefined;
  if (!options) {
    return (
      <select value={value ?? ''} onChange={handle} disabled={disabled}
        title={title} style={style} className={selectCls(density, className)} {...rest}>
        {children}
      </select>
    );
  }
  const opts = withOrphanOption(value, options, settled);
  const bad = _hasOrphan(opts);
  const cur = opts.find(o => String(o.value) === String(value ?? ''));
  const groups = [...new Set(opts.map(o => o.group).filter(Boolean))];
  const orphanTitle = `This id is not in the list any more (${value}) \u2014 pick another one`;
  if (opts.length >= SEARCH_MIN) {
    // The empty-valued entry a native list uses as its "nothing chosen" row has
    // no place in a filtered list (it matches no query and reads as an option);
    // it becomes the PLACEHOLDER, and its presence is what tells us the caller
    // allows going back to unset -- which the search list offers as "Clear
    // selection" instead. Everything else -- orphan guard, its red frame and
    // tooltip, groups -- crosses over unchanged.
    const empty = opts.find(o => o.value === '');
    return (
      <SearchableSelect
        value={cur ? cur.value : (value ?? '')} onChange={onChange} options={opts}
        size={density === 'form' ? 'md' : 'sm'}
        placeholder={empty ? empty.label : undefined}
        clearable={!!empty}
        invalid={bad}
        title={bad ? orphanTitle : (title ?? cur?.label ?? '')}
        disabled={disabled}
        className={className}
        style={style}
        {...rest}
      />
    );
  }
  return (
    <select value={value ?? ''} onChange={handle} disabled={disabled} style={style}
      title={bad ? orphanTitle : (title ?? cur?.label ?? '')}
      className={selectCls(density, className) + (bad ? ' border-red-400 text-red-600' : ' text-fg-2')}
      {...rest}>
      {groups.length === 0
        ? opts.map(o => <option key={o.value} value={o.value}>{o.label}</option>)
        : <>
            {opts.filter(o => !o.group).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
            {groups.map(g => (
              <optgroup key={g} label={g}>
                {opts.filter(o => o.group === g).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </optgroup>
            ))}
          </>}
    </select>
  );
}
