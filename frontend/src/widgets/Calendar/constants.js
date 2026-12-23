// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/constants.js -- the calendar's pixel arithmetic and pure
// helpers (T1179 S4, split out of index.jsx at 1682 lines).
//
// Everything here is a CONSTANT or a pure function: no React, no JSX, no state.
// That is the whole selection rule, and it is what makes the file worth having
// separately -- these are the numbers the layout derives from, and they were
// buried 250 lines deep in a component nobody opens to read a constant.
//
// The two-axis note that used to head this block belongs with the numbers, so
// it moved here with them:
//   `size`      = ROW height: how many chips a day cell budgets (S/M/L) or `auto`
//   `eventSize` = the CHIP box: how big one entry is drawn
// These used to be one control, which made "big readable entries, only two per
// day" and "small entries, six per day" mutually exclusive for no reason. Every
// pixel below still derives from ONE source -- that source is now a parameter.

// --- two orthogonal axes (T280) ---------------------------------------------
// `size`  = ROW height: how many chips a day cell budgets (S/M/L) or `auto`.
// `eventSize` = the CHIP box: how big one entry is drawn.
// These used to be one control, which made "big readable entries, only two per
// day" and "small entries, six per day" mutually exclusive for no reason. Every
// pixel below still derives from ONE source -- that source is now a parameter.
import { toWhereString } from '../../components/FilterControl/utils';
import { imageProxyUrl, attachmentThumbUrl } from '../../utils/attachmentThumb';
import { isPictureFile } from '../../utils/pictureFile';   // T2536

export const SIZE_CHIPS = { S: 2, M: 3, L: 6 };
// The thumbnail is the tallest thing in a chip, so it -- not the text -- sets
// the height; `h` is `img` plus 2px of vertical breathing (py-px). XS is the
// exact pre-T275 chip, so tightening all the way back is a SETTING now, not a
// regression. Text scales only at L/XL: below that 11px is already the floor
// where the label stays legible.
export const EVENT_SIZE = {
  XS: { img: 14, h: 16, text: 11 },
  S:  { img: 16, h: 18, text: 11 },
  M:  { img: 18, h: 20, text: 11 },
  L:  { img: 22, h: 24, text: 12 },
  XL: { img: 26, h: 28, text: 13 },
};
export const evBox = (ev) => EVENT_SIZE[ev] ?? EVENT_SIZE.M;
export const NEUTRAL_BG = '#e5e7eb'; // edablo-lint-allow-literal (neutral event chip: feeds hex contrast math)
export const CHIP_GAP_PX = 2;          // gap-0.5 between stacked chips
// Day-cell head: p-1 (8) + the day-number row (20px today badge + mb-0.5;
// T273's hover "+" is 16px and does not raise it).
export const CELL_HEAD_PX = 30;
// The "+N more" line, which only fixed S/M/L renders (auto hides nothing).
export const MORE_ROW_PX = 14;
// T277 'auto' rows: each chip costs its height plus a gap, and the head absorbs
// the one gap a single chip does not pay.
export const autoChipPx = (ev) => evBox(ev).h + CHIP_GAP_PX;
export const AUTO_BASE_PX = CELL_HEAD_PX - CHIP_GAP_PX;
// Fixed S/M/L rows: the same box plus the "+N more" line. Derived, never
// hand-tuned -- the literals this replaced ({84,112,150}) had drifted far enough
// that L budgeted 150px for 162px of content and silently clipped "+N more".
export const cellPxFor  = (n, ev) => CELL_HEAD_PX + MORE_ROW_PX + n * evBox(ev).h + (n - 1) * CHIP_GAP_PX;
export const sizeCellFor = (ev) => ({
  S: cellPxFor(SIZE_CHIPS.S, ev), M: cellPxFor(SIZE_CHIPS.M, ev), L: cellPxFor(SIZE_CHIPS.L, ev),
});
// Chrome around the grid: toolbar (44) + weekday header (26) + the 8px the
// widget box spends below it. The user-filter strip is measured separately
// (`filterBarH`) because it is only sometimes there. ONE constant, because the
// height REPORT and the full-bleed CEILING must agree about it -- a ceiling
// computed from different chrome than the report leaves the widget one row
// short of its own content. [T867]
export const CHROME_PX = 44 + 26 + 8;
// T272b: only http(s) is accepted from a URL field -- an <img src> is an active
// sink, so a `javascript:`/`data:` value from a row must never reach it.
export const HTTP_URL_RE = /^https?:\/\//i;

// Resolve a field value to ONE image URL, or null. Three shapes reach this:
//   native attachment      [{name, mime_type, is_image, sig, exp}, ...]
//   attachment lookup      the list fetch reads the flattened PG column and
//                          already hands back a plain file array (same shape the
//                          grid's attachment_lookup branch renders); the record
//                          -detail shape [{id, value:[file]}] is unwrapped too,
//                          so the same config works whichever path feeds it
//   URL field              "https://…" used verbatim (external image, no proxy)
// Depth-capped because lookups of lookups can nest.
export function resolveImageSrc(v, depth = 0) {
  if (v == null || depth > 3) return null;
  if (typeof v === 'string') {
    const s = v.trim();
    return HTTP_URL_RE.test(s) ? s : null;
  }
  if (Array.isArray(v)) {
    for (const item of v) {
      const src = resolveImageSrc(item, depth + 1);
      if (src) return src;
    }
    return null;
  }
  if (typeof v === 'object') {
    // A file object identifies itself by `name` (Baserow's internal file name).
    if (v.name) {
      const isImg = isPictureFile(v);
      // The px hint only picks the branch inside imageProxyUrl (<=64 => the
      // ratio-preserving /api/thumbnail downscale). Every EVENT_SIZE is well
      // under that bound, so the URL -- and the cache entry -- is the same for
      // XS as for XL; no need to thread eventSize down here. [T280]
      return isImg ? imageProxyUrl(v, 32) : attachmentThumbUrl(v);
    }
    return resolveImageSrc(v.value ?? null, depth + 1);
  }
  return null;
}

// Weekend display mode. Persisted per widget in localStorage.
// show(7d)=7 equal cols | collapse(5d+)=Sat/Sun narrow | hide(5d)=Mon-Fri only.
// The collapsed weekend column has to stay narrow AND still read as a chip: the
// compact chip spends img + px-0.5 (4) + gap-0.5 (2) before the label starts, so
// the column is that chrome plus ~26px of label. 52px was hand-picked back when
// the thumbnail was fixed; now that eventSize moves it, a literal would let XL
// squeeze the label out of existence and silently break 5d+. Floor at the old
// 52 so nothing narrows below the shape T274 signed off on. [T280]
export const WKND_LABEL_PX  = 26;
export const wkndColPxFor   = (ev) => Math.max(52, evBox(ev).img + 6 + WKND_LABEL_PX);
export const WKND_MODES     = ['show', 'collapse', 'hide'];

// --- T278 time scales --------------------------------------------------------
// 'month' keeps every behaviour that shipped before T278 (S/M/L/auto sizes,
// chip budgets, the T279 variable-week grid). The other scales lay days out as
// Monday-aligned 7-column rows (week / 2week / custom weeks -- weekend modes
// still apply) or as ONE rolling row anchored on the cursor (day / 3day /
// custom days -- weekend modes are meaningless there and the menu hides them).
// Non-month rows obey the SAME row-height setting as the month (T282): S/M/L
// are fixed heights with a chip budget and a "+N more" popover, 'auto' measures
// each row from its busiest day. What differs is only the auto FLOOR -- a strip
// keeps a taller minimum so a quiet week still reads as a column view.
export const SCALE_ORDER  = ['day', '3day', 'week', '2week', 'month'];   // menu order; the two custom rows render below it
// T278c: Custom is TWO scales, because the number alone was ambiguous and the
// two halves want different geometry. 'custom' = a rolling day strip, capped at
// 6 -- past that the columns are too thin to read and the thing you actually
// want is weeks. 'customWeeks' = the week/2week family with an arbitrary N, so
// it is Monday-aligned and honours the weekend modes; 12 weeks (a quarter) is
// the practical ceiling before the rows stop being distinguishable.
export const SCALE_STEP   = { day: 1, '3day': 3, week: 7, '2week': 14 }; // nav step in days; the customs step by their own span
export const CUSTOM_MIN   = 1;
export const CUSTOM_MAX   = 6;
export const CUSTOMW_MIN  = 1;
export const CUSTOMW_MAX  = 12;
// Row-height floors for non-month scales: a single tall strip (day/3day/week/
// custom) should read as a column view even when empty; 2week halves that so
// two rows still fit a laptop viewport.
export const STRIP_ROW_PX  = 220;
export const STRIP_ROW2_PX = 120;
export const mondayOf = (d) => { const out = new Date(d); out.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return out; };

export const asStr = (v) => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(asStr).filter(Boolean).join(', ');
  if (typeof v === 'object') return v.value ?? v.title ?? v.name ?? v.label ?? '';
  return String(v);
};
export const pad2 = (n) => String(n).padStart(2, '0');
export const ymd  = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
export const isWknd = (d) => d.getDay() === 0 || d.getDay() === 6;   // Sun=0, Sat=6
// T790: how far past the visible grid the windowed fetch reaches on each side.
// Day arithmetic, never setMonth(): setMonth() on a 31st silently lands in the
// month after next and would QUIETLY SHORTEN the pad on exactly the dates where
// it matters.
// T794 raised this from 31 to 92. 31 days was almost exactly ONE navigation
// step -- paging a month moves the grid by ~30 days -- so `need` landed right on
// the loaded window's edge, or just past it, and took the HARD path on nearly
// every click. The soft re-centre this whole construction exists for never got a
// turn, and the loading state flashed constantly (the maintainer, right after T790 went
// out). The pad has to be comfortably WIDER than one step; a quarter buys ~3
// clicks between refetches. It is affordable only because T794 also stopped
// fetching all 110 columns -- at the handful of fields this renderer actually
// reads, a quarter-year window is LIGHTER than the old one-month window was.
// Second job, unchanged: the server compares DATE(col) in the DATABASE's
// timezone while dayKey() below reads the raw string prefix, so a datetime event
// can sit one day either side of where the server thinks it is. Months of slack
// swallow that; a week would not.
export const WINDOW_PAD_DAYS = 92;
export const shiftDays = (d, n) => { const out = new Date(d); out.setDate(out.getDate() + n); return out; };
// Field types a calendar may anchor on (mirrors CalendarDisplayCfg CAL_DATE_UIDTS).
// Field ids arrive in two spellings -- `8873` from a schema, `field_8873` from a
// saved config -- and every builder below needs one. Defined HERE, above its
// callers, and not further down where it used to sit: `windowWhere` already
// carried a use-before-define against it, and T1572 would have added two more.
// Hoisting is the fix rather than a bigger baseline, because the debt is one
// line of ordering and the baseline is where such lines go to be forgotten.
export const asFieldId = (v) => {
  if (typeof v === 'number') return v;
  const s = String(v ?? '');
  const n = parseInt(s.startsWith('field_') ? s.slice(6) : s, 10);
  return isNaN(n) ? null : n;
};

// The window filter is only emitted for these -- see windowWhere() for why.
export const CAL_DATE_UIDTS = ['Date', 'DateTime', 'CreatedTime', 'LastModifiedTime', 'FormulaDate'];
// T790: the date window rides the EXISTING filter channel -- filters_sql.py's
// Date branch compiles gte/lte into DATE(col) >= %s / DATE(col) <= %s -- so this
// needs no backend change and no new endpoint parameter.
// Deliberately NOT the `date_is_on_or_after` alias: _condToFilter intercepts any
// operator starting with `date_` and runs it through the relative-token resolver
// (today / days_ago::N / exact_date::...), which would mangle a plain ISO bound.
// 'gte'/'lte' fall straight through to the generic tail and come out in the
// house shape {field, type, value, fieldUidt}.
// `fieldUidt` is what makes this safe on a FormulaDate calendar: the backend
// enters its Date branch on the field MODEL (datefield & co) OR on that uidt --
// a formula field would otherwise land in the generic numeric branch and blow up
// the query. Any uidt outside CAL_DATE_UIDTS yields '' = no window at all, i.e.
// the pre-T790 full fetch: slower, never wrong.
export const windowWhere = (fieldId, uidt, from, to) => {
  const fid = asFieldId(fieldId);
  if (fid == null || !from || !to || !CAL_DATE_UIDTS.includes(uidt)) return '';
  return toWhereString({
    logicalOperator: 'and',
    conditions: [
      { field: `field_${fid}`, operator: 'gte', value: from, fieldUidt: uidt },
      { field: `field_${fid}`, operator: 'lte', value: to,   fieldUidt: uidt },
    ],
  });
};

// T1572: the SCHEDULER's window, which is not the calendar's. A calendar entry
// is a POINT on one date, so `windowWhere` above -- gte AND lte on that one
// field -- says exactly what it means. A scheduler BLOCK is an INTERVAL, and it
// belongs to the window when the two overlap:
//
//     start <= win.end  AND  (end >= win.start  OR  end is empty)
//
// Using windowWhere for that was the audit's suggestion and it would have LOST
// DATA: a block starting before the window and reaching into it fails
// `start >= win.start`, so a job running since last week disappears from this
// week's board. A performance fix that hides rows is worse than the cost it
// saves, and nothing goes red -- the board simply shows less.
//
// The `end is empty` arm is the open-ended block (started, no finish recorded).
// Dropping it would hide exactly the rows a scheduler exists to show: the ones
// still running. The backend compiles `empty` on a date column to `col IS NULL`
// (filters_sql.py _OPS_DATE), so this needs no backend change.
//
// PRECISION IS DELIBERATELY LOOSE IN THE SAFE DIRECTION. The backend's Date
// branch compiles gte/lte through DATE(col), so a bound carrying a time of day
// is widened to whole days. That can only ADD rows the exact test would reject,
// never remove one it would keep -- and the renderer already trims precisely
// (`b.end > win.start && b.start < win.end`). So the request is an
// over-approximation on purpose: the server narrows the transfer, the client
// still decides what is on screen.
//
// No end field configured => a block IS a point, and the plain window is then
// both correct and tighter, so it is used instead.
export const overlapWhere = (startFieldId, startUidt, endFieldId, endUidt, from, to) => {
  const sid = asFieldId(startFieldId);
  if (sid == null || !from || !to || !CAL_DATE_UIDTS.includes(startUidt)) return '';
  const eid = asFieldId(endFieldId);
  if (eid == null || !CAL_DATE_UIDTS.includes(endUidt)) {
    return windowWhere(startFieldId, startUidt, from, to);
  }
  return toWhereString({
    logicalOperator: 'and',
    conditions: [
      { field: `field_${sid}`, operator: 'lte', value: to, fieldUidt: startUidt },
      {
        type: 'group',
        logicalOperator: 'or',
        conditions: [
          { field: `field_${eid}`, operator: 'gte',   value: from, fieldUidt: endUidt },
          { field: `field_${eid}`, operator: 'empty', value: '',   fieldUidt: endUidt },
        ],
      },
    ],
  });
};

// T800: schemaMap is keyed by whatever `getBrFields` returns as `f.id` -- today
// the prefixed 'field_8873', which is also the shape configs persist. Nothing in
// this file should assume either, so every lookup goes through here and tries
// both. The renderer got away with the assumption for a long time because
// titleOf() happened to be fed the same shape the map used; windowWhere() did
// not, and paid for it (see below).
export const fieldByAnyId = (sm, id) => {
  if (!sm || id == null) return undefined;
  const n = asFieldId(id);
  return sm[id] ?? (n == null ? undefined : (sm[`field_${n}`] ?? sm[n]));
};

// T1572: moved ABOVE its caller (overlapWhereForSchema) rather than left
// below it. The read runs inside a function body, so the old order was
// safe -- but check_use_before_define is right that the next reader
// cannot tell that at a glance, and this file has already paid once for
// a lookup nobody re-read.
// T1572: the same window, resolved against a SCHEMA rather than against uidts
// the caller had to look up first. Returns the function `useSchemaThenRows`
// wants -- (schema) => where string -- so the narrowing can be applied inside
// the fetch, where the schema has just arrived.
//
// It lives HERE, beside the condition it builds, and not in the widget, for the
// reason the field lookup exists at all: `overlapWhere` needs the field's uidt,
// the uidt lives in the schema, and the schema is fetched one line before the
// rows. A widget that resolved it from its own state would be resolving it one
// fetch too late and would skip the window on the first load of every mount --
// the expensive one, and the whole reason for narrowing.
//
// Ids arrive in either spelling (`8873` or `field_8873`) because config and
// schema disagree about that; normalising here keeps every caller from having
// to remember (T800 lost the calendar's window for weeks to exactly that).
export const overlapWhereForSchema = (startFieldId, endFieldId, from, to) => (sch) => {
  // T1572 fix: this used to compare `String(f.id)` against the CONFIG id with
  // its prefix stripped -- normalising one side only. The schema this widget is
  // handed is PREFIXED (`/api/baserow/tables/N/fields` returns id 'field_15406'),
  // so the comparison never matched, `sf` was always null, and the window was
  // always ''. Nothing errored: the board rendered, unnarrowed, and the lanes
  // looked stable across windows for the worst possible reason -- nothing was
  // narrowing them. The comment above promised both spellings and the code kept
  // one; that is why `fieldByAnyId` -- which already exists in this file for
  // exactly this -- is used instead of a second hand-rolled lookup.
  const byIdMap = Object.fromEntries((sch || []).map(f => [String(f.id), f]));
  const sf = fieldByAnyId(byIdMap, startFieldId);
  if (!sf) return '';
  const ef = fieldByAnyId(byIdMap, endFieldId);
  return overlapWhere(sf.id, sf.uidt, ef?.id ?? null, ef?.uidt ?? null, from, to);
};

// T794: field ids whose VALUES this renderer reads, in ONE place. Same family of
// bug T783 closed in useTableData with `rideAlongRef`: a field the widget needs
// the VALUE of but never shows is invisible to the fetch, arrives undefined, and
// whatever depended on it stops working -- quietly, which is the worst kind.
// The calendar sharpens that trap, because it has NO visible columns at all:
// once the fetch is narrowed, EVERY field is "hidden". So the list has to be
// exhaustive, and the fallback for an unreadable config is '' (fetch everything)
// rather than a short list that renders a plausible-looking wrong calendar.
// `id` arrives either as a number or as 'field_1234' depending on the source
// (viewToFlat passes view.sort straight through) -- same normalisation
// useTableData does on setupSort.
// Walk one colour rule's condition tree and collect the fields it TESTS. This is
// the piece TableGrid deliberately leaves out (it rides along only the channel
// `<channel>Field` ids) -- a gap sitting since before T276 that the table gets
// away with because its rule conditions usually name visible columns. A calendar
// has none, so skipping this would silently kill every colour rule whose
// condition stands on anything but the date or the label.
// T826: the walk this file used to own now lives in tableHelpers, shared with
// the table stack (which needed it for the same bug). It pushes ids AS STORED;
// the asFieldId() pass over `ids` below normalizes them exactly as the private
// copy did on the way in, so fieldsParam is byte-identical.
// Date/datetime string -> local YYYY-MM-DD key (date part only).
export const dayKey = (v) => {
  const s = asStr(v);
  if (!s) return null;
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return `${m[1]}-${m[2]}-${m[3]}`;
  const d = new Date(s);
  return isNaN(d.getTime()) ? null : ymd(d);
};

// --- T273 drag&drop building blocks -----------------------------------------
// Hooks (useDroppable/useDraggable) need a component boundary, so the day cell
// and the event chip are split out of the render loop. Both are dumb: all data
// logic (grouping, sorting, PATCH, undo) stays in CalendarWidget.

// T754: shared class list for the two day actions (Add row / Create record).
// They used to key off a BARE `group`, and Tailwind's `.group:hover .group-hover\:*`
// matches ANY ancestor carrying `group` -- not the nearest one. SectionedCanvas puts
// a bare `group` on the whole canvas section, so a cursor anywhere over the widget
// lit up the icons in all 35 cells at once. The group is NAMED (`group/day`) below,
// which binds these buttons to their own cell. Three details ride along:
//   - pointer-events: a resting button was invisible yet still swallowed clicks.
//   - focus-visible: keyboard tabbing must not land on an invisible control.
//   - (hover:none): touch devices have no hover, so the icons stay put there
//     instead of becoming unreachable.
export const DAY_ACTION_CLS =
  'opacity-0 pointer-events-none transition-opacity p-0.5 -m-0.5 rounded-lg '
  + 'group-hover/day:opacity-100 group-hover/day:pointer-events-auto '
  + 'focus-visible:opacity-100 focus-visible:pointer-events-auto '
  + '[@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto '
  + 'text-fg-faint hover:text-accent hover:bg-surface-2';

// A droppable month cell. `dropKey` = 'day:YYYY-MM-DD'; disabled kills the
