// SPDX-License-Identifier: AGPL-3.0-or-later
// components/GuardedRecordInspectors.jsx
// T1433: the record designer's two setup panels, each with a render error
// boundary already around it. Same reason as GuardedConfigPanel -- they mount
// through the same SetupWindow shell, render the same config chapters
// (DisplayTabs, InteractionsTab, ButtonsTab), and sat outside every boundary in
// exactly the same way -- and they are a SEPARATE door on purpose: one module
// importing every panel would hand RecordLayoutDesigner an import edge to
// WidgetConfigPanel and close a 7-hop cycle through widgets/viewTypes.js
// (check_import_cycles caught it on the first draft).
//
// Neither inspector takes an onClose; both are closed by clearing the id their
// parent holds, so that is what the fallback's Close does.
import { guardPanel } from './WidgetErrorBoundary';
import WidgetInspector from './recordDesigner/WidgetInspector';
import SectionInspector from './recordDesigner/SectionInspector';

export const GuardedWidgetInspector = guardPanel(
  WidgetInspector,
  "This widget's setup couldn't load",
  (p) => ({ id: p.setupId, onClose: p.setSetupId ? () => p.setSetupId(null) : undefined }),
);

export const GuardedSectionInspector = guardPanel(
  SectionInspector,
  "This section's setup couldn't load",
  (p) => ({ id: p.setupSectionId, onClose: p.setSetupSectionId ? () => p.setSetupSectionId(null) : undefined }),
);
