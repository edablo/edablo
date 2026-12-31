// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/constants.js
// AUD-13 split: constants extracted 1:1 from RecordLayoutDesigner.jsx.
// HEADING_OPTS lives in utils/textSizes.js (already centralized) -- not duplicated here.
// RL_STYLES was dead (canvas styles live in InterfaceCanvas) and was removed, not moved.
import { NAV_SECTIONS as NAV_SECTION_DEFS } from '../widgetConfig/navConfig';
import { startNumberFormat } from '../../utils/numberLocale';   // T2505

// T1141 S2 (the maintainer, 2026-08-23): `visible_when` stops being a section-only axis.
// Every element that has Access gets Visible too -- the rule is the same on both,
// so the pair reads as one idea instead of two settings that happen to rhyme.
// It lands on the widget types that can ANSWER the question: a record widget is
// anchored to a mounted row, so "does this record have anything to say through
// this widget" is real for each of them. `tabs` stays out for the same reason it
// has no `visibility` yet -- it is a container, and whether a container carries
// its own gates is T1141 S6, not a decision to smuggle in here.
const REC_NAV_AVAILABLE = {
  // T1220 (the maintainer, 2026-08-28): `field` was the ONE widget type that never went
  // through the tab split T1048 / T1053 / T1078 gave everybody else -- `data`
  // and `view_display` rendered greyed, so its whole setup (source picker,
  // value metrics, link controls) had to live in Title & frame. Both are real
  // tabs now: Data Source holds the bound table + the field picker, Display
  // holds how the value is drawn.
  field:          ['data', 'display', 'view_display', 'visibility', 'visible_when'],
  // T1075: a section_header carries the SECTION's PDF settings and filter
  // dropdowns, so it gets the two slots that hold them -- 'interactions' (the
  // PdfSettingsBlock, same tab every widget keeps it in) and 'user_filters'
  // (the pinned dropdowns). `text` looks similar but has neither, so it stays.
  section_header: ['display', 'visibility', 'buttons', 'user_filters', 'interactions'],
  text:           ['display', 'visibility', 'visible_when', 'buttons'],
  // T1531: the stage widget's OWN setup (field, transitions, stamp) renders from
  // its chapter, so what it needs from the shared nav is who may SEE it -- the
  // moves are already gated per role inside the widget. No 'data' slot: the field
  // picker sits in its chapter beside the rules it belongs with, and splitting the
  // two would put the question and its answer on different tabs.
  stages:         ['display', 'visibility', 'visible_when'],
  // T1078: 'linked_field' -> 'data'. The link picker IS this widget's data
  // source; the page panel calls the same slot Data Source.
  linked:         ['data','filters','columns','metrics','grouping','sort','user_filters','display','view_display','colors','interactions','visibility','visible_when'],
  stat:           ['data', 'filters', 'display', 'view_display', 'colors', 'interactions', 'visibility', 'visible_when'],   // T1053 S8: parity with the page panel, which moved value size + align one slot down
  // T1141 S6: `tabs` was the one record widget type with neither gate, and the
  // question was whether a CONTAINER carries its own. It does, and the answer
  // turned on what a tab actually holds: a tab is {tabId, fieldId, label,
  // display, visibleFields} -- a view onto a LINK FIELD, not a nested canvas of
  // arbitrary widgets. So there is no inner element whose own allowlist would be
  // the more natural place to put the decision, and no recursion for the S9
  // strip to miss. It is a widget like the rest, and being the only one without
  // gates made it look like a considered exception when it was an omission.
  //
  // Per-TAB Access is deliberately NOT added here. Each tab names a fieldId, and
  // that field's table-global field_meta.roleAccess already governs it on every
  // read path, server-side -- a per-tab chip would be a second, weaker answer to
  // a question that already has a strong one.
  tabs:           ['display', 'visibility', 'visible_when'],
  buttons:        ['display', 'visibility', 'visible_when'],
  signature:      ['data', 'visibility', 'visible_when'],   // T1305: Data = the attachment field + mode; T2545: no 'display' -- it has no title, the tab was empty
  history:        ['display', 'visibility', 'visible_when'],
  // T1141 S6: `comments` is a registered, mountable widget (registry.js) that had
  // no entry here at all, so recNavAvailable's `?? ['display']` fallback answered
  // for it and it silently offered neither gate. That is a worse failure than
  // tabs' explicit ['display'] -- an absent key reads as "nobody has thought
  // about this type" rather than as a decision, and nothing flags it.
  comments:       ['display', 'visibility', 'visible_when'],
  // 'section' = the section CONTAINER settings panel (not a widget). Same nav rail
  // as widgets, focused to the tabs a section actually has: Display + Access
  // + Visible when + Buttons + Badges. Access (T238) stores `visibleTo` on the
  // section HEADER and cascades to every widget inside the section
  // (RecordLayoutEngine gate). Visible when (T1073) is the perpendicular gate --
  // a condition on the mounted record, presentation only -- and it is a SEPARATE
  // tab (T1074) so the two are never read as one setting. Badges (T1047) are the
  // one header element that survives collapse.
  // T1075: + User Filters (the section's pinned dropdowns) and Interactions (the
  // section's PDF export block). Both used to stack inside the Display tab under
  // Appearance. New items go at the END on purpose -- Access and Visible when
  // keep the slots T1074 just gave them.
  section:        ['display', 'visibility', 'visible_when', 'buttons', 'badges', 'interactions'],
};
// All nav items in order (always rendered; unavailable = grayed)
// Nav sections + icons + labels imported from navConfig (single source shared with WCP).
const RECORD_NAV_SECTIONS = NAV_SECTION_DEFS.map(s => ({...s, items: s.items.filter(i => i.record).map(i => i.id)}));

const DISPLAY_OPTS = [
  { value: 'list', label: 'List' }, { value: 'table', label: 'Table' },
];
const ATT_MODE_OPTS = [
  { value: 'thumbnails', label: 'Thumbnails' }, { value: 'list', label: 'List' },
];
const ATT_POS_OPTS = [
  { value: 'right', label: 'Right' }, { value: 'left', label: 'Left' },
];

// --- T81 S7 (AUD-13 finish): designer body constants/helpers, relocated 1:1
// from RecordLayoutDesigner.jsx (picker registry inputs, widget-id/clipboard
// keys and the default per-type widget configs + grid signature). ---
const genId  = () => 'w_' + Math.random().toString(16).slice(2, 10);
// Special record widgets offered in the picker next to the table's fields.
// T1328 (the maintainer, 2026-09-02): 'buttons' offered again, right after 'text'. E2x had
// removed the standalone entry on purpose (buttons lived per-block on Text /
// SectionHeader); the maintainer reversed that -- Text keeps its optional strip AND a
// strip on its own is a widget beside it. Order here = order in the picker.
// T2355: 'stages' (T1531) was registered but never listed here, so the only way to
// add one was copy/paste. T2385: 'tabs' joins them (the manual said "not listed in the + menu",
// so a designer could not add it at all); 'linked' stays out on purpose (E2x).
const SPECIAL_WIDGET_TYPES = ['section_header', 'text', 'buttons', 'stat', 'stages', 'tabs', 'history', 'comments', 'signature'];   // T1305, T1328
// T898: the subset of SPECIAL_WIDGET_TYPES also offered on the always-visible
// HEADER canvas. The header is a narrow, non-scrolling strip above the section
// nav, so `section_header` (a group separator for a scrolling body) and
// history/comments (tall widgets with their own scroll) stay out; static text +
// action buttons is the one type that reads well up there. Single source of
// truth for the three header gates in RecordLayoutDesigner (picker entries,
// addAtHeaderY, pasteToHeader) -- widening the header means editing THIS list.
const HEADER_WIDGET_TYPES = ['text'];

// Field types NOT offered in the FORM picker (a form CREATES a new record):
// computed / auto-generated values that cannot be set on create -- any Formula*,
// Lookup, Count, Rollup, AutoNumber, UUID, Created*/LastModified*.
//
// T906: link fields (LinkToAnotherRecord / Links) used to sit in this set too, on
// the T36-era reasoning that linking belongs to the record's detail view AFTER the
// row exists. Every other layer had since outgrown that guard, leaving it the ONLY
// thing between a designed form and a linked-record input:
//   - FieldWidget's applyLinkOp folds picker ops into a local [{id,label}] array
//     precisely because the widget "runs in the create-form runtime, where the
//     host record has no id yet"; linkCtxValues has its own rowId == null branch.
//   - RecordFormModal renders field widgets with rowId={null} + allowLinkEdit, and
//     its parentRecord default already seeds a link into the draft.
//   - FieldWidgetDisplayCfg carves out `(!isReadOnly || isLink)` so a link field on
//     a form gets the Form field section -- unreachable while the picker refused.
//   - create_row_core normalizes Links/LinkToAnotherRecord to [id] on POST, and
//     SYNTH_SKIP_UIDT never skipped them, so synthesized forms already had them.
// So the exclusion was removed, not worked around.
// Layouts (which display an existing record) still offer every field.
const FORM_EXCLUDED_UIDTS = new Set([
  'Lookup', 'Count', 'Rollup', 'AutoNumber', 'UUID',
  'CreatedBy', 'LastModifiedBy', 'CreatedTime', 'LastModifiedTime',
]);
const offerFieldInForm = (u) => !!u && !u.startsWith('Formula') && !FORM_EXCLUDED_UIDTS.has(u);

const RECORD_CLIP = 'edablo_record_widget_clipboard';   // localStorage key: copy/paste a record widget across sections (isolated from page widgets)

function defaultConfig(type) {
  if (type === 'field')          return { fieldId: '', size: 'default', titleMode: 'visible', descriptionMode: 'off' };
  if (type === 'section_header') return { title: 'Section', headingSize: 'lg', align: 'left', titleMode: 'visible' };
  if (type === 'text')           return { title: 'Heading', description: '', headingSize: 'lg', align: 'left' };
  if (type === 'linked')         return { fieldId: '', display: 'list', visibleFields: [] };
  if (type === 'stat')           return { fieldId: '', stat: { aggregation: 'count_records', field: '', textSize: 'md', align: 'center', titleMode: 'visible', ...startNumberFormat('startSeparator') } };
  if (type === 'tabs')           return { tabs: [] };
  if (type === 'buttons')        return { buttons: [] };
  if (type === 'history')        return {};
  if (type === 'signature')      return { fieldId: '', mode: 'replace', penWidth: 2.2, editable: true };   // T1305
  return {};
}

// A field placed on a card or form. No baked title: it inherits the live field name.
// T2744: on a form "Show on public form" starts off, also on a form saved before the
// switch existed, where a missing key means on.
function fieldConfig(fieldId, isForm) {
  return { ...defaultConfig('field'), fieldId, ...(isForm ? { showLocked: false } : {}) };
}

// Pasted widgets obey the same rule as added ones.
const pastedOn = (isForm, items) => (!isForm ? items : items.map(it => (it.type === 'field'
  ? { ...it, config: { ...it.config, showLocked: it.config?.showLocked ?? false } } : it)));

function gridSig(g) {
  return [...g].sort((a, b) => (a.i < b.i ? -1 : 1)).map(x => x.i + ':' + x.x + ',' + x.y + ',' + x.w + ',' + x.h).join('|');
}

export {
  REC_NAV_AVAILABLE, RECORD_NAV_SECTIONS, DISPLAY_OPTS, ATT_MODE_OPTS, ATT_POS_OPTS,
  genId, SPECIAL_WIDGET_TYPES, HEADER_WIDGET_TYPES, FORM_EXCLUDED_UIDTS, offerFieldInForm,
  RECORD_CLIP, defaultConfig, fieldConfig, pastedOn, gridSig,
};
