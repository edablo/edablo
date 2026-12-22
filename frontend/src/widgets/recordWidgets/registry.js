// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/registry.js
// Record-bound widget registry for the Record-detail layout engine (E1).
//
// Mirrors the page-widget split: widgets/registry.js (metadata) +
// widgets/viewRenderers.js (the "what is built" gate). Here the widgets are
// rendered INSIDE a record layout, bound to a single {tableId, rowId}.
//
//   RECORD_WIDGET_TYPES     -> metadata for the layout designer picker (S3).
//   RECORD_WIDGET_RENDERERS -> the "what is built" gate (like VIEW_RENDERERS):
//                              a type renders only once its component is added
//                              here. Engine + first renderers ship in S1;
//                              linked S4, tabs S5, buttons S6.
//
// Icons are lucide-react names (resolved by IconDisplay) -- NO inline SVG
// (style guide: lucide-react only). `reuse: true` marks types that reuse an
// existing page widget unchanged (SectionHeader / Text).

import FieldWidget   from './FieldWidget';
import SectionHeader from '../SectionHeader';
import Text          from '../Text';
import LinkedViewWidget from './LinkedViewWidget';
import TabsWidget     from './TabsWidget';
import ButtonsWidget  from './ButtonsWidget';
import HistoryWidget  from './HistoryWidget';
import CommentsWidget from './CommentsWidget';
import StatRecordWidget from './StatRecordWidget';
import SignatureWidget from './SignatureWidget';   // T1305
import StepperWidget   from './StepperWidget';     // T1531

export const RECORD_WIDGET_TYPES = {
  field: {
    label: 'Field',
    description: 'A single record field (read / edit)',
    defaultSize: { w: 12, h: 4 },
    icon: 'Type',
    reuse: false,
  },
  stages: {
    label: 'Stages',
    description: 'The record\'s stage path, with the moves this role may make',
    defaultSize: { w: 24, h: 6 },
    icon: 'Milestone',
    reuse: false,
    beta: true,       // T1531: BETA until the maintainer confirms it on a real board
  },
  section_header: {
    label: 'Section Header',
    description: 'Full-width group separator',
    defaultSize: { w: 24, h: 4 },
    icon: 'Heading',
    reuse: true,
  },
  text: {
    label: 'Text',   // T1328: the strip is optional here; a standalone one is offered beside it
    description: 'Static text plus this record\'s fields ({{field | unique | sort}}) and/or action buttons',   // T1326
    defaultSize: { w: 12, h: 4 },
    icon: 'Type',
    reuse: true,
  },
  linked: {
    label: 'Linked records',
    description: 'One linked field as a list or table',
    defaultSize: { w: 24, h: 12 },
    icon: 'Link2',
    reuse: false,
  },
  tabs: {
    label: 'Tabs',
    description: 'Multiple linked fields, one tab each',
    defaultSize: { w: 24, h: 16 },
    icon: 'Folders',
    reuse: false,
  },
  buttons: {
    label: 'Buttons',   // T1328: offered again in the picker (SPECIAL_WIDGET_TYPES)
    description: 'Action buttons on their own, bound to this record',
    defaultSize: { w: 12, h: 4 },
    icon: 'MousePointerClick',
    reuse: false,
  },
  history: {
    label: 'History',
    description: 'Timeline of changes to this record',
    defaultSize: { w: 24, h: 20 },
    icon: 'History',
    reuse: false,
  },
  comments: {
    label: 'Comments',
    description: 'Discussion thread on this record (@mentions notify)',
    defaultSize: { w: 24, h: 20 },
    icon: 'MessageSquare',
    reuse: false,
  },
  stat: {
    label: 'Stat',
    description: 'A number over this record\u2019s linked rows \u2014 count, sum, average\u2026',
    defaultSize: { w: 6, h: 6 },
    icon: 'Sigma',
    reuse: false,
  },
  // T1305: finger-drawn signature saved as a PNG in an attachment field.
  signature: {
    label: 'Signature',
    description: 'Sign with a finger or the mouse; the PNG lands in an attachment field of this record',
    defaultSize: { w: 12, h: 10 },   // T2494: the pad (96 px) and its Save button; at 6 rows the button was out of sight
    icon: 'PenLine',
    reuse: false,
    beta: true,       // T1411: BETA -- offered only on the beta channel; delete this line to release it
  },
};

// "What is built" gate. EMPTY in S0 -- the engine and first renderers ship in
// S1. A record-bound type renders only when its component is registered here:
//   field:          FieldWidget,       // S1
//   section_header: SectionHeader,     // S1 (reuse widgets/SectionHeader)
//   text:           Text,              // S1 (reuse widgets/Text)
//   linked:         LinkedViewWidget,  // S7b (envelope + ViewRouter)
//   tabs:           TabsWidget,        // S5
//   buttons:        ButtonsWidget,     // S6
export const RECORD_WIDGET_RENDERERS = {
  field:          FieldWidget,    // S1
  stages:         StepperWidget,  // T1531
  section_header: SectionHeader,  // S1 (reuse widgets/SectionHeader)
  text:           Text,           // S1 (reuse widgets/Text)
  linked:         LinkedViewWidget,  // S7b (envelope + ViewRouter scoped to host links)
  tabs:           TabsWidget,     // S5
  buttons:        ButtonsWidget,  // S6
  history:        HistoryWidget,  // F15
  comments:       CommentsWidget, // T36
  stat:           StatRecordWidget, // T1032 (record-scoped aggregate over a link field)
  signature:      SignatureWidget,   // T1305
};

