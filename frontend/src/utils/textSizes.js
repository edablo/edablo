// SPDX-License-Identifier: AGPL-3.0-or-later
// Central text-size preset maps for widgets (plain Tailwind classes, desktop-only).
// Values copied 1:1 from the former inline maps - the current look is the
// source of truth. Config keys (sm/md/lg/xl, default/large/xlarge) are
// unchanged for full compatibility with saved layouts.

// Widget titles: Table, SectionHeader, Text, StatTile title (config.headingSize)
export const HEADING_SIZE = { sm: 'text-sm', md: 'text-base', lg: 'text-lg', xl: 'text-xl' };
// Per-size title weight (applied by the Text widget; SectionHeader/Table keep
// their fixed font-semibold)
export const HEADING_WEIGHT = { sm: 'font-medium', md: 'font-semibold', lg: 'font-semibold', xl: 'font-bold' };
// Title icon size in px (SectionHeader)
export const HEADING_ICON_PX = { sm: 14, md: 16, lg: 18, xl: 20 };

// S/M/L/XL picker options ({value,label}) - DisplayTabs CommonFields,
// StatTile value-size picker, RecordLayoutDesigner heading pickers
export const HEADING_OPTS = [
  { value: 'sm', label: 'S' }, { value: 'md', label: 'M' },
  { value: 'lg', label: 'L' }, { value: 'xl', label: 'XL' },
];
// T1946: the stat tile alone gets an XS step -- ten tiles of w=2 in one row (northwind
// BOM page) wrapped four-digit values even at S. Kept OFF the shared HEADING_OPTS:
// HEADING_SIZE has no xs, so every other widget's title would lose its size.
export const STAT_SIZE_OPTS = [{ value: 'xs', label: 'XS' }, ...HEADING_OPTS];

// StatTile: number value (config.textSize), prefix/suffix (3 Tailwind steps
// smaller than value), title (config.headingSize)
// T711: one Tailwind step smaller below md -- a stacked tile is ~330 px wide
// and text-7xl clipped digits (root is overflow-hidden), i.e. showed a WRONG number.
export const STAT_VALUE_SIZE  = { xs: 'text-lg', sm: 'text-2xl', md: 'text-3xl md:text-4xl', lg: 'text-4xl md:text-5xl', xl: 'text-5xl md:text-7xl' };
export const STAT_PREFIX_SIZE = { xs: 'text-sm', sm: 'text-base', md: 'text-lg md:text-xl', lg: 'text-xl md:text-2xl', xl: 'text-2xl md:text-4xl' };
export const STAT_TITLE_SIZE  = { xs: 'text-2xs', sm: 'text-xs', md: 'text-sm', lg: 'text-base', xl: 'text-lg' };

// Record details: field value (FieldWidget, config.size)
export const FIELD_SIZE = { xsmall: 'text-2xs leading-[14px]', default: 'text-sm', large: 'text-lg font-semibold', xlarge: 'text-[22px] leading-[28px] font-bold', xxlarge: 'text-[26px] leading-[32px] font-bold' }; /* edablo-lint-allow-font (field value-size option ladder, T971 ruling) */

// Record details: field LABEL size (FieldWidget, config.headingSize). S keeps the
// historical text-xs caption look (no regression for existing layouts); M/L/XL grow.
export const FIELD_LABEL_SIZE = { sm: 'text-xs', md: 'text-sm', lg: 'text-base', xl: 'text-lg' };

// Record details: CHIP text size, one visual step down from FIELD_SIZE -- for any
// place that renders a field VALUE as a Badge chip (linked records / lookups /
// collaborators). Keyed by the FIELD_SIZE class string's first token (not
// config.size directly), since callers only carry a computed textCls/sizeCls, not
// the raw config. T246: this table used to be duplicated independently in
// FieldWidget.jsx (editable link-picker chip) AND twice more in FieldDisplay.jsx's
// generic Array chip branches (read-only link/lookup/collaborator chips) -- the
// FieldDisplay copies were missing the xlarge/xxlarge keys (text-[22px] /
// text-[26px]) and silently fell back to the XS chip size, so Value size L/XL
// never grew past M for read-only linked-record chips. Single source now, all
// three call sites read this instead of keeping their own copy in sync by hand.
export const CHIP_SIZE_STEP_DOWN = {
  'text-2xs': 'text-2xs',
  'text-sm':     'text-xs',
  'text-lg':     'text-sm',
  'text-[22px]': 'text-lg', /* edablo-lint-allow-font (field value-size option ladder, T971 ruling) */
  'text-[26px]': 'text-xl', /* edablo-lint-allow-font (field value-size option ladder, T971 ruling) */
};

// Record details: glyph value size in px for non-text fields where a Tailwind
// text-* class cannot scale the rendered control (Checkbox box, Rating icons).
// Driven by config.size (xsmall/default/large/xlarge/xxlarge), mirrors the FIELD_SIZE steps.
export const GLYPH_SIZE = { xsmall: 14, default: 18, large: 24, xlarge: 32, xxlarge: 38 };

// Record details: the shared OUTER HEIGHT (px) of a single-line value control,
// keyed by config.size exactly like FIELD_SIZE / GLYPH_SIZE. Every one-line value
// box in FieldWidget paints to this height -- the select trigger, the editable /
// read-only text box, the checkbox square, the chip row -- so a row of S-sized
// fields lines up top AND bottom instead of stacking four different heights
// (the maintainer 2026-07-28: select 34 / chips 30 / checkbox 28 / text 26, and the
// checkbox additionally floated mid-cell on an h-full wrapper). The `default`
// (=S) value is 30, which is NOT a new number: it is the pre-existing
// min-h-[30px] of the linked-record chip box, so the most common control keeps
// its exact current metrics and the others move to meet it.
// Each step = max(FIELD_SIZE line-height, GLYPH_SIZE) + 8px vertical padding
// (py-1 on every box) + 2px border, so the number is exactly what a one-line box
// renders NATURALLY at that size -- minHeight only has to cover the odd control
// whose glyph is shorter than the text line (and vice versa):
//   xsmall  lh 14 / glyph 14 -> 24     default lh 20 / glyph 18 -> 30
//   large   lh 28 / glyph 24 -> 38     xlarge  lh 28 / glyph 32 -> 42
//   xxlarge lh 32 / glyph 38 -> 48
export const FIELD_CONTROL_MIN_H = { xsmall: 24, default: 30, large: 38, xlarge: 42, xxlarge: 48 };

// Record-detail field types whose VALUE renders as WRAPPING TEXT (LongText rich
// text, or the generic whitespace-pre-wrap break-words branch in FieldValue).
// These participate in the T95/T80 per-field height sizing: Auto (default) grows
// the cell to fit the content; Fixed keeps the designer height and scrolls the
// box with a bottom fade + Expand affordance. Anything NOT in this set keeps the
// fixed h-full box (chips, numbers via FitText, dates, checkbox/rating, etc.).
// SingleLineText/LongText were always here; text Formula / Email / URL / Phone /
// UUID hit the SAME generic-text branch and previously clipped (h-full
// overflow-hidden, no growth, no ellipsis) -- now they share the same controls.
// Single source of truth: FieldWidget (isHeightText) AND DisplayTabs (Height
// control gate) both read this, so they can never drift apart.
export const HEIGHT_SIZED_UIDTS = new Set([
  'LongText', 'SingleLineText', 'Formula', 'Email', 'URL', 'PhoneNumber', 'UUID',
]);

// Record-detail field types whose VALUE renders as WRAPPING CHIPS (linked records,
// multi-select badges, collaborators) -- FieldValue lays these out as flex-wrap
// Badge rows that grow taller as more items wrap. Like HEIGHT_SIZED_UIDTS these
// take the T80 per-field Auto/Fixed height control: Auto (default) grows the cell
// so every chip is visible and the page scrolls; Fixed keeps the designer-set
// grid height and scrolls the chip box inside it. Single source of truth read by
// FieldWidget (isChips) AND DisplayTabs (the Height control gate) so they can
// never drift apart -- mirrors the HEIGHT_SIZED_UIDTS contract above.
export const CHIP_WRAP_UIDTS = new Set([
  'Links', 'LinkToAnotherRecord', 'MultiSelect', 'MultipleCollaborators',
]);

// T267: ONE per-placement height-mode contract for EVERY record-detail field
// type. New unified key `config.heightMode` ('auto' | 'fixed'); the legacy
// per-type keys (`longTextDisplay` T95 / `attachHeight` T102 / `chipHeight`
// T80-parity) stay honoured as a READ fallback so saved layouts keep their
// explicit Fixed. Default (nothing set) = 'auto' for every type -- including
// the previously clamp-only rest (checkbox / dates / numbers / select /
// rating / duration / ...), whose cells now grow/shrink to label+control
// instead of scrolling inside the designer-set grid h. Single source read by
// FieldWidget, the DisplayTabs Height control AND the InterfaceCanvas
// drag->Fixed path, so the three can never drift apart (same contract as
// HEIGHT_SIZED_UIDTS above).
export function resolveFieldHeightMode(config = {}) {
  if (config.heightMode === 'fixed' || config.heightMode === 'auto') return config.heightMode;
  return (config.longTextDisplay === 'fixed' || config.attachHeight === 'fixed'
          || config.chipHeight === 'fixed') ? 'fixed' : 'auto';
}

// The matching WRITE partial (Height control + canvas height-drag both use it):
// always sets the unified key AND clears the legacy trio, so a later 'auto' can
// never be shadowed by a leftover legacy 'fixed'. Serializers drop the
// explicit-undefined keys on save.
export function fieldHeightModePatch(mode) {
  return {
    heightMode: mode === 'fixed' ? 'fixed' : 'auto',
    longTextDisplay: undefined, attachHeight: undefined, chipHeight: undefined,
  };
}

// T2304: the TITLE of a view that carries it inside its toolbar (Kanban, Cards,
// Gallery, Miniatures, Calendar, Timeline). Those wrote a fixed size into the
// caption, so Title & frame's size and alignment buttons did nothing there
// (tester #50). Size: the chosen step, or the view's own historical size when
// nothing was chosen. Alignment: left keeps the caption at its content width;
// center / right let it take the free space up to the controls and place the
// text inside it. The caller's span must be (or may become) a flex container.
export function toolbarTitleCls(headingSize, align, fallbackSize) {
  const size = (headingSize && HEADING_SIZE[headingSize]) || fallbackSize;
  const place = align === 'center' ? ' flex-1 min-w-0 justify-center text-center'
    : align === 'right' ? ' flex-1 min-w-0 justify-end text-right' : '';
  return size + place;
}
